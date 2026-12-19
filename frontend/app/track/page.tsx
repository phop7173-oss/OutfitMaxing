"use client";

import Link from "next/link";
import { useLang } from "../../lib/i18n";

export default function TrackPage() {
  const { t } = useLang();
  return (
    <section className="narrow">
      <h1>{t("trackTitle")}</h1>
      <p className="notice">{t("trackSub")}</p>
      <Link className="btn btn-ghost" href="/shop">{t("backToShop")}</Link>
    </section>
  );
}
