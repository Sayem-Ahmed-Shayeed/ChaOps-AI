import { useEffect, useState } from "react";
import { Route, Routes } from "react-router-dom";
import { api, getIdentity, setIdentity, type Role } from "./api";
import { IconMenu, IconMoon, IconSun } from "./components/icons";
import { Sidebar } from "./components/Sidebar";
import { Empty } from "./components/ui";
import { type DataSource, initialSource, saveSource, SourceContext, useAsync } from "./data";
import { bstTime } from "./format";
import { type Lang, LanguageContext, saveLang, savedLang } from "./language";
import { loadNotifications, needsAnswer } from "./notifications";
import { useTheme } from "./theme";
import { CliPage } from "./pages/CliPage";
import { IncidentBoard } from "./pages/IncidentBoard";
import { IncidentPage } from "./pages/IncidentPage";
import { JudgePage } from "./pages/JudgePage";
import { MessagesPage } from "./pages/messages/MessagesPage";
import { PlatformPage } from "./pages/PlatformPage";
import { ReportPage } from "./pages/ReportPage";
import { ScenarioRunner } from "./pages/ScenarioRunner";
import { ScorecardPage } from "./pages/ScorecardPage";
import { SettingsPage } from "./pages/SettingsPage";

// The app shell: the sidebar, a slim top bar (data source, language, API status, BST clock, light or dark) and the role
// switcher at the foot of the sidebar.

const ROLES: { id: Role; label: string; initials: string }[] = [
  { id: "sre", label: "SRE on call", initials: "SR" },
  { id: "platform_engineer", label: "Platform engineer", initials: "PE" },
  { id: "service_owner", label: "Service owner", initials: "SO" },
  { id: "manager", label: "Engineering manager", initials: "EM" },
  { id: "auto_agent", label: "Auto-agent", initials: "AA" },
];

const FOLD_KEY = "sardar.sidebar.folded";

function useApiHealth(): boolean | null {
  const [up, setUp] = useState<boolean | null>(null);
  useEffect(() => {
    let alive = true;
    const check = () => {
      api<{ status: string }>("/health")
        .then(() => alive && setUp(true))
        .catch(() => alive && setUp(false));
    };
    check();
    const timer = setInterval(check, 5000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, []);
  return up;
}

/** Messages that still wait for a person's answer, for the count beside "Messages". Live data only. */
function useUnanswered(source: DataSource): number {
  const live = source === "live";
  const load = () => (live ? loadNotifications() : Promise.resolve([]));
  const list = useAsync(load, `unanswered-${source}`, live ? 10000 : undefined);
  return (list.data ?? []).filter(needsAnswer).length;
}

function useNow(ms: number): string {
  const [now, setNow] = useState(() => new Date().toISOString());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date().toISOString()), ms);
    return () => clearInterval(timer);
  }, [ms]);
  return now;
}

function Placeholder({ title, note }: { title: string; note: string }) {
  return <Empty title={title}>{note}</Empty>;
}

/** Two or more choices on a soft track, the chosen one a white pill. */
function Segmented<T extends string>({
  label,
  value,
  options,
  onChange,
  title,
}: {
  label: string;
  value: T;
  options: { id: T; label: string }[];
  onChange: (v: T) => void;
  title?: string;
}) {
  return (
    <div className="flex rounded-full bg-stone-100 p-0.5" role="group" aria-label={label} title={title}>
      {options.map((o) => (
        <button
          key={o.id}
          type="button"
          onClick={() => onChange(o.id)}
          aria-pressed={value === o.id}
          className={`rounded-full px-3 py-1 text-[13px] transition-colors duration-150 ${
            value === o.id ? "bg-white font-medium text-stone-900 shadow-[0_1px_2px_rgba(16,24,20,0.08)]" : "text-stone-500 hover:text-stone-800"
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export default function App() {
  const apiUp = useApiHealth();
  const now = useNow(15000);
  const [role, setRole] = useState<Role>(getIdentity().role);
  const [source, setSource] = useState<DataSource>(initialSource);
  const unanswered = useUnanswered(source);
  const [lang, setLangState] = useState<Lang>(() => savedLang() ?? "en");
  const [folded, setFolded] = useState(() => localStorage.getItem(FOLD_KEY) === "1");
  const [mobileOpen, setMobileOpen] = useState(false);
  const [theme, toggleTheme] = useTheme();

  const setLang = (next: Lang) => {
    saveLang(next);
    setLangState(next);
  };
  // Until this browser picks a language, the platform's language setting decides.
  useEffect(() => {
    if (savedLang() || source !== "live") return;
    api<{ language?: Lang }>("/settings")
      .then((s) => s.language === "bn" && setLangState("bn"))
      .catch(() => {});
  }, [source]);

  const changeRole = (next: Role) => {
    setIdentity(`demo.${next}`, next);
    setRole(next);
  };
  const changeSource = (next: DataSource) => {
    saveSource(next);
    setSource(next);
  };
  const toggleFold = () => {
    setFolded((f) => {
      localStorage.setItem(FOLD_KEY, f ? "0" : "1");
      return !f;
    });
  };

  const current = ROLES.find((r) => r.id === role) ?? ROLES[0];

  const roleSwitcher = (
    <label className="flex items-center gap-3 rounded-xl px-2 py-1.5 hover:bg-stone-50">
      <span className="grid size-9 shrink-0 place-items-center rounded-full bg-leaf-100 text-[12px] font-semibold text-leaf-900">
        {current.initials}
      </span>
      <span className="min-w-0 flex-1">
        <span className="label-mono block !text-[10px]">Acting as</span>
        <select
          className="-ml-1 w-full cursor-pointer truncate rounded-md bg-transparent py-0.5 pr-1 text-[14px] font-medium text-stone-900"
          value={role}
          onChange={(e) => changeRole(e.target.value as Role)}
        >
          {ROLES.map((r) => (
            <option key={r.id} value={r.id}>
              {r.label}
            </option>
          ))}
        </select>
      </span>
    </label>
  );

  return (
    <SourceContext.Provider value={source}>
      <LanguageContext.Provider value={{ lang, setLang }}>
        <div className="flex min-h-screen text-stone-900">
          <Sidebar
            folded={folded}
            onFold={toggleFold}
            mobileOpen={mobileOpen}
            onCloseMobile={() => setMobileOpen(false)}
            footer={roleSwitcher}
            badges={{ "/messages": unanswered }}
          />

          <div className="flex min-w-0 flex-1 flex-col">
            <header className="sticky top-0 z-30 border-b border-stone-200/80 bg-paper/85 backdrop-blur print:hidden">
              <div className="mx-auto flex h-16 max-w-[1440px] items-center gap-2 px-4 sm:gap-3 sm:px-8">
                <button
                  type="button"
                  onClick={() => setMobileOpen(true)}
                  aria-label="Open menu"
                  className="grid size-9 place-items-center rounded-lg text-stone-600 hover:bg-white lg:hidden"
                >
                  <IconMenu />
                </button>

                <div className="flex min-w-0 shrink-0 items-center gap-2.5 rounded-full border border-stone-200 bg-white p-1 sm:pl-1.5">
                  <span className="hidden size-7 place-items-center rounded-full bg-stone-100 text-[12px] font-semibold text-stone-700 sm:grid">
                    C
                  </span>
                  <span className="hidden truncate text-[14px] font-medium text-stone-900 sm:inline">Cha-Bagan mesh</span>
                  <Segmented<DataSource>
                    label="Data source"
                    value={source}
                    onChange={changeSource}
                    options={[
                      { id: "mock", label: "Mock" },
                      { id: "live", label: "Live" },
                    ]}
                  />
                </div>

                <div className="ml-auto flex items-center gap-2 sm:gap-3">
                  <span className="label-mono hidden !text-[12px] !text-stone-600 md:inline tabular">{bstTime(now)}</span>
                  <span
                    className="hidden items-center gap-2 rounded-full border border-stone-200 bg-white px-3 py-1.5 text-[13px] text-stone-700 sm:flex"
                    title="The API on port 8001"
                  >
                    <span
                      className={`size-2 rounded-full ${apiUp === null ? "bg-stone-300" : apiUp ? "bg-leaf-500" : "bg-red-500"}`}
                    />
                    API {apiUp === null ? "checking" : apiUp ? "up" : "down"}
                  </span>
                  <Segmented<Lang>
                    label="Language"
                    title="The language of Sardar's explanation and report"
                    value={lang}
                    onChange={setLang}
                    options={[
                      { id: "en", label: "EN" },
                      { id: "bn", label: "বাংলা" },
                    ]}
                  />
                  <button
                    type="button"
                    onClick={toggleTheme}
                    aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
                    title={theme === "dark" ? "Light mode" : "Dark mode"}
                    className="grid size-9 shrink-0 place-items-center rounded-full border border-stone-200 bg-white text-stone-700 transition-colors duration-150 hover:bg-stone-50 hover:text-stone-950"
                  >
                    {theme === "dark" ? <IconSun className="size-[17px]" /> : <IconMoon className="size-[17px]" />}
                  </button>
                  <span
                    className="hidden size-9 place-items-center rounded-full bg-leaf-100 text-[12px] font-semibold text-leaf-900 sm:grid lg:hidden"
                    title={`Acting as ${current.label}`}
                  >
                    {current.initials}
                  </span>
                </div>
              </div>
            </header>

            <main className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-8 sm:px-8 print:max-w-none print:p-0">
              <Routes>
                <Route path="/" element={<IncidentBoard />} />
                <Route path="/incidents/:id" element={<IncidentPage />} />
                <Route path="/incidents/:id/report" element={<ReportPage />} />
                <Route path="/scenarios" element={<ScenarioRunner />} />
                <Route path="/messages" element={<MessagesPage />} />
                <Route path="/settings" element={<SettingsPage />} />
                <Route path="/platform" element={<PlatformPage />} />
                <Route path="/judge" element={<JudgePage />} />
                <Route path="/scorecard" element={<ScorecardPage />} />
                <Route path="/cli" element={<CliPage />} />
                <Route path="*" element={<Placeholder title="Not found" note="This page does not exist." />} />
              </Routes>
            </main>
          </div>
        </div>
      </LanguageContext.Provider>
    </SourceContext.Provider>
  );
}
