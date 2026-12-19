"""Staff auth API: login/logout/me with a secure httpOnly cookie session.

The cookie is SameSite=Lax and Secure in production, which assumes the
storefront/admin and API are served same-site (e.g. outfitmaxing.com and
api.outfitmaxing.com, or a frontend proxy). See docs/AUTH.md.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import CurrentStaff
from app.core.config import Settings, get_settings
from app.database.session import get_db
from app.modules.auth import service
from app.modules.auth.models import StaffUser
from app.modules.auth.schemas import LoginRequest, StaffUserOut

router = APIRouter(prefix="/auth", tags=["auth"])
Db = Annotated[Session, Depends(get_db)]


def _out(user: StaffUser) -> StaffUserOut:
    return StaffUserOut(id=str(user.id), email=user.email, role=user.role)


@router.post("/login", response_model=StaffUserOut)
def login(
    payload: LoginRequest,
    response: Response,
    db: Db,
    settings: Annotated[Settings, Depends(get_settings)],
) -> StaffUserOut:
    user = service.authenticate(db, email=payload.email, password=payload.password)
    token = service.create_session(db, user, ttl_hours=settings.auth_session_ttl_hours)
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token,
        max_age=settings.auth_session_ttl_hours * 3600,
        httponly=True,
        secure=settings.app_env == "production",
        samesite="lax",
        path="/",
    )
    return _out(user)


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: Db,
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, str]:
    service.revoke_session(db, request.cookies.get(settings.auth_cookie_name))
    response.delete_cookie(key=settings.auth_cookie_name, path="/")
    return {"status": "logged_out"}


@router.get("/me", response_model=StaffUserOut)
def me(user: CurrentStaff) -> StaffUserOut:
    return _out(user)
