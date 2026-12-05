#!/usr/bin/env bash
# Loads the DestinationRule type, the payments namespace, Sardar's narrow role and the demo object (scenario A's
# broken values) into the local API server from start.sh. Run it again to put the broken values back.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
K=${CHA_K8S_HOME:-$ROOT/.stack/k8s}
kc() { "$K/bin/kubectl" --kubeconfig="$K/kubeconfig" --context=chaops-local-admin "$@"; }
for i in $(seq 1 30); do kc get --raw /readyz >/dev/null 2>&1 && break; sleep 1; done
kc apply -f "$ROOT/ops/k8s-local/destinationrule-crd.yaml"
kc wait --for=condition=Established crd/destinationrules.networking.istio.io --timeout=30s
kc apply -f "$ROOT/ops/k8s-local/demo.yaml"
kc apply -f "$ROOT/ops/k8s-local/ledger-service.yaml"
echo "Sardar's own login may only do this:"
"$K/bin/kubectl" --kubeconfig="$K/kubeconfig" --context=chaops-local auth can-i --list -n payments | grep -i destinationrules
