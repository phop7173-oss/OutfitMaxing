export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export interface CatalogVariant {
  sku: string;
  size: string | null;
  color: string | null;
  price_mmk: number | null;
  compare_at_price_mmk: number | null;
  availability: string | null;
}

export interface CatalogProduct {
  public_code: string;
  name: string;
  description: string | null;
  brand: string | null;
  category_slug: string;
  category_name: string;
  variants: CatalogVariant[];
  images: { url: string | null; alt_text: string | null }[];
}

export interface ProductPage {
  items: CatalogProduct[];
  total: number;
  limit: number;
  offset: number;
}

/** Public catalog. Returns an empty page when the API is unreachable so the
 *  storefront shell still renders during development. */
export async function fetchProducts(): Promise<ProductPage> {
  try {
    const res = await fetch(`${API_BASE_URL}/catalog/products?limit=24`, {
      cache: "no-store",
    });
    if (!res.ok) throw new Error(`catalog ${res.status}`);
    return (await res.json()) as ProductPage;
  } catch {
    return { items: [], total: 0, limit: 24, offset: 0 };
  }
}

export function formatMmk(value: number | null): string {
  if (value === null) return "Price to be announced";
  return `${value.toLocaleString("en-US")} MMK`;
}
