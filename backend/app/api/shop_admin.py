"""Shop admin API (/admin/shop): staff-session product wizard and stock views.

Any signed-in staff member (owner, cashier, warehouse) may read. Writes are
owner/warehouse only; cashiers get 403. The interim X-Admin-Key endpoints
under /admin/catalog and /admin/inventory keep working unchanged.
"""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import CurrentStaff, require_warehouse_or_owner
from app.database.session import get_db
from app.modules.auth.models import StaffUser
from app.modules.shop import service
from app.modules.shop.schemas import (
    DashboardOut,
    InventoryProductOut,
    InventoryVariantOut,
    ShopProductCreate,
    ShopProductOut,
    ShopProductUpdate,
    StockAdjustIn,
)

router = APIRouter(prefix="/admin/shop", tags=["shop-admin"])
Db = Annotated[Session, Depends(get_db)]
Writer = Annotated[StaffUser, Depends(require_warehouse_or_owner)]


@router.get("/dashboard")
def dashboard(user: CurrentStaff, db: Db) -> DashboardOut:
    return service.dashboard(db)


@router.get("/products")
def list_products(user: CurrentStaff, db: Db) -> list[ShopProductOut]:
    return service.list_products(db)


@router.post("/products", status_code=201)
def create_product(data: ShopProductCreate, user: Writer, db: Db) -> ShopProductOut:
    return service.create_product(db, data, user)


@router.get("/products/{code}")
def get_product(code: str, user: CurrentStaff, db: Db) -> ShopProductOut:
    return service.get_product(db, code)


@router.put("/products/{code}")
def update_product(
    code: str, data: ShopProductUpdate, user: Writer, db: Db
) -> ShopProductOut:
    return service.update_product(db, code, data, user)


@router.get("/inventory")
def inventory(user: CurrentStaff, db: Db) -> list[InventoryProductOut]:
    return service.inventory_grouped(db)


@router.post("/inventory/adjust")
def adjust_stock(data: StockAdjustIn, user: Writer, db: Db) -> InventoryVariantOut:
    return service.adjust_stock(db, data, user)
