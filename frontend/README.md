# OutfitMaxing frontend

Next.js + TypeScript storefront and admin shell. Talks only to the FastAPI
backend (`NEXT_PUBLIC_API_BASE_URL`); prices, stock and order rules are always
decided server-side.

## Run locally

```bash
cp .env.example .env.local   # set NEXT_PUBLIC_API_BASE_URL if not localhost:8000
npm install
npm run dev                  # http://localhost:3000
```

Start the backend first (see the repository README). The backend must allow
this origin in `CORS_ALLOWED_ORIGINS` (default already includes
`http://localhost:3000`) so the admin login cookie works.

## Scope of this scaffold

- Storefront home shell listing public catalog products (name, category,
  MMK price, original photo when present).
- Staff login page posting to `POST /auth/login` (httpOnly cookie session).
- EN/မြန်မာ toggle placeholder (full i18n is a later increment).

Not yet: product detail, cart/checkout, admin dashboard/Add Product wizard,
image pipeline. Those follow the approved prototype in later increments.
