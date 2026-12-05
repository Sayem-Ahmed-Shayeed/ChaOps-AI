# Running Sardar against a real cluster

Today Sardar runs on a simulated cluster. This page explains the two ways to point the fix at a real one, which one we recommend, and what has been tested so far. Both are off by default. Nothing changes until you switch them on.

## Two paths

| Path | Setting | What happens to the cluster | Status |
|---|---|---|---|
| GitOps (recommended) | `remediation_adapter: git` plus `config/gitops.yaml` | Sardar opens a pull request in your config repository. A person merges it. Argo CD or Flux applies it. | Built, tested with a local stand-in repository |
| Direct Kubernetes | `remediation_adapter: kubernetes` plus `config/kubernetes.yaml` | Sardar runs `kubectl` itself, after the same approval. | Built, tested with a fake `kubectl` only |

The simulator (`remediation_adapter: simulator`) stays the default.

## Path 1: GitOps to the company's config repository

The change goes through the company's own Git review. Sardar never writes to the cluster in this path.

1. A reviewer approves the fix in Sardar. The gates run as they always do.
2. Sardar commits the one changed field on a branch and opens a pull request.
3. A person merges the pull request.
4. Argo CD or Flux sees the merge and applies it to the cluster.
5. The incident says it is waiting for the merge and the sync. It does not say the cluster changed until the verify step reads the recovery.

Example Argo CD application that syncs the config repository:

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: mesh-config
  namespace: argocd
spec:
  project: default
  source:
    repoURL: https://github.com/example-org/mesh-config.git
    targetRevision: main
    path: mesh
  destination:
    server: https://kubernetes.default.svc
    namespace: example-namespace
  syncPolicy:
    automated:
      prune: false
      selfHeal: true
```

With `selfHeal: true`, Argo CD reverts any change made straight to the cluster. That is why a fix that bypasses Git does not stick in such a setup, and why this path is the recommended one.

Settings are in `config/gitops.yaml`. An empty `remote` means off, and the layout stays as it is today. To turn it on, set:

- `remote`: `owner/repo` or a local clone path of the config repository;
- `base_branch`: the branch pull requests target;
- `controller`: `Argo CD` or `Flux`, named in the incident's history;
- `default_namespace` and `pattern`: how an object maps to a file, for example `{namespace}/{kind_lower}/{name}.yaml`;
- `overrides`: a per-object file path that wins over the pattern.

Limits: only recorded revisions (config history) are moved to the mapped path. Git change events without an object kind keep their current path. The `remote` and `base_branch` values are validated and shown in the history, but today's code still commits to the local repository and does not clone or push to the remote. Pushing to a real company repository is the next step.

## Path 2: direct Kubernetes adapter (off by default)

Sardar reads the current value, checks the change with a server-side dry run, applies it with the field manager `chaops-sardar`, and reads it back. The values before the change are kept, so the change can be undone by hand.

Steps, each a separate `kubectl` call with a timeout:

1. `get` the object as JSON to record the before-values.
2. `patch --dry-run=server`. A failure stops here and nothing is applied.
3. `patch` with `--field-manager=chaops-sardar`.
4. `get` again. If the object does not hold the new values, the step is recorded as a failure.

Every failure is a recorded refusal or failure in the incident's history. Nothing is retried.

Safety rules that apply before any `kubectl` call:

- The kind must be on the allowlist in `config/kubernetes.yaml` (DestinationRule and VirtualService to start).
- The namespace must be on the namespace allowlist.
- A kubeconfig context must be named. The implicit default is never used, and an empty context refuses every change.
- The usual gates still run: approval, the recent-human-change hold, run-once, the idempotency key and the safety labels.

Least-privilege Role for the adapter, get and patch on DestinationRules in one namespace only:

```yaml
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata:
  name: chaops-sardar
  namespace: example-namespace
rules:
  - apiGroups: ["networking.istio.io"]
    resources: ["destinationrules"]
    verbs: ["get", "patch"]
```

Bind this Role to the service account Sardar uses, with a RoleBinding in the same namespace. Do not grant create, delete, list or cluster-wide rights.

Why it is off by default:

- It changes the cluster directly, and on a cluster with Argo CD or Flux self-healing the change can be reverted.
- Git stays out of the loop, so the review that the company relies on does not happen.
- The read-back proves the object holds the value, not that the users recovered. Recovery still comes from the verify step.
- It needs a real kubeconfig context and real rights, which we have not tested.

## How to switch adapters

- Simulator (default): `remediation_adapter: simulator` in `config/app.yaml`, or through the settings API.
- GitOps: fill in `config/gitops.yaml`, then set `remediation_adapter: git`.
- Direct Kubernetes: fill in `config/kubernetes.yaml` (context, namespace, allowlists), then set `remediation_adapter: kubernetes`.

The settings API accepts `simulator`, `git` or `kubernetes`. Both YAML files are read when a fix runs. A file that fails validation stops that fix with the message in the incident's history, and nothing is changed.

## What has been tested, and only with fakes

- The GitOps file mapping: the pattern, an override, and bad mappings that must be refused.
- A fix commit and branch built in a local repository and pushed to a local bare repository that stands in for the company repository.
- The direct adapter with a fake `kubectl`: an allowed change, a refused kind, a refused namespace, no context, a failed dry run, a read-back mismatch, a timeout, and the undo data.
- Through the API with the fake: an approved change, a failed dry run that escalates, an unapproved action and a recent human change, both refused before any `kubectl` call, and the simulator default never calling `kubectl`.

Not tested: a real cluster, a real Argo CD or Flux controller, a real company repository, real RBAC, and a real kubeconfig. No test calls a real `kubectl` or pushes to a real remote.

## Not done

- Pushing the GitOps branch to a real remote, and opening the pull request there. The existing GitHub publishing only mirrors the local repository.
- Verifying recovery after the controller's sync. The verify step still reads the simulated telemetry, as it does today, so the recovery shown can come before the cluster changes.
- Namespace per object: the direct adapter works in one configured namespace.
- Undo: the before-values are recorded, but no undo command is wired in.
