"""Name and value clean-up, done once at the edge (PLAN.md section 6.1). Owner: Tomal.

The fixtures mix old and new attribute names and send some numbers as strings. Everything past
the loaders sees one spelling only.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

ATTRIBUTE_ALIASES: dict[str, str] = {
    "http.status_code": "http.response.status_code",
    "Service_Name": "service.name",
    "service_name": "service.name",
}
NUMERIC_ATTRIBUTES: frozenset[str] = frozenset({"http.response.status_code"})


def parse_time(value: Any) -> datetime:
    """An ISO time with an offset, returned in UTC. A time without an offset is refused."""
    if not isinstance(value, str):
        raise ValueError(f"time {value!r} is not an ISO string")
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError(f"time {value!r} has no UTC offset")
    return parsed.astimezone(timezone.utc)


def parse_optional_time(value: Any) -> datetime | None:
    return None if value is None else parse_time(value)


def normalise_attributes(attributes: dict[str, Any] | None) -> dict[str, Any]:
    """Rename aliased keys and turn numeric strings into numbers for the known numeric keys."""
    out: dict[str, Any] = {}
    for key, value in (attributes or {}).items():
        name = ATTRIBUTE_ALIASES.get(key, key)
        if name in NUMERIC_ATTRIBUTES and isinstance(value, str) and value.strip().lstrip("-").isdigit():
            value = int(value)
        out[name] = value
    return out


def service_from_cluster(cluster: str | None) -> str | None:
    """'outbound|8080||ledger-service.payments.svc.cluster.local' -> 'ledger-service'.

    Exact parsing only. Never match a service by a similar name: fx-rates-cache is not
    fx-rates-service.
    """
    if not cluster:
        return None
    host = cluster.split("|")[-1]
    name = host.split(".")[0].strip()
    return name or None
