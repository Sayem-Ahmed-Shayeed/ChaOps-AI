// The burn-rate ladder and the error budget (R1). Shows the long-window assumption and the other value beside it.

import { Badge, Card, Stat } from "../../components/ui";
import { burnX, count, percent, sourceLabel, words } from "../../format";
import type { Burn, BurnTier } from "../../types";

function TierResult({ tier }: { tier: BurnTier }) {
  if (!tier.evaluable) {
    return (
      <span className="text-xs text-stone-500" title={tier.note}>
        Not evaluable{tier.note ? `: ${tier.note}` : ""}
      </span>
    );
  }
  if (tier.fired) return <Badge tone={tier.action === "page" ? "red" : "amber"}>Fires: {tier.action}</Badge>;
  return <Badge tone="leaf">Does not fire</Badge>;
}

function BurnValue({ value, factor, source }: { value?: number | null; factor: number; source?: string | null }) {
  if (value === null || value === undefined) return <span className="text-stone-400">n/a</span>;
  return (
    <span>
      <span className={value >= factor ? "font-semibold text-red-700" : "text-stone-800"}>{burnX(value)}</span>
      {source && <span className="block text-xs text-stone-500">{sourceLabel(source)}</span>}
    </span>
  );
}

export function BurnCard({ burn }: { burn: Burn | null }) {
  if (!burn) {
    return (
      <Card title="Burn rate and error budget">
        <p className="text-sm text-stone-600">Not computed yet.</p>
      </Card>
    );
  }
  const otherAssumption = burn.long_window_assumption === "rate_held" ? "clean_before" : "rate_held";
  const budget = burn.budget;
  const consumedWidth = budget ? Math.min(Math.max(budget.consumed_fraction, 0), 1) * 100 : 0;

  return (
    <Card
      title="Burn rate and error budget"
      aside={burn.page ? <Badge tone="red">Pages on-call</Badge> : <Badge tone="leaf">No page</Badge>}
    >
      <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
        <Stat label={`Burn on the ${burn.single_window.window} window`} hint="Observed error rate divided by the allowed rate">
          <span className="font-display text-2xl font-medium tracking-[-0.02em]">{burnX(burn.single_window.burn)}</span>
        </Stat>
        <Stat label="Objective">
          {percent(burn.objective, 1)} over {burn.window_days} days
        </Stat>
        <Stat label="Allowed error rate">{percent(burn.allowed_error_rate)}</Stat>
        <Stat label="Long-window assumption" hint="The data covers 5 minutes. This fills the longer window">
          {words(burn.long_window_assumption)}
          <span className="block text-xs font-normal text-stone-500">other: {words(otherAssumption).toLowerCase()}</span>
        </Stat>
      </dl>

      <div className="mt-4 overflow-x-auto">
        <table className="tabular w-full text-sm">
          <thead>
            <tr className="border-b border-stone-200 text-left text-xs text-stone-500">
              <th className="py-1.5 pr-3 font-medium">Tier</th>
              <th className="py-1.5 pr-3 font-medium">Long / short</th>
              <th className="py-1.5 pr-3 text-right font-medium">Fires at</th>
              <th className="py-1.5 pr-3 text-right font-medium">Short burn</th>
              <th className="py-1.5 pr-3 text-right font-medium">Long burn</th>
              <th className="py-1.5 pr-3 text-right font-medium" title="The long-window burn under the other assumption">
                Other assumption
              </th>
              <th className="py-1.5 font-medium">Result</th>
            </tr>
          </thead>
          <tbody>
            {burn.tiers.map((t) => (
              <tr key={t.tier} className={`border-b border-stone-100 align-top ${t.evaluable ? "" : "text-stone-400"}`}>
                <td className="py-2 pr-3">
                  {t.tier} <span className="text-xs text-stone-500">({t.action})</span>
                </td>
                <td className="py-2 pr-3">
                  {t.long} / {t.short}
                </td>
                <td className="py-2 pr-3 text-right">{burnX(t.factor)}</td>
                <td className="py-2 pr-3 text-right">
                  {t.evaluable ? <BurnValue value={t.short_burn} factor={t.factor} source={t.short_source} /> : "—"}
                </td>
                <td className="py-2 pr-3 text-right">
                  {t.evaluable ? <BurnValue value={t.long_burn} factor={t.factor} source={t.long_source} /> : "—"}
                </td>
                <td className="py-2 pr-3 text-right">
                  {t.evaluable && t.long_burn_other_assumption != null ? (
                    <span className={t.long_burn_other_assumption >= t.factor ? "text-red-700" : "text-stone-600"}>
                      {burnX(t.long_burn_other_assumption)}
                    </span>
                  ) : (
                    "—"
                  )}
                </td>
                <td className="py-2">
                  <TierResult tier={t} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-1 text-xs text-stone-500">A tier fires when both its windows are at or above its factor.</p>

      {budget && (
        <div className="mt-5">
          <div className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
            <span className="font-semibold text-stone-800">30-day error budget</span>
            <span className="tabular text-stone-600">
              {count(budget.consumed_errors)} of {count(budget.allowed_errors)} allowed failures used
            </span>
          </div>
          <div className="mt-2 h-3 overflow-hidden rounded-full bg-leaf-100" aria-hidden>
            <div
              className={`h-full rounded-full ${budget.remaining_fraction < 0 ? "bg-red-600" : "bg-chai-500"}`}
              style={{ width: `${Math.max(consumedWidth, 0.5)}%` }}
            />
          </div>
          <div className="tabular mt-1 flex justify-between text-xs">
            <span className="text-chai-700">{percent(budget.consumed_fraction, 2)} used by this incident</span>
            <span className={budget.remaining_fraction < 0 ? "font-semibold text-red-700" : "text-leaf-700"}>
              {percent(budget.remaining_fraction, 2)} remaining
            </span>
          </div>
        </div>
      )}
    </Card>
  );
}
