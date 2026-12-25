"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { fetchMe, logout, type StaffUser } from "../../lib/api";
import { LanguageToggle, useLang } from "../../lib/i18n";

/** Admin shell: session check via GET /auth/me (cookie), role display,
 *  logout. The login page itself is exempt from the check. Backend enforces
 *  permissions; this only gates the UI. */
export default function AdminLayout({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { t } = useLang();
  const [user, setUser] = useState<StaffUser | null>(null);
  const [checked, setChecked] = useState(false);
  const isLogin = pathname === "/admin/login";

  useEffect(() => {
    if (isLogin) { setChecked(true); return; }
    fetchMe()
      .then((u) => { setUser(u); setChecked(true); })
      .catch(() => router.replace("/admin/login"));
  }, [isLogin, router]);

  if (isLogin) return <>{children}</>;
  if (!checked) return <p className="empty">…</p>;

  const links = [
    { href: "/admin", label: "Dashboard", short: "Dash" },
    { href: "/admin/products", label: "Products", short: "Products" },
    { href: "/admin/products/new", label: "Add product", short: "Add" },
    { href: "/admin/inventory", label: "Inventory", short: "Stock" },
    { href: "/admin/orders", label: t("orders"), short: t("orders") },
    { href: "/admin/settings", label: t("settings"), short: t("settings") },
  ];
  // Longest matching href wins, so /admin/orders/<code> highlights Orders
  // and /admin/products/new highlights Add product, not Products.
  const activeHref = links
    .filter((l) => pathname === l.href || pathname.startsWith(`${l.href}/`))
    .sort((a, b) => b.href.length - a.href.length)[0]?.href;

  return (
    <div className="admin-shell">
      <aside className="admin-side">
        <Link href="/admin" className="brand">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/logo.png" alt="" className="brand-logo" />
          <span className="logo">OUTFITMAXING</span>
        </Link>
        <nav className="admin-nav">
          {links.map((l) => (
            <Link key={l.href} href={l.href}
              className={activeHref === l.href ? "admin-nav-active" : ""}>
              {l.label}
            </Link>
          ))}
          <Link href="/">View shop</Link>
        </nav>
        <div className="admin-user">
          {user && <div className="meta">{user.email}<br />Role: {user.role}</div>}
          <LanguageToggle />
          <button type="button" className="btn btn-ghost btn-small"
            onClick={async () => { await logout(); router.replace("/admin/login"); }}>
            Log out
          </button>
        </div>
      </aside>
      <div className="admin-main">{children}</div>
      <nav className="admin-bottom" aria-label="Admin">
        {links.map((l) => (
          <Link key={l.href} href={l.href}
            className={activeHref === l.href ? "admin-nav-active" : ""}>
            {l.short}
          </Link>
        ))}
      </nav>
    </div>
  );
}
