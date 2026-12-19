"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { fetchDashboard, type Dashboard } from "../../lib/api";

export default function AdminDashboardPage() {
  const [data, setData] = useState<Dashboard | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchDashboard().then(setData).catch((e: Error) => setError(e.message));
  }, []);

  const cards: { label: string; value: number | undefined; href?: string }[] = [
    { label: "Products total", value: data?.products_total, href: "/admin/products" },
    { label: "Visible in shop", value: data?.products_visible, href: "/admin/products" },
    { label: "Incomplete (hidden)", value: data?.products_incomplete, href: "/admin/products" },
    { label: "Variants total", value: data?.variants_total, href: "/admin/inventory" },
    { label: "Low stock variants", value: data?.low_stock_variants, href: "/admin/inventory" },
    { label: "Out of stock variants", value: data?.out_of_stock_variants, href: "/admin/inventory" },
  ];

  return (
    <section>
      <h1>Dashboard</h1>
      {error && <p className="error">Could not load dashboard: {error}</p>}
      <div className="stat-grid">
        {cards.map((c) => (
          <Link key={c.label} href={c.href ?? "/admin"} className="stat-card">
            <span className="stat-value">{c.value ?? "…"}</span>
            <span className="stat-label">{c.label}</span>
          </Link>
        ))}
      </div>
      <p>
        <Link className="btn" href="/admin/products/new">Add product</Link>{" "}
        <Link className="btn btn-ghost" href="/admin/inventory">Inventory</Link>
      </p>
      <p className="note">
        A product appears in the shop only when it has a Product ID, a price and
        quantity in stock (enforced by the server).
      </p>
    </section>
  );
}
