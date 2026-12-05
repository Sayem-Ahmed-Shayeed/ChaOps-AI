// The command line: how to install the `sardar` tool, what each command does and how it works.
// Static on purpose: no API call, so it reads the same in Mock and Live. The words match README "Install as a tool".

import { useState } from "react";
import { Badge, Card } from "../components/ui";

const REPO = "git+https://github.com/Sayem-Ahmed-Shayeed/ChaOps-AI@cli";
const INSTALL = `uv tool install --compile-bytecode ${REPO}`;

const QUICK_START = [
  { cmd: INSTALL, what: "Install once. You need only uv: no clone, no make, no Node." },
  { cmd: "sardar investigate A", what: "Load scenario A and get the four answers in the terminal, in about two seconds." },
  { cmd: "sardar up", what: "This web app, the API and the worker on one port, and the browser opens." },
];

const COMMANDS: { cmd: string; what: string }[] = [
  {
    cmd: "sardar investigate <id>",
    what: "Loads a scenario as a new run and prints the answers: are real users hurt, what exactly broke, how bad it is, which fix is safe, with every safety gate. Asks whether to confirm the cause.",
  },
  {
    cmd: 'sardar ask <incident> "<question>"',
    what: "Ask Sardar, as on the incident page: a read-only answer from the incident's checked record, with the evidence behind it. Claude answers, or the rules when Claude is not set up.",
  },
  { cmd: "sardar up", what: "Everything on one port: one terminal instead of four. The incidents from investigate are on its board." },
  { cmd: "sardar scenarios", what: "The scenarios that can be loaded." },
  {
    cmd: "sardar init",
    what: "Asks for the Claude API key (hidden as you type) and the Prometheus, Loki and Tempo addresses. All optional: without a key the rules answer, without addresses the recorded data is used.",
  },
  { cmd: "sardar doctor", what: "What Sardar will use: folders, database, whether a key is set (never the key itself), the adapters." },
  { cmd: "sardar scorecard", what: "Every scenario against the organisers' expected answers, as on the Scorecard page." },
  { cmd: "sardar reset", what: "Deletes the local database, after asking." },
];

const OPTIONS: { flag: string; what: string }[] = [
  { flag: "--ai rules | llm", what: "switch the reasoning first, as on the Settings page" },
  { flag: "--confirm", what: "confirm the cause without asking" },
  { flag: "--no-input", what: "never stop to ask a question" },
  { flag: "--json", what: "print the incidents as one JSON list, for scripts and other tools" },
  { flag: "--port, --no-browser", what: "for sardar up" },
];

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  const copy = () => {
    navigator.clipboard
      ?.writeText(text)
      .then(() => {
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
      })
      .catch(() => {});
  };
  return (
    <button
      type="button"
      onClick={copy}
      className="shrink-0 rounded-md px-2 py-1 text-xs font-medium text-mint ring-1 ring-mint/40 hover:bg-white/10"
      title="Copy to the clipboard"
    >
      {copied ? "Copied" : "Copy"}
    </button>
  );
}

function CommandLine({ cmd }: { cmd: string }) {
  return (
    <div className="flex items-center gap-3 rounded-lg bg-pine px-4 py-3 font-mono text-sm text-snow">
      <span className="text-ochre select-none" aria-hidden>
        $
      </span>
      <code className="min-w-0 flex-1 overflow-x-auto whitespace-nowrap">{cmd}</code>
      <CopyButton text={cmd} />
    </div>
  );
}

/** Real output of `sardar investigate A --ai rules --no-input`, trimmed. Colours as the terminal shows them. */
function SampleOutput() {
  const dim = "text-mint";
  const pass = "text-emerald-400";
  const hold = "text-amber-300";
  return (
    <pre className="overflow-x-auto rounded-lg bg-pine px-4 py-3 font-mono text-[12.5px] leading-relaxed text-snow">
      <span className="text-ochre">$</span> sardar investigate A --ai rules --no-input{"\n"}
      <span className={dim}>RUN-0004 analysed in 1.6 s.</span>{"\n"}
      <b>INC-0004  payments-api: 14.2% of user requests failing</b>
      <span className={dim}>   status AWAITING_APPROVAL</span>{"\n\n"}
      <b>1. Are real users hurt?</b>{"\n"}
      {"   "}<span className="text-red-400">Yes</span>: 14.2% of user requests failed (4,260 of 30,000), measured at gateway-edge{"\n\n"}
      <b>2. What exactly broke?</b>{"\n"}
      {"   "}<b>payments-api</b> is the victim, not the cause.{"\n"}
      {"   "}Cause: <b>DestinationRule/ledger-service</b>{"\n"}
      {"     "}trafficPolicy.connectionPool.tcp.maxConnections: <span className="text-red-400">200 -&gt; 20</span>{"\n"}
      {"     "}change <span className="text-sky-300">a41f9c2</span> by a person, 9 minutes before{"\n\n"}
      <b>3. How bad is it?</b>{"\n"}
      {"   "}<span className="text-red-400">SEV-1</span>: burn 142.0x, at or above the 14.4x page threshold{"\n\n"}
      <b>4. What fix is safe?</b>{"\n"}
      {"   "}Proposed: <b>roll_back</b> on DestinationRule/ledger-service{"\n"}
      {"     "}Safety gates (checked by code, not by the AI):{"\n"}
      {"       "}<span className={pass}>PASS  </span> target-validity     <span className={dim}>200 and 1024 are the last known good values</span>{"\n"}
      {"       "}<span className={hold}>HOLD  </span> human-recency       <span className={dim}>a person changed this object 10 minutes ago (limit 30)</span>{"\n"}
      {"       "}<span className={dim}>… 7 more gates</span>{"\n"}
      {"     "}<span className={hold}>Decision: held, stopped at human-recency</span>
    </pre>
  );
}

export function CliPage() {
  return (
    <div className="space-y-6">
      <div className="space-y-2">
        <p className="text-xs font-semibold tracking-wide text-chai-600 uppercase">Command line</p>
        <h1 className="font-display text-3xl text-leaf-900">Sardar in your terminal</h1>
        <p className="max-w-3xl text-stone-700">
          Install Sardar with one command, like any developer tool, and ask it about an incident from the terminal. It is
          the same engine as this web app: the same rules, the same safety gates, the same scorecard. You change no code of
          your own.
        </p>
      </div>

      <Card step="Install" title="One command" aside={<Badge tone="leaf">Tested on Windows</Badge>}>
        <div className="space-y-3 text-sm text-stone-700">
          <CommandLine cmd={INSTALL} />
          <p>
            You need <a className="text-leaf-700 underline" href="https://docs.astral.sh/uv/" target="_blank" rel="noreferrer">uv</a>,
            the Python installer. It brings the right Python with it. To update later, run the same command with{" "}
            <code className="rounded bg-stone-100 px-1 font-mono text-xs">--force</code>.
          </p>
          <p className="text-xs text-stone-500">
            It is plain Python with nothing Windows-only, but we have not tested macOS or Linux yet.
          </p>
        </div>
      </Card>

      <Card step="Quick start" title="Three steps">
        <ol className="space-y-4 text-sm text-stone-700">
          {QUICK_START.map((step, i) => (
            <li key={step.cmd} className="space-y-1.5">
              <p>
                <span className="mr-2 font-semibold text-chai-600">{i + 1}.</span>
                {step.what}
              </p>
              <CommandLine cmd={step.cmd} />
            </li>
          ))}
        </ol>
      </Card>

      <Card step="Example" title="What you see" aside={<Badge tone="leaf">real output, trimmed</Badge>}>
        <div className="space-y-3 text-sm text-stone-700">
          <p>The same four questions, in the same order, as the incident page in this app.</p>
          <SampleOutput />
        </div>
      </Card>

      <Card step="Reference" title="Commands">
        <div className="space-y-4 text-sm">
          <table className="w-full border-collapse">
            <tbody>
              {COMMANDS.map((c) => (
                <tr key={c.cmd} className="border-b border-stone-100 align-top last:border-0">
                  <td className="py-2 pr-4 font-mono text-xs whitespace-nowrap text-leaf-800">{c.cmd}</td>
                  <td className="py-2 text-stone-700">{c.what}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div>
            <p className="mb-1 font-medium text-stone-900">Options for investigate</p>
            <ul className="space-y-1 text-stone-700">
              {OPTIONS.map((o) => (
                <li key={o.flag}>
                  <code className="font-mono text-xs text-leaf-800">{o.flag}</code>: {o.what}
                </li>
              ))}
            </ul>
          </div>
        </div>
      </Card>

      <div className="grid gap-6 md:grid-cols-2">
        <Card step="How it works" title="One engine, two ways in">
          <ul className="list-disc space-y-2 pl-5 text-sm text-stone-700">
            <li>
              The command has no logic of its own. It loads a scenario with the same function as the Run button, and the
              worker's own step runs the analysis. Then it prints the result.
            </li>
            <li>
              It is one Python package. It carries the scenario data and this web app inside it, so{" "}
              <code className="font-mono text-xs">sardar up</code> needs no Node.
            </li>
            <li>
              Your settings, your <code className="font-mono text-xs">.env</code> and the database live in{" "}
              <code className="font-mono text-xs">~/.sardar</code>. In a clone of the repo it uses the repo's own folders.
            </li>
          </ul>
        </Card>

        <Card step="Honesty" title="What is real, what is recorded">
          <ul className="list-disc space-y-2 pl-5 text-sm text-stone-700">
            <li>
              <Badge tone="leaf">implemented</Badge> The analysis, the safety gates, run-once and the full history.
            </li>
            <li>
              <Badge tone="leaf">implemented</Badge> Reading metrics, logs and traces from a live Prometheus, Loki and Tempo.
            </li>
            <li>
              <Badge tone="chai">simulated</Badge> Every fix: in the simulator, or as a Git commit on a branch. Never on a real
              cluster.
            </li>
            <li>
              <Badge tone="violet">proposed</Badge> Reading config changes from your own Git repo and the list of services from
              your cluster. Until then they come from the loaded run.
            </li>
          </ul>
        </Card>
      </div>

      <Card step="Checked" title="Same answers as the web app">
        <div className="flex flex-wrap gap-6 text-sm text-stone-700">
          <p>
            <span className="tabular block font-display text-2xl text-leaf-900">35 of 35</span>
            scenarios give identical incident records in the terminal and in the web app.
          </p>
          <p>
            <span className="tabular block font-display text-2xl text-leaf-900">264 of 264</span>
            scorecard checks pass from the installed tool, also on two newly generated seeds.
          </p>
        </div>
      </Card>
    </div>
  );
}
