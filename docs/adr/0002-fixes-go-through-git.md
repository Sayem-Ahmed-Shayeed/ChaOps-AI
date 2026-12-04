# ADR 2: Fixes go through Git when a GitOps controller owns the object

- Status: accepted
- Owner: Tomal
- Date: 4 December 2026

## Context

A GitOps controller with self-heal reverts any change made directly on the cluster (scenario G). A direct fix then flaps between broken and healthy and burns the error budget faster than doing nothing.

## Decision

The safety gate `self-heal-ownership` refuses a direct change to an object whose path a self-healing controller owns. The platform offers a Git pull request instead, run as a saga: open, CI, merge, sync, verify, with the completed steps undone in reverse on a failure. During a deny sync window a direct change is not fought, so it is allowed with a warning that the fix must also land in Git.

## Consequences

To be completed: the flap we measured in the dry run, and how a revert conflict is handled.
