"""Staff auth service: Argon2id passwords, opaque cookie sessions, audit entries.

The service owns transaction boundaries (commits), matching the other modules.
Login failures are deliberately indistinguishable (unknown email, wrong
password and inactive account all raise the same error) and a dummy Argon2
verification runs for unknown emails to blunt timing-based account probing.
"""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, UnauthorizedError
from app.modules.auth.models import STAFF_ROLES, AuditLog, StaffSession, StaffUser

_hasher = PasswordHasher()  # Argon2id with library defaults.
# Verified against when the email is unknown, so login timing stays similar.
_DUMMY_HASH = _hasher.hash("outfitmaxing-dummy-password-for-timing")

SESSION_TOKEN_BYTES = 32
MIN_PASSWORD_LENGTH = 12


def hash_password(password: str) -> str:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ConflictError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
    return _hasher.hash(password)


def _verify(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def normalize_email(email: str) -> str:
    return email.strip().lower()


def create_staff_user(
    db: Session, *, email: str, password: str, role: str
) -> StaffUser:
    if role not in STAFF_ROLES:
        raise ConflictError(f"Unknown staff role: {role}")
    email = normalize_email(email)
    existing = db.scalar(select(StaffUser).where(StaffUser.email == email))
    if existing is not None:
        raise ConflictError("A staff user with this email already exists")
    user = StaffUser(email=email, password_hash=hash_password(password), role=role)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def record_audit(
    db: Session,
    *,
    actor: StaffUser | None,
    action: str,
    entity_type: str | None = None,
    entity_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Append an audit row. Caller commits (so it is atomic with the action)."""
    db.add(
        AuditLog(
            actor_user_id=actor.id if actor else None,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details or {},
        )
    )


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def authenticate(db: Session, *, email: str, password: str) -> StaffUser:
    user = db.scalar(select(StaffUser).where(StaffUser.email == normalize_email(email)))
    if user is None:
        _verify(_DUMMY_HASH, password)
        raise UnauthorizedError("Invalid email or password")
    if not _verify(user.password_hash, password) or not user.is_active:
        raise UnauthorizedError("Invalid email or password")
    if _hasher.check_needs_rehash(user.password_hash):
        user.password_hash = _hasher.hash(password)
    user.last_login_at = datetime.now(UTC)
    record_audit(db, actor=user, action="staff.login", entity_type="staff_user",
                 entity_id=str(user.id))
    db.commit()
    db.refresh(user)
    return user


def create_session(db: Session, user: StaffUser, *, ttl_hours: int) -> str:
    """Create a server-side session and return the raw cookie token (shown once)."""
    token = secrets.token_urlsafe(SESSION_TOKEN_BYTES)
    db.add(
        StaffSession(
            user_id=user.id,
            token_hash=_token_hash(token),
            expires_at=datetime.now(UTC) + timedelta(hours=ttl_hours),
        )
    )
    db.commit()
    return token


def user_for_session_token(db: Session, token: str | None) -> StaffUser | None:
    if not token:
        return None
    session = db.scalar(
        select(StaffSession).where(StaffSession.token_hash == _token_hash(token))
    )
    if session is None or session.revoked_at is not None:
        return None
    if session.expires_at <= datetime.now(UTC):
        return None
    user = session.user
    if not user.is_active:
        return None
    return user


def revoke_session(db: Session, token: str | None) -> None:
    if not token:
        return
    session = db.scalar(
        select(StaffSession).where(StaffSession.token_hash == _token_hash(token))
    )
    if session is not None and session.revoked_at is None:
        session.revoked_at = datetime.now(UTC)
        record_audit(db, actor=session.user, action="staff.logout",
                     entity_type="staff_user", entity_id=str(session.user_id))
        db.commit()
