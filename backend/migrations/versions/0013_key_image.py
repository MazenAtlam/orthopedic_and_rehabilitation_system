"""Annotated images saved from the viewer into the patient record (bonus B2)."""

import sqlalchemy as sa
from alembic import op

revision = "0013_key_image"
down_revision = "0012_inventory"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "key_image",
        sa.Column("key_image_id", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column(
            "scan_id",
            sa.Integer(),
            sa.ForeignKey("scan.scan_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "record_id",
            sa.Integer(),
            sa.ForeignKey("medical_record.record_id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "created_by",
            sa.Integer(),
            sa.ForeignKey("staff.staff_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("image_png", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("length(image_png) > 0", name="key_image_not_empty"),
    )
    op.create_index("ix_key_image_scan_id", "key_image", ["scan_id"])


def downgrade() -> None:
    op.drop_index("ix_key_image_scan_id", table_name="key_image")
    op.drop_table("key_image")
