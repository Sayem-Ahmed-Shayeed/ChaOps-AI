"""Demo identity from two headers: X-Actor and X-Role (PLAN.md section 7). Owner: Tomal.

Roles:
  sre                confirm or correct attributions, approve, reject, edit plans, execute approved
                     actions, verify, close, reopen, take over, change autonomy, kill switch
  platform_engineer  everything sre may do, plus edit the SLO and the settings
  service_owner      confirm or reject an attribution that names their service. Read everything
  manager            read only
  auto_agent         propose. Execute only L3 actions that pass every gate. Never approve, close
                     or raise autonomy
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, Header

from cha_bagan.core.models import Role

from .errors import forbidden, validation_error

OPERATORS: tuple[Role, ...] = (Role.SRE, Role.PLATFORM_ENGINEER)
SETTINGS_EDITORS: tuple[Role, ...] = (Role.PLATFORM_ENGINEER,)


@dataclass(frozen=True)
class Identity:
    actor: str
    role: Role


def get_identity(
    x_actor: str | None = Header(default=None),
    x_role: str | None = Header(default=None),
) -> Identity:
    """Who is calling. Without an X-Role header the caller can only read (manager)."""
    if x_role is None:
        role = Role.MANAGER
    else:
        try:
            role = Role(x_role.strip().lower())
        except ValueError:
            valid = ", ".join(r.value for r in Role)
            raise validation_error("X-Role", f"{x_role!r} is not a role. Use one of: {valid}") from None
    actor = (x_actor or "").strip() or "anonymous"
    return Identity(actor=actor, role=role)


def check_role(identity: Identity, allowed: tuple[Role, ...]) -> Identity:
    """Raise 403 with the required role named, or return the identity."""
    if identity.role not in allowed:
        raise forbidden(allowed, identity.role)
    return identity


def require_role(*allowed: Role) -> Callable[..., Identity]:
    """A FastAPI dependency: `identity: Identity = Depends(require_role(Role.SRE))`."""

    def dependency(identity: Identity = Depends(get_identity)) -> Identity:
        return check_role(identity, allowed)

    return dependency
