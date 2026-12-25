"""Request/response schemas for checkout, tracking and order admin.

Inputs reject unknown fields -- in particular a client can never send a
price; the server prices every line from the current offer. Money is whole
kyat (strict integers). The order detail shape is the contract the
storefront/admin frontend is built against; do not rename fields casually.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.modules.products.schemas import Sku

PaymentMethod = Literal["cod", "kbzpay", "wavepay", "mmqr"]
OrderStatus = Literal[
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
]
PaymentStatus = Literal["unpaid", "under_review", "paid", "rejected", "refunded"]

Fee = Annotated[int, Field(strict=True, ge=0, le=10_000_000_000)]
CustomerName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=30)]
Address = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Place = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Instructions = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
Reference = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
IdempotencyKey = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=8, max_length=100)
]
OrderCode = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _blank_to_none(value: object) -> object:
    """Forms send '' for an empty optional field; store that as null."""
    if isinstance(value, str) and not value.strip():
        return None
    return value


# ---- shop settings --------------------------------------------------------------------------
class ShopSettingsIn(_Input):
    """Full replacement (PUT): every field is sent, nullable ones may be null."""

    delivery_fee_yangon_mmk: Fee
    delivery_fee_other_mmk: Fee
    free_delivery_threshold_mmk: Fee | None
    kbzpay_display_name: Annotated[str, StringConstraints(max_length=100)] | None
    kbzpay_number: Annotated[str, StringConstraints(max_length=30)] | None
    wavepay_display_name: Annotated[str, StringConstraints(max_length=100)] | None
    wavepay_number: Annotated[str, StringConstraints(max_length=30)] | None
    mmqr_enabled: bool
    # Static merchant MMQR payload (EMV text). Validated in the service;
    # stored as pasted (outer whitespace stripped), never sent to the
    # public settings endpoint.
    mmqr_payload: Annotated[str, StringConstraints(max_length=1000)] | None
    mmqr_display_name: Annotated[str, StringConstraints(max_length=100)] | None
    cod_enabled: bool
    cod_areas_note: Annotated[str, StringConstraints(max_length=500)] | None
    reservation_expiry_hours: Annotated[int, Field(strict=True, ge=1, le=168)]

    @field_validator(
        "kbzpay_display_name",
        "kbzpay_number",
        "wavepay_display_name",
        "wavepay_number",
        "mmqr_payload",
        "mmqr_display_name",
        "cod_areas_note",
        mode="before",
    )
    @classmethod
    def _blank(cls, value: object) -> object:
        return _blank_to_none(value)

    @field_validator(
        "kbzpay_display_name",
        "kbzpay_number",
        "wavepay_display_name",
        "wavepay_number",
        "mmqr_payload",
        "mmqr_display_name",
        "cod_areas_note",
        mode="after",
    )
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        return value.strip() if value else None


class PublicShopSettingsOut(BaseModel):
    """Storefront settings. Deliberately has no ``mmqr_payload`` field:
    the static merchant payload is admin-only; the storefront only needs
    to know MMQR is offered and what name to show."""

    delivery_fee_yangon_mmk: int
    delivery_fee_other_mmk: int
    free_delivery_threshold_mmk: int | None
    kbzpay_display_name: str | None
    kbzpay_number: str | None
    wavepay_display_name: str | None
    wavepay_number: str | None
    mmqr_enabled: bool
    mmqr_display_name: str | None
    cod_enabled: bool
    cod_areas_note: str | None
    reservation_expiry_hours: int


class AdminShopSettingsOut(PublicShopSettingsOut):
    """Staff settings: public shape plus the static MMQR payload."""

    mmqr_payload: str | None


# ---- checkout / tracking --------------------------------------------------------------------
class OrderItemIn(_Input):
    sku: Sku
    quantity: Annotated[int, Field(strict=True, ge=1, le=100)]


class OrderCreate(_Input):
    customer_name: CustomerName
    phone: Phone
    address: Address
    city: Place
    township: Place
    instructions: Instructions | None = None
    payment_method: PaymentMethod
    payment_reference: Reference | None = None
    items: list[OrderItemIn] = Field(min_length=1, max_length=50)
    idempotency_key: IdempotencyKey

    @field_validator("instructions", "payment_reference", mode="before")
    @classmethod
    def _blank(cls, value: object) -> object:
        return _blank_to_none(value)


class OrderTrackIn(_Input):
    order_code: OrderCode
    phone: Phone


class PaymentReferenceIn(_Input):
    order_code: OrderCode
    phone: Phone
    payment_reference: Reference


# ---- admin actions --------------------------------------------------------------------------
class OrderTransitionIn(_Input):
    to_status: OrderStatus
    note: Note | None = None
    restock: bool | None = None  # only meaningful for to_status=refunded

    @field_validator("note", mode="before")
    @classmethod
    def _blank(cls, value: object) -> object:
        return _blank_to_none(value)


class PaymentVerifyIn(_Input):
    approve: bool
    note: Note | None = None

    @field_validator("note", mode="before")
    @classmethod
    def _blank(cls, value: object) -> object:
        return _blank_to_none(value)


# ---- responses ------------------------------------------------------------------------------
class OrderItemOut(BaseModel):
    product_code: str
    product_name: str
    sku: str
    colour: str | None
    size: str | None
    unit_price_mmk: int
    quantity: int
    line_total_mmk: int
    image_url: str | None


class OrderEventOut(BaseModel):
    status: str
    note: str | None
    created_at: datetime


class OrderSummaryOut(BaseModel):
    order_code: str
    status: str
    payment_status: str
    payment_method: str
    customer_name: str
    phone: str
    address: str
    city: str
    township: str
    instructions: str | None
    subtotal_mmk: int
    delivery_fee_mmk: int
    total_mmk: int
    items: list[OrderItemOut]
    payment_reference: str | None
    reservation_expires_at: datetime | None
    created_at: datetime


class OrderDetailOut(OrderSummaryOut):
    events: list[OrderEventOut]
    # Per-order dynamic MMQR payload (exact total, reference = order code)
    # for the customer to scan. Populated only in public checkout /
    # tracking / payment-reference responses while an MMQR order is
    # pending_payment/payment_review; always null in admin responses and
    # for other payment methods/statuses.
    mmqr_payload: str | None = None
