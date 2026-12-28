# 21–24 · Service routing and DNS

[Overview](../README.md) · [Setup](start.md) · [Architecture](architecture.md) · [Report template](incident-report.md)

In these cases a separate client Pod requests the demo Service on TCP port 80. The last diagnostic command should fail before repair. The tiny image has no shell. Run its built-in HTTP client directly.

![Service traffic diagnosis from the client to the listening Pod](routing.svg)

## Run one case at a time

Start the [disposable cluster](start.md) first. Define these helpers once in Bash at the repository root. The case number selects an isolated namespace. Only run the repair after collecting evidence.

```bash
incident() {
  ID="$1"
  python3 lab.py break "$ID"
}
k() { bash cluster.sh k -n "incident-$ID" "$@"; }
repair() {
  python3 lab.py diff "$ID" && python3 lab.py fix "$ID"
}
finish() { python3 lab.py clean "$ID"; }
```

For each case, run the command block, compare your observations with the diagnosis, then run `repair`. Repeat only the diagnostic commands that follow `incident`, excluding any previous-container logs if the recovered Pod has never restarted. Use `finish` after verification. The runner checks an actual HTTP response on every repair. A successful repair leaves the namespace available until cleanup.

## 21 Service selects no Pods

The backend is Ready. A client request still fails.

```bash
incident 21
k get pods --show-labels
k get service demo -o jsonpath='{.spec.selector}'
k get endpointslices -l kubernetes.io/service-name=demo -o yaml
k exec deploy/client -- /probe check
```

**Diagnosis** — The selector requires `app=absent`. Ready Pods carry `app=demo`. The Service name can resolve even with no ready destinations. Empty EndpointSlices may contain a null endpoints field.

**Repair** — Change only the Service selector to match the intended workload. Confirm the full label set before admitting traffic.

**Verify** — One ready endpoint names the demo Pod. Repeat the client request and compare the output with `k get pods -l app=demo`.

## 22 Service points at the wrong port

DNS resolves and there is a ready endpoint, but the TCP request fails.

```bash
incident 22
k get svc demo -o yaml
k get endpointslices -l kubernetes.io/service-name=demo -o yaml
k logs deploy/demo
k exec deploy/client -- /probe check
```

**Diagnosis** — The Service accepts port 80 and directs traffic to 9090. The application actually listens on 8080. A declared container port alone is not proof of a listening process. Compare with application logs and a request.

**Repair** — Set `targetPort` to 8080. Leave port 80 and the selector unchanged.

**Verify** — Check that the EndpointSlice now lists 8080. The same client request returns the selected Pod name without an application restart.

## 23 Wrong namespace in the DNS name

A client reports `no such host` even though the Service exists.

```bash
incident 23
k get service demo
k get deploy client -o jsonpath='{.spec.template.spec.containers[0].env}'
k get endpointslices -o wide
k exec deploy/client -- /probe check
```

**Diagnosis** — The client requests `demo.absent.svc.cluster.local.`. The Service belongs to `incident-23`. This isolated negative answer does not establish a CoreDNS outage.

**Repair** — Correct the namespace segment. This cluster uses the default cluster domain. Confirm the domain in other environments before hardcoding it.

**Verify** — The repaired client targets `demo.incident-23.svc.cluster.local.` and returns the Pod name. The Service and backend are unchanged.

## 24 Client bypasses cluster DNS

The same Service is present and has endpoints, but the client sends queries to loopback.

```bash
incident 24
k get deploy client -o jsonpath='{.spec.template.spec.dnsPolicy} {.spec.template.spec.dnsConfig}'
k get svc demo
k get endpointslices -o wide
k exec deploy/client -- /probe check
```

**Diagnosis** — A Pod-specific DNS policy of `None` with nameserver `127.0.0.1` points to a resolver that does not exist in this Pod. Distinguish this from a cluster-wide resolver problem using the client error and its configuration.

**Repair** — Restore default `ClusterFirst` behavior by removing the override. Do not restart CoreDNS to solve a single workload's bad resolver configuration.

**Verify** — Confirm the replacement has cluster DNS configured. The unchanged Service name resolves and the HTTP response identifies the ready Pod.

## Further reading

[Debug Services](https://kubernetes.io/docs/tasks/debug/debug-application/debug-service/) · [DNS troubleshooting](https://kubernetes.io/docs/tasks/administer-cluster/dns-debugging-resolution/) · [Pod DNS policies](https://kubernetes.io/docs/concepts/services-networking/dns-pod-service/)
