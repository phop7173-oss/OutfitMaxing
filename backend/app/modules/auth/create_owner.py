"""One-time owner bootstrap. Run once, then remove the env values.

Usage (from backend/, with DATABASE_URL set):
    OWNER_EMAIL=you@example.com OWNER_PASSWORD='...' python -m app.modules.auth.create_owner

Refuses to run if an owner already exists. No credentials are hardcoded or
printed; the password is stored only as an Argon2id hash.
"""

import os
import sys

from sqlalchemy import select

from app.database.session import _session_factory
from app.modules.auth import service
from app.modules.auth.models import StaffUser


def main() -> int:
    email = os.environ.get("OWNER_EMAIL", "").strip()
    password = os.environ.get("OWNER_PASSWORD", "")
    if not email or not password:
        print("Set OWNER_EMAIL and OWNER_PASSWORD environment variables first.")
        return 2
    with _session_factory()() as db:
        existing_owner = db.scalar(select(StaffUser).where(StaffUser.role == "owner"))
        if existing_owner is not None:
            print("An owner account already exists; refusing to create another.")
            return 1
        user = service.create_staff_user(db, email=email, password=password, role="owner")
        service.record_audit(db, actor=user, action="staff.owner_bootstrapped",
                             entity_type="staff_user", entity_id=str(user.id))
        db.commit()
    print(f"Owner account created for {service.normalize_email(email)}.")
    print("Now unset OWNER_PASSWORD in your environment.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
