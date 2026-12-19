"use client";

import { useCallback, useEffect, useState } from "react";
import {
  adjustInventory, fetchInventory, type InventoryGroup, type Variant,
} from "../../../lib/api";

export default function AdminInventoryPage() {
  const [groups, setGroups] = useState<InventoryGroup[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busySku, setBusySku] = useState<string | null>(null);
  // Bulk adjust state
  const [bulkSku, setBulkSku] = useState("");
  const [bulkMode, setBulkMode] = useState<"delta" | "set">("delta");
  const [bulkQty, setBulkQty] = useState("");
  const [bulkReason, setBulkReason] = useState("");

  const load = useCallback(() => {
    fetchInventory().then(setGroups).catch((e: Error) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  // fetchInventory maps the endpoint's on_hand/reserved/available onto
  // quantity_*; fall back to the raw names too so either shape renders.
  const onHand = (v: Variant) =>
    v.quantity_on_hand ?? v.on_hand ?? v.quantity_available ?? v.available ?? 0;
  const reserved = (v: Variant) => v.quantity_reserved ?? v.reserved ?? 0;

  async function adjust(sku: string, mode: "delta" | "set", quantity: number, reason: string) {
    setBusySku(sku);
    setError(null);
    setNotice(null);
    try {
      await adjustInventory({ sku, mode, quantity, reason });
      setNotice(`Adjusted ${sku}.`);
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Adjust failed");
    } finally {
      setBusySku(null);
    }
  }

  const allVariants = (groups ?? []).flatMap((g) =>
    g.variants.map((v) => ({ group: g, variant: v })),
  );

  return (
    <section>
      <h1>Inventory</h1>
      {error && <p className="error">{error}</p>}
      {notice && <p className="ok">{notice}</p>}

      <form
        className="bulk-box"
        onSubmit={(e) => {
          e.preventDefault();
          if (!bulkSku || bulkQty.trim() === "" || !bulkReason.trim()) return;
          void adjust(bulkSku, bulkMode, Number(bulkQty), bulkReason.trim());
        }}
      >
        <h2>Bulk adjust</h2>
        <div className="form-grid">
          <label>Variant (SKU)
            <select value={bulkSku} onChange={(e) => setBulkSku(e.target.value)} required>
              <option value="">Choose…</option>
              {allVariants.map(({ group, variant }) => (
                <option key={variant.sku} value={variant.sku}>
                  {group.name} — {[variant.color, variant.size].filter(Boolean).join(" / ") || "Default"} ({variant.sku}, on hand {onHand(variant)})
                </option>
              ))}
            </select>
          </label>
          <label>Mode
            <select value={bulkMode} onChange={(e) => setBulkMode(e.target.value as "delta" | "set")}>
              <option value="delta">Add / remove (delta)</option>
              <option value="set">Set exact quantity</option>
            </select>
          </label>
          <label>Quantity
            <input type="number" inputMode="numeric" value={bulkQty} required
              min={bulkMode === "set" ? 0 : undefined}
              onChange={(e) => setBulkQty(e.target.value)} />
          </label>
          <label>Reason *
            <input value={bulkReason} required placeholder="e.g. new stock received"
              onChange={(e) => setBulkReason(e.target.value)} />
          </label>
        </div>
        <button type="submit" className="btn btn-small" disabled={busySku !== null}>
          Apply adjustment
        </button>
      </form>

      {groups === null && !error && <p className="empty-inline">…</p>}
      {groups?.length === 0 && <p className="empty-inline">No inventory yet.</p>}
      {groups?.map((g) => {
        const colours = [...new Set(g.variants.map((v) => v.color ?? ""))];
        const sizes = [...new Set(g.variants.map((v) => v.size ?? "One Size"))];
        return (
          <div key={g.public_code} className="inventory-group">
            <h2>{g.name} <span className="meta">{g.public_code}</span></h2>
            <div className="matrix-wrap">
              <table className="matrix">
                <thead>
                  <tr><th>Colour</th>{sizes.map((s) => <th key={s}>{s}</th>)}</tr>
                </thead>
                <tbody>
                  {colours.map((colour) => (
                    <tr key={colour || "default"}>
                      <td>{colour || "Default"}</td>
                      {sizes.map((size) => {
                        const v = g.variants.find(
                          (x) => (x.color ?? "") === colour && (x.size ?? "One Size") === size,
                        );
                        if (!v) return <td key={size}>—</td>;
                        const qty = onHand(v);
                        return (
                          <td key={size}>
                            <div className="stepper stepper-small">
                              <button type="button" disabled={busySku === v.sku || qty <= 0}
                                aria-label={`Remove one ${v.sku}`}
                                onClick={() => void adjust(v.sku, "delta", -1, "manual adjustment")}>−</button>
                              <span className={qty === 0 ? "qty-out" : qty <= 3 ? "qty-low" : ""}>{qty}</span>
                              <button type="button" disabled={busySku === v.sku}
                                aria-label={`Add one ${v.sku}`}
                                onClick={() => void adjust(v.sku, "delta", 1, "manual adjustment")}>+</button>
                            </div>
                            <div className="meta sku">{v.sku}
                              {reserved(v) ? ` · ${reserved(v)} reserved` : ""}
                            </div>
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        );
      })}
    </section>
  );
}
