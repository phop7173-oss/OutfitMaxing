export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export interface Category {
  name: string;
  slug: string;
  parent_slug: string | null;
  sort_order: number;
}

export interface Variant {
  sku: string;
  size: string | null;
  color: string | null;
  extra?: Record<string, unknown>;
  is_active?: boolean;
  price_mmk: number | null;
  compare_at_price_mmk?: number | null;
  availability?: string | null; // in_stock | low_stock | out_of_stock | preorder
  quantity_on_hand?: number;
  quantity_reserved?: number;
  quantity_available?: number;
  // Raw field names on GET /admin/shop/inventory variants (mapped to the
  // quantity_* names above by fetchInventory).
  on_hand?: number;
  reserved?: number;
  available?: number;
}

export interface ProductImage {
  url: string | null;
  alt_text?: string | null;
  sort_order?: number;
  variant_sku?: string | null;
  color?: string | null;
}

export interface Completeness {
  has_product_id: boolean;
  has_price: boolean;
  has_quantity: boolean;
  has_image: boolean;
  visible: boolean;
  missing: string[];
}

/** Admin-only seed notes in attributes; stripped from public responses. */
export interface ProvisionalPrice {
  status?: string;
  margin_percent?: number;
  landed_basis_mmk?: number;
  basis?: string;
  note?: string;
}

export interface PriceStatus {
  status?: string;
  missing_fact?: string;
  note?: string;
}

export type ProductAttributes = Record<string, unknown> & {
  provisional_price?: ProvisionalPrice;
  price_status?: PriceStatus;
};

export interface Product {
  public_code: string;
  name: string;
  description: string | null;
  brand: string | null;
  category_slug: string;
  category_name: string;
  fulfilment_mode: string;
  status: string;
  attributes?: ProductAttributes;
  variants: Variant[];
  images: ProductImage[];
  completeness?: Completeness;
}

export interface StaffUser {
  id: string;
  email: string;
  role: string;
}

export interface Dashboard {
  products_total: number;
  products_visible: number;
  products_incomplete: number;
  variants_total: number;
  low_stock_variants: number;
  out_of_stock_variants: number;
}

export interface InventoryGroup {
  public_code: string;
  name: string;
  status?: string;
  category_name?: string;
  variants: Variant[];
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    credentials: "include",
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
      else if (body.detail) detail = JSON.stringify(body.detail);
    } catch { /* keep default */ }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

/** Accept either a bare list or a {items:[...]} page from the API. */
function asList<T>(data: T[] | { items: T[] }): T[] {
  return Array.isArray(data) ? data : (data.items ?? []);
}

// ---- public catalog ----
export async function fetchCategories(): Promise<Category[]> {
  return asList(await request<Category[] | { items: Category[] }>("/catalog/categories"));
}

export async function fetchProducts(): Promise<Product[]> {
  const data = await request<Product[] | { items: Product[] }>(
    "/catalog/products?limit=100",
  );
  return asList(data);
}

export async function fetchProduct(code: string): Promise<Product> {
  return request<Product>(`/catalog/products/${encodeURIComponent(code)}`);
}

// ---- auth ----
export async function login(email: string, password: string): Promise<StaffUser> {
  return request<StaffUser>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}
export async function logout(): Promise<void> {
  await request<unknown>("/auth/logout", { method: "POST" }).catch(() => undefined);
}
export async function fetchMe(): Promise<StaffUser> {
  return request<StaffUser>("/auth/me");
}

// ---- admin shop ----
export const fetchDashboard = () => request<Dashboard>("/admin/shop/dashboard");

export async function fetchAdminProducts(): Promise<Product[]> {
  return asList(
    await request<Product[] | { items: Product[] }>("/admin/shop/products"),
  );
}
export const fetchAdminProduct = (code: string) =>
  request<Product>(`/admin/shop/products/${encodeURIComponent(code)}`);

export interface WizardPayload {
  name: string;
  description: string | null;
  brand: string | null;
  category_slug: string;
  category_name: string;
  status: string;
  fulfilment_mode: string;
  attributes: Record<string, unknown>;
  price_mmk: number | null;
  variants: {
    sku?: string;
    size: string | null;
    color: string | null;
    extra: Record<string, unknown>;
    price_mmk: number | null;
    quantity: number;
  }[];
  images: {
    url: string;
    color: string | null;
    // Index into variants[] of the first variant with this colour; keeps
    // the image linked even when color is null (backend matches by index
    // before colour).
    variant_index?: number;
    alt_text: string | null;
    sort_order: number;
  }[];
}

export const createAdminProduct = (payload: WizardPayload) =>
  request<Product>("/admin/shop/products", {
    method: "POST",
    body: JSON.stringify(payload),
  });
export const updateAdminProduct = (code: string, payload: WizardPayload) =>
  request<Product>(`/admin/shop/products/${encodeURIComponent(code)}`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });

export async function fetchInventory(): Promise<InventoryGroup[]> {
  const data = await request<
    InventoryGroup[] | { items: InventoryGroup[] } | { groups: InventoryGroup[] }
  >("/admin/shop/inventory");
  const groups = Array.isArray(data)
    ? data
    : "groups" in data
      ? (data.groups ?? [])
      : (data.items ?? []);
  // The inventory endpoint names stock on_hand/reserved/available, while
  // admin product variants use quantity_*; normalise to quantity_* so the
  // inventory page reads the same fields as everywhere else.
  return groups.map((g) => ({
    ...g,
    variants: g.variants.map((v) => ({
      ...v,
      quantity_on_hand: v.quantity_on_hand ?? v.on_hand,
      quantity_reserved: v.quantity_reserved ?? v.reserved,
      quantity_available: v.quantity_available ?? v.available,
    })),
  }));
}

export const adjustInventory = (body: {
  sku: string;
  mode: "delta" | "set";
  quantity: number;
  reason: string;
}) =>
  request<unknown>("/admin/shop/inventory/adjust", {
    method: "POST",
    body: JSON.stringify(body),
  });

// ---- shop settings + orders ----

/** Public shop settings (GET /shop/settings). The MMQR merchant payload
 *  is never exposed here — only whether MMQR is on and the display name. */
export interface ShopSettings {
  delivery_fee_yangon_mmk: number;
  delivery_fee_other_mmk: number;
  free_delivery_threshold_mmk: number | null;
  kbzpay_display_name: string | null;
  kbzpay_number: string | null;
  wavepay_display_name: string | null;
  wavepay_number: string | null;
  cod_enabled: boolean;
  cod_areas_note: string | null;
  reservation_expiry_hours: number;
  mmqr_enabled: boolean;
  mmqr_display_name: string | null;
}

/** Admin shop settings (GET/PUT /admin/shop/settings): additionally the
 *  static merchant MMQR payload the dynamic per-order QR is built from. */
export interface AdminShopSettings extends ShopSettings {
  mmqr_payload: string | null;
}

export type PaymentMethod = "cod" | "kbzpay" | "wavepay" | "mmqr";

export type OrderStatus =
  | "pending_payment" | "payment_review" | "paid" | "confirmed"
  | "processing" | "packing" | "ready_for_dispatch" | "shipped"
  | "delivered" | "cancelled" | "refund_pending" | "refunded";

export interface OrderItem {
  product_code: string;
  product_name: string;
  sku: string;
  colour: string | null;
  size: string | null;
  unit_price_mmk: number;
  quantity: number;
  line_total_mmk: number;
  image_url: string | null;
}

export interface OrderEvent {
  status: string;
  note: string | null;
  created_at: string;
}

export interface OrderDetail {
  order_code: string;
  status: OrderStatus;
  payment_status: string;
  payment_method: PaymentMethod;
  customer_name: string;
  phone: string;
  address: string;
  city: string;
  township: string;
  instructions: string | null;
  subtotal_mmk: number;
  delivery_fee_mmk: number;
  total_mmk: number;
  items: OrderItem[];
  payment_reference: string | null;
  /** Dynamic MMQR EMV payload for the exact order total. Present on
   *  public order responses (checkout create + tracking) while the order
   *  is pending_payment / payment_review; null otherwise. */
  mmqr_payload: string | null;
  reservation_expires_at: string | null;
  created_at: string;
  events: OrderEvent[];
}

/** Row from GET /admin/shop/orders; the endpoint may return summaries or
 *  full details, so only the fields the list renders are required here. */
export interface AdminOrderSummary {
  order_code: string;
  status: OrderStatus;
  payment_status?: string;
  payment_method?: PaymentMethod;
  customer_name?: string;
  phone?: string;
  city?: string;
  township?: string;
  total_mmk: number;
  created_at?: string;
}

export interface CreateOrderPayload {
  customer_name: string;
  phone: string;
  address: string;
  city: string;
  township: string;
  instructions?: string;
  payment_method: PaymentMethod;
  payment_reference?: string;
  items: { sku: string; quantity: number }[];
  idempotency_key: string;
}

export const fetchShopSettings = () => request<ShopSettings>("/shop/settings");

export const createOrder = (payload: CreateOrderPayload) =>
  request<OrderDetail>("/orders", {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const trackOrder = (order_code: string, phone: string) =>
  request<OrderDetail>("/orders/track", {
    method: "POST",
    body: JSON.stringify({ order_code, phone }),
  });

export const submitPaymentReference = (
  order_code: string, phone: string, payment_reference: string,
) =>
  request<OrderDetail>("/orders/payment-reference", {
    method: "POST",
    body: JSON.stringify({ order_code, phone, payment_reference }),
  });

// ---- admin orders + settings ----
export async function fetchAdminOrders(
  status?: string, q?: string,
): Promise<AdminOrderSummary[]> {
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  if (q?.trim()) params.set("q", q.trim());
  const qs = params.toString();
  return asList(
    await request<AdminOrderSummary[] | { items: AdminOrderSummary[] }>(
      `/admin/shop/orders${qs ? `?${qs}` : ""}`,
    ),
  );
}

export const fetchAdminOrder = (code: string) =>
  request<OrderDetail>(`/admin/shop/orders/${encodeURIComponent(code)}`);

export const transitionAdminOrder = (
  code: string,
  body: { to_status: OrderStatus; note?: string; restock?: boolean },
) =>
  request<OrderDetail>(
    `/admin/shop/orders/${encodeURIComponent(code)}/transition`,
    { method: "POST", body: JSON.stringify(body) },
  );

export const verifyAdminOrderPayment = (
  code: string, body: { approve: boolean; note?: string },
) =>
  request<OrderDetail>(
    `/admin/shop/orders/${encodeURIComponent(code)}/payment/verify`,
    { method: "POST", body: JSON.stringify(body) },
  );

export const fetchAdminSettings = () =>
  request<AdminShopSettings>("/admin/shop/settings");

export const updateAdminSettings = (settings: AdminShopSettings) =>
  request<AdminShopSettings>("/admin/shop/settings", {
    method: "PUT",
    body: JSON.stringify(settings),
  });

// ---- helpers ----
export function formatMmk(value: number | null | undefined): string {
  if (value === null || value === undefined) return "Price to be announced";
  return `${value.toLocaleString("en-US")} MMK`;
}

export function minPrice(p: Product): number | null {
  const prices = p.variants
    .map((v) => v.price_mmk)
    .filter((v): v is number => v !== null && v !== undefined);
  return prices.length ? Math.min(...prices) : null;
}

export function firstImage(p: Product): string | null {
  const sorted = [...p.images].sort(
    (a, b) => (a.sort_order ?? 0) - (b.sort_order ?? 0),
  );
  return sorted.find((i) => i.url)?.url ?? null;
}
