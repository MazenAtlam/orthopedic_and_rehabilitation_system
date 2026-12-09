"""HTTP client adapters for the external CDSS inference service and Orthanc preview."""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from flask import current_app

from app.errors import ApiError


def _extract_error_message(raw_body: bytes, default: str) -> str:
    if not raw_body:
        return default
    try:
        parsed = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return default
    if isinstance(parsed, dict):
        err = parsed.get("error")
        if isinstance(err, dict) and isinstance(err.get("message"), str):
            return err["message"]
        if isinstance(err, str) and err.strip():
            return err.strip()
        msg = parsed.get("message")
        if isinstance(msg, str) and msg.strip():
            return msg.strip()
    return default


def analyze_study(scan_id: int, orthanc_id: str) -> dict[str, Any]:
    """Call ``POST {CDSS_URL}/analyze`` and return the validated JSON object.

    ``overlay_path`` is stripped before returning so callers always rebuild the
    overlay filename from the persisted ``(scan_id, model_version)`` row.
    """
    base_url = str(current_app.config.get("CDSS_URL", "")).rstrip("/")
    if not base_url:
        raise ApiError(503, "cdss_unavailable", "CDSS service URL is not configured.")
    timeout = int(current_app.config.get("CDSS_TIMEOUT", 30))

    body = json.dumps({"scan_id": scan_id, "orthanc_id": orthanc_id}).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}/analyze",
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # nosec B310
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        err_body = exc.read()
        if exc.code == 422:
            message = _extract_error_message(
                err_body, "The scan could not be analyzed by the CDSS service."
            )
            raise ApiError(422, "value", message) from None
        raise ApiError(
            503,
            "cdss_unavailable",
            "The CDSS inference service returned an unexpected error.",
        ) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ApiError(
            503,
            "cdss_unavailable",
            "The CDSS inference service is currently unreachable.",
        ) from None

    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ApiError(
            503,
            "cdss_unavailable",
            "The CDSS inference service returned malformed JSON.",
        ) from None

    if not isinstance(payload, dict):
        raise ApiError(
            503,
            "cdss_unavailable",
            "The CDSS inference service returned an invalid payload.",
        )

    payload.pop("overlay_path", None)
    return payload


def fetch_orthanc_preview(orthanc_id: str) -> bytes:
    """Fetch a rendered PNG preview for the first instance of an Orthanc study."""
    base_url = str(current_app.config.get("ORTHANC_URL", "")).rstrip("/")
    if not base_url:
        raise ApiError(
            503, "orthanc_unavailable", "Orthanc PACS URL is not configured."
        )
    user = str(current_app.config.get("ORTHANC_USER", ""))
    password = str(current_app.config.get("ORTHANC_PASSWORD", ""))
    timeout = int(current_app.config.get("CDSS_TIMEOUT", 30))

    headers: dict[str, str] = {"Accept": "application/json"}
    if user:
        token = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
        headers["Authorization"] = f"Basic {token}"

    safe_study = urllib.parse.quote(orthanc_id, safe="")
    instances_req = urllib.request.Request(
        f"{base_url}/studies/{safe_study}/instances",
        headers=headers,
        method="GET",
    )
    try:
        with urllib.request.urlopen(  # nosec B310
            instances_req, timeout=timeout
        ) as resp:
            instances_raw = resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise ApiError(
                404, "not_found", "Imaging study was not found in Orthanc."
            ) from None
        raise ApiError(
            503, "orthanc_unavailable", "Orthanc PACS returned an error."
        ) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ApiError(
            503, "orthanc_unavailable", "Orthanc PACS is currently unreachable."
        ) from None

    try:
        instances = json.loads(instances_raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ApiError(
            503, "orthanc_unavailable", "Orthanc PACS returned malformed JSON."
        ) from None

    instance_id: str | None = None
    if isinstance(instances, list) and instances:
        first = instances[0]
        if isinstance(first, dict) and isinstance(first.get("ID"), str):
            instance_id = first["ID"]
        elif isinstance(first, str):
            instance_id = first
    if not instance_id:
        raise ApiError(404, "not_found", "No DICOM instances found for this study.")

    preview_headers = dict(headers)
    preview_headers["Accept"] = "image/png"
    safe_instance = urllib.parse.quote(instance_id, safe="")
    preview_req = urllib.request.Request(
        f"{base_url}/instances/{safe_instance}/preview",
        headers=preview_headers,
        method="GET",
    )
    try:
        with urllib.request.urlopen(preview_req, timeout=timeout) as resp:  # nosec B310
            return resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise ApiError(
                404, "not_found", "Instance preview was not found in Orthanc."
            ) from None
        raise ApiError(
            503, "orthanc_unavailable", "Orthanc PACS could not render the preview."
        ) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ApiError(
            503, "orthanc_unavailable", "Orthanc PACS is currently unreachable."
        ) from None
