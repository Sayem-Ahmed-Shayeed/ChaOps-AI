// The platform health snapshot, shared by the Platform health page and the health column on the board.
// Reads GET /health (timed here), /ready, /platform, /settings, /incidents and /alerts. Each source can fail on
// its own.

import { api } from "./api";
import type { AlertsResponse, IncidentSummary, PlatformStatus, ReadyStatus, Settings } from "./types";

export const POLL_MS = 5000;
export const QUEUE_SLOW_S = 30;
export const QUEUE_STALLED_S = 120;
// The worker writes a heartbeat every 2 s (GET /ready shows its age).
export const BEAT_LATE_S = 10;
export const BEAT_STOPPED_S = 60;
// The API's own answer time: amber when 1 request in 20 takes longer than this (p95).
export const LATENCY_SLOW_MS = 500;

export type Result<T> = { ok: true; value: T } | { ok: false; error: string };

export interface Snapshot {
  at: string;
  roundTripMs: number | null;
  health: Result<unknown>;
  ready: Result<ReadyStatus>;
  platform: Result<PlatformStatus>;
  settings: Result<Settings>;
  incidents: Result<IncidentSummary[]>;
  alerts: Result<AlertsResponse>;
}

function settle<T>(p: PromiseSettledResult<T>): Result<T> {
  if (p.status === "fulfilled") return { ok: true, value: p.value };
  const e = p.reason as { message?: string } | undefined;
  return { ok: false, error: e?.message ?? String(p.reason) };
}

/** /ready answers 503 with its own body (not the error shape) when this copy is not ready. */
async function readReady(): Promise<ReadyStatus> {
  const res = await fetch("/api/ready");
  const body = (await res.json().catch(() => null)) as ReadyStatus | null;
  if (!body || typeof body.ready !== "boolean") throw new Error(`/ready answered ${res.status}`);
  return body;
}

export async function loadSnapshot(): Promise<Snapshot> {
  const started = performance.now();
  const timedHealth = api<unknown>("/health").then((v) => ({ v, ms: performance.now() - started }));
  const [health, ready, platform, settings, incidents, alerts] = await Promise.allSettled([
    timedHealth,
    readReady(),
    api<PlatformStatus>("/platform"),
    api<Settings>("/settings"),
    api<IncidentSummary[]>("/incidents"),
    api<AlertsResponse>("/alerts"),
  ]);
  return {
    at: new Date().toISOString(),
    roundTripMs: health.status === "fulfilled" ? Math.round(health.value.ms) : null,
    health: settle(health),
    ready: settle(ready),
    platform: settle(platform),
    settings: settle(settings),
    incidents: settle(incidents),
    alerts: settle(alerts),
  };
}

export function ms(v: number | null | undefined): string {
  if (v == null) return "–";
  return v < 10 ? `${v.toFixed(1)} ms` : `${Math.round(v)} ms`;
}

export function duration(s: number): string {
  if (s < 90) return `${Math.round(s)} s`;
  if (s < 5400) return `${Math.round(s / 60)} min`;
  return `${(s / 3600).toFixed(1)} h`;
}
