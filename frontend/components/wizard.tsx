"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import {
  createAdminProduct, fetchAdminProduct, formatMmk, updateAdminProduct,
  type Product, type WizardPayload,
} from "../lib/api";

interface Colour { name: string; swatch: string; photoUrl: string }
interface Draft {
  name: string; categorySlug: string; categoryName: string;
  description: string; brand: string; price: string;
  status: string; fulfilment: string;
  colours: Colour[]; sizes: string[];
  quantities: Record<string, number>;
  skus: Record<string, string>;
  attributes: Record<string, unknown>;
}

const emptyDraft: Draft = {
  name: "", categorySlug: "", categoryName: "", description: "", brand: "",
  price: "", status: "ACTIVE", fulfilment: "STOCK",
  colours: [{ name: "", swatch: "#111111", photoUrl: "" }],
  sizes: [], quantities: {}, skus: {}, attributes: {},
};

const PRESETS: Record<string, string[]> = {
  Clothing: ["XS", "S", "M", "L", "XL", "XXL"],
  Shoes: ["36", "37", "38", "39", "40", "41", "42", "43", "44", "45"],
  "One size": ["One Size"],
};

const key = (colour: string, size: string) => `${colour}|${size}`;
const slugify = (s: string) =>
  s.toLowerCase().trim().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

function draftFromProduct(p: Product): Draft {
  const colourNames = [...new Set(p.variants.map((v) => v.color ?? ""))];
  const colours: Colour[] = (colourNames.length ? colourNames : [""]).map((name) => {
    const variant = p.variants.find((v) => (v.color ?? "") === name);
    const swatch =
      typeof variant?.extra?.swatch === "string" ? variant.extra.swatch : "#111111";
    const skus = new Set(p.variants.filter((v) => (v.color ?? "") === name).map((v) => v.sku));
    const image = p.images.find(
      (i) => i.url && (i.color === name || (i.variant_sku && skus.has(i.variant_sku))),
    );
    return { name, swatch, photoUrl: image?.url ?? "" };
  });
  const sizes = [...new Set(p.variants.map((v) => v.size ?? "One Size"))];
  const quantities: Record<string, number> = {};
  const skus: Record<string, string> = {};
  for (const v of p.variants) {
    const k = key(v.color ?? "", v.size ?? "One Size");
    quantities[k] = v.quantity_on_hand ?? v.quantity_available ?? 0;
    skus[k] = v.sku;
  }
  const prices = p.variants.map((v) => v.price_mmk).filter((x): x is number => x !== null);
  return {
    name: p.name, categorySlug: p.category_slug, categoryName: p.category_name,
    description: p.description ?? "", brand: p.brand ?? "",
    price: prices.length ? String(Math.min(...prices)) : "",
    status: p.status, fulfilment: p.fulfilment_mode,
    colours, sizes: sizes.length ? sizes : ["One Size"], quantities, skus,
    // Carry existing attributes (e.g. seed source notes) through the edit;
    // sending {} would wipe them, as update replaces the whole set.
    attributes: p.attributes ?? {},
  };
}

const STEPS = ["Basics", "Colours", "Colour photos", "Sizes & quantities", "Preview", "Done"];

export function ProductWizard({ code }: { code?: string }) {
  const draftKey = code ? `om-wizard-${code}` : "om-wizard-new";
  const [step, setStep] = useState(1);
  const [draft, setDraft] = useState<Draft>(emptyDraft);
  const [loaded, setLoaded] = useState(false);
  const [restored, setRestored] = useState(false);
  const [customSize, setCustomSize] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedCode, setSavedCode] = useState<string | null>(null);

  useEffect(() => {
    const saved = window.localStorage.getItem(draftKey);
    if (saved) {
      try {
        setDraft({ ...emptyDraft, ...(JSON.parse(saved) as Draft) });
        setRestored(true);
        setLoaded(true);
        return;
      } catch { /* fall through */ }
    }
    if (code) {
      fetchAdminProduct(code)
        .then((p) => setDraft(draftFromProduct(p)))
        .catch((e: Error) => setError(e.message))
        .finally(() => setLoaded(true));
    } else {
      setLoaded(true);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [code]);

  useEffect(() => {
    if (loaded && step < 6) {
      window.localStorage.setItem(draftKey, JSON.stringify(draft));
    }
  }, [draft, loaded, step, draftKey]);

  const set = (patch: Partial<Draft>) => setDraft((d) => ({ ...d, ...patch }));
  const priceNum = draft.price.trim() === "" ? null : Number(draft.price);
  const totalQty = useMemo(
    () => Object.values(draft.quantities).reduce((n, q) => n + (q || 0), 0),
    [draft.quantities],
  );
  const missing: string[] = [];
  if (!code) missing.push("Product ID (assigned when saved)");
  if (!priceNum) missing.push("price");
  if (totalQty <= 0) missing.push("quantity");
  if (!draft.colours.some((c) => c.photoUrl.trim())) missing.push("photo");

  async function save() {
    setSaving(true);
    setError(null);
    const payload: WizardPayload = {
      name: draft.name.trim(),
      description: draft.description.trim() || null,
      brand: draft.brand.trim() || null,
      category_slug: draft.categorySlug.trim(),
      category_name: draft.categoryName.trim() || draft.categorySlug.trim(),
      status: draft.status,
      fulfilment_mode: draft.fulfilment,
      attributes: draft.attributes ?? {},
      price_mmk: priceNum,
      variants: draft.colours.flatMap((c) =>
        draft.sizes.map((size) => ({
          ...(draft.skus[key(c.name, size)] ? { sku: draft.skus[key(c.name, size)] } : {}),
          size: size === "One Size" ? null : size,
          color: c.name.trim() || null,
          extra: { swatch: c.swatch },
          price_mmk: priceNum,
          quantity: draft.quantities[key(c.name, size)] ?? 0,
        })),
      ),
      images: draft.colours
        .map((c, colourIndex) => ({ c, colourIndex }))
        .filter(({ c }) => c.photoUrl.trim())
        .map(({ c, colourIndex }, i) => ({
          url: c.photoUrl.trim(),
          color: c.name.trim() || null,
          // Variants are colours × sizes, so this colour's first variant
          // sits at colourIndex * sizes.length. Linking by index keeps the
          // photo attached when the colour name is blank (color: null),
          // which the backend cannot match by colour.
          ...(draft.sizes.length
            ? { variant_index: colourIndex * draft.sizes.length }
            : {}),
          // Backend caps alt_text at 200 characters.
          alt_text:
            `${draft.name.trim()}${c.name.trim() ? ` — ${c.name.trim()}` : ""}`.slice(0, 200),
          sort_order: i,
        })),
    };
    try {
      const saved = code
        ? await updateAdminProduct(code, payload)
        : await createAdminProduct(payload);
      setSavedCode(saved.public_code);
      window.localStorage.removeItem(draftKey);
      setStep(6);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }

  if (!loaded) return <p className="empty-inline">…</p>;

  return (
    <section>
      <h1>{code ? `Edit product ${code}` : "Add product"}</h1>
      <ol className="wizard-steps">
        {STEPS.map((label, i) => (
          <li key={label} className={step === i + 1 ? "wizard-step-active" : ""}>
            {i + 1}. {label}
          </li>
        ))}
      </ol>
      {restored && step < 6 && (
        <p className="notice">
          Draft restored from this device.{" "}
          <button type="button" className="link-btn" onClick={() => {
            window.localStorage.removeItem(draftKey);
            setRestored(false);
            if (code) {
              fetchAdminProduct(code).then((p) => setDraft(draftFromProduct(p))).catch(() => undefined);
            } else setDraft(emptyDraft);
          }}>Discard draft</button>
        </p>
      )}
      {error && <p className="error">{error}</p>}

      {step === 1 && (
        <div className="form-grid">
          <label>Product name *
            <input value={draft.name} onChange={(e) => set({ name: e.target.value })} />
          </label>
          <label>Category name *
            <input value={draft.categoryName}
              onChange={(e) => set({
                categoryName: e.target.value,
                categorySlug: draft.categorySlug || slugify(e.target.value),
              })} />
          </label>
          <label>Category slug *
            <input value={draft.categorySlug}
              onChange={(e) => set({ categorySlug: slugify(e.target.value) })} />
          </label>
          <label>Brand
            <input value={draft.brand} onChange={(e) => set({ brand: e.target.value })} />
          </label>
          <label>Price (MMK)
            <input type="number" min={1} step={1} inputMode="numeric" value={draft.price}
              onChange={(e) => set({ price: e.target.value })} />
          </label>
          <label>Status
            <select value={draft.status} onChange={(e) => set({ status: e.target.value })}>
              <option value="ACTIVE">Active</option>
              <option value="DRAFT">Draft</option>
              <option value="ARCHIVED">Archived</option>
            </select>
          </label>
          <label>Fulfilment
            <select value={draft.fulfilment} onChange={(e) => set({ fulfilment: e.target.value })}>
              <option value="STOCK">In stock</option>
              <option value="PREORDER">Preorder</option>
            </select>
          </label>
          <label className="span-2">Description
            <textarea rows={3} value={draft.description}
              onChange={(e) => set({ description: e.target.value })} />
          </label>
        </div>
      )}

      {step === 2 && (
        <div>
          <label>Number of colours
            <input type="number" min={1} max={20} value={draft.colours.length}
              onChange={(e) => {
                const n = Math.max(1, Math.min(20, Number(e.target.value) || 1));
                const colours = [...draft.colours];
                while (colours.length < n) colours.push({ name: "", swatch: "#111111", photoUrl: "" });
                set({ colours: colours.slice(0, n) });
              }} />
          </label>
          {draft.colours.map((c, i) => (
            <div key={i} className="colour-row">
              <input type="color" value={c.swatch} aria-label={`Swatch ${i + 1}`}
                onChange={(e) => {
                  const colours = [...draft.colours];
                  colours[i] = { ...c, swatch: e.target.value };
                  set({ colours });
                }} />
              <input placeholder={`Colour ${i + 1} name (blank = no colour)`} value={c.name}
                onChange={(e) => {
                  const colours = [...draft.colours];
                  colours[i] = { ...c, name: e.target.value };
                  set({ colours });
                }} />
            </div>
          ))}
        </div>
      )}

      {step === 3 && (
        <div>
          <p className="note">
            Paste a photo URL for each colour (for example /products/your-photo.jpg).
            Direct upload to storage (R2) connects in the next step — no upload is faked here.
            Use original product photos only.
          </p>
          {draft.colours.map((c, i) => (
            <div key={i} className="photo-row">
              <div className="cart-thumb">
                {c.photoUrl ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={c.photoUrl} alt={c.name || draft.name} />
                ) : <span>No photo</span>}
              </div>
              <label>{c.name.trim() || "Default"} photo URL
                <input value={c.photoUrl} placeholder="/products/photo.jpg or https://…"
                  onChange={(e) => {
                    const colours = [...draft.colours];
                    colours[i] = { ...c, photoUrl: e.target.value };
                    set({ colours });
                  }} />
              </label>
            </div>
          ))}
        </div>
      )}

      {step === 4 && (
        <div>
          <div className="option-row">
            {Object.entries(PRESETS).map(([label, sizes]) => (
              <button key={label} type="button" className="option"
                onClick={() => set({ sizes })}>{label}</button>
            ))}
          </div>
          <div className="option-row">
            {draft.sizes.map((s) => (
              <button key={s} type="button" className="option option-active" title="Remove size"
                onClick={() => set({ sizes: draft.sizes.filter((x) => x !== s) })}>
                {s} ✕
              </button>
            ))}
          </div>
          <div className="inline-form">
            <input placeholder="Custom size" value={customSize}
              onChange={(e) => setCustomSize(e.target.value)} />
            <button type="button" className="btn btn-ghost btn-small" onClick={() => {
              const s = customSize.trim();
              if (s && !draft.sizes.includes(s)) set({ sizes: [...draft.sizes, s] });
              setCustomSize("");
            }}>Add size</button>
          </div>
          {draft.sizes.length > 0 && (
            <div className="matrix-wrap">
              <table className="matrix">
                <thead>
                  <tr><th>Colour</th>{draft.sizes.map((s) => <th key={s}>{s}</th>)}</tr>
                </thead>
                <tbody>
                  {draft.colours.map((c) => (
                    <tr key={c.name || "default"}>
                      <td><span className="swatch" style={{ background: c.swatch }} />{c.name.trim() || "Default"}</td>
                      {draft.sizes.map((s) => (
                        <td key={s}>
                          <input type="number" min={0} inputMode="numeric"
                            aria-label={`${c.name} ${s} quantity`}
                            value={draft.quantities[key(c.name, s)] ?? 0}
                            onChange={(e) => set({
                              quantities: {
                                ...draft.quantities,
                                [key(c.name, s)]: Math.max(0, Number(e.target.value) || 0),
                              },
                            })} />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {step === 5 && (
        <div className="preview-grid">
          <div className="card preview-card">
            <div className="thumb">
              {draft.colours.find((c) => c.photoUrl)?.photoUrl ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={draft.colours.find((c) => c.photoUrl)?.photoUrl} alt={draft.name} />
              ) : <span>{code ?? "New product"}</span>}
            </div>
            <h3>{draft.name || "Untitled"}</h3>
            <div className="meta">{draft.categoryName}</div>
            <div className="price">{formatMmk(priceNum)}</div>
          </div>
          <div>
            <h2>Checklist</h2>
            <ul className="checklist">
              <li>{code ? "✓" : "○"} Product ID {code ?? "(assigned when saved)"}</li>
              <li>{priceNum ? "✓" : "✗"} Price {priceNum ? formatMmk(priceNum) : "missing"}</li>
              <li>{totalQty > 0 ? "✓" : "✗"} Quantity ({totalQty} total)</li>
              <li>{draft.colours.some((c) => c.photoUrl.trim()) ? "✓" : "✗"} Photo</li>
            </ul>
            {missing.length > 0
              ? <p className="note">Missing: {missing.join(", ")}. The product stays hidden in the shop until ID, price and quantity are set.</p>
              : <p className="ok">Complete — this product will be visible in the shop.</p>}
            <p className="meta">
              {draft.colours.length} colour(s) × {draft.sizes.length} size(s) ={" "}
              {draft.colours.length * draft.sizes.length} variant(s)
            </p>
          </div>
        </div>
      )}

      {step === 6 && (
        <div>
          <h2>Saved{savedCode ? ` — ${savedCode}` : ""}</h2>
          <p>{draft.name} · {formatMmk(priceNum)} · {totalQty} in stock across{" "}
            {draft.colours.length * draft.sizes.length} variant(s).</p>
          <p className="option-row">
            <Link className="btn" href="/admin/products/new"
              onClick={() => { setDraft(emptyDraft); setStep(1); setSavedCode(null); }}>
              Add another
            </Link>
            <Link className="btn btn-ghost" href="/admin/products">View products</Link>
            <Link className="btn btn-ghost" href="/admin/inventory">Inventory</Link>
          </p>
        </div>
      )}

      {step < 6 && (
        <div className="wizard-nav">
          <button type="button" className="btn btn-ghost" disabled={step === 1}
            onClick={() => setStep(step - 1)}>Back</button>
          {step < 5 ? (
            <button type="button" className="btn"
              disabled={
                (step === 1 && (!draft.name.trim() || !draft.categorySlug.trim())) ||
                (step === 4 && draft.sizes.length === 0)
              }
              onClick={() => setStep(step + 1)}>
              Next
            </button>
          ) : (
            <button type="button" className="btn" disabled={saving} onClick={save}>
              {saving ? "Saving…" : code ? "Save changes" : "Save product"}
            </button>
          )}
        </div>
      )}
    </section>
  );
}
