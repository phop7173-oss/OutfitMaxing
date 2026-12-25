"use client";

import { useEffect, useState } from "react";
import {
  MmqrPayment, OrderItemsAndTotals, OrderTimeline, PaymentStatusText,
  StatusBadge, paymentMethodLabel,
} from "../../components/order-view";
import {
  ApiError, fetchShopSettings, submitPaymentReference, trackOrder,
  type OrderDetail,
} from "../../lib/api";
import { useLang } from "../../lib/i18n";
import { formatOrderDate } from "../../lib/orders";

export default function TrackPage() {
  const { t, lang } = useLang();
  const [code, setCode] = useState("");
  const [phone, setPhone] = useState("");
  const [order, setOrder] = useState<OrderDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [searching, setSearching] = useState(false);
  const [reference, setReference] = useState("");
  const [refError, setRefError] = useState<string | null>(null);
  const [refNotice, setRefNotice] = useState<string | null>(null);
  const [refBusy, setRefBusy] = useState(false);
  // MMQR recipient display name comes from public shop settings (the
  // tracking response carries only the payload). Best-effort: the QR
  // still renders if settings cannot be loaded.
  const [mmqrDisplayName, setMmqrDisplayName] = useState<string | null>(null);

  useEffect(() => {
    if (!order?.mmqr_payload) return;
    let cancelled = false;
    fetchShopSettings()
      .then((s) => {
        if (!cancelled) setMmqrDisplayName(s.mmqr_display_name);
      })
      .catch(() => undefined);
    return () => { cancelled = true; };
  }, [order?.mmqr_payload]);

  async function onSearch(e: React.FormEvent) {
    e.preventDefault();
    if (searching || !code.trim() || !phone.trim()) return;
    setSearching(true);
    setError(null);
    setRefNotice(null);
    setRefError(null);
    try {
      const found = await trackOrder(code.trim(), phone.trim());
      setOrder(found);
      setReference(found.payment_reference ?? "");
    } catch (err) {
      setOrder(null);
      setError(
        err instanceof ApiError && err.status === 404
          ? t("orderNotFound")
          : `${t("trackFailed")}${err instanceof Error ? ` ${err.message}` : ""}`,
      );
    } finally {
      setSearching(false);
    }
  }

  async function onSubmitReference(e: React.FormEvent) {
    e.preventDefault();
    if (!order || refBusy || !reference.trim()) return;
    setRefBusy(true);
    setRefError(null);
    setRefNotice(null);
    try {
      const updated = await submitPaymentReference(
        order.order_code, phone.trim(), reference.trim(),
      );
      setOrder(updated);
      setRefNotice(t("referenceSubmitted"));
    } catch (err) {
      setRefError(
        `${t("referenceFailed")}${err instanceof Error ? ` ${err.message}` : ""}`,
      );
    } finally {
      setRefBusy(false);
    }
  }

  const canAddReference =
    order !== null &&
    order.status === "pending_payment" &&
    order.payment_method !== "cod";

  return (
    <section className="narrow">
      <h1>{t("trackTitle")}</h1>
      <p className="note">{t("trackSub")}</p>
      <form onSubmit={onSearch}>
        <label>{t("orderCode")} *
          <input required value={code} onChange={(e) => setCode(e.target.value)}
            autoComplete="off" />
        </label>
        <label>{t("phone")} *
          <input required type="tel" autoComplete="tel" value={phone}
            onChange={(e) => setPhone(e.target.value)} />
        </label>
        <button type="submit" className="btn btn-block" disabled={searching}>
          {searching ? t("searching") : t("findOrder")}
        </button>
      </form>
      {error && <p className="error" role="alert">{error}</p>}

      {order && (
        <div className="order-detail">
          <div className="order-head">
            <strong className="order-code">{order.order_code}</strong>
            <StatusBadge status={order.status} />
          </div>
          <div className="summary-row">
            <span className="meta">{t("placedOn")}</span>
            <span>{formatOrderDate(order.created_at, lang)}</span>
          </div>
          <div className="summary-row">
            <span className="meta">{t("paymentMethod")}</span>
            <span>{paymentMethodLabel(order.payment_method, t)}</span>
          </div>
          <div className="summary-row">
            <span className="meta">{t("paymentStatus")}</span>
            <span><PaymentStatusText status={order.payment_status} /></span>
          </div>
          {order.payment_reference && (
            <div className="summary-row">
              <span className="meta">{t("paymentReferenceLabel")}</span>
              <span>{order.payment_reference}</span>
            </div>
          )}
          {order.reservation_expires_at && order.status === "pending_payment" && (
            <div className="summary-row">
              <span className="meta">{t("reservationExpires")}</span>
              <span>{formatOrderDate(order.reservation_expires_at, lang)}</span>
            </div>
          )}
          <p className="note">
            {t("deliveryTo")}: {order.customer_name}, {order.address},{" "}
            {order.township}, {order.city} · {order.phone}
            {order.instructions ? <> · {order.instructions}</> : null}
          </p>

          <h2>{t("items")}</h2>
          <OrderItemsAndTotals order={order} />

          {order.mmqr_payload && (
            <>
              <h2>{t("paymentInstructions")}</h2>
              <MmqrPayment
                order={order}
                displayName={mmqrDisplayName}
                referenceHint={canAddReference ? "below" : "track"}
              />
            </>
          )}

          {canAddReference && (
            <form className="payment-box" onSubmit={onSubmitReference}>
              <strong>{t("addReferenceTitle")}</strong>
              <p className="note">{t("addReferenceSub")}</p>
              <label>{t("paymentReferenceLabel")} *
                <input required value={reference}
                  onChange={(e) => setReference(e.target.value)} />
              </label>
              {refError && <p className="error" role="alert">{refError}</p>}
              {refNotice && <p className="ok">{refNotice}</p>}
              <button type="submit" className="btn btn-small"
                disabled={refBusy || !reference.trim()}>
                {refBusy ? t("submitting") : t("submitReference")}
              </button>
            </form>
          )}
          {!canAddReference && refNotice && <p className="ok">{refNotice}</p>}

          <OrderTimeline order={order} />
        </div>
      )}
    </section>
  );
}
