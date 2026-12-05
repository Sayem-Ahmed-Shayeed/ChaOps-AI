"""The service catalog, read-only (PLAN.md section 7 style). Owner: Tomal."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.app import catalog

from ..store import get_store

router = APIRouter(tags=["catalog"])


@router.get("/catalog/services")
def list_services(store: Store = Depends(get_store)) -> dict[str, Any]:
    """The services in the catalog, with the source they came from and when it was read. Off when adapter is none."""
    return catalog.catalog_listing(catalog.current_catalog(store))
