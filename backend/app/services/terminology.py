"""SNOMED CT → WHO ICD-10 coding with map groups and rules (SB1.6-SB1.12).

Map evaluation follows the SNOMED CT to ICD-10 map structure: rules are
grouped (``map_group``); inside a group they are tried in ``map_priority``
order and the first applicable rule wins. A group whose winning rule has a
target code is *required*; a winning rule without a target either means "no
code needed" (advice says so) or "not enough information" (the case stays
pending). Only codes a clinician confirms are assigned.

IMPORTANT: the bundled release is FICTIONAL (concepts DEMO-*, codes TEST-*).
It exercises the software only. Licensed SNOMED CT content is not included.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import (
    CodingStatus,
    DiagnosisIcd10,
    EncounterDiagnosis,
    Icd10Code,
    Icd10MapRule,
    Invoice,
    ReleaseStatus,
    SnomedConcept,
    TerminologyRelease,
)

FICTIONAL_CATEGORY = "FICTIONAL TEST CODES (not WHO ICD-10)"

DEMO_RELEASE: dict[str, Any] = {
    "name": "HCIS fictional SNOMED-to-ICD-10 demo",
    "version": "2026-12-demo",
    "fictional": True,
    "notes": (
        "Invented concepts and codes for testing the "
        "workflow only. Replace with the licensed subset."
    ),
    "codes": [
        {"code": f"TEST-{n}", "description": f"Fictional test code {n}"}
        for n in range(1, 7)
    ],
    "concepts": [
        {
            "concept_id": "DEMO-A",
            "term": "Fictional disorder A (single match)",
            "semantic_tag": "disorder",
        },
        {
            "concept_id": "DEMO-B",
            "term": "Fictional disorder B (alternatives)",
            "semantic_tag": "disorder",
        },
        {
            "concept_id": "DEMO-C",
            "term": "Fictional disorder C (two required codes)",
            "semantic_tag": "disorder",
        },
        {
            "concept_id": "DEMO-D",
            "term": "Fictional disorder D (no suitable match)",
            "semantic_tag": "disorder",
        },
        {
            "concept_id": "DEMO-X1",
            "term": "Fictional context X1 (selects TEST-2)",
            "semantic_tag": "qualifier value",
        },
        {
            "concept_id": "DEMO-X2",
            "term": "Fictional context X2 (selects TEST-3)",
            "semantic_tag": "qualifier value",
        },
    ],
    "rules": [
        {
            "concept": "DEMO-A",
            "group": 1,
            "priority": 1,
            "rule": "TRUE",
            "advice": "ALWAYS TEST-1",
            "target": "TEST-1",
        },
        {
            "concept": "DEMO-B",
            "group": 1,
            "priority": 1,
            "rule": "IFA DEMO-X1 | Fictional context X1",
            "advice": "IF FICTIONAL CONTEXT X1 CHOOSE TEST-2",
            "target": "TEST-2",
        },
        {
            "concept": "DEMO-B",
            "group": 1,
            "priority": 2,
            "rule": "IFA DEMO-X2 | Fictional context X2",
            "advice": "IF FICTIONAL CONTEXT X2 CHOOSE TEST-3",
            "target": "TEST-3",
        },
        {
            "concept": "DEMO-B",
            "group": 1,
            "priority": 3,
            "rule": "OTHERWISE TRUE",
            "advice": "ALWAYS TEST-2 OR TEST-3 | RECORD CONTEXT X1 OR X2 TO CHOOSE",
            "target": None,
        },
        {
            "concept": "DEMO-C",
            "group": 1,
            "priority": 1,
            "rule": "TRUE",
            "advice": "ALWAYS TEST-4",
            "target": "TEST-4",
        },
        {
            "concept": "DEMO-C",
            "group": 2,
            "priority": 1,
            "rule": "TRUE",
            "advice": "ALWAYS TEST-5 | SECOND REQUIRED CODE",
            "target": "TEST-5",
        },
    ],
}

_IFA = re.compile(r"^IFA\s+([A-Za-z0-9-]+)\s*(\|.*)?$")
_AGE = re.compile(r"^IFA\s+AGE\s*(>=|<=|<|>)\s*(\d+)$")


@dataclass
class GroupResult:
    group: int
    target: str | None
    advice: str | None
    rule_id: int | None
    rule: str | None
    alternatives: list[str] = field(default_factory=list)
    needs_information: bool = False

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def rule_applies(rule: str, context: set[str], age: int | None) -> bool | None:
    """True/False, or None when the rule type is not supported (goes to review)."""
    text = rule.strip().upper()
    if text in ("TRUE", "OTHERWISE TRUE"):
        return True
    age_match = _AGE.match(text)
    if age_match:
        if age is None:
            return False
        op, value = age_match.group(1), int(age_match.group(2))
        return {
            ">=": age >= value,
            "<=": age <= value,
            "<": age < value,
            ">": age > value,
        }[op]
    match = _IFA.match(rule.strip())
    if match:
        return match.group(1) in context
    return None


def evaluate(
    session: Session, release_id: int, concept: str, context: set[str], age: int | None
) -> list[GroupResult]:
    rules = session.scalars(
        select(Icd10MapRule)
        .where(
            Icd10MapRule.release_id == release_id,
            Icd10MapRule.snomed_concept == concept,
        )
        .order_by(Icd10MapRule.map_group, Icd10MapRule.map_priority)
    ).all()
    groups: dict[int, list[Icd10MapRule]] = {}
    for r in rules:
        groups.setdefault(r.map_group, []).append(r)
    results = []
    for group, items in groups.items():
        alternatives = [r.map_target for r in items if r.map_target]
        chosen: GroupResult | None = None
        for r in items:
            applies = rule_applies(r.map_rule, context, age)
            if applies is None:
                chosen = GroupResult(
                    group,
                    None,
                    f"Unsupported map rule: {r.map_rule}",
                    r.rule_id,
                    r.map_rule,
                    alternatives,
                    True,
                )
                break
            if applies:
                needs_info = (
                    r.map_target is None
                    and "OTHERWISE" in r.map_rule.upper()
                    and len(alternatives) > 0
                )
                chosen = GroupResult(
                    group,
                    r.map_target,
                    r.map_advice,
                    r.rule_id,
                    r.map_rule,
                    alternatives,
                    needs_info,
                )
                break
        results.append(
            chosen
            or GroupResult(
                group, None, "No rule applies.", None, None, alternatives, True
            )
        )
    return results


def active_release(session: Session) -> TerminologyRelease:
    release = session.scalar(
        select(TerminologyRelease).where(
            TerminologyRelease.status == ReleaseStatus.active
        )
    )
    if release is None:
        raise ApiError(409, "no_active_release", "No terminology release is active.")
    return release


def search(session: Session, text: str, limit: int = 20) -> list[SnomedConcept]:
    release = active_release(session)
    pattern = f"%{text.strip()}%"
    return list(
        session.scalars(
            select(SnomedConcept)
            .where(
                SnomedConcept.release_id == release.release_id,
                SnomedConcept.active.is_(True),
                or_(
                    SnomedConcept.term.ilike(pattern),
                    SnomedConcept.concept_id.ilike(pattern),
                ),
            )
            .order_by(SnomedConcept.concept_id)
            .limit(limit)
        )
    )


# ---------------------------------------------------------------- import / activation


def validate_release(data: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["The release must be a JSON object."]
    for key in ("name", "version", "concepts", "rules"):
        if key not in data:
            errors.append(f"Missing '{key}'.")
    if errors:
        return errors
    concepts = data.get("concepts") or []
    ids = [c.get("concept_id") for c in concepts if isinstance(c, dict)]
    if len(ids) != len(set(ids)) or not all(isinstance(i, str) and i for i in ids):
        errors.append("Concept identifiers must be present and unique.")
    codes = {c.get("code") for c in data.get("codes") or [] if isinstance(c, dict)}
    seen: set[tuple[str, int, int]] = set()
    for index, r in enumerate(data.get("rules") or [], start=1):
        if not isinstance(r, dict):
            errors.append(f"Rule {index} is not an object.")
            continue
        if r.get("concept") not in ids:
            errors.append(
                f"Rule {index} refers to unknown concept {r.get('concept')!r}."
            )
        rule_key = (r.get("concept"), r.get("group"), r.get("priority"))
        if rule_key in seen:
            errors.append(
                (
                    f"Rule {index} repeats group {r.get('group')} "
                    f"priority {r.get('priority')}."
                )
            )
        seen.add(rule_key)  # type: ignore[arg-type]
        if not isinstance(r.get("group"), int) or not isinstance(
            r.get("priority"), int
        ):
            errors.append(f"Rule {index} needs integer group and priority.")
        if not isinstance(r.get("rule"), str) or not r["rule"].strip():
            errors.append(f"Rule {index} has no rule text.")
        target = r.get("target")
        if target is not None and target not in codes:
            errors.append(
                f"Rule {index} target {target!r} is not in this release's code list."
            )
    return errors


def import_release(
    session: Session, data: Any, *, activate: bool = False
) -> TerminologyRelease:
    """Stage a release (validated first); a broken file changes nothing."""
    errors = validate_release(data)
    if errors:
        raise ApiError(422, "invalid_release", "; ".join(errors[:10]))
    existing = session.scalar(
        select(TerminologyRelease).where(
            TerminologyRelease.name == data["name"],
            TerminologyRelease.version == data["version"],
        )
    )
    if existing is not None:
        return existing  # importing the same release twice is a no-op
    release = TerminologyRelease(
        name=data["name"],
        version=data["version"],
        fictional=bool(data.get("fictional", False)),
        notes=data.get("notes"),
    )
    session.add(release)
    session.flush()
    category = FICTIONAL_CATEGORY if release.fictional else "Imported release codes"
    for code in data.get("codes") or []:
        if session.get(Icd10Code, code["code"]) is None:
            session.add(
                Icd10Code(
                    code=code["code"],
                    description=code["description"],
                    category=category,
                )
            )
    for c in data["concepts"]:
        session.add(
            SnomedConcept(
                release_id=release.release_id,
                concept_id=c["concept_id"],
                term=c["term"],
                semantic_tag=c.get("semantic_tag"),
                active=c.get("active", True),
            )
        )
    for r in data["rules"]:
        session.add(
            Icd10MapRule(
                release_id=release.release_id,
                snomed_concept=r["concept"],
                map_group=r["group"],
                map_priority=r["priority"],
                map_rule=r["rule"],
                map_advice=r.get("advice"),
                map_target=r.get("target"),
            )
        )
    session.flush()
    if activate:
        activate_release(session, release)
    return release


def activate_release(session: Session, release: TerminologyRelease) -> None:
    for other in session.scalars(
        select(TerminologyRelease).where(
            TerminologyRelease.status == ReleaseStatus.active
        )
    ):
        if other.release_id != release.release_id:
            other.status = ReleaseStatus.retired
    release.status = ReleaseStatus.active
    release.activated_at = datetime.now(timezone.utc)
    session.flush()


def ensure_demo_release(session: Session) -> TerminologyRelease:
    release = import_release(session, DEMO_RELEASE)
    if (
        session.scalar(
            select(TerminologyRelease).where(
                TerminologyRelease.status == ReleaseStatus.active
            )
        )
        is None
    ):
        activate_release(session, release)
    return release


# ---------------------------------------------------------------- diagnoses


def _age(birth: date | None) -> int | None:
    if birth is None:
        return None
    today = date.today()
    return (
        today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))
    )


def suggestion(
    session: Session, diagnosis: EncounterDiagnosis, birth_date: date | None
) -> list[GroupResult]:
    context = {c.strip() for c in (diagnosis.context or "").split(",") if c.strip()}
    return evaluate(
        session,
        diagnosis.release_id,
        diagnosis.snomed_concept,
        context,
        _age(birth_date),
    )


def record_diagnosis(
    session: Session,
    *,
    patient_id: int,
    staff_id: int,
    concept_id: str,
    context: list[str],
    encounter_id: int | None,
    birth_date: date | None,
) -> tuple[EncounterDiagnosis, list[GroupResult]]:
    release = active_release(session)
    concept = session.scalar(
        select(SnomedConcept).where(
            SnomedConcept.release_id == release.release_id,
            SnomedConcept.concept_id == concept_id,
        )
    )
    if concept is None or not concept.active:
        raise ApiError(
            422, "value", "Unknown or inactive concept in the active release."
        )
    diagnosis = EncounterDiagnosis(
        patient_id=patient_id,
        encounter_id=encounter_id,
        release_id=release.release_id,
        snomed_concept=concept.concept_id,
        term=concept.term,
        context=",".join(context) or None,
        coding_status=CodingStatus.pending_coding,
        recorded_by=staff_id,
    )
    session.add(diagnosis)
    session.flush()
    groups = suggestion(session, diagnosis, birth_date)
    complete = groups and all(
        g.target or (g.advice and not g.needs_information) for g in groups
    )
    diagnosis.coding_status = (
        CodingStatus.proposed if complete else CodingStatus.pending_coding
    )
    diagnosis.map_advice = " / ".join(g.advice for g in groups if g.advice) or (
        "No map rule for this concept: choose the ICD-10 code manually."
        if not groups
        else None
    )
    session.flush()
    return diagnosis, groups


def confirm_codes(
    session: Session,
    diagnosis: EncounterDiagnosis,
    staff_id: int,
    selections: list[dict[str, Any]],
    birth_date: date | None,
    *,
    confirm: bool,
) -> list[DiagnosisIcd10]:
    """Save the clinician's choices; ``confirm`` completes coding if every required
    group has a code."""
    if diagnosis.coding_status is CodingStatus.confirmed and not confirm:
        raise ApiError(409, "conflict", "This diagnosis is already confirmed.")
    groups = suggestion(session, diagnosis, birth_date)
    suggested = {g.group: g for g in groups}
    chosen: dict[int, str] = {}
    for item in selections:
        if not isinstance(item, dict) or not isinstance(item.get("code"), str):
            raise ApiError(422, "value", "Each selection needs a code.")
        group = int(item.get("group") or 1)
        if session.get(Icd10Code, item["code"]) is None:
            raise ApiError(422, "value", f"Unknown ICD-10 code {item['code']}.")
        chosen[group] = item["code"]
    previous = {
        link.map_group: link
        for link in session.scalars(
            select(DiagnosisIcd10).where(
                DiagnosisIcd10.diagnosis_id == diagnosis.diagnosis_id
            )
        )
    }
    corrected = False
    for group, code in chosen.items():
        rule_id = (
            suggested[group].rule_id
            if group in suggested and suggested[group].target == code
            else None
        )
        if (
            group in suggested
            and suggested[group].target
            and suggested[group].target != code
        ):
            corrected = True
        if group in previous:
            previous[group].icd10_code = code
            previous[group].rule_id = rule_id
        else:
            session.add(
                DiagnosisIcd10(
                    diagnosis_id=diagnosis.diagnosis_id,
                    map_group=group,
                    icd10_code=code,
                    rule_id=rule_id,
                )
            )
    session.flush()
    links = list(
        session.scalars(
            select(DiagnosisIcd10)
            .where(DiagnosisIcd10.diagnosis_id == diagnosis.diagnosis_id)
            .order_by(DiagnosisIcd10.map_group)
        )
    )
    if confirm:
        required = {g.group for g in groups if g.target or g.needs_information} or {1}
        have = {link.map_group for link in links}
        missing = sorted(required - have)
        if missing:
            raise ApiError(
                409,
                "incomplete_coding",
                (
                    "Choose a code for map group(s) "
                    f"{', '.join(map(str, missing))} before confirming."
                ),
            )
        diagnosis.coding_status = CodingStatus.confirmed
        diagnosis.confirmed_by = staff_id
        diagnosis.confirmed_at = datetime.now(timezone.utc)
        diagnosis.corrected = diagnosis.corrected or corrected
        # Release the billing hold and put the primary confirmed code on the invoices.
        for invoice in session.scalars(
            select(Invoice).where(Invoice.diagnosis_id == diagnosis.diagnosis_id)
        ):
            invoice.icd10_code = links[0].icd10_code
    elif diagnosis.coding_status is CodingStatus.confirmed:
        pass
    session.flush()
    return links


def invoice_on_hold(session: Session, invoice: Invoice) -> bool:
    if invoice.diagnosis_id is None:
        return False
    diagnosis = session.get(EncounterDiagnosis, invoice.diagnosis_id)
    return (
        diagnosis is not None and diagnosis.coding_status is not CodingStatus.confirmed
    )
