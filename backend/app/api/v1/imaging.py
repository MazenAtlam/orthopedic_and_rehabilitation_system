"""Phase 3 imaging endpoints: F16 upload, F21 viewer access, B2 notes.

The CDSS routes (analyze, cdss-result, review, overlay) live in cdss.py (F23).
"""

from __future__ import annotations

import base64
import binascii
from datetime import datetime, timezone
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
from app.models import Annotation, KeyImage, Patient, Scan, StaffType, UserRole
from app.services.imaging import record_annotation, register_study, staff_identity
from app.services.orders import link_scan_by_accession
from app.services.pacs import inspect_dicom, pacs_client
from app.services.volume import (
    VolumeCache,
    build_volume,
    describe,
    encode,
    quality_report,
)
from app.utils.common import as_int, audit, clean_row, json_numbers

imaging_bp = Blueprint("imaging", __name__)
imaging_bp.before_request(load_actor)

MAX_FILES_PER_UPLOAD = 500
_volumes = VolumeCache()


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
    if scan is None or scan.archived_at is not None:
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
    return json_numbers(
        clean_row({c.name: getattr(model, c.name) for c in model.__table__.columns})
    )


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
    if existing is not None and existing.archived_at is not None:
        raise ApiError(
            409,
            "conflict",
            "This study was removed earlier. Ask an administrator to restore it.",
        )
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
    # PACS broker (4.32): the AccessionNumber in the DICOM header ties the study
    # to its RIS order, which becomes "completed".
    linked = link_scan_by_accession(
        db.session(),
        db.session.get_one(Scan, row["scan_id"]),
        first.accession_number,
        current_actor().user_id,
    )
    db.session.commit()
    _volumes.drop(int(row["scan_id"]))
    body = _serialize_scan(row)
    body["order_id"] = linked.order_id if linked is not None else None
    body["instances_uploaded"] = len(payloads)
    return jsonify(body), status


@imaging_bp.get("/scans")
def list_scans() -> Response:
    """List a patient's studies (staff, or the owning patient)."""
    patient_id = as_int(request.args.get("patient_id"), "patient_id")
    _require_clinical_reader(patient_id)
    scans = db.session.scalars(
        select(Scan)
        .where(Scan.patient_id == patient_id, Scan.archived_at.is_(None))
        .order_by(Scan.study_date.desc().nulls_last(), Scan.scan_id.desc())
    ).all()
    return jsonify([_serialize_scan(scan) for scan in scans])


@imaging_bp.delete("/scans/<int:scan_id>")
def remove_scan(scan_id: int) -> tuple[str, int]:
    """Remove a study from the patient's record (doctors only, C6).

    A soft archive: the study leaves every list, the viewer gate and FHIR,
    while the Orthanc original, CDSS results and the audit trail are kept.
    """
    actor = current_actor()
    if not actor.is_staff or actor.staff_type is not StaffType.doctor:
        raise ApiError(403, "forbidden", "Only doctors can remove imaging studies.")
    scan = _scan_or_404(scan_id)
    scan.archived_by = staff_identity(db.session.connection(), actor.user_id)
    scan.archived_at = datetime.now(timezone.utc)
    audit(db.session, "imaging.study.remove", f"scan/{scan.scan_id}")
    db.session.commit()
    _volumes.drop(scan.scan_id)
    return "", 204


def _volume_for(scan_id: int):  # type: ignore[no-untyped-def]
    scan = _scan_or_404(scan_id)
    _require_clinical_reader(scan.patient_id)
    orthanc_id = scan.orthanc_id
    return scan, _volumes.get(
        scan.scan_id, lambda: build_volume(pacs_client(), orthanc_id)
    )


@imaging_bp.get("/scans/<int:scan_id>/series")
def scan_series(scan_id: int) -> Response:
    """DICOM hierarchy, metadata, voxel spacing and display defaults (4.27, 4.28)."""
    scan, volume = _volume_for(scan_id)
    audit(db.session, "imaging.study.lab", f"scan/{scan.scan_id}")
    db.session.commit()
    body = describe(volume)
    if not current_actor().is_staff:
        body.pop("equipment", None)
    return jsonify(body)


@imaging_bp.get("/scans/<int:scan_id>/volume.bin")
def scan_volume(scan_id: int) -> Response:
    """Voxel grid for client-side MPR, filters, measurements and 3D rendering."""
    _scan, volume = _volume_for(scan_id)
    response = Response(encode(volume), mimetype="application/octet-stream")
    response.headers["Cache-Control"] = "private, max-age=600"
    return response


def _segmentation(scan_id: int):  # type: ignore[no-untyped-def]
    from app.services.segmentation import segment_bone

    _require_staff()
    scan, volume = _volume_for(scan_id)
    raw = request.args.get("threshold")
    try:
        threshold = float(raw) if raw not in (None, "") else None
    except ValueError as exc:
        raise ApiError(422, "validation_error", "threshold must be a number.") from exc
    mask, summary = segment_bone(volume, threshold)
    return scan, volume, mask, summary


@imaging_bp.get("/scans/<int:scan_id>/segmentation")
def scan_segmentation(scan_id: int) -> Response:
    """Bone segmentation summary (bonus B2.1)."""
    scan, _volume, _mask, summary = _segmentation(scan_id)
    audit(db.session, "imaging.segmentation", f"scan/{scan.scan_id}")
    db.session.commit()
    return jsonify(summary)


@imaging_bp.get("/scans/<int:scan_id>/segmentation.bin")
def scan_segmentation_mask(scan_id: int) -> Response:
    """Bone mask, one byte per voxel on the volume.bin grid, for overlays."""
    _scan, _volume, mask, _summary = _segmentation(scan_id)
    return Response(mask.astype("u1").tobytes(), mimetype="application/octet-stream")


@imaging_bp.get("/scans/<int:scan_id>/bone.stl")
def scan_bone_stl(scan_id: int) -> Response:
    """3D bone model for printing or CAD (bonus B2.2), in millimetres."""
    from app.services.segmentation import mask_to_stl

    scan, volume, mask, _summary = _segmentation(scan_id)
    audit(db.session, "imaging.stl_export", f"scan/{scan.scan_id}")
    db.session.commit()
    response = Response(mask_to_stl(mask, volume.spacing), mimetype="model/stl")
    response.headers["Content-Disposition"] = (
        f'attachment; filename="scan-{scan.scan_id}-bone.stl"'
    )
    return response


@imaging_bp.get("/scans/<int:scan_id>/qc")
def scan_quality(scan_id: int) -> Response:
    """DICOM quality control report (bonus B2.6)."""
    _require_staff()
    _scan, volume = _volume_for(scan_id)
    return jsonify(quality_report(volume))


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
    return jsonify(json_numbers(row)), 201


def _own_annotation(annotation_id: int) -> Annotation:
    """Staff may change only annotations they made; AI boxes stay read-only."""
    _require_staff()
    item = db.session.get(Annotation, annotation_id)
    if item is None:
        raise ApiError(404, "not_found", "Annotation not found.")
    _scan_or_404(item.scan_id)
    author = staff_identity(db.session.connection(), current_actor().user_id)
    if item.created_by != author or item.type.value == "bbox":
        raise ApiError(403, "forbidden", "You can change only your own measurements.")
    return item


@imaging_bp.patch("/annotations/<int:annotation_id>")
def update_annotation(annotation_id: int) -> Response:
    """Edit a measurement's note or label (SB2 edit)."""
    item = _own_annotation(annotation_id)
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or "note" not in payload:
        raise ApiError(422, "value", "Send the new note.")
    note = payload.get("note")
    if note is not None and (not isinstance(note, str) or len(note) > 2000):
        raise ApiError(422, "value", "note must be text up to 2000 characters.")
    item.note = note.strip() or None if isinstance(note, str) else None
    audit(db.session, "imaging.annotation.update", f"annotation/{annotation_id}")
    db.session.commit()
    return jsonify(_row(item))


@imaging_bp.delete("/annotations/<int:annotation_id>")
def delete_annotation(annotation_id: int) -> tuple[str, int]:
    """Delete one of your own measurements (SB2 delete)."""
    item = _own_annotation(annotation_id)
    db.session.delete(item)
    audit(db.session, "imaging.annotation.delete", f"annotation/{annotation_id}")
    db.session.commit()
    return "", 204


MAX_KEY_IMAGE_BYTES = 8 * 1024 * 1024
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _key_image_row(item: KeyImage) -> dict[str, Any]:
    return json_numbers(
        clean_row(
            {
                "key_image_id": item.key_image_id,
                "scan_id": item.scan_id,
                "record_id": item.record_id,
                "created_by": item.created_by,
                "title": item.title,
                "note": item.note,
                "created_at": item.created_at,
                "size_bytes": len(item.image_png),
                "image_url": f"/api/v1/key-images/{item.key_image_id}/image",
            }
        )
    )


def _decode_png(raw: Any) -> bytes:
    if not isinstance(raw, str) or not raw:
        raise ApiError(422, "value", "image must be a PNG data URL.")
    if raw.startswith("data:"):
        header, _, raw = raw.partition(",")
        if header != "data:image/png;base64":
            raise ApiError(422, "value", "image must be a PNG data URL.")
    if len(raw) > MAX_KEY_IMAGE_BYTES * 4 // 3 + 4:
        raise ApiError(422, "value", "The image is larger than 8 MB.")
    try:
        data = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        raise ApiError(422, "value", "image is not valid base64.") from None
    if not data.startswith(PNG_SIGNATURE):
        raise ApiError(422, "value", "image must be a PNG file.")
    return data


@imaging_bp.get("/scans/<int:scan_id>/key-images")
def list_key_images(scan_id: int) -> Response:
    """Annotated images saved on a study (staff, or the owning patient)."""
    scan = _scan_or_404(scan_id)
    _require_clinical_reader(scan.patient_id)
    items = db.session.scalars(
        select(KeyImage)
        .where(KeyImage.scan_id == scan.scan_id)
        .order_by(KeyImage.created_at.desc(), KeyImage.key_image_id.desc())
    ).all()
    return jsonify([_key_image_row(item) for item in items])


@imaging_bp.post("/scans/<int:scan_id>/key-images")
def create_key_image(scan_id: int) -> tuple[Response, int]:
    """Save the annotated viewer image into the patient record (staff only)."""
    _require_staff()
    scan = _scan_or_404(scan_id)
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise ApiError(400, "bad_request", "A JSON object is required.")
    png = _decode_png(payload.get("image"))
    title = payload.get("title")
    title = title.strip() if isinstance(title, str) else ""
    if not title:
        title = f"Annotated {scan.modality or 'image'} study #{scan.scan_id}"
    if len(title) > 150:
        raise ApiError(422, "value", "title must be at most 150 characters.")
    note = payload.get("note")
    if note is not None and (not isinstance(note, str) or len(note) > 2000):
        raise ApiError(422, "value", "note must be text up to 2000 characters.")
    item = KeyImage(
        scan_id=scan.scan_id,
        record_id=scan.record_id,
        created_by=staff_identity(db.session.connection(), current_actor().user_id),
        title=title,
        note=(note.strip() or None) if isinstance(note, str) else None,
        image_png=png,
    )
    db.session.add(item)
    db.session.flush()
    audit(db.session, "imaging.key_image.create", f"key_image/{item.key_image_id}")
    db.session.commit()
    return jsonify(_key_image_row(item)), 201


@imaging_bp.get("/key-images/<int:key_image_id>/image")
def key_image_png(key_image_id: int) -> Response:
    item = db.session.get(KeyImage, key_image_id)
    if item is None:
        raise ApiError(404, "not_found", "Image not found.")
    scan = _scan_or_404(item.scan_id)
    _require_clinical_reader(scan.patient_id)
    audit(db.session, "imaging.key_image.view", f"key_image/{key_image_id}")
    db.session.commit()
    return Response(
        item.image_png,
        mimetype="image/png",
        headers={"Cache-Control": "private, no-store"},
    )


@imaging_bp.delete("/key-images/<int:key_image_id>")
def delete_key_image(key_image_id: int) -> tuple[str, int]:
    """Remove a saved image you created (staff)."""
    _require_staff()
    item = db.session.get(KeyImage, key_image_id)
    if item is None:
        raise ApiError(404, "not_found", "Image not found.")
    if item.created_by != staff_identity(
        db.session.connection(), current_actor().user_id
    ):
        raise ApiError(403, "forbidden", "You can remove only images you saved.")
    db.session.delete(item)
    audit(db.session, "imaging.key_image.delete", f"key_image/{key_image_id}")
    db.session.commit()
    return "", 204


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
