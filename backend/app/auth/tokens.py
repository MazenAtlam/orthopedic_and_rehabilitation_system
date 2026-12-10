"""JWT issuance and revocation helpers for F01."""

from __future__ import annotations

import hashlib
import hmac
from typing import Any

from flask import current_app
from flask_jwt_extended import create_access_token, create_refresh_token, get_jwt

from app.extensions import revoke_current_token
from app.models import User

PASSWORD_VERSION_CLAIM = "pwv"


def password_version(password_hash: str) -> str:
    """Fingerprint of the current password, carried in every token.

    A keyed hash of the stored bcrypt hash: it reveals nothing about the
    password, and it changes whenever the password changes. Tokens whose
    ``pwv`` no longer matches are rejected, so a password reset signs out every
    existing session (access, refresh and viewer tokens) at once, in every
    process and after restarts, without a denylist.
    """
    secret = str(current_app.config["JWT_SECRET_KEY"]).encode("utf-8")
    digest = hmac.new(secret, b"pwv|" + password_hash.encode("utf-8"), hashlib.sha256)
    return digest.hexdigest()[:32]


def password_version_matches(claims: dict[str, Any], password_hash: str) -> bool:
    """True if a token's ``pwv`` claim belongs to the current password."""
    claimed = claims.get(PASSWORD_VERSION_CLAIM)
    return isinstance(claimed, str) and hmac.compare_digest(
        claimed, password_version(password_hash)
    )


def claims_for(user: User) -> dict[str, Any]:
    """Build the small claim set needed by RBAC checks and session validity."""
    return {
        "role": user.role.value,
        "patient_id": user.patient_profile.patient_id if user.patient_profile else None,
        "staff_id": user.staff_profile.staff_id if user.staff_profile else None,
        PASSWORD_VERSION_CLAIM: password_version(user.password_hash),
    }


def issue_access_token(identity: str, claims: dict[str, Any]) -> str:
    """Issue a fresh access token for an existing authenticated identity."""
    return str(create_access_token(identity=identity, additional_claims=claims))


def issue_tokens(user: User) -> tuple[str, str]:
    """Return an access token and a refresh token for an active account."""
    claims = claims_for(user)
    identity = str(user.user_id)
    return (
        create_access_token(identity=identity, additional_claims=claims),
        create_refresh_token(identity=identity, additional_claims=claims),
    )


def revoke_current_refresh_token() -> None:
    """Denylist the refresh token in the current request context."""
    revoke_current_token()


def current_token_id() -> str | None:
    """Return the ``jti`` of the token in the current request context."""
    jti = get_jwt().get("jti")
    return jti if isinstance(jti, str) else None
