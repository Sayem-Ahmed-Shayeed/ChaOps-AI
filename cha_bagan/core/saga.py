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

    @property
    def ok(self) -> bool:
        return self.failed_step is None


def run_saga(steps: list[Step]) -> SagaResult:
    """Run the steps in order. On a failure, compensate the completed steps in reverse.

    TODO(Araf): record each step and each compensation as a history event through the caller.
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
            for finished in reversed(done):
                finished.compensate()
                result.compensated.append(finished.name)
            return result
        done.append(step)
        result.completed.append(step.name)
    return result
