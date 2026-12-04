// Settings (PLAN.md section 3.2 and 7.1): the kill switch, autonomy levels, reading, long-window
// assumption, adapters, and the SLO editor. Every change goes to the API, which records it and
// recomputes open incidents from stored data. A refused change leaves the last good settings active.

import { useState, type ReactNode } from "react";
import { getIdentity } from "../api";
import { Badge, ErrorBox, Loading } from "../components/ui";
import { loadSettings, loadSlo, saveSettings, saveSlo, useAsync, useSource } from "../data";
import { percent, words } from "../format";
import type { AutonomyLevel, Settings, SloConfig } from "../types";

const LEVELS: { value: AutonomyLevel; label: string; hint: string }[] = [
  { value: "L0", label: "L0 Observe", hint: "Read and explain only" },
  { value: "L1", label: "L1 Suggest", hint: "Propose. A human confirms each one" },
  { value: "L2", label: "L2 Approve", hint: "Execute after a named human approves the exact action" },
  { value: "L3", label: "L3 Act", hint: "Execute idempotent, reversible, allowlisted actions, then report" },
];

/** `notBuilt` marks a choice the API does not accept yet: shown, labelled and not clickable. */
type Option<T extends string> = { value: T; label: string; hint?: string; notBuilt?: boolean };

// The API refuses these adapters until Tomal builds them (PLAN.md 10.3). Remove the flag when it accepts them.
const NOT_BUILT_HINT = "Not built yet. The API refuses this choice until the backend has the adapter (PLAN.md 10.3)";

function Segmented<T extends string>({
  value,
  options,
  onChange,
  disabled,
}: {
  value: T;
  options: Option<T>[];
  onChange: (v: T) => void;
  disabled?: boolean;
}) {
  return (
    <div className="inline-flex flex-wrap overflow-hidden rounded-md ring-1 ring-stone-300" role="radiogroup">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          title={o.notBuilt ? NOT_BUILT_HINT : o.hint}
          disabled={disabled || o.notBuilt}
          onClick={() => value !== o.value && onChange(o.value)}
          className={`px-2.5 py-1 text-xs font-medium ${
            value === o.value
              ? "bg-leaf-700 text-white"
              : o.notBuilt
                ? "cursor-not-allowed bg-stone-50 text-stone-400"
                : "bg-white text-stone-700 hover:bg-leaf-50 disabled:opacity-50"
          }`}
        >
          {o.label}
          {o.notBuilt && <span className="ml-1 font-normal italic">not built yet</span>}
        </button>
      ))}
    </div>
  );
}

function Section({ title, note, children, tone }: { title: string; note?: string; children: ReactNode; tone?: "danger" }) {
  return (
    <section
      className={`rounded-[var(--radius-card)] border ${tone === "danger" ? "border-red-300 bg-red-50" : "border-stone-200 bg-white"}`}
    >
      <header className="px-6 pt-5 pb-3">
        <h2 className="text-[17px] font-medium tracking-[-0.01em] text-stone-900">{title}</h2>
        {note && <p className="text-xs text-stone-500">{note}</p>}
      </header>
      <div className="space-y-4 px-5 py-4">{children}</div>
    </section>
  );
}

function Row({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div>
        <p className="text-sm font-medium text-stone-800">{label}</p>
        {hint && <p className="text-xs text-stone-500">{hint}</p>}
      </div>
      {children}
    </div>
  );
}

function NumField({
  label,
  value,
  onChange,
  step = 1,
  suffix,
  problem,
}: {
  label: string;
  value: number;
  onChange: (v: number) => void;
  step?: number;
  suffix?: string;
  problem?: string | null;
}) {
  return (
    <label className="block text-xs text-stone-600">
      {label}
      <span className="mt-1 flex items-center gap-1">
        <input
          type="number"
          step={step}
          value={Number.isNaN(value) ? "" : value}
          onChange={(e) => onChange(e.target.valueAsNumber)}
          className={`tabular w-28 rounded-md border bg-white px-2 py-1 text-sm text-stone-900 ${
            problem ? "border-red-400" : "border-stone-300"
          }`}
        />
        {suffix && <span className="text-stone-500">{suffix}</span>}
      </span>
      {problem && <span className="mt-1 block text-red-700">{problem}</span>}
    </label>
  );
}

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

const ROLE_NAMES: Record<string, string> = {
  sre: "SRE on call",
  platform_engineer: "platform engineer",
  service_owner: "service owner",
  manager: "engineering manager",
  auto_agent: "auto-agent",
};

function RoleNote() {
  const role = getIdentity().role;
  const can =
    role === "platform_engineer"
      ? "may change everything on this page"
      : role === "sre"
        ? "may use the kill switch and change autonomy. The SLO and the other settings need a platform engineer"
        : "may only read this page";
  return (
    <p className="text-sm text-stone-600">
      Acting as <span className="font-medium">{ROLE_NAMES[role] ?? role}</span>: {can}. The API checks every change.
    </p>
  );
}

function SettingsControls() {
  const source = useSource();
  const settings = useAsync(() => loadSettings(source), `settings|${source}`);
  const [pending, setPending] = useState<Settings | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState<string | null>(null);

  if (settings.loading && !settings.data) return <Loading what="settings" />;
  if (!settings.data) return <ErrorBox error={settings.error} onRetry={settings.reload} />;
  const s = pending ?? settings.data;

  const change = async (patch: Partial<Settings>, what: string) => {
    const next = { ...s, ...patch };
    setPending(next);
    setError(null);
    setSaved(null);
    try {
      await saveSettings(source, next);
      setSaved(`Saved: ${what.toLowerCase()}. Open incidents are recomputed and held actions re-run their gates.`);
      settings.reload();
    } catch (e) {
      setError(e);
    } finally {
      setPending(null);
    }
  };
  const busy = pending !== null;

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <div className="space-y-6">
        <Section
          title="Kill switch"
          note="Stops every automatic action at once. Every incident drops to L0 within one step."
          tone={s.kill_switch ? "danger" : undefined}
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className={`text-sm ${s.kill_switch ? "font-semibold text-red-900" : "text-stone-700"}`}>
              {s.kill_switch
                ? "ON. Sardar only reads and explains. No action runs, queued ones included."
                : "Off. Sardar acts within the autonomy levels below."}
            </p>
            <button
              type="button"
              disabled={busy}
              onClick={() => change({ kill_switch: !s.kill_switch }, s.kill_switch ? "Kill switch off" : "Kill switch on")}
              className={`rounded-md px-3 py-2 text-sm font-semibold disabled:opacity-50 ${
                s.kill_switch
                  ? "bg-white text-red-800 ring-1 ring-red-300 hover:bg-red-100"
                  : "bg-red-700 text-white hover:bg-red-800"
              }`}
            >
              {s.kill_switch ? "Turn the kill switch off" : "Stop all automation"}
            </button>
          </div>
        </Section>

        <Section title="Autonomy" note="How far Sardar may go on its own. Safety gates still run at every level.">
          {s.kill_switch && <Badge tone="red">Overridden by the kill switch: every action is at L0</Badge>}
          <Row label="Default level" hint="Used for any action without its own level">
            <Segmented
              value={s.autonomy_default}
              options={LEVELS}
              disabled={busy}
              onChange={(v) => change({ autonomy_default: v }, "Default autonomy")}
            />
          </Row>
          <div className="divide-y divide-stone-100 rounded-lg border border-stone-200">
            {Object.entries(s.autonomy_per_action).map(([action, level]) => (
              <div key={action} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                <span className="text-sm text-stone-800">{words(action)}</span>
                <Segmented
                  value={level}
                  options={LEVELS.map((l) => ({ ...l, label: l.value }))}
                  disabled={busy}
                  onChange={(v) =>
                    change({ autonomy_per_action: { ...s.autonomy_per_action, [action]: v } }, `${words(action)} autonomy`)
                  }
                />
              </div>
            ))}
          </div>
          <ul className="space-y-0.5 text-xs text-stone-500">
            {LEVELS.map((l) => (
              <li key={l.value}>
                <span className="font-medium text-stone-700">{l.label}</span>: {l.hint}
              </li>
            ))}
          </ul>
        </Section>
      </div>

      <div className="space-y-6">
        <Section title="How the error rate is read" note="Changing these recomputes every open incident from stored data.">
          <Row label="Reading" hint="Corrected uses the errata numbers. The original is always shown beside it">
            <Segmented
              value={s.reading}
              options={[
                { value: "corrected", label: "Corrected" },
                { value: "part1", label: "Original" },
              ]}
              disabled={busy}
              onChange={(v) => change({ reading: v }, "Reading")}
            />
          </Row>
          <Row
            label="Long-window assumption"
            hint="Fills a long burn window the data does not cover. The other value is always shown beside it"
          >
            <Segmented
              value={s.long_window_assumption}
              options={[
                { value: "rate_held", label: "Rate held", hint: "The observed rate held for the whole window" },
                { value: "clean_before", label: "Clean before", hint: "No errors before the data starts" },
              ]}
              disabled={busy}
              onChange={(v) => change({ long_window_assumption: v }, "Long-window assumption")}
            />
          </Row>
        </Section>

        <Section title="Adapters" note="Swap one live and run the same incident again.">
          <Row label="Reasoning" hint="Claude, the rules engine, or the replay of bad model outputs (scenario R)">
            <Segmented
              value={s.reasoning_adapter}
              options={[
                { value: "llm", label: "Claude" },
                { value: "rules", label: "Rules" },
                { value: "fault", label: "Fault replay" },
              ]}
              disabled={busy}
              onChange={(v) => change({ reasoning_adapter: v }, "Reasoning adapter")}
            />
          </Row>
          <Row label="Telemetry" hint="Live reads 72-hour runs from Prometheus, Loki and Tempo (ops/telemetry/README.md). If the stack does not answer, the recorded files are used">
            <Segmented
              value={s.telemetry_adapter}
              options={[
                { value: "fixture", label: "Fixture files" },
                { value: "live", label: "Live stack" },
              ]}
              disabled={busy}
              onChange={(v) => change({ telemetry_adapter: v }, "Telemetry adapter")}
            />
          </Row>
          <Row label="Remediation" hint="Where a fix lands">
            <Segmented
              value={s.remediation_adapter}
              options={[
                { value: "simulator", label: "Simulated cluster" },
                {
                  value: "git",
                  label: "Git pull request",
                  hint: "An approved pull-request fix becomes a real commit on a branch of a local repository (data/gitops), then CI, merge and a simulated sync",
                },
              ]}
              disabled={busy}
              onChange={(v) => change({ remediation_adapter: v }, "Remediation adapter")}
            />
          </Row>
          <Row label="Language" hint="Narratives and notifications">
            <Segmented
              value={s.language}
              options={[
                { value: "en", label: "English" },
                { value: "bn", label: "বাংলা" },
              ]}
              disabled={busy}
              onChange={(v) => change({ language: v }, "Language")}
            />
          </Row>
        </Section>

        {saved && <p className="rounded-lg bg-leaf-50 px-3 py-2 text-sm text-leaf-800">{saved}</p>}
        {error != null && <ErrorBox error={error} />}
      </div>
    </div>
  );
}

function SloEditor() {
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

export function SettingsPage() {
  const source = useSource();
  return (
    <div className="space-y-6">
      {source === "mock" && (
        <p className="rounded-lg border border-chai-200 bg-chai-50 px-4 py-2 text-sm text-chai-800">
          <span className="font-semibold">Mock settings.</span> Changes stay in this browser tab and are not saved. Switch
          to Live in the top bar once the API serves /settings and /slo.
        </p>
      )}
      <div>
        <h1 className="text-[34px] leading-[1.1] font-medium tracking-[-0.025em] text-stone-950 sm:text-[44px]">Settings</h1>
        <RoleNote />
      </div>
      <SettingsControls />
      <SloEditor />
    </div>
  );
}
