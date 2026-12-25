"use client";

import { QRCodeSVG } from "qrcode.react";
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
  return method === "cod" ? t("cod")
    : method === "kbzpay" ? t("kbzpay")
    : method === "mmqr" ? t("mmqr")
    : t("wavepay");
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
  if (method === "mmqr") {
    // No QR yet at this point: the dynamic payload for the exact total is
    // generated per order and shown on the confirmation / track page.
    return (
      <div className="payment-box">
        <strong>{t("mmqr")}</strong>
        <p className="note">{t("mmqrSub")}</p>
        {settings?.mmqr_display_name && (
          <div className="summary-row">
            <span className="meta">{t("mmqrRecipient")}</span>
            <span>{settings.mmqr_display_name}</span>
          </div>
        )}
        <p className="note">{t("mmqrQrAfterOrder")}</p>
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

/** MMQR payment QR for a placed order. Renders only when the order
 *  response carries a dynamic payload (exact total, while payment is
 *  pending/under review). Showing the QR never means payment is
 *  confirmed — the shop verifies the submitted reference manually.
 *  `referenceHint` picks the submit-reference wording: "track" on the
 *  checkout confirmation, "below" on the track page above its form. */
export function MmqrPayment({
  order, displayName, referenceHint,
}: {
  order: OrderDetail;
  displayName?: string | null;
  referenceHint: "track" | "below";
}) {
  const { t } = useLang();
  if (!order.mmqr_payload) return null;
  return (
    <div className="payment-box mmqr-box">
      <strong>{t("mmqr")}</strong>
      <div className="mmqr-qr">
        <QRCodeSVG
          value={order.mmqr_payload}
          size={260}
          marginSize={4}
          title={`${t("mmqr")} — ${order.order_code}`}
        />
      </div>
      <div className="summary-row">
        <span className="meta">{t("mmqrAmountToPay")}</span>
        <strong>{formatMmk(order.total_mmk)}</strong>
      </div>
      <div className="summary-row">
        <span className="meta">{t("orderCode")}</span>
        <span className="order-code">{order.order_code}</span>
      </div>
      {displayName && (
        <div className="summary-row">
          <span className="meta">{t("mmqrRecipient")}</span>
          <span>{displayName}</span>
        </div>
      )}
      <p className="note">{t("mmqrScanInstructions")}</p>
      <p className="note">
        {referenceHint === "below"
          ? t("mmqrSubmitReferenceBelow")
          : t("mmqrSubmitReferenceOnTrack")}
      </p>
      <p className="note">{t("mmqrNotConfirmed")}</p>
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
