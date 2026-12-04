// Small building blocks shared by every screen.

import type { ReactNode } from "react";
import { ApiError } from "../api";
import { words } from "../format";
import type { HonestyLabel, IncidentStatus, SeverityLevel } from "../types";

export type Tone = "leaf" | "chai" | "red" | "amber" | "sky" | "violet" | "stone";

// Full class names so Tailwind generates them.
const TONES: Record<Tone, string> = {
  leaf: "bg-leaf-100 text-leaf-800 ring-leaf-300",
  chai: "bg-chai-100 text-chai-800 ring-chai-300",
  red: "bg-red-100 text-red-800 ring-red-300",
  amber: "bg-amber-100 text-amber-900 ring-amber-300",
  sky: "bg-sky-100 text-sky-800 ring-sky-300",
  violet: "bg-violet-100 text-violet-800 ring-violet-300",
  stone: "bg-stone-100 text-stone-700 ring-stone-300",
};

export function Badge({ tone = "stone", children, title }: { tone?: Tone; children: ReactNode; title?: string }) {
  return (
    <span
      title={title}
      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${TONES[tone]}`}
    >
      {children}
    </span>
  );
}

const SEVERITY_TONE: Record<SeverityLevel, Tone> = {
  "SEV-1": "red",
  "SEV-2": "amber",
  "SEV-3": "sky",
  UNATTRIBUTED: "violet",
};

export function SeverityBadge({ level, reason }: { level: SeverityLevel; reason?: string }) {
  return (
    <Badge tone={SEVERITY_TONE[level] ?? "stone"} title={reason}>
      <span className="font-semibold">{level}</span>
    </Badge>
  );
}

const STATUS_TONE: Partial<Record<IncidentStatus, Tone>> = {
  AWAITING_APPROVAL: "amber",
  NEEDS_REVIEW: "violet",
  ESCALATED: "red",
  RESOLVED: "leaf",
  EXECUTING: "sky",
  VERIFYING: "sky",
};

export function StatusPill({ status }: { status: IncidentStatus }) {
  return <Badge tone={STATUS_TONE[status] ?? "stone"}>{words(status)}</Badge>;
}

const HONESTY_HELP: Record<HonestyLabel, string> = {
  measured: "Computed from the scenario's own data",
  implemented: "Produced by code that runs today",
  simulated: "Produced by our simulated cluster, not a real one",
  proposed: "A suggestion that has not been applied",
};

/** Honesty label: says whether a result is measured, implemented, simulated or proposed. */
export function HonestyChip({ label }: { label: HonestyLabel | undefined }) {
  if (!label) return null;
  const tone: Tone = label === "simulated" ? "chai" : label === "proposed" ? "violet" : "leaf";
  return (
    <Badge tone={tone} title={HONESTY_HELP[label]}>
      {label}
    </Badge>
  );
}

export function Card({
  step,
  title,
  aside,
  children,
}: {
  step?: string;
  title: string;
  aside?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="rounded-xl border border-stone-200 bg-white shadow-sm">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-stone-100 px-5 py-3">
        <h2 className="flex items-baseline gap-2 font-display text-lg text-leaf-900">
          {step && <span className="font-sans text-xs font-semibold tracking-wide text-chai-600 uppercase">{step}</span>}
          {title}
        </h2>
        {aside && <div className="flex flex-wrap items-center gap-2">{aside}</div>}
      </header>
      <div className="px-5 py-4">{children}</div>
    </section>
  );
}

/** A clickable evidence ID. Opens the exact record behind it. */
export function EvidenceChip({ id, onOpen }: { id: string; onOpen?: (id: string) => void }) {
  return (
    <button
      type="button"
      onClick={() => onOpen?.(id)}
      className="rounded border border-leaf-200 bg-leaf-50 px-1.5 py-0.5 font-mono text-xs text-leaf-800 hover:border-leaf-400 hover:bg-leaf-100"
      title={`Open evidence ${id}`}
    >
      {id}
    </button>
  );
}

/** Shows an API error with its own code, message and detail (PLAN.md 7.2). */
export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  let code = "ERROR";
  let message = "Something went wrong";
  let detail = "";
  if (error instanceof ApiError) {
    code = error.body.error;
    message = error.body.message;
    detail = error.body.detail;
    if (error.status >= 500 && code === "UNKNOWN") {
      message = "The API is not reachable";
      detail = 'Start it with "make api" (port 8001), or switch the data source to Mock in the top bar.';
    }
  } else if (error instanceof Error) {
    message = error.message;
  }
  return (
    <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm">
      <p className="font-medium text-red-900">
        <span className="mr-2 font-mono text-xs text-red-700">{code}</span>
        {message}
      </p>
      {detail && <p className="mt-1 text-red-800">{detail}</p>}
      {onRetry && (
        <button type="button" onClick={onRetry} className="mt-2 text-xs font-medium text-red-900 underline">
          Try again
        </button>
      )}
    </div>
  );
}

export function Loading({ what }: { what: string }) {
  return (
    <div className="flex items-center gap-3 rounded-lg border border-stone-200 bg-white px-4 py-6 text-sm text-stone-600">
      <span className="size-2 animate-pulse rounded-full bg-leaf-500" />
      Loading {what}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-xl border border-dashed border-stone-300 bg-white/60 px-6 py-10 text-center">
      <p className="font-display text-lg text-leaf-900">{title}</p>
      {children && <div className="mt-2 text-sm text-stone-600">{children}</div>}
    </div>
  );
}

/** The banner shown on every screen that renders mock data. */
export function MockBanner() {
  return (
    <p className="rounded-lg border border-chai-200 bg-chai-50 px-4 py-2 text-sm text-chai-800">
      <span className="font-semibold">Mock data.</span> This is the scenario A example from PLAN.md section 7.3. Switch
      the data source to Live in the top bar once the API serves incidents.
    </p>
  );
}

/** A label and value pair in a definition grid. */
export function Stat({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <div>
      <dt className="text-xs text-stone-500" title={hint}>
        {label}
      </dt>
      <dd className="tabular mt-0.5 text-sm font-medium text-stone-900">{children}</dd>
    </div>
  );
}
