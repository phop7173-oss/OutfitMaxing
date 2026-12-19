"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  PaymentStatusText, StatusBadge, paymentMethodLabel,
} from "../../../components/order-view";
import {
  fetchAdminOrders, formatMmk, type AdminOrderSummary,
} from "../../../lib/api";
import { useLang } from "../../../lib/i18n";
import { ORDER_STATUSES, formatOrderDate, statusLabelKey } from "../../../lib/orders";

export default function AdminOrdersPage() {
  const { t, lang } = useLang();
  const [orders, setOrders] = useState<AdminOrderSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const [query, setQuery] = useState("");
  const [appliedQuery, setAppliedQuery] = useState("");

  const load = useCallback(() => {
    setError(null);
    fetchAdminOrders(status || undefined, appliedQuery || undefined)
      .then(setOrders)
      .catch((e: Error) => {
        setOrders(null);
        setError(`${t("adminOrdersLoadError")} ${e.message}`);
      });
  }, [status, appliedQuery, t]);
  useEffect(load, [load]);

  return (
    <section>
      <h1>{t("orders")}</h1>
      <form
        className="toolbar toolbar-wrap"
        onSubmit={(e) => { e.preventDefault(); setAppliedQuery(query.trim()); }}
      >
        <select
          value={status} onChange={(e) => setStatus(e.target.value)}
          aria-label={t("orderStatus")}
        >
          <option value="">{t("allStatuses")}</option>
          {ORDER_STATUSES.map((s) => {
            const key = statusLabelKey(s);
            return <option key={s} value={s}>{key ? t(key) : s}</option>;
          })}
        </select>
        <input
          value={query} onChange={(e) => setQuery(e.target.value)}
          placeholder={t("searchOrdersPlaceholder")} aria-label={t("search")}
        />
        <button type="submit" className="btn btn-small">{t("search")}</button>
      </form>

      {error && (
        <p className="error" role="alert">
          {error}{" "}
          <button type="button" className="link-btn" onClick={load}>{t("retry")}</button>
        </p>
      )}
      {orders === null && !error && <p className="empty-inline">{t("loading")}</p>}
      {orders?.length === 0 && <p className="empty-inline">{t("noOrders")}</p>}

      <ul className="admin-list">
        {orders?.map((o) => (
          <li key={o.order_code} className="admin-row">
            <div className="admin-row-info">
              <Link href={`/admin/orders/${encodeURIComponent(o.order_code)}`}>
                <strong>{o.order_code}</strong>
              </Link>{" "}
              <StatusBadge status={o.status} />
              <div className="meta">
                {[o.customer_name, o.phone,
                  [o.township, o.city].filter(Boolean).join(", ") || null]
                  .filter(Boolean).join(" · ")}
              </div>
              <div className="meta">
                {o.payment_method && <>{paymentMethodLabel(o.payment_method, t)} · </>}
                {o.payment_status && <><PaymentStatusText status={o.payment_status} /> · </>}
                {o.created_at && formatOrderDate(o.created_at, lang)}
              </div>
            </div>
            <strong>{formatMmk(o.total_mmk)}</strong>
          </li>
        ))}
      </ul>
    </section>
  );
}
