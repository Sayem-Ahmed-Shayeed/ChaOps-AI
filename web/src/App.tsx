import { useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import { api, getIdentity, setIdentity, type Role } from "./api";
import { Empty, ErrorBox, Loading } from "./components/ui";
import { type DataSource, initialSource, saveSource, SourceContext } from "./data";
import { bstTime } from "./format";
import { IncidentBoard } from "./pages/IncidentBoard";
import { IncidentPage } from "./pages/IncidentPage";
import type { ScenarioInfo } from "./types";

// The app shell: brand, navigation, data source, API status, BST clock and the role switcher.

const ROLES: { id: Role; label: string }[] = [
  { id: "sre", label: "SRE on call" },
  { id: "platform_engineer", label: "Platform engineer" },
  { id: "service_owner", label: "Service owner" },
  { id: "manager", label: "Engineering manager" },
  { id: "auto_agent", label: "Auto-agent" },
];

const PAGES = [
  { path: "/", label: "Incidents" },
  { path: "/scenarios", label: "Scenarios" },
  { path: "/settings", label: "Settings" },
  { path: "/platform", label: "Platform health" },
  { path: "/judge", label: "Judge mode" },
  { path: "/scorecard", label: "Scorecard" },
];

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

function useNow(ms: number): string {
  const [now, setNow] = useState(() => new Date().toISOString());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date().toISOString()), ms);
    return () => clearInterval(timer);
  }, [ms]);
  return now;
}

function TeaLeaf() {
  return (
    <svg viewBox="0 0 32 32" className="size-8" aria-hidden>
      <path d="M6 26C6 13 14 5 27 5c0 13-8 21-21 21z" fill="#5f9e67" />
      <path d="M6 26C11 19 16 14 23 9" stroke="#dcebdc" strokeWidth="1.6" fill="none" strokeLinecap="round" />
    </svg>
  );
}

function Placeholder({ title, note }: { title: string; note: string }) {
  return <Empty title={title}>{note}</Empty>;
}

function ScenarioList() {
  const [items, setItems] = useState<ScenarioInfo[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    api<ScenarioInfo[]>("/scenarios").then(setItems).catch(setError);
  }, []);
  if (error) return <ErrorBox error={error} />;
  if (!items) return <Loading what="scenarios" />;
  return (
    <section className="rounded-xl border border-stone-200 bg-white p-6 shadow-sm">
      <h1 className="font-display text-2xl text-leaf-950">Scenarios found in fixtures/</h1>
      <ul className="mt-3 divide-y divide-stone-100 text-sm">
        {items.map((s) => (
          <li key={s.path} className="flex justify-between gap-4 py-2">
            <span className="font-mono">{s.id}</span>
            <span className="flex-1 text-stone-700">{s.title ?? ""}</span>
            <span className="text-stone-500">{s.reading ?? s.part}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function App() {
  const apiUp = useApiHealth();
  const now = useNow(15000);
  const [role, setRole] = useState<Role>(getIdentity().role);
  const [source, setSource] = useState<DataSource>(initialSource);

  const changeRole = (next: Role) => {
    setIdentity(`demo.${next}`, next);
    setRole(next);
  };
  const changeSource = (next: DataSource) => {
    saveSource(next);
    setSource(next);
  };

  return (
    <SourceContext.Provider value={source}>
      <div className="min-h-screen text-stone-900">
        <header className="bg-leaf-900 text-leaf-50">
          <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-6 gap-y-2 px-6 py-3">
            <div className="flex items-center gap-2">
              <TeaLeaf />
              <div>
                <p className="font-display text-xl leading-none text-white">Sardar</p>
                <p className="text-[11px] tracking-wide text-leaf-300">CHA-BAGAN OPS AI</p>
              </div>
            </div>
            <nav className="flex flex-1 flex-wrap gap-0.5 text-sm">
              {PAGES.map((p) => (
                <NavLink
                  key={p.path}
                  to={p.path}
                  end={p.path === "/"}
                  className={({ isActive }) =>
                    `rounded-md px-2 py-1.5 whitespace-nowrap ${isActive ? "bg-leaf-700 font-medium text-white" : "text-leaf-200 hover:bg-leaf-800"}`
                  }
                >
                  {p.label}
                </NavLink>
              ))}
            </nav>
            <div className="flex flex-wrap items-center gap-3 text-xs">
              <span className="tabular text-leaf-200">{bstTime(now)}</span>
              <span className="flex items-center gap-1.5 text-leaf-200">
                <span
                  className={`size-2 rounded-full ${apiUp === null ? "bg-stone-400" : apiUp ? "bg-leaf-400" : "bg-red-400"}`}
                />
                API {apiUp === null ? "checking" : apiUp ? "up" : "down"}
              </span>
              <div className="flex overflow-hidden rounded-md ring-1 ring-leaf-700" role="group" aria-label="Data source">
                {(["mock", "live"] as DataSource[]).map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => changeSource(s)}
                    className={`px-2 py-1 ${source === s ? "bg-chai-500 text-white" : "text-leaf-200 hover:bg-leaf-800"}`}
                  >
                    {s === "mock" ? "Mock" : "Live"}
                  </button>
                ))}
              </div>
              <label className="flex items-center gap-1.5 text-leaf-200">
                Acting as
                <select
                  className="rounded-md bg-leaf-800 px-2 py-1 text-sm text-white ring-1 ring-leaf-700"
                  value={role}
                  onChange={(e) => changeRole(e.target.value as Role)}
                >
                  {ROLES.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.label}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          </div>
        </header>
        <main className="mx-auto max-w-7xl px-6 py-8">
          <Routes>
            <Route path="/" element={<IncidentBoard />} />
            <Route path="/incidents/:id" element={<IncidentPage />} />
            <Route path="/scenarios" element={<ScenarioList />} />
            <Route path="/settings" element={<Placeholder title="Settings" note="SLO, exclusions, ladder, reading, autonomy, kill switch" />} />
            <Route path="/platform" element={<Placeholder title="Platform health" note="API copies, worker, queue, AI breaker, alerts" />} />
            <Route path="/judge" element={<Placeholder title="Judge mode" note="New seed, edit a commit, inject text, advance the clock" />} />
            <Route path="/scorecard" element={<Placeholder title="Scorecard" note="Every scenario against the expected answers" />} />
            <Route path="*" element={<Placeholder title="Not found" note="This page does not exist." />} />
          </Routes>
        </main>
      </div>
    </SourceContext.Provider>
  );
}
