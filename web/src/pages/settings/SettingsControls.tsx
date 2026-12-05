// The platform's switches: the kill switch, autonomy per ladder level, the reading, the long-window assumption
// and the adapters. Each change goes to the API, which records it and recomputes open incidents.

import { useState } from "react";
import { Badge, ErrorBox, Loading } from "../../components/ui";
import { loadSettings, saveSettings, useAsync, useSource } from "../../data";
import { words } from "../../format";
import type { AutonomyLevel, Settings } from "../../types";
import { Segmented, Section, Row } from "./fields";

const LEVELS: { value: AutonomyLevel; label: string; hint: string }[] = [
  { value: "L0", label: "L0 Observe", hint: "Read and explain only" },
  { value: "L1", label: "L1 Suggest", hint: "Propose. A human confirms each one" },
  { value: "L2", label: "L2 Approve", hint: "Execute after a named human approves the exact action" },
  { value: "L3", label: "L3 Act", hint: "Execute idempotent, reversible, allowlisted actions, then report" },
];

export function SettingsControls() {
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
          <Row label="Watcher" hint="On: Sardar takes Alertmanager alerts and checks live telemetry every minute. When a service pages it opens a watch alert and, with Telemetry on Live stack, an incident it investigates. Off: nothing is checked (docs/watcher.md)">
            <Segmented
              value={s.watch_mode}
              options={[
                { value: "off", label: "Off" },
                { value: "on", label: "On" },
              ]}
              disabled={busy}
              onChange={(v) => change({ watch_mode: v }, "Watcher")}
            />
          </Row>
          <Row
            label="Service catalog"
            hint="Owner, on-call, tier and dependents on each incident, read from Backstage. None: not used (docs/service-catalog.md)"
          >
            <Segmented
              value={s.catalog_adapter ?? "none"}
              options={[
                { value: "none", label: "None" },
                {
                  value: "backstage_files",
                  label: "Backstage files",
                  hint: "catalog-info.yaml files from the folder in config/catalog.yaml (the sample in examples/catalog)",
                },
                {
                  value: "backstage_api",
                  label: "Backstage API",
                  hint: "The Backstage address and token named in config/catalog.yaml",
                },
              ]}
              disabled={busy}
              onChange={(v) => change({ catalog_adapter: v }, "Service catalog")}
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
                {
                  value: "kubernetes",
                  label: "Kubernetes",
                  hint: "An approved field change goes to the Kubernetes API named in config/kubernetes.yaml through kubectl: a server dry run, the patch, then a read-back",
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
