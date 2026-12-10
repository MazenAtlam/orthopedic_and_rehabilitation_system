"""Phase 3 imaging endpoints: F16 upload, F21 viewer access, B2 notes.

The CDSS routes (analyze, cdss-result, review, overlay) live in cdss.py (F23).
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, Response, current_app, jsonify, request
from sqlalchemy import select

from app.auth import current_actor, load_actor, require_patient_access
from app.auth.viewer import (
    COOKIE_PREFIX,
    is_request_allowed,
    issue_viewer_token,
    lifetime,
)
from app.errors import ApiError
from app.extensions import db, limiter
from app.models import Annotation, Patient, Scan, UserRole
from app.services.imaging import record_annotation, register_study
from app.services.pacs import inspect_dicom, pacs_client
from app.utils.common import as_int, audit, clean_row

imaging_bp = Blueprint("imaging", __name__)
imaging_bp.before_request(load_actor)

MAX_FILES_PER_UPLOAD = 500


def _require_staff() -> None:
    if not current_actor().is_staff:
        raise ApiError(403, "forbidden", "Clinical staff access is required.")


def _require_clinical_reader(patient_id: int) -> None:
    """Staff, or the owning patient. Admins have no access to images (Table 5)."""
    actor = current_actor()
    if actor.role is UserRole.admin:
        raise ApiError(403, "forbidden", "Administrators cannot view imaging data.")
    require_patient_access(patient_id, allow_staff=True, allow_admin=False)


def _scan_or_404(scan_id: int) -> Scan:
    scan = db.session.get(Scan, scan_id)
    if scan is None:
        raise ApiError(404, "not_found", "Study not found.")
    return scan


def _serialize_scan(scan: Scan | dict[str, Any]) -> dict[str, Any]:
    row = (
        dict(scan)
        if isinstance(scan, dict)
        else clean_row({c.name: getattr(scan, c.name) for c in Scan.__table__.columns})
    )
    if not current_actor().is_staff:
        row.pop("orthanc_id", None)
    return row


def _row(model: Any) -> dict[str, Any]:
    return clean_row({c.name: getattr(model, c.name) for c in model.__table__.columns})


@imaging_bp.post("/scans")
def upload_scan() -> tuple[Response, int]:
    """Validate DICOM files, store them in Orthanc and register the study."""
    _require_staff()
    patient_id = as_int(request.form.get("patient_id"), "patient_id")
    record_raw = request.form.get("record_id")
    record_id = as_int(record_raw, "record_id") if record_raw else None
    if db.session.get(Patient, patient_id) is None:
        raise ApiError(404, "not_found", "Patient not found.")

    files = [item for item in request.files.getlist("file") if item]
    if not files:
        raise ApiError(422, "validation_failed", "Attach at least one DICOM file.")
    if len(files) > MAX_FILES_PER_UPLOAD:
        raise ApiError(
            422,
            "validation_failed",
            f"Upload at most {MAX_FILES_PER_UPLOAD} files at once.",
        )

    payloads: list[bytes] = []
    summaries = []
    for item in files:
        data = item.read()
        summaries.append(inspect_dicom(data, item.filename or "file"))
        payloads.append(data)

    study_uids = {summary.study_uid for summary in summaries}
    if len(study_uids) != 1:
        raise ApiError(
            422, "validation_failed", "All files in one upload must be one study."
        )
    study_uid = study_uids.pop()
    existing = db.session.scalar(select(Scan).where(Scan.study_uid == study_uid))
    if existing is not None and existing.patient_id != patient_id:
        raise ApiError(
            409, "conflict", "This study is already registered to another patient."
        )

    pacs = pacs_client()
    orthanc_ids = {pacs.store_instance(data) for data in payloads}
    if len(orthanc_ids) != 1:
        raise ApiError(502, "pacs_error", "Orthanc split the upload into studies.")

    first = summaries[0]
    connection = db.session.connection()
    if existing is not None:
        row = _row(existing)
        audit(connection, "imaging.study.append", f"scan/{existing.scan_id}")
        status = 200
    else:
        row = register_study(
            connection,
            current_actor().user_id,
            {
                "patient_id": patient_id,
                "record_id": record_id,
                "study_uid": study_uid,
                "orthanc_id": orthanc_ids.pop(),
                "modality": first.modality,
                "body_part": first.body_part,
                "study_date": (
                    first.study_date.isoformat() if first.study_date else None
                ),
            },
        )
        status = 201
    db.session.commit()
    body = _serialize_scan(row)
    body["instances_uploaded"] = len(payloads)
    return jsonify(body), status


@imaging_bp.get("/scans")
def list_scans() -> Response:
    """List a patient's studies (staff, or the owning patient)."""
    patient_id = as_int(request.args.get("patient_id"), "patient_id")
    _require_clinical_reader(patient_id)
    scans = db.session.scalars(
        select(Scan)
        .where(Scan.patient_id == patient_id)
        .order_by(Scan.study_date.desc().nulls_last(), Scan.scan_id.desc())
    ).all()
    return jsonify([_serialize_scan(scan) for scan in scans])


@imaging_bp.get("/scans/<int:scan_id>/viewer-token")
def viewer_token(scan_id: int) -> Response:
    """Issue a short-lived viewer cookie for one study and return the OHIF URL."""
    scan = _scan_or_404(scan_id)
    _require_clinical_reader(scan.patient_id)
    actor = current_actor()
    token = issue_viewer_token(actor.user_id, scan.scan_id, scan.study_uid)
    base = str(current_app.config["OHIF_VIEWER_URL"])
    ttl = int(lifetime().total_seconds())
    audit(db.session, "imaging.study.view", f"scan/{scan.scan_id}")
    db.session.commit()
    response = jsonify(
        {
            "viewer_token": token,
            "ohif_url": f"{base}?StudyInstanceUIDs={scan.study_uid}",
            "expires_in": ttl,
        }
    )
    response.set_cookie(
        f"{COOKIE_PREFIX}{scan.scan_id}",
        token,
        max_age=ttl,
        path="/",
        httponly=True,
        secure=bool(current_app.config.get("JWT_COOKIE_SECURE")),
        samesite="Lax",
    )
    return response


@imaging_bp.get("/scans/<int:scan_id>/annotations")
def list_annotations(scan_id: int) -> Response:
    scan = _scan_or_404(scan_id)
    _require_clinical_reader(scan.patient_id)
    items = db.session.scalars(
        select(Annotation)
        .where(Annotation.scan_id == scan.scan_id)
        .order_by(Annotation.created_at, Annotation.annotation_id)
    ).all()
    return jsonify([_row(item) for item in items])


@imaging_bp.post("/scans/<int:scan_id>/annotations")
def create_annotation(scan_id: int) -> tuple[Response, int]:
    _require_staff()
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise ApiError(400, "bad_request", "A JSON object is required.")
    row = record_annotation(
        db.session.connection(), current_actor().user_id, scan_id, payload
    )
    db.session.commit()
    return jsonify(row), 201


# Called by Nginx (auth_request) for every OHIF / DICOMweb request. It uses no
# API access token: only the HttpOnly viewer cookies issued above.
viewer_gateway_bp = Blueprint("viewer_gateway", __name__)
# One viewer session issues hundreds of image requests; the API rate limit
# would cut it off, and each check is a cheap local JWT verification.
limiter.exempt(viewer_gateway_bp)


@viewer_gateway_bp.get("/viewer/authorize")
def authorize_viewer_request() -> tuple[str, int]:
    original = request.headers.get("X-Original-URI", "")
    if not original.startswith("/") or not is_request_allowed(
        original, dict(request.cookies)
    ):
        return "", 403
    return "", 204
