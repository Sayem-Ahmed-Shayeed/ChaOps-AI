"""One error shape for the whole API (PLAN.md section 7.2). Owner: Tomal.

Every failure answers with {"error": CODE, "message": human readable, "detail": what the caller
can act on}. The 409 cases are different failures and stay distinguishable by their code.

Validation order for every write endpoint:
  fields -> identifiers exist -> idempotency -> role and approval -> status
Idempotency comes before the status check, so a replay still returns the original outcome
after the incident has moved on.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from cha_bagan.core.config import ConfigError
from cha_bagan.core.lifecycle import InvalidTransition

log = logging.getLogger("cha_bagan.api")


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, detail: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.detail = detail

    def body(self) -> dict[str, str]:
        return {"error": self.code, "message": self.message, "detail": self.detail}


def _names(roles: Iterable[object]) -> str:
    return " or ".join(str(getattr(role, "value", role)) for role in roles)


def validation_error(field: str, problem: str) -> ApiError:
    return ApiError(422, "VALIDATION_ERROR", "The request is not valid", f"{field}: {problem}")


def not_found(what: str, identifier: str) -> ApiError:
    """Unknown service, object, revision, run or incident. A valid record is never substituted."""
    return ApiError(404, "NOT_FOUND", f"{what} not found", f"No {what} has the id {identifier!r}")


def forbidden(required: Iterable[object], actual: object) -> ApiError:
    return ApiError(
        403,
        "FORBIDDEN",
        "Your role may not do this",
        f"Required role: {_names(required)}. Your role: {getattr(actual, 'value', actual)}",
    )


def approval_required(approvers: Iterable[object]) -> ApiError:
    return ApiError(
        409,
        "APPROVAL_REQUIRED",
        "This action needs an approval before it can run",
        f"Approver role: {_names(approvers)}. Nothing was changed",
    )


def invalid_transition(current_status: str, attempted: str) -> ApiError:
    return ApiError(
        409,
        "INVALID_TRANSITION",
        f"'{attempted}' is not possible from the current status",
        f"Current status: {current_status}. Nothing was changed",
    )


def recent_human_change(person: str, changed_at: str, state_left_in: str) -> ApiError:
    return ApiError(
        409,
        "RECENT_HUMAN_CHANGE",
        "A human changed this target too recently for an automatic change",
        f"{person} changed it at {changed_at}. The action stays in state '{state_left_in}'. Send it for review",
    )


def controller_conflict(controller: str, path: str) -> ApiError:
    return ApiError(
        409,
        "CONTROLLER_CONFLICT",
        "A self-healing controller owns this target and would revert a direct change",
        f"Controller: {controller}. Path: {path}. Use the Git pull request instead",
    )


def verification_required() -> ApiError:
    return ApiError(
        409, "VERIFICATION_REQUIRED", "The incident cannot be closed yet", "Record a verification of the recovery first"
    )


def idempotency_key_reused(original_action_id: str) -> ApiError:
    return ApiError(
        409,
        "IDEMPOTENCY_KEY_REUSED",
        "This idempotency key was already used for a different request",
        f"Original action: {original_action_id}. Use a new key for a new action",
    )


def kill_switch_on() -> ApiError:
    return ApiError(
        409,
        "KILL_SWITCH_ON",
        "The kill switch is on, so no action can run",
        "An SRE on call or a platform engineer can turn it off in Settings",
    )


def ai_unavailable() -> ApiError:
    return ApiError(
        503,
        "AI_UNAVAILABLE",
        "The AI agent is not available right now",
        "Your input was kept. The rules fallback and manual review are available",
    )


def telemetry_unavailable() -> ApiError:
    return ApiError(
        503,
        "TELEMETRY_UNAVAILABLE",
        "The telemetry source is not reachable",
        "Your input was kept. Stored observations can still be read",
    )


def read_only_mode() -> ApiError:
    return ApiError(
        503,
        "READ_ONLY_MODE",
        "The state store is not reachable, so the platform is read-only",
        "Actions are refused until the store is back",
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content=exc.body())

    @app.exception_handler(InvalidTransition)
    async def _invalid_transition(_request: Request, exc: InvalidTransition) -> JSONResponse:
        error = invalid_transition(exc.current.value, exc.trigger.value)
        return JSONResponse(status_code=error.status, content=error.body())

    @app.exception_handler(ConfigError)
    async def _config_error(_request: Request, exc: ConfigError) -> JSONResponse:
        body = {
            "error": "VALIDATION_ERROR",
            "message": "The settings were refused. The last good settings stay active",
            "detail": str(exc),
        }
        return JSONResponse(status_code=422, content=body)

    @app.exception_handler(RequestValidationError)
    async def _request_validation(_request: Request, exc: RequestValidationError) -> JSONResponse:
        problems = []
        for error in exc.errors():
            where = ".".join(str(part) for part in error.get("loc", ()) if part != "body")
            problems.append(f"{where or 'body'}: {error.get('msg', 'not valid')}")
        body = {
            "error": "VALIDATION_ERROR",
            "message": "The request is not valid",
            "detail": ". ".join(problems) or "Check the request body",
        }
        return JSONResponse(status_code=422, content=body)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        codes = {403: "FORBIDDEN", 404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}
        body = {
            "error": codes.get(exc.status_code, "HTTP_ERROR"),
            "message": str(exc.detail),
            "detail": f"{request.method} {request.url.path}",
        }
        return JSONResponse(status_code=exc.status_code, content=body)

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unexpected error on %s %s", request.method, request.url.path, exc_info=exc)
        body = {
            "error": "INTERNAL_ERROR",
            "message": "The platform hit an unexpected error",
            "detail": "The error was logged on the server",
        }
        return JSONResponse(status_code=500, content=body)
