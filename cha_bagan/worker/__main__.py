"""Run with:  make worker   (python -m cha_bagan.worker)

TODO(Tomal). Rules from PLAN.md section 9.3:
- Poll the `jobs` table (analysis, verification) and the `outbox` table (actions, notifications).
- Write a heartbeat every few seconds. GET /api/ready and the dead-man's switch read it.
- An interrupted action is retried without a second effect (idempotency key).
- Run the safety gates again right before an action executes.
- If this process is stopped, the API stays up and queued work resumes when it returns.
"""

from __future__ import annotations

import time

POLL_SECONDS = 2


def main() -> None:
    print("worker: started. Skeleton only: there are no jobs yet. See PLAN.md section 9.3.", flush=True)
    try:
        while True:
            time.sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        print("worker: stopped", flush=True)


if __name__ == "__main__":
    main()
