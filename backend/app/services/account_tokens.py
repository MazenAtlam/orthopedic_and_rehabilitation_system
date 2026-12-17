"""Issue and redeem single-use account tokens (verification and reset links)."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from flask import current_app
from sqlalchemy import select, update

from app.errors import ApiError
from app.extensions import db
from app.models import AccountToken, TokenPurpose, User
from app.services.mail import button_email, send_mail


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def issue_token(user: User, purpose: TokenPurpose) -> str:
    """Create a new token and void older unused tokens of the same purpose."""
    now = _now()
    db.session.execute(
        update(AccountToken)
        .where(
            AccountToken.user_id == user.user_id,
            AccountToken.purpose == purpose,
            AccountToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    raw = secrets.token_urlsafe(32)
    minutes = current_app.config["ACCOUNT_TOKEN_MINUTES"]
    db.session.add(
        AccountToken(
            user_id=user.user_id,
            purpose=purpose,
            token_hash=_hash(raw),
            email=user.email,
            created_at=now,
            expires_at=now + timedelta(minutes=minutes),
        )
    )
    return raw


def redeem_token(raw: object, purpose: TokenPurpose) -> User:
    """Return the token's account and mark the token used, or raise 400."""
    invalid = ApiError(
        400,
        "invalid_token",
        "This link is invalid, expired or already used. Request a new one.",
    )
    if not isinstance(raw, str) or not 20 <= len(raw) <= 128:
        raise invalid
    token = db.session.scalar(
        select(AccountToken)
        .where(AccountToken.token_hash == _hash(raw), AccountToken.purpose == purpose)
        .with_for_update()
    )
    now = _now()
    expires_at = token.expires_at if token is not None else now
    if expires_at.tzinfo is None:  # SQLite test databases drop the offset
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if token is None or token.used_at is not None or expires_at <= now:
        raise invalid
    user = db.session.get(User, token.user_id)
    if user is None or not user.is_active or user.email != token.email:
        raise invalid
    token.used_at = now
    return user


def _link(path: str, raw: str) -> str:
    base = current_app.config["FRONTEND_URL"].rstrip("/")
    return f"{base}{path}?token={raw}"


def send_verification_email(user: User) -> None:
    raw = issue_token(user, TokenPurpose.verify_email)
    minutes = current_app.config["ACCOUNT_TOKEN_MINUTES"]
    body_html, body_text = button_email(
        heading="Verify your email address",
        intro="Welcome to the Orthopedic & Rehabilitation System. Confirm that this "
        "address belongs to you to activate sign-in.",
        button_label="Verify email",
        link=_link("/verify-email", raw),
        footer=f"The link works once and expires in {minutes} minutes. "
        "If you did not create an account, ignore this email.",
    )
    send_mail(
        to=user.email,
        subject="Verify your OrthoRehab email",
        body_html=body_html,
        body_text=body_text,
        kind="verify_email",
    )


def send_password_reset_email(user: User) -> None:
    raw = issue_token(user, TokenPurpose.reset_password)
    minutes = current_app.config["ACCOUNT_TOKEN_MINUTES"]
    body_html, body_text = button_email(
        heading="Reset your password",
        intro="We received a request to reset the password for your account. "
        "Choose a new password with the button below.",
        button_label="Reset password",
        link=_link("/reset-password", raw),
        footer=f"The link works once and expires in {minutes} minutes. If you did "
        "not ask for this, ignore this email; your password stays the same.",
    )
    send_mail(
        to=user.email,
        subject="Reset your OrthoRehab password",
        body_html=body_html,
        body_text=body_text,
        kind="reset_password",
    )
