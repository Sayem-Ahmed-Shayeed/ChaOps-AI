// Where the screens get their data: the live API, or the mock incident of PLAN.md section 7.3.
// The source is chosen in the top bar and remembered in this browser. Mock data is always labelled.
// Live is the default since the backend serves GET /api/incidents and GET /api/incidents/{id}.

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import mockHistory from "./mocks/history-incident-a.json";
import mockIncident from "./mocks/incident-a.json";
import mockSettings from "./mocks/settings.json";
import mockSlo from "./mocks/slo.json";
import mockTrajectories from "./mocks/trajectory-incident-a.json";
import type {
  AgentStep,
  HistoryEvent,
  IncidentDetail,
  IncidentSummary,
  ObservationPage,
  ObservationQuery,
  Settings,
  SloConfig,
} from "./types";

export type DataSource = "mock" | "live";

const DEFAULT_SOURCE: DataSource = "live";
const STORAGE_KEY = "chaops.dataSource";

export function initialSource(): DataSource {
  const saved = typeof localStorage === "undefined" ? null : localStorage.getItem(STORAGE_KEY);
  return saved === "mock" || saved === "live" ? saved : DEFAULT_SOURCE;
}

export function saveSource(source: DataSource): void {
  localStorage.setItem(STORAGE_KEY, source);
}

export const SourceContext = createContext<DataSource>(DEFAULT_SOURCE);

export function useSource(): DataSource {
  return useContext(SourceContext);
}

const MOCK_INCIDENTS: IncidentDetail[] = [mockIncident as unknown as IncidentDetail];

function mockNotFound(what: string, id: string): ApiError {
  return new ApiError(404, {
    error: "NOT_FOUND",
    message: `${what} not found`,
    detail: `The mock data only holds ${MOCK_INCIDENTS.map((i) => i.id).join(", ")}. Switch to live data for ${id}.`,
  });
}

export async function loadIncidents(source: DataSource): Promise<IncidentSummary[]> {
  if (source === "mock") return MOCK_INCIDENTS;
  return api<IncidentSummary[]>("/incidents");
}

export async function loadIncident(source: DataSource, id: string): Promise<IncidentDetail> {
  if (source === "mock") {
    const found = MOCK_INCIDENTS.find((i) => i.id === id);
    if (!found) throw mockNotFound("incident", id);
    return found;
  }
  return api<IncidentDetail>(`/incidents/${encodeURIComponent(id)}`);
}

export async function loadHistory(source: DataSource, incidentId: string): Promise<HistoryEvent[]> {
  if (source === "mock") {
    return (mockHistory as HistoryEvent[]).filter((e) => e.incident_id === incidentId);
  }
  return api<HistoryEvent[]>(`/history/${encodeURIComponent(incidentId)}`);
}

export async function loadTrajectory(source: DataSource, incidentId: string): Promise<AgentStep[]> {
  if (source === "mock") {
    const steps = (mockTrajectories as Record<string, AgentStep[]>)[incidentId];
    if (!steps) throw mockNotFound("step log", incidentId);
    return steps;
  }
  return api<AgentStep[]>(`/incidents/${encodeURIComponent(incidentId)}/trajectory`);
}

export async function loadEvidence(source: DataSource, runId: string, evidenceId: string): Promise<unknown> {
  if (source === "mock") {
    throw new ApiError(404, {
      error: "MOCK_DATA",
      message: "Evidence records come from the live API",
      detail: `In live mode this opens GET /api/evidence/${runId}/${evidenceId}.`,
    });
  }
  return api<unknown>(`/evidence/${encodeURIComponent(runId)}/${encodeURIComponent(evidenceId)}`);
}

export async function loadObservations(
  source: DataSource,
  runId: string,
  query: ObservationQuery,
  limit: number,
  offset: number,
): Promise<ObservationPage> {
  if (source === "mock") return mockObservations(runId, query, limit, offset);
  const params = new URLSearchParams({ run_id: runId, kind: query.kind, limit: String(limit), offset: String(offset) });
  if (query.rule) params.set("rule", query.rule);
  if (query.outcome) params.set("outcome", query.outcome);
  // PLAN.md 7.1 says "a page of records" without fixing the shape, so accept a bare list or a wrapped one.
  const raw = await api<unknown>(`/observations?${params}`);
  if (Array.isArray(raw)) return { items: raw as Record<string, unknown>[], total: null, limit, offset };
  const page = (raw ?? {}) as Record<string, unknown>;
  const items = (page.items ?? page.records ?? page.rows ?? []) as Record<string, unknown>[];
  return { items, total: typeof page.total === "number" ? page.total : null, limit, offset };
}

/**
 * Mock request rows, made up in the browser from the mock incident's own counts, so every total matches the
 * number that was clicked. The routes come from the blast radius. Only request rows are mocked.
 */
function mockObservations(runId: string, q: ObservationQuery, limit: number, offset: number): ObservationPage {
  const inc = MOCK_INCIDENTS.find((i) => i.run_id === runId);
  const ind = inc?.indicator;
  if (!inc || !ind || q.kind !== "requests") {
    throw new ApiError(404, {
      error: "MOCK_DATA",
      message: "Only request rows are mocked",
      detail: `In live mode this opens GET /api/observations?run_id=${runId}&kind=${q.kind}.`,
    });
  }
  const counts =
    q.rule === "counted"
      ? { total: ind.user_visible.total, errors: ind.user_visible.errors }
      : q.rule
        ? (() => {
            const rule = ind.exclusions.find((e) => e.rule_id === q.rule);
            return { total: rule?.removed_requests ?? 0, errors: rule?.removed_errors ?? 0 };
          })()
        : { total: ind.raw.total, errors: ind.raw.errors };
  const total = q.outcome === "error" ? counts.errors : q.outcome === "success" ? counts.total - counts.errors : counts.total;

  // Split the matching rows across routes in proportion to the blast radius's route counts.
  const routes = inc.blast_radius?.routes.length ? inc.blast_radius.routes : [{ route: "/", requests: 1, errors: 0, error_rate: 0 }];
  const weight = (r: (typeof routes)[number]) =>
    q.outcome === "error" ? r.errors : q.outcome === "success" ? r.requests - r.errors : r.requests;
  const sum = routes.reduce((n, r) => n + weight(r), 0) || 1;
  let cumulative = 0;
  const bounds = routes.map((r) => {
    const start = Math.round((cumulative / sum) * total);
    cumulative += weight(r);
    return { route: r, start, end: Math.round((cumulative / sum) * total) };
  });

  const start = Date.parse(ind.window?.start ?? inc.opened_at);
  const end = Date.parse(ind.window?.end ?? inc.opened_at);
  const items: Record<string, unknown>[] = [];
  for (let k = offset; k < Math.min(total, offset + limit); k++) {
    const b = bounds.find((x) => k < x.end) ?? bounds[bounds.length - 1];
    const n = Math.max(1, b.end - b.start);
    const j = k - b.start;
    const errorsHere = Math.round((b.route.errors / Math.max(1, b.route.requests)) * n);
    const isError = q.outcome ? q.outcome === "error" : Math.floor(((j + 1) * errorsHere) / n) > Math.floor((j * errorsHere) / n);
    items.push({
      id: `MOCK-REQ-${String(k + 1).padStart(6, "0")}`,
      ts: new Date(start + ((j + 0.5) / n) * (end - start)).toISOString(),
      route: b.route.route,
      service: inc.service,
      outcome: isError ? "error" : "success",
      attempt_number: 1,
      is_canary: false,
      mesh_rejected: false,
      latency_ms: isError ? 1 + (k % 4) * 0.5 : 20 + ((k * 37) % 180),
      phase: "incident",
    });
  }
  return { items, total, limit, offset };
}

// Mock settings live in memory for this tab only, so the page can be tried without the API.
let mockSettingsState = structuredClone(mockSettings) as Settings;
let mockSloState = structuredClone(mockSlo) as SloConfig;

export async function loadSettings(source: DataSource): Promise<Settings> {
  if (source === "mock") return structuredClone(mockSettingsState);
  return api<Settings>("/settings");
}

export async function saveSettings(source: DataSource, next: Settings): Promise<Settings> {
  if (source === "mock") {
    mockSettingsState = structuredClone(next);
    return structuredClone(mockSettingsState);
  }
  return api<Settings>("/settings", { method: "PUT", body: next });
}

export async function loadSlo(source: DataSource): Promise<SloConfig> {
  if (source === "mock") return structuredClone(mockSloState);
  return api<SloConfig>("/slo");
}

export async function saveSlo(source: DataSource, next: SloConfig): Promise<SloConfig> {
  if (source === "mock") {
    for (const [name, svc] of Object.entries(next.services)) {
      if (!(svc.objective > 0 && svc.objective < 1)) {
        throw new ApiError(422, {
          error: "VALIDATION_ERROR",
          message: "The settings were refused. The last good settings stay active",
          detail: `slo.services.${name}.objective must be above 0 and below 1. An objective of 100% leaves no error budget and is refused`,
        });
      }
    }
    mockSloState = structuredClone(next);
    return structuredClone(mockSloState);
  }
  return api<SloConfig>("/slo", { method: "PUT", body: next });
}

export interface AsyncState<T> {
  data: T | undefined;
  error: unknown;
  loading: boolean;
  reload: () => void;
}

/**
 * Runs `load` when `key` changes. With `pollMs`, refreshes quietly in the background
 * (no loading flicker) and keeps the last good data if a refresh fails.
 */
export function useAsync<T>(load: () => Promise<T>, key: string, pollMs?: number): AsyncState<T> {
  const [data, setData] = useState<T | undefined>(undefined);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const loadRef = useRef(load);
  loadRef.current = load;

  const run = useCallback((quiet: boolean, isAlive: () => boolean) => {
    if (!quiet) setLoading(true);
    loadRef
      .current()
      .then((d) => {
        if (!isAlive()) return;
        setData(d);
        setError(null);
      })
      .catch((e: unknown) => {
        if (isAlive()) setError(e);
      })
      .finally(() => {
        if (isAlive()) setLoading(false);
      });
  }, []);

  const [tick, setTick] = useState(0);
  const lastKey = useRef<string | null>(null);
  useEffect(() => {
    let alive = true;
    const isAlive = () => alive;
    // A new key loads from scratch. A reload of the same key refreshes quietly.
    const fresh = lastKey.current !== key;
    lastKey.current = key;
    if (fresh) setData(undefined);
    run(!fresh, isAlive);
    const timer = pollMs ? setInterval(() => run(true, isAlive), pollMs) : undefined;
    return () => {
      alive = false;
      if (timer) clearInterval(timer);
    };
  }, [key, tick, pollMs, run]);

  return { data, error, loading, reload: () => setTick((t) => t + 1) };
}
