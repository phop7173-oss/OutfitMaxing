import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from app.database.session import get_db

os.environ.setdefault("APP_ENV", "test")


@pytest.fixture
def client() -> TestClient:
    from app.main import create_app

    return TestClient(create_app(), raise_server_exceptions=False)


@pytest.fixture(scope="session")
def _db_engine():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("needs TEST_DATABASE_URL (real PostgreSQL)")
    engine = create_engine(url)
    if not inspect(engine).has_table("inventory_movements"):
        pytest.fail("Test database has no schema: run `alembic upgrade head` against it first.")
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(_db_engine):
    """A session whose work is rolled back after each test (service commits become savepoints)."""
    connection = _db_engine.connect()
    outer = connection.begin()
    session = Session(
        bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    yield session
    session.close()
    outer.rollback()
    connection.close()


@pytest.fixture
def db_client(client, db_session):
    client.app.dependency_overrides[get_db] = lambda: db_session
    yield client
    client.app.dependency_overrides.clear()


@pytest.fixture
def make_committed_variant(_db_engine):
    """Factory: a published, priced STOCK variant with real committed rows, for concurrency
    tests. Returns (variant_id, sku). All rows it created are deleted at teardown."""
    from app.modules.inventory import service as inventory_service
    from app.modules.products import service as catalog_service
    from app.modules.products.schemas import (
        CategoryCreate,
        OfferCreate,
        ProductCreate,
        ProductUpdate,
        VariantCreate,
    )

    created: list[tuple[str, str]] = []

    def make(stock: int = 0):
        suffix = uuid.uuid4().hex[:8]
        slug, sku = f"t-{suffix}", f"T-{suffix}"
        created.append((slug, sku))
        with Session(_db_engine, expire_on_commit=False) as s:
            catalog_service.create_category(s, CategoryCreate(name=f"Test {suffix}", slug=slug))
            product = catalog_service.create_product(
                s, ProductCreate(name="Race item", category_slug=slug, fulfilment_mode="STOCK")
            )
            product = catalog_service.add_variant(
                s, product.public_code, VariantCreate(sku=sku, size="42")
            )
            variant_id = product.variants[0].id
            catalog_service.create_offer(s, sku, OfferCreate(price_mmk=10_000))
            catalog_service.update_product(s, product.public_code, ProductUpdate(status="ACTIVE"))
            if stock:
                inventory_service.receive_stock(s, sku, stock, note="test stock")
        return variant_id, sku

    yield make

    statements = [
        "DELETE FROM inventory_movements WHERE variant_id IN "
        "(SELECT id FROM product_variants WHERE sku = :sku)",
        "DELETE FROM inventory_reservations WHERE variant_id IN "
        "(SELECT id FROM product_variants WHERE sku = :sku)",
        "DELETE FROM inventory_balances WHERE variant_id IN "
        "(SELECT id FROM product_variants WHERE sku = :sku)",
        "DELETE FROM offers WHERE variant_id IN "
        "(SELECT id FROM product_variants WHERE sku = :sku)",
        "DELETE FROM product_variants WHERE sku = :sku",
        "DELETE FROM products WHERE category_id IN "
        "(SELECT id FROM product_categories WHERE slug = :slug)",
        "DELETE FROM product_categories WHERE slug = :slug",
    ]
    with _db_engine.begin() as conn:
        for slug, sku in created:
            for statement in statements:
                conn.execute(text(statement), {"slug": slug, "sku": sku})


def pytest_collection_finish(session):
    if os.getenv("GITHUB_ACTIONS"):
        os.write(1, f"::warning title=pytest diag::collected {len(session.items)} tests\n".encode())


_DIAG = {"passed": 0, "failed": 0, "skipped": 0, "error": 0, "last": ""}


def pytest_runtest_logstart(nodeid, location):
    _DIAG["last"] = nodeid


def pytest_runtest_logreport(report):
    if report.when == "call":
        _DIAG[report.outcome] = _DIAG.get(report.outcome, 0) + 1
    if report.failed and os.getenv("GITHUB_ACTIONS"):
        detail = str(report.longrepr)[:1200].replace("%", "%25").replace("\n", "%0A")
        os.write(1, f"::error title=pytest failure::{report.nodeid} {detail}\n".encode())


def pytest_sessionfinish(session, exitstatus):
    if os.getenv("GITHUB_ACTIONS"):
        msg = f"exit={exitstatus} counts={_DIAG}"
        os.write(1, f"::warning title=pytest diag finish::{msg}\n".encode())


def pytest_internalerror(excrepr, excinfo):
    if os.getenv("GITHUB_ACTIONS"):
        detail = str(excrepr)[:1200].replace("%", "%25").replace("\n", "%0A")
        os.write(1, f"::error title=pytest internal::{detail}\n".encode())


def pytest_runtest_protocol(item, nextitem):
    if os.getenv("GITHUB_ACTIONS") and _DIAG.get("proto", 0) < 3:
        _DIAG["proto"] = _DIAG.get("proto", 0) + 1
        os.write(1, f"::warning title=pytest proto::{item.nodeid}\n".encode())
    return None


def pytest_collection_modifyitems(session, config, items):
    if os.getenv("GITHUB_ACTIONS"):
        os.write(1, f"::warning title=pytest diag modify::{len(items)} items\n".encode())


@pytest.hookimpl(wrapper=True)
def pytest_runtestloop(session):
    if os.getenv("GITHUB_ACTIONS"):
        os.write(1, b"::warning title=pytest diag loop::start\n")
    try:
        result = yield
    except BaseException as exc:  # noqa: BLE001 - diagnostic only
        if os.getenv("GITHUB_ACTIONS"):
            detail = repr(exc)[:800].replace("%", "%25").replace("\n", "%0A")
            os.write(1, f"::error title=pytest diag loop exc::{detail}\n".encode())
        raise
    if os.getenv("GITHUB_ACTIONS"):
        os.write(1, f"::warning title=pytest diag loop::done {result}\n".encode())
    return result


def pytest_collectreport(report):
    if report.failed and os.getenv("GITHUB_ACTIONS"):
        detail = str(report.longrepr)[:1500].replace("%", "%25").replace("\n", "%0A")
        os.write(1, f"::error title=pytest collect::{report.nodeid} {detail}\n".encode())
