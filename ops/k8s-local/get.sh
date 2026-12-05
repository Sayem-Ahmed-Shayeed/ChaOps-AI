#!/usr/bin/env bash
# Downloads kubectl, kube-apiserver and etcd (about 167 MB) into .stack/k8s/bin and checks each against its
# official SHA-256 checksum. Official sources only: dl.k8s.io and the etcd-io/etcd GitHub releases. No sudo.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
K=${CHA_K8S_HOME:-$ROOT/.stack/k8s}
KUBE=v1.31.4; ETCD=v3.5.17
mkdir -p "$K/dl" "$K/bin"
cd "$K/dl"
for f in kubectl kube-apiserver; do
  curl -sSfL -o "$f" "https://dl.k8s.io/release/$KUBE/bin/linux/amd64/$f"
  curl -sSfL -o "$f.sha256" "https://dl.k8s.io/release/$KUBE/bin/linux/amd64/$f.sha256"
  echo "$(cat "$f.sha256")  $f" | sha256sum -c -
done
curl -sSfL -o "etcd-$ETCD-linux-amd64.tar.gz" "https://github.com/etcd-io/etcd/releases/download/$ETCD/etcd-$ETCD-linux-amd64.tar.gz"
curl -sSfL -o SHA256SUMS "https://github.com/etcd-io/etcd/releases/download/$ETCD/SHA256SUMS"
grep " etcd-$ETCD-linux-amd64.tar.gz$" SHA256SUMS | sha256sum -c -
install -m 755 kubectl kube-apiserver "$K/bin/"
tar -xzf "etcd-$ETCD-linux-amd64.tar.gz" --strip-components=1 -C "$K/bin" "etcd-$ETCD-linux-amd64/etcd"
echo "kubectl, kube-apiserver and etcd are in $K/bin"
