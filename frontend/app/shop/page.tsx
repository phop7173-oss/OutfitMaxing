"use client";

import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { ProductCard } from "../../components/product-card";
import {
  fetchCategories, fetchProducts, minPrice,
  type Category, type Product,
} from "../../lib/api";
import { useLang } from "../../lib/i18n";

type Sort = "featured" | "price-asc" | "price-desc" | "name";

function ShopInner() {
  const { t } = useLang();
  const params = useSearchParams();
  const [products, setProducts] = useState<Product[] | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [error, setError] = useState(false);
  const [category, setCategory] = useState(params.get("category") ?? "");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<Sort>("featured");

  const load = useCallback(() => {
    setError(false);
    setProducts(null);
    fetchCategories().then(setCategories).catch(() => setCategories([]));
    fetchProducts().then(setProducts).catch(() => setError(true));
  }, []);
  useEffect(load, [load]);

  const visible = useMemo(() => {
    if (!products) return [];
    const q = query.trim().toLowerCase();
    const filtered = products.filter((p) =>
      (!category || p.category_slug === category) &&
      (!q || `${p.name} ${p.category_name} ${p.brand ?? ""}`.toLowerCase().includes(q)),
    );
    const sorted = [...filtered];
    if (sort === "price-asc") sorted.sort((a, b) => (minPrice(a) ?? Infinity) - (minPrice(b) ?? Infinity));
    if (sort === "price-desc") sorted.sort((a, b) => (minPrice(b) ?? -1) - (minPrice(a) ?? -1));
    if (sort === "name") sorted.sort((a, b) => a.name.localeCompare(b.name));
    return sorted;
  }, [products, category, query, sort]);

  return (
    <>
      <section className="page-head">
        <h1>{t("shop")}</h1>
        <div className="toolbar">
          <input
            type="search" value={query} placeholder={t("searchPlaceholder")}
            onChange={(e) => setQuery(e.target.value)} aria-label={t("search")}
          />
          <select value={sort} onChange={(e) => setSort(e.target.value as Sort)} aria-label="Sort">
            <option value="featured">{t("sortFeatured")}</option>
            <option value="price-asc">{t("sortPriceAsc")}</option>
            <option value="price-desc">{t("sortPriceDesc")}</option>
            <option value="name">{t("sortName")}</option>
          </select>
        </div>
        <div className="chips chips-inline">
          <button type="button" className={`chip${!category ? " chip-active" : ""}`} onClick={() => setCategory("")}>
            {t("all")}
          </button>
          {[...categories].sort((a, b) => a.sort_order - b.sort_order).map((c) => (
            <button
              key={c.slug} type="button"
              className={`chip${category === c.slug ? " chip-active" : ""}`}
              onClick={() => setCategory(c.slug)}
            >
              {c.name}
            </button>
          ))}
        </div>
      </section>
      {error ? (
        <div className="empty">
          <p>{t("loadError")}</p>
          <button type="button" className="btn btn-ghost" onClick={load}>{t("retry")}</button>
        </div>
      ) : products === null ? (
        <p className="empty">…</p>
      ) : products.length === 0 ? (
        <div className="empty"><h2>{t("comingSoon")}</h2><p>{t("comingSoonSub")}</p></div>
      ) : visible.length === 0 ? (
        <p className="empty">{t("noResults")}</p>
      ) : (
        <section className="grid">
          {visible.map((p) => <ProductCard key={p.public_code} product={p} />)}
        </section>
      )}
    </>
  );
}

export default function ShopPage() {
  return (
    <Suspense fallback={<p className="empty">…</p>}>
      <ShopInner />
    </Suspense>
  );
}
