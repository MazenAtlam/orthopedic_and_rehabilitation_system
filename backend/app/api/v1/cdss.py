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
from app.hl7 import events as hl7_events
from app.models import CdssResult, ReviewStatus, Scan, Staff
from app.services.cdss_client import (
    analyze_study,
    explain_study,
    fetch_orthanc_preview,
)
from app.services.imaging import (
    MODEL_VERSION_RE,
    record_cdss_result,
    review_cdss_result,
)
from app.utils.common import audit, body, clean_row, json_numbers

cdss_bp = Blueprint("cdss", __name__)
cdss_bp.before_request(load_actor)


def _serialize_result(row: dict[str, Any]) -> dict[str, Any]:
    created = row.get("created_at")
    if isinstance(created, datetime):
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        created_iso: Any = (
            created.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        )
    else:
        created_iso = created
    return {
        "result_id": row["result_id"],
        "scan_id": row["scan_id"],
        "model_version": row["model_version"],
        "finding": row["finding"],
        # Plan section 8: numbers, never strings (C7).
        "confidence": json_numbers(row["confidence"]),
        "detections": json_numbers(row.get("detections") or []),
        "image_width": row.get("image_width"),
        "image_height": row.get("image_height"),
        "report_text": row["report_text"],
        "review_status": row["review_status"],
        "reviewed_by": row["reviewed_by"],
        "created_at": created_iso,
        # Plan C2: authenticated overlay PNG (C4). The frontend may instead
        # draw the boxes itself from ``detections``.
        "overlay_url": f"/api/v1/cdss-results/{row['result_id']}/overlay",
    }


def _overlay_file_path(scan_id: int, model_version: str, suffix: str = "") -> Path:
    if not MODEL_VERSION_RE.fullmatch(model_version):
        raise ApiError(422, "value", "Invalid model_version on stored CDSS result.")
    overlay_dir = Path(
        str(current_app.config.get("CDSS_OVERLAY_DIR", "/data/cdss/overlays"))
    ).resolve()
    filename = f"{scan_id}_{model_version}{suffix}.png"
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
    if scan is None or scan.archived_at is not None:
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
    if scan is None or scan.archived_at is not None:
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
    """Accept or reject a pending CDSS result (accept copies boxes to annotation)."""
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
        raise ApiError(422, "value", "review_status must be 'accepted' or 'rejected'.")

    with db.engine.begin() as connection:
        updated = review_cdss_result(connection, actor.user_id, result_id, decision)

    if decision == ReviewStatus.accepted.value:
        # The clinician-confirmed finding is a final imaging result: send ORU^R01.
        result = db.session.get(CdssResult, result_id)
        scan = db.session.get(Scan, result.scan_id) if result else None
        if result is not None and scan is not None:
            reviewer = db.session.scalar(
                select(Staff).where(Staff.user_id == actor.user_id)
            )
            hl7_events.imaging_result_final(db.session(), scan, result, reviewer)
            db.session.commit()

    return jsonify(_serialize_result(updated))


def _visible_result(result_id: int) -> dict[str, Any]:
    """Load a result with the C2 visibility rule (C4 uses the same rule).

    Staff see every result. A patient sees only an accepted result of their own
    scan; anything else is 404 so unreviewed results are never revealed.
    """
    actor = current_actor()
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
            .where(CdssResult.result_id == result_id, Scan.archived_at.is_(None))
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "not_found", "Result not found.")
    found = clean_row(row)
    if actor.is_patient and (
        actor.patient_id != found["patient_id"]
        or found["review_status"] != ReviewStatus.accepted.value
    ):
        raise ApiError(404, "not_found", "Result not found.")
    return found


def _png(png_bytes: bytes) -> Response:
    return Response(
        png_bytes,
        status=200,
        mimetype="image/png",
        headers={"Cache-Control": "private, no-store"},
    )


def _overlay_png(found: dict[str, Any]) -> Response:
    # D11: the name comes only from the stored row, never from the client.
    target = _overlay_file_path(int(found["scan_id"]), str(found["model_version"]))
    if remote := current_app.extensions.get("demo_png"):
        return _png(remote(target.name))
    if not target.is_file():
        raise ApiError(404, "not_found", "Annotated overlay image not found.")
    return _png(target.read_bytes())


@cdss_bp.get("/cdss-results/<int:result_id>/overlay")
@require_patient_or_staff()
def get_cdss_result_overlay(result_id: int) -> Response:
    """Plan C4: the overlay PNG written by the CDSS service."""
    return _overlay_png(_visible_result(result_id))


@cdss_bp.get("/cdss-results/<int:result_id>/image")
@require_patient_or_staff()
def get_cdss_result_image(result_id: int) -> Response:
    """Stream the Orthanc preview (overlay=0) or the overlay PNG (overlay=1)."""
    overlay_arg = request.args.get("overlay", "0")
    if overlay_arg not in ("0", "1"):
        raise ApiError(422, "value", "overlay must be '0' or '1'.")
    found = _visible_result(result_id)
    if overlay_arg == "1":
        return _overlay_png(found)
    orthanc_id = str(found["orthanc_id"])
    db.session.remove()
    return _png(fetch_orthanc_preview(orthanc_id))


@cdss_bp.post("/cdss-results/<int:result_id>/explanation")
@require_clinical_staff()
def explain_cdss_result(result_id: int) -> Response:
    """Bonus B2.4: occlusion-sensitivity heatmap. Clinical staff only."""
    found = _visible_result(result_id)
    summary = explain_study(int(found["scan_id"]), str(found["orthanc_id"]))
    summary.pop("overlay_path", None)
    audit(db.session, "cdss.explain", f"cdss_result/{result_id}")
    db.session.commit()
    return jsonify(
        summary | {"image_url": f"/api/v1/cdss-results/{result_id}/explanation.png"}
    )


@cdss_bp.get("/cdss-results/<int:result_id>/explanation.png")
@require_clinical_staff()
def get_cdss_explanation(result_id: int) -> Response:
    found = _visible_result(result_id)
    target = _overlay_file_path(
        int(found["scan_id"]), str(found["model_version"]), "_xai"
    )
    if remote := current_app.extensions.get("demo_png"):
        return _png(remote(target.name))
    if not target.is_file():
        raise ApiError(404, "not_found", "No explanation has been generated yet.")
    return _png(target.read_bytes())
