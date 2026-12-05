// The incident page (PLAN.md section 3.2): the four questions in order, then the timeline.
// Laid out like the reference: a title card, the dark live panel beside the path to resolved, then the
// working cards on the left and what happened on the right.

import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { EvidenceDrawer } from "../components/EvidenceDrawer";
import { IconArrowLeft, IconIncidents } from "../components/icons";
import { SourceRowsProvider } from "../components/SourceRows";
import { Badge, ErrorBox, Loading, MockBanner, SeverityBadge, StatusPill } from "../components/ui";
import { loadHistory, loadIncident, loadTrajectory, useAsync, useSource } from "../data";
import { bstDateTime, bstTime, words } from "../format";
import { AskSardar } from "./incident/AskSardar";
import { BlastCard } from "./incident/BlastCard";
import { BurnCard } from "./incident/BurnCard";
import { CatalogCard } from "./incident/CatalogCard";
import { CauseCard } from "./incident/CauseCard";
import { pendingAction } from "./incident/DecisionPanel";
import { ExplainCard } from "./incident/ExplainCard";
import { GitChangeCard } from "./incident/GitChangeCard";
import { IndicatorCard } from "./incident/IndicatorCard";
import { LivePanel } from "./incident/LivePanel";
import { NextStep } from "./incident/NextStep";
import { PlanCard } from "./incident/PlanCard";
import { ReplayCard } from "./incident/ReplayCard";
import { StatusFlow } from "./incident/StatusFlow";
import { VerifyCard } from "./incident/VerifyCard";
import { Timeline } from "./incident/Timeline";

const POLL_MS = 4000;

export function IncidentPage() {
  const { id = "" } = useParams();
  const source = useSource();
  const poll = source === "live" ? POLL_MS : undefined;
  const incident = useAsync(() => loadIncident(source, id), `${source}|${id}`, poll);
  const history = useAsync(() => loadHistory(source, id), `${source}|${id}`, poll);
  const trajectory = useAsync(() => loadTrajectory(source, id), `${source}|${id}`, poll);
  const [evidenceId, setEvidenceId] = useState<string | null>(null);

  if (incident.loading && !incident.data) return <Loading what={`incident ${id}`} />;
  if (!incident.data) return <ErrorBox error={incident.error} onRetry={incident.reload} />;

  const inc = incident.data;
  const refresh = () => {
    incident.reload();
    history.reload();
    trajectory.reload();
  };
  const flags = Object.entries(inc.flags).filter(([, on]) => on);
  // EXECUTING also covers "approved, waiting for a person to press Run": say that instead of "Executing".
  const next = pendingAction(inc.plan);
  const readyToRun = inc.status === "EXECUTING" && next?.awaiting === false && next.action.state === "approved";

  return (
    <SourceRowsProvider runId={inc.run_id} countersOnly={inc.indicator?.path === "metrics"}>
      <div className="space-y-5">
        {source === "mock" && <MockBanner />}

        <Link
          to="/"
          className="inline-flex items-center gap-1.5 text-[13px] text-stone-600 transition-colors duration-150 hover:text-stone-900"
        >
          <IconArrowLeft className="size-4" />
          All incidents
        </Link>

        {/* Title card */}
        <section className="flex flex-col gap-5 rounded-[var(--radius-card)] border border-line bg-white p-5 sm:p-6 lg:flex-row lg:items-center">
          <div className="flex min-w-0 flex-1 gap-4">
            <span className="hidden size-12 shrink-0 place-items-center rounded-2xl border border-line bg-stone-50 text-stone-700 sm:grid">
              <IconIncidents className="size-5" />
            </span>
            <div className="min-w-0">
              <h1 className="text-[22px] leading-tight font-medium tracking-[-0.02em] text-stone-950 sm:text-[30px]">
                {inc.summary}
              </h1>
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <SeverityBadge level={inc.severity.level} reason={inc.severity.reason} />
                <StatusPill status={inc.status} {...(readyToRun ? { label: "Approved, ready to run", tone: "amber" as const } : {})} />
                {flags.map(([name]) => (
                  <Badge key={name} tone="red">
                    {words(name)}
                  </Badge>
                ))}
                <span className="font-mono text-[12.5px] text-stone-500">
                  <span className="sm:hidden">{inc.id} · </span>Opened {bstDateTime(inc.opened_at)} · {inc.service} · {inc.reading}{" "}
                  reading
                </span>
              </div>
              <p className="mt-2 hidden text-[14px] text-stone-600 sm:block">{inc.severity.reason}</p>
            </div>
          </div>
          <dl className="hidden shrink-0 grid-cols-3 gap-4 sm:grid border-t border-line pt-4 font-mono text-[12.5px] lg:grid-cols-1 lg:gap-2 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-6">
            <div>
              <dt className="label-mono !text-[10px]">Incident</dt>
              <dd className="mt-0.5 truncate text-stone-800">{inc.id}</dd>
            </div>
            <div>
              <dt className="label-mono !text-[10px]">Scenario clock</dt>
              <dd className="tabular mt-0.5 text-stone-800">{bstTime(inc.scenario_now)}</dd>
            </div>
            <div>
              <dt className="label-mono !text-[10px]">Run</dt>
              <dd className="mt-0.5 max-w-48 truncate text-stone-800" title={inc.run_id}>
                {inc.run_id}
              </dd>
            </div>
          </dl>
        </section>

        {/* The one decision waiting for a human, with what to know before pressing it */}
        <NextStep inc={inc} history={history.data ?? null} onChanged={refresh} />

        {/* Live panel beside the path to resolved */}
        <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
          <div className="xl:col-span-8">
            <LivePanel
              indicator={inc.indicator}
              burn={inc.burn}
              service={inc.service}
              clock={bstTime(inc.scenario_now)}
              live={source === "live"}
            />
          </div>
          <div className="space-y-5 xl:col-span-4">
            <StatusFlow status={inc.status} readyToRun={readyToRun} />
          </div>
        </div>

        {/* The four questions, then the replay; what happened on the right */}
        <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
          <div className="min-w-0 space-y-5 xl:col-span-8">
            <ExplainCard incidentId={inc.id} version={`${inc.status}|${inc.version}`} />
            <AskSardar key={inc.id} incidentId={inc.id} onEvidence={setEvidenceId} />
            <IndicatorCard indicator={inc.indicator} label={inc.labels.indicator} onEvidence={setEvidenceId} />
            <BurnCard burn={inc.burn} />
            <CauseCard
              incidentId={inc.id}
              attribution={inc.attribution}
              status={inc.status}
              aiUnavailable={inc.flags.ai_unavailable}
              label={inc.labels.attribution}
              onEvidence={setEvidenceId}
              onChanged={refresh}
            />
            <BlastCard blast={inc.blast_radius} />
            <CatalogCard catalog={inc.catalog} />
            <PlanCard
              incidentId={inc.id}
              plan={inc.plan}
              status={inc.status}
              label={inc.labels.remediation}
              onChanged={refresh}
            />
            <GitChangeCard incidentId={inc.id} events={history.data} />
            <VerifyCard
              incidentId={inc.id}
              status={inc.status}
              running={inc.plan?.actions.some((a) => a.state === "queued" || a.state === "executing") ?? false}
              verification={inc.verification}
              closure={inc.closure}
              onChanged={refresh}
            />
            <ReplayCard
              steps={trajectory.data}
              error={trajectory.error}
              loading={trajectory.loading}
              onRetry={trajectory.reload}
              status={inc.status}
            />
          </div>
          <aside className="min-w-0 xl:col-span-4">
            <div className="space-y-5 xl:sticky xl:top-24 xl:max-h-[calc(100vh-7rem)] xl:overflow-y-auto xl:rounded-[var(--radius-card)]">
              <Timeline events={history.data} error={history.error} loading={history.loading} onRetry={history.reload} />
            </div>
          </aside>
        </div>

        {evidenceId && <EvidenceDrawer runId={inc.run_id} evidenceId={evidenceId} onClose={() => setEvidenceId(null)} />}
      </div>
    </SourceRowsProvider>
  );
}
