# 11–20 · Scheduling, volumes and rollouts

[Overview](../README.md) · [Setup](start.md) · [Architecture](architecture.md) · [Report template](incident-report.md)

First ask whether a Pod exists. If it does, check whether the scheduler assigned a node. A missing Pod leads to a different investigation from an unbound Pod or a scheduled Pod waiting for files.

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

## 11 No node matches the selector

The Pod is Pending with no assigned node.

```bash
incident 11
k get pod -o wide
k describe pod -l app=demo
k get nodes --show-labels
```

**Diagnosis** — The Pod requires `lab.example/missing=true`. The only node lacks that label. A hard selector filters out a node even when it has free CPU.

**Repair** — Replace the artificial constraint with `kubernetes.io/os=linux`. In a real cluster, confirm the placement requirement before changing a label that other workloads trust.

**Verify** — Check the assigned node, compare its labels to the selector and confirm the Pod is Ready.

## 12 Insufficient CPU

The scheduler reports `Insufficient cpu`, even on an idle node.

```bash
incident 12
k describe pod -l app=demo
k get nodes -o custom-columns=NODE:.metadata.name,CPU:.status.allocatable.cpu
k describe nodes
```

**Diagnosis** — A request of 100000 CPU cores exceeds this node's allocatable capacity. Scheduling accounts for admitted requests. A low instantaneous usage reading cannot make this request fit.

**Repair** — Use 25m requested and 250m limited for the small demo. Check real demand before reducing any production request and add capacity when justified.

**Verify** — Check that the node assignment appears and that the Service answers. Compare the new request with the node's allocated resources.

## 13 Insufficient memory

The container never starts. The scheduler reports `Insufficient memory`.

```bash
incident 13
k get pod -o wide
k describe pod -l app=demo
k get nodes -o custom-columns=NODE:.metadata.name,MEMORY:.status.allocatable.memory
```

**Diagnosis** — The request is 1 PiB. There is no container exit history because scheduling failed. Contrast this with [case 03](workloads.md#03-oomkilled), which executes and exceeds a limit.

**Repair** — Restore the demo's configured budget of 12 MiB requested and 96 MiB limited. Verify real workloads against observed working sets and headroom.

**Verify** — A node is selected, the process starts and no new scheduler failure appears on the replacement Pod.

## 14 Impossible required Pod affinity

A Pod is Pending even though node labels and resources appear adequate.

```bash
incident 14
k get deploy demo -o jsonpath='{.spec.template.spec.affinity}'
k get pods -l app=absent --show-labels
k describe pod -l app=demo
```

**Diagnosis** — The required affinity term needs an `app=absent` Pod on the same hostname. No such peer exists. The incoming Pod does not match that peer selector either.

**Repair** — Remove this artificial dependency. If colocation is an optimization in a real workload, review a preferred term with the service owner.

**Verify** — Confirm the new Pod is bound and serving. Check other workloads before changing any real affinity rule.

## 15 Missing claim for temporary storage

The scheduler reports a missing persistent volume claim.

```bash
incident 15
k get pvc
k describe pod -l app=demo
k get deploy demo -o jsonpath='{.spec.template.spec.volumes}'
```

**Diagnosis** — The template references `missing-scratch`. This lab workload only needs a temporary directory. A missing claim is a different failure from an existing but unbound PVC.

**Repair** — Use a bounded `emptyDir` only because the files are disposable here. For durable data, stop and identify the original claim, data ownership and recovery point. Never substitute empty storage for missing application data.

**Verify** — Check the mounted volume source and Pod readiness. For a real persistent workload, include a data integrity check.

## 16 ConfigMap volume fails to mount

A scheduled Pod remains in container creation with `FailedMount` Events.

```bash
incident 16
k get pod -o wide
k get configmap settings
k describe pod -l app=demo
```

**Diagnosis** — The kubelet cannot mount a ConfigMap named `absent`. The available object is named `settings`. Expect volume setup Events before there are application logs.

**Repair** — Correct the volume reference while keeping the read-only mount at `/files`.

**Verify** — Inspect the replacement's volume description. The container starts and returns the expected HTTP body.

## 17 Projected Secret key is absent

A Secret exists, yet the kubelet reports a projection error.

```bash
incident 17
k describe pod -l app=demo
k get secret settings -o go-template='{{range $k, $v := .data}}{{println $k}}{{end}}'
k get deploy demo -o jsonpath='{.spec.template.spec.volumes}'
```

**Diagnosis** — The item requests `zone` and the Secret only defines `region`. The template controls both the source key and destination filename. Inspect keys without printing values.

**Repair** — Select `region` as the source key and keep the expected filename. Do not mark a required Secret optional just to unblock startup.

**Verify** — The projected volume becomes available and the replacement is Ready. Check for fresh mount errors on that Pod.

## 18 ReplicaSet cannot create the Pod

The Deployment and ReplicaSet exist but there is no application Pod.

```bash
incident 18
k get deployment,rs,pods
k describe rs -l app=demo
k get serviceaccounts
```

**Diagnosis** — The ReplicaSet reports `FailedCreate` because the template specifies an unknown ServiceAccount. The scheduler never receives a Pod. Pod logs cannot explain an admission failure.

**Repair** — Select the lab's default ServiceAccount with token automount disabled. Use a dedicated least-privilege identity if an actual application needs API access.

**Verify** — The new ReplicaSet creates a Pod, its ready count reaches one and the HTTP check passes.

## 19 Namespace quota rejects creation

There is no Pod, even though the node has available CPU.

```bash
incident 19
k describe quota budget
k describe rs -l app=demo
k get deploy demo -o jsonpath='{.spec.template.spec.containers[0].resources.requests}'
```

**Diagnosis** — The namespace permits 100m of requested CPU, but this Pod requests 200m. Look for `exceeded quota` on the ReplicaSet. The scheduler never evaluates this change.

**Repair** — Return to the demo request of 25m. Leave the budget in place. Size requests using evidence before negotiating a higher quota.

**Verify** — The quota's used requests settle at 25m and the admitted Pod becomes Ready.

## 20 Deployment progress deadline exceeded

The Deployment fails to progress and reports `ProgressDeadlineExceeded`.

```bash
incident 20
k get deploy demo -o jsonpath='{.status.conditions}'
k rollout history deploy/demo
k describe pod -l app=demo
k get endpointslices -o wide
```

**Diagnosis** — A readiness HTTP 404 prevents the single replica from becoming available. The 15-second progress deadline exposes the controller's failure signal. Reporting the deadline does not automatically roll back a deployment.

**Repair** — Restore `/ready` in the Pod template. This is an initial failed rollout, so there is no previously successful lab revision to undo. For an established service, assess rollback compatibility and the source of truth first.

**Verify** — Run `k rollout status deploy/demo --timeout=60s` and check the responding Pod. Its current generation should match the generation seen by the Deployment controller.

## Further reading

[Scheduling constraints](https://kubernetes.io/docs/concepts/scheduling-eviction/assign-pod-node/) · [Persistent volumes](https://kubernetes.io/docs/concepts/storage/persistent-volumes/) · [Resource quotas](https://kubernetes.io/docs/concepts/policy/resource-quotas/) · [Deployment status](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)
