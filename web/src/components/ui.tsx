// Small building blocks shared by every screen.

import type { ReactNode } from "react";
import { ApiError } from "../api";
import { words } from "../format";
import type { HonestyLabel, IncidentStatus, SeverityLevel } from "../types";
import { ShimmerText } from "./motion/shimmer-text";

export type Tone = "leaf" | "chai" | "red" | "amber" | "sky" | "violet" | "stone";

// Full class names so Tailwind generates them.
const TONES: Record<Tone, string> = {
  leaf: "bg-leaf-100 text-leaf-800",
  chai: "bg-chai-100 text-chai-800",
  red: "bg-red-50 text-red-700",
  amber: "bg-amber-50 text-amber-800",
  sky: "bg-sky-50 text-sky-800",
  violet: "bg-violet-50 text-violet-800",
  stone: "bg-stone-100 text-stone-700",
};

export function Badge({ tone = "stone", children, title }: { tone?: Tone; children: ReactNode; title?: string }) {
  return (
    <span
      title={title}
      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[12px] font-medium max-w-full [overflow-wrap:anywhere] ${TONES[tone]}`}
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

/** `label` and `tone` replace the status's own words where the page knows more (approved, not run yet). */
export function StatusPill({ status, label, tone }: { status: IncidentStatus; label?: string; tone?: Tone }) {
  return <Badge tone={tone ?? STATUS_TONE[status] ?? "stone"}>{label ?? words(status)}</Badge>;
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
  id,
}: {
  step?: string;
  title: string;
  aside?: ReactNode;
  children: ReactNode;
  /** An anchor, so the "Your move" panel can link down to the full detail. */
  id?: string;
}) {
  return (
    <section id={id} className="scroll-mt-24 rounded-[var(--radius-card)] border border-line bg-white">
      <header className="flex flex-wrap items-center justify-between gap-2 px-6 pt-5">
        <h2 className="flex items-baseline gap-2.5 text-[17px] font-medium tracking-[-0.01em] text-stone-900">
          {step && <span className="label-mono !text-chai-600">{step}</span>}
          {title}
        </h2>
        {aside && <div className="flex flex-wrap items-center gap-2">{aside}</div>}
      </header>
      <div className="px-6 pt-4 pb-6">{children}</div>
    </section>
  );
}

/** A clickable evidence ID. Opens the exact record behind it. */
export function EvidenceChip({ id, onOpen }: { id: string; onOpen?: (id: string) => void }) {
  return (
    <button
      type="button"
      onClick={() => onOpen?.(id)}
      className="rounded-md border border-leaf-200 bg-leaf-50 px-1.5 py-0.5 font-mono text-[12px] text-leaf-800 transition-colors duration-150 hover:border-leaf-400 hover:bg-leaf-100"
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
    <div role="alert" className="rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm">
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
    <div className="flex items-center gap-3 rounded-[var(--radius-card)] border border-line bg-white px-6 py-6 text-sm">
      <span className="size-2 animate-pulse rounded-full bg-leaf-500" />
      <ShimmerText text={`Loading ${what}`} />
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-[var(--radius-card)] border border-dashed border-stone-300 bg-white/70 px-6 py-12 text-center">
      <p className="text-[17px] font-medium text-stone-900">{title}</p>
      {children && <div className="mt-2 text-sm text-stone-600">{children}</div>}
    </div>
  );
}

/** The banner shown on every screen that renders mock data. */
export function MockBanner() {
  return (
    <p className="flex flex-wrap items-center gap-x-2 rounded-full border border-chai-200 bg-chai-50 px-4 py-2 text-[13px] text-chai-800">
      <span className="size-1.5 rounded-full bg-chai-500" aria-hidden />
      <span className="font-semibold">Mock data.</span> This is the scenario A example from PLAN.md section 7.3. Switch
      the data source to Live in the top bar once the API serves incidents.
    </p>
  );
}

/** A label and value pair in a definition grid. */
export function Stat({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <div>
      <dt className="text-[12px] text-stone-500" title={hint}>
        {label}
      </dt>
      <dd className="tabular mt-1 text-sm font-medium text-stone-900">{children}</dd>
    </div>
  );
}

/** A page's opening: a mono date line, a big title, one line of context and the page's main actions. */
export function PageHeader({
  eyebrow,
  title,
  sub,
  actions,
}: {
  eyebrow?: ReactNode;
  title: ReactNode;
  sub?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        {eyebrow && <p className="label-mono tabular !text-[12px]">{eyebrow}</p>}
        <h1 className="mt-1.5 text-[34px] leading-[1.1] font-medium tracking-[-0.025em] text-stone-950 sm:text-[44px]">
          {title}
        </h1>
        {sub && <p className="mt-2 max-w-2xl text-[15px] text-stone-600">{sub}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

/** The dark pine call to action, a pill like the reference's "Report an incident". */
export const PRIMARY_BUTTON =
  "inline-flex items-center gap-2 rounded-full bg-leaf-900 px-5 py-2.5 text-[14px] font-medium text-white transition-colors duration-150 hover:bg-leaf-800 disabled:opacity-50";
export const SECONDARY_BUTTON =
  "inline-flex items-center gap-2 rounded-full border border-stone-200 bg-white px-4 py-2 text-[14px] font-medium text-stone-800 transition-colors duration-150 hover:bg-stone-50 disabled:opacity-50";

/** Where a decision used to sit inside a card: it now lives in the "Your move" panel at the top of the page. */
export function DecisionAtTop({ what, tone = "leaf" }: { what: string; tone?: "leaf" | "violet" }) {
  const box = tone === "violet" ? "border-violet-200 bg-violet-50/70 text-violet-950" : "border-leaf-200 bg-leaf-50/60 text-leaf-900";
  return (
    <a
      href="#your-move"
      onClick={(e) => {
        e.preventDefault();
        document.getElementById("your-move")?.scrollIntoView({ behavior: "smooth", block: "start" });
      }}
      className={`mt-4 mb-4 flex items-center justify-between gap-3 rounded-lg border px-4 py-3 text-sm font-medium transition-colors duration-150 hover:brightness-[0.98] ${box}`}
    >
      <span>{what}: your decision is at the top of the page.</span>
      <span aria-hidden className="font-mono">↑</span>
    </a>
  );
}
