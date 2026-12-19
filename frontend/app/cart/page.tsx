"use client";

import Link from "next/link";
import { formatMmk } from "../../lib/api";
import { useCart } from "../../lib/cart";
import { useLang } from "../../lib/i18n";

export default function CartPage() {
  const { t } = useLang();
  const { items, subtotal, setQty, remove } = useCart();
  return (
    <section className="narrow">
      <h1>{t("cart")}</h1>
      {items.length === 0 ? (
        <>
          <p className="empty-inline">{t("cartEmpty")}</p>
          <Link className="btn" href="/shop">{t("shopNow")}</Link>
        </>
      ) : (
        <>
          <ul className="cart-list">
            {items.map((i) => (
              <li key={i.sku} className="cart-row">
                <div className="cart-thumb">
                  {i.image ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={i.image} alt={i.name} />
                  ) : (
                    <span>{i.code}</span>
                  )}
                </div>
                <div className="cart-info">
                  <Link href={`/products/${encodeURIComponent(i.code)}`}>{i.name}</Link>
                  <div className="meta">
                    {[i.color, i.size].filter(Boolean).join(" · ")} · {i.sku}
                  </div>
                  <div className="price">{formatMmk(i.price_mmk * i.qty)}</div>
                </div>
                <div className="cart-controls">
                  <div className="stepper">
                    <button type="button" onClick={() => setQty(i.sku, i.qty - 1)} aria-label="-">−</button>
                    <span>{i.qty}</span>
                    <button type="button" onClick={() => setQty(i.sku, i.qty + 1)} aria-label="+">+</button>
                  </div>
                  <button type="button" className="link-btn" onClick={() => remove(i.sku)}>
                    {t("remove")}
                  </button>
                </div>
              </li>
            ))}
          </ul>
          <div className="summary-row"><span>{t("subtotal")}</span><strong>{formatMmk(subtotal)}</strong></div>
          <Link className="btn btn-block" href="/checkout">{t("checkout")}</Link>
        </>
      )}
    </section>
  );
}
