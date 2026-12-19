from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import ForbiddenError, ServiceUnavailableError, UnauthorizedError
from app.core.security import secrets_match
from app.database.session import get_db
from app.modules.auth import service as auth_service
from app.modules.auth.models import StaffUser


def require_admin(
    settings: Annotated[Settings, Depends(get_settings)],
    x_admin_key: Annotated[str | None, Header()] = None,
) -> None:
    """Interim guard for write endpoints (deprecated; see docs/AUTH.md).

    Fails closed: with no ADMIN_API_KEY configured the admin API is disabled."""
    if settings.admin_api_key is None:
        raise ServiceUnavailableError("Admin API is not configured")
    if not secrets_match(x_admin_key, settings.admin_api_key.get_secret_value()):
        raise UnauthorizedError("Missing or invalid admin key")


def get_current_staff(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db)],
) -> StaffUser:
    """Resolve the staff session cookie to an active staff user, or 401."""
    token = request.cookies.get(settings.auth_cookie_name)
    user = auth_service.user_for_session_token(db, token)
    if user is None:
        raise UnauthorizedError("Not authenticated")
    return user


CurrentStaff = Annotated[StaffUser, Depends(get_current_staff)]


def require_roles(*roles: str):
    """Dependency factory: allow only the given staff roles (403 otherwise)."""

    def _guard(user: CurrentStaff) -> StaffUser:
        if user.role not in roles:
            raise ForbiddenError("Your role cannot perform this action")
        return user

    return _guard


# Role guards for upcoming admin endpoints. Owner can do everything;
# Cashier handles orders/payments; Warehouse handles inventory/fulfilment
# and must never verify payments or change settings/staff.
require_owner = require_roles("owner")
require_cashier_or_owner = require_roles("cashier", "owner")
require_warehouse_or_owner = require_roles("warehouse", "owner")
