// The SLO editor: the objective, the windows and the burn tiers. A refused change leaves the last good SLO active.

import { useState } from "react";
import { ErrorBox, Loading } from "../../components/ui";
import { loadSlo, saveSlo, useAsync, useSource } from "../../data";
import { percent } from "../../format";
import type { SloConfig } from "../../types";
import { Segmented, Section, NumField } from "./fields";

function asPercent(fraction: number): number {
  return Number((fraction * 100).toFixed(6));
}

function objectiveProblem(fraction: number): string | null {
  if (Number.isNaN(fraction)) return "Enter a number";
  if (fraction >= 1) return "An objective of 100% leaves no error budget. The API refuses it";
  if (fraction <= 0) return "The objective must be above 0%";
  return null;
}

function matchText(match: Record<string, unknown> | null | undefined): string {
  if (!match) return "none";
  return Object.entries(match)
    .map(([k, v]) => (k.endsWith("_gt") ? `${k.slice(0, -3)} > ${String(v)}` : `${k} = ${String(v)}`))
    .join(", ");
}

export function SloEditor() {
  const source = useSource();
  const slo = useAsync(() => loadSlo(source), `slo|${source}`);
  const [draft, setDraft] = useState<SloConfig | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState<string | null>(null);

  if (slo.loading && !slo.data) return <Loading what="the SLO" />;
  if (!slo.data) return <ErrorBox error={slo.error} onRetry={slo.reload} />;
  const base = slo.data;
  const d = draft ?? base;
  const dirty = draft !== null && JSON.stringify(draft) !== JSON.stringify(base);

  const edit = (fn: (next: SloConfig) => void) => {
    const next = structuredClone(d);
    fn(next);
    setDraft(next);
    setSaved(null);
  };
  const save = async () => {
    if (!draft) return;
    setBusy(true);
    setError(null);
    try {
      await saveSlo(source, draft);
      setDraft(null);
      setSaved("SLO saved. Every open incident was recomputed from stored data.");
      slo.reload();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Section
      title="Service level objective"
      note="Edit, then save once. A refused SLO leaves the last good one active."
    >
      {Object.entries(d.services).map(([name, svc]) => (
        <div key={name} className="rounded-lg border border-stone-200 p-4">
          <div className="flex flex-wrap items-baseline gap-2">
            <span className="font-mono text-sm font-semibold text-leaf-900">{name}</span>
            <span className="text-xs text-stone-500">
              measured at {svc.measured_at}
              {svc.edge_path ? ", on the user path" : ""}
            </span>
          </div>
          <div className="mt-3 flex flex-wrap gap-x-6 gap-y-3">
            <NumField
              label="Objective"
              value={asPercent(svc.objective)}
              step={0.01}
              suffix="%"
              problem={objectiveProblem(svc.objective)}
              onChange={(v) => edit((n) => void (n.services[name].objective = v / 100))}
            />
            <NumField
              label="Window"
              value={svc.window_days}
              suffix="days"
              onChange={(v) => edit((n) => void (n.services[name].window_days = v))}
            />
            <NumField
              label="Low-traffic guard"
              value={svc.min_requests_to_page}
              suffix="requests per short window"
              onChange={(v) => edit((n) => void (n.services[name].min_requests_to_page = v))}
            />
            {svc.latency_slo && (
              <>
                <NumField
                  label="Latency threshold"
                  value={svc.latency_slo.threshold_ms}
                  suffix="ms"
                  onChange={(v) => edit((n) => void (n.services[name].latency_slo!.threshold_ms = v))}
                />
                <NumField
                  label="Latency objective"
                  value={asPercent(svc.latency_slo.objective)}
                  step={0.1}
                  suffix="%"
                  problem={objectiveProblem(svc.latency_slo.objective)}
                  onChange={(v) => edit((n) => void (n.services[name].latency_slo!.objective = v / 100))}
                />
              </>
            )}
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-3 text-xs text-stone-600">
            <span>Budgeting</span>
            <Segmented
              value={svc.budgeting_method}
              options={[
                { value: "occurrences", label: "Occurrences", hint: "Count failed requests" },
                { value: "timeslices", label: "Timeslices", hint: "Count bad minutes" },
              ]}
              onChange={(v) => edit((n) => void (n.services[name].budgeting_method = v))}
            />
            {!objectiveProblem(svc.objective) && (
              <span>
                Allowed error rate: <span className="font-medium">{percent(1 - svc.objective)}</span>
              </span>
            )}
          </div>
        </div>
      ))}

      <div>
        <h3 className="text-sm font-semibold text-stone-800">Exclusion rules, in order</h3>
        <p className="text-xs text-stone-500">The first enabled rule that matches removes a request. Turn all off to see the raw rate.</p>
        <ul className="mt-2 divide-y divide-stone-100 rounded-lg border border-stone-200">
          {d.exclusions.map((rule, i) => (
            <li key={rule.id} className="flex flex-wrap items-center gap-3 px-3 py-2">
              <span className="text-xs text-stone-400">{i + 1}</span>
              <span className={`font-mono text-xs ${rule.enabled ? "text-stone-900" : "text-stone-400"}`}>{rule.id}</span>
              <span className="flex-1 text-xs text-stone-500">
                requests: {matchText(rule.match)} · metrics: {matchText(rule.metric_match)}
              </span>
              <Segmented
                value={rule.enabled ? "on" : "off"}
                options={[
                  { value: "on", label: "On" },
                  { value: "off", label: "Off" },
                ]}
                onChange={(v) => edit((n) => void (n.exclusions[i].enabled = v === "on"))}
              />
            </li>
          ))}
        </ul>
      </div>

      <div>
        <h3 className="text-sm font-semibold text-stone-800">Burn-rate ladder</h3>
        <table className="tabular mt-2 w-full text-sm">
          <thead>
            <tr className="border-b border-stone-200 text-left text-xs text-stone-500">
              <th className="py-1.5 pr-3 font-medium">Tier</th>
              <th className="py-1.5 pr-3 font-medium">Long / short window</th>
              <th className="py-1.5 pr-3 font-medium">Fires at burn</th>
              <th className="py-1.5 font-medium">Action</th>
            </tr>
          </thead>
          <tbody>
            {d.burn_rate_ladder.map((t, i) => (
              <tr key={t.tier} className="border-b border-stone-100">
                <td className="py-1.5 pr-3">{t.tier}</td>
                <td className="py-1.5 pr-3">
                  {t.long} / {t.short}
                </td>
                <td className="py-1.5 pr-3">
                  <NumField
                    label=""
                    value={t.factor}
                    step={0.1}
                    suffix="×"
                    problem={t.factor > 0 ? null : "Must be above 0"}
                    onChange={(v) => edit((n) => void (n.burn_rate_ladder[i].factor = v))}
                  />
                </td>
                <td className="py-1.5">
                  <Segmented
                    value={t.action}
                    options={[
                      { value: "page", label: "Page (SEV-1)" },
                      { value: "ticket", label: "Ticket" },
                    ]}
                    onChange={(v) => edit((n) => void (n.burn_rate_ladder[i].action = v))}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="flex flex-wrap gap-x-6 gap-y-3">
        <NumField
          label="Recent human change, held for"
          value={d.safety.human_change_hold_minutes}
          suffix="minutes or less"
          onChange={(v) => edit((n) => void (n.safety.human_change_hold_minutes = v))}
        />
        <label className="block text-xs text-stone-600">
          Emergency pattern
          <input
            type="text"
            value={d.safety.emergency_pattern}
            onChange={(e) => edit((n) => void (n.safety.emergency_pattern = e.target.value))}
            className="mt-1 block w-40 rounded-md border border-stone-300 bg-white px-2 py-1 font-mono text-sm text-stone-900"
          />
        </label>
        <NumField
          label="Recovery hold"
          value={d.verify.hold_seconds}
          suffix="seconds"
          onChange={(v) => edit((n) => void (n.verify.hold_seconds = v))}
        />
        <NumField
          label="Recovered at burn of at most"
          value={d.verify.recovered_max_burn}
          step={0.1}
          suffix="×"
          onChange={(v) => edit((n) => void (n.verify.recovered_max_burn = v))}
        />
        <NumField
          label="Request and metric routes may differ by"
          value={d.paths_tolerance}
          step={0.0001}
          onChange={(v) => edit((n) => void (n.paths_tolerance = v))}
        />
      </div>

      {saved && <p className="rounded-lg bg-leaf-50 px-3 py-2 text-sm text-leaf-800">{saved}</p>}
      {error != null && <ErrorBox error={error} />}

      {dirty && (
        <div className="sticky bottom-4 flex flex-wrap items-center justify-between gap-3 rounded-lg bg-leaf-900 px-4 py-3 text-sm text-leaf-50 shadow-lg">
          <span>Unsaved SLO changes</span>
          <span className="flex gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setDraft(null);
                setError(null);
              }}
              className="rounded-md px-3 py-1.5 text-leaf-100 hover:bg-leaf-800 disabled:opacity-50"
            >
              Discard
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={save}
              className="rounded-md bg-chai-500 px-3 py-1.5 font-semibold text-white hover:bg-chai-600 disabled:opacity-50"
            >
              {busy ? "Saving…" : "Save and recompute"}
            </button>
          </span>
        </div>
      )}
    </Section>
  );
}
