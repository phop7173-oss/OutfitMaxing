# Staff authentication and roles

Status: first increment (staff accounts, cookie sessions, role guards).
Replaces the interim shared `X-Admin-Key` over time; that key still guards the
existing catalog/inventory admin endpoints during the transition and is
**deprecated** — new admin endpoints must use staff login + role guards, and
the key will be removed once every admin endpoint has moved.

## Model

- `staff_users`: email (unique, stored lower-case), Argon2id `password_hash`,
  `role` (`owner` | `cashier` | `warehouse`), `is_active`, timestamps.
  Minimum password length 12. Plain passwords are never stored or logged.
- `staff_sessions`: server-side sessions. The browser cookie
  (`om_staff_session`, httpOnly, SameSite=Lax, Secure in production) holds an
  opaque random token; only its SHA-256 hash is stored. Default TTL 12 hours
  (`AUTH_SESSION_TTL_HOURS`). Logout revokes the session row.
- `audit_logs`: append-only record of security-relevant actions
  (login, logout, owner bootstrap; payment verification and settings changes
  will write here too). Details must never contain secrets or payment data.

## Endpoints

- `POST /auth/login` `{email, password}` → sets session cookie, returns
  `{id, email, role}`. Unknown email, wrong password and inactive accounts
  all return the same 401 (a dummy Argon2 verification runs for unknown
  emails to blunt timing probing).
- `POST /auth/logout` → revokes the session and clears the cookie.
- `GET /auth/me` → current staff user, or 401.

Role guards for upcoming endpoints (`app/api/deps.py`):
`require_owner`, `require_cashier_or_owner`, `require_warehouse_or_owner`.
Owner can do everything; Cashier handles orders and payment verification;
Warehouse handles inventory/fulfilment and must never verify payments or
change settings/staff. Permissions are enforced on the backend, never only
hidden in the UI.

## Deployment assumptions

- Storefront/admin and API are served **same-site** (e.g. `outfitmaxing.com`
  + `api.outfitmaxing.com`, or the frontend proxies API calls), so the
  SameSite=Lax cookie is sent. A fully cross-site deployment would need
  SameSite=None + Secure and CSRF tokens — revisit before choosing domains.
- `CORS_ALLOWED_ORIGINS` must list the real frontend origin(s) in production;
  the default only allows `http://localhost:3000` for development.
- HTTPS everywhere in production (cookie is Secure when
  `APP_ENV=production`).

## Owner bootstrap (one time)

From `backend/` with `DATABASE_URL` set and migrations applied:

```bash
OWNER_EMAIL=you@example.com OWNER_PASSWORD='a-long-unique-password' \
  python -m app.modules.auth.create_owner
```

It refuses to run if an owner already exists. Unset `OWNER_PASSWORD`
afterwards. Staff management UI/API (create cashier/warehouse, deactivate,
password reset) is a later increment; until then accounts are created with
the service layer by the owner/developer.

## Not yet included

Login rate limiting/lockout, password reset, staff management endpoints,
CSRF tokens (not needed while SameSite=Lax same-site holds), and migrating
catalog/inventory admin endpoints from `X-Admin-Key` to role guards.
