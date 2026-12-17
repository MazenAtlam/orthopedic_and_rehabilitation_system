"""Email verification and password-reset tokens (C9, C10)."""

import sqlalchemy as sa
from alembic import op

revision = "0004_account_tokens"
down_revision = "0003_cdss_detections"


def upgrade():
    # Existing accounts were created before verification existed: mark them verified.
    op.add_column(
        "user",
        sa.Column(
            "email_verified_at",
            sa.DateTime(timezone=True),
            nullable=True,
            server_default=sa.func.now(),
        ),
    )
    op.create_table(
        "account_token",
        sa.Column("token_id", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("user.user_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("purpose", sa.String(length=14), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "purpose IN ('verify_email', 'reset_password')",
            name="account_token_purpose_values",
        ),
        sa.CheckConstraint(
            "expires_at > created_at", name="account_token_expiry_after_issue"
        ),
    )
    op.create_index("ix_account_token_user_id", "account_token", ["user_id"])


def downgrade():
    op.drop_index("ix_account_token_user_id", table_name="account_token")
    op.drop_table("account_token")
    op.drop_column("user", "email_verified_at")
