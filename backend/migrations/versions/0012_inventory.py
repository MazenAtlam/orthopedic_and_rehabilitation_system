"""Track inventory balances and adjustments."""

import sqlalchemy as sa
from alembic import op

revision = "0012_inventory"
down_revision = "0011_exercise_coaching"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "stock_item",
        sa.Column("item_id", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column("sku", sa.String(36), nullable=False, unique=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("reorder_at", sa.Integer(), nullable=False),
        sa.CheckConstraint("quantity >= 0", name="stock_item_quantity_nonnegative"),
        sa.CheckConstraint("reorder_at >= 0", name="stock_item_threshold_nonnegative"),
    )
    op.create_table(
        "stock_movement",
        sa.Column("movement_id", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column(
            "item_id", sa.Integer(), sa.ForeignKey("stock_item.item_id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("user.user_id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("change", sa.Integer(), nullable=False),
        sa.Column("balance", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(160), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("change <> 0", name="stock_movement_change_nonzero"),
    )
    op.create_index("ix_stock_movement_item_id", "stock_movement", ["item_id"])


def downgrade() -> None:
    op.drop_table("stock_movement")
    op.drop_table("stock_item")
