// Where the screens get their data: the live API, or the mock incident of PLAN.md section 7.3.
// The source is chosen in the top bar and remembered in this browser. Mock data is always labelled.
// Switch DEFAULT_SOURCE to "live" once GET /api/incidents/{id} is served by the backend.

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import mockHistory from "./mocks/history-incident-a.json";
import mockIncident from "./mocks/incident-a.json";
import mockSettings from "./mocks/settings.json";
import mockSlo from "./mocks/slo.json";
import mockTrajectories from "./mocks/trajectory-incident-a.json";
import type { AgentStep, HistoryEvent, IncidentDetail, IncidentSummary, Settings, SloConfig } from "./types";

export type DataSource = "mock" | "live";

const DEFAULT_SOURCE: DataSource = "mock";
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
