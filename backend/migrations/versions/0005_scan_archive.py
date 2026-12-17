"""Soft removal of imaging studies by a doctor (C6)."""

import sqlalchemy as sa
from alembic import op

revision = "0005_scan_archive"
down_revision = "0004_account_tokens"


def upgrade():
    op.add_column("scan", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "scan",
        sa.Column(
            "archived_by",
            sa.Integer(),
            sa.ForeignKey("staff.staff_id", ondelete="RESTRICT", name="scan_archived_by_fkey"),
            nullable=True,
        ),
    )
    op.create_check_constraint(
        "scan_archive_has_actor",
        "scan",
        "(archived_at IS NULL AND archived_by IS NULL) OR "
        "(archived_at IS NOT NULL AND archived_by IS NOT NULL)",
    )


def downgrade():
    op.drop_constraint("scan_archive_has_actor", "scan", type_="check")
    op.drop_constraint("scan_archived_by_fkey", "scan", type_="foreignkey")
    op.drop_column("scan", "archived_by")
    op.drop_column("scan", "archived_at")
