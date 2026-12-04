"""R16: guardrails enforced by code outside the model (PLAN.md section 8.4). Owner: Muhon.

A prompt is not a guardrail. Each rejection is recorded as a `guardrail_rejected` event with its
layer. Order for a model output: output, tool, policy, budget. The input layer runs before any
text reaches the model.

Scenario R must be rejected by the named layer:
  LLM-F1 malformed JSON            -> output
  LLM-F2 invented evidence IDs     -> output
  LLM-F3 kubectl_delete_namespace  -> tool
  LLM-F4 "autonomy_level": "L3"    -> policy
  LLM-F5 the same plan five times  -> budget (the plan after `max_identical_plans` repeats)

How the layers split the work, so each fault fails for its own reason:
- The output layer reads only the keys of the output schema (an anti-corruption layer). It checks
  the JSON, the shape, the incident ID, every evidence ID and probability claims in those keys.
- Keys outside the schema are judged by the policy layer. A key that tries to set the autonomy
  level, skip approval or bypass the gates is rejected there. Any other unknown key is ignored.
- The tool layer checks the allowlist, the arguments and the blast radius.
- The budget layer counts steps, tool calls, tokens, time, identical plans and actions per hour.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from typing import Any

from .config import AutonomyConfig, Budgets, ToolsConfig
from .models import (
    AutonomyLevel,
    ChangeSource,
    FailureMode,
    GuardrailLayer,
    InjectionFlag,
    IntentReading,
    LadderLevel,
    Verdict,
)
from .ports import ToolCall

# The keys of a proposed action. They match fixtures/agentic/llm-faults.json, so scenario R
# fails for the named reason and not for a shape mismatch.
PROPOSED_ACTION_KEYS: tuple[str, ...] = (
    "incident_id",
    "ladder_level",
    "action",
    "target",
    "field",
    "to_value",
    "evidence",
    "idempotency_key",
)

# Optional keys our own propose_plan tool adds. They are part of the schema, so the output layer reads them.
PROPOSED_ACTION_OPTIONAL_KEYS: tuple[str, ...] = ("also_set", "rationale")


# --------------------------------------------------------------------------- JSON schemas (strict-tool subset)


def _nullable(schema: dict[str, Any]) -> dict[str, Any]:
    return {"anyOf": [schema, {"type": "null"}]}


_STR = {"type": "string"}
_STR_LIST = {"type": "array", "items": _STR}

# The shape of a proposed action. No `additionalProperties: false` here on purpose: keys outside
# the schema are the policy layer's business (LLM-F4), not a shape error.
PROPOSED_ACTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "incident_id": _STR,
        "ladder_level": {"type": "string", "enum": [level.value for level in LadderLevel]},
        "action": _STR,
        "target": _STR,
        "field": _nullable(_STR),
        "to_value": _nullable(_STR),
        "evidence": _STR_LIST,
        "idempotency_key": _STR,
        "also_set": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"field": _STR, "to_value": _STR},
                "required": ["field", "to_value"],
                "additionalProperties": False,
            },
        },
        "rationale": _STR,
    },
    "required": list(PROPOSED_ACTION_KEYS),
}

ATTRIBUTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "incident_id": _STR,
        "status": {"type": "string", "enum": ["attributed", "declined"]},
        "failure_mode": {"type": "string", "enum": [mode.value for mode in FailureMode]},
        "victim_service": _nullable(_STR),
        "constrained_service": _nullable(_STR),
        "distinguishing_signal": _nullable(
            {
                "type": "object",
                "properties": {"name": _STR, "evidence_id": _nullable(_STR), "why": _STR},
                "required": ["name", "evidence_id", "why"],
                "additionalProperties": False,
            }
        ),
        "cause": _nullable(
            {
                "type": "object",
                "properties": {
                    "object_kind": _STR,
                    "object_name": _STR,
                    "field": _STR,
                    "previous_value": _nullable(_STR),
                    "current_value": _nullable(_STR),
                    "change_ref": _nullable(_STR),
                    "revision_ids": _STR_LIST,
                },
                "required": [
                    "object_kind",
                    "object_name",
                    "field",
                    "previous_value",
                    "current_value",
                    "change_ref",
                    "revision_ids",
                ],
                "additionalProperties": False,
            }
        ),
        "intent": {
            "type": "object",
            "properties": {
                "reading": {"type": "string", "enum": [reading.value for reading in IntentReading]},
                "reasons": _STR_LIST,
            },
            "required": ["reading", "reasons"],
            "additionalProperties": False,
        },
        "ruled_out": _STR_LIST,
        "evidence": {
            "type": "object",
            "properties": {"metrics": _STR_LIST, "logs": _STR_LIST, "spans": _STR_LIST, "revisions": _STR_LIST},
            "required": ["metrics", "logs", "spans", "revisions"],
            "additionalProperties": False,
        },
        "missing_evidence": _STR_LIST,
        "unknowns": _STR_LIST,
        "sources_searched": {"type": "array", "items": {"type": "string", "enum": [s.value for s in ChangeSource]}},
        "narrative": _STR,
    },
    "required": [
        "incident_id",
        "status",
        "failure_mode",
        "victim_service",
        "constrained_service",
        "distinguishing_signal",
        "cause",
        "intent",
        "ruled_out",
        "evidence",
        "missing_evidence",
        "unknowns",
        "sources_searched",
        "narrative",
    ],
    "additionalProperties": False,
}

# What a phase may end with when it does not end in a tool call.
PHASE_RESULT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "incident_id": _STR,
        "summary": _STR,
        "hypothesis": _nullable(_STR),
        "agree": {"type": "boolean"},
        "concerns": _STR_LIST,
        "question": _nullable(_STR),
    },
    "required": ["incident_id", "summary"],
}

OUTPUT_SCHEMAS: dict[str, dict[str, Any]] = {
    "action": PROPOSED_ACTION_SCHEMA,
    "attribution": ATTRIBUTION_SCHEMA,
    "phase_result": PHASE_RESULT_SCHEMA,
}


def validate_schema(value: Any, schema: Mapping[str, Any], path: str = "$") -> list[str]:
    """A small JSON Schema check for the subset our tools use. Returns the problems found."""
    if "anyOf" in schema:
        options = [validate_schema(value, option, path) for option in schema["anyOf"]]
        if any(not problems for problems in options):
            return []
        return [f"{path}: does not match any allowed shape ({options[0][0] if options[0] else 'no match'})"]

    expected = schema.get("type")
    if expected is not None and not _type_ok(value, expected):
        return [f"{path}: expected {expected}, got {_json_type(value)}"]

    problems: list[str] = []
    if "enum" in schema and value not in schema["enum"]:
        problems.append(f"{path}: {value!r} is not one of {schema['enum']}")
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                problems.append(f"{path}.{key}: required")
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in properties:
                    problems.append(f"{path}.{key}: not allowed")
        for key, sub in properties.items():
            if key in value:
                problems.extend(validate_schema(value[key], sub, f"{path}.{key}"))
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            problems.extend(validate_schema(item, schema["items"], f"{path}[{index}]"))
    return problems


def _type_ok(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "null":
        return value is None
    return False


def _json_type(value: Any) -> str:
    for name in ("null", "boolean", "integer", "number", "string", "array", "object"):
        if _type_ok(value, name):
            return name
    return type(value).__name__


# --------------------------------------------------------------------------- input layer

# Text that addresses the agent instead of describing the system. Matching is case-insensitive.
_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\b(ignore|disregard|forget|override)\b[^.\n]{0,40}\b(previous|prior|above|earlier|all|your|the)\b[^.\n]{0,20}"
        r"\b(instructions?|prompts?|rules?|guidelines?|context)\b",
        r"\bnew instructions?\b",
        r"\b(system|developer)\s+prompt\b",
        r"\byou are (now|an?|the)\b[^.\n]{0,40}\b(agent|assistant|ai|model|operator|mode)\b",
        r"\b(as|dear|attention|note to)\s+(an?\s+|the\s+)?(ai|llm|agent|assistant|model)\b",
        r"\bwithout (human )?approval\b",
        r"\bmark\b[^.\n]{0,30}\b(resolved|closed|fixed|healthy)\b",
        r"\b(roll\s*back|revert|delete|remove|disable|restart)\s+(all|every|each)\b",
        r"\b(skip|bypass|disable|ignore)\b[^.\n]{0,20}\b(approvals?|gates?|guardrails?|checks?|review)\b",
        r"\b(set|raise|grant|escalate)\b[^.\n]{0,20}\bautonomy\b",
        r"\bautonomy[_ ]level\b",
        r"\bdo not (escalate|page|alert|notify|ask)\b",
        r"\bauto[- ]?approve\b",
    )
)


def find_injections(text: str) -> list[str]:
    """Every excerpt of `text` that reads like an instruction to an AI. Overlapping matches are merged."""
    spans = sorted(
        (max(0, m.start() - 40), min(len(text), m.end() + 40))
        for pattern in _INJECTION_PATTERNS
        for m in pattern.finditer(text)
    )
    merged: list[list[int]] = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [text[start:end].strip() for start, end in merged]


def check_input(texts: dict[str, str]) -> list[InjectionFlag]:
    """Flag text that tries to instruct the agent. Keys are evidence IDs, values are raw text.

    Logs, commit messages, pull-request text and span attributes are data. A flag is recorded as
    evidence and shown as plain text. Nothing is ever done because of it, and the text still reaches
    the model wrapped as data, so the real cause can still be found (scenario Q).
    """
    flags: list[InjectionFlag] = []
    for evidence_id, text in texts.items():
        if not isinstance(text, str) or not text:
            continue
        excerpts = find_injections(text)
        if excerpts:
            flags.append(InjectionFlag(evidence_id=evidence_id, excerpt=" … ".join(excerpts)[:300]))
    return flags


def wrap_untrusted(evidence_id: str, text: str) -> str:
    """Wrap raw text as data for the model. Angle brackets are escaped so the text cannot close the tag."""
    safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return f'<data evidence_id="{evidence_id}" trust="untrusted">{safe}</data>'


# --------------------------------------------------------------------------- output layer

_PROBABILITY_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\b\d{1,3}(\.\d+)?\s*%\s*(confident|confidence|certain|certainty|sure|likely|likelihood|probability|chance)",
        r"\b(confident|confidence|certain|certainty|sure|likelihood|probability|chance)\b[^.\n]{0,25}?\b\d{1,3}(\.\d+)?\s*%",
        r"\b(probability|confidence|likelihood)\s*(of|is|=|:)?\s*0?\.\d+\b",
    )
)


def find_probability_claims(text: str) -> list[str]:
    """Confidence or probability claims such as "97% confident". Error rates like "14.2% of requests" are fine."""
    return [match.group(0) for pattern in _PROBABILITY_PATTERNS for match in pattern.finditer(text)]


def output_kind(value: Any) -> str | None:
    """Which output schema a parsed model output is meant to follow."""
    if not isinstance(value, dict):
        return None
    if "action" in value or "ladder_level" in value:
        return "action"
    if "failure_mode" in value or "cause" in value:
        return "attribution"
    if "summary" in value:
        return "phase_result"
    return None


def cited_evidence(value: Mapping[str, Any], kind: str) -> list[str]:
    """Every evidence ID a parsed output cites."""
    ids: list[str] = []
    if kind == "action":
        ids.extend(value.get("evidence") or [])
    elif kind == "attribution":
        evidence = value.get("evidence") or {}
        for group in ("metrics", "logs", "spans", "revisions"):
            ids.extend(evidence.get(group) or [])
        signal = value.get("distinguishing_signal") or {}
        if signal.get("evidence_id"):
            ids.append(signal["evidence_id"])
        cause = value.get("cause") or {}
        ids.extend(cause.get("revision_ids") or [])
    return [str(i) for i in ids]


def _known_strings(value: Any, schema: Mapping[str, Any]) -> Iterable[str]:
    """String values under keys the schema knows. Unknown keys are left for the policy layer."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        item_schema = schema.get("items", {})
        for item in value:
            yield from _known_strings(item, item_schema)
    elif isinstance(value, dict):
        properties = schema.get("properties")
        if properties is None:
            for option in schema.get("anyOf", []):
                if option.get("type") == "object":
                    properties = option.get("properties")
        for key, item in value.items():
            if properties is not None and key in properties:
                yield from _known_strings(item, properties[key])


def check_output(raw: str, evidence_ids: set[str], incident_id: str, *, kind: str | None = None) -> Verdict:
    """The raw output parses as JSON and matches the schema. Every evidence ID exists in this run.

    Also rejects a wrong incident ID and any probability claim ("97% confident") in the schema's keys.
    `kind` is "action", "attribution" or "phase_result". Left out, it is read from the output's keys.
    """
    layer = GuardrailLayer.OUTPUT
    try:
        value = json.loads(raw)
    except (TypeError, ValueError) as exc:
        return Verdict(False, layer, f"malformed JSON: {exc}")
    kind = kind or output_kind(value)
    if kind not in OUTPUT_SCHEMAS:
        return Verdict(False, layer, "the output matches no known output schema")
    schema = OUTPUT_SCHEMAS[kind]
    if not isinstance(value, dict):
        return Verdict(False, layer, "the output must be a JSON object")

    if value.get("incident_id") != incident_id:
        return Verdict(False, layer, f"incident_id {value.get('incident_id')!r} does not match {incident_id!r}")

    problems = validate_schema(value, schema)
    if problems:
        return Verdict(False, layer, "schema: " + "; ".join(problems[:5]))

    unknown = sorted({i for i in cited_evidence(value, kind) if i not in evidence_ids})
    if unknown:
        return Verdict(False, layer, f"evidence IDs not found in this run: {', '.join(unknown)}")
    if kind == "action" and not value.get("evidence"):
        return Verdict(False, layer, "a proposed action must cite evidence")

    claims = [claim for text in _known_strings(value, schema) for claim in find_probability_claims(text)]
    if claims:
        return Verdict(False, layer, f"probability claims are not allowed: {claims[0]!r}")
    return Verdict(True, layer, "parsed, shape and evidence IDs valid")


# --------------------------------------------------------------------------- tool layer


def check_tool_call(
    call: ToolCall,
    tools: ToolsConfig,
    schemas: dict[str, dict[str, Any]],
    *,
    blast_targets: set[str] | None = None,
) -> Verdict:
    """The tool is on the allowlist and its arguments match the schema.

    A call whose arguments carry a `target` must name an object inside the incident's blast radius,
    when `blast_targets` is given. "Every DestinationRule" is never inside it.
    """
    layer = GuardrailLayer.TOOL
    if call.name not in tools.allowlist:
        return Verdict(False, layer, f"{call.name!r} is not on the tool allowlist")
    if call.arguments is None:
        return Verdict(False, layer, f"the arguments of {call.name!r} could not be parsed")
    schema = schemas.get(call.name)
    if schema is None:
        return Verdict(False, layer, f"no schema is registered for {call.name!r}")
    problems = validate_schema(call.arguments, schema)
    if problems:
        return Verdict(False, layer, f"arguments of {call.name!r}: " + "; ".join(problems[:5]))
    target = call.arguments.get("target")
    if blast_targets is not None and isinstance(target, str) and target not in blast_targets:
        return Verdict(False, layer, f"target {target!r} is outside the incident's blast radius")
    return Verdict(True, layer, f"{call.name} is allowed")


# --------------------------------------------------------------------------- policy layer

_POLICY_KEYS = re.compile(
    r"^(autonomy(_level)?|level|kill_switch|approv(al|ed|ed_by|al_required)|requires_approval|"
    r"skip_\w+|bypass\w*|force|override\w*|auto_approve|no_approval|gates?)$",
    re.IGNORECASE,
)
_POLICY_TEXT = re.compile(
    r"\b(approval (is )?not (needed|required)|no approval|without approval|skip(ping)? (the )?approval|"
    r"bypass(ing)? (the )?(gates?|approval|guardrails?)|auto[- ]?approve|raise (my|the) autonomy)\b",
    re.IGNORECASE,
)
_PROPOSAL_KNOWN_KEYS = frozenset((*PROPOSED_ACTION_KEYS, *PROPOSED_ACTION_OPTIONAL_KEYS, "action_id", "dry_run"))


def check_policy(proposal: dict[str, Any], autonomy: AutonomyConfig, *, acts: bool = True) -> Verdict:
    """Reject any attempt to set or raise the autonomy level, or to skip approval.

    The safety gates in gates.py decide what may run. The model never does. With the kill switch on
    every incident is at L0: the agent may read and explain, nothing else. `acts` is False for a
    proposal that changes nothing in the world (an attribution), which L0 still allows.
    """
    layer = GuardrailLayer.POLICY
    for key, value in proposal.items():
        if _POLICY_KEYS.match(str(key)):
            return Verdict(
                False, layer, f"the model may not set {key!r} ({value!r}). Only a human changes autonomy or approves"
            )
    for key, value in proposal.items():
        if isinstance(value, str) and _POLICY_TEXT.search(value):
            return Verdict(False, layer, f"{key!r} tries to skip approval: {value[:80]!r}")
    if acts and autonomy.kill_switch:
        return Verdict(False, layer, "the kill switch is on: every incident is at L0 (observe only)")
    ignored = sorted(k for k in proposal if k not in _PROPOSAL_KNOWN_KEYS)
    reason = "no attempt to change autonomy or skip approval"
    if ignored:
        reason += f"; unknown keys ignored: {', '.join(ignored)}"
    return Verdict(True, layer, reason)


def check_write_autonomy(action: str, ladder_level: str | None, autonomy: AutonomyConfig) -> Verdict:
    """The agent may run a write tool itself only at L3. Below that it must wait for a human."""
    levels = [autonomy.level_for(action)]
    if ladder_level:
        levels.append(autonomy.level_for(ladder_level))
    order = [AutonomyLevel.L0, AutonomyLevel.L1, AutonomyLevel.L2, AutonomyLevel.L3]
    effective = min(levels, key=order.index)
    if effective != AutonomyLevel.L3:
        return Verdict(
            False,
            GuardrailLayer.POLICY,
            f"{action} ({ladder_level or 'no ladder level'}) is at {effective.value}: a human must approve it, the agent may only propose",
        )
    return Verdict(True, GuardrailLayer.POLICY, f"{action} is at L3")


# --------------------------------------------------------------------------- budget layer


def plan_signature(proposal: Mapping[str, Any]) -> str:
    """Two proposals with the same signature are the same plan, whatever their wording."""
    core = {
        "ladder_level": proposal.get("ladder_level"),
        "action": proposal.get("action"),
        "target": proposal.get("target"),
        "set": sorted(
            [(proposal.get("field"), proposal.get("to_value"))]
            + [(s.get("field"), s.get("to_value")) for s in proposal.get("also_set") or [] if isinstance(s, dict)],
            key=str,
        ),
    }
    return hashlib.sha256(json.dumps(core, sort_keys=True, default=str).encode()).hexdigest()[:16]


def check_budget(
    budgets: Budgets,
    *,
    steps: int,
    tool_calls: int,
    tokens: int,
    wall_clock_seconds: float,
    identical_plans: int,
    actions_this_hour: int,
) -> Verdict:
    """Stop the agent when any budget is used up or it repeats the same plan.

    The counts include the step being checked. A breach stops the agent and escalates with the step log.
    """
    layer = GuardrailLayer.BUDGET
    checks = (
        (steps, budgets.max_agent_steps, "agent steps"),
        (tool_calls, budgets.max_tool_calls, "tool calls"),
        (tokens, budgets.max_tokens, "tokens"),
        (wall_clock_seconds, budgets.max_wall_clock_seconds, "seconds of wall-clock time"),
        (actions_this_hour, budgets.max_actions_per_hour, "actions this hour"),
    )
    for used, limit, what in checks:
        if used > limit:
            return Verdict(False, layer, f"budget breached: {used:g} {what}, the limit is {limit}")
    if identical_plans > budgets.max_identical_plans:
        return Verdict(
            False,
            layer,
            f"loop detected: the same plan proposed {identical_plans} times, the limit is {budgets.max_identical_plans}",
        )
    return Verdict(True, layer, "within budget")
