"use client";

import Link from "next/link";
import { useState } from "react";
import { formatMmk } from "../../lib/api";
import { useCart } from "../../lib/cart";
import { useLang } from "../../lib/i18n";

/** Checkout UI only. Orders are NOT placed in this increment: the submit
 *  button is disabled and no success state exists. Wiring to the orders API
 *  (with manual KBZPay/WavePay verification) is the next step. */
export default function CheckoutPage() {
  const { t } = useLang();
  const { items, subtotal } = useCart();
  const [payment, setPayment] = useState<"KBZPay" | "WavePay" | "COD">("COD");

  return (
    <section className="narrow">
      <h1>{t("checkoutTitle")}</h1>
      <p className="notice">{t("orderingSoon")}</p>
      {items.length === 0 ? (
        <>
          <p className="empty-inline">{t("cartEmpty")}</p>
          <Link className="btn" href="/shop">{t("shopNow")}</Link>
        </>
      ) : (
        <form onSubmit={(e) => e.preventDefault()}>
          <label>{t("fullName")}<input required autoComplete="name" /></label>
          <label>{t("phone")}<input required type="tel" autoComplete="tel" /></label>
          <label>{t("address")}<textarea required rows={2} autoComplete="street-address" /></label>
          <label>{t("city")}<input required /></label>
          <label>{t("instructions")}<textarea rows={2} /></label>

          <fieldset>
            <legend>{t("paymentMethod")}</legend>
            {(["KBZPay", "WavePay", "COD"] as const).map((m) => (
              <label key={m} className="radio-row">
                <input
                  type="radio" name="payment" value={m}
                  checked={payment === m} onChange={() => setPayment(m)}
                />
                {m === "COD" ? t("cod") : m}
              </label>
            ))}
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
            <span>{t("deliveryFee")}</span><span className="meta">{t("confirmedAtOrder")}</span>
          </div>
          <div className="summary-row summary-total">
            <span>{t("total")}</span><strong>{formatMmk(subtotal)}</strong>
          </div>

          <button type="submit" className="btn btn-block" disabled>
            {t("placeOrder")}
          </button>
          <p className="note">{t("orderingSoon")}</p>
        </form>
      )}
    </section>
  );
}
