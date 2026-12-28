# 01–10 · Container startup and health

[Overview](../README.md) · [Setup](start.md) · [Architecture](architecture.md) · [Report template](incident-report.md)

Follow the order in which the kubelet prepares a Pod. An image or environment error can prevent the process from ever starting. When the process runs, its exit history and probe Events tell different stories.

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

## 01 CrashLoopBackOff after a configuration error

The same container starts repeatedly. The displayed backoff status gives no root cause.

```bash
incident 01
k get pod -l app=demo -o jsonpath='{.items[0].status.containerStatuses[0]}'
k logs deploy/demo --previous
k describe pod -l app=demo
```

**Diagnosis** — The previous process reports `invalid configuration: missing region` and exits with code 42. That code belongs to this application. Kubernetes delays further retries after repeated exits.

**Repair** — Replace the deliberately invalid argument with `serve`. In a real incident, compare the failed revision with the last known working configuration before rolling back.

**Verify** — The replacement container logs its listener and remains Ready. Check its restart count again after a few probe intervals.

## 02 ImagePullBackOff

The application has no logs and never starts.

```bash
incident 02
k get deploy demo -o jsonpath='{.spec.template.spec.containers[0].image}'
k describe pod -l app=demo
k get events --sort-by=.metadata.creationTimestamp
```

**Diagnosis** — `registry.invalid` cannot supply the image. Pull events precede the retry delay. A real `unauthorized` error, a missing manifest and DNS failure require different responses.

**Repair** — Select the image already loaded into kind and set `imagePullPolicy` to `Never` for this isolated lab. For a registry deployment, verify the digest, pull permissions and node connectivity.

**Verify** — The replacement shows an image ID and a Ready container. Check the current Pod UID before interpreting old pull events.

## 03 OOMKilled

The process is killed shortly after startup.

```bash
incident 03
k get pods -l app=demo -o jsonpath='{.items[0].status.containerStatuses[0].lastState}'
k get deployment demo -o jsonpath='{.spec.template.spec.containers[0].resources}'
k describe pod -l app=demo
```

**Diagnosis** — The program touches 48 MiB of pages with a 24 MiB container limit. Require the termination reason `OOMKilled`. Exit 137 alone also occurs after other SIGKILL events. Compare with [node eviction](systems.md#28-memory-pressure-and-eviction).

**Repair** — Keep the workload constant and raise the lab limit to 96 MiB. In production, measure the working set, investigate leaks and size requests independently.

**Verify** — Look for a stable new Pod under the same allocation. Confirm no new OOM termination and match the HTTP identity.

## 04 Init container failure

The application waits even though its own image is present.

```bash
incident 04
k get pods -o jsonpath='{.items[0].status.initContainerStatuses}'
k logs deploy/demo -c prepare --previous
k describe pod -l app=demo
```

**Diagnosis** — The `prepare` init container exits 42. The Pod may display `Init:Error` while a separate `BackOff` Event records the retries. Run `k get events --sort-by=.metadata.creationTimestamp` to correlate them. Regular containers wait until this initialization step completes. Restarting only the main process cannot correct the input.

**Repair** — Use the valid initialization mode. Keep the prerequisite intact and correct its inputs.

**Verify** — The init container terminates with exit code zero. The main container becomes Ready and serves its Pod name.

## 05 Missing Secret reference

The kubelet reports `CreateContainerConfigError` before launching the process.

```bash
incident 05
k describe pod -l app=demo
k get secret settings
k get deploy demo -o jsonpath='{.spec.template.spec.containers[0].env}'
```

**Diagnosis** — An environment variable refers to a Secret named `absent`. The fixture has a Secret named `settings` in the same namespace. Metadata is enough to identify the mismatch.

**Repair** — Correct `secretKeyRef.name`. Avoid printing Secret values or embedding credentials in a manifest.

**Verify** — The Pod starts and its readiness probe passes. Check that the new Pod references the expected object by name.

## 06 Missing ConfigMap key

The referenced configuration object exists, but startup still fails.

```bash
incident 06
k get configmap settings -o jsonpath='{.data}'
k get deploy demo -o jsonpath='{.spec.template.spec.containers[0].env}'
k describe pod -l app=demo
```

**Diagnosis** — The application requests `zone` and the ConfigMap supplies `region`. The kubelet builds the environment before starting the process.

**Repair** — Align `configMapKeyRef.key` with `region`. Existing processes need replacement to consume a changed environment value.

**Verify** — The new container is Ready. Compare the new template's key with the ConfigMap and check the service response.

## 07 Running but never Ready

The process responds, but Kubernetes excludes it from ready Service destinations.

```bash
incident 07
k get pod -l app=demo
k describe pod -l app=demo
k get endpointslices -o yaml
```

**Diagnosis** — The readiness probe requests `/wrong` and receives HTTP 404. A failed readiness probe alone leaves the process running and marks the endpoint unready.

**Repair** — Use `/ready`. Preserve a meaningful traffic check instead of disabling readiness.

**Verify** — Ready becomes true, the endpoint condition changes to ready and the response matches the selected Pod.

## 08 Liveness probe restart loop

The process starts correctly, then restarts after several seconds.

```bash
incident 08
k describe pod -l app=demo
k get events --sort-by=.metadata.creationTimestamp
k logs deploy/demo --previous
```

**Diagnosis** — The liveness request repeatedly returns 404. Look for `Unhealthy` followed by container termination. The old process may have logged a successful startup.

**Repair** — Point liveness at the working local handler. In a real service, avoid liveness checks that fail whenever a remote dependency is slow.

**Verify** — Watch the new Pod longer than the three failed two-second checks that caused the loop. The restart counter must stay stable.

## 09 Startup probe blocks readiness

The process starts, but normal readiness checking never succeeds.

```bash
incident 09
k get deploy demo -o jsonpath='{.spec.template.spec.containers[0].startupProbe}'
k describe pod -l app=demo
k get pod -l app=demo -o jsonpath='{.items[0].status.containerStatuses[0].started}'
```

**Diagnosis** — The startup probe checks a nonexistent path. A configured startup probe gates readiness and liveness. Repeated startup failure leads to restarts.

**Repair** — Correct the path. Additional time helps slow starts only if the target can eventually succeed.

**Verify** — The container reports `started=true` and Ready. Confirm that restarts stop and HTTP succeeds.

## 10 Read-only root filesystem

The container exits while creating a local status file.

```bash
incident 10
k logs deploy/demo --previous
k get deploy demo -o jsonpath='{.spec.template.spec.containers[0].securityContext}'
k describe pod -l app=demo
```

**Diagnosis** — The Go process writes to `/tmp/status` on a read-only root filesystem. Check the actual error. A permissions error may instead point to UID, ownership or mount mode.

**Repair** — Mount a bounded `emptyDir` at `/tmp`. Keep the root filesystem read-only and preserve the non-root UID. This cache may be discarded when the Pod is replaced.

**Verify** — Check the writable mount and retained security context. Startup now completes and the Pod responds.

## Further reading

[Debug Pods](https://kubernetes.io/docs/tasks/debug/debug-application/debug-pods/) · [Probe behavior](https://kubernetes.io/docs/concepts/configuration/liveness-readiness-startup-probes/) · [Container memory limits](https://kubernetes.io/docs/tasks/configure-pod-container/assign-memory-resource/)
