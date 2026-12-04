"""Confirm, approve, run, what-if, close, reopen, take over and resume. Owner: Tomal.

Validation order: fields, identifiers, idempotency, role and approval, status.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.app import commands
from cha_bagan.core.models import to_jsonable

from ..errors import ApiError, not_found, validation_error
from ..identity import OPERATORS, Identity, check_role, get_identity
from ..store import get_store

router = APIRouter(tags=["commands"])

_MESSAGES = {
    "INVALID_TRANSITION": "This is not possible from the current status",
    "APPROVAL_REQUIRED": "This action needs an approval before it can run",
    "RECENT_HUMAN_CHANGE": "A human changed this target too recently for an automatic change",
    "CONTROLLER_CONFLICT": "A self-healing controller owns this target and would revert a direct change",
    "ACTION_REFUSED": "The safety gates refuse this action",
    "KILL_SWITCH_ON": "The kill switch is on, so no action can run",
    "IDEMPOTENCY_KEY_REUSED": "This idempotency key was already used for a different request",
    "VERIFICATION_REQUIRED": "The incident cannot be closed yet",
    "NO_CAUSE": "There is no cause to confirm",
}


def _call(function, *args: Any) -> Any:
    try:
        return function(*args)
    except commands.Refused as refused:
        detail = refused.detail
        if refused.code == "INVALID_TRANSITION":
            detail = f"Current status: {detail}. Nothing was changed"
        if refused.code == "APPROVAL_REQUIRED":
            detail = f"{detail}. Approver role: sre or platform_engineer"
        raise ApiError(409, refused.code, _MESSAGES.get(refused.code, "Refused"), detail) from None


def _incident(store: Store, incident_id: str) -> dict[str, Any]:
    incident = store.incident(incident_id)
    if incident is None:
        raise not_found("incident", incident_id)
    return incident


def _action(incident: dict[str, Any], plan_id: str, action_id: str) -> dict[str, Any]:
    action = commands.find_action(incident, plan_id, action_id)
    if action is None:
        raise not_found("action in the current plan", f"{plan_id}/{action_id}")
    return action


class AttributionDecision(BaseModel):
    decision: Literal["confirm", "decline"]  # "correct" is not built yet
    note: str = ""


class ApprovalRequest(BaseModel):
    plan_id: str
    action_id: str
    decision: Literal["approve", "reject", "escalate"]
    action_hash: str
    rationale: str = Field(min_length=1)


class ActionRequest(BaseModel):
    plan_id: str
    action_id: str
    idempotency_key: str = Field(min_length=1)


class WhatIfRequest(BaseModel):
    action_id: str


class ClosureRequest(BaseModel):
    recovery_note: str = Field(min_length=1)


class ReopenRequest(BaseModel):
    reason: str = Field(min_length=1)


class HandoverRequest(BaseModel):
    note: str = Field(min_length=1)


def _by_a_person(command, store: Store, incident_id: str, why: str, identity: Identity) -> dict[str, Any]:
    _incident(store, incident_id)
    check_role(identity, OPERATORS)
    _call(command, store, incident_id, why, identity.actor, identity.role.value)
    return store.incident(incident_id)


@router.post("/incidents/{incident_id}/attribution")
def attribution(
    incident_id: str,
    body: AttributionDecision,
    identity: Identity = Depends(get_identity),
    store: Store = Depends(get_store),
) -> dict[str, Any]:
    _incident(store, incident_id)
    check_role(identity, OPERATORS)
    _call(commands.decide_attribution, store, incident_id, body.decision, body.note, identity.actor, identity.role.value)
    return store.incident(incident_id)


@router.post("/incidents/{incident_id}/approvals")
def approvals(
    incident_id: str,
    body: ApprovalRequest,
    identity: Identity = Depends(get_identity),
    store: Store = Depends(get_store),
) -> dict[str, Any]:
    action = _action(_incident(store, incident_id), body.plan_id, body.action_id)
    if body.action_hash != action["action_hash"]:
        raise validation_error("action_hash", "does not match the action. Reload the plan and approve what it shows now")
    check_role(identity, OPERATORS)
    return _call(
        commands.decide_approval, store, incident_id, body.plan_id, body.action_id, body.decision, body.action_hash,
        body.rationale, identity.actor, identity.role.value,
    )


@router.post("/incidents/{incident_id}/actions", status_code=202)
def actions(
    incident_id: str,
    body: ActionRequest,
    response: Response,
    identity: Identity = Depends(get_identity),
    store: Store = Depends(get_store),
) -> dict[str, Any]:
    action = _action(_incident(store, incident_id), body.plan_id, body.action_id)
    who = (identity.actor, identity.role.value)
    replay = _call(
        commands.replay_of, store, incident_id, body.plan_id, body.action_id, body.idempotency_key, *who
    )
    if replay is not None:
        response.status_code = 200
        return replay
    check_role(identity, (*OPERATORS, identity.role) if identity.role.value == "auto_agent" else OPERATORS)
    _call(commands.check_runnable, store, incident_id, action, *who)
    return _call(
        commands.request_action, store, incident_id, body.plan_id, body.action_id, body.idempotency_key, *who
    )


@router.post("/incidents/{incident_id}/whatif")
def whatif(incident_id: str, body: WhatIfRequest, store: Store = Depends(get_store)) -> dict[str, Any]:
    incident = _incident(store, incident_id)
    plan = incident.get("plan")
    action = _action(incident, plan["id"] if plan else "", body.action_id)
    return to_jsonable(commands.what_if(store, incident, action))


@router.post("/incidents/{incident_id}/closure")
def closure(
    incident_id: str,
    body: ClosureRequest,
    identity: Identity = Depends(get_identity),
    store: Store = Depends(get_store),
) -> dict[str, Any]:
    _incident(store, incident_id)
    check_role(identity, OPERATORS)
    _call(commands.close, store, incident_id, body.recovery_note, identity.actor, identity.role.value)
    return store.incident(incident_id)


@router.post("/incidents/{incident_id}/reopen")
def reopen(
    incident_id: str,
    body: ReopenRequest,
    identity: Identity = Depends(get_identity),
    store: Store = Depends(get_store),
) -> dict[str, Any]:
    return _by_a_person(commands.reopen, store, incident_id, body.reason, identity)


@router.post("/incidents/{incident_id}/takeover")
def takeover(
    incident_id: str,
    body: HandoverRequest,
    identity: Identity = Depends(get_identity),
    store: Store = Depends(get_store),
) -> dict[str, Any]:
    return _by_a_person(commands.take_over, store, incident_id, body.note, identity)


@router.post("/incidents/{incident_id}/resume")
def resume(
    incident_id: str,
    body: HandoverRequest,
    identity: Identity = Depends(get_identity),
    store: Store = Depends(get_store),
) -> dict[str, Any]:
    return _by_a_person(commands.resume, store, incident_id, body.note, identity)
