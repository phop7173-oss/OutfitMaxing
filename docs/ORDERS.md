# OutfitMaxing — checkout, orders, manual payments

Status: orders increment (backend). Checkout creates real orders against
variant inventory; payment is Cash on Delivery or manual KBZPay/WavePay
verification. There is **no KBZPay/WavePay API integration and none should
be faked** — the customer submits a transaction reference, staff check the
money actually arrived in the shop account, and only then is the order
marked paid. A reference (or, later, a screenshot) alone never approves a
payment. Screenshot upload to a private R2 bucket is a later increment;
this increment is reference-only.

## API

Public (no login):

| Endpoint | Purpose |
|---|---|
| `GET /shop/settings` | Delivery fees, free-delivery threshold, KBZPay/WavePay display name+number, COD enabled + areas note, reservation expiry hours |
| `POST /orders` | Place an order → `201` order detail |
| `POST /orders/track` | `{order_code, phone}` → order detail; wrong code or phone is the same generic `404` |
| `POST /orders/payment-reference` | `{order_code, phone, payment_reference}` for a KBZPay/WavePay order still awaiting payment/review |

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
- Initial status: COD → `pending_payment`; KBZPay/WavePay with a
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
  are `409`. KBZPay/WavePay orders cannot be confirmed before payment.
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

## Settings defaults are placeholders

Migration 0005 seeds the singleton settings row with delivery fees `0`,
no free-delivery threshold, no KBZPay/WavePay display details, **COD
disabled**, and a 24-hour reservation window. These are safe placeholders,
not business decisions — the owner must set real values in Admin before
launch. Note KBZPay/WavePay orders are accepted even before display
numbers are set (the frontend should only offer configured methods);
only COD has a server-side on/off switch.

## Decisions still needed from the owner

1. Delivery fees (Yangon / other) and the free-delivery threshold, if any.
2. KBZPay and WavePay display name + number customers pay to.
3. COD: enabled or not, and which areas (the `cod_areas_note` text;
   area enforcement beyond the note is not built).
4. Reservation expiry hours (how long an unpaid order holds stock —
   including the payment-review auto-cancel behaviour above).
5. Refund policy: who approves, how money is returned, restock rules for
   returned items, delivery-fee refund or not.
6. Whether preorder products should be orderable online, and whether a
   payment screenshot upload (private R2) should follow the reference.
