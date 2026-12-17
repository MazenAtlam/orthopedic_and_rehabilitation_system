"""B4.1 smart waiting list, B4.2 what-if simulator, B2.5 model evaluation, B4.5
simulation."""

from __future__ import annotations

import json

from app.services.scheduling import simulate
from scripts.simulate_hospital import run


def test_waiting_list_ranks_by_priority_and_explains(client, tokens, people):
    staff = tokens["staff"]
    for priority in ("routine", "stat"):
        assert (
            client.post(
                f"/api/v1/patients/{people[1]}/orders",
                headers=staff,
                json={"code": "1988-5", "priority": priority},
            ).status_code
            == 201
        )
    items = client.get("/api/v1/scheduling/waiting-list", headers=staff).json
    assert items and items[0]["priority"] == "stat" and items[0]["rank"] == 1
    assert all(i["reasons"] for i in items)
    assert [i["score"] for i in items] == sorted(
        (i["score"] for i in items), reverse=True
    )
    assert (
        client.get(
            "/api/v1/scheduling/waiting-list", headers=tokens["patient"]
        ).status_code
        == 403
    )


def test_what_if_simulator_capacity_and_validation(client, tokens):
    base = dict(
        rooms=2,
        slot_minutes=30,
        hours_per_day=8,
        days=10,
        daily_demand=20,
        backlog=50,
        no_show_rate=0.0,
    )
    result = simulate(base)
    assert result["capacity_per_day"] == 32 and result["stable"]
    assert result["days_to_clear_backlog"] == 5 and result["final_backlog"] == 0
    overloaded = simulate(base | {"rooms": 1})
    assert not overloaded["stable"] and overloaded["days_to_clear_backlog"] is None
    ok = client.post("/api/v1/scheduling/simulate", headers=tokens["staff"], json=base)
    assert ok.status_code == 200 and len(ok.json["timeline"]) == 10
    bad = client.post(
        "/api/v1/scheduling/simulate", headers=tokens["staff"], json=base | {"rooms": 0}
    )
    assert bad.status_code == 422


def test_model_evaluation_report(client, tokens):
    raw = client.get("/api/v1/ai/model-evaluation", headers=tokens["staff"]).data
    report = json.loads(raw)  # plain parser: numbers must be JSON numbers (C7)
    assert report["model_version"] == "ortho-det-v1.0"
    assert isinstance(report["test"]["image_sensitivity"], float)
    assert "FracAtlas" in report["dataset"]


def test_hospital_simulation_generates_traffic(app):
    with app.app_context():
        stats = run(app, patients=3, seed=1)
    assert stats["patients"] == 3 and stats["orders"] == 3
    assert stats["hl7_messages"] > 0
