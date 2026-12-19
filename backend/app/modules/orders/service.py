"""Orders service: checkout, tracking, manual payment review, fulfilment.

Owns transactions like the other services. Checkout is ONE transaction:
gate/price validation, atomic stock reservations for every line, the order,
item snapshots, payment row and first event commit together or not at all,
so a multi-item order can never half-reserve or oversell.

Stock lifecycle: lines hold an ACTIVE inventory reservation while the order
is pending_payment/payment_review (expiring after the settings window;
expired orders auto-cancel lazily when accessed). Moving to paid/confirmed
extends the hold for fulfilment; shipping commits it (on_hand deducted);
cancelling releases it; a refund releases an unshipped hold, or restocks
on_hand for a shipped order when staff set restock=true.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnprocessableError,
)
from app.modules.auth import service as auth_service
from app.modules.auth.models import StaffUser
from app.modules.inventory import service as inventory_service
from app.modules.inventory.models import InventoryLocation, InventoryReservation
from app.modules.orders.models import (
    Order,
    OrderEvent,
    OrderItem,
    Payment,
    ShopSettings,
    order_code_seq,
)
from app.modules.orders.schemas import (
    OrderCreate,
    OrderDetailOut,
    OrderEventOut,
    OrderItemOut,
    OrderSummaryOut,
    OrderTrackIn,
    OrderTransitionIn,
    PaymentReferenceIn,
    PaymentVerifyIn,
    ShopSettingsIn,
    ShopSettingsOut,
)
from app.modules.products import service as catalog_service
from app.modules.products.models import Product, ProductVariant

# Allowed next statuses. paid / pending_payment / payment_review are reached
# only through payment verification / customer reference submission, never
# through the generic transition endpoint (enforced below).
TRANSITIONS: dict[str, set[str]] = {
    "pending_payment": {"confirmed", "payment_review", "cancelled"},
    "payment_review": {"paid", "pending_payment", "cancelled"},
    "paid": {"confirmed", "refund_pending"},
    "confirmed": {"processing", "cancelled", "refund_pending"},
    "processing": {"packing", "cancelled"},
    "packing": {"ready_for_dispatch"},
    "ready_for_dispatch": {"shipped"},
    "shipped": {"delivered"},
    "delivered": {"refund_pending"},
    "refund_pending": {"refunded"},
    "cancelled": set(),
    "refunded": set(),
}
# Targets each non-owner role may move an order to. Owner may do everything.
# Warehouse never verifies payments, cancels or refunds; cashier never packs.
WAREHOUSE_TARGETS = {"processing", "packing", "ready_for_dispatch", "shipped"}
CASHIER_TARGETS = {"confirmed", "cancelled", "delivered", "refund_pending", "refunded"}
EXPIRABLE_STATUSES = {"pending_payment", "payment_review"}
# Once paid/confirmed the hold is for fulfilment, not payment: extend it far
# beyond the payment window so stock is not freed while the order is packed.
FULFILMENT_HOLD_DAYS = 365


def _now() -> datetime:
    return datetime.now(UTC)


# ---- shop settings --------------------------------------------------------------------------
def _settings_row(session: Session) -> ShopSettings:
    """The singleton settings row, created with defaults if missing
    (migration 0005 seeds it; this is a safety net). Caller commits."""
    session.execute(pg_insert(ShopSettings).values(id=1).on_conflict_do_nothing())
    return session.execute(select(ShopSettings).where(ShopSettings.id == 1)).scalar_one()


def _settings_out(row: ShopSettings) -> ShopSettingsOut:
    return ShopSettingsOut(
        delivery_fee_yangon_mmk=row.delivery_fee_yangon_mmk,
        delivery_fee_other_mmk=row.delivery_fee_other_mmk,
        free_delivery_threshold_mmk=row.free_delivery_threshold_mmk,
        kbzpay_display_name=row.kbzpay_display_name,
        kbzpay_number=row.kbzpay_number,
        wavepay_display_name=row.wavepay_display_name,
        wavepay_number=row.wavepay_number,
        cod_enabled=row.cod_enabled,
        cod_areas_note=row.cod_areas_note,
        reservation_expiry_hours=row.reservation_expiry_hours,
    )


def get_settings(session: Session) -> ShopSettingsOut:
    row = _settings_row(session)
    session.commit()  # persist the safety-net row if it was just created
    return _settings_out(row)


def update_settings(
    session: Session, data: ShopSettingsIn, actor: StaffUser
) -> ShopSettingsOut:
    """Owner-only (enforced at the API). Full replacement, audit-logged.
    Payment numbers are deliberately kept out of the audit details."""
    row = _settings_row(session)
    for field in ShopSettingsIn.model_fields:
        setattr(row, field, getattr(data, field))
    auth_service.record_audit(
        session,
        actor=actor,
        action="shop.settings.update",
        entity_type="shop_settings",
        entity_id="1",
        details={
            "delivery_fee_yangon_mmk": data.delivery_fee_yangon_mmk,
            "delivery_fee_other_mmk": data.delivery_fee_other_mmk,
            "free_delivery_threshold_mmk": data.free_delivery_threshold_mmk,
            "cod_enabled": data.cod_enabled,
            "reservation_expiry_hours": data.reservation_expiry_hours,
        },
    )
    session.commit()
    return _settings_out(row)


def delivery_fee(settings: ShopSettings, city: str, subtotal_mmk: int) -> int:
    threshold = settings.free_delivery_threshold_mmk
    if threshold is not None and threshold > 0 and subtotal_mmk >= threshold:
        return 0
    lowered = city.casefold()
    if "yangon" in lowered or "ရန်ကုန်" in city:
        return settings.delivery_fee_yangon_mmk
    return settings.delivery_fee_other_mmk


# ---- loading and views ----------------------------------------------------------------------
def _load_order(session: Session, code: str) -> Order | None:
    stmt = (
        select(Order)
        .where(Order.order_code == code)
        .options(selectinload(Order.items), selectinload(Order.events))
        .execution_options(populate_existing=True)
    )
    return session.execute(stmt).unique().scalar_one_or_none()


def _require_order(session: Session, code: str) -> Order:
    order = _load_order(session, code)
    if order is None:
        raise NotFoundError("Order not found")
    return order


def _lock_order(session: Session, code: str) -> Order:
    """Lock the order row so transitions/verification/expiry serialize."""
    order = session.execute(
        select(Order)
        .where(Order.order_code == code)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if order is None:
        raise NotFoundError("Order not found")
    return _require_order(session, code)


def _item_out(item: OrderItem) -> OrderItemOut:
    return OrderItemOut(
        product_code=item.product_code,
        product_name=item.product_name,
        sku=item.sku,
        colour=item.colour,
        size=item.size,
        unit_price_mmk=item.unit_price_mmk,
        quantity=item.quantity,
        line_total_mmk=item.line_total_mmk,
        image_url=item.image_url,
    )


def _summary_out(order: Order) -> OrderSummaryOut:
    return OrderSummaryOut(
        order_code=order.order_code,
        status=order.status,
        payment_status=order.payment_status,
        payment_method=order.payment_method,
        customer_name=order.customer_name,
        phone=order.phone,
        address=order.address,
        city=order.city,
        township=order.township,
        instructions=order.instructions,
        subtotal_mmk=order.subtotal_mmk,
        delivery_fee_mmk=order.delivery_fee_mmk,
        total_mmk=order.total_mmk,
        items=[_item_out(item) for item in order.items],
        payment_reference=order.payment_reference,
        reservation_expires_at=order.reservation_expires_at,
        created_at=order.created_at,
    )


def _detail_out(order: Order) -> OrderDetailOut:
    return OrderDetailOut(
        **_summary_out(order).model_dump(),
        events=[
            OrderEventOut(status=e.status, note=e.note, created_at=e.created_at)
            for e in order.events
        ],
    )


def _detail(session: Session, code: str) -> OrderDetailOut:
    return _detail_out(_require_order(session, code))


def _add_event(
    session: Session,
    order: Order,
    status: str,
    note: str | None,
    actor: StaffUser | None = None,
) -> None:
    session.add(
        OrderEvent(
            order_id=order.id,
            status=status,
            note=note,
            actor_user_id=actor.id if actor else None,
        )
    )


def _normalize_phone(phone: str) -> str:
    """Digits only, with Myanmar country code folded to the local 09 form,
    so tracking works whether the customer types 09..., +959... or spaces."""
    digits = "".join(ch for ch in phone if ch.isdigit())
    if digits.startswith("95") and len(digits) > 9:
        digits = "0" + digits[2:]
    return digits


def _phone_matches(order: Order, phone: str) -> bool:
    return _normalize_phone(order.phone) == _normalize_phone(phone)


# ---- reservation expiry (lazy) --------------------------------------------------------------
def _release_order_holds(session: Session, order: Order, now: datetime, *, expired: bool) -> None:
    for item in order.items:
        if item.reservation_id is not None:
            inventory_service.release_in_transaction(
                session, item.reservation_id, now=now, expired=expired
            )


def _extend_order_holds(session: Session, order: Order, expires_at: datetime) -> None:
    ids = [i.reservation_id for i in order.items if i.reservation_id is not None]
    if not ids:
        return
    for reservation in session.execute(
        select(InventoryReservation).where(
            InventoryReservation.id.in_(ids),
            InventoryReservation.status == "ACTIVE",
        )
    ).scalars():
        reservation.expires_at = expires_at


def _reject_under_review_payments(session: Session, order: Order, note: str) -> None:
    for payment in session.execute(
        select(Payment).where(
            Payment.order_id == order.id, Payment.status == "under_review"
        )
    ).scalars():
        payment.status = "rejected"
        payment.note = note


def _expire_order(session: Session, order: Order, now: datetime) -> bool:
    """Auto-cancel an unpaid order whose reservation window has passed.
    No commit: the caller owns the transaction. Returns True if cancelled."""
    if order.status not in EXPIRABLE_STATUSES:
        return False
    if order.reservation_expires_at is None or order.reservation_expires_at > now:
        return False
    _release_order_holds(session, order, now, expired=True)
    order.status = "cancelled"
    if order.payment_status == "under_review":
        order.payment_status = "unpaid"
    _reject_under_review_payments(
        session, order, "Reservation expired before verification"
    )
    _add_event(
        session,
        order,
        "cancelled",
        "Reservation expired; order cancelled and stock released",
    )
    return True


def _expire_due_orders(session: Session, now: datetime) -> None:
    """Lazy sweep for admin list/detail and tracking access."""
    codes = list(
        session.execute(
            select(Order.order_code)
            .where(
                Order.status.in_(EXPIRABLE_STATUSES),
                Order.reservation_expires_at.is_not(None),
                Order.reservation_expires_at <= now,
            )
            .order_by(Order.reservation_expires_at)
            .limit(500)
        ).scalars()
    )
    changed = False
    for code in codes:
        order = session.execute(
            select(Order)
            .where(Order.order_code == code)
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if order is not None:
            changed = _expire_order(session, _require_order(session, code), now) or changed
    if changed:
        session.commit()
    else:
        session.rollback()


# ---- checkout -------------------------------------------------------------------------------
def create_order(session: Session, data: OrderCreate) -> OrderDetailOut:
    now = _now()
    existing_code = session.execute(
        select(Order.order_code).where(Order.idempotency_key == data.idempotency_key)
    ).scalar_one_or_none()
    if existing_code is not None:
        # Retry/double-submit: the original order, never a second reservation.
        order = _lock_order(session, existing_code)
        if _expire_order(session, order, now):
            session.commit()
        else:
            session.rollback()
        return _detail(session, existing_code)

    if data.payment_method == "cod" and data.payment_reference:
        raise UnprocessableError("payment_reference is only for KBZPay/WavePay orders")
    settings = _settings_row(session)
    if data.payment_method == "cod" and not settings.cod_enabled:
        session.rollback()
        raise UnprocessableError("Cash on Delivery is not available right now")

    # Merge duplicate SKUs, then validate every line against the public gate
    # (ACTIVE product + active variant + current price + stock available).
    merged: dict[str, int] = {}
    for item in data.items:
        merged[item.sku] = merged.get(item.sku, 0) + item.quantity
    variants = {
        v.sku: v
        for v in session.execute(
            select(ProductVariant)
            .where(ProductVariant.sku.in_(merged))
            .options(joinedload(ProductVariant.product).selectinload(Product.images))
        )
        .unique()
        .scalars()
    }
    prices = catalog_service.current_prices(session, [v.id for v in variants.values()])
    lines: list[tuple[ProductVariant, int, int]] = []  # variant, quantity, unit price
    for sku, quantity in sorted(merged.items()):
        variant = variants.get(sku)
        if (
            variant is None
            or not variant.is_active
            or variant.product.status != "ACTIVE"
            or variant.id not in prices
        ):
            session.rollback()
            raise UnprocessableError(f"Item {sku} is not available for ordering")
        if variant.product.fulfilment_mode != "STOCK":
            session.rollback()
            raise UnprocessableError(
                f"Item {sku} is preorder and cannot be ordered online yet"
            )
        lines.append((variant, quantity, prices[variant.id].price_mmk))

    subtotal = sum(price * quantity for _, quantity, price in lines)
    fee = delivery_fee(settings, data.city, subtotal)
    expires_at = now + timedelta(hours=settings.reservation_expiry_hours)
    has_reference = bool(data.payment_reference) and data.payment_method != "cod"
    status = "payment_review" if has_reference else "pending_payment"
    payment_status = "under_review" if has_reference else "unpaid"

    try:
        # Free holds whose window already passed, so their stock can sell.
        inventory_service.expire_due_for_variants(
            session, [v.id for v, _, _ in lines], now=now
        )
        location = inventory_service.ensure_default_location(session)
        number = session.execute(select(order_code_seq.next_value())).scalar_one()
        code = f"OM-O-{number:06d}"
        order = Order(
            order_code=code,
            idempotency_key=data.idempotency_key,
            customer_name=data.customer_name,
            phone=data.phone,
            address=data.address,
            city=data.city,
            township=data.township,
            instructions=data.instructions,
            payment_method=data.payment_method,
            payment_status=payment_status,
            status=status,
            subtotal_mmk=subtotal,
            delivery_fee_mmk=fee,
            total_mmk=subtotal + fee,
            payment_reference=data.payment_reference if has_reference else None,
            reservation_expires_at=expires_at,
        )
        session.add(order)
        session.flush()  # populate order.id before items/events reference it
        # Reserve in variant-id order so concurrent multi-item checkouts
        # lock balance rows in the same order and cannot deadlock.
        reservations: dict[uuid.UUID, InventoryReservation] = {}
        for variant, quantity, _price in sorted(lines, key=lambda line: str(line[0].id)):
            reservations[variant.id] = inventory_service.reserve_in_transaction(
                session,
                variant,
                location,
                quantity,
                expires_at=expires_at,
                reference_type="order",
                reference_id=code,
            )
        for variant, quantity, price in lines:
            product = variant.product
            image = next(
                (i for i in product.images if i.variant_id == variant.id),
                product.images[0] if product.images else None,
            )
            session.add(
                OrderItem(
                    order_id=order.id,
                    variant_id=variant.id,
                    reservation_id=reservations[variant.id].id,
                    product_code=product.public_code,
                    product_name=product.name,
                    sku=variant.sku,
                    colour=variant.color,
                    size=variant.size,
                    unit_price_mmk=price,
                    quantity=quantity,
                    line_total_mmk=price * quantity,
                    image_url=image.url if image else None,
                )
            )
        if has_reference:
            session.add(
                Payment(
                    order_id=order.id,
                    method=data.payment_method,
                    reference=data.payment_reference,
                    amount_mmk=order.total_mmk,
                    status="under_review",
                )
            )
        _add_event(
            session,
            order,
            status,
            "Order placed; payment reference received for review"
            if has_reference
            else "Order placed",
        )
        session.commit()
    except IntegrityError as exc:
        # Concurrent double-submit with the same idempotency key won the race.
        session.rollback()
        winner = session.execute(
            select(Order.order_code).where(Order.idempotency_key == data.idempotency_key)
        ).scalar_one_or_none()
        if winner is not None:
            return _detail(session, winner)
        raise ConflictError("Order conflicts with an existing record") from exc
    except Exception:
        session.rollback()
        raise
    return _detail(session, code)


def track_order(session: Session, data: OrderTrackIn) -> OrderDetailOut:
    order = _load_order(session, data.order_code)
    if order is None or not _phone_matches(order, data.phone):
        # Generic 404: never reveal whether the code or the phone was wrong.
        raise NotFoundError("Order not found")
    locked = _lock_order(session, data.order_code)
    if _expire_order(session, locked, _now()):
        session.commit()
    else:
        session.rollback()
    return _detail(session, data.order_code)


def submit_payment_reference(
    session: Session, data: PaymentReferenceIn
) -> OrderDetailOut:
    order = _load_order(session, data.order_code)
    if order is None or not _phone_matches(order, data.phone):
        raise NotFoundError("Order not found")
    now = _now()
    order = _lock_order(session, data.order_code)
    if _expire_order(session, order, now):
        session.commit()
        raise ConflictError("This order was cancelled because its reservation expired")
    if order.payment_method == "cod":
        session.rollback()
        raise UnprocessableError("Cash on Delivery orders do not take a payment reference")
    if order.status not in EXPIRABLE_STATUSES:
        session.rollback()
        raise ConflictError(f"Payment reference cannot be submitted for a {order.status} order")
    settings = _settings_row(session)
    expires_at = now + timedelta(hours=settings.reservation_expiry_hours)
    order.payment_reference = data.payment_reference
    order.status = "payment_review"
    order.payment_status = "under_review"
    order.reservation_expires_at = expires_at  # fresh window for staff review
    _extend_order_holds(session, order, expires_at)
    session.add(
        Payment(
            order_id=order.id,
            method=order.payment_method,
            reference=data.payment_reference,
            amount_mmk=order.total_mmk,
            status="under_review",
        )
    )
    _add_event(session, order, "payment_review", "Payment reference received for review")
    session.commit()
    return _detail(session, data.order_code)


# ---- admin ----------------------------------------------------------------------------------
def list_orders(
    session: Session, *, status: str | None, q: str | None
) -> list[OrderSummaryOut]:
    _expire_due_orders(session, _now())
    stmt = (
        select(Order)
        .options(selectinload(Order.items))
        .order_by(Order.created_at.desc(), Order.order_code.desc())
        .limit(500)
    )
    if status:
        stmt = stmt.where(Order.status == status)
    if q:
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        stmt = stmt.where(
            or_(
                Order.order_code.ilike(pattern, escape="\\"),
                Order.customer_name.ilike(pattern, escape="\\"),
                Order.phone.ilike(pattern, escape="\\"),
            )
        )
    orders = list(session.execute(stmt).unique().scalars())
    return [_summary_out(order) for order in orders]


def get_order_admin(session: Session, code: str) -> OrderDetailOut:
    _expire_due_orders(session, _now())
    return _detail(session, code)


def _check_transition_role(actor: StaffUser, to_status: str) -> None:
    if actor.role == "owner":
        return
    allowed = WAREHOUSE_TARGETS if actor.role == "warehouse" else CASHIER_TARGETS
    if to_status not in allowed:
        raise ForbiddenError("Your role cannot perform this action")


def _restock_refund(session: Session, order: Order, actor: StaffUser, restock: bool) -> None:
    """Refunded stock: an unshipped hold is simply released (on_hand never
    changed, so no restock movement); a shipped/delivered line goes back
    on_hand only when staff confirm the item returned sellable."""
    now = _now()
    for item in order.items:
        if item.reservation_id is None or item.variant_id is None:
            continue
        reservation = session.get(InventoryReservation, item.reservation_id)
        if reservation is None:
            continue
        if reservation.status == "ACTIVE":
            inventory_service.release_in_transaction(session, reservation.id, now=now)
        elif reservation.status == "COMMITTED" and restock:
            variant = session.get(ProductVariant, item.variant_id)
            location = session.get(InventoryLocation, reservation.location_id)
            if variant is not None and location is not None:
                inventory_service.apply_on_hand_change(
                    session,
                    variant,
                    location,
                    item.quantity,
                    reason="ADJUST",
                    note=f"refund restock {order.order_code}",
                    actor=str(actor.id),
                )


def transition_order(
    session: Session, code: str, data: OrderTransitionIn, actor: StaffUser
) -> OrderDetailOut:
    _check_transition_role(actor, data.to_status)
    now = _now()
    order = _lock_order(session, code)
    if _expire_order(session, order, now):
        session.commit()
        raise ConflictError("This order was cancelled because its reservation expired")
    try:
        if data.to_status in {"paid", "pending_payment", "payment_review"}:
            raise UnprocessableError(
                "Use payment verification / reference submission for that status"
            )
        if data.to_status not in TRANSITIONS[order.status]:
            raise ConflictError(
                f"Cannot move an order from {order.status} to {data.to_status}"
            )
        if data.to_status == "confirmed" and order.status == "pending_payment":
            if order.payment_method != "cod":
                raise UnprocessableError(
                    "KBZPay/WavePay orders must be paid before confirmation"
                )
        if data.to_status == "refund_pending" and order.payment_status != "paid":
            raise UnprocessableError("Only a paid order can enter refund; cancel it instead")

        from_status = order.status
        order.status = data.to_status
        if data.to_status == "cancelled":
            _release_order_holds(session, order, now, expired=False)
            if order.payment_status == "under_review":
                order.payment_status = "unpaid"
                _reject_under_review_payments(session, order, "Order cancelled")
        elif data.to_status == "shipped":
            for item in order.items:
                if item.reservation_id is not None:
                    inventory_service.commit_in_transaction(
                        session, item.reservation_id, now=now
                    )
        elif data.to_status == "delivered" and order.payment_method == "cod":
            order.payment_status = "paid"
            session.add(
                Payment(
                    order_id=order.id,
                    method="cod",
                    reference=None,
                    amount_mmk=order.total_mmk,
                    status="approved",
                    note="Cash collected on delivery",
                    verified_by_user_id=actor.id,
                    verified_at=now,
                )
            )
        elif data.to_status == "refunded":
            order.payment_status = "refunded"
            order.refund_restock = bool(data.restock)
            _restock_refund(session, order, actor, bool(data.restock))
        elif data.to_status in {"confirmed", "processing", "packing", "ready_for_dispatch"}:
            _extend_order_holds(session, order, now + timedelta(days=FULFILMENT_HOLD_DAYS))

        _add_event(session, order, data.to_status, data.note, actor)
        auth_service.record_audit(
            session,
            actor=actor,
            action="shop.order.transition",
            entity_type="order",
            entity_id=code,
            details={
                "from_status": from_status,
                "to_status": data.to_status,
                "restock": bool(data.restock) if data.to_status == "refunded" else None,
            },
        )
        session.commit()
    except Exception:
        session.rollback()
        raise
    return _detail(session, code)


def verify_payment(
    session: Session, code: str, data: PaymentVerifyIn, actor: StaffUser
) -> OrderDetailOut:
    """Cashier/owner only (enforced at the API; warehouse gets 403).
    Approve only after checking the money arrived in the real account --
    a customer reference/screenshot alone never approves a payment."""
    now = _now()
    order = _lock_order(session, code)
    if _expire_order(session, order, now):
        session.commit()
        raise ConflictError("This order was cancelled because its reservation expired")
    try:
        if order.status != "payment_review":
            raise ConflictError("This order is not awaiting payment verification")
        # Resolve every pending submission (the customer may have sent a
        # corrected reference); none may be left under_review afterwards.
        payments = list(
            session.execute(
                select(Payment).where(
                    Payment.order_id == order.id, Payment.status == "under_review"
                )
            ).scalars()
        )
        if not payments:
            payments = [
                Payment(
                    order_id=order.id,
                    method=order.payment_method,
                    reference=order.payment_reference,
                    amount_mmk=order.total_mmk,
                    status="under_review",
                )
            ]
            session.add(payments[0])
        for payment in payments:
            payment.verified_by_user_id = actor.id
            payment.verified_at = now
            payment.note = data.note
            payment.status = "approved" if data.approve else "rejected"
        if data.approve:
            order.status = "paid"
            order.payment_status = "paid"
            _extend_order_holds(session, order, now + timedelta(days=FULFILMENT_HOLD_DAYS))
            note = data.note or "Payment verified"
        else:
            order.status = "pending_payment"
            order.payment_status = "rejected"
            # Fresh window for the customer to pay again / correct the reference.
            settings = _settings_row(session)
            expires_at = now + timedelta(hours=settings.reservation_expiry_hours)
            order.reservation_expires_at = expires_at
            _extend_order_holds(session, order, expires_at)
            note = data.note or "Payment could not be verified; please check and resubmit"
        _add_event(session, order, order.status, note, actor)
        auth_service.record_audit(
            session,
            actor=actor,
            action="shop.order.payment_verify",
            entity_type="order",
            entity_id=code,
            details={"approve": data.approve, "method": order.payment_method},
        )
        session.commit()
    except Exception:
        session.rollback()
        raise
    return _detail(session, code)
