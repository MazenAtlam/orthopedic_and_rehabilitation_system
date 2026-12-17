"""Hospital simulation (B4.5): synthetic patients flowing through the real API.

    flask --app wsgi simulate-hospital --patients 10 --seed 7

Each synthetic patient registers, verifies the emailed link, gets a visit with a
pain score, and an imaging, lab or rehab order. Labs get results; some orders
are scheduled. Everything goes through the HTTP API, so audit entries and HL7
messages (ADT^A04, ORM^O01, ORU^R01, ...) are produced exactly as in real use.
Names are fictional and marked "SIM". Demo mode only.
"""

from __future__ import annotations

import random
from datetime import date, datetime, timedelta, timezone
from typing import Any

import click
from flask import Flask, current_app
from flask.cli import with_appcontext
from flask_jwt_extended import create_access_token
from sqlalchemy import select

from app.auth.tokens import password_version
from app.models import User
from app.utils.common import db
from scripts.seed import ADMIN, STAFF

FIRST = [
    "Omar",
    "Mona",
    "Youssef",
    "Salma",
    "Karim",
    "Nour",
    "Hassan",
    "Laila",
    "Tarek",
    "Hana",
]
LAST = ["Adel", "Samir", "Fathy", "Nabil", "Ezzat", "Shawky", "Mansour", "Ragab"]
ORDERS = ["1988-5", "2345-7", "36643-5", "24620-4", "REHAB-KNEE"]


def bearer(email: str) -> dict[str, str]:
    with db().connect() as connection:
        row = connection.execute(
            select(User.user_id, User.password_hash).where(User.email == email)
        ).one()
    token = create_access_token(
        identity=str(row.user_id),
        additional_claims={"pwv": password_version(row.password_hash)},
    )
    return {"Authorization": f"Bearer {token}"}


def run(app: Flask, patients: int, seed: int) -> dict[str, Any]:
    rng = random.Random(seed)
    client = app.test_client()
    staff, admin = bearer(STAFF), bearer(ADMIN)
    catalogue = {
        i["code"]
        for i in client.get("/api/v1/orders/catalogue", headers=staff).get_json()
    }
    codes = [c for c in ORDERS if c in catalogue] or sorted(catalogue)[:3]
    stats = {"patients": 0, "orders": 0, "results": 0, "scheduled": 0}
    stamp = datetime.now(timezone.utc).strftime("%H%M%S")
    for n in range(patients):
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)} SIM"
        email = f"sim.{stamp}.{n}@hcis.test"
        birth = date.today() - timedelta(days=rng.randint(18 * 365, 85 * 365))
        reply = client.post(
            "/api/v1/auth/register",
            json={
                "full_name": name,
                "email": email,
                "password": "Simulated@12345",
                "birth_date": birth.isoformat(),
                "gender": rng.choice(["male", "female"]),
                "phone": "010" + "".join(str(rng.randint(0, 9)) for _ in range(8)),
            },
        )
        if reply.status_code != 201:
            continue
        patient_id = reply.get_json().get("patient_id") or reply.get_json().get(
            "patient", {}
        ).get("patient_id")
        if patient_id is None:
            continue
        stats["patients"] += 1
        client.post(
            f"/api/v1/patients/{patient_id}/encounters",
            headers=staff,
            json={"encounter_class": "outpatient", "reason": "Simulated visit"},
        )
        client.post(
            f"/api/v1/patients/{patient_id}/observations",
            headers=staff,
            json={"code": "72514-3", "value": rng.randint(1, 9)},
        )
        order = client.post(
            f"/api/v1/patients/{patient_id}/orders",
            headers=staff,
            json={
                "code": rng.choice(codes),
                "priority": rng.choice(["routine", "routine", "urgent", "stat"]),
            },
        )
        if order.status_code != 201:
            continue
        stats["orders"] += 1
        body = order.get_json()
        if body["category"] == "lab" and rng.random() < 0.7:
            client.post(
                f"/api/v1/orders/{body['order_id']}/status",
                headers=staff,
                json={"status": "in_progress"},
            )
            low, high = body.get("reference_low"), body.get("reference_high")
            value = round(
                rng.uniform(float(low or 1) * 0.6, float(high or 10) * 1.4), 2
            )
            if (
                client.post(
                    f"/api/v1/orders/{body['order_id']}/results",
                    headers=staff,
                    json={"value": value},
                ).status_code
                == 201
            ):
                stats["results"] += 1
        elif rng.random() < 0.4:
            when = datetime.now(timezone.utc) + timedelta(days=rng.randint(1, 10))
            if (
                client.post(
                    f"/api/v1/orders/{body['order_id']}/status",
                    headers=staff,
                    json={"status": "scheduled", "scheduled_at": when.isoformat()},
                ).status_code
                == 200
            ):
                stats["scheduled"] += 1
    stats["hl7_messages"] = len(
        client.get("/api/v1/hl7/messages", headers=admin).get_json()
    )
    return stats


@click.command("simulate-hospital")
@click.option("--patients", default=10, show_default=True, type=click.IntRange(1, 500))
@click.option("--seed", default=7, show_default=True, type=int)
@with_appcontext
def simulate_hospital(patients: int, seed: int) -> None:
    config = current_app.config
    if not config.get("DEMO_MODE") or config.get("APP_ENV") == "production":
        raise click.ClickException(
            "Simulation requires a non-production DEMO_MODE=1 app."
        )
    app = current_app._get_current_object()  # type: ignore[attr-defined]
    click.echo(run(app, patients, seed))


def install_command(app: Flask) -> None:
    app.cli.add_command(simulate_hospital)
