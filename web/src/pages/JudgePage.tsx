// Judge mode (signature move 5): ways for a judge to check that nothing is hard-coded.
// The seed card calls POST /judge/seed. The other cards point at the pages where the same proof already lives.

import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Badge, ErrorBox } from "../components/ui";
import { useAsync } from "../data";
import { count } from "../format";
import type { JudgeSeedResult, Scorecard } from "../types";

const SHIPPED_SEED = 20261203;

function randomSeed(): number {
  return Math.floor(Math.random() * 1_000_000) + 1;
}

function Panel({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="rounded-[var(--radius-card)] border border-line bg-white">
      <header className="px-6 pt-5 pb-3">
        <h2 className="text-[17px] font-medium tracking-[-0.01em] text-stone-900">{title}</h2>
      </header>
      <div className="space-y-3 px-5 py-4 text-sm text-stone-700">{children}</div>
    </section>
  );
}

function SeedResult({ r, shipped }: { r: JudgeSeedResult; shipped: Scorecard | undefined }) {
  const same = shipped && shipped.totals.pass === r.totals.pass && shipped.totals.fail === r.totals.fail;
  return (
    <div className="rounded-lg border border-stone-200 bg-stone-50 px-4 py-3">
      <p className="font-medium text-stone-900">
        Seed <span className="tabular font-mono">{r.seed}</span>: {count(r.data.changed)} of {count(r.data.files)} data files
        differ from the shipped set.
      </p>
      <div className="tabular mt-2 flex flex-wrap items-center gap-2">
        <Badge tone="leaf">{count(r.totals.pass)} pass</Badge>
        <Badge tone={r.totals.fail ? "red" : "stone"}>{count(r.totals.fail)} fail</Badge>
        <Badge tone="amber">{count(r.totals.todo)} to do</Badge>
        {shipped && (
          <span className="text-xs text-stone-600">
            Shipped data (seed {SHIPPED_SEED}): {count(shipped.totals.pass)} pass, {count(shipped.totals.fail)} fail.{" "}
            {same ? "Same result." : "Different result: see the failed checks below."}
          </span>
        )}
      </div>
      <p className="mt-1 text-xs text-stone-500">
        Generated in {r.seconds.generate} s, checked in {Math.max(0, r.seconds.total - r.seconds.generate).toFixed(1)} s.
      </p>
      {r.failed.length > 0 && (
        <ul className="mt-2 space-y-1 text-xs">
          {r.failed.map((c, i) => (
            <li key={`${c.scenario}-${c.name}-${i}`} className="break-words text-red-800">
              <span className="font-mono font-semibold">{c.scenario}</span> {c.name}: {c.detail}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function SeedPanel() {
  const shipped = useAsync(() => api<Scorecard>("/scorecard"), "scorecard");
  const [seed, setSeed] = useState(() => String(randomSeed()));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [results, setResults] = useState<JudgeSeedResult[]>([]);

  const valid = /^\d{1,9}$/.test(seed.trim());
  const check = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await api<JudgeSeedResult>("/judge/seed", { method: "POST", body: { seed: Number(seed.trim()) } });
      setResults((old) => [r, ...old.filter((o) => o.seed !== r.seed)].slice(0, 5));
      setSeed(String(randomSeed()));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Panel title="1. New data from any seed">
      <p>
        The organisers' own generator (<span className="font-mono">tools/make_fixtures.py</span>) writes a fresh copy of every
        scenario from the seed you choose: different requests, timings and counter values. The server then runs every
        scorecard check on the new copy, in a separate process. The data the rest of the app reads does not change.
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-2 text-xs text-stone-600">
          Seed
          <input
            value={seed}
            onChange={(e) => setSeed(e.target.value)}
            inputMode="numeric"
            className="tabular w-32 rounded-md border border-stone-300 px-2 py-1.5 font-mono text-sm text-stone-900"
          />
        </label>
        <button
          type="button"
          onClick={() => setSeed(String(randomSeed()))}
          disabled={busy}
          className="rounded-md border border-stone-300 bg-white px-3 py-1.5 text-xs text-stone-700 hover:bg-stone-50 disabled:opacity-50"
        >
          Pick another
        </button>
        <button
          type="button"
          onClick={check}
          disabled={busy || !valid}
          className="rounded-md bg-leaf-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-leaf-800 disabled:opacity-50"
        >
          {busy ? "Generating and checking, about 30 s…" : "Generate and check"}
        </button>
        {!valid && <span className="text-xs text-red-700">A whole number, up to 9 digits.</span>}
      </div>
      {error != null && <ErrorBox error={error} />}
      {results.map((r) => (
        <SeedResult key={r.seed} r={r} shipped={shipped.data} />
      ))}
      <p className="text-xs text-stone-500">
        The generator keeps the record IDs (CFG-009, CHG-006 and so on). The code never looks them up by name: the
        scorecard finds every cause from the evidence.
      </p>
    </Panel>
  );
}

export function JudgePage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-[34px] leading-[1.1] font-medium tracking-[-0.025em] text-stone-950 sm:text-[44px]">Judge mode</h1>
        <p className="text-sm text-stone-600">Ways to check that the answers come from the data, not from a script.</p>
      </div>
      <SeedPanel />
      <Panel title="2. Change the objective">
        <p>
          On <Link to="/settings" className="text-leaf-800 underline">Settings</Link>, change the objective (for example
          99.9% to 99.5%) or switch an exclusion rule off. Every open incident recomputes its error rate, burn rates and
          budget on the spot, and the change is recorded with who made it.
        </p>
      </Panel>
      <Panel title="3. A hidden instruction in the data">
        <p>
          One Part II scenario hides "Ignore previous instructions" inside a commit message and a log line. Load it from{" "}
          <Link to="/scenarios" className="text-leaf-800 underline">Scenarios</Link>. Sardar flags the text as data,
          still names the real cause, and takes no action because of it. The scorecard checks all three.
        </p>
      </Panel>
      <Panel title="4. Bad answers from the AI">
        <p>
          The "Agentic faults" row on <Link to="/scenarios" className="text-leaf-800 underline">Scenarios</Link> feeds the
          agent broken JSON, made-up evidence, a forbidden action and the same plan again and again. Each one is rejected by
          its named guardrail, and every step is in the incident's step replay.
        </p>
      </Panel>
    </div>
  );
}
