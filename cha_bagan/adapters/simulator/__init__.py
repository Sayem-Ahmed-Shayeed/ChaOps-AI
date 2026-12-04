"""The simulated cluster behind the Remediation port (PLAN.md section 9.1). Owner: Tomal.

The fixture files only cover the incident. To prove a recovery we need data from after the fix,
and the simulator provides it. Everything it produces is labelled "simulated".

TODO(Tomal):
- World state per run: the current value of every object:field, the value Git declares, the
  controllers and their sync windows, pod health.
- Fault model built from the attribution, never from a scenario letter.
- apply(action, dry_run), stepped through simulated time. The six behaviours are listed in
  PLAN.md section 9.1: invalid value, healthy value restored, self-heal revert with the
  controller's own backoff list, interval controller, deny window, undoing a real mitigation.
- A dry run returns the SimResult and changes nothing ("What if we had just fixed it?").
- A real apply writes request observations with phase "verify-N" and is idempotent by key.
  It sets a value. It never adds to one.
"""
