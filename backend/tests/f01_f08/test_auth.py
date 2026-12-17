"""F01 authentication and audit-flow integration tests."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import select

from app.extensions import db
from app.models import AuditLog
from tests.f01_f08.conftest import (
    SeedData,
    assert_error,
    auth_headers,
    login,
    mailed_token,
)


def registration(**overrides: Any) -> dict[str, Any]:
    """Build a valid patient registration payload."""
    payload: dict[str, Any] = {
        "full_name": "New Patient",
        "email": "new.patient@hcis.test",
        "password": "Test@12345",
        "birth_date": (date.today() - timedelta(days=365 * 30)).isoformat(),
        "gender": "female",
        "phone": "01055512345",
    }
    payload.update(overrides)
    return payload


def verify_new_patient(
    client: FlaskClient, email: str = "new.patient@hcis.test"
) -> None:
    token = mailed_token(client, "verify_email", email)
    response = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert response.status_code == 200, response.get_json()


def test_register_creates_patient_account(client: FlaskClient) -> None:
    response = client.post("/api/v1/auth/register", json=registration())
    assert response.status_code == 201, response.get_json()
    body = response.get_json()
    assert body["role"] == "patient"
    assert body["email"] == "new.patient@hcis.test"
    assert isinstance(body["patient_id"], int)
    assert body["user"]["full_name"] == "New Patient"
    assert body["user"]["email"] == "new.patient@hcis.test"
    assert body["verification_required"] is True
    verify_new_patient(client)

    profile = client.get(
        f"/api/v1/patients/{body['patient_id']}",
        headers=auth_headers(client, "new.patient@hcis.test"),
    )
    assert profile.status_code == 200, profile.get_json()
    assert profile.get_json()["full_name"] == "New Patient"


def test_register_allows_missing_phone(client: FlaskClient) -> None:
    response = client.post("/api/v1/auth/register", json=registration(phone=None))
    assert response.status_code == 201, response.get_json()
    verify_new_patient(client)
    profile = client.get(
        f"/api/v1/patients/{response.get_json()['patient_id']}",
        headers=auth_headers(client, "new.patient@hcis.test"),
    )
    assert profile.status_code == 200, profile.get_json()
    assert profile.get_json()["phone"] is None


def test_register_rejects_duplicate_email(client: FlaskClient) -> None:
    first = client.post("/api/v1/auth/register", json=registration())
    assert first.status_code == 201
    duplicate = client.post("/api/v1/auth/register", json=registration())
    assert_error(duplicate, 409, "email_exists")


def test_register_collects_field_errors(client: FlaskClient) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json=registration(birth_date="2999-01-01", gender="alien", phone="abc"),
    )
    body = assert_error(response, 422, "validation_failed")
    fields = {item["field"] for item in body["error"]["details"]}
    assert {"birth_date", "gender", "phone"}.issubset(fields)


def test_login_returns_access_token_and_refresh_cookie(
    client: FlaskClient, seed: SeedData
) -> None:
    response = login(client, seed.patient1_email)
    assert response.status_code == 200, response.get_json()
    body = response.get_json()
    assert body["token_type"] == "Bearer"
    assert body["expires_in"] > 0
    assert isinstance(body["access_token"], str)
    assert body["user"]["user_id"] == seed.patient1_user_id
    assert body["user"]["role"] == "patient"
    assert body["user"]["patient_id"] == seed.patient1_id
    assert body["user"]["full_name"] == "Patient One"
    assert client.get_cookie("refresh_token_cookie", path="/api/v1/auth") is not None


def test_five_failed_logins_then_temporary_block(
    client: FlaskClient, seed: SeedData
) -> None:
    for _ in range(4):
        assert_error(login(client, seed.patient1_email, "Wrong@12345"), 401, "login")

    locked = assert_error(
        login(client, seed.patient1_email, "Wrong@12345"), 429, "login_locked"
    )
    assert "Try again" in locked["error"]["message"]

    blocked = assert_error(login(client, seed.patient1_email), 429, "login_locked")
    assert blocked["error"]["code"] == "login_locked"


def test_refresh_issues_usable_access_token(
    client: FlaskClient, seed: SeedData
) -> None:
    first = login(client, seed.patient1_email)
    assert first.status_code == 200

    response = client.post("/api/v1/auth/refresh")
    assert response.status_code == 200, response.get_json()
    body = response.get_json()
    assert body["token_type"] == "Bearer"
    assert body["user"]["user_id"] == seed.patient1_user_id
    header = {"Authorization": f"Bearer {body['access_token']}"}
    profile = client.get(f"/api/v1/patients/{seed.patient1_id}", headers=header)
    assert profile.status_code == 200, profile.get_json()


def test_refresh_rejects_cross_site_origin(client: FlaskClient, seed: SeedData) -> None:
    assert login(client, seed.patient1_email).status_code == 200
    response = client.post(
        "/api/v1/auth/refresh", headers={"Origin": "https://evil.example"}
    )
    assert_error(response, 403, "forbidden")
    assert_error(
        client.post("/api/v1/auth/refresh", headers={"Origin": "null"}),
        403,
        "forbidden",
    )
    assert_error(
        client.post(
            "/api/v1/auth/refresh", headers={"Origin": "http://localhost:9999"}
        ),
        403,
        "forbidden",
    )


def test_logout_clears_refresh_cookie(client: FlaskClient, seed: SeedData) -> None:
    assert login(client, seed.patient1_email).status_code == 200
    response = client.post("/api/v1/auth/logout")
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["message"] == "Logged out."
    assert_error(client.post("/api/v1/auth/refresh"), 401, "login")


def test_logout_with_access_header_and_refresh_cookie_revokes_both(
    client: FlaskClient, seed: SeedData
) -> None:
    logged_in = login(client, seed.patient1_email)
    assert logged_in.status_code == 200
    access_token = logged_in.get_json()["access_token"]
    headers = {"Authorization": f"Bearer {access_token}"}

    refreshed = client.post("/api/v1/auth/refresh", headers=headers)
    assert refreshed.status_code == 200, refreshed.get_json()

    response = client.post("/api/v1/auth/logout", headers=headers)
    assert response.status_code == 200, response.get_json()
    assert_error(
        client.get(f"/api/v1/patients/{seed.patient1_id}", headers=headers),
        401,
        "revoked",
    )
    assert_error(client.post("/api/v1/auth/refresh"), 401, "login")
    assert_error(client.post("/api/v1/auth/logout"), 401, "login")


def test_login_missing_password_returns_400(client: FlaskClient) -> None:
    response = client.post("/api/v1/auth/login", json={"email": "nobody@hcis.test"})
    assert_error(response, 400, "bad_request")


def test_auth_events_are_audited(
    app: Flask, client: FlaskClient, seed: SeedData
) -> None:
    assert login(client, seed.patient1_email).status_code == 200
    assert client.post("/api/v1/auth/refresh").status_code == 200
    assert client.post("/api/v1/auth/logout").status_code == 200

    actions = set(db.session.scalars(select(AuditLog.action)).all())
    assert {"login", "token_refreshed", "logout"}.issubset(actions)


def test_unverified_account_cannot_sign_in_until_link_is_used(
    client: FlaskClient,
) -> None:
    assert client.post("/api/v1/auth/register", json=registration()).status_code == 201
    assert_error(login(client, "new.patient@hcis.test"), 403, "email_not_verified")
    # Wrong password still reads as a normal failed login (no account hints).
    assert_error(login(client, "new.patient@hcis.test", "Wrong@12345"), 401, "login")

    # A resend voids the first link.
    first = mailed_token(client, "verify_email", "new.patient@hcis.test")
    resend = client.post(
        "/api/v1/auth/resend-verification", json={"email": "new.patient@hcis.test"}
    )
    assert resend.status_code == 200
    second = mailed_token(client, "verify_email", "new.patient@hcis.test")
    assert first != second
    assert_error(
        client.post("/api/v1/auth/verify-email", json={"token": first}),
        400,
        "invalid_token",
    )
    ok = client.post("/api/v1/auth/verify-email", json={"token": second})
    assert ok.status_code == 200, ok.get_json()
    assert login(client, "new.patient@hcis.test").status_code == 200
    # The link works once.
    assert_error(
        client.post("/api/v1/auth/verify-email", json={"token": second}),
        400,
        "invalid_token",
    )


def test_verification_email_has_a_button_link(client: FlaskClient) -> None:
    client.post("/api/v1/auth/register", json=registration())
    mailbox = client.get("/api/v1/auth/dev-mailbox").get_json()["messages"]
    message = next(m for m in mailbox if m["kind"] == "verify_email")
    assert "/verify-email?token=" in message["html"]
    assert ">Verify email</a>" in message["html"]


def request_reset(client: FlaskClient, email: str) -> str:
    response = client.post("/api/v1/auth/forgot-password", json={"email": email})
    assert response.status_code == 200, response.get_json()
    return mailed_token(client, "reset_password", email)


def test_reset_password_changes_password(client: FlaskClient, seed: SeedData) -> None:
    token = request_reset(client, seed.patient1_email)
    response = client.post(
        "/api/v1/auth/reset-password",
        json={
            "token": token,
            "new_password": "NewPass@2026",
            "confirm_password": "NewPass@2026",
        },
    )
    assert response.status_code == 200, response.get_json()
    assert login(client, seed.patient1_email).status_code == 401
    assert login(client, seed.patient1_email, "NewPass@2026").status_code == 200
    actions = db.session.scalars(
        select(AuditLog.action).where(AuditLog.user_id == seed.patient1_user_id)
    ).all()
    assert "password_reset" in actions
    assert "password_reset_requested" in actions
    # The emailed link is single-use.
    assert_error(
        client.post(
            "/api/v1/auth/reset-password",
            json={
                "token": token,
                "new_password": "Other@2026",
                "confirm_password": "Other@2026",
            },
        ),
        400,
        "invalid_token",
    )


def test_reset_email_button_opens_reset_page(
    client: FlaskClient, seed: SeedData
) -> None:
    request_reset(client, seed.patient1_email)
    mailbox = client.get("/api/v1/auth/dev-mailbox").get_json()["messages"]
    message = next(m for m in mailbox if m["kind"] == "reset_password")
    assert "/reset-password?token=" in message["html"]
    assert ">Reset password</a>" in message["html"]


def test_reset_password_rejects_mismatch_and_short(
    client: FlaskClient, seed: SeedData
) -> None:
    token = request_reset(client, seed.patient1_email)
    body = assert_error(
        client.post(
            "/api/v1/auth/reset-password",
            json={
                "token": token,
                "new_password": "short",
                "confirm_password": "different",
            },
        ),
        422,
        "validation_failed",
    )
    fields = {item["field"] for item in body["error"]["details"]}
    assert "new_password" in fields
    body = assert_error(
        client.post(
            "/api/v1/auth/reset-password",
            json={
                "token": token,
                "new_password": "NewPass@2026",
                "confirm_password": "NewPass@2027",
            },
        ),
        422,
        "validation_failed",
    )
    assert body["error"]["details"][0]["field"] == "confirm_password"
    assert login(client, seed.patient1_email).status_code == 200


def test_forgot_password_is_generic_and_reset_needs_a_token(
    client: FlaskClient, seed: SeedData
) -> None:
    unknown = client.post(
        "/api/v1/auth/forgot-password", json={"email": "nobody@hcis.test"}
    )
    known = client.post(
        "/api/v1/auth/forgot-password", json={"email": seed.patient1_email}
    )
    assert unknown.status_code == known.status_code == 200
    assert unknown.get_json() == known.get_json()

    # The old email-only reset no longer works.
    payload = {
        "email": seed.patient1_email,
        "new_password": "NewPass@2026",
        "confirm_password": "NewPass@2026",
    }
    assert_error(
        client.post("/api/v1/auth/reset-password", json=payload), 400, "invalid_token"
    )
    statuses = [
        client.post(
            "/api/v1/auth/reset-password", json={**payload, "token": "x" * 43}
        ).status_code
        for _ in range(6)
    ]
    assert statuses[-1] == 429
    assert login(client, seed.patient1_email).status_code == 200


def test_reset_password_signs_out_every_existing_session(
    app: Flask, client: FlaskClient, seed: SeedData
) -> None:
    """After a reset, old access, refresh and viewer tokens stop working at once;
    only the new password can sign in."""
    from app.auth.viewer import is_request_allowed, issue_viewer_token

    # Browser A is signed in: access token + refresh cookie + a viewer cookie.
    signed_in = login(client, seed.patient1_email)
    assert signed_in.status_code == 200
    old_access = {"Authorization": f"Bearer {signed_in.get_json()['access_token']}"}
    assert client.get("/api/v1/profile", headers=old_access).status_code == 200
    with app.test_request_context():
        viewer_cookie = issue_viewer_token(seed.patient1_user_id, 1, "1.2.3")
        assert is_request_allowed(
            "/dicom-web/studies/1.2.3/series", {"vt_1": viewer_cookie}
        )

    # Browser B resets the password.
    other_browser = app.test_client()
    token = request_reset(other_browser, seed.patient1_email)
    reset = other_browser.post(
        "/api/v1/auth/reset-password",
        json={
            "token": token,
            "new_password": "NewPass@2026",
            "confirm_password": "NewPass@2026",
        },
    )
    assert reset.status_code == 200, reset.get_json()

    # Browser A is signed out everywhere, immediately.
    assert_error(client.get("/api/v1/profile", headers=old_access), 401, "login")
    assert_error(client.post("/api/v1/auth/refresh"), 401, "login")
    with app.test_request_context():
        assert not is_request_allowed(
            "/dicom-web/studies/1.2.3/series", {"vt_1": viewer_cookie}
        )

    # Only the new password works.
    assert login(client, seed.patient1_email).status_code == 401
    fresh = login(client, seed.patient1_email, "NewPass@2026")
    assert fresh.status_code == 200
    new_access = {"Authorization": f"Bearer {fresh.get_json()['access_token']}"}
    assert client.get("/api/v1/profile", headers=new_access).status_code == 200
    assert client.post("/api/v1/auth/refresh").status_code == 200


def test_token_without_password_version_is_rejected(
    app: Flask, client: FlaskClient, seed: SeedData
) -> None:
    """Tokens minted without the pwv claim (or before this rule) cannot be used."""
    from flask_jwt_extended import create_access_token

    with app.app_context():
        legacy = create_access_token(identity=str(seed.patient1_user_id))
    assert_error(
        client.get("/api/v1/profile", headers={"Authorization": f"Bearer {legacy}"}),
        401,
        "login",
    )


def test_local_registration_allows_login_and_preserves_optional_verification(client):
    client.application.config["EMAIL_VERIFICATION_REQUIRED"] = False
    try:
        response = client.post("/api/v1/auth/register", json=registration())
        assert response.status_code == 201
        assert response.json["verification_required"] is False
        assert auth_headers(client, "new.patient@hcis.test")
        resend = client.post(
            "/api/v1/auth/resend-verification",
            json={"email": "new.patient@hcis.test"},
        )
        assert resend.status_code == 200
        verify_new_patient(client)
    finally:
        client.application.config["EMAIL_VERIFICATION_REQUIRED"] = True
