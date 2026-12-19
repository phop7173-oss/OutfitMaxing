import { fetchProducts, formatMmk } from "../lib/api";

export default async function HomePage() {
  const page = await fetchProducts();
  return (
    <>
      <section className="hero">
        <h1>WEAR YOUR STYLE</h1>
        <p>
          OutfitMaxing — a premium single-seller fashion shop for Myanmar.
          Prices in MMK, payment by KBZPay, WavePay or Cash on Delivery.
        </p>
      </section>
      {page.items.length === 0 ? (
        <p className="empty">
          Products are coming soon. (If you are developing locally, start the
          API and publish a priced, in-stock product to see it here.)
        </p>
      ) : (
        <section className="grid">
          {page.items.map((product) => {
            const priced = product.variants.find((v) => v.price_mmk !== null);
            const image = product.images.find((i) => i.url);
            return (
              <article className="card" key={product.public_code}>
                <div className="thumb">
                  {image?.url ? (
                    // Original source photos only; plain img until the R2
                    // image pipeline and next/image domains are configured.
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={image.url} alt={image.alt_text ?? product.name} />
                  ) : (
                    <span>{product.public_code}</span>
                  )}
                </div>
                <h3>{product.name}</h3>
                <div className="meta">
                  {product.category_name} · {formatMmk(priced?.price_mmk ?? null)}
                </div>
              </article>
            );
          })}
        </section>
      )}
    </>
  );
}
