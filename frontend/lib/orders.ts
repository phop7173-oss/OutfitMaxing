import type { OrderStatus, ShopSettings } from "./api";
import type { DictKey } from "./i18n";

export const ORDER_STATUSES: OrderStatus[] = [
  "pending_payment", "payment_review", "paid", "confirmed", "processing",
  "packing", "ready_for_dispatch", "shipped", "delivered", "cancelled",
  "refund_pending", "refunded",
];

/** Transitions offered in admin for each status. The backend is the
 *  authority and rejects anything it does not allow; its error is shown. */
export const ORDER_TRANSITIONS: Record<OrderStatus, OrderStatus[]> = {
  // paid / pending_payment / payment_review are reached only via payment
  // verification or customer reference submission, never this endpoint.
  pending_payment: ["confirmed", "cancelled"],
  payment_review: ["cancelled"],
  paid: ["confirmed", "refund_pending"],
  confirmed: ["processing", "cancelled", "refund_pending"],
  processing: ["packing", "cancelled"],
  packing: ["ready_for_dispatch"],
  ready_for_dispatch: ["shipped"],
  shipped: ["delivered"],
  delivered: ["refund_pending"],
  cancelled: [],
  refund_pending: ["refunded"],
  refunded: [],
};

export function statusLabelKey(status: string): DictKey | null {
  return (ORDER_STATUSES as string[]).includes(status)
    ? (`status_${status}` as DictKey)
    : null;
}

const PAYMENT_STATUS_KEYS = [
  "unpaid", "pending", "pending_review", "under_review", "paid",
  "rejected", "failed", "refunded", "due_on_delivery",
];

export function paymentStatusLabelKey(status: string): DictKey | null {
  return PAYMENT_STATUS_KEYS.includes(status)
    ? (`ps_${status}` as DictKey)
    : null;
}

/** Yangon detection for the delivery-fee preview, English or Myanmar. */
export function isYangon(city: string, township: string): boolean {
  const text = `${city} ${township}`.toLowerCase();
  return text.includes("yangon") || text.includes("ရန်ကုန်");
}

/** Delivery-fee preview from shop settings. Returns null when the fee
 *  cannot be previewed yet (no city/township entered and the free-delivery
 *  threshold is not met). The backend computes the authoritative fee. */
export function previewDeliveryFee(
  settings: ShopSettings, subtotal: number, city: string, township: string,
): number | null {
  if (
    settings.free_delivery_threshold_mmk !== null &&
    subtotal >= settings.free_delivery_threshold_mmk
  ) {
    return 0;
  }
  if (!city.trim() && !township.trim()) return null;
  return isYangon(city, township)
    ? settings.delivery_fee_yangon_mmk
    : settings.delivery_fee_other_mmk;
}

export function formatOrderDate(iso: string, lang: "en" | "my"): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(lang === "my" ? "my-MM" : "en-GB", {
    day: "numeric", month: "short", year: "numeric",
    hour: "numeric", minute: "2-digit",
  });
}
