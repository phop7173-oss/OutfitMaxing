"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  fetchAdminProducts, firstImage, formatMmk, minPrice,
  type Completeness, type Product,
} from "../../../lib/api";

/** Fallback completeness if the API omits it (server value wins when sent). */
export function completenessOf(p: Product): Completeness {
  if (p.completeness) return p.completeness;
  const has_price = p.variants.some((v) => v.price_mmk !== null);
  const has_quantity = p.variants.some(
    (v) => (v.quantity_available ?? v.quantity_on_hand ?? 0) > 0,
  );
  const has_image = p.images.some((i) => i.url);
  const has_product_id = Boolean(p.public_code);
  const missing: string[] = [];
  if (!has_product_id) missing.push("product_id");
  if (!has_price) missing.push("price");
  if (!has_quantity) missing.push("quantity");
  if (!has_image) missing.push("image");
  return {
    has_product_id, has_price, has_quantity, has_image,
    visible: has_product_id && has_price && has_quantity, missing,
  };
}

/** Admin-only price notes from seed attributes (never in public responses). */
function PriceNotes({ p }: { p: Product }) {
  const provisional = p.attributes?.provisional_price;
  const priceStatus = p.attributes?.price_status;
  if (!provisional && !priceStatus) return null;
  const landed = provisional?.landed_basis_mmk;
  const title = provisional
    ? [
        landed !== undefined ? `Landed basis: ${formatMmk(landed)}` : null,
        provisional.margin_percent !== undefined
          ? `${provisional.margin_percent}% margin`
          : null,
        provisional.basis,
        provisional.note,
      ]
        .filter(Boolean)
        .join(" · ")
    : undefined;
  return (
    <>
      {provisional && (
        <span className="badge badge-hidden" title={title}>
          Provisional price
          {landed !== undefined ? ` · landed ${formatMmk(landed)}` : ""}
        </span>
      )}
      {priceStatus && (
        <div className="meta" style={{ flexBasis: "100%" }} title={priceStatus.note}>
          Unpriced{priceStatus.missing_fact ? ` — ${priceStatus.missing_fact}` : ""}
        </div>
      )}
    </>
  );
}

function Check({ ok, label }: { ok: boolean; label: string }) {
  return <span className={`check${ok ? " check-ok" : " check-missing"}`}>{ok ? "✓" : "✗"} {label}</span>;
}

export default function AdminProductsPage() {
  const [products, setProducts] = useState<Product[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchAdminProducts().then(setProducts).catch((e: Error) => setError(e.message));
  }, []);

  return (
    <section>
      <div className="admin-head">
        <h1>Products</h1>
        <Link className="btn btn-small" href="/admin/products/new">Add product</Link>
      </div>
      {error && <p className="error">Could not load products: {error}</p>}
      {products === null && !error && <p className="empty-inline">…</p>}
      {products?.length === 0 && <p className="empty-inline">No products yet. Add the first one.</p>}
      <ul className="admin-list">
        {products?.map((p) => {
          const c = completenessOf(p);
          const img = firstImage(p);
          return (
            <li key={p.public_code} className="admin-row">
              <div className="cart-thumb">
                {img ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={img} alt={p.name} />
                ) : (
                  <span>{p.public_code}</span>
                )}
              </div>
              <div className="admin-row-info">
                <strong>{p.name}</strong>
                <div className="meta">
                  {p.public_code} · {p.category_name} · {p.status} · {formatMmk(minPrice(p))}
                </div>
                <div className="check-row">
                  <Check ok={c.has_product_id} label="ID" />
                  <Check ok={c.has_price} label="Price" />
                  <Check ok={c.has_quantity} label="Quantity" />
                  <Check ok={c.has_image} label="Photo" />
                  <span className={`badge${c.visible ? " badge-visible" : " badge-hidden"}`}>
                    {c.visible ? "Visible" : "Hidden"}
                  </span>
                  <PriceNotes p={p} />
                </div>
                {c.missing.length > 0 && (
                  <div className="meta">Missing: {c.missing.join(", ")}</div>
                )}
              </div>
              <Link className="btn btn-ghost btn-small"
                href={`/admin/products/${encodeURIComponent(p.public_code)}/edit`}>
                Edit
              </Link>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
