# OutfitMaxing — checkout, orders, manual payments

Status: orders increment (backend). Checkout creates real orders against
variant inventory; payment is Cash on Delivery or manual
KBZPay/WavePay/MMQR verification. There is **no KBZPay/WavePay/MMQR API
integration and none should be faked** — the customer submits a
transaction reference, staff check the money actually arrived in the shop
account, and only then is the order marked paid. A reference (or, later,
a screenshot) alone never approves a payment. Screenshot upload to a
private R2 bucket is a later increment; this increment is reference-only.
MMQR adds a per-order dynamic QR (exact total + order code) the customer
scans in their own bank/wallet app — see [MMQR](#mmqr) below; it does not
change the manual-verification rule.

## API

Public (no login):

| Endpoint | Purpose |
|---|---|
| `GET /shop/settings` | Delivery fees, free-delivery threshold, KBZPay/WavePay display name+number, `mmqr_enabled` + `mmqr_display_name` (**never** the static `mmqr_payload`), COD enabled + areas note, reservation expiry hours |
| `POST /orders` | Place an order → `201` order detail |
| `POST /orders/track` | `{order_code, phone}` → order detail; wrong code or phone is the same generic `404` |
| `POST /orders/payment-reference` | `{order_code, phone, payment_reference}` for a KBZPay/WavePay/MMQR order still awaiting payment/review |

Public order detail (checkout, tracking, payment-reference responses)
includes `mmqr_payload`: the per-order dynamic MMQR payload string while
an `mmqr` order is `pending_payment`/`payment_review`, otherwise `null`.
Admin order list/detail responses never populate it (detail returns
`null`, list has no such field). Admin settings (`GET`/`PUT
/admin/shop/settings`) are the only place the static payload is returned
or accepted; `PUT` is a full replacement and must now also send
`mmqr_enabled`, `mmqr_payload` and `mmqr_display_name`.

Staff (session cookie, roles enforced on the backend):

| Endpoint | Who |
|---|---|
| `GET /admin/shop/settings` | any staff |
| `PUT /admin/shop/settings` | **owner only**, full replacement, audit-logged |
| `GET /admin/shop/orders?status=&q=` | any staff; `q` matches order code, customer name, phone; newest first, max 500 |
| `GET /admin/shop/orders/{order_code}` | any staff |
| `POST /admin/shop/orders/{order_code}/transition` | `{to_status, note?, restock?}`, role-checked (below) |
| `POST /admin/shop/orders/{order_code}/payment/verify` | `{approve, note?}` **cashier/owner only — warehouse gets 403** |

Order codes are server-generated `OM-O-000123` (sequence-backed, like
`OM-P-` product codes). Money is whole MMK integers everywhere.

## Checkout rules (server-side, always)

- The client sends SKUs and quantities only — **never prices** (unknown
  fields are rejected). Each line is priced from the variant's current
  offer and snapshotted onto the order item (product code/name, SKU,
  colour, size, unit price, image), so later catalog edits never rewrite a
  placed order.
- Visibility gate per line: product `ACTIVE`, variant active, current
  price, and stock available. Unpriced/draft/unknown SKUs → `422`;
  insufficient stock → `409`. Preorder products cannot be ordered online
  yet (`422`) — every seeded product is `STOCK`; revisit if preorder
  selling is wanted.
- Stock is reserved atomically for **all lines in one transaction**
  (existing inventory reservations, `reference_type="order"`): concurrent
  checkouts can never both take the last unit, and a failed line reserves
  nothing. Duplicate SKUs in one cart are merged.
- `idempotency_key` (client-generated per checkout attempt) is required:
  a retry/double-submit with the same key returns the original order with
  no second reservation.
- Delivery fee from settings: Yangon fee when `city` contains "yangon"
  (case-insensitive) or "ရန်ကုန်", otherwise the other fee; free when a
  positive `free_delivery_threshold_mmk` is set and the subtotal reaches
  it. `total = subtotal + delivery fee`, computed server-side.
- COD: rejected with `422` when `cod_enabled` is off in settings. A
  `payment_reference` on a COD order is rejected (`422`).
- MMQR: rejected with `422` unless `mmqr_enabled` is on **and** a valid
  static payload is stored — the server never accepts an MMQR order it
  cannot show a QR for.
- Initial status: COD → `pending_payment`; KBZPay/WavePay/MMQR with a
  reference → `payment_review` (`payment_status=under_review`); without →
  `pending_payment` until the customer submits the reference.

## States

```
pending_payment ──confirm (COD only)──▶ confirmed ─▶ processing ─▶ packing
      │  ▲                                  │            │              │
      │  └── verify reject                  │            │              ▼
      ▼                                     │            │     ready_for_dispatch
payment_review ──verify approve──▶ paid ────┘            │              │
      │                                                  ▼              ▼
      └──────────────▶ cancelled ◀────────────────── cancelled       shipped
                                                                          │
paid / confirmed / delivered ─▶ refund_pending ─▶ refunded           delivered
```

- `payment_status`: `unpaid`, `under_review`, `paid`, `rejected`,
  `refunded`. Verify approve → status `paid`, payment `paid`. Verify
  reject → back to `pending_payment`, payment `rejected`, and the
  reservation window restarts so the customer can correct/resubmit.
  Delivered COD → payment `paid` (cash collected, recorded as an approved
  COD payment row).
- `paid`, `pending_payment` and `payment_review` cannot be set through
  the generic transition endpoint (`422`) — only verification and
  customer reference submission move an order there. Invalid transitions
  are `409`. KBZPay/WavePay/MMQR orders cannot be confirmed before payment.
  Only a paid order can enter `refund_pending` (cancel an unpaid one).
- `cancelled` and `refunded` are terminal. Every status change writes an
  `order_events` row (shown on customer tracking); every admin action
  also writes an audit-log entry.

### Roles

| Action | Owner | Cashier | Warehouse |
|---|:---:|:---:|:---:|
| Read orders/settings | ✓ | ✓ | ✓ |
| Update settings | ✓ | — | — |
| Verify/reject payment | ✓ | ✓ | **403** |
| Confirm, cancel, deliver, refund | ✓ | ✓ | — |
| Processing, packing, ready, ship | ✓ | — | ✓ |

## Stock lifecycle and reservation expiry

- Placing an order holds stock (`reserved`) for
  `reservation_expiry_hours` (settings, default 24). The hold is not a
  deduction: `on_hand` only drops when the order ships (reservation
  committed).
- **Lazy expiry:** an order still in `pending_payment`/`payment_review`
  past its window is auto-cancelled and its stock released the next time
  it is accessed (customer tracking, payment-reference submission, admin
  list/detail/transition/verify). Checkout also frees expired holds on
  the SKUs being bought. There is no background sweeper yet — an expired
  order nobody looks at stays `pending_payment` in the database, but its
  stock is already sellable (availability ignores expired holds) and it
  cancels on first access. Add a periodic job if exact reporting matters.
  ⚠️ This includes `payment_review`: if a customer paid but staff do not
  verify within the window, the order auto-cancels. Submitting a
  reference (and a verify-reject) restarts the window. Verify promptly.
- Once paid/confirmed, the hold is extended for fulfilment (365 days
  internally) so packing never loses the stock. Cancelling releases the
  hold. Refunding an unshipped order releases the hold; refunding a
  shipped/delivered order restocks `on_hand` only when staff pass
  `restock: true` (item returned sellable) — the flag is recorded on the
  order and the restock is an inventory movement. A refund itself is
  still a manual transfer by staff; the system only records it.

## MMQR

MMQR is Myanmar's EMVCo merchant-presented QR standard: one QR that
banking/wallet apps scan to pay a merchant. The shop needs a **merchant**
MMQR issued by its bank/wallet provider — a personal account QR or a
self-made QR image is not a substitute.

### How it works here

1. The owner pastes the shop's **static** merchant payload (the text
   encoded in the issued QR) into Admin settings once, with a display
   name, and enables MMQR. The backend validates it on save: EMV TLV
   structure, tag `00=01`, a merchant account tag (26–51), currency
   `53=104` (MMK), country `58=MM`, and a valid CRC16 (tag `63`).
   Enabling MMQR without a payload, or saving an invalid payload, is
   rejected with `422`. The static payload is admin-only: public
   settings expose only `mmqr_enabled` + `mmqr_display_name`, and it is
   kept out of audit-log details.
2. At checkout with `payment_method="mmqr"`, the order is created as
   usual (`pending_payment`, or `payment_review` if a reference was
   already submitted). The checkout/tracking response carries
   `mmqr_payload`: a **dynamic** payload derived from the static one —
   point-of-initiation `01=12`, amount tag `54` = the exact order total
   in whole MMK, additional-data tag `62` subtag `01` = the order code
   (e.g. `OM-O-000123`), merchant name/city and all other tags preserved,
   CRC recomputed. The frontend renders that string as a QR image; the
   customer scans it in their own bank/wallet app, which pre-fills the
   merchant, amount and reference.
3. The customer then submits their transaction reference
   (`POST /orders/payment-reference`) exactly like KBZPay/WavePay, and a
   cashier/owner verifies the money actually arrived — **same amount,
   same order-code reference** — in the real merchant account before
   approving. Warehouse cannot verify (403). Reject returns the order to
   `pending_payment` with a fresh reservation window, and the QR shows
   again on tracking.

Disabling MMQR stops new MMQR checkouts (`422`) but does not strand an
already-placed order: while a payload is stored, its QR keeps showing on
tracking. Removing the payload makes `mmqr_payload` return `null` (never
an error) — the customer then needs another payment method or shop help.

### Setup steps for the owner

1. Apply for / obtain the shop's merchant MMQR from your bank or wallet
   provider and confirm which account settlements land in.
2. Get the payload **text**: if the provider only gives a QR image,
   decode it with a trusted offline QR decoder and check the decoded
   merchant name is the shop's. Do not paste bank passwords/OTPs
   anywhere — the payload is just the QR's encoded text.
3. In Admin settings, paste the payload, set the display name customers
   should see, enable MMQR, save. A `422` means the payload was copied
   incompletely or is not an MMK/MM merchant payload.
4. Place a small test order, scan the checkout QR with a banking/wallet
   app, and confirm the app shows the correct merchant name, exact
   amount and order-code reference **before** paying. Pay it, submit the
   reference, and verify it in Admin end-to-end before offering MMQR to
   customers.

### What MMQR here does not do

- Generating the QR moves no money and confirms nothing. There is no
  webhook or provider callback: **payment is confirmed only by staff
  checking the merchant account**, exactly like KBZPay/WavePay. A
  reference or screenshot alone never approves a payment.
- `mmqrcodegenerator.com` (and similar sites) is only a QR **image
  generator**: it turns text into a picture. It cannot receive payments,
  hold a merchant account, verify a transaction, or settle money, and
  it is not needed here — the backend builds the payload and the
  frontend renders the image. Never enter bank credentials into such a
  site.
- Automatic payment confirmation would need a licensed MMQR
  acquirer/payment provider with an API + webhook (and its fees,
  onboarding and reconciliation rules). That is a later decision; until
  then manual verification is the design, not a stopgap to fake around.

## Settings defaults are placeholders

Migration 0005 seeds the singleton settings row with delivery fees `0`,
no free-delivery threshold, no KBZPay/WavePay display details, **COD
disabled**, and a 24-hour reservation window; migration 0006 adds MMQR
**disabled** with no payload/display name. These are safe placeholders,
not business decisions — the owner must set real values in Admin before
launch. Note KBZPay/WavePay orders are accepted even before display
numbers are set (the frontend should only offer configured methods);
COD and MMQR have server-side on/off switches.

## Decisions still needed from the owner

1. Delivery fees (Yangon / other) and the free-delivery threshold, if any.
2. KBZPay and WavePay display name + number customers pay to.
   MMQR: the merchant payload + display name from the bank/wallet, and
   whether to enable it (see [MMQR](#mmqr) setup steps).
3. COD: enabled or not, and which areas (the `cod_areas_note` text;
   area enforcement beyond the note is not built).
4. Reservation expiry hours (how long an unpaid order holds stock —
   including the payment-review auto-cancel behaviour above).
5. Refund policy: who approves, how money is returned, restock rules for
   returned items, delivery-fee refund or not.
6. Whether preorder products should be orderable online, and whether a
   payment screenshot upload (private R2) should follow the reference.
