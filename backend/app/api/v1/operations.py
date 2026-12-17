"""Operations: storage consistency (B3.5), smart waiting list (B4.1),
what-if scheduling (B4.2) and the AI model evaluation report (B2.5)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flask import Blueprint, Response, jsonify, request
from sqlalchemy import select

from app.auth import load_actor, require_roles
from app.errors import ApiError
from app.extensions import db
from app.models import Scan, UserRole
from app.services.pacs import pacs_client
from app.services.scheduling import LIMITS, simulate, waiting_list
from app.utils.common import audit

operations_bp = Blueprint("operations", __name__)
operations_bp.before_request(load_actor)


def consistency_report(
    scans: list[Scan], studies: list[dict[str, Any]]
) -> dict[str, Any]:
    """Compare registered studies with what the PACS really stores."""
    by_id = {s["id"]: s for s in studies}
    referenced = {scan.orthanc_id for scan in scans}
    missing, mismatched, empty = [], [], []
    for scan in scans:
        study = by_id.get(scan.orthanc_id)
        item = {
            "scan_id": scan.scan_id,
            "patient_id": scan.patient_id,
            "study_uid": scan.study_uid,
        }
        if study is None:
            missing.append(item)
        elif study.get("study_uid") and study["study_uid"] != scan.study_uid:
            mismatched.append(item | {"pacs_study_uid": study["study_uid"]})
        elif study.get("instances", 0) == 0:
            empty.append(item)
    orphans = [
        {
            "orthanc_id": s["id"],
            "study_uid": s.get("study_uid"),
            "instances": s.get("instances", 0),
        }
        for s in studies
        if s["id"] not in referenced
    ]
    problems = len(missing) + len(mismatched) + len(empty)
    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "database_studies": len(scans),
        "pacs_studies": len(studies),
        "consistent": problems == 0 and not orphans,
        "missing_in_pacs": missing,
        "uid_mismatch": mismatched,
        "empty_in_pacs": empty,
        "orphans_in_pacs": orphans,
    }


@operations_bp.get("/admin/storage-consistency")
@require_roles(UserRole.admin)
def storage_consistency() -> Response:
    client = pacs_client()
    if not hasattr(client, "list_studies"):
        raise ApiError(501, "not_supported", "This PACS client cannot list studies.")
    studies = client.list_studies()
    scans = list(db.session.scalars(select(Scan).order_by(Scan.scan_id)))
    report = consistency_report(scans, studies)
    audit(db.session, "storage.consistency", "pacs")
    db.session.commit()
    return jsonify(report)


@operations_bp.get("/scheduling/waiting-list")
@require_roles(UserRole.admin, UserRole.staff)
def smart_waiting_list() -> Response:
    return jsonify(waiting_list(db.session()))


@operations_bp.post("/scheduling/simulate")
@require_roles(UserRole.admin, UserRole.staff)
def what_if() -> Response:
    payload = request.get_json(silent=True) or {}
    params, errors = {}, []
    defaults = {"backlog": len(waiting_list(db.session())), "no_show_rate": 0.1}
    for name, (low, high) in LIMITS.items():
        raw = payload.get(name, defaults.get(name))
        kind = float if isinstance(low, float) else int
        try:
            if raw is None:
                raise ValueError
            value = kind(raw)
        except (TypeError, ValueError):
            errors.append(
                {"field": name, "message": "Required number.", "code": "required"}
            )
            continue
        if not low <= value <= high:
            errors.append(
                {
                    "field": name,
                    "message": f"Must be {low}-{high}.",
                    "code": "out_of_range",
                }
            )
        params[name] = value
    if errors:
        raise ApiError(422, "validation_error", "Check the simulation inputs.", errors)
    return jsonify(simulate(params) | {"inputs": params})


MODEL_REPORT = Path(__file__).resolve().parents[2] / "data" / "model_evaluation.json"


@operations_bp.get("/ai/model-evaluation")
@require_roles(UserRole.admin, UserRole.staff)
def model_evaluation() -> Response:
    """Held-out test metrics of the fracture detector (FracAtlas test split)."""
    report = json.loads(MODEL_REPORT.read_text(encoding="utf-8"))
    report["dataset"] = (
        "FracAtlas (Abedeen et al., 2023, Scientific Data 10:521, "
        "doi:10.1038/s41597-023-02432-4)"
    )
    return jsonify(report)
