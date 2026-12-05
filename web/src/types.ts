// Shapes returned by the API. They mirror PLAN.md section 7.3 and cha_bagan/core/models.py.
// If a shape must change, change PLAN.md, models.py and this file in the same commit.

export type IncidentStatus =
  | "DETECTED"
  | "ATTRIBUTING"
  | "ATTRIBUTED"
  | "NEEDS_REVIEW"
  | "PLANNING"
  | "AWAITING_APPROVAL"
  | "EXECUTING"
  | "VERIFYING"
  | "RESOLVED"
  | "ESCALATED";

export type SeverityLevel = "SEV-1" | "SEV-2" | "SEV-3" | "UNATTRIBUTED";
export type Reading = "corrected" | "part1";
export type GateVerdict = "pass" | "hold" | "refuse";
export type ActionDecision = "ready" | "held" | "refused";
export type ServiceRole = "victim" | "constrained" | "affected" | "unaffected" | "off_path";
export type HonestyLabel = "implemented" | "simulated" | "measured" | "proposed";

export type LadderLevel =
  | "retry_with_backoff"
  | "refresh"
  | "circuit_break"
  | "fall_back"
  | "roll_back"
  | "quarantine"
  | "escalate";

export type ActionState =
  | "proposed"
  | "held"
  | "approved"
  | "rejected"
  | "queued"
  | "executing"
  | "executed"
  | "failed"
  | "refused"
  | "compensated";

export interface Counts {
  total: number;
  errors: number;
  error_rate: number | null;
  sli?: number | null;
}

export interface ExclusionResult {
  rule_id: string;
  enabled: boolean;
  explanation: string;
  removed_requests: number;
  removed_errors: number;
  error_rate_without_rule: number | null;
}

export interface Indicator {
  measured_at: string;
  path: "requests" | "metrics";
  window: { start: string; end: string } | null;
  raw: Counts;
  exclusions: ExclusionResult[];
  user_visible: Counts;
  no_data: boolean;
  metrics_path: {
    total: number;
    errors: number;
    error_rate: number | null;
    agrees: boolean;
    evidence_ids: string[];
    note?: string;
  } | null;
  shed_rate: number | null;
  canary: Counts | null;
}

export interface BurnTier {
  tier: number;
  long: string;
  short: string;
  factor: number;
  action: "page" | "ticket";
  evaluable: boolean;
  fired: boolean;
  short_burn?: number | null;
  short_source?: string | null;
  long_burn?: number | null;
  long_source?: string | null;
  long_burn_other_assumption?: number | null;
  note?: string;
}

export interface Burn {
  objective: number;
  window_days: number;
  allowed_error_rate: number;
  single_window: { window: string; burn: number | null };
  long_window_assumption: "rate_held" | "clean_before";
  tiers: BurnTier[];
  page: boolean;
  budget: {
    allowed_errors: number;
    consumed_errors: number;
    consumed_fraction: number;
    remaining_fraction: number;
  } | null;
}

export interface CauseField {
  field: string;
  previous_value: string | null;
  current_value: string | null;
  revision_id?: string | null;
  note?: string;
}

export interface Cause {
  object_kind: string;
  object_name: string;
  field: string;
  previous_value: string | null;
  current_value: string | null;
  change_event: string | null;
  author: string | null;
  author_kind: "human" | "bot" | "service_account" | "ours" | "unknown";
  changed_at: string | null;
  synced_at?: string | null;
  age_minutes: number | null;
  message: string | null;
  is_emergency: boolean;
  fields: CauseField[];
}

export interface Attribution {
  status: "attributed" | "declined";
  wording: "caused_by" | "correlated_with";
  produced_by: "ai" | "rules" | "operator";
  rules_agree?: boolean | null;
  failure_mode: string;
  victim_service: string | null;
  constrained_service: string | null;
  distinguishing_signal: { name: string; evidence_id: string | null; why: string } | null;
  cause: Cause | null;
  intent: { reading: "deliberate_mitigation" | "likely_mistake" | "unclear"; reasons: string[] } | null;
  candidates: { change_ref: string; mechanism_match: boolean; score: number; reason: string }[];
  ruled_out: string[];
  evidence: { metrics: string[]; logs: string[]; spans: string[]; revisions: string[] };
  missing_evidence: string[];
  unknowns: string[];
  sources_searched: string[];
  narrative: string;
  injection_flags: { evidence_id: string; excerpt: string }[];
}

export interface BlastRadius {
  services: { service: string; role: ServiceRole }[];
  routes: { route: string; requests: number; errors: number; error_rate: number | null }[];
  pods: string[];
  merchants: string[];
  user_visible: { requests: number; errors: number; error_rate: number | null };
  internal: { attempts: number; failed_attempts: number; error_rate: number | null };
  amplification: {
    part1_factor: number | null;
    attempts_per_failed_request: number | null;
    load_amplification: number | null;
    counters: Record<string, number>;
  } | null;
  topology: {
    nodes: { id: string; role: ServiceRole }[];
    edges: { source: string; target: string; state: "ok" | "failing"; pinned_object?: string | null }[];
  };
}

export interface GateResult {
  gate: string;
  verdict: GateVerdict;
  reason: string;
  evidence?: string[];
}

export interface PlanAction {
  id: string;
  ladder_level: LadderLevel;
  action: string;
  target: string;
  params: { set: { field: string; to_value: string }[]; revert_of?: string | null };
  idempotency_class: "idempotent" | "non_idempotent" | "irreversible";
  reversibility: { reversible: boolean; how: string };
  blast_radius: string;
  action_hash: string;
  idempotency_key: string;
  gates: GateResult[];
  decision: ActionDecision;
  stopped_at: string | null;
  requires_approval: boolean;
  state: ActionState;
}

export interface Plan {
  id: string;
  created_by: "ai" | "rules" | "operator";
  state: string;
  edited_from?: string | null;
  considered: { ladder_level: LadderLevel; verdict: string; reason: string }[];
  actions: PlanAction[];
}

/** The recovery check after a fix (app/commands.py _verify). On the simulator it is always simulated. */
export interface Verification {
  id: string;
  recovered: boolean;
  cause_removed: boolean;
  symptom_resolved: boolean;
  burn_after: number | null;
  error_rate_after: number | null;
  window: { start: string; end: string } | null;
  simulated: boolean;
  note: string;
  at: string | null;
}

/** Written when a human closes the incident (POST /incidents/{id}/closure). */
export interface Closure {
  closed_by: string;
  role: string;
  at: string | null;
  recovery_note: string;
  verification_id: string;
  budget_consumed_fraction: number | null;
}

/** POST /incidents/{id}/whatif: a dry run on the simulator (PLAN.md 9.1). Nothing is applied. */
export interface SimResult {
  timeline: { t_offset_s: number; error_rate: number; note?: string | null }[];
  final_error_rate: number;
  reverted_by: string | null;
  verdict: "recovers" | "flaps" | "worse" | "no_change";
  explanation: string;
}

export interface IncidentDetail {
  id: string;
  run_id: string;
  version: number;
  summary: string;
  service: string;
  status: IncidentStatus;
  severity: { level: SeverityLevel; reason: string; threshold_shown: number | null };
  opened_at: string;
  scenario_now: string;
  reading: Reading;
  indicator: Indicator | null;
  burn: Burn | null;
  attribution: Attribution | null;
  blast_radius: BlastRadius | null;
  plan: Plan | null;
  verification: Verification | null;
  closure: Closure | null;
  flags: {
    ai_unavailable: boolean;
    injection_detected: boolean;
    controller_conflict: boolean;
    degraded_mode: boolean;
    unattributed: boolean;
  };
  labels: Record<string, HonestyLabel>;
  /** Only present when a service catalog is configured (catalog_adapter is not none). */
  catalog?: CatalogBlock;
}

/** The "From the service catalog" block of an incident. Every text is plain data. */
export interface CatalogBlock {
  adapter: string;
  source: string | null;
  read_at: string | null;
  status: "listed" | "not_listed" | "unavailable";
  service: string;
  reason?: string;
  text?: string;
  owner_team?: string | null;
  oncall?: string | null;
  pagerduty_service_id?: string | null;
  tier?: string | null;
  lifecycle?: string | null;
  system?: string | null;
  slo_ref?: string | null;
  depends_on?: string[];
  dependents?: string[];
  differences?: { kind: "catalog_only" | "trace_only"; service: string; text: string }[];
}

/**
 * One row of GET /incidents. PLAN.md 7.1 does not fix its shape yet, so the board assumes a subset of
 * IncidentDetail: the required fields below, plus indicator, burn and flags when the API sends them.
 */
export type IncidentSummary = Pick<
  IncidentDetail,
  "id" | "run_id" | "summary" | "service" | "status" | "severity" | "opened_at" | "reading"
> &
  Partial<Pick<IncidentDetail, "indicator" | "burn" | "flags">>;

export interface HistoryEvent {
  seq: number;
  event_type: string;
  entity_type: string;
  entity_id: string;
  incident_id: string | null;
  actor: string;
  role: string;
  at: string;
  note: string;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  data: Record<string, unknown>;
}

export type AutonomyLevel = "L0" | "L1" | "L2" | "L3";

/** GET and PUT /settings (PLAN.md 7.1). The web sends the whole object on every change. */
export interface Settings {
  reading: Reading;
  long_window_assumption: "rate_held" | "clean_before";
  kill_switch: boolean;
  autonomy_default: AutonomyLevel;
  autonomy_per_action: Record<string, AutonomyLevel>;
  reasoning_adapter: "llm" | "rules" | "fault";
  telemetry_adapter: "fixture" | "live";
  remediation_adapter: "simulator" | "git" | "kubernetes";
  language: "en" | "bn";
  watch_mode: "off" | "on";
  catalog_adapter?: "none" | "backstage_files" | "backstage_api";
}

/** GET and PUT /slo: config/slo.yaml as JSON (PLAN.md 6.2). */
export interface SloConfig {
  reading: Reading;
  services: Record<
    string,
    {
      edge_path: boolean;
      measured_at: string;
      objective: number;
      window_days: number;
      budgeting_method: "occurrences" | "timeslices";
      latency_slo?: { threshold_ms: number; objective: number } | null;
      min_requests_to_page: number;
    }
  >;
  exclusions: {
    id: string;
    enabled: boolean;
    match: Record<string, unknown>;
    metric_match?: Record<string, string> | null;
  }[];
  burn_rate_ladder: { tier: number; long: string; short: string; factor: number; action: "page" | "ticket" }[];
  long_window_assumption: "rate_held" | "clean_before";
  paths_tolerance: number;
  safety: {
    human_change_hold_minutes: number;
    emergency_pattern: string;
    bot_authors: string[];
    our_identities: string[];
    max_remediation_attempts: number;
  };
  verify: { window_seconds: number; hold_seconds: number; recovered_max_burn: number };
  timezone: { store: string; display: string };
}

export type AgentRole = "triage" | "attribution" | "planner" | "verifier";
export type GuardrailLayer = "input" | "output" | "tool" | "policy" | "budget";

/** One record of GET /incidents/{id}/trajectory (PLAN.md 8.5, AgentStep in models.py). */
export interface AgentStep {
  step_no: number;
  role: AgentRole;
  input_digest: string;
  reasoning_summary: string;
  tool: string | null;
  arguments: Record<string, unknown>;
  result_summary: string;
  guardrail_decisions: { layer: GuardrailLayer; verdict: "pass" | "reject" | "flag"; reason: string }[];
  duration_ms: number;
  tokens_in: number;
  tokens_out: number;
  at: string | null;
}

/**
 * A filter for GET /observations (PLAN.md 7.1). `rule` is an exclusion rule ID: the rows that rule removed.
 * `rule: "counted"` asks for the rows no rule removed, which are the rows behind the user-visible rate.
 */
export interface ObservationQuery {
  kind: "requests" | "metrics" | "counters" | "logs" | "spans" | "revisions" | "changes";
  rule?: string;
  outcome?: "success" | "error";
}

/** One page of GET /observations. `total` is null when the API does not say how many rows match. */
export interface ObservationPage {
  items: Record<string, unknown>[];
  total: number | null;
  limit: number;
  offset: number;
}

export interface ScenarioInfo {
  id: string;
  part: string;
  reading: string | null;
  title: string | null;
  path: string;
}

/** One line of GET /scorecard: a scenario checked against the organisers' expected answer. */
export interface ScorecardCheck {
  scenario: string;
  /** "part1" (original), "corrected", "both" or "part2" (72-hour data and R). */
  reading: string;
  name: string;
  status: "pass" | "fail" | "todo";
  detail: string;
}

export interface Scorecard {
  totals: { pass: number; fail: number; todo: number };
  checks: ScorecardCheck[];
  ran_at: string;
  seconds: number;
}

/** POST /judge/seed: a fresh fixture set from the organisers' generator, with every check run on it. */
export interface JudgeSeedResult {
  seed: number;
  data: { files: number; changed: number };
  totals: { pass: number; fail: number; todo: number };
  failed: ScorecardCheck[];
  seconds: { generate: number; total: number };
}

/** GET /platform: this API copy, the database and the job queue. */
export interface PlatformStatus {
  at: string;
  api: { pid: number; version: string; started_at: string; uptime_s: number };
  db: { ok: boolean; ping_ms: number; size_bytes: number | null };
  http: { requests: number; server_errors: number; latency?: ApiLatency };
  queue: { queued: number; running: number; done: number; failed: number; oldest_queued_age_s: number | null };
}

/** How long the API took to answer its last `window` requests, measured inside the API. null before any request. */
export interface ApiLatency {
  window: number;
  p50_ms: number | null;
  p80_ms: number | null;
  p95_ms: number | null;
  p99_ms: number | null;
  max_ms: number | null;
}

/** GET /ready. 503 when this copy cannot do useful work. null or "not_configured" means not measured yet. */
export interface ReadyStatus {
  ready: boolean;
  checks: {
    fixtures?: string;
    db?: string;
    worker_heartbeat_age_s?: number | null;
    llm_breaker?: string;
    telemetry?: string;
  };
}

/** GET /alerts: the platform's own three alerts, and their newest changes first. */
export interface PlatformAlert {
  name: string;
  title: string;
  firing: boolean;
  detail: string;
  since: string | null;
}

export interface AlertsResponse {
  alerts: PlatformAlert[];
  history: { alert: string; state: "firing" | "cleared"; at: string; detail: string }[];
}
