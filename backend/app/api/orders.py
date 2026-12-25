"""Checkout/orders API: public shop settings + orders, staff order admin.

Public: GET /shop/settings (never includes the static MMQR payload),
POST /orders, /orders/track, /orders/payment-reference (public order
detail carries the per-order dynamic ``mmqr_payload`` while an MMQR order
awaits payment/review). Staff: /admin/shop/settings (owner writes; admin
shape includes the static MMQR payload) and /admin/shop/orders (any staff
reads; transitions are role-checked in the service; payment verification
is cashier/owner only, warehouse gets 403; admin order responses never
carry ``mmqr_payload``).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import CurrentStaff, require_cashier_or_owner, require_owner
from app.database.session import get_db
from app.modules.auth.models import StaffUser
from app.modules.orders import service
from app.modules.orders.schemas import (
    AdminShopSettingsOut,
    OrderCreate,
    OrderDetailOut,
    OrderStatus,
    OrderSummaryOut,
    OrderTrackIn,
    OrderTransitionIn,
    PaymentReferenceIn,
    PaymentVerifyIn,
    PublicShopSettingsOut,
    ShopSettingsIn,
)

public_router = APIRouter(tags=["orders"])
admin_router = APIRouter(prefix="/admin/shop", tags=["shop-admin-orders"])
Db = Annotated[Session, Depends(get_db)]
Owner = Annotated[StaffUser, Depends(require_owner)]
CashierOrOwner = Annotated[StaffUser, Depends(require_cashier_or_owner)]


@public_router.get("/shop/settings")
def public_settings(db: Db) -> PublicShopSettingsOut:
    return service.get_public_settings(db)


@public_router.post("/orders", status_code=201)
def create_order(data: OrderCreate, db: Db) -> OrderDetailOut:
    return service.create_order(db, data)


@public_router.post("/orders/track")
def track_order(data: OrderTrackIn, db: Db) -> OrderDetailOut:
    return service.track_order(db, data)


@public_router.post("/orders/payment-reference")
def submit_payment_reference(data: PaymentReferenceIn, db: Db) -> OrderDetailOut:
    return service.submit_payment_reference(db, data)


@admin_router.get("/settings")
def admin_settings(user: CurrentStaff, db: Db) -> AdminShopSettingsOut:
    return service.get_admin_settings(db)


@admin_router.put("/settings")
def update_settings(data: ShopSettingsIn, user: Owner, db: Db) -> AdminShopSettingsOut:
    return service.update_settings(db, data, user)


@admin_router.get("/orders")
def list_orders(
    user: CurrentStaff,
    db: Db,
    status: Annotated[OrderStatus | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> list[OrderSummaryOut]:
    return service.list_orders(db, status=status, q=q)


@admin_router.get("/orders/{order_code}")
def get_order(order_code: str, user: CurrentStaff, db: Db) -> OrderDetailOut:
    return service.get_order_admin(db, order_code)


@admin_router.post("/orders/{order_code}/transition")
def transition_order(
    order_code: str, data: OrderTransitionIn, user: CurrentStaff, db: Db
) -> OrderDetailOut:
    return service.transition_order(db, order_code, data, user)


@admin_router.post("/orders/{order_code}/payment/verify")
def verify_payment(
    order_code: str, data: PaymentVerifyIn, user: CashierOrOwner, db: Db
) -> OrderDetailOut:
    return service.verify_payment(db, order_code, data, user)
