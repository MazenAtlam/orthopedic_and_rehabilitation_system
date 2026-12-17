"""Internal endpoints (B4). Every route requires X-Service-Key (checked in app.py)."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request
from flask.typing import ResponseReturnValue
from pydantic import ValidationError

from app.errors import ValidationFailed
from app.pipeline import Analyzer
from app.schemas import AnalyzeRequest

bp = Blueprint("internal", __name__, url_prefix="/internal")


def _analyzer() -> Analyzer:
    analyzer: Analyzer = current_app.extensions["cdss_analyzer"]
    return analyzer


@bp.get("/health")
def health() -> ResponseReturnValue:
    det = _analyzer().detector
    return jsonify(
        {"status": "ok", "model_version": det.model_version, "backend": det.backend}
    )


def _request() -> AnalyzeRequest:
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ValidationFailed("Request body must be a JSON object")
    try:
        req = AnalyzeRequest.model_validate(body)
    except ValidationError as exc:
        fields = sorted({str(err["loc"][0]) for err in exc.errors() if err["loc"]})
        raise ValidationFailed(
            "Invalid request body: scan_id must be a positive integer and "
            "orthanc_id a valid Orthanc study identifier"
            + (f" (fields: {', '.join(fields)})" if fields else "")
        ) from None
    return req


@bp.post("/analyze")
def analyze() -> ResponseReturnValue:
    result = _analyzer().analyze(_request())
    return jsonify(result.model_dump(mode="json")), 200


@bp.post("/explain")
def explain_route() -> ResponseReturnValue:
    """Bonus B2.4: occlusion heatmap; the PNG is stored as {scan}_{model}_xai.png."""
    return jsonify(_analyzer().explain(_request())), 200
