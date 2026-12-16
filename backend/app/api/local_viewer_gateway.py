"""Local stand-in for the Nginx viewer gateway (development without Docker).

In Docker, Nginx serves ``/ohif/`` and ``/dicom-web/`` from Orthanc after an
``auth_request`` to ``/api/v1/viewer/authorize``. When the stack runs directly
on a workstation (PyCharm run configurations, no Nginx) this blueprint does the
same job: it applies the same viewer-cookie rule (``is_request_allowed``) and
then forwards the request to Orthanc with the server-side Orthanc credentials.

It is registered only when ``LOCAL_VIEWER_GATEWAY`` is true, and never in
production (validated in config).
"""

from __future__ import annotations

import base64
import http.client
import urllib.parse
from collections.abc import Iterator

from flask import Blueprint, Response, current_app, request

from app.auth.viewer import COOKIE_PREFIX, is_request_allowed
from app.extensions import limiter

local_viewer_gateway = Blueprint("local_viewer_gateway", __name__)
# One authorized viewer can request hundreds of assets and frames.
limiter.exempt(local_viewer_gateway)

# Hop-by-hop and encoding headers are not passed through.
_SKIP = {
    "connection",
    "keep-alive",
    "transfer-encoding",
    "content-encoding",
    "content-length",
    "server",
}
_CHUNK = 64 * 1024
_FORWARD = ("Accept", "Range", "If-None-Match", "If-Modified-Since")


@local_viewer_gateway.route("/ohif/", defaults={"path": ""}, methods=["GET", "HEAD"])
@local_viewer_gateway.route("/ohif/<path:path>", methods=["GET", "HEAD"])
def ohif(path: str) -> Response:
    return _forward()


@local_viewer_gateway.route("/dicom-web/<path:path>", methods=["GET", "HEAD"])
def dicom_web(path: str) -> Response:
    return _forward()


def _forward() -> Response:
    original = request.full_path if request.query_string else request.path
    if not is_request_allowed(original, dict(request.cookies)):
        if _patient_wide_search():
            # OHIF also looks for the patient's other studies; the viewer cookie
            # grants one study, so the answer is "none" instead of an error.
            return Response("[]", status=200, mimetype="application/dicom+json")
        return Response(status=403)
    base = urllib.parse.urlsplit(str(current_app.config["ORTHANC_URL"]))
    headers = {
        name: request.headers[name] for name in _FORWARD if name in request.headers
    }
    user = current_app.config.get("ORTHANC_USER") or ""
    password = current_app.config.get("ORTHANC_PASSWORD") or ""
    if user:
        token = base64.b64encode(f"{user}:{password}".encode()).decode()
        headers["Authorization"] = f"Basic {token}"
    # http.client keeps the connection alive while the body is read (urllib
    # always sends "Connection: close", and Orthanc for Windows then resets
    # large replies). The body is streamed in chunks: one 15 MB write (the OHIF
    # bundle) is cut short by the Windows socket layer of the dev server.
    conn_cls = (
        http.client.HTTPSConnection
        if base.scheme == "https"
        else http.client.HTTPConnection
    )
    conn = conn_cls(base.hostname or "127.0.0.1", base.port, timeout=60)
    try:
        conn.request(
            request.method, f"{base.path.rstrip('/')}{original}", headers=headers
        )
        reply = conn.getresponse()
    except OSError:
        conn.close()
        return Response("Orthanc is not reachable.", status=502, mimetype="text/plain")
    out = [(k, v) for k, v in reply.getheaders() if k.lower() not in _SKIP]

    def body() -> Iterator[bytes]:
        try:
            while chunk := reply.read(_CHUNK):
                yield chunk
        finally:
            conn.close()

    return Response(body(), status=reply.status, headers=out)


def _patient_wide_search() -> bool:
    """A QIDO study search by patient (no study UID) from a signed-in viewer."""
    return (
        request.path.rstrip("/") == "/dicom-web/studies"
        and "StudyInstanceUID" not in request.args
        and any(name.startswith(COOKIE_PREFIX) for name in request.cookies)
    )
