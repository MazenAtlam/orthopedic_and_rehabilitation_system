"""Insurance coverage on invoices (2.14, 4.4) and import sources (2.18).

Revision ID: 0009_insurance_and_sources
Revises: 0008_clinical
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009_insurance_and_sources"
down_revision = "0008_clinical"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "insurance_coverage",
        sa.Column(
            "coverage_id", sa.Integer(), sa.Identity(always=False), nullable=False
        ),
        sa.Column("patient_id", sa.Integer(), nullable=False),
        sa.Column("payer_name", sa.String(length=120), nullable=False),
        sa.Column("member_id", sa.String(length=40), nullable=False),
        sa.Column("plan_name", sa.String(length=80), nullable=True),
        sa.Column("coverage_percent", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("active", sa.Boolean(), server_default="true", nullable=False),
        sa.CheckConstraint(
            "coverage_percent >= 0 AND coverage_percent <= 100",
            name="insurance_coverage_percent_range",
        ),
        sa.CheckConstraint(
            "valid_to IS NULL OR valid_to >= valid_from",
            name="insurance_coverage_dates",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["patient.patient_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("coverage_id"),
    )
    op.create_index(
        op.f("ix_insurance_coverage_patient_id"), "insurance_coverage", ["patient_id"]
    )
    op.add_column("invoice", sa.Column("coverage_id", sa.Integer(), nullable=True))
    op.create_index(op.f("ix_invoice_coverage_id"), "invoice", ["coverage_id"])
    op.create_foreign_key(
        "invoice_coverage_id_fkey",
        "invoice",
        "insurance_coverage",
        ["coverage_id"],
        ["coverage_id"],
        ondelete="RESTRICT",
    )
    op.add_column("allergy", sa.Column("source", sa.String(length=120), nullable=True))
    op.add_column("problem", sa.Column("source", sa.String(length=120), nullable=True))


def downgrade() -> None:
    op.drop_column("problem", "source")
    op.drop_column("allergy", "source")
    op.drop_constraint("invoice_coverage_id_fkey", "invoice", type_="foreignkey")
    op.drop_index(op.f("ix_invoice_coverage_id"), table_name="invoice")
    op.drop_column("invoice", "coverage_id")
    op.drop_index(
        op.f("ix_insurance_coverage_patient_id"), table_name="insurance_coverage"
    )
    op.drop_table("insurance_coverage")
