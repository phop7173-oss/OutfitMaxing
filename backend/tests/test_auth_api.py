"""Staff auth: login/logout/me, inactive users and role guards (real PostgreSQL)."""

import uuid

import pytest

from app.api.deps import require_cashier_or_owner, require_owner
from app.core.exceptions import ForbiddenError
from app.modules.auth import service

PASSWORD = "correct-horse-battery-staple"


def _make_user(db_session, role="owner", is_active=True):
    email = f"{role}-{uuid.uuid4().hex[:8]}@example.com"
    user = service.create_staff_user(
        db_session, email=email, password=PASSWORD, role=role
    )
    if not is_active:
        user.is_active = False
        db_session.commit()
    return user


@pytest.mark.db
def test_login_me_logout(db_client, db_session):
    user = _make_user(db_session, role="owner")

    r = db_client.post(
        "/auth/login", json={"email": user.email, "password": PASSWORD}
    )
    assert r.status_code == 200, r.text
    assert r.json() == {"id": str(user.id), "email": user.email, "role": "owner"}
    assert "om_staff_session" in r.headers.get("set-cookie", "")
    assert "httponly" in r.headers["set-cookie"].lower()

    r = db_client.get("/auth/me")
    assert r.status_code == 200, r.text
    assert r.json()["email"] == user.email

    r = db_client.post("/auth/logout")
    assert r.status_code == 200, r.text

    r = db_client.get("/auth/me")
    assert r.status_code == 401, r.text


@pytest.mark.db
def test_login_wrong_password_and_unknown_email_look_the_same(db_client, db_session):
    user = _make_user(db_session, role="cashier")

    wrong = db_client.post(
        "/auth/login", json={"email": user.email, "password": "wrong-password-123"}
    )
    unknown = db_client.post(
        "/auth/login",
        json={"email": "nobody@example.com", "password": "wrong-password-123"},
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["code"] == unknown.json()["error"]["code"]


@pytest.mark.db
def test_inactive_user_cannot_login(db_client, db_session):
    user = _make_user(db_session, role="warehouse", is_active=False)
    r = db_client.post(
        "/auth/login", json={"email": user.email, "password": PASSWORD}
    )
    assert r.status_code == 401, r.text


def test_me_unauthenticated(client):
    r = client.get("/auth/me")
    assert r.status_code == 401, r.text


@pytest.mark.db
def test_role_guards(db_session):
    owner = _make_user(db_session, role="owner")
    cashier = _make_user(db_session, role="cashier")
    warehouse = _make_user(db_session, role="warehouse")

    assert require_owner(owner) is owner
    assert require_cashier_or_owner(cashier) is cashier
    with pytest.raises(ForbiddenError):
        require_owner(cashier)
    with pytest.raises(ForbiddenError):
        require_cashier_or_owner(warehouse)
