// The reader's language for Sardar's own words: the incident explanation and the report (signature move 1).
// Kept in this browser. Until the reader picks one, the platform's `language` setting decides.

import { createContext, useContext } from "react";

export type Lang = "en" | "bn";

const STORAGE_KEY = "chaops.language";

export function savedLang(): Lang | null {
  const saved = typeof localStorage === "undefined" ? null : localStorage.getItem(STORAGE_KEY);
  return saved === "en" || saved === "bn" ? saved : null;
}

export function saveLang(lang: Lang): void {
  localStorage.setItem(STORAGE_KEY, lang);
}

export const LanguageContext = createContext<{ lang: Lang; setLang: (lang: Lang) => void }>({
  lang: "en",
  setLang: () => {},
});

export function useLanguage() {
  return useContext(LanguageContext);
}

/** Words for the few labels around Sardar's text. The rest of the screen stays in English. */
export const WORDS: Record<Lang, Record<string, string>> = {
  en: {
    explains: "Sardar explains",
    report: "Incident report",
    open_report: "Open the full report",
    download: "Download (.md)",
    print: "Print or save as PDF",
    back: "Back to the incident",
    built_from: "Written from the checked incident data, not by the AI, so every number and name matches the page.",
    live_only: "The explanation and the report come from the live API. Set the Mock / Live switch in the top bar to Live.",
  },
  bn: {
    explains: "সর্দার বলছেন",
    report: "ইনসিডেন্ট রিপোর্ট",
    open_report: "পুরো রিপোর্ট খুলুন",
    download: "ডাউনলোড (.md)",
    print: "প্রিন্ট বা PDF হিসেবে সেভ",
    back: "ইনসিডেন্টে ফিরে যান",
    built_from: "যাচাই করা ইনসিডেন্ট ডেটা থেকে লেখা, AI দিয়ে নয়, তাই প্রতিটি সংখ্যা ও নাম পেজের সঙ্গে মেলে।",
    live_only: "ব্যাখ্যা ও রিপোর্ট লাইভ API থেকে আসে। ওপরের Mock / Live সুইচে Live বেছে নিন।",
  },
};
