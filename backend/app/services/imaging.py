"""PostgreSQL write functions for the team PACS, CDSS and annotation adapters."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

import simplejson
from sqlalchemy import JSON, Text, cast, insert, literal, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection

from app.models import (
    Annotation,
    AnnotationType,
    CdssResult,
    MedicalRecord,
    Patient,
    ReviewStatus,
    Scan,
    Staff,
    User,
    UserRole,
)
from app.utils.common import ApiError, as_date, as_int, as_text, audit, clean_row

UID = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*))+")
MODEL_VERSION_RE = re.compile(r"^[A-Za-z0-9.-]{1,50}$")
ANNOTATION_TYPES = (
    "arrow",
    "length",
    "angle",
    "note",
    "bbox",
    "area",
    "rectangle",
    "ellipse",
    "freehand",
)
DETECTION_KEYS = frozenset({"label", "confidence", "x", "y", "w", "h"})
BBOX_REQUIRED_KEYS = frozenset({"x", "y", "w", "h"})
MAX_DETECTIONS = 100
FLOAT_TOL = 1e-6
JSON_VARIANT = JSON().with_variant(JSONB(), "postgresql")


def _json_value(connection: Connection, data: Any) -> Any:
    """Encode a JSON payload deterministically for PostgreSQL JSONB or SQLite JSON."""
    encoded = simplejson.dumps(
        data, allow_nan=False, use_decimal=True, ensure_ascii=False
    )
    if connection.dialect.name == "postgresql":
        return cast(literal(encoded, type_=Text()), JSONB)
    return simplejson.loads(encoded)


def _as_unit_float(value: Any, name: str, *, positive: bool = False) -> float:
    if type(value) not in (int, float, Decimal):
        raise ApiError(422, "value", f"{name} must be a finite number from 0 to 1.")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ApiError(422, "value", f"{name} must be a finite number from 0 to 1.")
        number = float(value)
    else:
        number = float(value)
    if not math.isfinite(number):
        raise ApiError(422, "value", f"{name} must be a finite number from 0 to 1.")
    if positive:
        if not 0 < number <= 1:
            raise ApiError(
                422, "value", f"{name} must be greater than 0 and at most 1."
            )
    elif not 0 <= number <= 1:
        raise ApiError(422, "value", f"{name} must be a number from 0 to 1.")
    return number


def _validate_bbox_coords(
    item: Mapping[str, Any], prefix: str = "box"
) -> dict[str, float]:
    x = _as_unit_float(item.get("x"), f"{prefix}.x")
    y = _as_unit_float(item.get("y"), f"{prefix}.y")
    w = _as_unit_float(item.get("w"), f"{prefix}.w", positive=True)
    h = _as_unit_float(item.get("h"), f"{prefix}.h", positive=True)
    if x + w > 1.0 + FLOAT_TOL:
        raise ApiError(422, "value", f"{prefix}.x + {prefix}.w must not exceed 1.")
    if y + h > 1.0 + FLOAT_TOL:
        raise ApiError(422, "value", f"{prefix}.y + {prefix}.h must not exceed 1.")
    return {"x": x, "y": y, "w": w, "h": h}


def _expected_finding(count: int) -> str:
    if count == 0:
        return "No fracture detected"
    noun = "region" if count == 1 else "regions"
    return f"Possible fracture ({count} {noun})"


def _validate_detections(raw: Any) -> list[dict[str, Any]]:
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        raise ApiError(422, "value", "detections must be a JSON array.")
    if len(raw) > MAX_DETECTIONS:
        raise ApiError(
            422, "value", f"detections must contain at most {MAX_DETECTIONS} boxes."
        )
    cleaned: list[dict[str, Any]] = []
    for index, item in enumerate(raw):
        prefix = f"detections[{index}]"
        if not isinstance(item, Mapping):
            raise ApiError(422, "value", f"{prefix} must be a JSON object.")
        if set(item.keys()) != DETECTION_KEYS:
            raise ApiError(
                422,
                "value",
                f"{prefix} must contain exactly label, confidence, x, y, w, and h.",
            )
        label = item.get("label")
        if label != "fracture":
            raise ApiError(422, "value", f"{prefix}.label must be 'fracture'.")
        conf = _as_unit_float(item.get("confidence"), f"{prefix}.confidence")
        coords = _validate_bbox_coords(item, prefix)
        cleaned.append(
            {
                "label": "fracture",
                "confidence": conf,
                **coords,
            }
        )
    return cleaned


def _validate_dimensions(
    raw_width: Any, raw_height: Any
) -> tuple[int | None, int | None]:
    if raw_width is None and raw_height is None:
        return None, None
    if raw_width is None or raw_height is None:
        raise ApiError(
            422,
            "value",
            "image_width and image_height must be provided together.",
        )
    width = as_int(raw_width, "image_width", maximum=65535)
    height = as_int(raw_height, "image_height", maximum=65535)
    return width, height


def staff_identity(connection: Connection, actor_user_id: int) -> int:
    identity = connection.scalar(
        select(Staff.staff_id)
        .select_from(Staff)
        .join(User, Staff.user_id == User.user_id)
        .where(
            User.user_id == actor_user_id,
            User.is_active.is_(True),
            User.role == UserRole.staff,
        )
    )
    if identity is None:
        raise ApiError(403, "forbidden", "An active staff account is required.")
    return int(identity)


def register_study(
    connection: Connection, actor_user_id: int, payload: Mapping[str, Any]
) -> dict[str, Any]:
    uploader = staff_identity(connection, actor_user_id)
    patient_id = as_int(payload.get("patient_id"), "patient_id")
    record_id = payload.get("record_id")
    if record_id is not None:
        record_id = as_int(record_id, "record_id")
        if (
            connection.scalar(
                select(MedicalRecord.record_id).where(
                    MedicalRecord.record_id == record_id,
                    MedicalRecord.patient_id == patient_id,
                )
            )
            is None
        ):
            raise ApiError(
                422, "value", "The visit must belong to the selected patient."
            )
    elif (
        connection.scalar(
            select(Patient.patient_id).where(Patient.patient_id == patient_id)
        )
        is None
    ):
        raise ApiError(404, "not-found", "Patient not found.")

    study_uid = as_text(payload.get("study_uid"), "study_uid", maximum=64)
    if not UID.fullmatch(study_uid):
        raise ApiError(422, "value", "study_uid must be a DICOM UID.")
    study_date = payload.get("study_date")
    values = {
        "patient_id": patient_id,
        "record_id": record_id,
        "study_uid": study_uid,
        "orthanc_id": as_text(payload.get("orthanc_id"), "orthanc_id", maximum=64),
        "modality": as_text(
            payload.get("modality"), "modality", maximum=10, optional=True
        ),
        "body_part": as_text(
            payload.get("body_part"), "body_part", maximum=50, optional=True
        ),
        "study_date": (
            as_date(study_date, "study_date") if study_date is not None else None
        ),
    }
    if connection.dialect.name == "postgresql":
        row = (
            connection.execute(
                pg_insert(Scan)
                .values(
                    **values,
                    uploaded_by=uploader,
                )
                .on_conflict_do_nothing(index_elements=[Scan.study_uid])
                .returning(Scan.__table__)
            )
            .mappings()
            .one_or_none()
        )
    else:
        existing_row = (
            connection.execute(
                select(Scan.__table__).where(Scan.study_uid == study_uid)
            )
            .mappings()
            .one_or_none()
        )
        if existing_row is None:
            row = (
                connection.execute(
                    insert(Scan)
                    .values(**values, uploaded_by=uploader)
                    .returning(Scan.__table__)
                )
                .mappings()
                .one()
            )
        else:
            row = None

    if row is not None:
        cleaned = clean_row(row)
        audit(
            connection,
            "imaging.study.register",
            f"scan/{cleaned['scan_id']}",
            actor_user_id,
        )
        return cleaned

    existing = clean_row(
        connection.execute(select(Scan.__table__).where(Scan.study_uid == study_uid))
        .mappings()
        .one()
    )
    if any(existing[key] != value for key, value in values.items()):
        raise ApiError(
            409,
            "conflict",
            "This DICOM study UID is already registered with different metadata.",
        )
    return existing


def existing_scan(connection: Connection, scan_id: int) -> int:
    scan_id = as_int(scan_id, "scan_id")
    if (
        connection.scalar(
            select(Scan.scan_id).where(
                Scan.scan_id == scan_id, Scan.archived_at.is_(None)
            )
        )
        is None
    ):
        raise ApiError(404, "not-found", "Study not found.")
    return scan_id


def record_cdss_result(
    connection: Connection, actor_user_id: int, scan_id: int, payload: Mapping[str, Any]
) -> dict[str, Any]:
    staff_identity(connection, actor_user_id)
    scan_id = existing_scan(connection, scan_id)

    model_version = as_text(payload.get("model_version"), "model_version", maximum=50)
    if not MODEL_VERSION_RE.fullmatch(model_version):
        raise ApiError(
            422,
            "value",
            "model_version may contain only letters, digits, dots, and hyphens.",
        )

    detections = _validate_detections(payload.get("detections"))
    image_width, image_height = _validate_dimensions(
        payload.get("image_width"), payload.get("image_height")
    )

    raw_confidence = payload.get("confidence")
    confidence: float | None
    if not detections:
        if raw_confidence is not None:
            raise ApiError(
                422,
                "value",
                "confidence must be null when detections is empty.",
            )
        confidence = None
    else:
        if raw_confidence is None:
            raise ApiError(
                422,
                "value",
                "confidence is required when detections are present.",
            )
        confidence = _as_unit_float(raw_confidence, "confidence")
        max_conf = max(box["confidence"] for box in detections)
        if abs(confidence - max_conf) > FLOAT_TOL:
            raise ApiError(
                422,
                "value",
                "confidence must equal the maximum detection confidence.",
            )

    finding = as_text(payload.get("finding"), "finding", maximum=150)
    count = len(detections)
    expected = _expected_finding(count)
    if model_version.startswith("ortho-rules-"):
        region = "region" if count == 1 else "regions"
        expected = (
            f"{count} image {region} flagged for review"
            if count
            else "No region flagged by the image rules"
        )
    if finding != expected:
        raise ApiError(
            422,
            "value",
            f"finding must be '{expected}' for {len(detections)} detection(s).",
        )

    row = clean_row(
        connection.execute(
            insert(CdssResult)
            .values(
                scan_id=scan_id,
                model_version=model_version,
                finding=finding,
                confidence=confidence,
                detections=_json_value(connection, detections),
                image_width=image_width,
                image_height=image_height,
                report_text=as_text(
                    payload.get("report_text"),
                    "report_text",
                    maximum=10000,
                    optional=True,
                ),
                review_status=ReviewStatus.pending,
            )
            .returning(CdssResult.__table__)
        )
        .mappings()
        .one()
    )
    audit(
        connection,
        "imaging.result.record",
        f"cdss_result/{row['result_id']}",
        actor_user_id,
    )
    return row


def review_cdss_result(
    connection: Connection, actor_user_id: int, result_id: int, decision: str
) -> dict[str, Any]:
    reviewer = staff_identity(connection, actor_user_id)
    result_id = as_int(result_id, "result_id")
    if decision not in ("accepted", "rejected"):
        raise ApiError(422, "value", "decision must be accepted or rejected.")

    query = CdssResult.result_id == result_id
    if connection.scalar(select(CdssResult.result_id).where(query)) is None:
        raise ApiError(404, "not-found", "Result not found.")

    # Plan C3: only a pending result can be reviewed, and two simultaneous
    # reviews must not both succeed. The status check is part of the UPDATE
    # itself, so the database decides atomically: the second writer matches
    # no row (PostgreSQL re-checks the WHERE after the first commits) and
    # gets 409. Repeating the same decision is a double review too.
    updated_row = (
        connection.execute(
            update(CdssResult)
            .where(query, CdssResult.review_status == ReviewStatus.pending)
            .values(
                review_status=ReviewStatus(decision),
                reviewed_by=reviewer,
            )
            .returning(CdssResult.__table__)
        )
        .mappings()
        .one_or_none()
    )
    if updated_row is None:
        raise ApiError(409, "conflict", "This result has already been reviewed.")
    updated = clean_row(updated_row)

    if decision == "accepted":
        boxes = updated.get("detections") or []
        for box in boxes:
            annotation_data = {
                "x": box["x"],
                "y": box["y"],
                "w": box["w"],
                "h": box["h"],
                "label": box["label"],
                "confidence": box["confidence"],
                "source": "cdss",
                "result_id": result_id,
                "model_version": updated["model_version"],
            }
            connection.execute(
                insert(Annotation).values(
                    scan_id=updated["scan_id"],
                    created_by=reviewer,
                    type=AnnotationType.bbox,
                    data=_json_value(connection, annotation_data),
                )
            )

    audit(
        connection,
        f"imaging.result.{decision}",
        f"cdss_result/{result_id}",
        actor_user_id,
    )
    return updated


def record_annotation(
    connection: Connection, actor_user_id: int, scan_id: int, payload: Mapping[str, Any]
) -> dict[str, Any]:
    author = staff_identity(connection, actor_user_id)
    scan_id = existing_scan(connection, scan_id)
    kind = payload.get("type")
    if kind not in ANNOTATION_TYPES:
        raise ApiError(
            422,
            "value",
            "type must be one of: " + ", ".join(ANNOTATION_TYPES) + ".",
        )
    data = payload.get("data")
    if not isinstance(data, dict):
        raise ApiError(422, "value", "data must be a JSON object.")
    points = data.get("points")
    if points is not None and not (
        isinstance(points, list)
        and len(points) <= 2000
        and all(
            isinstance(p, list)
            and len(p) == 2
            and all(
                isinstance(v, (int, float, Decimal)) and not isinstance(v, bool)
                for v in p
            )
            for p in points
        )
    ):
        raise ApiError(422, "value", "data.points must be a list of [x, y] numbers.")
    if kind == "bbox":
        if not BBOX_REQUIRED_KEYS.issubset(data.keys()):
            raise ApiError(
                422, "value", "bbox annotation data must include x, y, w, and h."
            )
        _validate_bbox_coords(data, "data")
        if "confidence" in data and data["confidence"] is not None:
            _as_unit_float(data["confidence"], "data.confidence")
    try:
        encoded = simplejson.dumps(
            data, allow_nan=False, use_decimal=True, ensure_ascii=False
        )
        if len(encoded.encode("utf-8")) > 65536 or "\\u0000" in encoded:
            raise ValueError
    except (TypeError, ValueError, RecursionError):
        raise ApiError(
            422, "value", "data must contain valid JSON up to 64 KiB."
        ) from None

    stored_data: Any = (
        cast(literal(encoded, type_=Text()), JSONB)
        if connection.dialect.name == "postgresql"
        else simplejson.loads(encoded)
    )
    row = clean_row(
        connection.execute(
            insert(Annotation)
            .values(
                scan_id=scan_id,
                created_by=author,
                type=AnnotationType(kind),
                data=stored_data,
                note=as_text(payload.get("note"), "note", maximum=2000, optional=True),
            )
            .returning(Annotation.__table__)
        )
        .mappings()
        .one()
    )
    audit(
        connection,
        "imaging.annotation.record",
        f"annotation/{row['annotation_id']}",
        actor_user_id,
    )
    return row
