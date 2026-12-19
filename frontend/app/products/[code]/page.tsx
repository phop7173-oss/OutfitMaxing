"use client";

import Link from "next/link";
import { use, useEffect, useMemo, useState } from "react";
import { availabilityKey } from "../../../components/product-card";
import { fetchProduct, formatMmk, type Product } from "../../../lib/api";
import { useCart } from "../../../lib/cart";
import { useLang } from "../../../lib/i18n";

export default function ProductPage({ params }: { params: Promise<{ code: string }> }) {
  const { code } = use(params);
  const { t } = useLang();
  const { add } = useCart();
  const [product, setProduct] = useState<Product | null>(null);
  const [failed, setFailed] = useState(false);
  const [color, setColor] = useState<string | null>(null);
  const [size, setSize] = useState<string | null>(null);
  const [qty, setQty] = useState(1);
  const [message, setMessage] = useState<string | null>(null);
  const [imageIdx, setImageIdx] = useState(0);

  useEffect(() => {
    fetchProduct(code)
      .then((p) => {
        setProduct(p);
        const colors = [...new Set(p.variants.map((v) => v.color).filter(Boolean))] as string[];
        setColor(colors[0] ?? null);
      })
      .catch(() => setFailed(true));
  }, [code]);

  const colors = useMemo(
    () => (product ? [...new Set(product.variants.map((v) => v.color).filter(Boolean))] as string[] : []),
    [product],
  );
  const sizes = useMemo(() => {
    if (!product) return [];
    const pool = color ? product.variants.filter((v) => v.color === color) : product.variants;
    return [...new Set(pool.map((v) => v.size).filter(Boolean))] as string[];
  }, [product, color]);

  const variant = useMemo(() => {
    if (!product) return null;
    return (
      product.variants.find(
        (v) => (color === null || v.color === color) && (sizes.length === 0 || v.size === size),
      ) ?? null
    );
  }, [product, color, size, sizes.length]);

  // Gallery: images matching the selected colour (by variant_sku of that
  // colour's variants, or an explicit image colour) first, then the rest.
  const gallery = useMemo(() => {
    if (!product) return [];
    const imgs = [...product.images]
      .filter((i) => i.url)
      .sort((a, b) => (a.sort_order ?? 0) - (b.sort_order ?? 0));
    if (!color) return imgs;
    const skus = new Set(product.variants.filter((v) => v.color === color).map((v) => v.sku));
    const match = imgs.filter((i) => (i.variant_sku && skus.has(i.variant_sku)) || i.color === color);
    return match.length ? [...match, ...imgs.filter((i) => !match.includes(i))] : imgs;
  }, [product, color]);

  if (failed) {
    return (
      <div className="empty">
        <p>{t("productNotFound")}</p>
        <Link className="btn btn-ghost" href="/shop">{t("backToShop")}</Link>
      </div>
    );
  }
  if (!product) return <p className="empty">…</p>;

  const availKey = availabilityKey(variant?.availability);
  const canBuy = Boolean(
    variant && variant.price_mmk !== null &&
    variant.availability !== "out_of_stock" &&
    (sizes.length === 0 || size),
  );
  const current = gallery[Math.min(imageIdx, Math.max(0, gallery.length - 1))];

  return (
    <section className="detail">
      <div className="gallery">
        <div className="gallery-main">
          {current?.url ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={current.url} alt={current.alt_text ?? product.name} />
          ) : (
            <span>{product.public_code}</span>
          )}
        </div>
        {gallery.length > 1 && (
          <div className="gallery-thumbs">
            {gallery.map((img, i) => (
              <button key={`${img.url}-${i}`} type="button" onClick={() => setImageIdx(i)}
                aria-pressed={i === imageIdx} className="gallery-thumb">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={img.url ?? ""} alt={img.alt_text ?? product.name} />
              </button>
            ))}
          </div>
        )}
      </div>
      <div className="detail-info">
        <div className="meta">{product.category_name} · {product.public_code}</div>
        <h1>{product.name}</h1>
        {product.brand && <div className="meta">{product.brand}</div>}
        <div className="detail-price">{formatMmk(variant?.price_mmk ?? null)}</div>
        {availKey && <div className={`avail avail-${availKey}`}>{t(availKey)}</div>}

        {colors.length > 0 && (
          <div className="option-group">
            <span className="option-label">{t("colour")}: {color}</span>
            <div className="option-row">
              {colors.map((c) => (
                <button key={c} type="button" className={`option${c === color ? " option-active" : ""}`}
                  onClick={() => { setColor(c); setSize(null); setImageIdx(0); setMessage(null); }}>
                  {c}
                </button>
              ))}
            </div>
            <p className="note">{t("colourNote")}</p>
          </div>
        )}

        {sizes.length > 0 && (
          <div className="option-group">
            <span className="option-label">{t("size")}{size ? `: ${size}` : ""}</span>
            <div className="option-row">
              {sizes.map((s) => {
                const v = product.variants.find(
                  (x) => x.size === s && (color === null || x.color === color),
                );
                const out = v?.availability === "out_of_stock";
                return (
                  <button key={s} type="button" disabled={out}
                    className={`option${s === size ? " option-active" : ""}`}
                    onClick={() => { setSize(s); setMessage(null); }}>
                    {s}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        <div className="option-group">
          <span className="option-label">{t("quantity")}</span>
          <div className="stepper">
            <button type="button" onClick={() => setQty(Math.max(1, qty - 1))} aria-label="-">−</button>
            <span>{qty}</span>
            <button type="button" onClick={() => setQty(Math.min(99, qty + 1))} aria-label="+">+</button>
          </div>
        </div>

        <button
          type="button" className="btn btn-block" disabled={!canBuy}
          onClick={() => {
            if (!variant || variant.price_mmk === null) return;
            if (sizes.length > 0 && !size) { setMessage(t("selectSize")); return; }
            add({
              sku: variant.sku, code: product.public_code, name: product.name,
              size: variant.size, color: variant.color,
              price_mmk: variant.price_mmk, image: gallery[0]?.url ?? null,
            }, qty);
            setMessage(t("added"));
          }}
        >
          {t("addToCart")}
        </button>
        {sizes.length > 0 && !size && <p className="note">{t("selectSize")}</p>}
        {message && <p className="ok">{message} · <Link href="/cart">{t("cart")}</Link></p>}
        {product.description && <p className="description">{product.description}</p>}
      </div>
    </section>
  );
}
