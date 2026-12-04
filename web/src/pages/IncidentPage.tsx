// The incident page (PLAN.md section 3.2): the four questions in order, then the timeline.

import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { EvidenceDrawer } from "../components/EvidenceDrawer";
import { SourceRowsProvider } from "../components/SourceRows";
import { Badge, ErrorBox, Loading, MockBanner, SeverityBadge, StatusPill } from "../components/ui";
import { loadHistory, loadIncident, loadTrajectory, useAsync, useSource } from "../data";
import { bstDateTime, bstTime, words } from "../format";
import { BlastCard } from "./incident/BlastCard";
import { BurnCard } from "./incident/BurnCard";
import { CauseCard } from "./incident/CauseCard";
import { ExplainCard } from "./incident/ExplainCard";
import { GitChangeCard } from "./incident/GitChangeCard";
import { HumanControls } from "./incident/HumanControls";
import { IndicatorCard } from "./incident/IndicatorCard";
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

  return (
    <SourceRowsProvider runId={inc.run_id} countersOnly={inc.indicator?.path === "metrics"}>
      <div className="space-y-6">
        {source === "mock" && <MockBanner />}
        <div>
          <Link to="/" className="text-sm text-leaf-700 hover:underline">
            ← All incidents
          </Link>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <SeverityBadge level={inc.severity.level} reason={inc.severity.reason} />
            <StatusPill status={inc.status} />
            <span className="font-mono text-xs text-stone-500">{inc.id}</span>
            {flags.map(([name]) => (
              <Badge key={name} tone="red">
                {words(name)}
              </Badge>
            ))}
          </div>
          <h1 className="mt-2 font-display text-3xl text-leaf-950">{inc.summary}</h1>
          <p className="mt-1 text-sm text-stone-600">{inc.severity.reason}</p>
          <p className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-xs text-stone-500">
            <span>Service: {inc.service}</span>
            <span>Opened: {bstDateTime(inc.opened_at)}</span>
            <span>Scenario clock: {bstTime(inc.scenario_now)}</span>
            <span>Reading: {inc.reading}</span>
            <span>Run: {inc.run_id}</span>
          </p>
        </div>

        <StatusFlow status={inc.status} />

        <HumanControls key={inc.status} incidentId={inc.id} status={inc.status} onChanged={refresh} />

        <ExplainCard incidentId={inc.id} version={`${inc.status}|${inc.version}`} />

        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <div className="space-y-6 lg:col-span-2">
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
          <aside className="space-y-6">
            <Timeline events={history.data} error={history.error} loading={history.loading} onRetry={history.reload} />
          </aside>
        </div>

        {evidenceId && <EvidenceDrawer runId={inc.run_id} evidenceId={evidenceId} onClose={() => setEvidenceId(null)} />}
      </div>
    </SourceRowsProvider>
  );
}
