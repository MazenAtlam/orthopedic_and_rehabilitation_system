"""F23 CDSS fracture detection analysis, review, and authenticated preview endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flask import Blueprint, Response, current_app, jsonify, request
from sqlalchemy import select

from app.auth import (
    current_actor,
    load_actor,
    require_clinical_staff,
    require_patient_or_staff,
)
from app.errors import ApiError
from app.extensions import db
from app.models import CdssResult, ReviewStatus, Scan
from app.services.cdss_client import analyze_study, fetch_orthanc_preview
from app.services.imaging import (
    MODEL_VERSION_RE,
    record_cdss_result,
    review_cdss_result,
)
from app.utils.common import audit, body, clean_row

cdss_bp = Blueprint("cdss", __name__)
cdss_bp.before_request(load_actor)


def _serialize_result(row: dict[str, Any]) -> dict[str, Any]:
    created = row.get("created_at")
    if isinstance(created, datetime):
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        created_iso: Any = created.astimezone(timezone.utc).isoformat().replace(
            "+00:00", "Z"
        )
    else:
        created_iso = created
    return {
        "result_id": row["result_id"],
        "scan_id": row["scan_id"],
        "model_version": row["model_version"],
        "finding": row["finding"],
        "confidence": row["confidence"],
        "detections": row.get("detections") or [],
        "image_width": row.get("image_width"),
        "image_height": row.get("image_height"),
        "report_text": row["report_text"],
        "review_status": row["review_status"],
        "reviewed_by": row["reviewed_by"],
        "created_at": created_iso,
    }


def _overlay_file_path(scan_id: int, model_version: str) -> Path:
    if not MODEL_VERSION_RE.fullmatch(model_version):
        raise ApiError(422, "value", "Invalid model_version on stored CDSS result.")
    overlay_dir = Path(
        str(current_app.config.get("CDSS_OVERLAY_DIR", "/data/cdss/overlays"))
    ).resolve()
    filename = f"{scan_id}_{model_version}.png"
    target = (overlay_dir / filename).resolve()
    if target.parent != overlay_dir:
        raise ApiError(403, "forbidden", "Invalid overlay path.")
    return target


@cdss_bp.post("/scans/<int:scan_id>/analyze")
@require_clinical_staff()
def analyze_scan_route(scan_id: int) -> tuple[Response, int]:
    """Run CDSS fracture detection on a registered scan and store a pending result."""
    actor = current_actor()
    scan = db.session.get(Scan, scan_id)
    if scan is None:
        raise ApiError(404, "not_found", "Study not found.")

    orthanc_id = scan.orthanc_id
    db.session.remove()

    cdss_payload = analyze_study(scan_id, orthanc_id)

    with db.engine.begin() as connection:
        saved = record_cdss_result(connection, actor.user_id, scan_id, cdss_payload)
        audit(
            connection,
            "imaging.result.analyze",
            f"scan/{scan_id}",
            actor.user_id,
        )

    return jsonify(_serialize_result(saved)), 201


@cdss_bp.get("/scans/<int:scan_id>/cdss-result")
@require_patient_or_staff()
def get_scan_cdss_result(scan_id: int) -> Response:
    """Return the latest CDSS result for a scan (patients see accepted results only)."""
    actor = current_actor()
    scan = db.session.get(Scan, scan_id)
    if scan is None:
        raise ApiError(404, "not_found", "Study not found.")

    if actor.is_patient and actor.patient_id != scan.patient_id:
        raise ApiError(404, "not_found", "Result not found.")

    stmt = (
        select(CdssResult.__table__)
        .where(CdssResult.scan_id == scan_id)
        .order_by(CdssResult.result_id.desc())
        .limit(1)
    )
    if actor.is_patient:
        stmt = stmt.where(CdssResult.review_status == ReviewStatus.accepted)

    raw_row = db.session.execute(stmt).mappings().one_or_none()
    if raw_row is None:
        raise ApiError(404, "not_found", "Result not found.")

    return jsonify(_serialize_result(clean_row(raw_row)))


@cdss_bp.patch("/cdss-results/<int:result_id>/review")
@require_clinical_staff()
def review_cdss_result_route(result_id: int) -> Response:
    """Accept or reject a pending CDSS result; accepted results copy boxes to annotations."""
    actor = current_actor()
    payload = body()
    if "reviewed_by" in payload:
        raise ApiError(
            422,
            "value",
            "reviewed_by is derived from the authenticated clinician token.",
        )
    decision = payload.get("review_status")
    if not isinstance(decision, str):
        raise ApiError(
            422, "value", "review_status must be 'accepted' or 'rejected'."
        )

    with db.engine.begin() as connection:
        updated = review_cdss_result(connection, actor.user_id, result_id, decision)

    return jsonify(_serialize_result(updated))


@cdss_bp.get("/cdss-results/<int:result_id>/image")
@require_patient_or_staff()
def get_cdss_result_image(result_id: int) -> Response:
    """Stream either the clean Orthanc preview (overlay=0) or annotated PNG (overlay=1)."""
    actor = current_actor()
    overlay_arg = request.args.get("overlay", "0")
    if overlay_arg not in ("0", "1"):
        raise ApiError(422, "value", "overlay must be '0' or '1'.")

    row = (
        db.session.execute(
            select(
                CdssResult.result_id,
                CdssResult.scan_id,
                CdssResult.model_version,
                CdssResult.review_status,
                Scan.patient_id,
                Scan.orthanc_id,
            )
            .select_from(CdssResult)
            .join(Scan, CdssResult.scan_id == Scan.scan_id)
            .where(CdssResult.result_id == result_id)
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "not_found", "Result not found.")

    status_val = (
        row["review_status"].value
        if isinstance(row["review_status"], ReviewStatus)
        else row["review_status"]
    )
    if actor.is_patient:
        if actor.patient_id != row["patient_id"] or status_val != "accepted":
            raise ApiError(404, "not_found", "Result not found.")

    if overlay_arg == "1":
        target = _overlay_file_path(int(row["scan_id"]), str(row["model_version"]))
        if not target.is_file():
            raise ApiError(404, "not_found", "Annotated overlay image not found.")
        png_bytes = target.read_bytes()
    else:
        orthanc_id = str(row["orthanc_id"])
        db.session.remove()
        png_bytes = fetch_orthanc_preview(orthanc_id)

    return Response(
        png_bytes,
        status=200,
        mimetype="image/png",
        headers={"Cache-Control": "private, no-store"},
    )
