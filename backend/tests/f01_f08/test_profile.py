"""Own-account profile view and edit tests."""

from __future__ import annotations

from flask.testing import FlaskClient

from tests.f01_f08.conftest import (
    SeedData,
    assert_error,
    auth_headers,
    login,
    mailed_token,
)


def test_patient_views_and_edits_own_profile(
    client: FlaskClient, seed: SeedData
) -> None:
    headers = auth_headers(client, seed.patient1_email)
    response = client.get("/api/v1/profile", headers=headers)
    assert response.status_code == 200, response.get_json()
    body = response.get_json()
    assert body["user"]["email"] == seed.patient1_email
    assert body["patient"]["patient_id"] == seed.patient1_id
    assert body["staff"] is None

    response = client.put(
        "/api/v1/profile",
        headers=headers,
        json={"full_name": "Omar H. Updated", "address": "12 Nile St, Cairo"},
    )
    assert response.status_code == 200, response.get_json()
    body = response.get_json()
    assert body["patient"]["full_name"] == "Omar H. Updated"
    assert body["user"]["full_name"] == "Omar H. Updated"
    assert body["patient"]["address"] == "12 Nile St, Cairo"


def test_staff_edits_allowed_fields_only(client: FlaskClient, seed: SeedData) -> None:
    headers = auth_headers(client, seed.doctor_email)
    response = client.put(
        "/api/v1/profile",
        headers=headers,
        json={"specialty": "Sports medicine", "phone": "01005550101"},
    )
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["staff"]["specialty"] == "Sports medicine"

    body = assert_error(
        client.put("/api/v1/profile", headers=headers, json={"license_no": "X"}),
        422,
        "validation_failed",
    )
    assert body["error"]["details"][0]["field"] == "body"


def test_email_change_requires_current_password(
    client: FlaskClient, seed: SeedData
) -> None:
    headers = auth_headers(client, seed.patient1_email)
    body = assert_error(
        client.put(
            "/api/v1/profile", headers=headers, json={"email": "omar.new@hcis.test"}
        ),
        422,
        "validation_failed",
    )
    assert body["error"]["details"][0]["field"] == "current_password"

    assert_error(
        client.put(
            "/api/v1/profile",
            headers=headers,
            json={"email": seed.patient2_email, "current_password": seed.password},
        ),
        409,
        "email_exists",
    )

    response = client.put(
        "/api/v1/profile",
        headers=headers,
        json={"email": "omar.new@hcis.test", "current_password": seed.password},
    )
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["user"]["email_verified"] is False
    # The new address must be confirmed before it can be used to sign in.
    assert_error(login(client, "omar.new@hcis.test"), 403, "email_not_verified")
    token = mailed_token(client, "verify_email", "omar.new@hcis.test")
    assert (
        client.post("/api/v1/auth/verify-email", json={"token": token}).status_code
        == 200
    )
    assert login(client, "omar.new@hcis.test").status_code == 200


def test_admin_profile_and_auth_required(client: FlaskClient, seed: SeedData) -> None:
    assert client.get("/api/v1/profile").status_code == 401
    headers = auth_headers(client, seed.admin_email)
    body = client.get("/api/v1/profile", headers=headers).get_json()
    assert body["user"]["role"] == "admin"
    assert body["patient"] is None and body["staff"] is None
