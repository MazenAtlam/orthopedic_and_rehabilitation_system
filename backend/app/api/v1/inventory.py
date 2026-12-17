"""Operations inventory API with audited, serialized stock adjustments."""

from flask import Blueprint, Response, jsonify, request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.auth import current_actor, load_actor, require_roles
from app.errors import ApiError
from app.extensions import db
from app.models import UserRole
from app.models.inventory import StockItem, StockMovement
from app.schemas import as_text, require_object
from app.utils.common import audit

inventory_bp = Blueprint("inventory", __name__, url_prefix="/operations/inventory")
inventory_bp.before_request(load_actor)


def describe(item: StockItem) -> dict[str, str | int | bool]:
    return {
        "item_id": item.item_id,
        "sku": item.sku,
        "name": item.name,
        "quantity": item.quantity,
        "reorder_at": item.reorder_at,
        "low_stock": item.quantity <= item.reorder_at,
    }


def integer(value: object, field: str, low: int) -> int:
    if type(value) is not int or not low <= value <= 1_000_000:
        raise ApiError(
            422, "validation_failed", f"{field} must be a valid whole number."
        )
    return value


@inventory_bp.get("")
@require_roles(UserRole.admin, UserRole.staff)
def list_stock() -> Response:
    items = db.session.scalars(select(StockItem).order_by(StockItem.sku))
    return jsonify([describe(item) for item in items])


@inventory_bp.post("")
@require_roles(UserRole.admin)
def create_stock() -> tuple[Response, int]:
    data = require_object(request.get_json(silent=True))
    sku = as_text(data.get("sku"), "sku", max_length=36)
    name = as_text(data.get("name"), "name", max_length=100)
    if not sku or not name:
        raise ApiError(422, "validation_failed", "SKU and item name are required.")
    item = StockItem(
        sku=sku.upper(),
        name=name,
        quantity=0,
        reorder_at=integer(data.get("reorder_at"), "Reorder level", 0),
    )
    db.session.add(item)
    try:
        db.session.flush()
        audit(db.session, "inventory.item.create", f"stock_item/{item.item_id}")
        response = jsonify(describe(item))
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        raise ApiError(
            409, "conflict", "An item with this SKU already exists."
        ) from exc
    return response, 201


@inventory_bp.get("/<int:item_id>/movements")
@require_roles(UserRole.admin, UserRole.staff)
def history(item_id: int) -> Response:
    if db.session.get(StockItem, item_id) is None:
        raise ApiError(404, "not_found", "Inventory item not found.")
    rows = db.session.scalars(
        select(StockMovement)
        .where(StockMovement.item_id == item_id)
        .order_by(StockMovement.movement_id.desc())
        .limit(100)
    )
    return jsonify(
        [
            {
                "movement_id": row.movement_id,
                "change": row.change,
                "balance": row.balance,
                "reason": row.reason,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ]
    )


@inventory_bp.post("/<int:item_id>/movements")
@require_roles(UserRole.admin)
def adjust_stock(item_id: int) -> tuple[Response, int]:
    data = require_object(request.get_json(silent=True))
    delta = integer(data.get("change"), "Adjustment", -1_000_000)
    reason = as_text(data.get("reason"), "reason", max_length=160)
    if not delta or not reason:
        raise ApiError(
            422, "validation_failed", "Enter a nonzero quantity and a reason."
        )
    item = db.session.scalar(
        select(StockItem).where(StockItem.item_id == item_id).with_for_update()
    )
    if item is None:
        raise ApiError(404, "not_found", "Inventory item not found.")
    balance = item.quantity + delta
    if not 0 <= balance <= 1_000_000:
        raise ApiError(
            409, "conflict", "Adjusted stock must be between 0 and 1,000,000."
        )
    item.quantity = balance
    db.session.add(
        StockMovement(
            item_id=item_id,
            user_id=current_actor().user_id,
            change=delta,
            balance=balance,
            reason=reason,
        )
    )
    audit(db.session, "inventory.adjust", f"stock_item/{item_id}")
    response = jsonify(describe(item))
    db.session.commit()
    return response, 201
