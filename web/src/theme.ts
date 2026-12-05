// Light or dark. The choice is kept in this browser; until someone picks, the system setting decides.
// index.html applies the saved choice before the first paint, so the page never flashes the wrong theme.

import { useEffect, useState } from "react";

export type Theme = "light" | "dark";
const KEY = "sardar.theme";

function saved(): Theme | null {
  const v = localStorage.getItem(KEY);
  return v === "light" || v === "dark" ? v : null;
}

function system(): Theme {
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function useTheme(): [Theme, () => void] {
  const [theme, setTheme] = useState<Theme>(() => saved() ?? system());

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
  }, [theme]);

  // Follow the system while nothing is saved.
  useEffect(() => {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const follow = () => !saved() && setTheme(mq.matches ? "dark" : "light");
    mq.addEventListener("change", follow);
    return () => mq.removeEventListener("change", follow);
  }, []);

  const toggle = () =>
    setTheme((t) => {
      const next = t === "dark" ? "light" : "dark";
      localStorage.setItem(KEY, next);
      return next;
    });

  return [theme, toggle];
}
