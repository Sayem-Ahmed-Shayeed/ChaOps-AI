import { useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import { api, getIdentity, setIdentity, type Role } from "./api";
import mockIncident from "./mocks/incident-a.json";
import type { IncidentDetail, ScenarioInfo } from "./types";

// Skeleton shell. The real screens are listed in PLAN.md section 3.2.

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
        .then(() => {
          if (alive) setUp(true);
        })
        .catch(() => {
          if (alive) setUp(false);
        });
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

function percent(rate: number | null | undefined): string {
  if (rate === null || rate === undefined) return "no data";
  return `${(rate * 100).toFixed(rate < 0.001 ? 3 : 2)}%`;
}

function Placeholder({ title, note }: { title: string; note: string }) {
  return (
    <section className="rounded-lg border border-dashed border-stone-300 bg-white p-8">
      <h2 className="text-lg font-semibold text-stone-900">{title}</h2>
      <p className="mt-2 text-sm text-stone-600">{note}</p>
    </section>
  );
}

function IncidentPreview() {
  // Mock from PLAN.md section 7.3 until GET /api/incidents/{id} is live.
  const incident = mockIncident as unknown as IncidentDetail;
  const cause = incident.attribution?.cause;
  return (
    <section className="rounded-lg border border-stone-200 bg-white p-6">
      <p className="text-xs font-medium uppercase tracking-wide text-amber-700">Mock data (PLAN.md 7.3)</p>
      <h2 className="mt-1 text-xl font-semibold text-stone-900">{incident.summary}</h2>
      <dl className="mt-4 grid grid-cols-2 gap-4 text-sm md:grid-cols-4">
        <div>
          <dt className="text-stone-500">Severity</dt>
          <dd className="font-medium">{incident.severity.level}</dd>
        </div>
        <div>
          <dt className="text-stone-500">Status</dt>
          <dd className="font-medium">{incident.status}</dd>
        </div>
        <div>
          <dt className="text-stone-500">User-visible error rate</dt>
          <dd className="font-medium">{percent(incident.indicator?.user_visible.error_rate)}</dd>
        </div>
        <div>
          <dt className="text-stone-500">Burn rate</dt>
          <dd className="font-medium">{incident.burn?.single_window.burn ?? "n/a"}x</dd>
        </div>
      </dl>
      {cause && (
        <p className="mt-4 text-sm text-stone-700">
          Cause: <span className="font-mono">{cause.object_kind}/{cause.object_name}</span>, field{" "}
          <span className="font-mono">{cause.field}</span> changed {cause.previous_value} to {cause.current_value} in
          commit <span className="font-mono">{cause.change_event}</span>.
        </p>
      )}
    </section>
  );
}

function ScenarioList() {
  const [items, setItems] = useState<ScenarioInfo[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<ScenarioInfo[]>("/scenarios")
      .then(setItems)
      .catch((e: Error) => setError(e.message));
  }, []);
  if (error) return <Placeholder title="Scenarios" note={`The API is not reachable: ${error}. Start it with "make api".`} />;
  if (!items) return <Placeholder title="Scenarios" note="Loading" />;
  return (
    <section className="rounded-lg border border-stone-200 bg-white p-6">
      <h2 className="text-lg font-semibold text-stone-900">Scenarios found in fixtures/</h2>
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
  const [role, setRole] = useState<Role>(getIdentity().role);

  const changeRole = (next: Role) => {
    setIdentity(`demo.${next}`, next);
    setRole(next);
  };

  return (
    <div className="min-h-screen bg-stone-50 text-stone-900">
      <header className="border-b border-stone-200 bg-white">
        <div className="mx-auto flex max-w-6xl items-center gap-6 px-6 py-3">
          <div>
            <p className="text-lg font-semibold text-emerald-800">Sardar</p>
            <p className="text-xs text-stone-500">CHA-BAGAN OPS AI</p>
          </div>
          <nav className="flex flex-1 gap-4 text-sm">
            {PAGES.map((p) => (
              <NavLink
                key={p.path}
                to={p.path}
                end={p.path === "/"}
                className={({ isActive }) => (isActive ? "font-semibold text-emerald-800" : "text-stone-600")}
              >
                {p.label}
              </NavLink>
            ))}
          </nav>
          <span className="text-xs text-stone-500">
            API: {apiUp === null ? "checking" : apiUp ? "up" : "down"}
          </span>
          <label className="text-xs text-stone-500">
            Role{" "}
            <select
              className="rounded border border-stone-300 bg-white px-2 py-1 text-sm text-stone-900"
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
      </header>
      <main className="mx-auto max-w-6xl space-y-6 px-6 py-8">
        <Routes>
          <Route path="/" element={<IncidentPreview />} />
          <Route path="/incidents/:id" element={<Placeholder title="Incident page" note="PLAN.md section 3.2" />} />
          <Route path="/scenarios" element={<ScenarioList />} />
          <Route path="/settings" element={<Placeholder title="Settings" note="SLO, exclusions, ladder, reading, autonomy, kill switch" />} />
          <Route path="/platform" element={<Placeholder title="Platform health" note="API copies, worker, queue, AI breaker, alerts" />} />
          <Route path="/judge" element={<Placeholder title="Judge mode" note="New seed, edit a commit, inject text, advance the clock" />} />
          <Route path="/scorecard" element={<Placeholder title="Scorecard" note="Every scenario against the expected answers" />} />
          <Route path="*" element={<Placeholder title="Not found" note="This page does not exist." />} />
        </Routes>
      </main>
    </div>
  );
}
