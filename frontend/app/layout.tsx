import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";
import { LanguageToggle } from "./language-toggle";

export const metadata: Metadata = {
  title: "OutfitMaxing — Wear Your Style",
  description: "OutfitMaxing online fashion shop for Myanmar.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <header className="header">
          <a className="logo" href="/">OUTFITMAXING</a>
          <nav className="nav">
            <a href="/">Shop</a>
            <a href="/admin/login">Admin</a>
          </nav>
          <LanguageToggle />
        </header>
        <main>{children}</main>
        <footer className="footer">OutfitMaxing — Wear Your Style</footer>
      </body>
    </html>
  );
}
