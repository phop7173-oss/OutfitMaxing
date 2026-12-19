"use client";

import {
  formatMmk, type OrderDetail, type PaymentMethod, type ShopSettings,
} from "../lib/api";
import { useLang } from "../lib/i18n";
import {
  formatOrderDate, paymentStatusLabelKey, statusLabelKey,
} from "../lib/orders";

export function StatusBadge({ status }: { status: string }) {
  const { t } = useLang();
  const key = statusLabelKey(status);
  return (
    <span className={`badge status-badge status-${status}`}>
      {key ? t(key) : status}
    </span>
  );
}

export function paymentMethodLabel(
  method: PaymentMethod, t: ReturnType<typeof useLang>["t"],
): string {
  return method === "cod" ? t("cod") : method === "kbzpay" ? t("kbzpay") : t("wavepay");
}

export function PaymentStatusText({ status }: { status: string }) {
  const { t } = useLang();
  const key = paymentStatusLabelKey(status);
  return <>{key ? t(key) : status}</>;
}

/** Payment instructions for the chosen method. Display name/number are
 *  shown only when the shop has set them in settings; otherwise the
 *  customer is told the shop will confirm payment details. */
export function PaymentInstructions({
  method, settings,
}: {
  method: PaymentMethod;
  settings: ShopSettings | null;
}) {
  const { t } = useLang();
  if (method === "cod") {
    return (
      <div className="payment-box">
        <strong>{t("cod")}</strong>
        <p className="note">{t("payOnDelivery")}</p>
        {settings?.cod_areas_note && <p className="note">{settings.cod_areas_note}</p>}
      </div>
    );
  }
  const name = method === "kbzpay"
    ? settings?.kbzpay_display_name
    : settings?.wavepay_display_name;
  const number = method === "kbzpay"
    ? settings?.kbzpay_number
    : settings?.wavepay_number;
  return (
    <div className="payment-box">
      <strong>{method === "kbzpay" ? t("kbzpay") : t("wavepay")}</strong>
      {name && (
        <div className="summary-row">
          <span className="meta">{t("accountName")}</span><span>{name}</span>
        </div>
      )}
      {number && (
        <div className="summary-row">
          <span className="meta">{t("accountNumber")}</span><span>{number}</span>
        </div>
      )}
      {(!name || !number) && <p className="note">{t("paymentDetailsConfirm")}</p>}
    </div>
  );
}

export function OrderItemsAndTotals({ order }: { order: OrderDetail }) {
  const { t } = useLang();
  return (
    <>
      <ul className="summary-list">
        {order.items.map((i) => (
          <li key={i.sku}>
            <span className="order-item-name">
              {i.image_url && (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={i.image_url} alt="" className="order-thumb" />
              )}
              <span>
                {i.product_name}{" "}
                {[i.colour, i.size].filter(Boolean).join(" · ")} × {i.quantity}
                <span className="meta sku"> {i.sku}</span>
              </span>
            </span>
            <span>{formatMmk(i.line_total_mmk)}</span>
          </li>
        ))}
      </ul>
      <div className="summary-row">
        <span>{t("subtotal")}</span><span>{formatMmk(order.subtotal_mmk)}</span>
      </div>
      <div className="summary-row">
        <span>{t("deliveryFee")}</span>
        <span>{order.delivery_fee_mmk === 0 ? t("deliveryFeeFree") : formatMmk(order.delivery_fee_mmk)}</span>
      </div>
      <div className="summary-row summary-total">
        <span>{t("total")}</span><strong>{formatMmk(order.total_mmk)}</strong>
      </div>
    </>
  );
}

export function OrderTimeline({ order }: { order: OrderDetail }) {
  const { t, lang } = useLang();
  if (!order.events?.length) return null;
  return (
    <>
      <h2>{t("orderTimeline")}</h2>
      <ol className="timeline">
        {order.events.map((e, idx) => {
          const key = statusLabelKey(e.status);
          return (
            <li key={`${e.created_at}-${idx}`}>
              <span className="timeline-dot" aria-hidden="true" />
              <div>
                <div>{key ? t(key) : e.status}</div>
                {e.note && <div className="meta">{e.note}</div>}
                <div className="meta">{formatOrderDate(e.created_at, lang)}</div>
              </div>
            </li>
          );
        })}
      </ol>
    </>
  );
}
