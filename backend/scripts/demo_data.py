"""Fill the system with linked demo data through the real API (demo mode only).

    flask --app wsgi demo-data            (PyCharm: "3. Fill demo data")

Every step goes through the same HTTP routes the web pages use, as the person
who would really do it (admin, doctor, physiotherapist, radiologist, patient).
So each step is also a check: if a route breaks, the command stops and prints
which step failed. Because the data flows through the real routes, it is linked
everywhere: an appointment shows on the calendar, the dashboard, the HL7 log
and the audit log; a lab result shows in the chart, the patient's record and the
trends; an invoice shows in billing and the financial report.

After the API steps, one clearly separated step moves part of the history into
the last 30 days (appointments, visits, payments, encounters, measurements) so
the dashboards and charts have a timeline. The API cannot create past
appointments on purpose, so this is the only direct database step.

Running it twice does nothing the second time (it checks for its own marker
account). All people are fictional; e-mails end in @hcis.test and the password
of every demo account is the seeded one (Test@12345).
"""

from __future__ import annotations

import io
import random
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import click
from flask import Flask, current_app
from flask.cli import with_appcontext
from flask_jwt_extended import create_access_token
from sqlalchemy import select, text

from app.auth.tokens import password_version
from app.models import User
from app.utils.common import db

PASSWORD = "Test@12345"
CLINIC_TZ = ZoneInfo("Africa/Cairo")
MARKER = "dr.hassan@hcis.test"
ROOT = Path(__file__).resolve().parents[2]
DEMO_DICOM = ROOT / "cdss-service" / "demo" / "fracatlas"

NEW_STAFF = [
    {
        "email": MARKER,
        "full_name": "Dr. Ahmed Hassan",
        "staff_type": "doctor",
        "specialty": "Sports injuries and arthroscopy",
        "license_no": "EG-ORTH-2231",
        "phone": "01011112222",
    },
    {
        "email": "dr.mariam@hcis.test",
        "full_name": "Dr. Mariam Adel",
        "staff_type": "doctor",
        "specialty": "Spine surgery",
        "license_no": "EG-ORTH-3390",
        "phone": "01022223333",
    },
    {
        "email": "physio.omar@hcis.test",
        "full_name": "Omar Said",
        "staff_type": "physiotherapist",
        "specialty": "Post-operative rehabilitation",
        "license_no": "EG-PT-1187",
        "phone": "01033334444",
    },
    {
        "email": "nurse.heba@hcis.test",
        "full_name": "Heba Ali",
        "staff_type": "nurse",
        "specialty": "Orthopedic ward",
        "license_no": "EG-RN-5521",
        "phone": "01044445555",
    },
]

# Fictional patients. `story` drives what happens to each one below.
NEW_PATIENTS = [
    ("Mahmoud Fawzy", "1979-02-14", "male", "knee_oa"),
    ("Yasmin Hamdy", "1991-11-03", "female", "wrist_fracture"),
    ("Ibrahim Nasser", "1964-05-22", "male", "back_pain"),
    ("Dina Samy", "1987-08-30", "female", "acl"),
    ("Hossam Kamal", "1958-01-09", "male", "knee_oa"),
    ("Rana Tarek", "2001-06-17", "female", "wrist_fracture"),
    ("Sherif Mostafa", "1975-12-05", "male", "back_pain"),
    ("Aya Magdy", "1995-03-25", "female", "acl"),
]

SERVICES = [
    ("MRI scan", "MRI of one joint or the spine", "2500.00"),
    ("CT scan", "CT of one region without contrast", "1500.00"),
    ("Cast application", "Plaster or fibreglass cast", "350.00"),
    ("Follow-up visit", "Short review visit", "150.00"),
]

INVENTORY = [
    ("CAST-FIBRE", "Fibreglass casting tape", 6, [40, -22, -15]),
    ("KNEE-BRACE", "Hinged knee brace", 3, [10, -4, -3]),
    ("CRUTCH-PAIR", "Adjustable crutches (pair)", 2, [8, -3]),
    ("ICE-PACK", "Reusable cold pack", 10, [30, -12]),
    ("SPLINT-WRIST", "Wrist splint", 4, [12, -9]),
    ("ELASTIC-BAND", "Elastic bandage 10 cm", 20, [60, -25, -16]),
]

# Orthopedic terms mapped to real WHO ICD-10 codes. Concept IDs are local
# (not SNOMED CT, which needs a licence); the codes and titles are WHO ICD-10.
ORTHO_RELEASE: dict[str, Any] = {
    "name": "HCIS orthopedic demo subset",
    "version": "2026-12-ortho",
    "fictional": False,
    "notes": (
        "Local concept identifiers (not SNOMED CT) for common orthopedic "
        "problems, mapped to WHO ICD-10 codes. For demonstration."
    ),
    "codes": [
        {"code": "M17.0", "description": "Primary gonarthrosis, bilateral"},
        {"code": "M17.1", "description": "Other primary gonarthrosis"},
        {"code": "M23.2", "description": "Derangement of meniscus due to old tear"},
        {"code": "S83.5", "description": "Sprain and strain of cruciate ligament"},
        {"code": "M51.1", "description": "Lumbar disc disorders with radiculopathy"},
        {"code": "M75.1", "description": "Rotator cuff syndrome"},
        {
            "code": "S52.6",
            "description": "Fracture of lower end of both ulna and radius",
        },
        {"code": "M81.0", "description": "Postmenopausal osteoporosis"},
        {"code": "S52.5", "description": "Fracture of lower end of radius"},
        {"code": "M54.5", "description": "Low back pain"},
    ],
    "concepts": [
        {
            "concept_id": "ORTHO-KNEE-OA",
            "term": "Osteoarthritis of knee",
            "semantic_tag": "disorder",
        },
        {
            "concept_id": "ORTHO-RADIUS-FX",
            "term": "Fracture of distal radius",
            "semantic_tag": "disorder",
        },
        {
            "concept_id": "ORTHO-ACL",
            "term": "Tear of anterior cruciate ligament",
            "semantic_tag": "disorder",
        },
        {
            "concept_id": "ORTHO-DISC",
            "term": "Lumbar disc herniation with sciatica",
            "semantic_tag": "disorder",
        },
        {"concept_id": "ORTHO-LBP", "term": "Low back pain", "semantic_tag": "finding"},
        {
            "concept_id": "ORTHO-RCUFF",
            "term": "Rotator cuff syndrome",
            "semantic_tag": "disorder",
        },
        {
            "concept_id": "ORTHO-BOTH",
            "term": "Both knees affected",
            "semantic_tag": "qualifier value",
        },
        {
            "concept_id": "ORTHO-ULNA",
            "term": "Ulna also fractured",
            "semantic_tag": "qualifier value",
        },
    ],
    "rules": [
        {
            "concept": "ORTHO-KNEE-OA",
            "group": 1,
            "priority": 1,
            "rule": "IFA ORTHO-BOTH | Both knees affected",
            "advice": "IF BOTH KNEES CHOOSE M17.0",
            "target": "M17.0",
        },
        {
            "concept": "ORTHO-KNEE-OA",
            "group": 1,
            "priority": 2,
            "rule": "OTHERWISE TRUE",
            "advice": "ALWAYS M17.1",
            "target": "M17.1",
        },
        {
            "concept": "ORTHO-RADIUS-FX",
            "group": 1,
            "priority": 1,
            "rule": "IFA ORTHO-ULNA | Ulna also fractured",
            "advice": "IF ULNA ALSO FRACTURED CHOOSE S52.6",
            "target": "S52.6",
        },
        {
            "concept": "ORTHO-RADIUS-FX",
            "group": 1,
            "priority": 2,
            "rule": "OTHERWISE TRUE",
            "advice": "ALWAYS S52.5",
            "target": "S52.5",
        },
        {
            "concept": "ORTHO-ACL",
            "group": 1,
            "priority": 1,
            "rule": "TRUE",
            "advice": "ALWAYS S83.5",
            "target": "S83.5",
        },
        {
            "concept": "ORTHO-DISC",
            "group": 1,
            "priority": 1,
            "rule": "TRUE",
            "advice": "ALWAYS M51.1",
            "target": "M51.1",
        },
        {
            "concept": "ORTHO-LBP",
            "group": 1,
            "priority": 1,
            "rule": "TRUE",
            "advice": "ALWAYS M54.5",
            "target": "M54.5",
        },
        {
            "concept": "ORTHO-RCUFF",
            "group": 1,
            "priority": 1,
            "rule": "TRUE",
            "advice": "ALWAYS M75.1",
            "target": "M75.1",
        },
    ],
}

# Per story: diagnosis concept (+context), problem, ICD-10 for billing,
# imaging order, lab order, notes, radiograph (FracAtlas file).
STORIES: dict[str, dict[str, Any]] = {
    "knee_oa": {
        "concept": "ORTHO-KNEE-OA",
        "context": ["ORTHO-BOTH"],
        "problem": "Osteoarthritis of both knees",
        "icd10": "M17.9",
        "area": "Knee",
        "complaint": "Knee pain when climbing stairs for 2 years",
        "imaging": "36554-4",
        "lab": "1988-5",
        "plan": ("Knee OA strengthening", "Walk 30 minutes without pain"),
        "medication": ("Paracetamol", "1 g", "every 8 hours", "2 weeks"),
        "image": "IMG0003248_std.dcm",
    },
    "wrist_fracture": {
        "concept": "ORTHO-RADIUS-FX",
        "context": [],
        "problem": "Distal radius fracture (fall on outstretched hand)",
        "icd10": "S52.5",
        "area": "Wrist",
        "complaint": "Fell on the right hand, wrist swollen and painful",
        "imaging": "37637-6",
        "lab": "17861-6",
        "plan": ("Wrist mobility after cast", "Full wrist movement in 8 weeks"),
        "medication": ("Ibuprofen", "400 mg", "every 8 hours after meals", "5 days"),
        "image": "IMG0003395_std.dcm",
    },
    "back_pain": {
        "concept": "ORTHO-DISC",
        "context": [],
        "problem": "Lumbar disc herniation with left sciatica",
        "icd10": "M54.5",
        "area": "Lumbar spine",
        "complaint": "Low back pain radiating to the left leg",
        "imaging": "24990-4",
        "lab": "4537-7",
        "plan": ("Core stability programme", "Sit for 1 hour without leg pain"),
        "medication": ("Diclofenac", "50 mg", "twice daily", "7 days"),
        "image": None,  # the MR study comes from demo_imaging
    },
    "acl": {
        "concept": "ORTHO-ACL",
        "context": [],
        "problem": "ACL tear, right knee (football injury)",
        "icd10": "M25.5",
        "area": "Knee",
        "complaint": "Knee gave way during football, now unstable",
        "imaging": "24942-5",
        "lab": "718-7",
        "plan": ("ACL pre-surgery strengthening", "Return to jogging"),
        "medication": ("Paracetamol", "500 mg", "when needed, max 4 a day", "10 days"),
        "image": None,  # the MR study comes from demo_imaging
    },
}


class StepFailed(click.ClickException):
    pass


class Api:
    """Test client that calls the real routes and checks every reply."""

    def __init__(self, app: Flask) -> None:
        self.client = app.test_client()
        self.steps = 0
        self._tokens: dict[str, dict[str, str]] = {}

    def who(self, email: str) -> dict[str, str]:
        if email not in self._tokens:
            with db().connect() as connection:
                row = connection.execute(
                    select(User.user_id, User.password_hash).where(User.email == email)
                ).one()
            token = create_access_token(
                identity=str(row.user_id),
                additional_claims={"pwv": password_version(row.password_hash)},
            )
            self._tokens[email] = {"Authorization": f"Bearer {token}"}
        return self._tokens[email]

    def call(
        self,
        method: str,
        url: str,
        who: str | None = None,
        *,
        expect: tuple[int, ...] = (200, 201),
        **kwargs: Any,
    ) -> Any:
        headers = self.who(who) if who else {}
        reply = self.client.open(
            "/api/v1" + url, method=method, headers=headers, **kwargs
        )
        self.steps += 1
        if reply.status_code not in expect:
            raise StepFailed(
                f"{method} {url} as {who or 'anonymous'} returned "
                f"{reply.status_code}: {reply.get_data(as_text=True)[:400]}"
            )
        return reply.get_json(silent=True)


def slot(day: date, hour: int, minute: int = 0) -> tuple[str, str]:
    start = datetime.combine(day, time(hour, minute), CLINIC_TZ)
    return start.isoformat(), (start + timedelta(minutes=30)).isoformat()


def run(app: Flask, *, with_images: bool = True) -> dict[str, Any]:
    rng = random.Random(2026)
    api = Api(app)
    started = datetime.now(CLINIC_TZ)
    admin, doctor, physio, radiologist = (
        "admin@hcis.test",
        "doctor1@hcis.test",
        "physio1@hcis.test",
        "radiologist1@hcis.test",
    )
    report: dict[str, Any] = {}

    # ---- 1. Admin: staff accounts, price list, inventory, terminology ----
    for person in NEW_STAFF:
        api.call(
            "POST",
            "/users",
            admin,
            json=person | {"password": PASSWORD, "role": "staff"},
        )
    staff = {s["full_name"]: s for s in api.call("GET", "/staff", admin)}
    dr_hassan = MARKER
    doctors = [doctor, dr_hassan, "dr.mariam@hcis.test"]
    physios = [physio, "physio.omar@hcis.test"]
    staff_id = {
        email: api.call("GET", "/profile", email)["staff"]["staff_id"]
        for email in doctors + physios + [radiologist]
    }
    services = {s["name"]: s for s in api.call("GET", "/services", admin)}
    for name, description, price in SERVICES:
        if name not in services:
            services[name] = api.call(
                "POST",
                "/services",
                admin,
                json={"name": name, "description": description, "price": price},
            )
    for sku, name, reorder, moves in INVENTORY:
        item = api.call(
            "POST",
            "/operations/inventory",
            admin,
            json={"sku": sku, "name": name, "reorder_at": reorder},
        )
        for change in moves:
            api.call(
                "POST",
                f"/operations/inventory/{item['item_id']}/movements",
                admin,
                json={
                    "change": change,
                    "reason": (
                        "Delivery from supplier" if change > 0 else "Used in clinic"
                    ),
                },
            )
    release = api.call("POST", "/terminology/releases", admin, json=ORTHO_RELEASE)
    api.call("POST", f"/terminology/releases/{release['release_id']}/activate", admin)
    report["staff"] = len(staff)

    # ---- 2. Patients register themselves (the public sign-up page) ----
    patients: list[dict[str, Any]] = []
    for n, (name, birth, gender, kind) in enumerate(NEW_PATIENTS):
        email = name.lower().replace(" ", ".") + "@hcis.test"
        body = api.call(
            "POST",
            "/auth/register",
            json={
                "full_name": name,
                "email": email,
                "password": PASSWORD,
                "birth_date": birth,
                "gender": gender,
                "phone": f"0101234{5600 + n}",
            },
        )
        patient_id = body.get("patient_id") or body.get("patient", {}).get("patient_id")
        patients.append(
            {"id": patient_id, "email": email, "name": name, "story": kind, "n": n}
        )
    with db().begin() as connection:  # demo accounts skip the e-mail link step
        connection.execute(
            text(
                'UPDATE "user" SET email_verified_at = now() '
                "WHERE email LIKE '%@hcis.test' AND email_verified_at IS NULL"
            )
        )
    # A second registration of an existing person (typo in the name, same date
    # of birth): the duplicate finder on the Coding page should flag it.
    api.call(
        "POST",
        "/auth/register",
        json={
            "full_name": "Mahmoud Fawzi",
            "email": "m.fawzi.second@hcis.test",
            "password": PASSWORD,
            "birth_date": "1979-02-14",
            "gender": "male",
            "phone": "01012345600",
        },
    )
    for p in patients:
        api.call(
            "PUT",
            "/profile",
            p["email"],
            json={"address": f"{10 + p['n']} Tahrir Street, Giza"},
        )

    # ---- 3. Visits: appointments, encounters, chart, orders, coding ----
    today = datetime.now(CLINIC_TZ).date()
    past_shift: list[tuple[int, int]] = []  # (appointment_id, days back)
    encounters_back: list[tuple[int, int]] = []
    invoices: list[dict[str, Any]] = []
    plans: list[tuple[dict[str, Any], int]] = []
    pending_coding = 0
    for p in patients:
        story = STORIES[p["story"]]
        doc = doctors[p["n"] % len(doctors)]
        pt = physios[p["n"] % len(physios)]
        pid = p["id"]
        days_back = 25 - 3 * p["n"]  # first visit spread over the last month
        visit_day = today - timedelta(days=days_back)

        # First visit: booked at a free future slot, completed, then moved back.
        start, end = slot(today + timedelta(days=40 + p["n"]), 9 + p["n"] % 8)
        first = api.call(
            "POST",
            "/appointments",
            p["email"],
            json={
                "patient_id": pid,
                "staff_id": staff_id[doc],
                "type": "consultation",
                "start_time": start,
                "end_time": end,
                "notes": story["complaint"],
            },
        )
        api.call(
            "PATCH",
            f"/appointments/{first['appointment_id']}",
            doc,
            json={"status": "completed"},
        )
        past_shift.append((first["appointment_id"], 40 + p["n"] + days_back))

        encounter = api.call(
            "POST",
            f"/patients/{pid}/encounters",
            doc,
            json={"encounter_class": "outpatient", "reason": story["complaint"]},
        )
        encounters_back.append((encounter["encounter_id"], days_back))
        api.call(
            "POST",
            f"/patients/{pid}/allergies",
            doc,
            json=rng.choice(
                [
                    {
                        "substance": "Penicillin",
                        "reaction": "Rash",
                        "severity": "severe",
                    },
                    {
                        "substance": "Ibuprofen",
                        "reaction": "Stomach upset",
                        "severity": "mild",
                    },
                    {
                        "substance": "Latex",
                        "reaction": "Itching",
                        "severity": "moderate",
                    },
                ]
            ),
        )
        api.call(
            "POST",
            f"/patients/{pid}/problems",
            doc,
            json={
                "description": story["problem"],
                "icd10_code": story["icd10"],
                "onset_date": (visit_day - timedelta(days=60)).isoformat(),
            },
        )
        api.call(
            "POST",
            f"/patients/{pid}/notes",
            doc,
            json={
                "encounter_id": encounter["encounter_id"],
                "subjective": story["complaint"],
                "objective": f"{story['area']}: tenderness, reduced movement.",
                "assessment": story["problem"],
                "plan": "Imaging, blood test, pain relief and physiotherapy referral.",
            },
        )
        record = api.call(
            "POST",
            "/records",
            doc,
            json={
                "patient_id": pid,
                "visit_date": visit_day.isoformat(),
                "chief_complaint": story["complaint"],
                "affected_area": story["area"],
                "diagnosis": story["problem"],
                "icd10_code": story["icd10"],
                "notes": "First visit.",
            },
        )
        p["record_id"] = record["record_id"]
        med, dose, freq, duration = story["medication"]
        api.call(
            "POST",
            f"/records/{record['record_id']}/prescriptions",
            doc,
            json={
                "medication": med,
                "dose": dose,
                "frequency": freq,
                "duration": duration,
                "instructions": "Take with water. Stop and call us if you get a rash.",
            },
        )
        for k, pain in enumerate((8, 7, 6, 5, 4)[: 3 + p["n"] % 3]):
            api.call(
                "POST",
                f"/patients/{pid}/observations",
                doc if k == 0 else p["email"],
                json={"code": "72514-3", "value": pain},
            )
        if story["area"] == "Knee":
            for flexion in (70, 85, 100):
                api.call(
                    "POST",
                    f"/patients/{pid}/observations",
                    pt,
                    json={"code": "ROM-KNEE-FLEX", "value": flexion},
                )

        # Diagnosis coding: half confirmed by the doctor, half left for review.
        diagnosis = api.call(
            "POST",
            f"/patients/{pid}/diagnoses",
            doc,
            json={
                "concept_id": story["concept"],
                "context": story["context"],
                "encounter_id": encounter["encounter_id"],
            },
        )
        if p["n"] % 2 == 0:
            selections = [
                {"group": g["group"], "code": g["target"]}
                for g in diagnosis.get("suggestions", [])
                if g.get("target")
            ]
            api.call(
                "PUT",
                f"/diagnoses/{diagnosis['diagnosis_id']}/codes",
                doc,
                json={"selections": selections, "confirm": True},
            )
        else:
            pending_coding += 1

        # Orders: a lab test with a result, an imaging study through the RIS.
        lab = api.call(
            "POST",
            f"/patients/{pid}/orders",
            doc,
            json={
                "code": story["lab"],
                "priority": "routine",
                "encounter_id": encounter["encounter_id"],
                "indication": story["problem"],
            },
        )
        api.call(
            "POST",
            f"/orders/{lab['order_id']}/status",
            doc,
            json={"status": "in_progress"},
        )
        low, high = float(lab.get("reference_low") or 1), float(
            lab.get("reference_high") or 10
        )
        value = round(rng.uniform(low * 0.8, high * 1.3), 1)
        api.call(
            "POST",
            f"/orders/{lab['order_id']}/results",
            doc,
            json={"value": value, "source": "Clinic lab analyser"},
        )

        imaging = api.call(
            "POST",
            f"/patients/{pid}/orders",
            doc,
            json={
                "code": story["imaging"],
                "priority": ["routine", "urgent", "stat"][p["n"] % 3],
                "encounter_id": encounter["encounter_id"],
                "indication": story["complaint"],
            },
        )
        p["accession"] = imaging.get("accession_number")
        if p["n"] < 6:  # the last two stay unscheduled: smart waiting list
            when = datetime.combine(
                (
                    visit_day + timedelta(days=1)  # done the day after the visit
                    if p["n"] < 4
                    else today + timedelta(days=1 + p["n"])  # still to come
                ),
                time(10 + p["n"] % 6),
                CLINIC_TZ,
            )
            api.call(
                "POST",
                f"/orders/{imaging['order_id']}/status",
                doc,
                json={
                    "status": "scheduled",
                    "scheduled_at": when.isoformat(),
                    "device": (
                        "DX-ROOM-1" if story["imaging"].startswith("3") else "MR-1"
                    ),
                    "radiologist_id": staff_id[radiologist],
                },
            )
        if p["n"] < 4:
            for status in ("arrived", "in_progress", "completed"):
                api.call(
                    "POST",
                    f"/orders/{imaging['order_id']}/status",
                    radiologist,
                    json={"status": status},
                )
            api.call(
                "PUT",
                f"/orders/{imaging['order_id']}/report",
                radiologist,
                json={
                    "indication": story["complaint"],
                    "technique": "Standard projections.",
                    "findings": f"{story['area']}: findings consistent with "
                    f"{story['problem'].lower()}.",
                    "impression": story["problem"],
                    "sign": p["n"] < 2,  # two signed, two left as drafts
                },
            )

        # Rehab: a physiotherapy plan with sessions and exercise limits.
        plan = api.call(
            "POST",
            "/treatment-plans",
            pt,
            json={
                "patient_id": pid,
                "title": story["plan"][0],
                "goal": story["plan"][1],
                "start_date": visit_day.isoformat(),
                "end_date": (visit_day + timedelta(days=56)).isoformat(),
                "status": "active",
            },
        )
        plans.append((p, plan["plan_id"]))
        for k in range(3):
            api.call(
                "POST",
                f"/treatment-plans/{plan['plan_id']}/sessions",
                pt,
                json={
                    "session_date": (
                        visit_day + timedelta(days=(3 + 4 * k) * days_back // 12)
                    ).isoformat(),
                    "pain_score": max(1, 7 - 2 * k),
                    "range_of_motion": 80 + 10 * k,
                    "exercises": "Quadriceps sets 3x10, heel slides 3x10, bridges 3x8",
                    "notes": "Tolerated well." if k else "First session, some pain.",
                },
            )
        api.call(
            "PUT",
            f"/treatment-plans/{plan['plan_id']}/exercise-limits",
            pt,
            json={
                "exercise": (
                    "shoulder_flexion" if story["area"] == "Wrist" else "knee_flexion"
                ),
                "min_level": 1,
                "max_level": 3,
                "max_pain": 5,
                "sessions_per_week": 3,
            },
        )
        for level, reps, angle in ((1, 7, 58.0), (1, 7, 63.5), (2, 9, 72.0)):
            api.call(
                "POST",
                f"/treatment-plans/{plan['plan_id']}/exercise-attempts",
                p["email"],
                json={
                    "mode": "game" if reps > 7 else "assessment",
                    "level": level,
                    "reps_done": reps,
                    "best_angle": angle,
                    "form_score": 70 + reps,
                    "game_score": 120 * reps,
                    "pain_after": 3,
                },
            )

        # Consent and insurance.
        for scope, granted in (
            ("portal_results", True),
            ("data_sharing", True),
            ("research", p["n"] % 2 == 0),
        ):
            api.call(
                "POST",
                f"/patients/{pid}/consents",
                p["email"],
                json={"scope": scope, "granted": granted},
            )
        coverage = None
        if p["n"] % 3 != 2:
            coverage = api.call(
                "POST",
                f"/patients/{pid}/coverages",
                admin,
                json={
                    "payer_name": ["Misr Insurance", "AXA Egypt", "Allianz Egypt"][
                        p["n"] % 3
                    ],
                    "member_id": f"MBR-{7000 + p['n']}",
                    "coverage_percent": [80, 50, 70][p["n"] % 3],
                    "valid_from": (today - timedelta(days=120)).isoformat(),
                    "valid_to": (today + timedelta(days=245)).isoformat(),
                },
            )

        # Billing for the first visit (some paid, some partly, some open).
        items = [{"service_id": services["Consultation"]["service_id"], "quantity": 1}]
        if story["area"] == "Wrist":
            items.append(
                {
                    "service_id": services["Cast application"]["service_id"],
                    "quantity": 1,
                }
            )
        invoice = api.call(
            "POST",
            "/invoices",
            admin,
            json={
                "patient_id": pid,
                "appointment_id": first["appointment_id"],
                "icd10_code": story["icd10"],
                # Linked to the diagnosis: while its coding is not confirmed the
                # invoice is on billing hold (Coding page -> confirm lifts it).
                "diagnosis_id": diagnosis["diagnosis_id"],
                "issue_date": visit_day.isoformat(),
                "due_date": (visit_day + timedelta(days=14)).isoformat(),
                "items": items,
                **({"coverage_id": coverage["coverage_id"]} if coverage else {}),
            },
        )
        invoices.append({"invoice": invoice, "days_back": days_back, "patient": p})

        # Follow-up and physiotherapy bookings in the coming two weeks.
        start, end = slot(today + timedelta(days=1 + p["n"] % 10), 9 + p["n"] % 8, 30)
        api.call(
            "POST",
            "/appointments",
            p["email"],
            json={
                "patient_id": pid,
                "staff_id": staff_id[doc],
                "type": "consultation",
                "start_time": start,
                "end_time": end,
                "notes": "Follow-up visit",
            },
        )
        start, end = slot(today + timedelta(days=2 + p["n"] % 9), 10 + p["n"] % 7)
        api.call(
            "POST",
            "/appointments",
            pt,
            json={
                "patient_id": pid,
                "staff_id": staff_id[pt],
                "type": "therapy",
                "start_time": start,
                "end_time": end,
                "notes": "Physiotherapy session",
            },
        )
        api.call(
            "POST",
            f"/encounters/{encounter['encounter_id']}/close",
            doc,
            json={"disposition": "home"},
        )

    # A missed and a cancelled appointment for the status chart.
    for k, status in enumerate(("no_show", "cancelled")):
        p = patients[k]
        start, end = slot(today + timedelta(days=50 + k), 15)
        appointment = api.call(
            "POST",
            "/appointments",
            admin,
            json={
                "patient_id": p["id"],
                "staff_id": staff_id[doctors[1]],
                "type": "consultation",
                "start_time": start,
                "end_time": end,
            },
        )
        api.call(
            "PATCH",
            f"/appointments/{appointment['appointment_id']}",
            admin,
            json={"status": status},
        )
        past_shift.append((appointment["appointment_id"], 50 + k + 6 + 4 * k))

    # One inpatient stay with a ward transfer (ADT A01, A02, A03 in HL7).
    stay = api.call(
        "POST",
        f"/patients/{patients[4]['id']}/encounters",
        doctors[0],
        json={
            "encounter_class": "inpatient",
            "location": "ORTHO-WARD-1",
            "reason": "Total knee replacement",
        },
    )
    api.call(
        "POST",
        f"/encounters/{stay['encounter_id']}/transfer",
        doctors[0],
        json={"location": "REHAB-WARD-2"},
    )
    api.call(
        "POST",
        f"/encounters/{stay['encounter_id']}/close",
        doctors[0],
        json={"disposition": "home"},
    )
    encounters_back.append((stay["encounter_id"], 6))

    # Payments: cash or card at the desk, online by the patient.
    paid_back: list[tuple[int, int]] = []
    for k, entry in enumerate(invoices):
        invoice = api.call("GET", f"/invoices/{entry['invoice']['invoice_id']}", admin)
        due = float(invoice.get("balance_due") or invoice.get("total_amount") or 0)
        if due <= 0 or k % 4 == 3 or invoice.get("billing_hold"):
            continue  # left unpaid, or waiting for diagnosis coding
        amount = due if k % 4 != 2 else round(due / 2, 2)
        if k % 4 == 1:
            api.call(
                "POST",
                f"/invoices/{invoice['invoice_id']}/payments",
                entry["patient"]["email"],
                json={
                    "amount": f"{amount:.2f}",
                    "method": "online",
                    "simulate": "success",
                },
            )
        else:
            api.call(
                "POST",
                f"/invoices/{invoice['invoice_id']}/payments",
                admin,
                json={
                    "amount": f"{amount:.2f}",
                    "method": ["cash", "card"][(k // 2) % 2],
                },
            )
        paid_back.append((invoice["invoice_id"], max(0, entry["days_back"] - 1)))

    # ---- 4. Imaging: studies in the PACS, AI analysis, review ----
    images = 0
    if with_images:
        images = upload_images(api, patients, doctors, report)

    # ---- 5. HL7: a query from another hospital and the inspector ----
    from app.hl7 import builders

    api.call(
        "POST",
        "/hl7/inbound",
        admin,
        json={"raw": builders.qbp(_mrn(patients[0]["id"])).encode()},
        expect=(200, 201, 422),
    )

    # ---- 6. History: move part of the activity into the last 30 days ----
    with db().begin() as connection:
        for p in patients:
            backdate(connection, p["id"], 25 - 3 * p["n"], started)
        for appointment_id, days in past_shift:
            connection.execute(
                text(
                    "UPDATE appointment SET start_time = start_time - make_interval("
                    "days => :d), end_time = end_time - make_interval(days => :d) "
                    "WHERE appointment_id = :i"
                ),
                {"d": days, "i": appointment_id},
            )
        for encounter_id, days in encounters_back:
            connection.execute(
                text(
                    "UPDATE encounter SET started_at = started_at - make_interval("
                    "days => :d), ended_at = ended_at - make_interval(days => :d) "
                    "WHERE encounter_id = :i"
                ),
                {"d": days, "i": encounter_id},
            )
            connection.execute(
                text(
                    "UPDATE encounter_event SET occurred_at = occurred_at - "
                    "make_interval(days => :d) WHERE encounter_id = :i"
                ),
                {"d": days, "i": encounter_id},
            )
        for invoice_id, days in paid_back:
            connection.execute(
                text(
                    "UPDATE payment SET paid_at = paid_at - make_interval(days => :d) "
                    "WHERE invoice_id = :i"
                ),
                {"d": days, "i": invoice_id},
            )
        for p in patients:  # spread each patient's measurements over the month
            connection.execute(
                text(
                    "WITH o AS (SELECT observation_id, row_number() OVER "
                    "(ORDER BY observation_id DESC) AS k FROM observation "
                    "WHERE patient_id = :p AND order_id IS NULL) "
                    "UPDATE observation SET observed_at = observed_at - "
                    "make_interval(days => (o.k * 5)::int) FROM o "
                    "WHERE observation.observation_id = o.observation_id"
                ),
                {"p": p["id"]},
            )
    report.update(
        api_calls=api.steps,
        patients=len(patients),
        pending_coding=pending_coding,
        invoices=len(invoices),
        images=images,
    )
    return report


# Extra hours after the visit at which each order step happened.
STEP_HOURS = {
    "requested": 0,
    "scheduled": 0.2,
    "arrived": 24,
    "in_progress": 24.2,
    "completed": 24.6,
    "reported": 30,
}


def backdate(connection: Any, patient_id: int, days: int, since: datetime) -> None:
    """Move one demo patient's clinical activity (created since ``since``) back to
    the first-visit day, keeping a believable order: tests are reported a day or
    so after they were requested, sessions and game sets spread up to today."""
    shift = "make_interval(days => :d)"
    args = {"p": patient_id, "d": days, "s": since}
    for table, column, owner in (
        ("clinical_order", "ordered_at", "patient_id = :p"),
        ("encounter_diagnosis", "recorded_at", "patient_id = :p"),
        ("encounter_diagnosis", "confirmed_at", "patient_id = :p"),
        ("clinical_note", "created_at", "patient_id = :p"),
        ("scan", "uploaded_at", "patient_id = :p"),
        (
            "cdss_result",
            "created_at",
            "scan_id IN (SELECT scan_id FROM scan WHERE patient_id = :p)",
        ),
        (
            "observation",
            "observed_at",
            "patient_id = :p AND order_id IS NOT NULL",
        ),
    ):
        connection.execute(
            text(
                f"UPDATE {table} SET {column} = {column} - {shift} "
                f"WHERE {owner} AND {column} >= :s"
            ),
            args,
        )
    connection.execute(
        text(
            "UPDATE scan SET study_date = "
            "(uploaded_at AT TIME ZONE 'Africa/Cairo')::date "
            "WHERE patient_id = :p AND uploaded_at >= :s - " + shift
        ),
        args,
    )
    for status, hours in STEP_HOURS.items():
        connection.execute(
            text(
                "UPDATE order_status_event e SET changed_at = o.ordered_at + "
                "make_interval(mins => :m) FROM clinical_order o "
                "WHERE e.order_id = o.order_id AND o.patient_id = :p "
                "AND e.to_status = :t AND e.changed_at >= :s"
            ),
            args | {"t": status, "m": int(hours * 60)},
        )
    connection.execute(  # studies already done were booked for the next day
        text(
            "UPDATE clinical_order SET scheduled_at = ordered_at + interval "
            "'23 hours' WHERE patient_id = :p AND category = 'imaging' AND "
            "status IN ('completed', 'reported') AND ordered_at >= :s - " + shift
        ),
        args,
    )
    connection.execute(  # lab results arrive about 3 hours after the request
        text(
            "UPDATE observation ob SET observed_at = o.ordered_at + interval '3 hours'"
            " FROM clinical_order o WHERE ob.order_id = o.order_id"
            " AND o.patient_id = :p AND o.category = 'lab'"
        ),
        args,
    )
    connection.execute(
        text(
            "UPDATE radiology_report r SET created_at = o.ordered_at + interval "
            "'25 hours', updated_at = o.ordered_at + interval '30 hours', "
            "signed_at = CASE WHEN r.signed_at IS NULL THEN NULL ELSE o.ordered_at "
            "+ interval '30 hours' END FROM clinical_order o WHERE r.order_id = "
            "o.order_id AND o.patient_id = :p AND r.created_at >= :s"
        ),
        args,
    )
    connection.execute(  # no therapy session in the future
        text(
            "UPDATE rehab_session r SET session_date = t.start_date + "
            "((r.session_date - t.start_date) * (current_date - t.start_date)) / 12 "
            "FROM treatment_plan t WHERE r.plan_id = t.plan_id AND "
            "t.patient_id = :p AND r.session_date > current_date"
        ),
        args,
    )
    connection.execute(  # the patient's game sets on the last three days
        text(
            "WITH a AS (SELECT attempt_id, row_number() OVER (ORDER BY attempt_id "
            "DESC) - 1 AS k FROM exercise_attempt x JOIN treatment_plan t USING "
            "(plan_id) WHERE t.patient_id = :p AND x.recorded_at >= :s) "
            "UPDATE exercise_attempt SET recorded_at = recorded_at - "
            "make_interval(days => a.k::int) FROM a "
            "WHERE exercise_attempt.attempt_id = a.attempt_id"
        ),
        args,
    )


def _mrn(patient_id: int) -> str:
    with db().connect() as connection:
        return str(
            connection.execute(
                text("SELECT mrn FROM patient WHERE patient_id = :p"), {"p": patient_id}
            ).scalar()
        )


def upload_images(
    api: Api, patients: list[dict[str, Any]], doctors: list[str], report: dict[str, Any]
) -> int:
    """Upload FracAtlas demo radiographs (new study IDs), analyse and review.

    Each study carries the order's accession number (the PACS broker links it
    to the order) and is filed under the visit's medical record."""
    try:
        import pydicom
        from pydicom.uid import generate_uid
    except ImportError:  # pragma: no cover - pydicom is a backend dependency
        return 0
    done = 0
    for p in patients:
        name = STORIES[p["story"]]["image"]
        if p["n"] >= 4 or not name or not (DEMO_DICOM / name).exists():
            continue  # images exist only for the studies already done
        ds = pydicom.dcmread(DEMO_DICOM / name)
        ds.StudyInstanceUID = generate_uid()
        ds.SeriesInstanceUID = generate_uid()
        ds.SOPInstanceUID = generate_uid()
        ds.file_meta.MediaStorageSOPInstanceUID = ds.SOPInstanceUID
        ds.PatientName = p["name"].replace(" ", "^")
        ds.PatientID = f"DEMO{p['id']:05d}"
        ds.BodyPartExamined = STORIES[p["story"]]["area"].upper()[:16]
        ds.StudyDate = date.today().strftime("%Y%m%d")
        ds.AccessionNumber = p.get("accession") or ""
        buffer = io.BytesIO()
        ds.save_as(buffer)
        doc = doctors[p["n"] % len(doctors)]
        reply = api.client.post(
            "/api/v1/scans",
            headers=api.who(doc),
            data={
                "patient_id": str(p["id"]),
                "record_id": str(p.get("record_id") or ""),
                "file": (io.BytesIO(buffer.getvalue()), name),
            },
            content_type="multipart/form-data",
        )
        api.steps += 1
        if reply.status_code != 201:
            report.setdefault("warnings", []).append(
                f"upload for {p['name']} returned {reply.status_code} "
                "(is Orthanc running?)"
            )
            return done
        scan_id = reply.get_json()["scan_id"]
        done += 1
        result = api.client.post(
            f"/api/v1/scans/{scan_id}/analyze", headers=api.who(doc)
        )
        api.steps += 1
        if result.status_code != 201:
            report.setdefault("warnings", []).append(
                f"AI analysis returned {result.status_code} (is the CDSS service on?)"
            )
            continue
        if p["n"] % 2 == 0:  # one accepted (patient can see it), one left pending
            api.call(
                "PATCH",
                f"/cdss-results/{result.get_json()['result_id']}/review",
                doc,
                json={"review_status": "accepted"},
            )
        api.call(
            "POST",
            f"/scans/{scan_id}/annotations",
            doc,
            json={
                "type": "note",
                "data": {},
                "note": "Compare with the next visit's X-ray.",
            },
        )
    return done


@click.command("demo-data")
@click.option("--no-images", is_flag=True, help="Skip PACS upload and AI analysis.")
@with_appcontext
def demo_data(no_images: bool) -> None:
    """Fill the database with linked demo data (demo mode only)."""
    config = current_app.config
    if not config.get("DEMO_MODE") or config.get("APP_ENV") == "production":
        raise click.ClickException("Demo data needs a non-production DEMO_MODE=1 app.")
    with db().connect() as connection:
        exists = connection.execute(
            select(User.user_id).where(User.email == MARKER)
        ).first()
    app = current_app._get_current_object()  # type: ignore[attr-defined]
    from app.extensions import limiter

    limiter.enabled = False  # hundreds of calls from one local process
    if exists:
        click.echo("Demo data is already loaded (found dr.hassan@hcis.test).")
    else:
        click.echo(run(app, with_images=not no_images))
    if not no_images:  # real CT/MR/X-ray stories; skips those already loaded
        from scripts.demo_imaging import run_imaging

        report = run_imaging(app)
        for line in report.pop("ai", []):
            click.echo(f"  AI  {line}")
        click.echo(report)


def install_command(app: Flask) -> None:
    app.cli.add_command(demo_data)
