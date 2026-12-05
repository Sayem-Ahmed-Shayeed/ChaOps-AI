#!/usr/bin/env bash
# A real Kubernetes API server on 127.0.0.1 for the direct Kubernetes adapter (docs/real-cluster.md).
# Only etcd and kube-apiserver run: objects are stored, checked (server-side dry run) and patched for real,
# but there are no nodes, no pods and no mesh, so no traffic changes. Stop it with Ctrl+C.
# First run ops/k8s-local/get.sh. Then, in another terminal: ops/k8s-local/setup.sh
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
K=${CHA_K8S_HOME:-$ROOT/.stack/k8s}
B=$K/bin; S=$K/state
PORT=${CHA_K8S_PORT:-16443}; ETCD=${CHA_K8S_ETCD_PORT:-22379}
mkdir -p "$S/pki/serving" "$S/etcd"
if [ ! -f "$S/pki/sa.key" ]; then  # keys and the two login tokens, made once and kept private (mode 600)
  openssl genrsa -out "$S/pki/sa.key" 2048 2>/dev/null
  openssl rsa -in "$S/pki/sa.key" -pubout -out "$S/pki/sa.pub" 2>/dev/null
  printf '%s,admin,admin,"system:masters"\n%s,chaops-sardar,chaops-sardar\n' \
    "$(openssl rand -hex 24)" "$(openssl rand -hex 24)" > "$S/pki/tokens.csv"
  chmod 600 "$S/pki/sa.key" "$S/pki/tokens.csv"
fi
admin=$(sed -n 1p "$S/pki/tokens.csv" | cut -d, -f1)
sardar=$(sed -n 2p "$S/pki/tokens.csv" | cut -d, -f1)
umask 077
cat > "$K/kubeconfig" <<KUBE
apiVersion: v1
kind: Config
clusters:
- name: chaops-local
  cluster: {server: "https://127.0.0.1:$PORT", insecure-skip-tls-verify: true}
users:
- {name: admin, user: {token: "$admin"}}
- {name: chaops-sardar, user: {token: "$sardar"}}
contexts:
- {name: chaops-local-admin, context: {cluster: chaops-local, user: admin}}
- {name: chaops-local, context: {cluster: chaops-local, user: chaops-sardar}}
current-context: chaops-local-admin
KUBE
trap 'kill $(jobs -p) 2>/dev/null' EXIT
"$B/etcd" --data-dir "$S/etcd" --listen-client-urls "http://127.0.0.1:$ETCD" --advertise-client-urls "http://127.0.0.1:$ETCD" \
  --listen-peer-urls "http://127.0.0.1:$((ETCD + 1))" --initial-advertise-peer-urls "http://127.0.0.1:$((ETCD + 1))" \
  --initial-cluster "default=http://127.0.0.1:$((ETCD + 1))" > "$K/etcd.log" 2>&1 &
sleep 2
"$B/kube-apiserver" --etcd-servers="http://127.0.0.1:$ETCD" --bind-address=127.0.0.1 --advertise-address=127.0.0.1 \
  --secure-port="$PORT" --cert-dir="$S/pki/serving" --token-auth-file="$S/pki/tokens.csv" --authorization-mode=RBAC \
  --service-account-issuer=https://kubernetes.default.svc --service-account-key-file="$S/pki/sa.pub" \
  --service-account-signing-key-file="$S/pki/sa.key" --service-cluster-ip-range=10.96.0.0/16 > "$K/apiserver.log" 2>&1 &
echo "Kubernetes API on https://127.0.0.1:$PORT (kubeconfig: $K/kubeconfig). Logs: $K/apiserver.log"
wait
