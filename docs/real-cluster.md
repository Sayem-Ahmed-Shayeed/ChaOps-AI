# Running Sardar against a real cluster

Today Sardar runs on a simulated cluster. This page explains the two ways to point the fix at a real one, which one we recommend, and what has been tested so far. Both are off by default. Nothing changes until you switch them on.

## Two paths

| Path | Setting | What happens to the cluster | Status |
|---|---|---|---|
| GitOps (recommended) | `remediation_adapter: git` plus `config/gitops.yaml` | Sardar opens a pull request in your config repository. A person merges it. Argo CD or Flux applies it. | Built, tested with local bare repositories and a fake `gh`, and once live on a private GitHub repository |
| Direct Kubernetes | `remediation_adapter: kubernetes` plus `config/kubernetes.yaml` | Sardar runs `kubectl` itself, after the same approval. | Built, tested with a fake `kubectl` only |

The simulator (`remediation_adapter: simulator`) stays the default.

## Path 1: GitOps to the company's config repository

The change goes through the company's own Git review. Sardar never writes to the cluster in this path.

1. A reviewer approves the fix in Sardar. The gates run as they always do.
2. Sardar commits the one changed field on a branch and opens a pull request.
   - It clones the repository (shallow) under `data/gitops-remote/<safe name>`, or updates that clone, and fetches `base_branch`.
   - It branches `sardar/<incident id>-<action id>` from the latest `base_branch`. The IDs are lowercased and every other character becomes a dash.
   - It changes only the planned fields in the mapped file, and only when each still holds the value Sardar expects. A missing file, a missing field or a value someone changed since is a refusal with the reason, and nothing is committed.
   - The commit message names the incident, the object, the field and the old and new values.
   - It pushes the branch, never forced. On GitHub it opens the pull request with `gh pr create` against `base_branch`. Title and body are plain text built from the incident's fields.
   - The incident's history says "Pull request opened on owner/repo; waiting for a person to merge it and for Argo CD to sync it", with the link, the branch and the commit (`company_pr` in the event's data). For a local-path remote it says the branch was pushed.
   - Running the same action again reuses the branch and the pull request. It pushes nothing new and opens nothing new.
   - No access, a failed clone, a refused push, or `gh` missing or not logged in is one "Not published" line with the reason. The fix in Sardar's own repository stands. No token is read or written: git uses the `gh` login.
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

- `remote`: `owner/repo` on GitHub, or a local path (starting with `/`, `./`, `../` or `~`) or `file://` URL of a Git repository;
- `base_branch`: the branch pull requests target;
- `controller`: `Argo CD` or `Flux`, named in the incident's history;
- `default_namespace` and `pattern`: how an object maps to a file, for example `{namespace}/{kind_lower}/{name}.yaml`;
- `overrides`: a per-object file path that wins over the pattern.

Limits: only recorded revisions (config history) are moved to the mapped path. Git change events without an object kind keep their current path. The fix is first merged in Sardar's own local repository, as before. Only the worker's own loop then proposes it to `remote`, after the fix is committed, so the scorecard, Judge mode and the tests never push. Every object maps through `default_namespace`, since the evidence does not name a namespace per object. Other remote forms (an `https://` or `git@` URL) are refused with a reason.

To try it on a private test repository:

1. The repository holds, on `base_branch`, the file that the pattern or an override gives for the object, with each field at the bad value Sardar found. For scenario G that is `DestinationRule/ledger-service` with `maxConnections: 20` under `spec.trafficPolicy.connectionPool.tcp` and `http1MaxPendingRequests: 10` under `spec.trafficPolicy.connectionPool.http`. With the shipped pattern the file is `example-namespace/destinationrule/ledger-service.yaml`.
2. `gh auth status` shows a login that can push to the repository.
3. Set `remote: owner/repo`, or start the worker with `CHA_BAGAN_GITOPS_REMOTE=owner/repo` so a private repository's name stays out of Git. Then set `remediation_adapter: git`, and restart the worker.
4. Approve and run the Git fix. The pull request link appears in the incident's history.

Tested live on 5 Dec 2026 on the team's private demo repository: scenario G through the API and the worker opened a real pull request from `sardar/inc-0001-act-0002` into `main`. Its diff changes only `maxConnections` 20 to 200 and `http1MaxPendingRequests` 10 to 1024, and keeps the file's comment.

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
- The proposal to the company repository, with a local bare repository and a fake `gh` (`tests/adapters/test_company_repo.py`, `tests/api/test_company_pr.py`): the branch from the latest base with only the mapped field changed and the commit message checked, the pull request's base, head and title, one commit and one pull request after two runs, a wrong old value and a missing file or field refused with no commit, a refused push and a failed clone recorded with no token in the reason, `gh` missing, a local-path remote that gets the branch only, an ID with odd characters giving a safe branch name, and an empty `remote` changing nothing.
- The direct adapter with a fake `kubectl`: an allowed change, a refused kind, a refused namespace, no context, a failed dry run, a read-back mismatch, a timeout, and the undo data.
- Through the API with the fake: an approved change, a failed dry run that escalates, an unapproved action and a recent human change, both refused before any `kubectl` call, and the simulator default never calling `kubectl`.

Not tested: a real cluster, a real Argo CD or Flux controller, real RBAC, and a real kubeconfig. No automated test calls a real `gh` or pushes to a real remote. The pull request on a real GitHub repository was tested once by hand (above).

## Not done

- Watching the pull request: Sardar does not see the merge or the sync, so the incident does not move when a person merges it.
- Verifying recovery after the controller's sync. The verify step still reads the simulated telemetry, as it does today, so the recovery shown can come before the cluster changes.
- Namespace per object: the direct adapter works in one configured namespace.
- Undo: the before-values are recorded, but no undo command is wired in.
