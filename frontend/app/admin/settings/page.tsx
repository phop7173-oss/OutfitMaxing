"use client";

import { useEffect, useState } from "react";
import {
  fetchAdminSettings, fetchMe, updateAdminSettings,
  type AdminShopSettings,
} from "../../../lib/api";
import { useLang } from "../../../lib/i18n";

interface FormState {
  delivery_fee_yangon_mmk: string;
  delivery_fee_other_mmk: string;
  free_delivery_threshold_mmk: string;
  kbzpay_display_name: string;
  kbzpay_number: string;
  wavepay_display_name: string;
  wavepay_number: string;
  cod_enabled: boolean;
  cod_areas_note: string;
  reservation_expiry_hours: string;
  mmqr_enabled: boolean;
  mmqr_display_name: string;
  mmqr_payload: string;
}

function toForm(s: AdminShopSettings): FormState {
  return {
    delivery_fee_yangon_mmk: String(s.delivery_fee_yangon_mmk),
    delivery_fee_other_mmk: String(s.delivery_fee_other_mmk),
    free_delivery_threshold_mmk:
      s.free_delivery_threshold_mmk === null
        ? "" : String(s.free_delivery_threshold_mmk),
    kbzpay_display_name: s.kbzpay_display_name ?? "",
    kbzpay_number: s.kbzpay_number ?? "",
    wavepay_display_name: s.wavepay_display_name ?? "",
    wavepay_number: s.wavepay_number ?? "",
    cod_enabled: s.cod_enabled,
    cod_areas_note: s.cod_areas_note ?? "",
    reservation_expiry_hours: String(s.reservation_expiry_hours),
    mmqr_enabled: s.mmqr_enabled,
    mmqr_display_name: s.mmqr_display_name ?? "",
    mmqr_payload: s.mmqr_payload ?? "",
  };
}

const blankToNull = (v: string) => (v.trim() ? v.trim() : null);

export default function AdminSettingsPage() {
  const { t } = useLang();
  const [role, setRole] = useState<string | null>(null);
  const [roleChecked, setRoleChecked] = useState(false);
  const [form, setForm] = useState<FormState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    fetchMe()
      .then((u) => {
        setRole(u.role.toLowerCase());
        setRoleChecked(true);
        if (u.role.toLowerCase() === "owner") {
          fetchAdminSettings()
            .then((s) => setForm(toForm(s)))
            .catch((e: Error) =>
              setError(`${t("settingsAdminLoadError")} ${e.message}`));
        }
      })
      .catch(() => setRoleChecked(true));
    // t is stable per language; loading once on mount is intended.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const set = (field: keyof FormState) =>
    (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
      setForm((f) => (f ? { ...f, [field]: e.target.value } : f));

  async function onSave(e: React.FormEvent) {
    e.preventDefault();
    if (!form || saving) return;
    setError(null);
    setNotice(null);

    const nonNegInt = (v: string) =>
      /^\d+$/.test(v.trim()) ? Number(v.trim()) : null;
    const yangonFee = nonNegInt(form.delivery_fee_yangon_mmk);
    const otherFee = nonNegInt(form.delivery_fee_other_mmk);
    const threshold = form.free_delivery_threshold_mmk.trim()
      ? nonNegInt(form.free_delivery_threshold_mmk)
      : null;
    const hours = nonNegInt(form.reservation_expiry_hours);
    if (yangonFee === null || otherFee === null ||
        (form.free_delivery_threshold_mmk.trim() && threshold === null)) {
      setError(t("invalidNumber"));
      return;
    }
    if (hours === null || hours < 1) {
      setError(t("invalidHours"));
      return;
    }

    setSaving(true);
    try {
      const saved = await updateAdminSettings({
        delivery_fee_yangon_mmk: yangonFee,
        delivery_fee_other_mmk: otherFee,
        free_delivery_threshold_mmk: threshold,
        kbzpay_display_name: blankToNull(form.kbzpay_display_name),
        kbzpay_number: blankToNull(form.kbzpay_number),
        wavepay_display_name: blankToNull(form.wavepay_display_name),
        wavepay_number: blankToNull(form.wavepay_number),
        cod_enabled: form.cod_enabled,
        cod_areas_note: blankToNull(form.cod_areas_note),
        reservation_expiry_hours: hours,
        mmqr_enabled: form.mmqr_enabled,
        mmqr_display_name: blankToNull(form.mmqr_display_name),
        // Trim only the ends; the EMV payload itself is sent as pasted.
        // Backend validation errors surface in the error banner above.
        mmqr_payload: blankToNull(form.mmqr_payload),
      });
      // Tolerate an acknowledgement-only response: keep the submitted form.
      if (saved && typeof saved === "object" &&
          "delivery_fee_yangon_mmk" in saved) {
        setForm(toForm(saved));
      }
      setNotice(t("settingsSaved"));
    } catch (err) {
      setError(
        `${t("settingsSaveFailed")}${err instanceof Error ? ` ${err.message}` : ""}`,
      );
    } finally {
      setSaving(false);
    }
  }

  if (!roleChecked) {
    return (
      <section><h1>{t("shopSettings")}</h1>
        <p className="empty-inline">{t("loading")}</p></section>
    );
  }
  if (role !== "owner") {
    return (
      <section><h1>{t("shopSettings")}</h1>
        <p className="notice">{t("settingsRestricted")}</p></section>
    );
  }

  return (
    <section>
      <h1>{t("shopSettings")}</h1>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="ok">{notice}</p>}
      {!form && !error && <p className="empty-inline">{t("loading")}</p>}
      {form && (
        <form onSubmit={onSave}>
          <div className="form-grid">
            <label>{t("deliveryFeeYangon")} *
              <input type="number" inputMode="numeric" min={0} step={1} required
                value={form.delivery_fee_yangon_mmk}
                onChange={set("delivery_fee_yangon_mmk")} />
            </label>
            <label>{t("deliveryFeeOther")} *
              <input type="number" inputMode="numeric" min={0} step={1} required
                value={form.delivery_fee_other_mmk}
                onChange={set("delivery_fee_other_mmk")} />
            </label>
            <label>{t("freeDeliveryThreshold")}
              <input type="number" inputMode="numeric" min={0} step={1}
                value={form.free_delivery_threshold_mmk}
                onChange={set("free_delivery_threshold_mmk")} />
            </label>
            <label>{t("reservationExpiryHours")} *
              <input type="number" inputMode="numeric" min={1} step={1} required
                value={form.reservation_expiry_hours}
                onChange={set("reservation_expiry_hours")} />
            </label>
          </div>

          <fieldset>
            <legend>{t("kbzpay")}</legend>
            <div className="form-grid">
              <label>{t("kbzDisplayName")}
                <input value={form.kbzpay_display_name}
                  onChange={set("kbzpay_display_name")} />
              </label>
              <label>{t("kbzNumber")}
                <input type="tel" value={form.kbzpay_number}
                  onChange={set("kbzpay_number")} />
              </label>
            </div>
            <p className="note">{t("blankToHide")}</p>
          </fieldset>

          <fieldset>
            <legend>{t("wavepay")}</legend>
            <div className="form-grid">
              <label>{t("waveDisplayName")}
                <input value={form.wavepay_display_name}
                  onChange={set("wavepay_display_name")} />
              </label>
              <label>{t("waveNumber")}
                <input type="tel" value={form.wavepay_number}
                  onChange={set("wavepay_number")} />
              </label>
            </div>
            <p className="note">{t("blankToHide")}</p>
          </fieldset>

          <fieldset>
            <legend>{t("mmqr")}</legend>
            <label className="check-label">
              <input type="checkbox" checked={form.mmqr_enabled}
                onChange={(e) =>
                  setForm((f) => (f ? { ...f, mmqr_enabled: e.target.checked } : f))} />
              {t("mmqrEnabled")}
            </label>
            <label>{t("mmqrDisplayName")}
              <input value={form.mmqr_display_name}
                onChange={set("mmqr_display_name")} />
            </label>
            <label>{t("mmqrPayload")}
              <textarea
                className="mono-input" rows={4} spellCheck={false}
                autoComplete="off" placeholder="000201..."
                value={form.mmqr_payload}
                onChange={set("mmqr_payload")} />
            </label>
            <p className="note">{t("mmqrHelp")}</p>
            <p className="note">{t("mmqrGeneratorWarning")}</p>
          </fieldset>

          <label className="check-label">
            <input type="checkbox" checked={form.cod_enabled}
              onChange={(e) =>
                setForm((f) => (f ? { ...f, cod_enabled: e.target.checked } : f))} />
            {t("codEnabled")}
          </label>
          <label>{t("codAreasNote")}
            <textarea rows={2} value={form.cod_areas_note}
              onChange={set("cod_areas_note")} />
          </label>

          <button type="submit" className="btn" disabled={saving}>
            {saving ? t("saving") : t("saveSettings")}
          </button>
        </form>
      )}
    </section>
  );
}
