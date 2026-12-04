// The incident's live panel, the dark pine signature of the redesign: how many users are hurt right now,
// the burn and budget in three numbers, and the burn-rate ladder drawn against each tier's paging line.
// Every number comes from the incident's own indicator and burn (the full tables stay in their cards).

import { burnX, count, percent } from "../../format";
import type { Burn, Indicator } from "../../types";

function minutes(window: Indicator["window"]): string | null {
  if (!window) return null;
  const ms = new Date(window.end).getTime() - new Date(window.start).getTime();
  if (!Number.isFinite(ms) || ms <= 0) return null;
  const m = Math.round(ms / 60000);
  return m >= 60 ? `${Math.round(m / 60)} h` : `${m} min`;
}

export function LivePanel({
  indicator,
  burn,
  service,
  clock,
  live,
}: {
  indicator: Indicator | null;
  burn: Burn | null;
  service: string;
  clock: string;
  live: boolean;
}) {
  const uv = indicator?.user_visible;
  const span = minutes(indicator?.window ?? null);
  const budget = burn?.budget ?? null;

  return (
    <section className="overflow-hidden rounded-[var(--radius-card)] bg-pine text-snow" aria-label="Live impact">
      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
        <div className="flex flex-col p-6 sm:p-7">
          <span className="inline-flex w-fit items-center gap-2 rounded-full border border-snow/15 px-3 py-1 font-mono text-[11.5px] tracking-[0.06em] text-snow/80 uppercase">
            <span className={`size-1.5 rounded-full ${live ? "bg-bud" : "bg-ochre"}`} />
            {live ? "Live" : "Mock"} · {service} · {clock.replace(" BST", "")}
          </span>

          {indicator == null || uv == null || indicator.no_data ? (
            <p className="mt-6 text-[22px] leading-snug font-medium text-snow/80">
              {indicator?.no_data ? "No data in the window. Sardar cannot say users are hurt." : "Not measured yet."}
            </p>
          ) : (
            <>
              <p className="mt-6 flex items-baseline gap-2">
                <span className="tabular text-[56px] leading-none font-medium tracking-[-0.03em]">
                  {percent(uv.error_rate)}
                </span>
                <span className="font-mono text-[12px] text-snow/60">user errors</span>
              </p>
              <p className="mt-5 text-[22px] leading-[1.25] font-medium tracking-[-0.02em] text-balance">
                {count(uv.errors)} of {count(uv.total)} requests failed{span ? ` in ${span}` : ""}.
                {burn?.single_window.burn != null && (
                  <span className="text-bud">
                    {" "}
                    Burning {burnX(burn.single_window.burn)} on {burn.single_window.window}.
                  </span>
                )}
              </p>
            </>
          )}

          <dl className="mt-8 grid grid-cols-3 border-t border-snow/10 pt-5 lg:mt-auto [&>div+div]:border-l [&>div+div]:border-snow/10 [&>div+div]:pl-4">
            <div className="flex flex-col-reverse">
              <dt className="mt-1.5 text-[12.5px] text-snow/60">objective</dt>
              <dd className="tabular text-[22px] leading-none font-medium">{burn ? percent(burn.objective, 1) : "n/a"}</dd>
            </div>
            <div className="flex flex-col-reverse">
              <dt className="mt-1.5 text-[12.5px] text-snow/60">budget used</dt>
              <dd className="tabular text-[22px] leading-none font-medium">
                {budget ? percent(budget.consumed_fraction, 2) : "n/a"}
              </dd>
            </div>
            <div className="flex flex-col-reverse">
              <dt className="mt-1.5 text-[12.5px] text-snow/60">budget left</dt>
              <dd
                className={`tabular text-[22px] leading-none font-medium ${budget && budget.remaining_fraction < 0 ? "text-alarm" : ""}`}
              >
                {budget ? percent(budget.remaining_fraction, 2) : "n/a"}
              </dd>
            </div>
          </dl>
        </div>

        <div className="m-3 rounded-[16px] bg-snow/[0.06] p-5 ring-1 ring-snow/10 lg:ml-0">
          <div className="flex items-baseline justify-between gap-2">
            <p className="text-[14.5px] font-medium">Burn-rate ladder</p>
            <p className="font-mono text-[11px] text-snow/65">{burn?.page ? "pages on-call" : "no page"}</p>
          </div>
          <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-snow/60">
            <span className="flex items-center gap-1.5">
              <span className="h-1.5 w-3 rounded-full bg-bud" /> short window
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-1.5 w-3 rounded-full bg-mint" /> long window
            </span>
            <span className="flex items-center gap-1.5">
              <span className="w-3 border-t border-dashed border-alarm" /> fires at
            </span>
          </p>
          {burn ? <Ladder burn={burn} /> : <p className="mt-10 text-center text-[13px] text-snow/65">Not computed yet.</p>}
        </div>
      </div>
    </section>
  );
}

function Ladder({ burn }: { burn: Burn }) {
  const values = burn.tiers.flatMap((t) => [t.factor, t.short_burn ?? 0, t.long_burn ?? 0]);
  const max = Math.max(...values, 1) * 1.15;
  const x = (v: number) => (Math.log10(Math.max(v, 0) + 1) / Math.log10(max + 1)) * 100;

  return (
    <ul className="mt-5 space-y-4">
      {burn.tiers.map((t) => (
        <li key={t.tier} className={t.evaluable ? "" : "opacity-45"}>
          <div className="flex items-baseline justify-between gap-2 text-[12.5px]">
            <span className="text-snow/80">
              Tier {t.tier} <span className="font-mono text-snow/65">{t.long}/{t.short}</span>
            </span>
            <span className={`font-mono ${t.fired ? "text-bud" : "text-snow/60"}`}>
              {!t.evaluable ? "not evaluable" : t.fired ? `fires: ${t.action}` : "does not fire"}
            </span>
          </div>
          <div className="relative mt-1.5 space-y-1">
            <div className="h-1.5 rounded-full bg-snow/10">
              {t.evaluable && t.short_burn != null && (
                <div className="h-full rounded-full bg-bud" style={{ width: `${Math.max(x(t.short_burn), 1.5)}%` }} />
              )}
            </div>
            <div className="h-1.5 rounded-full bg-snow/10">
              {t.evaluable && t.long_burn != null && (
                <div className="h-full rounded-full bg-mint" style={{ width: `${Math.max(x(t.long_burn), 1.5)}%` }} />
              )}
            </div>
            <span
              className="absolute -inset-y-0.5 border-l border-dashed border-alarm"
              style={{ left: `${x(t.factor)}%` }}
              title={`Fires at ${burnX(t.factor)}`}
              aria-hidden
            />
          </div>
        </li>
      ))}
      <li className="flex justify-between pt-1 font-mono text-[10.5px] text-snow/65" aria-hidden>
        <span>0x</span>
        <span>log scale</span>
        <span>{burnX(Math.round(max))}</span>
      </li>
    </ul>
  );
}
