"""Checkout/orders API: settings, COD + manual KBZPay/WavePay/MMQR, fulfilment.

Real PostgreSQL, rolled back after each test (see conftest). Products are
created through the shop wizard and staff sign in through /auth/login, so
the gate, reservations and role guards are exercised as the frontend uses
them. Settings are set explicitly in every test -- migration defaults
(fees 0, COD off) are placeholders, not business decisions.
"""

import re
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.modules.auth import service as auth_service
from app.modules.auth.models import AuditLog
from app.modules.inventory.models import InventoryReservation
from app.modules.orders import mmqr
from app.modules.orders.models import Order, Payment

PASSWORD = "test-password-12345"
PHONE = "09123456789"


def login(db_client, db_session, role):
    email = f"{role}-{uuid.uuid4().hex[:8]}@example.com"
    auth_service.create_staff_user(db_session, email=email, password=PASSWORD, role=role)
    r = db_client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()


def settings_payload(**overrides):
    payload = {
        "delivery_fee_yangon_mmk": 3_000,
        "delivery_fee_other_mmk": 5_000,
        "free_delivery_threshold_mmk": None,
        "kbzpay_display_name": "OutfitMaxing",
        "kbzpay_number": "09123456789",
        "wavepay_display_name": "OutfitMaxing",
        "wavepay_number": "09123456789",
        "mmqr_enabled": False,
        "mmqr_payload": None,
        "mmqr_display_name": None,
        "cod_enabled": True,
        "cod_areas_note": "Yangon only",
        "reservation_expiry_hours": 24,
    }
    payload.update(overrides)
    return payload


def put_settings(db_client, **overrides):
    r = db_client.put("/admin/shop/settings", json=settings_payload(**overrides))
    assert r.status_code == 200, r.text
    return r.json()


def create_product(db_client, *, price=10_000, quantity=5, status="ACTIVE"):
    suffix = uuid.uuid4().hex[:8]
    r = db_client.post(
        "/admin/shop/products",
        json={
            "name": f"Order Shoe {suffix}",
            "category_slug": f"order-{suffix}",
            "category_name": "Order Shoes",
            "status": status,
            "fulfilment_mode": "STOCK",
            "price_mmk": price,
            "variants": [{"size": "42", "color": "black", "quantity": quantity}],
            "images": [{"url": "https://example.com/shoe.jpg", "color": "black"}],
        },
    )
    assert r.status_code == 201, r.text
    product = r.json()
    return product["public_code"], product["variants"][0]["sku"]


def make_shop(db_client, db_session, *, price=10_000, quantity=5, **settings):
    """Owner signed in, settings set, one visible product. Returns (code, sku)."""
    login(db_client, db_session, "owner")
    put_settings(db_client, **settings)
    return create_product(db_client, price=price, quantity=quantity)


def order_payload(sku, *, quantity=1, **overrides):
    payload = {
        "customer_name": "Aye Aye",
        "phone": PHONE,
        "address": "12 Pyay Road",
        "city": "Yangon",
        "township": "Kamayut",
        "instructions": None,
        "payment_method": "cod",
        "payment_reference": None,
        "items": [{"sku": sku, "quantity": quantity}],
        "idempotency_key": uuid.uuid4().hex,
    }
    payload.update(overrides)
    return payload


def place_order(db_client, sku, **kwargs):
    r = db_client.post("/orders", json=order_payload(sku, **kwargs))
    assert r.status_code == 201, r.text
    return r.json()


def stock(db_client, sku):
    """(on_hand, reserved, available) from the admin inventory view."""
    grouped = db_client.get("/admin/shop/inventory").json()
    for product in grouped:
        for variant in product["variants"]:
            if variant["sku"] == sku:
                return variant["on_hand"], variant["reserved"], variant["available"]
    raise AssertionError(f"sku {sku} not in inventory view")


def transition(db_client, code, to_status, **extra):
    return db_client.post(
        f"/admin/shop/orders/{code}/transition", json={"to_status": to_status, **extra}
    )


# ---- settings -------------------------------------------------------------------------------
def test_admin_orders_require_authentication(client):
    assert client.get("/admin/shop/orders").status_code == 401
    assert client.get("/admin/shop/settings").status_code == 401
    assert client.put("/admin/shop/settings", json=settings_payload()).status_code == 401


@pytest.mark.db
def test_settings_public_shape_and_owner_only_put(db_client, db_session):
    login(db_client, db_session, "owner")
    saved = put_settings(db_client, delivery_fee_yangon_mmk=2_500)
    assert saved["delivery_fee_yangon_mmk"] == 2_500
    assert saved["cod_enabled"] is True

    public = db_client.get("/shop/settings")
    assert public.status_code == 200, public.text
    # Public shape is the admin shape minus the static MMQR payload, which
    # must never leak to the storefront.
    assert "mmqr_payload" in saved
    assert "mmqr_payload" not in public.json()
    assert public.json() == {k: v for k, v in saved.items() if k != "mmqr_payload"}
    assert set(public.json()) == set(settings_payload()) - {"mmqr_payload"}

    for role in ("cashier", "warehouse"):
        login(db_client, db_session, role)
        assert db_client.get("/admin/shop/settings").status_code == 200  # any staff reads
        r = db_client.put("/admin/shop/settings", json=settings_payload())
        assert r.status_code == 403, role

    audit = db_session.scalars(
        select(AuditLog).where(AuditLog.action == "shop.settings.update")
    ).all()
    assert len(audit) == 1  # only the owner's PUT


# ---- checkout: COD, KBZPay, delivery fees ---------------------------------------------------
@pytest.mark.db
def test_cod_order_happy_path_and_tracking(db_client, db_session):
    code, sku = make_shop(db_client, db_session)
    order = place_order(db_client, sku, quantity=2)

    assert re.fullmatch(r"OM-O-\d{6}", order["order_code"])
    assert order["status"] == "pending_payment"
    assert order["payment_status"] == "unpaid"
    assert order["payment_method"] == "cod"
    assert order["subtotal_mmk"] == 20_000
    assert order["delivery_fee_mmk"] == 3_000  # Yangon fee
    assert order["total_mmk"] == 23_000
    assert order["reservation_expires_at"] is not None
    (item,) = order["items"]
    assert item["product_code"] == code
    assert item["sku"] == sku
    assert item["colour"] == "black" and item["size"] == "42"
    assert item["unit_price_mmk"] == 10_000 and item["line_total_mmk"] == 20_000
    assert item["image_url"] == "https://example.com/shoe.jpg"
    assert [e["status"] for e in order["events"]] == ["pending_payment"]
    assert stock(db_client, sku) == (5, 2, 3)  # reserved, not deducted

    # Tracking: +95 form of the same number works, wrong phone/code are a
    # generic 404 that does not reveal which part was wrong.
    ok = db_client.post(
        "/orders/track", json={"order_code": order["order_code"], "phone": "+95 9123456789"}
    )
    assert ok.status_code == 200 and ok.json()["order_code"] == order["order_code"]
    wrong_phone = db_client.post(
        "/orders/track", json={"order_code": order["order_code"], "phone": "09999999999"}
    )
    assert wrong_phone.status_code == 404
    wrong_code = db_client.post(
        "/orders/track", json={"order_code": "OM-O-999999", "phone": PHONE}
    )
    assert wrong_code.status_code == 404
    assert wrong_phone.json()["error"]["message"] == wrong_code.json()["error"]["message"]


@pytest.mark.db
def test_cod_disabled_in_settings_is_422(db_client, db_session):
    _code, sku = make_shop(db_client, db_session, cod_enabled=False)
    r = db_client.post("/orders", json=order_payload(sku))
    assert r.status_code == 422, r.text
    assert stock(db_client, sku) == (5, 0, 5)  # nothing reserved


@pytest.mark.db
def test_kbzpay_with_reference_goes_to_payment_review(db_client, db_session):
    _code, sku = make_shop(db_client, db_session)
    order = place_order(
        db_client, sku, payment_method="kbzpay", payment_reference="KBZ-123456"
    )
    assert order["status"] == "payment_review"
    assert order["payment_status"] == "under_review"
    assert order["payment_reference"] == "KBZ-123456"

    # Without a reference the order waits in pending_payment, then the
    # customer submits the reference through the tracking-style endpoint.
    waiting = place_order(db_client, sku, payment_method="wavepay")
    assert waiting["status"] == "pending_payment"
    r = db_client.post(
        "/orders/payment-reference",
        json={
            "order_code": waiting["order_code"],
            "phone": PHONE,
            "payment_reference": "WAVE-789",
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "payment_review"
    assert r.json()["payment_status"] == "under_review"
    payments = db_session.scalars(select(Payment)).all()
    assert {p.reference for p in payments} == {"KBZ-123456", "WAVE-789"}
    assert {p.status for p in payments} == {"under_review"}


@pytest.mark.db
def test_delivery_fee_yangon_other_and_free_threshold(db_client, db_session):
    _code, sku = make_shop(
        db_client, db_session, quantity=10, free_delivery_threshold_mmk=20_000
    )
    yangon = place_order(db_client, sku, city="yangon")  # case-insensitive
    assert yangon["delivery_fee_mmk"] == 3_000
    myanmar = place_order(db_client, sku, city="ရန်ကုန်")
    assert myanmar["delivery_fee_mmk"] == 3_000
    other = place_order(db_client, sku, city="Mandalay")
    assert other["delivery_fee_mmk"] == 5_000
    free = place_order(db_client, sku, quantity=2, city="Mandalay")  # subtotal = threshold
    assert free["subtotal_mmk"] == 20_000
    assert free["delivery_fee_mmk"] == 0
    assert free["total_mmk"] == 20_000


@pytest.mark.db
def test_client_cannot_send_prices(db_client, db_session):
    _code, sku = make_shop(db_client, db_session)
    payload = order_payload(sku)
    payload["total_mmk"] = 1
    assert db_client.post("/orders", json=payload).status_code == 422
    payload = order_payload(sku)
    payload["items"][0]["unit_price_mmk"] = 1
    assert db_client.post("/orders", json=payload).status_code == 422


# ---- gate, oversell, idempotency ------------------------------------------------------------
@pytest.mark.db
def test_gate_rejects_unpriced_draft_and_unknown_sku(db_client, db_session):
    login(db_client, db_session, "owner")
    put_settings(db_client)
    _c, unpriced_sku = create_product(db_client, price=None, quantity=5)
    _c, draft_sku = create_product(db_client, price=10_000, quantity=5, status="DRAFT")
    for sku in (unpriced_sku, draft_sku, "OM-P-999999-V01"):
        r = db_client.post("/orders", json=order_payload(sku))
        assert r.status_code == 422, (sku, r.text)


@pytest.mark.db
def test_oversell_prevention(db_client, db_session):
    _code, sku = make_shop(db_client, db_session, quantity=2)
    too_many = db_client.post("/orders", json=order_payload(sku, quantity=3))
    assert too_many.status_code == 409, too_many.text
    place_order(db_client, sku, quantity=2)  # takes the last units
    assert stock(db_client, sku) == (2, 2, 0)
    one_more = db_client.post("/orders", json=order_payload(sku))
    assert one_more.status_code == 409, one_more.text
    assert stock(db_client, sku) == (2, 2, 0)  # failed orders reserve nothing


@pytest.mark.db
def test_no_stock_sku_is_rejected(db_client, db_session):
    _code, sku = make_shop(db_client, db_session, quantity=0)
    r = db_client.post("/orders", json=order_payload(sku))
    assert r.status_code == 409, r.text


@pytest.mark.db
def test_idempotency_double_submit_returns_same_order(db_client, db_session):
    _code, sku = make_shop(db_client, db_session, quantity=5)
    payload = order_payload(sku, quantity=2)
    first = db_client.post("/orders", json=payload)
    second = db_client.post("/orders", json=payload)
    assert first.status_code == second.status_code == 201
    assert first.json()["order_code"] == second.json()["order_code"]
    assert stock(db_client, sku) == (5, 2, 3)  # reserved once, not twice
    assert len(db_session.scalars(select(Order)).all()) == 1


# ---- payment verification and roles ---------------------------------------------------------
@pytest.mark.db
def test_warehouse_cannot_verify_payment_cashier_approves(db_client, db_session):
    _code, sku = make_shop(db_client, db_session)
    order = place_order(
        db_client, sku, payment_method="kbzpay", payment_reference="KBZ-1"
    )
    code = order["order_code"]

    login(db_client, db_session, "warehouse")
    r = db_client.post(
        f"/admin/shop/orders/{code}/payment/verify", json={"approve": True}
    )
    assert r.status_code == 403, r.text
    # Warehouse also cannot cancel or confirm.
    assert transition(db_client, code, "cancelled").status_code == 403

    login(db_client, db_session, "cashier")
    r = db_client.post(
        f"/admin/shop/orders/{code}/payment/verify", json={"approve": True}
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "paid"
    assert r.json()["payment_status"] == "paid"
    # Verifying again is a conflict, not a silent no-op.
    again = db_client.post(
        f"/admin/shop/orders/{code}/payment/verify", json={"approve": True}
    )
    assert again.status_code == 409
    audit = db_session.scalars(
        select(AuditLog).where(AuditLog.action == "shop.order.payment_verify")
    ).all()
    assert len(audit) == 1 and audit[0].entity_id == code


@pytest.mark.db
def test_verify_reject_returns_to_pending_and_customer_resubmits(db_client, db_session):
    _code, sku = make_shop(db_client, db_session)
    order = place_order(
        db_client, sku, payment_method="kbzpay", payment_reference="WRONG-REF"
    )
    code = order["order_code"]
    login(db_client, db_session, "cashier")
    r = db_client.post(
        f"/admin/shop/orders/{code}/payment/verify",
        json={"approve": False, "note": "Reference not found in account"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "pending_payment"
    assert r.json()["payment_status"] == "rejected"
    assert stock(db_client, sku) == (5, 1, 4)  # hold kept for the retry window

    resubmitted = db_client.post(
        "/orders/payment-reference",
        json={"order_code": code, "phone": PHONE, "payment_reference": "KBZ-FIXED"},
    )
    assert resubmitted.json()["status"] == "payment_review"
    approved = db_client.post(
        f"/admin/shop/orders/{code}/payment/verify", json={"approve": True}
    )
    assert approved.json()["status"] == "paid"


# ---- transitions, cancel, fulfilment, refund ------------------------------------------------
@pytest.mark.db
def test_invalid_transition_is_409_and_paid_needs_verify(db_client, db_session):
    _code, sku = make_shop(db_client, db_session)
    order = place_order(db_client, sku)  # COD pending_payment
    code = order["order_code"]
    assert transition(db_client, code, "delivered").status_code == 409
    assert transition(db_client, code, "shipped").status_code == 409
    assert transition(db_client, code, "paid").status_code == 422
    assert transition(db_client, code, "refund_pending").status_code == 409


@pytest.mark.db
def test_cancel_releases_stock_then_reorder_succeeds(db_client, db_session):
    _code, sku = make_shop(db_client, db_session, quantity=1)
    order = place_order(db_client, sku)
    assert stock(db_client, sku) == (1, 1, 0)
    assert db_client.post("/orders", json=order_payload(sku)).status_code == 409

    login(db_client, db_session, "cashier")
    r = transition(db_client, order["order_code"], "cancelled", note="Customer changed mind")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "cancelled"
    assert stock(db_client, sku) == (1, 0, 1)

    reorder = place_order(db_client, sku)
    assert reorder["order_code"] != order["order_code"]
    assert stock(db_client, sku) == (1, 1, 0)


@pytest.mark.db
def test_cod_fulfilment_chain_and_delivery_collects_cash(db_client, db_session):
    _code, sku = make_shop(db_client, db_session, quantity=3)
    order = place_order(db_client, sku, quantity=2)
    code = order["order_code"]

    login(db_client, db_session, "cashier")
    assert transition(db_client, code, "confirmed").json()["status"] == "confirmed"
    # Cashier does not pack; warehouse does not confirm/deliver.
    assert transition(db_client, code, "processing").status_code == 403

    login(db_client, db_session, "warehouse")
    for target in ("processing", "packing", "ready_for_dispatch", "shipped"):
        r = transition(db_client, code, target)
        assert r.status_code == 200, (target, r.text)
        assert r.json()["status"] == target
    assert stock(db_client, sku) == (1, 0, 1)  # shipped: on_hand deducted
    assert transition(db_client, code, "delivered").status_code == 403

    login(db_client, db_session, "cashier")
    delivered = transition(db_client, code, "delivered")
    assert delivered.json()["status"] == "delivered"
    assert delivered.json()["payment_status"] == "paid"  # COD cash collected
    statuses = [e["status"] for e in delivered.json()["events"]]
    assert statuses == [
        "pending_payment",
        "confirmed",
        "processing",
        "packing",
        "ready_for_dispatch",
        "shipped",
        "delivered",
    ]


@pytest.mark.db
def test_refund_unshipped_releases_hold_and_records_restock(db_client, db_session):
    _code, sku = make_shop(db_client, db_session, quantity=2)
    order = place_order(
        db_client, sku, payment_method="kbzpay", payment_reference="KBZ-9"
    )
    code = order["order_code"]
    login(db_client, db_session, "cashier")
    db_client.post(f"/admin/shop/orders/{code}/payment/verify", json={"approve": True})
    assert stock(db_client, sku) == (2, 1, 1)
    assert transition(db_client, code, "refund_pending").status_code == 200
    r = transition(db_client, code, "refunded", restock=True)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "refunded"
    assert r.json()["payment_status"] == "refunded"
    # Never shipped: hold released, on_hand unchanged (no double restock).
    assert stock(db_client, sku) == (2, 0, 2)
    saved = db_session.scalar(select(Order).where(Order.order_code == code))
    assert saved.refund_restock is True


# ---- admin list/search and lazy expiry ------------------------------------------------------
@pytest.mark.db
def test_admin_list_filter_and_search(db_client, db_session):
    _code, sku = make_shop(db_client, db_session, quantity=10)
    cod = place_order(db_client, sku)
    kbz = place_order(db_client, sku, payment_method="kbzpay", payment_reference="KBZ-2")

    listed = db_client.get("/admin/shop/orders")
    assert listed.status_code == 200
    codes = {o["order_code"] for o in listed.json()}
    assert {cod["order_code"], kbz["order_code"]} <= codes
    assert "events" not in listed.json()[0]  # summary shape

    review = db_client.get("/admin/shop/orders", params={"status": "payment_review"})
    assert [o["order_code"] for o in review.json()] == [kbz["order_code"]]
    by_phone = db_client.get("/admin/shop/orders", params={"q": PHONE})
    assert {o["order_code"] for o in by_phone.json()} == codes
    detail = db_client.get(f"/admin/shop/orders/{cod['order_code']}")
    assert detail.json()["events"]  # detail keeps events


@pytest.mark.db
def test_expired_reservation_auto_cancels_on_track_and_frees_stock(db_client, db_session):
    _code, sku = make_shop(db_client, db_session, quantity=1)
    order = place_order(db_client, sku)
    past = datetime.now(UTC) - timedelta(hours=1)
    db_session.execute(
        update(Order)
        .where(Order.order_code == order["order_code"])
        .values(reservation_expires_at=past)
    )
    db_session.execute(update(InventoryReservation).values(expires_at=past))
    db_session.commit()

    tracked = db_client.post(
        "/orders/track", json={"order_code": order["order_code"], "phone": PHONE}
    )
    assert tracked.status_code == 200, tracked.text
    assert tracked.json()["status"] == "cancelled"
    assert "expired" in tracked.json()["events"][-1]["note"].lower()
    assert stock(db_client, sku) == (1, 0, 1)
    place_order(db_client, sku)  # the unit can sell again


# ---- MMQR -----------------------------------------------------------------------------------
def _with_crc(body):
    body += "6304"
    return body + f"{mmqr.crc16_ccitt(body):04X}"


# Synthetic static merchant payload (not a real merchant): 00 format, 01
# static, 26 merchant account, 53 MMK, 58 MM, 59 name, 60 city, 62 with an
# old reference subtag 01 plus a subtag 05 that must be preserved.
STATIC_MMQR_BODY = (
    "000201"
    "010211"
    "26240008TESTGUID0108MERCHANT"
    "5303104"
    "5802MM"
    "5912OUTFITMAXING"
    "6006YANGON"
    "62170106OLDREF0503ABC"
)
STATIC_MMQR_PAYLOAD = _with_crc(STATIC_MMQR_BODY)


def _tags(payload):
    return dict(mmqr.parse_tlv(payload))


def test_mmqr_validate_static_payload_accepts_valid_and_rejects_bad_crc():
    assert mmqr.crc16_ccitt("123456789") == 0x29B1  # CRC-16/CCITT-FALSE check value
    mmqr.validate_static_payload(STATIC_MMQR_PAYLOAD)
    mmqr.validate_static_payload(f"  {STATIC_MMQR_PAYLOAD}\n")  # paste whitespace
    bad_crc = STATIC_MMQR_PAYLOAD[:-1] + ("0" if STATIC_MMQR_PAYLOAD[-1] != "0" else "1")
    with pytest.raises(ValueError, match="CRC"):
        mmqr.validate_static_payload(bad_crc)


def test_mmqr_validate_rejects_wrong_currency_country_and_missing_merchant():
    variants = [
        STATIC_MMQR_BODY.replace("5303104", "5303840"),  # USD, not MMK
        STATIC_MMQR_BODY.replace("5802MM", "5802TH"),  # not Myanmar
        STATIC_MMQR_BODY.replace("26240008TESTGUID0108MERCHANT", ""),  # no merchant tag
        STATIC_MMQR_BODY.replace("000201", "000202"),  # bad format indicator
    ]
    for body in variants:
        with pytest.raises(ValueError):
            mmqr.validate_static_payload(_with_crc(body))
    with pytest.raises(ValueError, match="CRC tag 63"):
        mmqr.validate_static_payload(STATIC_MMQR_PAYLOAD + "9902XX")  # 63 not last
    with pytest.raises(ValueError):
        mmqr.validate_static_payload("")


def test_mmqr_dynamic_payload_sets_amount_reference_and_crc():
    dynamic = mmqr.build_dynamic_payload(STATIC_MMQR_PAYLOAD, 13_000, "OM-O-000123")
    fields = mmqr.parse_tlv(dynamic)
    tags = _tags(dynamic)
    assert tags["01"] == "12"  # dynamic point of initiation
    assert tags["54"] == "13000"  # exact amount, whole kyat
    assert tags["59"] == "OUTFITMAXING"  # merchant name preserved
    assert tags["60"] == "YANGON"
    assert tags["26"] == "0008TESTGUID0108MERCHANT"  # merchant account untouched
    subtags = _tags(tags["62"])
    assert subtags["01"] == "OM-O-000123"  # old reference replaced, not duplicated
    assert subtags["05"] == "ABC"  # other subtags preserved
    assert [tag for tag, _ in fields].count("62") == 1
    assert fields[-1][0] == "63"
    mmqr.validate_static_payload(dynamic)  # recomputed CRC + required tags valid


def test_mmqr_build_normalises_duplicates_and_enforces_tag62_limit():
    duplicated = _with_crc(
        "00020101021101021126240008TESTGUID0108MERCHANT53031045404111154042222"
        "5802MM5912OUTFITMAXING62100106OLDREF62070503ABC"
    )
    dynamic = mmqr.build_dynamic_payload(duplicated, 777, "REF-1")
    field_tags = [tag for tag, _ in mmqr.parse_tlv(dynamic)]
    assert field_tags.count("01") == field_tags.count("54") == field_tags.count("62") == 1
    assert _tags(dynamic)["54"] == "777"
    assert _tags(_tags(dynamic)["62"]) == {"01": "REF-1", "05": "ABC"}

    # Existing tag 62 nearly full: adding the reference would pass 99 chars.
    crowded = _with_crc(
        "00020126240008TESTGUID0108MERCHANT53031045802MM62" + "95" + "0591" + "X" * 91
    )
    with pytest.raises(ValueError, match="99-character"):
        mmqr.build_dynamic_payload(crowded, 100, "OM-O-000123")
    with pytest.raises(ValueError):
        mmqr.build_dynamic_payload(STATIC_MMQR_PAYLOAD, 0, "OM-O-000123")


@pytest.mark.db
def test_mmqr_checkout_rejected_when_disabled(db_client, db_session):
    # Payload stored but MMQR switched off: still rejected, nothing reserved.
    _code, sku = make_shop(
        db_client,
        db_session,
        mmqr_enabled=False,
        mmqr_payload=STATIC_MMQR_PAYLOAD,
        mmqr_display_name="OutfitMaxing",
    )
    r = db_client.post("/orders", json=order_payload(sku, payment_method="mmqr"))
    assert r.status_code == 422, r.text
    assert stock(db_client, sku) == (5, 0, 5)


@pytest.mark.db
def test_mmqr_checkout_tracking_and_manual_verification_flow(db_client, db_session):
    _code, sku = make_shop(
        db_client,
        db_session,
        mmqr_enabled=True,
        mmqr_payload=STATIC_MMQR_PAYLOAD,
        mmqr_display_name="OutfitMaxing",
    )
    order = place_order(db_client, sku, payment_method="mmqr")
    code = order["order_code"]
    assert order["status"] == "pending_payment"
    assert order["payment_status"] == "unpaid"
    assert order["total_mmk"] == 13_000  # 10,000 + 3,000 Yangon fee
    payload = order["mmqr_payload"]
    assert payload
    tags = _tags(payload)
    assert tags["01"] == "12"
    assert tags["54"] == str(order["total_mmk"])  # QR amount is the exact total
    assert _tags(tags["62"])["01"] == code  # reference is the order code
    mmqr.validate_static_payload(payload)

    # Admin responses never carry the payload (owner is still signed in).
    admin_detail = db_client.get(f"/admin/shop/orders/{code}")
    assert admin_detail.json()["mmqr_payload"] is None
    admin_list = db_client.get("/admin/shop/orders")
    assert all("mmqr_payload" not in item for item in admin_list.json())

    # Tracking with the right phone returns the same QR; wrong phone is 404.
    tracked = db_client.post("/orders/track", json={"order_code": code, "phone": PHONE})
    assert tracked.status_code == 200, tracked.text
    assert tracked.json()["mmqr_payload"] == payload
    wrong = db_client.post(
        "/orders/track", json={"order_code": code, "phone": "09999999999"}
    )
    assert wrong.status_code == 404

    # Customer pays in their banking app, submits the reference: review,
    # QR still present while awaiting verification.
    submitted = db_client.post(
        "/orders/payment-reference",
        json={"order_code": code, "phone": PHONE, "payment_reference": "MMQR-TXN-1"},
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["status"] == "payment_review"
    assert submitted.json()["payment_status"] == "under_review"
    assert submitted.json()["mmqr_payload"] == payload
    payments = db_session.scalars(select(Payment)).all()
    assert [(p.method, p.reference, p.status) for p in payments] == [
        ("mmqr", "MMQR-TXN-1", "under_review")
    ]

    # Warehouse cannot verify; cashier approval marks it paid and the QR
    # is no longer offered.
    login(db_client, db_session, "warehouse")
    r = db_client.post(f"/admin/shop/orders/{code}/payment/verify", json={"approve": True})
    assert r.status_code == 403, r.text
    login(db_client, db_session, "cashier")
    r = db_client.post(f"/admin/shop/orders/{code}/payment/verify", json={"approve": True})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "paid"
    assert r.json()["payment_status"] == "paid"
    assert r.json()["mmqr_payload"] is None
    tracked = db_client.post("/orders/track", json={"order_code": code, "phone": PHONE})
    assert tracked.json()["mmqr_payload"] is None


@pytest.mark.db
def test_mmqr_public_settings_never_leak_payload(db_client, db_session):
    login(db_client, db_session, "owner")
    saved = put_settings(
        db_client,
        mmqr_enabled=True,
        mmqr_payload=STATIC_MMQR_PAYLOAD,
        mmqr_display_name="OutfitMaxing",
    )
    assert saved["mmqr_payload"] == STATIC_MMQR_PAYLOAD  # admin shape includes it

    public = db_client.get("/shop/settings")
    assert public.status_code == 200, public.text
    assert public.json()["mmqr_enabled"] is True
    assert public.json()["mmqr_display_name"] == "OutfitMaxing"
    assert "mmqr_payload" not in public.json()
    assert STATIC_MMQR_PAYLOAD not in public.text

    audit = db_session.scalars(
        select(AuditLog).where(AuditLog.action == "shop.settings.update")
    ).all()
    assert len(audit) == 1
    assert STATIC_MMQR_PAYLOAD not in str(audit[0].details)  # never audit-logged


@pytest.mark.db
def test_mmqr_settings_update_rejects_invalid_payload_and_enable_without_payload(
    db_client, db_session
):
    login(db_client, db_session, "owner")
    bad_crc = STATIC_MMQR_PAYLOAD[:-1] + ("0" if STATIC_MMQR_PAYLOAD[-1] != "0" else "1")
    for overrides in (
        {"mmqr_enabled": True, "mmqr_payload": bad_crc},
        {"mmqr_enabled": False, "mmqr_payload": "not-a-payload"},
        {"mmqr_enabled": True, "mmqr_payload": None},
        {"mmqr_enabled": True, "mmqr_payload": ""},  # blank form field = no payload
    ):
        r = db_client.put("/admin/shop/settings", json=settings_payload(**overrides))
        assert r.status_code == 422, (overrides, r.text)
    public = db_client.get("/shop/settings")
    assert public.json()["mmqr_enabled"] is False  # nothing was saved
