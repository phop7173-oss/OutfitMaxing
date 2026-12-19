"use client";

import Link from "next/link";
import { firstImage, formatMmk, minPrice, type Product } from "../lib/api";
import { useLang, type DictKey } from "../lib/i18n";

export function availabilityKey(a: string | null | undefined): DictKey | null {
  if (a === "in_stock" || a === "low_stock" || a === "out_of_stock" || a === "preorder") return a;
  return null;
}

export function ProductCard({ product }: { product: Product }) {
  const { t } = useLang();
  const image = firstImage(product);
  const price = minPrice(product);
  const avail = product.variants.find((v) => v.availability)?.availability;
  const key = availabilityKey(avail);
  return (
    <Link className="card" href={`/products/${encodeURIComponent(product.public_code)}`}>
      <div className="thumb">
        {image ? (
          // Original source photos only; plain img until R2 + next/image domains.
          // eslint-disable-next-line @next/next/no-img-element
          <img src={image} alt={product.name} loading="lazy" />
        ) : (
          <span>{product.public_code}</span>
        )}
      </div>
      <h3>{product.name}</h3>
      <div className="meta">{product.category_name}</div>
      <div className="price">{formatMmk(price)}</div>
      {key && <div className={`avail avail-${key}`}>{t(key)}</div>}
    </Link>
  );
}
