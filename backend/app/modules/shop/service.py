"""Shop admin service: product wizard, completeness, dashboard, stock adjust.

Owns transactions like the other services. The wizard create/update is ONE
transaction -- product, variants, prices (offers), images, initial/target
stock (inventory movements) and the audit entry commit together or not at
all -- so it builds rows directly instead of calling the per-step catalog /
inventory services, which each commit. It reuses their shared logic:
server-generated public codes and current-price lookup (products service),
the public visibility gate, excluded-category rule, and the inventory
service's no-commit stock change + stock totals.

Incomplete products are allowed here on purpose: a wizard product may be
ACTIVE with no price or no stock yet. It simply fails the public gate and
stays hidden from the storefront until price + quantity (+ image) are set;
the completeness checklist says what is missing. Unlike the interim
X-Admin-Key PATCH, the wizard sets status directly (the gate, not the
status transition, is what protects the storefront).
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.exceptions import AppError, ConflictError, NotFoundError, UnprocessableError
from app.modules.auth import service as auth_service
from app.modules.auth.models import StaffUser
from app.modules.inventory import service as inventory_service
from app.modules.products import service as catalog_service
from app.modules.products.models import (
    Offer,
    Product,
    ProductCategory,
    ProductImage,
    ProductVariant,
)
from app.modules.shop.schemas import (
    CompletenessOut,
    DashboardOut,
    InventoryProductOut,
    InventoryVariantOut,
    ShopImageIn,
    ShopImageOut,
    ShopProductCreate,
    ShopProductOut,
    ShopProductUpdate,
    ShopVariantIn,
    ShopVariantOut,
    StockAdjustIn,
)

WIZARD_CREATE_NOTE = "wizard create"
WIZARD_EDIT_NOTE = "wizard edit"


# ---- loading and views ----------------------------------------------------------------------
def _load_products(session: Session, code: str | None = None) -> list[Product]:
    stmt = (
        select(Product)
        .options(
            selectinload(Product.variants),
            selectinload(Product.images).selectinload(ProductImage.variant),
            joinedload(Product.category),
        )
        .order_by(Product.created_at.desc(), Product.public_code.desc())
        .execution_options(populate_existing=True)
    )
    if code is not None:
        stmt = stmt.where(Product.public_code == code)
    return list(session.execute(stmt).unique().scalars())


def _require_product(session: Session, code: str) -> Product:
    products = _load_products(session, code)
    if not products:
        raise NotFoundError("Product not found")
    return products[0]


def _context(
    session: Session, products: list[Product]
) -> tuple[dict[uuid.UUID, Offer], dict[uuid.UUID, dict[str, int]]]:
    """Current prices and stock totals for every variant of `products`."""
    variant_ids = [v.id for p in products for v in p.variants]
    prices = catalog_service.current_prices(session, variant_ids)
    stock = inventory_service.stock_totals(session, variant_ids)
    return prices, stock


def _completeness(
    product: Product,
    prices: dict[uuid.UUID, Offer],
    stock: dict[uuid.UUID, dict[str, int]],
) -> CompletenessOut:
    active = [v for v in product.variants if v.is_active]
    available = {v.id: stock.get(v.id, {}).get("available", 0) for v in product.variants}
    has_product_id = bool(product.public_code)
    has_price = any(v.id in prices for v in active)
    # PREORDER holds no physical stock, so quantity is not required (mirrors
    # the public gate in is_publicly_visible).
    has_quantity = product.fulfilment_mode == "PREORDER" or any(
        available[v.id] > 0 for v in active
    )
    has_image = bool(product.images)
    missing = []
    if not has_product_id:
        missing.append("product_id")
    if not has_price:
        missing.append("price")
    if not has_quantity:
        missing.append("quantity")
    if not has_image:
        missing.append("image")
    if product.status != "ACTIVE":
        missing.append("status")
    return CompletenessOut(
        has_product_id=has_product_id,
        has_price=has_price,
        has_quantity=has_quantity,
        has_image=has_image,
        visible=catalog_service.is_publicly_visible(product, prices, available),
        missing=missing,
    )


def _product_out(
    product: Product,
    prices: dict[uuid.UUID, Offer],
    stock: dict[uuid.UUID, dict[str, int]],
) -> ShopProductOut:
    return ShopProductOut(
        public_code=product.public_code,
        name=product.name,
        description=product.description,
        brand=product.brand,
        category_slug=product.category.slug,
        category_name=product.category.name,
        status=product.status,
        fulfilment_mode=product.fulfilment_mode,
        attributes=product.attributes,
        completeness=_completeness(product, prices, stock),
        variants=[
            ShopVariantOut(
                sku=v.sku,
                size=v.size,
                color=v.color,
                extra=v.extra,
                is_active=v.is_active,
                price_mmk=prices[v.id].price_mmk if v.id in prices else None,
                quantity_on_hand=stock.get(v.id, {}).get("on_hand", 0),
                quantity_reserved=stock.get(v.id, {}).get("reserved", 0),
                quantity_available=stock.get(v.id, {}).get("available", 0),
            )
            for v in product.variants
        ],
        images=[
            ShopImageOut(
                url=image.url,
                variant_sku=image.variant.sku if image.variant else None,
                alt_text=image.alt_text,
                sort_order=image.sort_order,
            )
            for image in product.images
        ],
    )


def _view(session: Session, code: str) -> ShopProductOut:
    product = _require_product(session, code)
    prices, stock = _context(session, [product])
    return _product_out(product, prices, stock)


def list_products(session: Session) -> list[ShopProductOut]:
    """Every product, including drafts and incomplete ones, newest first."""
    products = _load_products(session)
    prices, stock = _context(session, products)
    return [_product_out(p, prices, stock) for p in products]


def get_product(session: Session, code: str) -> ShopProductOut:
    return _view(session, code)


def dashboard(session: Session) -> DashboardOut:
    products = _load_products(session)
    prices, stock = _context(session, products)
    completeness = [_completeness(p, prices, stock) for p in products]
    low = out = 0
    for product in products:
        if product.status != "ACTIVE" or product.fulfilment_mode != "STOCK":
            continue
        for variant in product.variants:
            if not variant.is_active:
                continue
            available = stock.get(variant.id, {}).get("available", 0)
            if available <= 0:
                out += 1
            elif available <= inventory_service.LOW_STOCK_THRESHOLD:
                low += 1
    return DashboardOut(
        products_total=len(products),
        products_visible=sum(1 for c in completeness if c.visible),
        products_incomplete=sum(1 for c in completeness if c.missing),
        variants_total=sum(len(p.variants) for p in products),
        low_stock_variants=low,
        out_of_stock_variants=out,
    )


def _inventory_variant_out(
    variant: ProductVariant,
    prices: dict[uuid.UUID, Offer],
    stock: dict[uuid.UUID, dict[str, int]],
) -> InventoryVariantOut:
    totals = stock.get(variant.id, {})
    return InventoryVariantOut(
        sku=variant.sku,
        size=variant.size,
        color=variant.color,
        is_active=variant.is_active,
        price_mmk=prices[variant.id].price_mmk if variant.id in prices else None,
        on_hand=totals.get("on_hand", 0),
        reserved=totals.get("reserved", 0),
        available=totals.get("available", 0),
    )


def inventory_grouped(session: Session) -> list[InventoryProductOut]:
    products = _load_products(session)
    prices, stock = _context(session, products)
    return [
        InventoryProductOut(
            public_code=p.public_code,
            name=p.name,
            status=p.status,
            variants=[_inventory_variant_out(v, prices, stock) for v in p.variants],
        )
        for p in products
    ]


# ---- wizard helpers -------------------------------------------------------------------------
def _flush_or_conflict(session: Session, what: str) -> None:
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        diag = getattr(exc.orig, "diag", None)
        name = getattr(diag, "constraint_name", None)
        message = catalog_service.CONFLICT_MESSAGES.get(
            name, f"{what} conflicts with an existing record"
        )
        raise ConflictError(message) from exc


def _category_for(
    session: Session, slug: str, name: str | None
) -> ProductCategory:
    """Existing category by slug, or a new one (excluded-category rule applies)."""
    category = session.execute(
        select(ProductCategory).where(ProductCategory.slug == slug)
    ).scalar_one_or_none()
    if category is not None:
        return category
    display_name = name or slug.replace("-", " ").title()
    if catalog_service.is_excluded_category(display_name, slug):
        raise UnprocessableError(
            "This category is not allowed: the shop does not sell watches, electronics, "
            "battery-powered products or cosmetics"
        )
    category = ProductCategory(name=display_name, slug=slug)
    session.add(category)
    _flush_or_conflict(session, "Category")
    return category


def _validate_variant_rows(rows: list[ShopVariantIn]) -> None:
    skus = [r.sku for r in rows if r.sku]
    if len(skus) != len(set(skus)):
        raise UnprocessableError("The same SKU appears twice in the variants list")
    combos = [(r.size or "", r.color or "") for r in rows]
    if len(combos) != len(set(combos)):
        raise UnprocessableError("Two variants have the same size and color")


def _next_sku(public_code: str, taken: set[str]) -> str:
    """Server-generated SKU: <public_code>-V01, -V02, ... (first free number)."""
    number = 1
    while f"{public_code}-V{number:02d}" in taken:
        number += 1
    sku = f"{public_code}-V{number:02d}"
    taken.add(sku)
    return sku


def _apply_price(
    session: Session,
    variant: ProductVariant,
    price_mmk: int | None,
    current: Offer | None,
    now: datetime,
) -> None:
    """Set the variant's price from now on. No price given = leave as is;
    same price = no-op; a changed price cancels the current offer (history
    is kept) and starts a new open-ended one, so offers never overlap."""
    if price_mmk is None:
        return
    if current is not None and current.price_mmk == price_mmk:
        return
    # A scheduled future price would overlap the new open-ended one; refuse
    # rather than silently creating two prices for the same moment.
    overlap = select(Offer.id).where(
        Offer.variant_id == variant.id,
        Offer.status == "ACTIVE",
        (Offer.ends_at.is_(None)) | (Offer.ends_at > now),
    )
    if current is not None:
        overlap = overlap.where(Offer.id != current.id)
    if session.execute(overlap.limit(1)).first() is not None:
        raise ConflictError(
            "This variant has a scheduled price that overlaps; cancel it before "
            "changing the price in the wizard"
        )
    if current is not None:
        current.status = "CANCELLED"
    session.add(Offer(variant_id=variant.id, price_mmk=price_mmk, starts_at=now))


def _image_variant(
    image: ShopImageIn,
    payload_variants: list[ProductVariant],
    candidates: list[ProductVariant],
    sku_aliases: dict[str, ProductVariant] | None = None,
) -> ProductVariant | None:
    if image.variant_index is not None:
        if image.variant_index >= len(payload_variants):
            raise UnprocessableError("Image variant_index is out of range")
        return payload_variants[image.variant_index]
    if image.variant_sku:
        # On create the server generates SKUs, so also accept the sku the
        # client put on the payload variant row as an alias for that row.
        if sku_aliases and image.variant_sku in sku_aliases:
            return sku_aliases[image.variant_sku]
        match = next((v for v in candidates if v.sku == image.variant_sku), None)
        if match is None:
            raise UnprocessableError("That variant does not belong to this product")
        return match
    if image.color:
        match = next(
            (
                v
                for v in payload_variants
                if v.color and v.color.casefold() == image.color.casefold()
            ),
            None,
        )
        if match is None:
            raise UnprocessableError("Image color does not match any variant")
        return match
    return None


def _add_images(
    session: Session,
    product: Product,
    images: list[ShopImageIn],
    payload_variants: list[ProductVariant],
    candidates: list[ProductVariant],
    sku_aliases: dict[str, ProductVariant] | None = None,
) -> None:
    for index, image in enumerate(images):
        variant = _image_variant(image, payload_variants, candidates, sku_aliases)
        session.add(
            ProductImage(
                product_id=product.id,
                variant_id=variant.id if variant else None,
                url=image.url,
                alt_text=image.alt_text,
                sort_order=image.sort_order if image.sort_order is not None else index,
            )
        )


# ---- wizard create / update -----------------------------------------------------------------
def create_product(
    session: Session, data: ShopProductCreate, actor: StaffUser
) -> ShopProductOut:
    _validate_variant_rows(data.variants)
    try:
        category = _category_for(session, data.category_slug, data.category_name)
        code = catalog_service.generate_public_code(session)
        product = Product(
            public_code=code,
            category_id=category.id,
            name=data.name,
            description=data.description,
            brand=data.brand,
            status=data.status,
            fulfilment_mode=data.fulfilment_mode,
            attributes=data.attributes,
        )
        session.add(product)
        # Flush so product.id is populated (Python-side UUID default fires at
        # insert); variants below reference it as their FK.
        _flush_or_conflict(session, "Product")
        taken: set[str] = set()
        variants = []
        for row in data.variants:
            variant = ProductVariant(
                product_id=product.id,
                sku=_next_sku(code, taken),
                size=row.size,
                color=row.color,
                extra=row.extra,
                is_active=row.is_active,
            )
            session.add(variant)
            variants.append(variant)
        _flush_or_conflict(session, "Product")

        now = datetime.now(UTC)
        for row, variant in zip(data.variants, variants, strict=True):
            price = row.price_mmk if row.price_mmk is not None else data.price_mmk
            _apply_price(session, variant, price, None, now)
        aliases = {
            row.sku: variant
            for row, variant in zip(data.variants, variants, strict=True)
            if row.sku
        }
        _add_images(session, product, data.images, variants, variants, aliases)

        stocked = [
            (row, variant)
            for row, variant in zip(data.variants, variants, strict=True)
            if row.quantity
        ]
        if stocked:
            location = inventory_service.ensure_default_location(session)
            for row, variant in stocked:
                inventory_service.apply_on_hand_change(
                    session,
                    variant,
                    location,
                    row.quantity or 0,
                    reason="RECEIVE",
                    note=WIZARD_CREATE_NOTE,
                    actor=str(actor.id),
                )
        auth_service.record_audit(
            session,
            actor=actor,
            action="shop.product.create",
            entity_type="product",
            entity_id=code,
            details={"status": data.status, "variants": len(variants)},
        )
        catalog_service.commit_or_conflict(session, "Product")
    except AppError:
        session.rollback()
        raise
    return _view(session, code)


def update_product(
    session: Session, code: str, data: ShopProductUpdate, actor: StaffUser
) -> ShopProductOut:
    product = _require_product(session, code)
    if data.variants is not None:
        _validate_variant_rows(data.variants)
    try:
        fields = data.model_fields_set
        if "category_slug" in fields and data.category_slug is not None:
            product.category_id = _category_for(
                session, data.category_slug, data.category_name
            ).id
        for field in (
            "name",
            "description",
            "brand",
            "status",
            "fulfilment_mode",
            "attributes",
        ):
            if field in fields:
                setattr(product, field, getattr(data, field))

        existing = list(product.variants)
        current_prices = catalog_service.current_prices(session, [v.id for v in existing])
        resolved: list[ProductVariant] = []
        price_rows: list[tuple[ShopVariantIn | None, ProductVariant]] = []
        quantity_rows: list[tuple[ShopVariantIn, ProductVariant, bool]] = []
        if data.variants is not None:
            by_sku = {v.sku: v for v in existing}
            taken = set(by_sku)
            kept: set[uuid.UUID] = set()
            for row in data.variants:
                if row.sku:
                    variant = by_sku.get(row.sku)
                    if variant is None:
                        raise UnprocessableError(
                            "That variant does not belong to this product"
                        )
                    is_new = False
                else:
                    variant = ProductVariant(
                        product_id=product.id, sku=_next_sku(code, taken)
                    )
                    session.add(variant)
                    is_new = True
                variant.size = row.size
                variant.color = row.color
                variant.extra = row.extra
                variant.is_active = row.is_active
                kept.add(variant.id)
                resolved.append(variant)
                price_rows.append((row, variant))
                quantity_rows.append((row, variant, is_new))
            for variant in existing:
                if variant.id not in kept and variant.is_active:
                    variant.is_active = False
        else:
            resolved = existing
            price_rows = [(None, variant) for variant in existing]
        _flush_or_conflict(session, "Product")

        now = datetime.now(UTC)
        for row, variant in price_rows:
            price = row.price_mmk if row is not None else None
            if price is None:
                price = data.price_mmk
            _apply_price(session, variant, price, current_prices.get(variant.id), now)

        if data.images is not None:
            for image in list(product.images):
                session.delete(image)
            _flush_or_conflict(session, "Product")
            _add_images(session, product, data.images, resolved, existing + resolved)

        quantity_changes = [
            (row, variant, is_new)
            for row, variant, is_new in quantity_rows
            if row.quantity is not None
        ]
        if quantity_changes:
            location = inventory_service.ensure_default_location(session)
            for row, variant, is_new in quantity_changes:
                target = row.quantity or 0
                current = (
                    0
                    if is_new
                    else inventory_service.on_hand_at_location(
                        session, variant.id, location.id
                    )
                )
                if target != current:
                    inventory_service.apply_on_hand_change(
                        session,
                        variant,
                        location,
                        target - current,
                        reason="ADJUST",
                        note=WIZARD_EDIT_NOTE,
                        actor=str(actor.id),
                    )
        auth_service.record_audit(
            session,
            actor=actor,
            action="shop.product.update",
            entity_type="product",
            entity_id=code,
            details={"status": product.status, "variants": len(resolved)},
        )
        catalog_service.commit_or_conflict(session, "Product")
    except AppError:
        session.rollback()
        raise
    return _view(session, code)


# ---- stock adjustment -----------------------------------------------------------------------
def adjust_stock(
    session: Session, data: StockAdjustIn, actor: StaffUser
) -> InventoryVariantOut:
    """Delta or set-to adjustment at the default location, with a reason.

    "Set" targets the on-hand quantity at the default ("main") location --
    the only location the shop operates. Reductions below the reserved
    amount (or below zero) are refused with 422 by the inventory service."""
    variant = inventory_service.get_variant_by_sku(session, data.sku)
    try:
        location = inventory_service.ensure_default_location(session)
        current = inventory_service.on_hand_at_location(session, variant.id, location.id)
        delta = data.quantity if data.mode == "delta" else data.quantity - current
        if delta != 0:
            inventory_service.apply_on_hand_change(
                session,
                variant,
                location,
                delta,
                reason="ADJUST",
                note=data.reason,
                actor=str(actor.id),
            )
        auth_service.record_audit(
            session,
            actor=actor,
            action="shop.inventory.adjust",
            entity_type="variant",
            entity_id=data.sku,
            details={"mode": data.mode, "quantity": data.quantity, "delta": delta},
        )
        catalog_service.commit_or_conflict(session, "Stock adjustment")
    except AppError:
        session.rollback()
        raise
    prices = catalog_service.current_prices(session, [variant.id])
    stock = inventory_service.stock_totals(session, [variant.id])
    return _inventory_variant_out(variant, prices, stock)
