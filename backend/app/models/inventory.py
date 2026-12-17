"""Persistent clinic stock and its movement history."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Identity, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class StockItem(Base):
    __tablename__ = "stock_item"
    __table_args__ = (
        CheckConstraint("quantity >= 0", name="stock_item_quantity_nonnegative"),
        CheckConstraint("reorder_at >= 0", name="stock_item_threshold_nonnegative"),
    )

    item_id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    sku: Mapped[str] = mapped_column(String(36), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    quantity: Mapped[int] = mapped_column(default=0)
    reorder_at: Mapped[int]


class StockMovement(Base):
    __tablename__ = "stock_movement"
    __table_args__ = (
        CheckConstraint("change <> 0", name="stock_movement_change_nonzero"),
    )

    movement_id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    item_id: Mapped[int] = mapped_column(
        ForeignKey("stock_item.item_id", ondelete="RESTRICT"), index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("user.user_id", ondelete="RESTRICT")
    )
    change: Mapped[int]
    balance: Mapped[int]
    reason: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
