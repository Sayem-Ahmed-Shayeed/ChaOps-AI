// Where the screens get their data: the live API, or the mock incident of PLAN.md section 7.3.
// The source is chosen in the top bar and remembered in this browser. Mock data is always labelled.
// Switch DEFAULT_SOURCE to "live" once GET /api/incidents/{id} is served by the backend.

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import mockHistory from "./mocks/history-incident-a.json";
import mockIncident from "./mocks/incident-a.json";
import type { HistoryEvent, IncidentDetail, IncidentSummary } from "./types";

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
  useEffect(() => {
    let alive = true;
    const isAlive = () => alive;
    setData(undefined);
    run(false, isAlive);
    const timer = pollMs ? setInterval(() => run(true, isAlive), pollMs) : undefined;
    return () => {
      alive = false;
      if (timer) clearInterval(timer);
    };
  }, [key, tick, pollMs, run]);

  return { data, error, loading, reload: () => setTick((t) => t + 1) };
}
