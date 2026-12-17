"""Own-account profile endpoints (view and edit for every role)."""

from __future__ import annotations

from typing import Any

from flask import Blueprint, Response, current_app, jsonify, request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.v1.patients import _serialize as serialize_patient
from app.api.v1.patients import _validate_updates as validate_patient_updates
from app.api.v1.serializers import serialize_user
from app.auth import current_actor, load_actor, write_audit
from app.errors import ApiError, FieldError
from app.extensions import bcrypt, db
from app.hl7 import events as hl7_events
from app.models import Staff, User
from app.services.account_tokens import send_verification_email
from app.schemas import (
    ValidationError,
    as_email,
    as_person_name,
    as_phone,
    as_text,
    require_object,
)

profile_bp = Blueprint("profile", __name__, url_prefix="/profile")
profile_bp.before_request(load_actor)

PATIENT_FIELDS = frozenset(
    {
        "full_name",
        "birth_date",
        "gender",
        "phone",
        "address",
        "national_id",
        "emergency_contact",
    }
)
STAFF_FIELDS = frozenset({"full_name", "phone", "specialty"})


def _serialize_staff(staff: Staff) -> dict[str, Any]:
    """Return the staff fields shown on the profile page."""
    return {
        "staff_id": staff.staff_id,
        "user_id": staff.user_id,
        "full_name": staff.full_name,
        "staff_type": staff.staff_type.value,
        "specialty": staff.specialty,
        "license_no": staff.license_no,
        "phone": staff.phone,
    }


def _payload_for(user: User) -> dict[str, Any]:
    """Build the combined account + role profile response."""
    return {
        "user": {
            **serialize_user(user),
            "created_at": user.created_at.isoformat() if user.created_at else None,
        },
        "patient": (
            serialize_patient(user.patient_profile) if user.patient_profile else None
        ),
        "staff": _serialize_staff(user.staff_profile) if user.staff_profile else None,
    }


def _validate_staff_updates(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate the staff-editable profile fields."""
    errors: list[FieldError] = []
    values: dict[str, Any] = {}
    if "full_name" in payload:
        try:
            name = as_person_name(payload["full_name"], "full_name")
            if name is None:
                raise ValidationError(
                    [FieldError("full_name", "This field is required.", "required")]
                )
            values["full_name"] = name
        except ValidationError as exc:
            errors.extend(exc.errors)
    if "phone" in payload:
        try:
            values["phone"] = as_phone(payload["phone"], "phone", required=False)
        except ValidationError as exc:
            errors.extend(exc.errors)
    if "specialty" in payload:
        try:
            values["specialty"] = as_text(
                payload["specialty"], "specialty", max_length=100, required=False
            )
        except ValidationError as exc:
            errors.extend(exc.errors)
    if errors:
        raise ValidationError(errors)
    return values


def _current_user() -> User:
    user = db.session.get(User, current_actor().user_id)
    if user is None or not user.is_active:
        raise ApiError(401, "login", "Account is unavailable.")
    return user


@profile_bp.get("")
def get_profile() -> Response:
    """Return the signed-in account and its patient or staff profile."""
    user = _current_user()
    write_audit("profile_viewed", f"user:{user.user_id}")
    db.session.commit()
    return jsonify(_payload_for(user))


@profile_bp.put("")
def update_profile() -> Response:
    """Update the signed-in account's own email and profile fields.

    Changing the login email requires the current password. Role, account
    status and staff licence numbers stay admin-managed.
    """
    user = _current_user()
    payload = require_object(request.get_json(silent=True))
    role_fields = (
        PATIENT_FIELDS
        if user.patient_profile is not None
        else STAFF_FIELDS if user.staff_profile is not None else frozenset()
    )
    if "email" not in payload and not any(f in payload for f in role_fields):
        raise ValidationError(
            [FieldError("body", "At least one editable field is required.", "required")]
        )

    errors: list[FieldError] = []
    new_email: str | None = None
    if "email" in payload:
        try:
            new_email = as_email(payload["email"])
        except ValidationError as exc:
            errors.extend(exc.errors)
        if new_email is not None and new_email != user.email:
            current_password = payload.get("current_password")
            if not isinstance(current_password, str) or not bcrypt.verify(
                current_password, user.password_hash
            ):
                errors.append(
                    FieldError(
                        "current_password",
                        "Enter your current password to change the email.",
                        "invalid",
                    )
                )
        else:
            new_email = None

    role_values: dict[str, Any] = {}
    role_payload = {k: v for k, v in payload.items() if k in role_fields}
    if role_payload:
        try:
            if user.patient_profile is not None:
                role_values = validate_patient_updates(
                    role_payload, user.patient_profile.birth_date
                )
            else:
                role_values = _validate_staff_updates(role_payload)
        except ValidationError as exc:
            errors.extend(exc.errors)

    if errors:
        raise ValidationError(errors)

    if new_email is not None:
        taken = db.session.scalar(
            select(User.user_id).where(
                User.email == new_email, User.user_id != user.user_id
            )
        )
        if taken is not None:
            raise ApiError(
                409, "email_exists", "An account with this email already exists."
            )
        user.email = new_email
        if current_app.config["EMAIL_VERIFICATION_REQUIRED"]:
            user.email_verified_at = None
            db.session.flush()
            send_verification_email(user)

    target = user.patient_profile or user.staff_profile
    for field, value in role_values.items():
        setattr(target, field, value)

    write_audit("profile_updated", f"user:{user.user_id}")
    if user.patient_profile is not None:
        hl7_events.patient_updated(db.session(), user.patient_profile)
    response = jsonify(_payload_for(user))
    try:
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        raise ApiError(
            409, "conflict", "The update conflicts with existing data."
        ) from exc
    return response
