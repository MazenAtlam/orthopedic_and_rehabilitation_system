"""HTTP client adapters for the external CDSS inference service and Orthanc preview."""

from __future__ import annotations

import base64
import http.client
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


CDSS_ANALYZE_PATH = "/internal/analyze"
CDSS_EXPLAIN_PATH = "/internal/explain"
SERVICE_KEY_HEADER = "X-Service-Key"
_CDSS_DOWN = "The CDSS inference service is currently unreachable."


def _cdss_unavailable(message: str = _CDSS_DOWN) -> ApiError:
    """Plan C1 step 2: service down, timed out or misbehaving -> 502."""
    return ApiError(502, "cdss_unavailable", message)


def analyze_study(
    scan_id: int, orthanc_id: str, path: str = CDSS_ANALYZE_PATH
) -> dict[str, Any]:
    """Call ``POST {CDSS_URL}/internal/analyze`` and return the JSON object.

    Status mapping (plan C1 and the CDSS service contract):

    * 200 -> the payload, with ``overlay_path`` removed (D11). The caller
      validates it with ``record_cdss_result`` before anything is stored.
    * 422 -> 422 with the service's own message (unreadable file, wrong
      modality, multi-frame, multi-image study).
    * 404 -> 404: the scan's Orthanc study no longer exists.
    * 401 -> 502: the backend and service keys differ (configuration error).
    * any other status, connection error, timeout or bad JSON -> 502.

    Nothing about the patient or the result is logged.
    """
    if remote := current_app.extensions.get("demo_predict"):
        return dict(remote(scan_id, orthanc_id, path))
    base_url = str(current_app.config.get("CDSS_URL", "")).rstrip("/")
    if not base_url:
        raise _cdss_unavailable("CDSS service URL is not configured.")
    service_key = str(current_app.config.get("CDSS_SERVICE_KEY", ""))
    if not service_key or service_key.upper().startswith("CHANGE_ME"):
        current_app.logger.error("CDSS_SERVICE_KEY is not configured.")
        raise _cdss_unavailable("CDSS service is not configured.")
    timeout = int(current_app.config.get("CDSS_TIMEOUT", 60))

    body = json.dumps({"scan_id": scan_id, "orthanc_id": orthanc_id}).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}{path}",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            SERVICE_KEY_HEADER: service_key,
        },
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
        if exc.code == 404:
            raise ApiError(
                404, "not_found", "Imaging study was not found in Orthanc."
            ) from None
        if exc.code == 401:
            current_app.logger.error(
                "CDSS service rejected the backend service key (401)."
            )
            raise _cdss_unavailable("CDSS service is not configured.") from None
        current_app.logger.warning("CDSS service returned HTTP %s.", exc.code)
        raise _cdss_unavailable(
            "The CDSS inference service returned an unexpected error."
        ) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise _cdss_unavailable() from None

    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise _cdss_unavailable(
            "The CDSS inference service returned malformed JSON."
        ) from None

    if not isinstance(payload, dict):
        raise _cdss_unavailable(
            "The CDSS inference service returned an invalid payload."
        )

    returned_scan = payload.get("scan_id")
    if type(returned_scan) is not int or returned_scan != scan_id:
        raise ApiError(
            422, "value", "The CDSS service returned a result for another scan."
        )

    payload.pop("overlay_path", None)
    return payload


def _orthanc_get(
    base_url: str, path: str, headers: dict[str, str], timeout: int
) -> bytes:
    """GET from Orthanc on a keep-alive connection, retrying one reset socket.

    urllib always sends "Connection: close"; Orthanc for Windows sometimes resets
    such connections before the reply is complete (seen on the first preview
    render). A 404 is raised as ``ApiError(404)``, other errors as 503.
    """
    base = urllib.parse.urlsplit(base_url)
    conn_cls = (
        http.client.HTTPSConnection
        if base.scheme == "https"
        else http.client.HTTPConnection
    )
    for attempt in range(2):
        conn = conn_cls(base.hostname or "127.0.0.1", base.port, timeout=timeout)
        try:
            conn.request("GET", f"{base.path.rstrip('/')}{path}", headers=headers)
            reply = conn.getresponse()
            body = reply.read()
        except (OSError, http.client.HTTPException):
            if attempt == 0:
                continue
            raise ApiError(
                503, "orthanc_unavailable", "Orthanc PACS is currently unreachable."
            ) from None
        finally:
            conn.close()
        if reply.status == 404:
            raise ApiError(404, "not_found", "Imaging study was not found in Orthanc.")
        if reply.status >= 400:
            raise ApiError(
                503, "orthanc_unavailable", "Orthanc PACS returned an error."
            )
        return body
    raise AssertionError("unreachable")  # pragma: no cover


def _middle_instance(items: list[Any]) -> Any:
    """Same rule as the CDSS service: the only instance or the middle slice."""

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


def fetch_orthanc_preview(orthanc_id: str) -> bytes:
    """Fetch a rendered PNG preview of the analysed instance of a study."""
    if remote := current_app.extensions.get("demo_preview"):
        return bytes(remote(orthanc_id))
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
    instances_raw = _orthanc_get(
        base_url, f"/studies/{safe_study}/instances", headers, timeout
    )
    try:
        instances = json.loads(instances_raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ApiError(
            503, "orthanc_unavailable", "Orthanc PACS returned malformed JSON."
        ) from None

    instance_id: str | None = None
    if isinstance(instances, list) and instances:
        first = _middle_instance(instances)
        if isinstance(first, dict) and isinstance(first.get("ID"), str):
            instance_id = first["ID"]
        elif isinstance(first, str):
            instance_id = first
    if not instance_id:
        raise ApiError(404, "not_found", "No DICOM instances found for this study.")

    preview_headers = dict(headers)
    preview_headers["Accept"] = "image/png"
    safe_instance = urllib.parse.quote(instance_id, safe="")
    return _orthanc_get(
        base_url, f"/instances/{safe_instance}/preview", preview_headers, timeout
    )


def explain_study(scan_id: int, orthanc_id: str) -> dict[str, Any]:
    """Bonus B2.4: ask the service for an occlusion heatmap of the same study."""
    return analyze_study(scan_id, orthanc_id, CDSS_EXPLAIN_PATH)
