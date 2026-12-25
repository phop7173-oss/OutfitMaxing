# OutfitMaxing — frontend/backend integration

Status: integration increment 2 (prototype storefront connected to the existing
FastAPI backend, catalog seeded with the 14 sourced products). This document
describes how the pieces fit together, how to run them locally, and what is
still missing. Nothing here is deployed yet; no hosting has been purchased.

## Architecture

```
Browser
  │  Next.js frontend (storefront + admin)          frontend/
  │  NEXT_PUBLIC_API_BASE_URL → API base URL
  ▼
FastAPI backend                                      backend/
  │  catalog (categories/products/variants/images/offers)
  │  inventory (locations/balances/reservations/movements)
  │  staff auth (cookie sessions, roles, audit log)
  │  orders (checkout, reservations, manual payment review, fulfilment)
  ▼
PostgreSQL (SQLAlchemy + Alembic migrations)
```

- The frontend never talks to the database and never decides prices, stock or
  order rules; it renders what the API returns. Prices are whole MMK integers
  (`price_mmk`), set server-side as time-windowed offers per variant.
- Product identity is server-generated: public codes `OM-P-000123` (from the
  `product_code_seq` sequence) and variant SKUs. Seeded variants use
  deterministic SKUs `OM-<source code>-<nnn>` (e.g. `OM-T2-001`).
- Staff authentication uses an httpOnly cookie session (`om_staff_session`,
  SameSite=Lax, Secure in production) with owner/cashier/warehouse roles
  enforced on the backend. See `docs/AUTH.md`. The interim shared
  `X-Admin-Key` still guards the older catalog/inventory admin endpoints
  during the transition and is deprecated.
- Storefront/admin and API must be served **same-site** (e.g.
  `outfitmaxing.com` + `api.outfitmaxing.com`, or the frontend proxies API
  calls) so the SameSite=Lax cookie is sent. A fully cross-site deployment
  would need SameSite=None + Secure and CSRF tokens.

### Environment variables

| Variable | Where | Purpose |
|---|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | frontend (`.env.local`) | Public API base URL, e.g. `http://localhost:8000`. Ships to the browser — no secrets. |
| `DATABASE_URL` | backend | PostgreSQL connection string. Production requires a non-default value. |
| `APP_ENV` | backend | `development` (default), `test`, or `production`. Production turns on the Secure cookie and config guards. |
| `CORS_ALLOWED_ORIGINS` | backend | Comma-separated browser origins allowed to call the API with credentials. Default `http://localhost:3000`; production must list the real storefront/admin origin(s). |
| `OWNER_EMAIL` / `OWNER_PASSWORD` | backend, one-time | Owner bootstrap only (see below); unset after use. |

## Run locally

Backend (PostgreSQL + Redis + API via Docker Compose; the API container runs
`alembic upgrade head` on start):

```bash
cp .env.example .env        # first time only; example credentials are dev-only
docker compose up           # API on http://127.0.0.1:8000, DB on 127.0.0.1:5432
```

Frontend:

```bash
cd frontend
cp .env.example .env.local  # NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
npm install
npm run dev                 # http://localhost:3000
```

## Seed the catalog (14 sourced products)

`backend/seed_data.json` holds the 14 products sourced on 2026-12-19 from the
original 1688 listings / exact-offer mirrors, with source-only information:
evidenced sizes/colours as variants (127 total), no invented stock
(`quantity: 0` everywhere), and evidence gaps recorded in each product's
`attributes.evidence_gaps`. Colours with no photo are flagged
`photo_status: "name_only"` on their variants; conflicted source claims
(heel heights, waist-chain length) and third-party brand names from source
titles are deliberately not published.

### Provisional prices (9 of 14)

On 2026-12-19 the owner approved provisional prices at a 40% margin for the
9 products whose landed cost could be calculated. Basis: reported
(unverified) CNY price × 810 MMK/CNY + packed kg × 25,000 MMK/kg, divided by
0.60, rounded to the nearest 100 MMK; excludes domestic China freight,
buying-agent fee and packaging. Each priced product carries the same
`price_mmk` on the product and every variant, plus
`attributes.provisional_price` (`status: "provisional"`, `margin_percent`,
`landed_basis_mmk`, `basis`, and a re-check note). Re-check after agent
verification; an owner price change must clear the provisional mark.

| Product (seed_key suffix) | Provisional price (MMK) | Landed basis (MMK) | Variants |
|---|---:|---:|---:|
| Oversized letter-print cotton tee (`-t2`) | 26,600 | 15,949 | 1 |
| White thick-sole sneaker (`-s1`) | 60,800 | 36,500 | 6 |
| Flat square-toe Mary Jane (`-s2`) | 62,000 | 37,229 | 12 |
| Platform loafer (`-s3`) | 84,900 | 50,920 | 12 |
| Hair claw clip (`-a1`) | 3,300 | 1,971 | 24 |
| Square pearl brooch (`-a2`) | 3,800 | 2,275 | 3 |
| Metal waist chain (`-a3`) | 10,700 | 6,436 | 1 |
| Men's glossy slip-on shoes (`-p2`) | 87,400 | 52,450 | 5 |
| Men's stretch long-sleeved shirt (`-p3`) | 46,600 | 27,970 | 5 |

The other 5 stay unpriced (`price_mmk: null` on product and variants, no
offers seeded), with the missing fact in `attributes.price_status` and
`attributes.evidence_gaps` for Admin:

- Pleated long skirt (`-b3`) — packed-weight conflict (150–300 g scenarios
  vs listed 1 kg).
- Men's washed wide-leg jeans (`-p5`) — packed-weight conflict (450 g vs
  1.0 kg) and 1688 CNY price not stated.
- Wide-leg sweatpants (`-p1`) — CNY price missing.
- Men's zip Henley knit (`-p4`) — CNY price missing.
- Women's soft-sole slip-on shoes (`-p6`) — true packed weight missing
  (listed 10 kg is a placeholder).

> Provisional status/basis is Admin information, not customer-facing.
> Resolved: public catalog responses (`GET /catalog/products` and
> `/catalog/products/{code}`) strip the admin-only attribute keys
> `provisional_price`, `price_status`, `seed_key`, `source_code`,
> `source_note` and `evidence_gaps` (`ADMIN_ONLY_ATTRIBUTE_KEYS` in
> `backend/app/api/catalog.py`); the X-Admin-Key catalog views and
> `/admin/shop` keep the full attributes. The Admin products list shows a
> "Provisional price" badge (landed basis in the tooltip) or an
> "Unpriced — <missing fact>" note from these attributes.

With the backend database up and migrations applied, from `backend/`:

```bash
python -m scripts.seed_catalog --dry-run   # report only (still reads the DB)
python -m scripts.seed_catalog             # create categories/products/variants/images/offers
```

- Idempotent: products are matched by the `seed_key` in
  `products.attributes` (fallback: name + category). Re-running adds only
  missing variants/images and never updates or deletes anything, so owner-set
  prices/stock are safe. In particular a provisional offer is created per
  priced variant **only if that variant has no current or future `ACTIVE`
  offer** (expired/cancelled offers do not block); an owner-set price is
  never overwritten and re-running the seed changes 0 prices. The run summary
  reports `offers_created` vs `offers_skipped` (priced variants that already
  had such an offer); `--dry-run` reports the same counts without writing.
- Creates **no stock rows** — quantity is never seeded or invented. Products
  are created `DRAFT`. Seeded offers are current prices: `ACTIVE`, starting
  at seed time, open-ended (`ends_at` null), via the catalog offer service.
- Refuses to run when `APP_ENV=production` unless `--allow-production` is
  passed explicitly.
- `fulfilment_mode` is seeded as `STOCK` because the schema requires a value;
  the owner should confirm STOCK vs PREORDER per product before publishing
  (a PREORDER product needs no quantity to pass the gate below).

### Visibility gate

Seeded products are hidden from the storefront until **all** of these hold
(enforced in the catalog service, not just the UI):

1. Product status is `ACTIVE` (publishing requires at least one active
   variant with a current price).
2. At least one active variant has a current offer (price in MMK) **and**,
   for `STOCK` products, available quantity > 0 on that same variant.

So even the 9 provisionally priced products stay hidden until the owner sets
quantity in Admin and publishes; the 5 unpriced products additionally need a
price once their missing fact is verified. Stock lives in inventory balances
per variant/location and starts at 0. Until the gate passes, the product does
not appear in the public catalog at all — there is no "price to be announced"
listing on the public API.

## Owner bootstrap

One time, from `backend/` with `DATABASE_URL` set and migrations applied
(full detail in `docs/AUTH.md`):

```bash
OWNER_EMAIL=you@example.com OWNER_PASSWORD='…' \
  python -m app.modules.auth.create_owner
```

It refuses to run if an owner already exists. Unset `OWNER_PASSWORD`
afterwards. Cashier/warehouse accounts and staff management UI are a later
increment.

## Images: now and next

Now: each seeded product has one cover photo, an edit of the original listing
photo (tight crop, consistent 3:4, 600×800 JPEG), served by the frontend from
`frontend/public/products/` and stored on the product as a same-site URL
(e.g. `/products/tee-letter-print.jpg`), linked to a variant of the cover
colour where that colour is evidenced. The shop logo is
`frontend/public/logo.png`. Because the legacy admin image API only accepts
`https://` URLs, the seed inserts these relative-URL image rows directly
(the shop wizard API accepts relative paths too).

> **Binary upload pending:** the GitHub connector used for this increment
> pushes UTF-8 text only, so the 14 cover JPEGs and `logo.png` could not be
> committed with this change. They are prepared locally (600×800, ~0.93 MB
> total). Before deploying, upload them to `frontend/public/products/` and
> `frontend/public/logo.png` via the GitHub web UI or a local git push, or
> move straight to the R2 step below and update the seeded image URLs.

Next step: move product photos to Cloudflare R2 (public bucket for product
photos, private bucket for payment screenshots) with an admin upload flow, so
the owner can add/replace photos — including the missing name-only colour
photos and the held-out cardigan — without a code deploy. Image URLs then
become `https://…` and can go through the normal image API.

## Checkout, orders, payments (backend built)

Backend increment delivered (migration `0005`): shop settings, checkout
with atomic stock reservations, order tracking, manual KBZPay/WavePay
reference verification, fulfilment transitions with role guards, refunds
and lazy reservation expiry. Full contract, state machine, role table and
open owner decisions: `docs/ORDERS.md`. Summary:

- `GET /shop/settings` (public) and `GET`/`PUT /admin/shop/settings`
  (owner-only write, audit-logged): delivery fees, free-delivery
  threshold, KBZPay/WavePay display details, COD switch/areas note,
  reservation expiry hours. Seeded defaults are placeholders (fees 0,
  COD off, no payment numbers) until the owner sets real values.
- `POST /orders` prices every line server-side from the current offer
  (clients never send prices), enforces the visibility gate per line,
  reserves all lines atomically in one transaction, and is idempotent on
  `idempotency_key`. `POST /orders/track` and
  `POST /orders/payment-reference` use order code + phone (generic 404).
- Payment methods: Cash on Delivery, KBZPay and WavePay with **manual**
  verification — the customer submits a transaction reference, staff
  verify it against the actual account, and only then is the order marked
  paid. A reference alone never approves a payment. There is no
  KBZPay/WavePay API integration and none should be faked. Payment
  screenshot upload (private R2) is a later increment.
- Admin order list/detail/transitions under `/admin/shop/orders`;
  warehouse can pack/ship but never verify payments (403), cancel or
  refund; cashier confirms/cancels/refunds; owner does everything.
  Unpaid orders auto-cancel when their reservation window passes (lazy,
  on access). Shipping deducts on-hand stock; cancelling releases it.

Still to come: the storefront checkout/tracking UI and admin orders UI
against this contract, R2 image/screenshot uploads, and a periodic
expiry sweeper if exact reporting is needed.

## Deployment outline (not purchased)

From the public hosting plan prepared 2026-12-19; buy only when the
production build is ready:

- Cloudflare Registrar/DNS/CDN for the domain and TLS.
- Railway (Singapore region): Next.js frontend service, FastAPI backend
  service, PostgreSQL. Estimated US$10–20/month plus ~US$11/year domain;
  set a spending alert. If bills grow, a fixed-price Singapore VPS is the
  cost fallback. Self-hosting on a laptop was assessed and not recommended
  for the public shop (power/internet/security dependence).
- Cloudflare R2 for images (above).
- Production config: `APP_ENV=production`, real `DATABASE_URL`,
  `CORS_ALLOWED_ORIGINS` set to the real frontend origin(s), HTTPS
  everywhere, same-site frontend/API domains for the session cookie.
- Still needed from the owner before launch: selling prices and stock,
  KBZPay/WavePay display details, delivery fees, shop phone/social links,
  and real staff accounts.

## Known limits

- Checkout/orders/payments backend is built (above); storefront/admin UI
  against it and payment-screenshot upload are still to come.
- Catalog/inventory admin endpoints still use the interim `X-Admin-Key`
  until they move to staff-login role guards.
- No login rate limiting/lockout, password reset, or staff management
  endpoints yet (see `docs/AUTH.md`).
- Seed data gaps are preserved, not filled: tee and Henley sizes/colours are
  not stated in their sources (single placeholder variant each), several
  colours are name-only without photos, and some material/size-chart details
  are unknown. Each product's `attributes.evidence_gaps` lists its own.
  Filling these needs a buying-agent SKU screenshot or sample verification —
  never substitute another product's photo or invent values.
- Product names/descriptions are English only; separate English/Myanmar
  product fields are deferred (the EN/မြန်မာ UI toggle exists).
- Cover photos only: the full variant photo sets exist in research files but
  are not yet in the repo; they arrive with the R2 upload flow.
