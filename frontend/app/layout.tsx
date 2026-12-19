import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";
import { Chrome, Footer } from "../components/chrome";
import { CartProvider } from "../lib/cart";
import { LanguageProvider } from "../lib/i18n";

export const metadata: Metadata = {
  title: "OutfitMaxing — WEAR YOUR STYLE",
  description: "OutfitMaxing online fashion shop for Myanmar. Prices in MMK.",
  icons: { icon: "/logo.png" },
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <LanguageProvider>
          <CartProvider>
            <Chrome />
            <main>{children}</main>
            <Footer />
          </CartProvider>
        </LanguageProvider>
      </body>
    </html>
  );
}
