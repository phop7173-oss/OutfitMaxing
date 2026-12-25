"""Order tables: orders, item snapshots, events, payments, shop settings.

Item rows snapshot everything the customer saw (name, colour, size, price,
image) so later catalog edits never rewrite a placed order. Payments are
manual (KBZPay/WavePay/MMQR reference verified by staff against the real
account); there is no payment-provider API. For MMQR the shop's static
merchant payload lives in shop settings and a per-order dynamic payload
(exact total + order code) is derived from it at read time, never stored
on the order. Shop settings is a singleton row (id = 1) the owner edits
in Admin.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Sequence,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

# Readable public order codes: OM-O-000123 (mirrors OM-P- product codes).
order_code_seq = Sequence("order_code_seq", metadata=Base.metadata)

ORDER_STATUSES = (
    "pending_payment",
    "payment_review",
    "paid",
    "confirmed",
    "processing",
    "packing",
    "ready_for_dispatch",
    "shipped",
    "delivered",
    "cancelled",
    "refund_pending",
    "refunded",
)
PAYMENT_METHODS = ("cod", "kbzpay", "wavepay", "mmqr")
PAYMENT_STATUSES = ("unpaid", "under_review", "paid", "rejected", "refunded")


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({','.join(repr(v) for v in values)})"


class ShopSettings(TimestampMixin, Base):
    """Singleton (id = 1): delivery fees, payment display details, COD switch."""

    __tablename__ = "shop_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="singleton"),
        CheckConstraint("delivery_fee_yangon_mmk >= 0", name="yangon_fee_non_negative"),
        CheckConstraint("delivery_fee_other_mmk >= 0", name="other_fee_non_negative"),
        CheckConstraint(
            "free_delivery_threshold_mmk IS NULL OR free_delivery_threshold_mmk >= 0",
            name="free_threshold_non_negative",
        ),
        CheckConstraint(
            "reservation_expiry_hours >= 1 AND reservation_expiry_hours <= 168",
            name="expiry_hours_valid",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    delivery_fee_yangon_mmk: Mapped[int] = mapped_column(
        BigInteger, default=0, server_default=text("0"), nullable=False
    )
    delivery_fee_other_mmk: Mapped[int] = mapped_column(
        BigInteger, default=0, server_default=text("0"), nullable=False
    )
    free_delivery_threshold_mmk: Mapped[int | None] = mapped_column(BigInteger)
    kbzpay_display_name: Mapped[str | None] = mapped_column(String(100))
    kbzpay_number: Mapped[str | None] = mapped_column(String(30))
    wavepay_display_name: Mapped[str | None] = mapped_column(String(100))
    wavepay_number: Mapped[str | None] = mapped_column(String(30))
    # MMQR: static merchant payload as issued by the bank/wallet. Admin-only
    # (never in public settings); customers only ever see a per-order
    # dynamic payload derived from it. See app/modules/orders/mmqr.py.
    mmqr_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    mmqr_payload: Mapped[str | None] = mapped_column(Text)
    mmqr_display_name: Mapped[str | None] = mapped_column(String(100))
    cod_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    cod_areas_note: Mapped[str | None] = mapped_column(String(500))
    reservation_expiry_hours: Mapped[int] = mapped_column(
        Integer, default=24, server_default=text("24"), nullable=False
    )


class Order(TimestampMixin, Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint(_in("status", ORDER_STATUSES), name="status_valid"),
        CheckConstraint(_in("payment_method", PAYMENT_METHODS), name="payment_method_valid"),
        CheckConstraint(_in("payment_status", PAYMENT_STATUSES), name="payment_status_valid"),
        CheckConstraint("subtotal_mmk >= 0", name="subtotal_non_negative"),
        CheckConstraint("delivery_fee_mmk >= 0", name="delivery_fee_non_negative"),
        CheckConstraint("total_mmk = subtotal_mmk + delivery_fee_mmk", name="total_matches"),
        Index("ix_orders_status_created", "status", "created_at"),
        Index("ix_orders_phone", "phone"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    order_code: Mapped[str] = mapped_column(String(20), unique=True)
    # Client-generated per checkout attempt; a retry returns the same order.
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True)
    customer_name: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str] = mapped_column(String(30))
    address: Mapped[str] = mapped_column(String(500))
    city: Mapped[str] = mapped_column(String(100))
    township: Mapped[str] = mapped_column(String(100))
    instructions: Mapped[str | None] = mapped_column(String(1000))
    payment_method: Mapped[str] = mapped_column(String(12))
    payment_status: Mapped[str] = mapped_column(
        String(12), default="unpaid", server_default=text("'unpaid'")
    )
    status: Mapped[str] = mapped_column(
        String(20), default="pending_payment", server_default=text("'pending_payment'")
    )
    subtotal_mmk: Mapped[int] = mapped_column(BigInteger)
    delivery_fee_mmk: Mapped[int] = mapped_column(BigInteger)
    total_mmk: Mapped[int] = mapped_column(BigInteger)
    # Latest customer-submitted payment reference (history in payments).
    payment_reference: Mapped[str | None] = mapped_column(String(100))
    reservation_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Recorded when a refund completes: did the returned stock go back on sale?
    refund_restock: Mapped[bool | None] = mapped_column(Boolean)

    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order", order_by="OrderItem.created_at, OrderItem.sku"
    )
    events: Mapped[list["OrderEvent"]] = relationship(
        back_populates="order", order_by="OrderEvent.created_at, OrderEvent.id"
    )
    payments: Mapped[list["Payment"]] = relationship(
        back_populates="order", order_by="Payment.created_at, Payment.id"
    )


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price_mmk > 0", name="unit_price_positive"),
        CheckConstraint("line_total_mmk = unit_price_mmk * quantity", name="line_total_matches"),
        Index("ix_order_items_order", "order_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    order_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE")
    )
    variant_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("product_variants.id", ondelete="RESTRICT")
    )
    reservation_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("inventory_reservations.id", ondelete="RESTRICT")
    )
    product_code: Mapped[str] = mapped_column(String(20))
    product_name: Mapped[str] = mapped_column(String(200))
    sku: Mapped[str] = mapped_column(String(64))
    colour: Mapped[str | None] = mapped_column(String(30))
    size: Mapped[str | None] = mapped_column(String(30))
    unit_price_mmk: Mapped[int] = mapped_column(BigInteger)
    quantity: Mapped[int] = mapped_column(Integer)
    line_total_mmk: Mapped[int] = mapped_column(BigInteger)
    image_url: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("clock_timestamp()"), nullable=False
    )

    order: Mapped[Order] = relationship(back_populates="items")


class OrderEvent(Base):
    """Append-only status history shown to the customer on tracking."""

    __tablename__ = "order_events"
    __table_args__ = (
        CheckConstraint(_in("status", ORDER_STATUSES), name="status_valid"),
        Index("ix_order_events_order_created", "order_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    order_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE")
    )
    status: Mapped[str] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(String(500))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("staff_users.id", ondelete="SET NULL")
    )
    # clock_timestamp() so events written in one transaction still order correctly.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("clock_timestamp()"), nullable=False
    )

    order: Mapped[Order] = relationship(back_populates="events")


class Payment(TimestampMixin, Base):
    """One manual payment submission/verification. Reference only for now;
    a screenshot upload (private R2) is a later increment."""

    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint(_in("method", PAYMENT_METHODS), name="method_valid"),
        CheckConstraint(
            "status IN ('under_review','approved','rejected')", name="status_valid"
        ),
        CheckConstraint("amount_mmk >= 0", name="amount_non_negative"),
        Index("ix_payments_order_created", "order_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    order_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE")
    )
    method: Mapped[str] = mapped_column(String(12))
    reference: Mapped[str | None] = mapped_column(String(100))
    amount_mmk: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(
        String(12), default="under_review", server_default=text("'under_review'")
    )
    note: Mapped[str | None] = mapped_column(String(500))
    verified_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("staff_users.id", ondelete="SET NULL")
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    order: Mapped[Order] = relationship(back_populates="payments")
