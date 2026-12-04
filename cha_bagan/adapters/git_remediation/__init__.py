"""Fixes through Git, the second Remediation adapter (R11, after 10 PM). Owner: Tomal.

TODO(Tomal):
- A local Git repo stands in for infra/mesh. A branch is the pull request.
- Steps run as a saga (cha_bagan/core/saga.py): open the pull request, simulated CI, merge,
  sync, verify. A failed step undoes the earlier ones in reverse.
- On a revert conflict, change one field. A plain revert must not undo a later emergency commit
  on the same object.
- A fix that goes through Git is never fought by the GitOps controller (ADR 2).
"""
