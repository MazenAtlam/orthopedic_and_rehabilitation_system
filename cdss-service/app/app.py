"""Application factory, auth hook, error handlers and request logging (B3, B4, B6).

Logging rule: request ID, method, path, status and duration only. Never pixel
data, identifiers, scan IDs, Orthanc IDs or report text. Unexpected errors log
the exception type and the code location, never the exception message.
"""

from __future__ import annotations

import logging
import re
import time
import traceback
import uuid

from flask import Flask, Response, g, jsonify, request
from werkzeug.exceptions import HTTPException

from app.auth import SERVICE_KEY_HEADER, is_valid_service_key
from app.config import Settings, load_model_config
from app.detector import Detector, build_detector
from app.errors import ServiceError, Unauthorized
from app.orthanc_client import OrthancClient
from app.overlay import check_overlay_dir_writable
from app.pipeline import Analyzer
from app.routes import bp

log = logging.getLogger("cdss")
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9-]{1,64}$")


def create_app(
    settings: Settings | None = None,
    detector: Detector | None = None,
    orthanc: OrthancClient | None = None,
) -> Flask:
    settings = settings or Settings.from_env()
    _configure_logging(settings.log_level)

    model_cfg = load_model_config(settings.model_config_path)
    check_overlay_dir_writable(settings.overlay_dir)
    if detector is None:
        detector = build_detector(settings, model_cfg)
    if orthanc is None:
        orthanc = OrthancClient(
            settings.orthanc_url,
            settings.orthanc_username,
            settings.orthanc_password,
            settings.request_timeout,
            settings.max_dicom_bytes,
        )
    if detector.backend == "stub":
        log.warning("detector_backend=stub: results are FAKE, development use only")
    log.info(
        "startup model_version=%s backend=%s threshold=%s",
        detector.model_version,
        detector.backend,
        model_cfg.conf_threshold,
    )

    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024
    app.json.sort_keys = False  # type: ignore[attr-defined]
    app.extensions["cdss_analyzer"] = Analyzer(
        orthanc=orthanc,
        detector=detector,
        model_cfg=model_cfg,
        overlay_dir=settings.overlay_dir,
    )
    app.register_blueprint(bp)

    @app.before_request
    def _start() -> None:
        incoming = request.headers.get("X-Request-ID", "")
        g.request_id = incoming if REQUEST_ID_RE.match(incoming) else uuid.uuid4().hex
        g.started = time.perf_counter()
        if not is_valid_service_key(
            request.headers.get(SERVICE_KEY_HEADER), settings.service_key
        ):
            raise Unauthorized("Missing or invalid service key")

    @app.after_request
    def _finish(resp: Response) -> Response:
        resp.headers["X-Request-ID"] = g.get("request_id", "")
        resp.headers["Cache-Control"] = "no-store"
        elapsed = (time.perf_counter() - g.get("started", time.perf_counter())) * 1000
        log.info(
            "request_id=%s method=%s path=%s status=%s duration_ms=%.1f",
            g.get("request_id", "-"),
            request.method,
            request.path if request.path.startswith("/internal/") else "<other>",
            resp.status_code,
            elapsed,
        )
        return resp

    @app.errorhandler(ServiceError)
    def _service_error(exc: ServiceError) -> tuple[Response, int]:
        return _error(exc.code, exc.message, exc.status)

    @app.errorhandler(HTTPException)
    def _http_error(exc: HTTPException) -> tuple[Response, int]:
        status = exc.code or 500
        codes = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED", 413: "PAYLOAD_TOO_LARGE"}
        return _error(codes.get(status, "HTTP_ERROR"), exc.name, status)

    @app.errorhandler(Exception)
    def _unexpected(exc: Exception) -> tuple[Response, int]:
        frame = traceback.extract_tb(exc.__traceback__)[-1:]
        where = (
            f"{frame[0].filename.rsplit('/', 1)[-1]}:{frame[0].lineno}"
            if frame
            else "?"
        )
        log.error(
            "unhandled_error request_id=%s type=%s where=%s",
            g.get("request_id", "-"),
            type(exc).__name__,
            where,
        )
        return _error("INTERNAL_ERROR", "Internal error in the CDSS service", 500)

    return app


def _error(code: str, message: str, status: int) -> tuple[Response, int]:
    return jsonify({"error": {"code": code, "message": message}}), status


def _configure_logging(level: str) -> None:
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(
            level=level,
            format="%(asctime)s %(levelname)s %(name)s %(message)s",
        )
    log.setLevel(level)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
