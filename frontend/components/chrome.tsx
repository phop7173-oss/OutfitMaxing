"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useCart } from "../lib/cart";
import { LanguageToggle, useLang } from "../lib/i18n";

/** Storefront header + mobile bottom nav. Both auto-hide on scroll down and
 *  return on scroll up (compact mobile density from the prototype).
 *  Hidden entirely under /admin, which has its own chrome. */
export function Chrome() {
  const pathname = usePathname();
  const { count } = useCart();
  const { t } = useLang();
  const [hidden, setHidden] = useState(false);
  const lastY = useRef(0);

  useEffect(() => {
    const onScroll = () => {
      const y = window.scrollY;
      setHidden(y > 120 && y > lastY.current + 4);
      if (y < lastY.current - 4 || y <= 120) setHidden(false);
      lastY.current = y;
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  if (pathname?.startsWith("/admin")) return null;

  return (
    <>
      <header className={`header${hidden ? " chrome-hidden-up" : ""}`}>
        <Link className="brand" href="/">
          {/* Logo file supplied by seed step at /logo.png */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/logo.png" alt="" className="brand-logo" />
          <span className="logo">OUTFITMAXING</span>
        </Link>
        <nav className="nav">
          <Link href="/shop">{t("shop")}</Link>
          <Link href="/#categories">{t("categories")}</Link>
          <Link href="/track">{t("track")}</Link>
          <Link href="/admin">{t("admin")}</Link>
        </nav>
        <div className="header-actions">
          <Link href="/shop" aria-label={t("search")} className="icon-link">⌕</Link>
          <Link href="/cart" aria-label={t("cart")} className="icon-link cart-link">
            {t("cart")}{count > 0 && <span className="cart-badge">{count}</span>}
          </Link>
          <LanguageToggle />
        </div>
      </header>
      <nav className={`bottom-nav${hidden ? " chrome-hidden-down" : ""}`} aria-label="Mobile">
        <Link href="/">{t("home")}</Link>
        <Link href="/shop">{t("shop")}</Link>
        <Link href="/cart">{t("cart")}{count > 0 ? ` (${count})` : ""}</Link>
        <Link href="/track">{t("track")}</Link>
      </nav>
    </>
  );
}

export function Footer() {
  const pathname = usePathname();
  const { t } = useLang();
  if (pathname?.startsWith("/admin")) return null;
  return <footer className="footer">{t("footer")}</footer>;
}
