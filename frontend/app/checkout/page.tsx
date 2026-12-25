"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  MmqrPayment, PaymentInstructions, OrderItemsAndTotals, StatusBadge,
  paymentMethodLabel,
} from "../../components/order-view";
import {
  ApiError, createOrder, fetchShopSettings, formatMmk,
  type OrderDetail, type PaymentMethod, type ShopSettings,
} from "../../lib/api";
import { useCart } from "../../lib/cart";
import { useLang, type DictKey } from "../../lib/i18n";
import { formatOrderDate, previewDeliveryFee } from "../../lib/orders";

type Field = "name" | "phone" | "address" | "city" | "township";

function newIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  return `om-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
}

export default function CheckoutPage() {
  const { t, lang } = useLang();
  const { items, subtotal, clear } = useCart();
  const [settings, setSettings] = useState<ShopSettings | null>(null);
  const [settingsError, setSettingsError] = useState(false);
  const [form, setForm] = useState({
    name: "", phone: "", address: "", city: "", township: "",
    instructions: "", reference: "",
  });
  const [payment, setPayment] = useState<PaymentMethod>("kbzpay");
  const [errors, setErrors] = useState<Partial<Record<Field, DictKey>>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [placed, setPlaced] = useState<OrderDetail | null>(null);
  // One idempotency key per checkout attempt: a retry of the same payload
  // reuses it (so a lost response cannot create a duplicate order); editing
  // the form or cart after a failure is a new attempt with a new key.
  const attempt = useRef<{ signature: string; key: string } | null>(null);

  const loadSettings = useCallback(() => {
    setSettingsError(false);
    fetchShopSettings()
      .then((s) => {
        setSettings(s);
        setPayment((prev) =>
          (prev === "cod" && !s.cod_enabled) ||
          (prev === "mmqr" && !s.mmqr_enabled)
            ? "kbzpay"
            : s.cod_enabled ? "cod" : prev,
        );
      })
      .catch(() => setSettingsError(true));
  }, []);
  useEffect(loadSettings, [loadSettings]);

  const set = (field: keyof typeof form) =>
    (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
      setForm((f) => ({ ...f, [field]: e.target.value }));

  const deliveryFee = settings
    ? previewDeliveryFee(settings, subtotal, form.city, form.township)
    : null;

  function validate(): boolean {
    const next: Partial<Record<Field, DictKey>> = {};
    (["name", "phone", "address", "city", "township"] as Field[]).forEach((f) => {
      if (!form[f].trim()) next[f] = "requiredField";
    });
    if (form.phone.trim() && !/^\+?[0-9][0-9\s-]{6,}$/.test(form.phone.trim())) {
      next.phone = "invalidPhone";
    }
    setErrors(next);
    return Object.keys(next).length === 0;
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (submitting || !settings || items.length === 0) return;
    setSubmitError(null);
    if (!validate()) return;
    const payload = {
      customer_name: form.name.trim(),
      phone: form.phone.trim(),
      address: form.address.trim(),
      city: form.city.trim(),
      township: form.township.trim(),
      instructions: form.instructions.trim() || undefined,
      payment_method: payment,
      payment_reference:
        payment !== "cod" && form.reference.trim()
          ? form.reference.trim()
          : undefined,
      items: items.map((i) => ({ sku: i.sku, quantity: i.qty })),
    };
    const signature = JSON.stringify(payload);
    if (!attempt.current || attempt.current.signature !== signature) {
      attempt.current = { signature, key: newIdempotencyKey() };
    }
    setSubmitting(true);
    try {
      const order = await createOrder({
        ...payload, idempotency_key: attempt.current.key,
      });
      attempt.current = null;
      setPlaced(order);
      clear(); // cart clears only after the order is placed
    } catch (err) {
      // Show the API's own reason (e.g. out of stock); cart stays intact.
      const detail = err instanceof ApiError || err instanceof Error
        ? err.message
        : "";
      setSubmitError(detail ? `${t("orderFailed")} ${detail}` : t("orderFailed"));
    } finally {
      setSubmitting(false);
    }
  }

  if (placed) {
    return (
      <section className="narrow">
        <h1>{t("orderPlaced")}</h1>
        <p className="notice">
          {t("orderCode")}: <strong className="order-code">{placed.order_code}</strong>
          {" "}<StatusBadge status={placed.status} />
          <br />{t("keepOrderCode")}
        </p>
        <h2>{t("paymentInstructions")}</h2>
        {placed.mmqr_payload ? (
          <MmqrPayment
            order={placed}
            displayName={settings?.mmqr_display_name}
            referenceHint="track"
          />
        ) : (
          <PaymentInstructions method={placed.payment_method} settings={settings} />
        )}
        {placed.payment_reference && (
          <div className="summary-row">
            <span className="meta">{t("paymentReferenceLabel")}</span>
            <span>{placed.payment_reference}</span>
          </div>
        )}
        {placed.payment_method !== "cod" && !placed.payment_reference &&
          !placed.mmqr_payload && (
          <p className="note">{t("addReferenceSub")}</p>
        )}
        {placed.reservation_expires_at && (
          <p className="note">
            {t("reservationUntil")}{" "}
            <strong>{formatOrderDate(placed.reservation_expires_at, lang)}</strong>.{" "}
            {t("reservationHoursNote")}
          </p>
        )}
        <h2>{t("orderSummary")}</h2>
        <OrderItemsAndTotals order={placed} />
        <p className="note">
          {t("deliveryTo")}: {placed.customer_name}, {placed.address},{" "}
          {placed.township}, {placed.city} · {placed.phone}
        </p>
        <Link className="btn btn-block" href="/track">{t("trackYourOrder")}</Link>
        <Link className="btn btn-ghost btn-block" href="/shop">{t("continueShopping")}</Link>
      </section>
    );
  }

  const fieldError = (f: Field) =>
    errors[f] ? <span className="field-error">{t(errors[f])}</span> : null;

  return (
    <section className="narrow">
      <h1>{t("checkoutTitle")}</h1>
      {items.length === 0 ? (
        <>
          <p className="empty-inline">{t("cartEmpty")}</p>
          <Link className="btn" href="/shop">{t("shopNow")}</Link>
        </>
      ) : (
        <form onSubmit={onSubmit} noValidate>
          <label>{t("fullName")} *
            <input required autoComplete="name" value={form.name} onChange={set("name")}
              aria-invalid={!!errors.name} />
            {fieldError("name")}
          </label>
          <label>{t("phone")} *
            <input required type="tel" autoComplete="tel" value={form.phone}
              onChange={set("phone")} aria-invalid={!!errors.phone} />
            {fieldError("phone")}
          </label>
          <label>{t("address")} *
            <textarea required rows={2} autoComplete="street-address"
              value={form.address} onChange={set("address")}
              aria-invalid={!!errors.address} />
            {fieldError("address")}
          </label>
          <div className="form-grid">
            <label>{t("city")} *
              <input required autoComplete="address-level2" value={form.city}
                onChange={set("city")} aria-invalid={!!errors.city} />
              {fieldError("city")}
            </label>
            <label>{t("township")} *
              <input required value={form.township} onChange={set("township")}
                aria-invalid={!!errors.township} />
              {fieldError("township")}
            </label>
          </div>
          <label>{t("instructions")}
            <textarea rows={2} value={form.instructions} onChange={set("instructions")} />
          </label>

          <fieldset>
            <legend>{t("paymentMethod")}</legend>
            {!settings && !settingsError && <p className="note">{t("loadingCheckout")}</p>}
            {settingsError && (
              <p className="error">
                {t("settingsLoadError")}{" "}
                <button type="button" className="link-btn" onClick={loadSettings}>
                  {t("retry")}
                </button>
              </p>
            )}
            {settings && (
              <>
                {(["kbzpay", "wavepay",
                  ...(settings.mmqr_enabled ? ["mmqr"] as const : []),
                  ...(settings.cod_enabled ? ["cod"] as const : [])] as PaymentMethod[])
                  .map((m) => (
                    <label key={m} className="radio-row">
                      <input
                        type="radio" name="payment" value={m}
                        checked={payment === m} onChange={() => setPayment(m)}
                      />
                      <span>
                        {paymentMethodLabel(m, t)}
                        {m === "mmqr" && (
                          <span className="radio-sub">{t("mmqrSub")}</span>
                        )}
                      </span>
                    </label>
                  ))}
                <PaymentInstructions method={payment} settings={settings} />
                {payment !== "cod" && (
                  <label>{t("paymentReference")}
                    <input value={form.reference} onChange={set("reference")} />
                    <span className="note">
                      {payment === "mmqr"
                        ? t("mmqrReferenceHint")
                        : t("paymentReferenceHint")}
                    </span>
                  </label>
                )}
              </>
            )}
          </fieldset>

          <h2>{t("orderSummary")}</h2>
          <ul className="summary-list">
            {items.map((i) => (
              <li key={i.sku}>
                <span>{i.name} {[i.color, i.size].filter(Boolean).join(" · ")} × {i.qty}</span>
                <span>{formatMmk(i.price_mmk * i.qty)}</span>
              </li>
            ))}
          </ul>
          <div className="summary-row"><span>{t("subtotal")}</span><span>{formatMmk(subtotal)}</span></div>
          <div className="summary-row">
            <span>{t("deliveryFee")}</span>
            <span>
              {deliveryFee === null
                ? <span className="meta">{t("deliveryFeeHint")}</span>
                : deliveryFee === 0 ? t("deliveryFeeFree") : formatMmk(deliveryFee)}
            </span>
          </div>
          {settings?.free_delivery_threshold_mmk != null && deliveryFee !== 0 && (
            <p className="note">
              {t("freeDeliveryOver")} {formatMmk(settings.free_delivery_threshold_mmk)}{" "}
              {t("freeDeliveryOrMore")}
            </p>
          )}
          <div className="summary-row summary-total">
            <span>{t("total")}</span>
            <strong>{formatMmk(subtotal + (deliveryFee ?? 0))}</strong>
          </div>

          {submitError && <p className="error" role="alert">{submitError}</p>}
          <button type="submit" className="btn btn-block"
            disabled={submitting || !settings}>
            {submitting ? t("placingOrder") : t("placeOrder")}
          </button>
        </form>
      )}
    </section>
  );
}
