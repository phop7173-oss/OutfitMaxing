"use client";

import {
  createContext, useCallback, useContext, useEffect, useState,
  type ReactNode,
} from "react";

export type Lang = "en" | "my";

/** UI strings only. Product names/descriptions are single-language for now
 *  (deferred by owner) and render as stored, whichever language is chosen. */
const dict = {
  en: {
    shop: "Shop", categories: "Categories", search: "Search", cart: "Cart",
    admin: "Admin", home: "Home", track: "Track order",
    tagline: "WEAR YOUR STYLE",
    heroSub: "Premium fashion for Myanmar. Prices in MMK — KBZPay, WavePay or Cash on Delivery.",
    shopNow: "Shop now", all: "All",
    comingSoon: "Collection coming soon",
    comingSoonSub: "New pieces are being prepared. Please check back shortly.",
    loadError: "We could not load the collection right now. Please try again.",
    retry: "Retry", searchPlaceholder: "Search products…",
    sortFeatured: "Featured", sortPriceAsc: "Price: low to high",
    sortPriceDesc: "Price: high to low", sortName: "Name A–Z",
    noResults: "No products match your search.",
    colour: "Colour", size: "Size", quantity: "Quantity",
    addToCart: "Add to cart", added: "Added to cart",
    in_stock: "In Stock", low_stock: "Low Stock",
    out_of_stock: "Out of Stock", preorder: "Preorder",
    selectSize: "Please choose a size",
    colourNote: "Colour shown by name; photo may vary by colour.",
    productNotFound: "This product is not available.",
    backToShop: "Back to shop",
    cartEmpty: "Your cart is empty.", subtotal: "Subtotal",
    checkout: "Checkout", remove: "Remove", total: "Total",
    deliveryFee: "Delivery fee", confirmedAtOrder: "Confirmed when ordering opens",
    checkoutTitle: "Checkout",
    fullName: "Full name", phone: "Phone", address: "Delivery address",
    city: "City / Township", instructions: "Delivery instructions (optional)",
    paymentMethod: "Payment method", cod: "Cash on Delivery",
    orderSummary: "Order summary", placeOrder: "Place order",
    orderingSoon: "Online ordering connects in the next step — orders are not placed yet.",
    trackTitle: "Track your order",
    trackSub: "Order tracking arrives with the orders step. Once online ordering opens, you will be able to follow your order here.",
    footer: "OutfitMaxing — WEAR YOUR STYLE · Myanmar · MMK",
  },
  my: {
    shop: "ဆိုင်ခန်း", categories: "အမျိုးအစားများ", search: "ရှာရန်", cart: "ခြင်းတောင်း",
    admin: "အက်ဒမင်", home: "ပင်မ", track: "အော်ဒါခြေရာခံရန်",
    tagline: "WEAR YOUR STYLE",
    heroSub: "မြန်မာနိုင်ငံအတွက် အဆင့်မြင့်ဖက်ရှင်။ MMK ဖြင့်ဈေးနှုန်းများ — KBZPay၊ WavePay သို့မဟုတ် အိမ်အရောက်ငွေချေ။",
    shopNow: "ယခုဝယ်ရန်", all: "အားလုံး",
    comingSoon: "ကောလက်ရှင် မကြာမီလာမည်",
    comingSoonSub: "ပစ္စည်းအသစ်များ ပြင်ဆင်နေပါသည်။ ခဏနေမှ ပြန်စစ်ဆေးပါ။",
    loadError: "ကောလက်ရှင်ကို ယခုမဖွင့်နိုင်ပါ။ ထပ်စမ်းကြည့်ပါ။",
    retry: "ထပ်စမ်းရန်", searchPlaceholder: "ပစ္စည်းရှာရန်…",
    sortFeatured: "အထူးပြု", sortPriceAsc: "ဈေးနှုန်း: နည်းမှ များသို့",
    sortPriceDesc: "ဈေးနှုန်း: များမှ နည်းသို့", sortName: "အမည် A–Z",
    noResults: "ရှာဖွေမှုနှင့် ကိုက်ညီသောပစ္စည်း မရှိပါ။",
    colour: "အရောင်", size: "အရွယ်အစား", quantity: "အရေအတွက်",
    addToCart: "ခြင်းတောင်းထဲထည့်ရန်", added: "ခြင်းတောင်းထဲ ထည့်ပြီးပါပြီ",
    in_stock: "လက်ကျန်ရှိ", low_stock: "လက်ကျန်နည်း",
    out_of_stock: "ကုန်သွားပြီ", preorder: "ကြိုတင်မှာယူ",
    selectSize: "အရွယ်အစား ရွေးပါ",
    colourNote: "အရောင်ကို အမည်ဖြင့်ပြထားသည်; ဓာတ်ပုံသည် အရောင်အလိုက် ကွာခြားနိုင်သည်။",
    productNotFound: "ဤပစ္စည်း မရရှိနိုင်ပါ။",
    backToShop: "ဆိုင်သို့ပြန်ရန်",
    cartEmpty: "သင့်ခြင်းတောင်း ဗလာဖြစ်နေသည်။", subtotal: "စုစုပေါင်းခွဲ",
    checkout: "ငွေရှင်းရန်", remove: "ဖယ်ရှားရန်", total: "စုစုပေါင်း",
    deliveryFee: "ပို့ဆောင်ခ", confirmedAtOrder: "မှာယူမှုဖွင့်သောအခါ အတည်ပြုမည်",
    checkoutTitle: "ငွေရှင်းရန်",
    fullName: "အမည်အပြည့်အစုံ", phone: "ဖုန်းနံပါတ်", address: "ပို့ဆောင်ရမည့်လိပ်စာ",
    city: "မြို့ / မြို့နယ်", instructions: "ပို့ဆောင်ညွှန်ကြားချက် (ရွေးချယ်နိုင်)",
    paymentMethod: "ငွေပေးချေမှုနည်းလမ်း", cod: "အိမ်အရောက်ငွေချေ",
    orderSummary: "အော်ဒါအကျဉ်းချုပ်", placeOrder: "အော်ဒါတင်ရန်",
    orderingSoon: "အွန်လိုင်းမှာယူမှုကို နောက်တစ်ဆင့်တွင် ချိတ်ဆက်မည် — ယခုအခါ အော်ဒါများ မတင်ရသေးပါ။",
    trackTitle: "သင့်အော်ဒါကို ခြေရာခံရန်",
    trackSub: "အော်ဒါခြေရာခံမှုသည် အော်ဒါအဆင့်နှင့်အတူ ရောက်လာမည်။ အွန်လိုင်းမှာယူမှုဖွင့်သောအခါ သင့်အော်ဒါကို ဤနေရာတွင် ကြည့်ရှုနိုင်မည်။",
    footer: "OutfitMaxing — WEAR YOUR STYLE · မြန်မာ · MMK",
  },
} as const;

export type DictKey = keyof (typeof dict)["en"];

const Ctx = createContext<{ lang: Lang; setLang: (l: Lang) => void; t: (k: DictKey) => string }>({
  lang: "en", setLang: () => undefined, t: (k) => dict.en[k],
});

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>("en");
  useEffect(() => {
    const saved = window.localStorage.getItem("om-lang");
    if (saved === "my" || saved === "en") setLangState(saved);
  }, []);
  const setLang = useCallback((l: Lang) => {
    setLangState(l);
    window.localStorage.setItem("om-lang", l);
    document.documentElement.lang = l === "my" ? "my" : "en";
  }, []);
  const t = useCallback((k: DictKey) => dict[lang][k] ?? dict.en[k], [lang]);
  return <Ctx.Provider value={{ lang, setLang, t }}>{children}</Ctx.Provider>;
}

export const useLang = () => useContext(Ctx);

export function LanguageToggle() {
  const { lang, setLang } = useLang();
  return (
    <div className="lang-toggle" aria-label="Language">
      <button type="button" aria-pressed={lang === "en"} onClick={() => setLang("en")}>EN</button>
      <button type="button" aria-pressed={lang === "my"} onClick={() => setLang("my")}>မြန်မာ</button>
    </div>
  );
}
