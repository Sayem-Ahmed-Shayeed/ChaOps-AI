"""R5 and R11: commands with an undo, run as a saga (statement section 19). Owner: Araf.

A fix through Git is several steps: open the pull request, pass CI, merge, sync, verify. When a
step fails, the steps already done are undone in reverse order.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from dataclasses import field as dfield


@dataclass
class Step:
    name: str
    precondition: Callable[[], bool]
    execute: Callable[[], None]
    compensate: Callable[[], None]


@dataclass
class SagaResult:
    completed: list[str] = dfield(default_factory=list)
    failed_step: str | None = None
    error: str | None = None
    compensated: list[str] = dfield(default_factory=list)
    compensation_errors: list[str] = dfield(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.failed_step is None


# record(kind, step, detail): kind is "executed", "failed", "compensated" or "compensation_failed".
Recorder = Callable[[str, str, str], None]


def _noop(kind: str, step: str, detail: str) -> None:
    return None


def run_saga(steps: list[Step], record: Recorder = _noop) -> SagaResult:
    """Run the steps in order. On a failure, compensate the completed steps in reverse.

    `record` is called for every step and every compensation, so the caller writes one history
    event each. A compensation that fails is recorded and the others still run: the incident
    must then escalate, because the world is in a state nobody chose.
    """
    result = SagaResult()
    done: list[Step] = []
    for step in steps:
        try:
            if not step.precondition():
                raise RuntimeError(f"precondition of step '{step.name}' is not met")
            step.execute()
        except Exception as exc:  # a failed step must always trigger the undo
            result.failed_step = step.name
            result.error = str(exc)
            record("failed", step.name, str(exc))
            for finished in reversed(done):
                try:
                    finished.compensate()
                except Exception as undo_exc:  # keep undoing the rest, and say which undo failed
                    result.compensation_errors.append(f"{finished.name}: {undo_exc}")
                    record("compensation_failed", finished.name, str(undo_exc))
                    continue
                result.compensated.append(finished.name)
                record("compensated", finished.name, "")
            return result
        done.append(step)
        result.completed.append(step.name)
        record("executed", step.name, "")
    return result
