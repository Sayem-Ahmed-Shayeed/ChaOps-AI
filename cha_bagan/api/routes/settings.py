"""The SLO and the settings, editable while the platform runs. Owner: Tomal."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.app import settings

from ..identity import OPERATORS, SETTINGS_EDITORS, Identity, check_role, get_identity
from ..store import get_store

router = APIRouter(tags=["settings"])


@router.get("/slo")
def get_slo(store: Store = Depends(get_store)) -> dict[str, Any]:
    return settings.slo_document(store)


@router.put("/slo")
def put_slo(
    document: dict[str, Any] = Body(...),
    identity: Identity = Depends(get_identity),
    store: Store = Depends(get_store),
) -> dict[str, Any]:
    check_role(identity, SETTINGS_EDITORS)
    return settings.save_slo(store, document, identity.actor, identity.role.value)


@router.get("/settings")
def get_settings(store: Store = Depends(get_store)) -> dict[str, Any]:
    return settings.current_settings(store)


@router.put("/settings")
def put_settings(
    wanted: dict[str, Any] = Body(...),
    identity: Identity = Depends(get_identity),
    store: Store = Depends(get_store),
) -> dict[str, Any]:
    """An SRE may change the kill switch and autonomy. Everything else needs a platform engineer."""
    changes = settings.changed_keys(store, wanted)
    check_role(identity, OPERATORS if changes.keys() <= settings.OPERATOR_KEYS else SETTINGS_EDITORS)
    return settings.save_settings(store, changes, identity.actor, identity.role.value)
