"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { fetchMe, logout, type StaffUser } from "../../lib/api";
import { LanguageToggle } from "../../lib/i18n";

/** Admin shell: session check via GET /auth/me (cookie), role display,
 *  logout. The login page itself is exempt from the check. Backend enforces
 *  permissions; this only gates the UI. */
export default function AdminLayout({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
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
    { href: "/admin", label: "Dashboard" },
    { href: "/admin/products", label: "Products" },
    { href: "/admin/products/new", label: "Add product" },
    { href: "/admin/inventory", label: "Inventory" },
  ];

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
              className={pathname === l.href ? "admin-nav-active" : ""}>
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
            className={pathname === l.href ? "admin-nav-active" : ""}>
            {l.label.replace("Add product", "Add")}
          </Link>
        ))}
      </nav>
    </div>
  );
}
