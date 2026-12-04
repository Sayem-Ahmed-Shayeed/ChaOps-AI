"""Turn stored JSON back into the core's dataclasses. Owner: Tomal."""

from __future__ import annotations

import dataclasses
import types
from datetime import datetime
from enum import Enum
from typing import Any, Union, get_args, get_origin, get_type_hints


def from_json(kind: Any, value: Any) -> Any:
    """The reverse of `to_jsonable` for the types in core/models.py."""
    if value is None:
        return None
    origin = get_origin(kind)
    if origin in (Union, types.UnionType):
        return from_json(next(a for a in get_args(kind) if a is not type(None)), value)
    if origin in (list, set, tuple):
        return origin(from_json(get_args(kind)[0], item) for item in value)
    if dataclasses.is_dataclass(kind):
        hints = get_type_hints(kind)
        return kind(**{f.name: from_json(hints[f.name], value[f.name]) for f in dataclasses.fields(kind) if f.name in value})
    if isinstance(kind, type) and issubclass(kind, Enum):
        return kind(value)
    if kind is datetime:
        return datetime.fromisoformat(value)
    return value
