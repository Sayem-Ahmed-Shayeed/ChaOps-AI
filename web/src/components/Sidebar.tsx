// The app sidebar, laid out like Grafana's: an icon and label per section, groups that fold open with
// their pages on an indented guide line, and the current page highlighted. It folds to an icon rail.

import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import {
  IconChevron,
  IconClose,
  IconFold,
  IconIncidents,
  IconInsights,
  IconJudge,
  IconMessages,
  IconSettings,
  IconTerminal,
  TeaLeafMark,
} from "./icons";

interface Page {
  path: string;
  label: string;
}
interface Section {
  id: string;
  label: string;
  icon: (p: { className?: string }) => ReactNode;
  path?: string;
  pages?: Page[];
}

const SECTIONS: Section[] = [
  {
    id: "incidents",
    label: "Incidents",
    icon: IconIncidents,
    pages: [
      { path: "/", label: "All incidents" },
      { path: "/scenarios", label: "Scenario runner" },
    ],
  },
  {
    id: "insights",
    label: "Insights",
    icon: IconInsights,
    pages: [
      { path: "/platform", label: "Platform health" },
      { path: "/scorecard", label: "Scorecard" },
    ],
  },
  { id: "messages", label: "Messages", icon: IconMessages, path: "/messages" },
  { id: "judge", label: "Judge mode", icon: IconJudge, path: "/judge" },
  { id: "settings", label: "Settings", icon: IconSettings, path: "/settings" },
  { id: "cli", label: "CLI", icon: IconTerminal, path: "/cli" },
];

/** The incident pages and the report live under "All incidents". */
function isActive(path: string, pathname: string): boolean {
  if (path === "/") return pathname === "/" || pathname.startsWith("/incidents");
  return pathname === path || pathname.startsWith(`${path}/`);
}

const EASE = [0.22, 1, 0.36, 1] as const;

export function Sidebar({
  folded,
  onFold,
  mobileOpen,
  onCloseMobile,
  footer,
  badges = {},
}: {
  folded: boolean;
  onFold: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  footer: ReactNode;
  /** A count beside a page's link, by path: the messages that wait for an answer. */
  badges?: Record<string, number>;
}) {
  const { pathname } = useLocation();
  const reduce = useReducedMotion();
  const [open, setOpen] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(SECTIONS.map((s) => [s.id, true])),
  );

  // Navigating closes the phone drawer.
  useEffect(() => onCloseMobile(), [pathname]); // eslint-disable-line react-hooks/exhaustive-deps

  // Escape closes the phone drawer, like the evidence drawer; opening it moves focus inside.
  const drawerRef = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!mobileOpen) return;
    drawerRef.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onCloseMobile();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [mobileOpen]); // eslint-disable-line react-hooks/exhaustive-deps

  const showLabels = !folded || mobileOpen;

  const nav = (
    <nav aria-label="Main" className="flex flex-col gap-0.5 px-3">
      {SECTIONS.map((s) => {
        const Icon = s.icon;
        const sectionActive = s.path
          ? isActive(s.path, pathname)
          : (s.pages ?? []).some((p) => isActive(p.path, pathname));
        const expanded = open[s.id];

        if (s.path) {
          const count = badges[s.path] ?? 0;
          return (
            <Link
              key={s.id}
              to={s.path}
              title={showLabels ? undefined : count ? `${s.label}: ${count} waiting` : s.label}
              aria-current={sectionActive ? "page" : undefined}
              className={`group flex h-10 items-center gap-3 rounded-xl px-2.5 text-[14.5px] transition-colors duration-150 ${
                sectionActive
                  ? "bg-leaf-100 font-medium text-leaf-900"
                  : "text-stone-600 hover:bg-stone-100 hover:text-stone-900"
              }`}
            >
              <span className="relative shrink-0">
                <Icon className={`size-[18px] ${sectionActive ? "text-leaf-800" : "text-stone-500 group-hover:text-stone-800"}`} />
                {!showLabels && count > 0 && (
                  <span className="absolute -top-1 -right-1 size-2 rounded-full bg-chai-500" aria-hidden />
                )}
              </span>
              {showLabels && <span className="flex-1 truncate">{s.label}</span>}
              {showLabels && count > 0 && (
                <span
                  className="rounded-full bg-chai-500 px-1.5 text-[11px] font-semibold text-white tabular"
                  title={`${count} message(s) wait for an answer`}
                >
                  {count}
                </span>
              )}
            </Link>
          );
        }

        return (
          <div key={s.id}>
            <button
              type="button"
              onClick={() => (showLabels ? setOpen((o) => ({ ...o, [s.id]: !o[s.id] })) : onFold())}
              aria-expanded={showLabels ? expanded : undefined}
              title={showLabels ? undefined : s.label}
              className={`group flex h-10 w-full items-center gap-3 rounded-xl px-2.5 text-left text-[14.5px] transition-colors duration-150 hover:bg-stone-100 ${
                sectionActive ? "text-stone-900" : "text-stone-600 hover:text-stone-900"
              }`}
            >
              <Icon className={`size-[18px] shrink-0 ${sectionActive ? "text-chai-600" : "text-stone-500 group-hover:text-stone-800"}`} />
              {showLabels && (
                <>
                  <span className="flex-1 truncate">{s.label}</span>
                  <IconChevron
                    className={`size-4 text-stone-400 transition-transform duration-200 ${expanded ? "rotate-180" : ""}`}
                  />
                </>
              )}
            </button>
            <AnimatePresence initial={false}>
              {showLabels && expanded && (
                <motion.ul
                  key="pages"
                  initial={reduce ? false : { height: 0, opacity: 0 }}
                  animate={{ height: "auto", opacity: 1 }}
                  exit={reduce ? undefined : { height: 0, opacity: 0 }}
                  transition={{ duration: 0.2, ease: EASE }}
                  className="ml-[19px] overflow-hidden border-l border-stone-200 pl-2"
                >
                  {(s.pages ?? []).map((p) => {
                    const active = isActive(p.path, pathname);
                    return (
                      <li key={p.path} className="py-0.5">
                        <Link
                          to={p.path}
                          aria-current={active ? "page" : undefined}
                          className={`flex h-9 items-center rounded-lg px-3 text-[14px] transition-colors duration-150 ${
                            active
                              ? "bg-leaf-100 font-medium text-leaf-900"
                              : "text-stone-600 hover:bg-stone-100 hover:text-stone-900"
                          }`}
                        >
                          {p.label}
                        </Link>
                      </li>
                    );
                  })}
                </motion.ul>
              )}
            </AnimatePresence>
          </div>
        );
      })}
    </nav>
  );

  const brand = (
    <div className={`flex h-16 items-center gap-3 ${showLabels ? "px-5" : "justify-center px-0"}`}>
      <TeaLeafMark size={34} />
      {showLabels && (
        <div className="min-w-0 flex-1">
          <p className="text-[15px] leading-tight font-semibold text-stone-900">Sardar</p>
          <p className="label-mono !text-[10px] leading-tight">Cha-Bagan Ops AI</p>
        </div>
      )}
      {mobileOpen ? (
        <button
          type="button"
          onClick={onCloseMobile}
          aria-label="Close menu"
          className="grid size-8 place-items-center rounded-lg text-stone-500 hover:bg-stone-100 hover:text-stone-900"
        >
          <IconClose className="size-[18px]" />
        </button>
      ) : (
        showLabels && (
          <button
            type="button"
            onClick={onFold}
            aria-label="Fold the sidebar"
            title="Fold the sidebar"
            className="hidden size-8 place-items-center rounded-lg text-stone-400 hover:bg-stone-100 hover:text-stone-900 lg:grid"
          >
            <IconFold className="size-[18px]" />
          </button>
        )
      )}
    </div>
  );

  const body = (
    <>
      {brand}
      <div className="mt-2 flex-1 overflow-y-auto pb-4">{nav}</div>
      <div className={`border-t border-stone-200 p-3 ${showLabels ? "" : "flex justify-center"}`}>
        {showLabels ? (
          footer
        ) : (
          <button
            type="button"
            onClick={onFold}
            aria-label="Unfold the sidebar"
            title="Unfold the sidebar"
            className="grid size-9 place-items-center rounded-lg text-stone-500 hover:bg-stone-100 hover:text-stone-900"
          >
            <IconFold className="size-[18px] rotate-180" />
          </button>
        )}
      </div>
    </>
  );

  return (
    <>
      {/* Desktop rail */}
      <motion.aside
        animate={{ width: folded ? 72 : 264 }}
        transition={reduce ? { duration: 0 } : { duration: 0.22, ease: EASE }}
        className="sticky top-0 hidden h-screen shrink-0 flex-col border-r border-stone-200 bg-white lg:flex print:hidden"
      >
        {body}
      </motion.aside>

      {/* Phone drawer */}
      <AnimatePresence>
        {mobileOpen && (
          <div className="fixed inset-0 z-50 lg:hidden">
            <motion.div
              className="absolute inset-0 bg-black/40"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={onCloseMobile}
            />
            <motion.aside
              role="dialog"
              aria-modal="true"
              aria-label="Menu"
              tabIndex={-1}
              ref={drawerRef}
              className="absolute inset-y-0 left-0 flex w-[280px] flex-col bg-white shadow-xl outline-none"
              initial={reduce ? false : { x: -300 }}
              animate={{ x: 0 }}
              exit={reduce ? undefined : { x: -300 }}
              transition={{ duration: 0.22, ease: EASE }}
            >
              {body}
            </motion.aside>
          </div>
        )}
      </AnimatePresence>
    </>
  );
}
