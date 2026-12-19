"use client";

import { useState } from "react";

/** Placeholder EN/မြန်မာ toggle. Full i18n (product fields, routing) is a
 *  later increment; this only switches the toggle state for now. */
export function LanguageToggle() {
  const [lang, setLang] = useState<"en" | "my">("en");
  return (
    <div className="lang-toggle" aria-label="Language">
      <button type="button" aria-pressed={lang === "en"} onClick={() => setLang("en")}>
        EN
      </button>
      <button type="button" aria-pressed={lang === "my"} onClick={() => setLang("my")}>
        မြန်မာ
      </button>
    </div>
  );
}
