"""Request/response schemas for the staff-session shop admin API (/admin/shop).

Inputs reject unknown fields, matching the catalog schemas. Prices are whole
kyat (strict integers). A wizard payload describes a whole product in one
request: basics, variants (with per-variant or product-wide price and target
quantity) and images. ``public_code`` and variant SKUs are always generated
by the server; a ``sku`` sent on create is ignored, and on update it only
identifies which existing variant a payload row refers to.
"""

import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.modules.products.schemas import (
    Description,
    FulfilmentMode,
    Label,
    Name,
    Price,
    ProductStatus,
    ShortText,
    Sku,
    Slug,
)

# Wizard image: an https:// URL, or a same-origin path served by the
# frontend (seeded covers like /products/tee.jpg, /logo.png). A single
# leading slash only -- //host and /\host are protocol-relative URLs, and
# schemes such as javascript:/data: never match. No lookahead: pydantic's
# Rust regex engine does not support it (SchemaError at import time).
ImageUrl = Annotated[
    str,
    StringConstraints(max_length=2048, pattern=r"^(?:https://\S+|/[^/\\\s]\S*)$"),
]

# Target on-hand quantity for one variant at the default ("main") location.
Quantity = Annotated[int, Field(strict=True, ge=0, le=1_000_000)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


def _check_json(value: dict[str, Any]) -> dict[str, Any]:
    if len(value) > 50 or len(json.dumps(value)) > 4000:
        raise ValueError("too large (max 50 keys, 4000 characters)")
    return value


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ShopVariantIn(_Input):
    sku: Sku | None = None  # update only: identifies an existing variant
    size: Label | None = None
    color: Label | None = None
    extra: dict[str, Any] = {}
    is_active: bool = True
    price_mmk: Price | None = None  # falls back to the product-wide price
    quantity: Quantity | None = None  # target on-hand; None = leave stock as is

    @model_validator(mode="after")
    def _size(self) -> "ShopVariantIn":
        _check_json(self.extra)
        return self


class ShopImageIn(_Input):
    url: ImageUrl
    variant_index: Annotated[int, Field(strict=True, ge=0)] | None = None
    variant_sku: Sku | None = None
    color: Label | None = None  # link to the first payload variant with this color
    alt_text: Annotated[str, StringConstraints(max_length=200)] | None = None
    sort_order: int | None = None  # default: position in the payload list


class ShopProductCreate(_Input):
    name: Name
    category_slug: Slug
    category_name: ShortText | None = None  # used only if the category is created
    status: ProductStatus = "DRAFT"
    fulfilment_mode: FulfilmentMode = "STOCK"
    description: Description | None = None
    brand: ShortText | None = None
    attributes: dict[str, Any] = {}
    price_mmk: Price | None = None  # applied to variants without their own price
    variants: list[ShopVariantIn] = Field(default_factory=list, max_length=200)
    images: list[ShopImageIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def _size(self) -> "ShopProductCreate":
        _check_json(self.attributes)
        return self


class ShopProductUpdate(_Input):
    """Wizard edit. Omitted fields are left unchanged; ``variants``/``images``
    when present replace the current set (removed active variants are
    deactivated, never deleted). ``description``/``brand`` may be set to
    null explicitly to clear them."""

    name: Name | None = None
    category_slug: Slug | None = None
    category_name: ShortText | None = None
    status: ProductStatus | None = None
    fulfilment_mode: FulfilmentMode | None = None
    description: Description | None = None
    brand: ShortText | None = None
    attributes: dict[str, Any] | None = None
    price_mmk: Price | None = None
    variants: list[ShopVariantIn] | None = Field(default=None, max_length=200)
    images: list[ShopImageIn] | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def _rules(self) -> "ShopProductUpdate":
        for field in ("name", "category_slug", "status", "fulfilment_mode", "attributes"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        if self.attributes is not None:
            _check_json(self.attributes)
        return self


class StockAdjustIn(_Input):
    sku: Sku
    mode: Literal["delta", "set"]
    quantity: Annotated[int, Field(strict=True, ge=-1_000_000, le=1_000_000)]
    reason: Reason  # required: every manual correction must say why

    @model_validator(mode="after")
    def _rules(self) -> "StockAdjustIn":
        if self.mode == "delta" and self.quantity == 0:
            raise ValueError("quantity must not be zero for a delta adjustment")
        if self.mode == "set" and self.quantity < 0:
            raise ValueError("quantity must not be negative for a set adjustment")
        return self


# ---- responses ------------------------------------------------------------------------------
class CompletenessOut(BaseModel):
    has_product_id: bool
    has_price: bool
    has_quantity: bool
    has_image: bool
    visible: bool  # passes the public gate right now (see products service)
    missing: list[str]  # subset of: product_id, price, quantity, image, status


class ShopVariantOut(BaseModel):
    sku: str
    size: str | None
    color: str | None
    extra: dict[str, Any]
    is_active: bool
    price_mmk: int | None
    quantity_on_hand: int
    quantity_reserved: int  # unexpired active holds
    quantity_available: int  # on_hand - reserved, never below 0


class ShopImageOut(BaseModel):
    url: str | None
    variant_sku: str | None
    alt_text: str | None
    sort_order: int


class ShopProductOut(BaseModel):
    public_code: str
    name: str
    description: str | None
    brand: str | None
    category_slug: str
    category_name: str
    status: str
    fulfilment_mode: str
    attributes: dict[str, Any]
    completeness: CompletenessOut
    variants: list[ShopVariantOut]
    images: list[ShopImageOut]


class DashboardOut(BaseModel):
    products_total: int
    products_visible: int
    products_incomplete: int  # completeness.missing is non-empty
    variants_total: int
    # Active variants of ACTIVE, STOCK products only (preorder holds no stock):
    low_stock_variants: int  # 1..LOW_STOCK_THRESHOLD available
    out_of_stock_variants: int  # 0 available


class InventoryVariantOut(BaseModel):
    sku: str
    size: str | None
    color: str | None
    is_active: bool
    price_mmk: int | None
    on_hand: int
    reserved: int
    available: int


class InventoryProductOut(BaseModel):
    public_code: str
    name: str
    status: str
    variants: list[InventoryVariantOut]
