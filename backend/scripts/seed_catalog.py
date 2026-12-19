"""Seed the catalog with the 14 sourced OutfitMaxing products (seed_data.json).

Idempotent: safe to re-run. Products are matched by the ``seed_key`` stored in
``products.attributes`` (falling back to name + category); existing products are
kept as-is and only missing variants/images are added. Nothing is updated or
deleted, so prices/stock the owner sets later are never overwritten.

Prices: 9 of the 14 products carry an owner-approved provisional price
(40% margin; basis recorded in ``attributes.provisional_price``). For each of
their variants this creates one current offer (ACTIVE, starts now, open-ended)
-- but only if the variant has no current or future ACTIVE offer, so an
owner-set price is never overwritten and re-running changes 0 prices. The
other 5 products have ``price_mmk: null`` (missing fact recorded in
``attributes.price_status``) and get no offers.

What this deliberately does NOT do:
- No inventory/stock rows: quantity is 0 until the owner receives stock.
- Products are created DRAFT. The public gate shows a STOCK product only when
  it is ACTIVE and an active variant has both a current price and available
  quantity > 0, so all 14 seeded products stay hidden until the owner sets
  quantity and publishes them in Admin (the 5 unpriced ones also need a
  price first).

Usage (from backend/, with DATABASE_URL set and migrations applied):

    python -m scripts.seed_catalog            # or: python scripts/seed_catalog.py
    python -m scripts.seed_catalog --dry-run  # report only, write nothing

Refuses to run when APP_ENV=production unless --allow-production is passed.
"""

import argparse
import json
import os
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

# Allow running as a plain script (python scripts/seed_catalog.py) as well as
# a module (python -m scripts.seed_catalog) from the backend/ directory.
_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from sqlalchemy import or_, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.database.session import _session_factory  # noqa: E402
from app.modules.products import service  # noqa: E402
from app.modules.products.models import (  # noqa: E402
    Offer,
    Product,
    ProductCategory,
    ProductImage,
    ProductVariant,
)
from app.modules.products.schemas import (  # noqa: E402
    CategoryCreate,
    OfferCreate,
    ProductCreate,
    VariantCreate,
)

DEFAULT_SEED_FILE = _BACKEND_DIR / "seed_data.json"


def _app_env() -> str:
    # Prefer the raw env var so the production guard works even if settings
    # loading would fail; fall back to the settings default (development).
    return os.environ.get("APP_ENV", "development").strip().lower()


def _find_category(db: Session, slug: str) -> ProductCategory | None:
    return db.scalar(select(ProductCategory).where(ProductCategory.slug == slug))


def _find_product(db: Session, entry: dict) -> Product | None:
    """Match by seed_key in attributes first, then by name within the category."""
    seed_key = entry.get("seed_key")
    if seed_key:
        product = db.scalar(
            select(Product).where(Product.attributes["seed_key"].astext == seed_key)
        )
        if product is not None:
            return product
    category = _find_category(db, entry["category_slug"])
    if category is None:
        return None
    return db.scalar(
        select(Product).where(
            Product.category_id == category.id, Product.name == entry["name"]
        )
    )


def _sku_for(entry: dict, index: int) -> str:
    """Deterministic SKU, e.g. OM-T2-001. The catalog service does not generate
    SKUs (VariantCreate requires one), so the seed derives a stable one from
    the source code; re-runs therefore match existing variants exactly."""
    code = entry.get("source_code") or entry["seed_key"].rsplit("-", 1)[-1].upper()
    return f"OM-{code}-{index:03d}"


def _seed_price(entry: dict, variant: dict) -> int | None:
    """Provisional price for a variant: its own ``price_mmk``, else the product's."""
    price = variant.get("price_mmk")
    return price if price is not None else entry.get("price_mmk")


def _has_blocking_offer(db: Session, variant_id: uuid.UUID, now: datetime) -> bool:
    """True if the variant already has an ACTIVE offer covering now or the future.

    A seeded offer is open-ended from now, so it would overlap (and the offer
    service would reject it against) any ACTIVE offer that has not yet ended --
    current or future-dated. Expired or CANCELLED offers do not block: the
    variant currently has no price, so seeding one overwrites nothing.
    """
    return (
        db.scalar(
            select(Offer.id)
            .where(
                Offer.variant_id == variant_id,
                Offer.status == "ACTIVE",
                or_(Offer.ends_at.is_(None), Offer.ends_at > now),
            )
            .limit(1)
        )
        is not None
    )


def _backfill_attribute(db: Session, product: Product, entry: dict, key: str) -> None:
    """Copy a seed attribute (provisional_price / price_status) onto an existing
    product that predates it. Never overwrites a value already present."""
    seed_value = entry.get("attributes", {}).get(key)
    if seed_value is None or key in (product.attributes or {}):
        return
    # Reassign (not mutate) so SQLAlchemy sees the JSONB change.
    product.attributes = {**(product.attributes or {}), key: seed_value}
    db.commit()


def seed(db: Session, data: dict, *, dry_run: bool = False) -> dict:
    summary = {
        "categories_created": 0,
        "products_created": 0,
        "products_skipped": 0,
        "variants_created": 0,
        "variants_skipped": 0,
        "images_created": 0,
        "images_skipped": 0,
        "offers_created": 0,
        "offers_skipped": 0,
    }
    now = datetime.now(UTC)

    planned_categories: set[str] = set()  # dry-run: count each new category once
    for entry in data["products"]:
        # --- category -----------------------------------------------------
        if (
            _find_category(db, entry["category_slug"]) is None
            and entry["category_slug"] not in planned_categories
        ):
            planned_categories.add(entry["category_slug"])
            if not dry_run:
                service.create_category(
                    db,
                    CategoryCreate(
                        name=entry["category_name"], slug=entry["category_slug"]
                    ),
                )
            summary["categories_created"] += 1

        # --- product ------------------------------------------------------
        product = _find_product(db, entry)
        if product is None:
            summary["products_created"] += 1
            if dry_run:
                summary["variants_created"] += len(entry["variants"])
                summary["images_created"] += len(entry.get("images", []))
                # Brand-new variants have no offers, so every priced one
                # would get its provisional offer.
                summary["offers_created"] += sum(
                    1 for v in entry["variants"] if _seed_price(entry, v) is not None
                )
                continue
            # create_product always creates DRAFT and generates the public
            # code (OM-P-000123) from product_code_seq.
            product = service.create_product(
                db,
                ProductCreate(
                    name=entry["name"],
                    category_slug=entry["category_slug"],
                    fulfilment_mode=entry.get("fulfilment_mode", "STOCK"),
                    description=entry.get("description"),
                    brand=entry.get("brand"),
                    attributes=entry.get("attributes", {}),
                ),
            )
        else:
            summary["products_skipped"] += 1
            if dry_run:
                summary["variants_skipped"] += len(entry["variants"])
                summary["images_skipped"] += len(entry.get("images", []))
                existing_by_sku = {
                    variant.sku: variant
                    for variant in db.scalars(
                        select(ProductVariant).where(
                            ProductVariant.product_id == product.id
                        )
                    )
                }
                for index, variant in enumerate(entry["variants"], start=1):
                    if _seed_price(entry, variant) is None:
                        continue
                    existing = existing_by_sku.get(_sku_for(entry, index))
                    if existing is not None and _has_blocking_offer(
                        db, existing.id, now
                    ):
                        summary["offers_skipped"] += 1
                    else:
                        summary["offers_created"] += 1
                continue

        # --- variants (add only the missing ones) -------------------------
        existing_skus = set(
            db.scalars(
                select(ProductVariant.sku).where(
                    ProductVariant.product_id == product.id
                )
            )
        )
        for index, variant in enumerate(entry["variants"], start=1):
            sku = _sku_for(entry, index)
            if sku in existing_skus:
                summary["variants_skipped"] += 1
                continue
            service.add_variant(
                db,
                product.public_code,
                VariantCreate(
                    sku=sku,
                    size=variant.get("size"),
                    color=variant.get("color"),
                    extra=variant.get("extra", {}),
                ),
            )
            summary["variants_created"] += 1

        # --- images -------------------------------------------------------
        # Inserted directly, not via service.add_image: ImageCreate only
        # accepts https:// URLs, while seed covers are same-site paths served
        # by the frontend (frontend/public/products/*). The model itself
        # accepts any URL text. When images move to R2 (https), this can go
        # back through the service.
        existing_urls = set(
            db.scalars(
                select(ProductImage.url).where(ProductImage.product_id == product.id)
            )
        )
        # Map cover colour -> a variant of that colour, when one exists, so
        # the storefront can show the cover for that colourway.
        variants_by_color: dict[str, ProductVariant] = {}
        for variant in db.scalars(
            select(ProductVariant).where(ProductVariant.product_id == product.id)
        ):
            if variant.color and variant.color not in variants_by_color:
                variants_by_color[variant.color] = variant
        added_image = False
        for image in entry.get("images", []):
            if image["url"] in existing_urls:
                summary["images_skipped"] += 1
                continue
            match = variants_by_color.get(image.get("color") or "")
            db.add(
                ProductImage(
                    product_id=product.id,
                    variant_id=match.id if match else None,
                    url=image["url"],
                    alt_text=image.get("alt_text"),
                    sort_order=image.get("sort_order", 0),
                )
            )
            summary["images_created"] += 1
            added_image = True
        if added_image:
            db.commit()

        # --- provisional offers (priced products only) --------------------
        # One current offer per variant, created through the catalog service
        # (ACTIVE, starts_at=now, ends_at=None/open-ended, overlap-checked)
        # and only where no current/future ACTIVE offer exists. An owner-set
        # price therefore always wins and a re-run creates 0 offers. The 5
        # unpriced products (price_mmk null) get no offers at all.
        variants_by_sku = {
            variant.sku: variant
            for variant in db.scalars(
                select(ProductVariant).where(ProductVariant.product_id == product.id)
            )
        }
        offers_created_here = 0
        for index, variant in enumerate(entry["variants"], start=1):
            price = _seed_price(entry, variant)
            if price is None:
                continue
            sku = _sku_for(entry, index)
            seeded_variant = variants_by_sku.get(sku)
            if seeded_variant is None:
                continue
            if _has_blocking_offer(db, seeded_variant.id, now):
                summary["offers_skipped"] += 1
                continue
            service.create_offer(db, sku, OfferCreate(price_mmk=price))
            summary["offers_created"] += 1
            offers_created_here += 1
        if offers_created_here:
            # Product predates the provisional-price sync: record the mark
            # and basis in Admin. If every offer was skipped (owner price
            # already set), no provisional mark is added.
            _backfill_attribute(db, product, entry, "provisional_price")
        elif entry.get("price_mmk") is None:
            _backfill_attribute(db, product, entry, "price_status")

    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--seed-file",
        type=Path,
        default=DEFAULT_SEED_FILE,
        help="Seed JSON file (default: backend/seed_data.json)",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Report what would happen; write nothing"
    )
    parser.add_argument(
        "--allow-production",
        action="store_true",
        help="Required to run when APP_ENV=production",
    )
    args = parser.parse_args(argv)

    if _app_env() == "production" and not args.allow_production:
        print(
            "APP_ENV=production: refusing to seed without --allow-production. "
            "Seeding creates DRAFT products only, but production writes should "
            "be deliberate."
        )
        return 2

    data = json.loads(args.seed_file.read_text(encoding="utf-8"))
    total_variants = sum(len(p["variants"]) for p in data["products"])
    print(
        f"Seed file: {args.seed_file} "
        f"({len(data['products'])} products, {total_variants} variants)"
        + (" [dry-run]" if args.dry_run else "")
    )

    with _session_factory()() as db:
        summary = seed(db, data, dry_run=args.dry_run)

    for key, value in summary.items():
        print(f"  {key}: {value}")
    print(
        "Reminder: seeded products are DRAFT with no stock, so they are hidden "
        "from the storefront. 9 products carry a provisional 40%-margin price "
        "(marked in attributes.provisional_price; re-check after agent "
        "verification) but stay hidden until quantity is set; the other 5 are "
        "unpriced (missing fact in attributes.price_status) and need a price "
        "as well. Set quantity for each variant in Admin, confirm fulfilment "
        "mode, then publish (status ACTIVE). Colours flagged "
        "photo_status=name_only have no photo yet - do not substitute another "
        "product's photo."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
