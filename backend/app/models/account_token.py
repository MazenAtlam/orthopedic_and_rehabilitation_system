"""Single-use email tokens for account verification and password reset."""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum as SqlEnum,
    ForeignKey,
    Identity,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class TokenPurpose(str, Enum):
    """Values of the ``account_token_purpose_values`` check constraint."""

    verify_email = "verify_email"
    reset_password = "reset_password"


class AccountToken(Base):
    """Only the SHA-256 of the emailed token is stored, never the token itself."""

    __tablename__ = "account_token"
    __table_args__ = (
        CheckConstraint(
            "expires_at > created_at", name="account_token_expiry_after_issue"
        ),
    )

    token_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("user.user_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    purpose: Mapped[TokenPurpose] = mapped_column(
        SqlEnum(
            TokenPurpose,
            name="account_token_purpose_values",
            native_enum=False,
            create_constraint=True,
        ),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    # The address the link was sent to; a verify token only counts while the
    # account still uses this address.
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    def __repr__(self) -> str:
        return f"<AccountToken(token_id={self.token_id!r}, purpose={self.purpose!r})>"
