"""Orthanc REST calls (plan B5 steps 2 and 3, section 8 "Orthanc calls").

GET  /studies/{id}/instances      -> list the study's instances (D12: exactly one)
POST /instances/{id}/anonymize    -> anonymized DICOM bytes, not stored in Orthanc

The identified original (/instances/{id}/file) is never requested.
"""

from __future__ import annotations

from typing import Any

import requests

from app.errors import OrthancUnavailable, StudyNotFound, UnsupportedImage
from app.schemas import ORTHANC_ID_RE

# Orthanc's own anonymization (DICOM PS3.15 basic profile, Orthanc default
# version). Private tags are dropped. The result is re-scrubbed with PyDICOM
# in anonymize.py as a second line of defence.
ANONYMIZE_BODY: dict[str, Any] = {"KeepPrivateTags": False}


def representative_instance(items: list[Any]) -> Any:
    """The instance analysed for a study: the only one, or the middle slice.

    Instances are ordered by Instance Number (then by ID) so CT and MR series
    give the central slice. The backend uses the same rule for the preview.
    """

    def key(item: Any) -> tuple[int, str]:
        if isinstance(item, dict):
            tags = item.get("MainDicomTags") or {}
            try:
                number = int(str(tags.get("InstanceNumber", "")).strip())
            except ValueError:
                number = 0
            return number, str(item.get("ID", ""))
        return 0, str(item)

    ordered = sorted(items, key=key)
    return ordered[len(ordered) // 2]


class OrthancClient:
    def __init__(
        self,
        base_url: str,
        username: str | None,
        password: str | None,
        timeout: float,
        max_bytes: int,
        session: requests.Session | None = None,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._timeout = timeout
        self._max_bytes = max_bytes
        self._session = session or requests.Session()
        if username is not None and password is not None:
            self._session.auth = (username, password)

    def get_single_instance_id(self, study_id: str) -> str:
        """Return the instance to analyse: the only one or the middle slice."""
        _check_id(study_id)
        try:
            resp = self._session.get(
                f"{self._base}/studies/{study_id}/instances", timeout=self._timeout
            )
        except requests.RequestException as exc:
            raise OrthancUnavailable("Orthanc is unreachable") from exc
        if resp.status_code == 404:
            raise StudyNotFound("Study not found in Orthanc")
        if resp.status_code != 200:
            raise OrthancUnavailable(
                f"Orthanc returned an unexpected status ({resp.status_code})"
            )
        try:
            items = resp.json()
        except ValueError as exc:
            raise OrthancUnavailable("Orthanc returned an invalid response") from exc
        if not isinstance(items, list):
            raise OrthancUnavailable("Orthanc returned an invalid response")
        if len(items) == 0:
            raise UnsupportedImage("The study holds no image instance")
        item = representative_instance(items)
        # Expanded form ({"ID": ...}) is Orthanc's default; plain strings are
        # accepted too (expand=false).
        instance_id = item.get("ID") if isinstance(item, dict) else item
        if not isinstance(instance_id, str) or not ORTHANC_ID_RE.match(instance_id):
            raise OrthancUnavailable("Orthanc returned an invalid instance identifier")
        return instance_id

    def download_anonymized(self, instance_id: str) -> bytes:
        _check_id(instance_id)
        try:
            resp = self._session.post(
                f"{self._base}/instances/{instance_id}/anonymize",
                json=ANONYMIZE_BODY,
                timeout=self._timeout,
                stream=True,
            )
        except requests.RequestException as exc:
            raise OrthancUnavailable("Orthanc is unreachable") from exc
        with resp:
            if resp.status_code == 404:
                raise StudyNotFound("Study not found in Orthanc")
            if resp.status_code != 200:
                raise OrthancUnavailable(
                    f"Orthanc returned an unexpected status ({resp.status_code})"
                )
            buf = bytearray()
            try:
                for chunk in resp.iter_content(chunk_size=1 << 16):
                    buf.extend(chunk)
                    if len(buf) > self._max_bytes:
                        raise UnsupportedImage("DICOM file exceeds the size limit")
            except requests.RequestException as exc:
                raise OrthancUnavailable("Download from Orthanc failed") from exc
        return bytes(buf)


def _check_id(value: str) -> None:
    if not ORTHANC_ID_RE.match(value):
        # Callers validate first; this guards against misuse inside the code.
        raise ValueError("invalid Orthanc identifier")
