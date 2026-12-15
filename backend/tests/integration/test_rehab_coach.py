"""B1.1-B1.3 and B1.6: exercise attempts, adaptive difficulty inside limits,
adherence."""

from __future__ import annotations

from datetime import date, timedelta


def make_plan(client, tokens, people):
    resp = client.post(
        "/api/v1/treatment-plans",
        headers=tokens["staff"],
        json={
            "patient_id": people[0],
            "title": "Knee home programme",
            "goal": "Knee flexion 120 degrees",
            "start_date": (date.today() - timedelta(days=6)).isoformat(),
        },
    )
    assert resp.status_code == 201, resp.json
    return resp.json["plan_id"]


def attempt(client, headers, plan_id, level, reps, form=90, pain=1, mode="assessment"):
    return client.post(
        f"/api/v1/treatment-plans/{plan_id}/exercise-attempts",
        headers=headers,
        json={
            "mode": mode,
            "level": level,
            "reps_done": reps,
            "best_angle": 75.5,
            "form_score": form,
            "pain_after": pain,
        },
    )


def test_coach_adapts_within_therapist_limits(client, tokens, people):
    plan_id = make_plan(client, tokens, people)
    me = tokens["patient"]
    first = client.get(f"/api/v1/treatment-plans/{plan_id}/coach", headers=me).json
    assert first["next"]["level"] == 1 and first["next"]["reps_target"] == 7
    assert first["adherence"]["practice_days"] == 0

    for _ in range(3):
        assert attempt(client, me, plan_id, 1, 7).status_code == 201
    up = client.get(f"/api/v1/treatment-plans/{plan_id}/coach", headers=me).json
    assert up["next"]["level"] == 2 and "harder" in up["next"]["reason"]

    # Therapist caps the plan at level 1: the coach must hold there.
    limits = {
        "exercise": "knee_flexion",
        "min_level": 1,
        "max_level": 1,
        "max_pain": 4,
        "sessions_per_week": 7,
    }
    assert (
        client.put(
            f"/api/v1/treatment-plans/{plan_id}/exercise-limits",
            headers=me,
            json=limits,
        ).status_code
        == 403
    )
    assert (
        client.put(
            f"/api/v1/treatment-plans/{plan_id}/exercise-limits",
            headers=tokens["staff"],
            json=limits,
        ).status_code
        == 200
    )
    held = client.get(f"/api/v1/treatment-plans/{plan_id}/coach", headers=me).json
    assert held["next"]["level"] == 1 and "therapist" in held["next"]["reason"]
    assert attempt(client, me, plan_id, 2, 7).status_code == 422  # outside the limits

    # Pain above the limit steps down (and stays inside the range).
    attempt(client, me, plan_id, 1, 7, pain=8, mode="game")
    eased = client.get(f"/api/v1/treatment-plans/{plan_id}/coach", headers=me).json
    assert eased["next"]["level"] == 1 and "Pain 8/10" in eased["next"]["reason"]

    adherence = eased["adherence"]
    assert adherence["practice_days"] == 1 and adherence["expected_days"] == 7
    assert adherence["score"] == 14 and adherence["band"] == "low"
    assert adherence["last_14_days"][-1]["done"] is True
    assert eased["attempts"][0]["mode"] == "game"

    assert (
        client.get(
            f"/api/v1/treatment-plans/{plan_id}/coach", headers=tokens["other"]
        ).status_code
        == 403
    )
