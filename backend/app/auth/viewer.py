"""Short-lived viewer tokens that let OHIF read exactly one study through Nginx.

The token is a separate HS256 JWT signed with a key derived from
``JWT_SECRET_KEY`` and a dedicated audience, so it can never be used as an API
access token. It is delivered as an HttpOnly cookie (``vt_<scan_id>``); Nginx
asks ``/api/v1/viewer/authorize`` before every OHIF or DICOMweb request and
only forwards requests for a study UID that a valid cookie allows.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, unquote, urlsplit

import jwt
from flask import current_app
from sqlalchemy import select

from app.auth.tokens import PASSWORD_VERSION_CLAIM, password_version
from app.extensions import db
from app.models import Scan, User

AUDIENCE = "ortho-viewer"
COOKIE_PREFIX = "vt_"
_STUDY_PATH = re.compile(r"^/dicom-web/studies/([0-9.]+)(?:/|$)")
_UID = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*))+")


def _key() -> bytes:
    secret = str(current_app.config["JWT_SECRET_KEY"]).encode("utf-8")
    return hmac.new(secret, b"ortho-viewer-token-v1", hashlib.sha256).digest()


def lifetime() -> timedelta:
    return timedelta(minutes=int(current_app.config["VIEWER_TOKEN_MINUTES"]))


def _current_password_hash(user_id: int) -> str | None:
    return db.session.scalar(
        select(User.password_hash).where(
            User.user_id == user_id, User.is_active.is_(True)
        )
    )


def issue_viewer_token(user_id: int, scan_id: int, study_uid: str) -> str:
    now = datetime.now(timezone.utc)
    password_hash = _current_password_hash(user_id) or ""
    claims = {
        "aud": AUDIENCE,
        "sub": str(user_id),
        "scan": scan_id,
        "study": study_uid,
        # Ends the cookie when the password is reset (same rule as API tokens).
        PASSWORD_VERSION_CLAIM: password_version(password_hash),
        "iat": now,
        "exp": now + lifetime(),
    }
    return jwt.encode(claims, _key(), algorithm="HS256")


def allowed_studies(cookies: dict[str, str]) -> set[str]:
    """Return the study UIDs granted by all valid viewer cookies."""
    allowed: set[str] = set()
    for name, value in cookies.items():
        if not name.startswith(COOKIE_PREFIX):
            continue
        try:
            claims = jwt.decode(value, _key(), algorithms=["HS256"], audience=AUDIENCE)
        except jwt.PyJWTError:
            continue
        study = claims.get("study")
        if not (isinstance(study, str) and _UID.fullmatch(study)):
            continue
        if not _still_signed_in(claims):
            continue
        allowed.add(study)
    if allowed:
        # A study a doctor removed stops opening at once, even with a live cookie.
        removed = db.session.scalars(
            select(Scan.study_uid).where(
                Scan.study_uid.in_(allowed), Scan.archived_at.is_not(None)
            )
        ).all()
        allowed -= set(removed)
    return allowed


def _still_signed_in(claims: dict[str, object]) -> bool:
    """The account is active and the password has not changed since issue."""
    subject = claims.get("sub")
    claimed = claims.get(PASSWORD_VERSION_CLAIM)
    if not isinstance(subject, str) or not subject.isdecimal():
        return False
    if not isinstance(claimed, str):
        return False
    password_hash = _current_password_hash(int(subject))
    if password_hash is None:
        return False
    return hmac.compare_digest(claimed, password_version(password_hash))


def requested_studies(original_uri: str) -> set[str] | None:
    """Return the study UIDs a DICOMweb request touches, or None if unscoped."""
    parts = urlsplit(original_uri)
    path = unquote(parts.path)
    match = _STUDY_PATH.match(path)
    if match:
        return {match.group(1)}
    if path.rstrip("/") in ("/dicom-web/studies", "/dicom-web/series"):
        values = parse_qs(parts.query).get("StudyInstanceUID", [])
        uids = {
            uid.strip()
            for value in values
            for uid in re.split(r"[\\,]", value)
            if uid.strip()
        }
        return uids or None
    return None


def is_request_allowed(original_uri: str, cookies: dict[str, str]) -> bool:
    """Decide whether Nginx may forward one viewer request to Orthanc."""
    allowed = allowed_studies(cookies)
    if not allowed:
        return False
    path = unquote(urlsplit(original_uri).path)
    if ".." in path:
        return False
    if path.startswith("/ohif/"):
        # The OHIF application itself (HTML, JS, app-config) holds no patient data.
        return True
    if path.startswith("/dicom-web/"):
        wanted = requested_studies(original_uri)
        return bool(wanted) and wanted is not None and wanted <= allowed
    return False
