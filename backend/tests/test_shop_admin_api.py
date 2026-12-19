"""Shop admin API (/admin/shop): staff-session wizard, gate, stock adjust.

Real PostgreSQL, rolled back after each test (see conftest). Staff are
created through the auth service and signed in through /auth/login, so the
session cookie path is exercised exactly as the admin frontend uses it.
"""

import re
import uuid

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.modules.auth import service as auth_service
from app.modules.auth.models import AuditLog
from app.modules.inventory.models import InventoryMovement
from app.modules.shop.schemas import ShopImageIn

PASSWORD = "shop-test-password-123"


def login(db_client, db_session, role):
    email = f"{role}-{uuid.uuid4().hex[:8]}@example.com"
    auth_service.create_staff_user(db_session, email=email, password=PASSWORD, role=role)
    r = db_client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()


def wizard_payload(suffix, **overrides):
    payload = {
        "name": f"Wizard Shoe {suffix}",
        "description": "Created through the shop wizard",
        "brand": "OutfitMaxing",
        "category_slug": f"wizard-{suffix}",
        "category_name": "Wizard Shoes",
        "status": "ACTIVE",
        "fulfilment_mode": "STOCK",
        "price_mmk": 85_000,
        "variants": [
            {"size": "42", "color": "black", "quantity": 10},
            {"size": "43", "color": "black", "quantity": 2},
        ],
        "images": [{"url": "https://example.com/shoe.jpg", "color": "black"}],
    }
    payload.update(overrides)
    return payload


def create_product(db_client, suffix=None, **overrides):
    suffix = suffix or uuid.uuid4().hex[:8]
    r = db_client.post("/admin/shop/products", json=wizard_payload(suffix, **overrides))
    assert r.status_code == 201, r.text
    return r.json()


# ---- image URLs -----------------------------------------------------------------------------
@pytest.mark.parametrize(
    "url",
    ["https://example.com/shoe.jpg", "/products/tee-letter-print.jpg", "/logo.png"],
)
def test_wizard_image_accepts_https_and_same_origin_paths(url):
    # Seeded covers are same-origin paths; editing one in the wizard must
    # not be rejected for lacking an https:// prefix.
    assert ShopImageIn(url=url).url == url


@pytest.mark.parametrize(
    "url",
    [
        "//evil.example/shoe.jpg",  # protocol-relative
        "/\\evil.example/shoe.jpg",
        "javascript:alert(1)",
        "data:image/png;base64,AAAA",
        "http://example.com/shoe.jpg",
        "products/tee.jpg",  # not rooted at the site origin
        "/products/has space.jpg",
    ],
)
def test_wizard_image_rejects_unsafe_urls(url):
    with pytest.raises(ValidationError):
        ShopImageIn(url=url)


# ---- authentication and roles ---------------------------------------------------------------
def test_shop_admin_requires_authentication(client):
    assert client.get("/admin/shop/dashboard").status_code == 401
    assert client.get("/admin/shop/products").status_code == 401
    assert client.get("/admin/shop/inventory").status_code == 401
    body = wizard_payload(uuid.uuid4().hex[:8])
    assert client.post("/admin/shop/products", json=body).status_code == 401
    adjust = {"sku": "OM-P-000001-V01", "mode": "delta", "quantity": 1, "reason": "recount"}
    assert client.post("/admin/shop/inventory/adjust", json=adjust).status_code == 401


@pytest.mark.db
def test_cashier_can_read_but_not_write(db_client, db_session):
    login(db_client, db_session, "warehouse")
    product = create_product(db_client)
    code = product["public_code"]
    sku = product["variants"][0]["sku"]

    login(db_client, db_session, "cashier")
    assert db_client.get("/admin/shop/dashboard").status_code == 200
    assert db_client.get("/admin/shop/products").status_code == 200
    assert db_client.get(f"/admin/shop/products/{code}").status_code == 200
    assert db_client.get("/admin/shop/inventory").status_code == 200

    body = wizard_payload(uuid.uuid4().hex[:8])
    assert db_client.post("/admin/shop/products", json=body).status_code == 403
    assert db_client.put(f"/admin/shop/products/{code}", json={"name": "Nope"}).status_code == 403
    adjust = {"sku": sku, "mode": "delta", "quantity": 1, "reason": "recount"}
    assert db_client.post("/admin/shop/inventory/adjust", json=adjust).status_code == 403


# ---- wizard create --------------------------------------------------------------------------
@pytest.mark.db
def test_warehouse_creates_wizard_product_and_it_is_public(db_client, db_session):
    login(db_client, db_session, "warehouse")
    suffix = uuid.uuid4().hex[:8]
    product = create_product(db_client, suffix)

    code = product["public_code"]
    assert re.fullmatch(r"OM-P-\d{6}", code)
    assert product["category_slug"] == f"wizard-{suffix}"  # category auto-created
    assert product["category_name"] == "Wizard Shoes"
    assert [v["sku"] for v in product["variants"]] == [f"{code}-V01", f"{code}-V02"]
    assert [v["price_mmk"] for v in product["variants"]] == [85_000, 85_000]
    assert [v["quantity_on_hand"] for v in product["variants"]] == [10, 2]
    assert [v["quantity_available"] for v in product["variants"]] == [10, 2]
    assert product["images"][0]["variant_sku"] == f"{code}-V01"  # matched by color
    assert product["completeness"] == {
        "has_product_id": True,
        "has_price": True,
        "has_quantity": True,
        "has_image": True,
        "visible": True,
        "missing": [],
    }

    public = db_client.get(f"/catalog/products/{code}")
    assert public.status_code == 200, public.text
    variants = {v["sku"]: v for v in public.json()["variants"]}
    assert variants[f"{code}-V01"]["price_mmk"] == 85_000
    assert variants[f"{code}-V01"]["availability"] == "in_stock"
    assert variants[f"{code}-V02"]["availability"] == "low_stock"
    assert "quantity_on_hand" not in public.text  # exact stock stays admin-only
    listing = db_client.get("/catalog/products", params={"q": suffix}).json()
    assert listing["total"] == 1 and listing["items"][0]["public_code"] == code

    audit = db_session.scalars(
        select(AuditLog).where(
            AuditLog.action == "shop.product.create", AuditLog.entity_id == code
        )
    ).all()
    assert len(audit) == 1 and audit[0].actor_user_id is not None
    movements = db_session.scalars(
        select(InventoryMovement).where(InventoryMovement.note == "wizard create")
    ).all()
    assert {m.delta_on_hand for m in movements} == {10, 2}
    assert {m.reason for m in movements} == {"RECEIVE"}


@pytest.mark.db
def test_incomplete_product_is_hidden_publicly_with_missing_checklist(db_client, db_session):
    login(db_client, db_session, "owner")
    product = create_product(
        db_client,
        price_mmk=None,
        variants=[{"size": "42", "color": "black", "quantity": 0}],
        images=[],
    )
    code = product["public_code"]
    completeness = product["completeness"]
    assert completeness["has_product_id"] is True
    assert completeness["has_price"] is False
    assert completeness["has_quantity"] is False
    assert completeness["has_image"] is False
    assert completeness["visible"] is False
    assert completeness["missing"] == ["price", "quantity", "image"]

    # Still fully visible to staff, hidden from the storefront.
    assert db_client.get(f"/admin/shop/products/{code}").status_code == 200
    assert db_client.get(f"/catalog/products/{code}").status_code == 404
    listing = db_client.get("/catalog/products", params={"q": product["name"]}).json()
    assert listing["total"] == 0


@pytest.mark.db
def test_priced_but_out_of_stock_is_hidden_until_stock_arrives(db_client, db_session):
    login(db_client, db_session, "warehouse")
    product = create_product(
        db_client,
        variants=[{"size": "42", "color": "black", "quantity": 0}],
    )
    code = product["public_code"]
    sku = product["variants"][0]["sku"]
    assert product["completeness"]["missing"] == ["quantity"]
    assert db_client.get(f"/catalog/products/{code}").status_code == 404

    r = db_client.post(
        "/admin/shop/inventory/adjust",
        json={"sku": sku, "mode": "delta", "quantity": 5, "reason": "first delivery"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["on_hand"] == 5 and r.json()["available"] == 5
    assert db_client.get(f"/catalog/products/{code}").status_code == 200


@pytest.mark.db
def test_preorder_product_is_visible_without_stock(db_client, db_session):
    login(db_client, db_session, "warehouse")
    product = create_product(
        db_client,
        fulfilment_mode="PREORDER",
        variants=[{"size": "42", "color": "black", "quantity": 0}],
    )
    code = product["public_code"]
    assert product["completeness"]["visible"] is True
    public = db_client.get(f"/catalog/products/{code}")
    assert public.status_code == 200, public.text
    assert public.json()["variants"][0]["availability"] == "preorder"


# ---- wizard update --------------------------------------------------------------------------
@pytest.mark.db
def test_wizard_update_reconciles_variants_prices_images_and_stock(db_client, db_session):
    login(db_client, db_session, "warehouse")
    product = create_product(db_client)
    code = product["public_code"]
    keep_sku, drop_sku = (v["sku"] for v in product["variants"])

    r = db_client.put(
        f"/admin/shop/products/{code}",
        json={
            "name": "Wizard Shoe Renamed",
            "status": "ACTIVE",
            "fulfilment_mode": "STOCK",
            "variants": [
                {
                    "sku": keep_sku,
                    "size": "42",
                    "color": "black",
                    "price_mmk": 90_000,
                    "quantity": 7,
                },
                {"size": "44", "color": "white", "price_mmk": 95_000, "quantity": 3},
            ],
            "images": [{"url": "https://example.com/new.jpg", "variant_index": 1}],
        },
    )
    assert r.status_code == 200, r.text
    updated = r.json()
    assert updated["name"] == "Wizard Shoe Renamed"
    by_sku = {v["sku"]: v for v in updated["variants"]}
    assert by_sku[keep_sku]["price_mmk"] == 90_000
    assert by_sku[keep_sku]["quantity_on_hand"] == 7  # 10 -> 7 via wizard edit
    assert by_sku[drop_sku]["is_active"] is False  # removed variant deactivated
    new_skus = [sku for sku in by_sku if sku not in (keep_sku, drop_sku)]
    assert len(new_skus) == 1 and new_skus[0].startswith(f"{code}-V")
    assert by_sku[new_skus[0]]["price_mmk"] == 95_000
    assert by_sku[new_skus[0]]["quantity_on_hand"] == 3
    assert [i["url"] for i in updated["images"]] == ["https://example.com/new.jpg"]
    assert updated["images"][0]["variant_sku"] == new_skus[0]
    assert updated["completeness"]["visible"] is True

    movements = db_session.scalars(
        select(InventoryMovement).where(InventoryMovement.note == "wizard edit")
    ).all()
    assert {m.delta_on_hand for m in movements} == {-3, 3}
    audit = db_session.scalars(
        select(AuditLog).where(
            AuditLog.action == "shop.product.update", AuditLog.entity_id == code
        )
    ).all()
    assert len(audit) == 1


# ---- stock adjustment -----------------------------------------------------------------------
@pytest.mark.db
def test_adjust_delta_set_reason_required_and_movement_logged(db_client, db_session):
    login(db_client, db_session, "warehouse")
    product = create_product(db_client)
    sku = product["variants"][0]["sku"]  # starts at 10

    r = db_client.post(
        "/admin/shop/inventory/adjust",
        json={"sku": sku, "mode": "delta", "quantity": -4, "reason": "damaged in storage"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["sku"] == sku and r.json()["on_hand"] == 6

    r = db_client.post(
        "/admin/shop/inventory/adjust",
        json={"sku": sku, "mode": "set", "quantity": 12, "reason": "recount"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["on_hand"] == 12 and r.json()["available"] == 12

    # Reason is required, and stock can never go below zero/reserved.
    missing_reason = db_client.post(
        "/admin/shop/inventory/adjust", json={"sku": sku, "mode": "delta", "quantity": 1}
    )
    assert missing_reason.status_code == 422
    too_far = db_client.post(
        "/admin/shop/inventory/adjust",
        json={"sku": sku, "mode": "delta", "quantity": -99, "reason": "recount"},
    )
    assert too_far.status_code == 422
    negative_set = db_client.post(
        "/admin/shop/inventory/adjust",
        json={"sku": sku, "mode": "set", "quantity": -1, "reason": "recount"},
    )
    assert negative_set.status_code == 422
    unknown = db_client.post(
        "/admin/shop/inventory/adjust",
        json={"sku": "NOPE-1", "mode": "delta", "quantity": 1, "reason": "recount"},
    )
    assert unknown.status_code == 404

    movements = db_session.scalars(
        select(InventoryMovement).where(InventoryMovement.reason == "ADJUST")
    ).all()
    # created_at is the transaction timestamp, identical for both rows in
    # this rolled-back test transaction, so compare as a set, not in order.
    assert {(m.delta_on_hand, m.note) for m in movements} == {
        (-4, "damaged in storage"),
        (6, "recount"),
    }
    grouped = db_client.get("/admin/shop/inventory").json()
    entry = next(p for p in grouped if p["public_code"] == product["public_code"])
    variant = next(v for v in entry["variants"] if v["sku"] == sku)
    assert variant["on_hand"] == 12 and variant["price_mmk"] == 85_000


# ---- dashboard ------------------------------------------------------------------------------
@pytest.mark.db
def test_dashboard_counts(db_client, db_session):
    login(db_client, db_session, "cashier")
    before = db_client.get("/admin/shop/dashboard").json()

    login(db_client, db_session, "warehouse")
    create_product(db_client)  # visible; variants: 10 in stock, 2 low stock
    create_product(
        db_client,
        price_mmk=None,
        variants=[{"size": "42", "color": "black", "quantity": 0}],
        images=[],
    )  # incomplete, hidden
    create_product(
        db_client,
        variants=[{"size": "42", "color": "black", "quantity": 0}],
    )  # priced but out of stock: hidden, counts as out-of-stock variant

    after = db_client.get("/admin/shop/dashboard").json()
    assert after["products_total"] - before["products_total"] == 3
    assert after["products_visible"] - before["products_visible"] == 1
    assert after["products_incomplete"] - before["products_incomplete"] == 2
    assert after["variants_total"] - before["variants_total"] == 4
    assert after["low_stock_variants"] - before["low_stock_variants"] == 1
    assert after["out_of_stock_variants"] - before["out_of_stock_variants"] == 2


@pytest.mark.db
def test_shop_admin_keeps_provisional_price_attributes(db_client, db_session):
    # Public catalog strips these (see test_catalog_api); /admin/shop must not.
    login(db_client, db_session, "owner")
    attributes = {
        "provisional_price": {"status": "provisional", "landed_basis_mmk": 15_949},
        "price_status": {"status": "unpriced", "missing_fact": "packed weight"},
    }
    created = create_product(db_client, attributes=attributes)
    assert created["attributes"] == attributes
    detail = db_client.get(f"/admin/shop/products/{created['public_code']}").json()
    assert detail["attributes"] == attributes
    listing = db_client.get("/admin/shop/products").json()
    entry = next(p for p in listing if p["public_code"] == created["public_code"])
    assert entry["attributes"] == attributes
