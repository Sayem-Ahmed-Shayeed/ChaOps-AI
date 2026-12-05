// Text for the replay: the worst guardrail decision of a step, its tool call in one line, and durations.

import type { AgentStep } from "../../../types";

/** The worst guardrail decision of a step: a rejection beats a flag, a flag beats a pass. */
export function worst(step: AgentStep): { verdict: "reject" | "flag"; layer: string } | null {
  const decisions = step.guardrail_decisions ?? [];
  const hit = decisions.find((d) => d.verdict === "reject") ?? decisions.find((d) => d.verdict === "flag");
  return hit ? { verdict: hit.verdict as "reject" | "flag", layer: hit.layer } : null;
}

function plainValue(v: unknown): string {
  return typeof v === "string" || typeof v === "number" || typeof v === "boolean" ? String(v) : JSON.stringify(v);
}

/** One line for the tool call, like query_logs(service=payments-api, contains=503). */
export function callText(step: AgentStep): string {
  if (!step.tool) return "No tool call";
  const args = Object.entries(step.arguments ?? {})
    .filter(([, v]) => v !== null && v !== undefined)
    .map(([k, v]) => `${k}=${plainValue(v)}`);
  const text = `${step.tool}(${args.join(", ")})`;
  return text.length > 110 ? `${text.slice(0, 109)}…` : text;
}

export function seconds(ms: number): string {
  return `${(ms / 1000).toFixed(1)} s`;
}
