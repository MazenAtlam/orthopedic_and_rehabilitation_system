"""Record versioning (B3.2) and optimistic concurrency (B3.3) for medical_record.

Revision ID: 0010_record_versions
Revises: 0009_insurance_and_sources
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0010_record_versions"
down_revision = "0009_insurance_and_sources"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "medical_record",
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
    )
    op.create_table(
        "medical_record_version",
        sa.Column(
            "version_id", sa.Integer(), sa.Identity(always=False), nullable=False
        ),
        sa.Column("record_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("change_kind", sa.String(length=20), nullable=False),
        sa.Column("changed_by", sa.Integer(), nullable=False),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["changed_by"], ["user.user_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["record_id"], ["medical_record.record_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("version_id"),
        sa.UniqueConstraint("record_id", "version", name="medical_record_version_key"),
    )
    op.create_index(
        op.f("ix_medical_record_version_record_id"),
        "medical_record_version",
        ["record_id"],
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_medical_record_version_record_id"), table_name="medical_record_version"
    )
    op.drop_table("medical_record_version")
    op.drop_column("medical_record", "version")
