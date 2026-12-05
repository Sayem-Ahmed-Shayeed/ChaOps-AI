// The platform page's building blocks: a status tile, its facts, a failed read and a value not measured yet.

import { Badge, type Tone } from "../../components/ui";

export function bytes(n: number | null): string {
  if (n == null) return "–";
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export const notMeasured = (v: unknown) => v === null || v === undefined || v === "not_configured";

export function Tile({
  title,
  tone,
  state,
  children,
}: {
  title: string;
  tone: Tone;
  state: string;
  children: React.ReactNode;
}) {
  return (
    <section className="rounded-[var(--radius-card)] border border-line bg-white">
      <header className="flex items-center justify-between gap-2 px-6 pt-5 pb-3">
        <h2 className="text-[17px] font-medium tracking-[-0.01em] text-stone-900">{title}</h2>
        <Badge tone={tone}>{state}</Badge>
      </header>
      <div className="px-5 py-4 text-sm text-stone-700">{children}</div>
    </section>
  );
}

export function Facts({ rows }: { rows: [string, React.ReactNode][] }) {
  return (
    <dl className="tabular grid grid-cols-[minmax(0,10rem)_1fr] gap-x-4 gap-y-1.5">
      {rows.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-xs leading-5 text-stone-500">{k}</dt>
          <dd className="min-w-0 break-words text-stone-800">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Failed({ what, error }: { what: string; error: string }) {
  return (
    <p className="rounded-lg bg-red-50 px-3 py-2 text-xs text-red-800">
      Could not read {what}: {error}
    </p>
  );
}

export const Unmeasured = ({ why }: { why: string }) => <span className="text-xs text-stone-500">Not measured yet: {why}</span>;
