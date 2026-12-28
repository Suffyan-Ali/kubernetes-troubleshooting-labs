#!/usr/bin/env bash
# One local kind cluster per checkout. Never modify the default kubeconfig.
set -euo pipefail
cd "$(dirname "$0")"
export PATH="$PWD/.tools:$PATH"
export KUBECONFIG="$PWD/.state/config"
umask 077
name_file=.state/name
read_name() {
  name=$(cat "$name_file")
  [[ $name =~ ^triage-[0-9a-f]{12}$ ]] || { echo "Invalid cluster name"; exit 1; }
}
case ${1:-} in
  tools)
    [[ $(uname -sm) == 'Linux x86_64' ]] || { echo "Use upstream binaries for your platform"; exit 1; }
    mkdir -p .tools
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    curl -fsSL --retry 3 --max-time 180 https://github.com/kubernetes-sigs/kind/releases/download/v0.33.0/kind-linux-amd64 -o "$tmp/kind"
    echo "aee6151561422756b764a4ae28e7f44cda5af5a9eead3cc9985112b1de8d8e0d  $tmp/kind" | sha256sum -c -
    install -m 0755 "$tmp/kind" .tools/kind
    curl -fsSL --retry 3 --max-time 180 https://dl.k8s.io/release/v1.37.0/bin/linux/amd64/kubectl -o "$tmp/kubectl"
    echo "6129359f4e1f3848a5572ccb0b26cf28b8ca08cef38c95a765b2f64a2c961a2f  $tmp/kubectl" | sha256sum -c -
    install -m 0755 "$tmp/kubectl" .tools/kubectl
    ;;
  up)
    for dep in docker go kind kubectl python3; do command -v "$dep" >/dev/null || { echo "Missing $dep"; exit 1; }; done
    docker info >/dev/null
    mkdir -p reports
    CGO_ENABLED=0 GOOS=linux go build -trimpath -o reports/probe .
    docker build -t triage.local/probe:v1 .
    mkdir .state || { echo "Lab state exists. Inspect .state/name before cleanup."; exit 1; }
    name="triage-$(python3 -c 'import secrets; print(secrets.token_hex(6))')"
    echo "$name" > "$name_file"
    kind create cluster --name "$name" --kubeconfig "$KUBECONFIG" --wait 150s \
      --image kindest/node:v1.37.0@sha256:a1ed56cfb0e7b93589bdf97c8cd566405a265939e3620fc4f5de89adff580ae5
    kind load docker-image triage.local/probe:v1 --name "$name"
    kubectl --context "kind-$name" -n kube-system rollout status deploy/coredns --timeout=150s
    echo "Ready: kind-$name"
    ;;
  k)
    read_name
    shift
    exec kubectl --context "kind-$name" "$@"
    ;;
  down)
    if [[ ! -f $name_file ]]; then echo "No recorded lab cluster"; exit 0; fi
    read_name
    kind delete cluster --name "$name" --kubeconfig "$KUBECONFIG"
    rm -f "$KUBECONFIG" "$name_file"
    rmdir .state
    ;;
  *) echo 'Usage: bash cluster.sh tools|up|k|down'; exit 2 ;;
esac
