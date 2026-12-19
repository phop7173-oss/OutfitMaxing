"use client";

import Link from "next/link";
import { use, useCallback, useEffect, useState } from "react";
import {
  OrderItemsAndTotals, OrderTimeline, PaymentStatusText, StatusBadge,
  paymentMethodLabel,
} from "../../../../components/order-view";
import {
  fetchAdminOrder, fetchMe, transitionAdminOrder, verifyAdminOrderPayment,
  type OrderDetail, type OrderStatus,
} from "../../../../lib/api";
import { useLang } from "../../../../lib/i18n";
import {
  ORDER_TRANSITIONS, formatOrderDate, statusLabelKey,
} from "../../../../lib/orders";

const CONFIRM_ACTIONS: OrderStatus[] = ["cancelled", "refund_pending", "refunded"];

export default function AdminOrderDetailPage({
  params,
}: {
  params: Promise<{ code: string }>;
}) {
  const { code } = use(params);
  const { t, lang } = useLang();
  const [order, setOrder] = useState<OrderDetail | null>(null);
  const [role, setRole] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [restock, setRestock] = useState(true);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    fetchAdminOrder(code)
      .then(setOrder)
      .catch((e: Error) => setError(`${t("adminOrderLoadError")} ${e.message}`));
  }, [code, t]);
  useEffect(load, [load]);
  useEffect(() => {
    fetchMe().then((u) => setRole(u.role.toLowerCase())).catch(() => setRole(null));
  }, []);

  /** Apply an action response; refetch if it is not a full order detail. */
  async function applyResult(result: OrderDetail, message: string) {
    if (result && typeof result === "object" && "order_code" in result) {
      setOrder(result);
    } else {
      load();
    }
    setNotice(message);
    setNote("");
  }

  async function run(action: () => Promise<OrderDetail>, message: string) {
    if (busy) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await applyResult(await action(), message);
    } catch (e) {
      setError(`${t("actionFailed")}: ${e instanceof Error ? e.message : ""}`);
    } finally {
      setBusy(false);
    }
  }

  function transition(to: OrderStatus) {
    if (!order) return;
    if (to === "cancelled" && !window.confirm(t("confirmCancel"))) return;
    if (to === "refund_pending" && !window.confirm(t("confirmRefundPending"))) return;
    if (to === "refunded" && !window.confirm(t("confirmRefunded"))) return;
    void run(
      () => transitionAdminOrder(order.order_code, {
        to_status: to,
        note: note.trim() || undefined,
        // Restock only makes sense when items come back / are released.
        restock: to === "cancelled" || to === "refunded" ? restock : undefined,
      }),
      t("statusUpdated"),
    );
  }

  function verify(approve: boolean) {
    if (!order) return;
    if (!window.confirm(approve ? t("confirmApprovePayment") : t("confirmRejectPayment"))) {
      return;
    }
    void run(
      () => verifyAdminOrderPayment(order.order_code, {
        approve, note: note.trim() || undefined,
      }),
      approve ? t("paymentApproved") : t("paymentRejected"),
    );
  }

  if (!order) {
    return (
      <section>
        <p><Link className="link-btn" href="/admin/orders">← {t("backToOrders")}</Link></p>
        {error
          ? <p className="error" role="alert">{error}</p>
          : <p className="empty-inline">{t("loading")}</p>}
      </section>
    );
  }

  const transitions = ORDER_TRANSITIONS[order.status] ?? [];
  const plainTransitions = transitions.filter((s) => !CONFIRM_ACTIONS.includes(s));
  const confirmTransitions = transitions.filter((s) => CONFIRM_ACTIONS.includes(s));
  const isWarehouse = role === "warehouse";
  const showVerify =
    order.payment_method !== "cod" &&
    (order.status === "payment_review" ||
      (!!order.payment_reference &&
        !["paid", "refunded"].includes(order.payment_status)));

  const statusLabel = (s: OrderStatus) => {
    const key = statusLabelKey(s);
    return key ? t(key) : s;
  };

  return (
    <section>
      <p><Link className="link-btn" href="/admin/orders">← {t("backToOrders")}</Link></p>
      <div className="order-head">
        <h1 className="order-code">{order.order_code}</h1>
        <StatusBadge status={order.status} />
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="ok">{notice}</p>}

      <div className="summary-row">
        <span className="meta">{t("customer")}</span>
        <span>{order.customer_name} · {order.phone}</span>
      </div>
      <div className="summary-row">
        <span className="meta">{t("deliveryTo")}</span>
        <span>{order.address}, {order.township}, {order.city}</span>
      </div>
      {order.instructions && (
        <div className="summary-row">
          <span className="meta">{t("instructions")}</span>
          <span>{order.instructions}</span>
        </div>
      )}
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
      <div className="summary-row">
        <span className="meta">{t("paymentReferenceLabel")}</span>
        <span>{order.payment_reference ?? t("noReferenceYet")}</span>
      </div>
      {order.reservation_expires_at && (
        <div className="summary-row">
          <span className="meta">{t("reservationExpires")}</span>
          <span>{formatOrderDate(order.reservation_expires_at, lang)}</span>
        </div>
      )}

      <h2>{t("items")}</h2>
      <OrderItemsAndTotals order={order} />

      <div className="bulk-box">
        <h2>{t("updateStatus")}</h2>
        <label>{t("noteOptional")}
          <input value={note} onChange={(e) => setNote(e.target.value)} />
        </label>
        {confirmTransitions.length > 0 && (
          <label className="check-label">
            <input type="checkbox" checked={restock}
              onChange={(e) => setRestock(e.target.checked)} />
            {t("restockItems")}
          </label>
        )}
        <div className="action-row">
          {plainTransitions.map((s) => (
            <button key={s} type="button" className="btn btn-small"
              disabled={busy} onClick={() => transition(s)}>
              {t("moveTo")} {statusLabel(s)}
            </button>
          ))}
          {confirmTransitions.map((s) => (
            <button key={s} type="button" className="btn btn-ghost btn-small btn-danger"
              disabled={busy} onClick={() => transition(s)}>
              {s === "cancelled"
                ? t("cancelOrder")
                : s === "refund_pending" ? t("markRefundPending") : t("markRefunded")}
            </button>
          ))}
          {transitions.length === 0 && (
            <span className="meta">{statusLabel(order.status)}</span>
          )}
        </div>
      </div>

      {showVerify && (
        <div className="bulk-box">
          <h2>{t("paymentVerification")}</h2>
          {!order.payment_reference && <p className="note">{t("noReferenceYet")}</p>}
          {isWarehouse && <p className="note">{t("warehouseNoVerify")}</p>}
          <div className="action-row">
            <button type="button" className="btn btn-small"
              disabled={busy || isWarehouse} onClick={() => verify(true)}>
              {t("approvePayment")}
            </button>
            <button type="button" className="btn btn-ghost btn-small btn-danger"
              disabled={busy || isWarehouse} onClick={() => verify(false)}>
              {t("rejectPayment")}
            </button>
          </div>
        </div>
      )}

      <OrderTimeline order={order} />
    </section>
  );
}
