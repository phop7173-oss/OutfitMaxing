"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ProductCard } from "../components/product-card";
import {
  fetchCategories, fetchProducts, type Category, type Product,
} from "../lib/api";
import { useLang } from "../lib/i18n";

export default function HomePage() {
  const { t } = useLang();
  const [products, setProducts] = useState<Product[] | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [error, setError] = useState(false);

  const load = useCallback(() => {
    setError(false);
    setProducts(null);
    fetchCategories().then(setCategories).catch(() => setCategories([]));
    fetchProducts().then(setProducts).catch(() => setError(true));
  }, []);
  useEffect(load, [load]);

  return (
    <>
      <section className="hero">
        <h1>{t("tagline")}</h1>
        <p>{t("heroSub")}</p>
        <Link className="btn" href="/shop">{t("shopNow")}</Link>
      </section>
      {categories.length > 0 && (
        <section className="chips" id="categories" aria-label={t("categories")}>
          <Link className="chip" href="/shop">{t("all")}</Link>
          {[...categories]
            .sort((a, b) => a.sort_order - b.sort_order)
            .map((c) => (
              <Link key={c.slug} className="chip" href={`/shop?category=${encodeURIComponent(c.slug)}`}>
                {c.name}
              </Link>
            ))}
        </section>
      )}
      {error ? (
        <div className="empty">
          <p>{t("loadError")}</p>
          <button type="button" className="btn btn-ghost" onClick={load}>{t("retry")}</button>
        </div>
      ) : products === null ? (
        <p className="empty">…</p>
      ) : products.length === 0 ? (
        <div className="empty">
          <h2>{t("comingSoon")}</h2>
          <p>{t("comingSoonSub")}</p>
        </div>
      ) : (
        <section className="grid">
          {products.map((p) => <ProductCard key={p.public_code} product={p} />)}
        </section>
      )}
    </>
  );
}
