"""Orthanc PACS client for study upload (F16), plus DICOM upload checks.

Orthanc lives on the internal Docker network only. The client uses the
standard library so the API image does not need an extra HTTP dependency.
Tests replace it through ``app.extensions["pacs_client"]``.

The backend never downloads image files from Orthanc: the CDSS service fetches
an anonymized copy itself (see ``app/services/cdss_client.py``, plan B5).
"""

from __future__ import annotations

import base64
import http.client
import json
import re
import urllib.parse
from dataclasses import dataclass
from datetime import date
from io import BytesIO
from typing import Any, Protocol

import pydicom
from flask import current_app
from pydicom.errors import InvalidDicomError

from app.errors import ApiError

UID = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*))+")


@dataclass(frozen=True, slots=True)
class DicomSummary:
    """Header fields read from one uploaded DICOM instance."""

    study_uid: str
    sop_instance_uid: str
    modality: str | None
    body_part: str | None
    study_date: date | None
    accession_number: str | None = None


def _tag_text(dataset: Any, keyword: str, limit: int) -> str | None:
    value = dataset.get(keyword)
    if value is None:
        return None
    text = str(value).strip()
    return text[:limit] or None


def inspect_dicom(payload: bytes, filename: str = "file") -> DicomSummary:
    """Validate an upload as an image DICOM instance and read its study fields."""
    if not payload:
        raise ApiError(422, "invalid_dicom", f"{filename} is empty.")
    try:
        dataset = pydicom.dcmread(BytesIO(payload), stop_before_pixels=False)
    except (InvalidDicomError, EOFError, ValueError, TypeError, OSError) as exc:
        raise ApiError(
            422, "invalid_dicom", f"{filename} is not a valid DICOM file."
        ) from exc

    study_uid = _tag_text(dataset, "StudyInstanceUID", 64)
    sop_uid = _tag_text(dataset, "SOPInstanceUID", 64)
    if not study_uid or not UID.fullmatch(study_uid):
        raise ApiError(
            422, "invalid_dicom", f"{filename} has no valid StudyInstanceUID."
        )
    if not sop_uid or not UID.fullmatch(sop_uid):
        raise ApiError(422, "invalid_dicom", f"{filename} has no valid SOPInstanceUID.")
    if "PixelData" not in dataset:
        raise ApiError(422, "invalid_dicom", f"{filename} contains no image data.")

    study_date: date | None = None
    raw_date = _tag_text(dataset, "StudyDate", 8)
    if raw_date and re.fullmatch(r"\d{8}", raw_date):
        try:
            study_date = date(int(raw_date[:4]), int(raw_date[4:6]), int(raw_date[6:]))
        except ValueError:
            study_date = None

    return DicomSummary(
        study_uid=study_uid,
        sop_instance_uid=sop_uid,
        modality=_tag_text(dataset, "Modality", 10),
        body_part=_tag_text(dataset, "BodyPartExamined", 50),
        study_date=study_date,
        accession_number=_tag_text(dataset, "AccessionNumber", 16),
    )


class PacsClient(Protocol):
    def store_instance(self, payload: bytes) -> str:
        """Store one instance and return the Orthanc study id."""

    def study_instance_ids(self, orthanc_study_id: str) -> list[str]:
        """Return Orthanc instance ids of a study, ordered by instance number."""

    def instance_file(self, instance_id: str) -> bytes:
        """Return the original DICOM file of one instance."""


class _HttpClient:
    def __init__(
        self,
        base_url: str,
        *,
        timeout: int,
        service: str,
        username: str | None = None,
        password: str | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.service = service
        self.auth_header: str | None = None
        if username:
            token = base64.b64encode(f"{username}:{password or ''}".encode()).decode()
            self.auth_header = f"Basic {token}"

    def request(
        self,
        method: str,
        path: str,
        *,
        data: bytes | None = None,
        content_type: str | None = None,
        accept: str = "application/json",
    ) -> bytes:
        """Send one request on a keep-alive connection, retrying a reset once.

        urllib always sends "Connection: close", and Orthanc for Windows then
        sometimes resets the socket before a large reply is complete.
        """
        base = urllib.parse.urlsplit(self.base_url)
        conn_cls = (
            http.client.HTTPSConnection
            if base.scheme == "https"
            else http.client.HTTPConnection
        )
        headers = {"Accept": accept}
        if content_type:
            headers["Content-Type"] = content_type
        if self.auth_header:
            headers["Authorization"] = self.auth_header
        for attempt in range(2):
            conn = conn_cls(
                base.hostname or "127.0.0.1", base.port, timeout=self.timeout
            )
            try:
                conn.request(
                    method,
                    f"{base.path.rstrip('/')}{path}",
                    body=data,
                    headers=headers,
                )
                reply = conn.getresponse()
                body = reply.read()
            except (OSError, http.client.HTTPException) as exc:
                if attempt == 0 and method == "GET":
                    continue
                raise ApiError(
                    503,
                    f"{self.service}_unavailable",
                    f"The {self.service} cannot be reached. Start the imaging "
                    "profile.",
                ) from exc
            finally:
                conn.close()
            if reply.status < 400:
                return bytes(body)
            detail = ""
            try:
                detail = json.loads(body or b"{}").get("error", "")
            except (ValueError, AttributeError):
                detail = ""
            if reply.status in (400, 415, 422):
                raise ApiError(
                    422,
                    "invalid_dicom",
                    detail or f"The {self.service} rejected the DICOM data.",
                )
            if reply.status == 503:
                raise ApiError(
                    503,
                    f"{self.service}_unavailable",
                    detail or f"The {self.service} is not ready.",
                )
            raise ApiError(
                502, f"{self.service}_error", f"The {self.service} returned an error."
            )
        raise AssertionError("unreachable")  # pragma: no cover

    def json(self, method: str, path: str, **kwargs: Any) -> Any:
        raw = self.request(method, path, **kwargs)
        try:
            return json.loads(raw)
        except ValueError as exc:
            raise ApiError(
                502, f"{self.service}_error", f"Invalid {self.service} response."
            ) from exc


class OrthancClient(_HttpClient):
    """Minimal Orthanc REST client (store, list instances, download)."""

    def __init__(self, base_url: str, username: str, password: str, timeout: int):
        super().__init__(
            base_url,
            timeout=timeout,
            service="pacs",
            username=username,
            password=password,
        )

    def store_instance(self, payload: bytes) -> str:
        result = self.json(
            "POST", "/instances", data=payload, content_type="application/dicom"
        )
        study_id = result.get("ParentStudy") if isinstance(result, dict) else None
        if not isinstance(study_id, str) or not study_id:
            raise ApiError(502, "pacs_error", "Orthanc did not return a study id.")
        return study_id

    def study_instance_ids(self, orthanc_study_id: str) -> list[str]:
        if not re.fullmatch(r"[0-9a-f-]{1,64}", orthanc_study_id):
            raise ApiError(404, "not_found", "Study not found in the PACS.")
        items = self.json("GET", f"/studies/{orthanc_study_id}/instances")
        if not isinstance(items, list):
            raise ApiError(502, "pacs_error", "Invalid Orthanc instance list.")

        def order(item: dict[str, Any]) -> tuple[int, str]:
            raw = (item.get("MainDicomTags") or {}).get("InstanceNumber", "")
            try:
                return int(str(raw).strip()), str(item.get("ID"))
            except ValueError:
                return 0, str(item.get("ID"))

        return [str(item["ID"]) for item in sorted(items, key=order) if "ID" in item]

    def list_studies(self) -> list[dict[str, Any]]:
        """B3.5: every study Orthanc holds, with its UID and instance count."""
        items = self.json("GET", "/studies?expand")
        if not isinstance(items, list):
            raise ApiError(502, "pacs_error", "Invalid Orthanc study list.")
        out = []
        for item in items:
            study_id = str(item.get("ID", ""))
            instances = self.json("GET", f"/studies/{study_id}/instances")
            out.append(
                {
                    "id": study_id,
                    "study_uid": (item.get("MainDicomTags") or {}).get(
                        "StudyInstanceUID"
                    ),
                    "instances": len(instances) if isinstance(instances, list) else 0,
                }
            )
        return out

    def instance_file(self, instance_id: str) -> bytes:
        if not re.fullmatch(r"[0-9a-f-]{1,64}", instance_id):
            raise ApiError(404, "not_found", "Instance not found in the PACS.")
        return self.request(
            "GET", f"/instances/{instance_id}/file", accept="application/dicom"
        )


def pacs_client() -> PacsClient:
    """Return the configured PACS client (replaceable in tests)."""
    client = current_app.extensions.get("pacs_client")
    if client is None:
        config = current_app.config
        client = OrthancClient(
            config["ORTHANC_URL"],
            config["ORTHANC_USER"],
            config["ORTHANC_PASSWORD"],
            int(config["PACS_TIMEOUT_SECONDS"]),
        )
        current_app.extensions["pacs_client"] = client
    return client  # type: ignore[no-any-return]
