# 25–36 · Infrastructure incident investigations

[Home](../README.md) · [Runnable workloads](workloads.md) · [Placement](placement.md) · [Networking](network.md) · [Incident report](incident-report.md)

These are **illustrative case studies** with synthetic evidence. They have no fault injector. The lab does not stop containerd, fill disks, isolate etcd or change certificates. Try each case by covering the explanation and identifying the smallest additional observation that would confirm your hypothesis.

The commands below are diagnostic examples for an authorized environment with the relevant topology. Confirm `kubectl config current-context` first. Replace `$NODE`, `$NS`, `$POD`, `$PVC`, `$DEPLOY` and `$SC` with actual resource names. Run host commands only on a node that you administer. A managed control plane may require provider health reports and support. Preserve timestamps and redact sensitive details before sharing logs.

## 25 NodeNotReady after a lost heartbeat

**Evidence** — One worker shows `Ready=Unknown`. Its Lease has stopped renewing. Other workers are still updating their Leases.

```bash
kubectl describe node "$NODE"
kubectl -n kube-node-lease get lease "$NODE" -o yaml
sudo systemctl status kubelet --no-pager
sudo journalctl -u kubelet --since '15 min ago' --no-pager
```

**Reasoning** — A stale Lease means the control plane stopped hearing from the node. In this case the local kubelet is running and logs API connection timeouts after a routing change. A stopped kubelet can produce the same control-plane symptom. Check the route and API endpoint reachability from the affected host.

**Repair** — Restore the approved route to the API endpoint. Keep the node out of new scheduling until the host and its workloads are accounted for. Avoid forcing replacement of a stateful writer while its original host may still be running.

**Verify** — Check multiple successive renewals, `Ready=True` and successful service traffic. Confirm that workloads did not acquire duplicate writers.

## 26 Container runtime unavailable

**Evidence** — The kubelet reports `container runtime is down`. A local CRI request cannot reach the containerd socket. Other nodes remain healthy.

```bash
sudo systemctl status containerd --no-pager
sudo journalctl -u containerd -u kubelet --since '15 min ago' --no-pager
sudo crictl --runtime-endpoint unix:///run/containerd/containerd.sock info
df -h /var/lib/containerd
```

**Reasoning** — In this example containerd stopped after a configuration change and its journal reports a parse error. Compare the configured kubelet runtime endpoint with the actual socket first. A wrong `crictl` endpoint can mislead an investigator.

**Repair** — Isolate this node through the approved maintenance process. Restore the last verified containerd configuration for its installed version. Bring the runtime back under supervision. Avoid deleting the runtime's data directory.

**Verify** — CRI reports runtime and network readiness, the node becomes Ready, and a fresh Pod sandbox can start and serve traffic.

## 27 DiskPressure with free bytes

**Evidence** — New Pods cannot start on one worker. `DiskPressure=True`, yet the filesystem has 40% of its bytes free.

```bash
kubectl describe node "$NODE"
df -h /var/lib/kubelet /var/lib/containerd /var/log
df -i /var/lib/kubelet /var/lib/containerd /var/log
sudo journalctl -u kubelet --since '30 min ago' --no-pager
```

**Reasoning** — The image filesystem still has space, but the node filesystem has exhausted inodes. A log exporter is creating many tiny files. Check the exact filesystem behind the eviction signal before acting.

**Repair** — Stop the source of the file growth and use the service's retention process to reclaim approved files. Preserve incident logs. Never manually erase container runtime layers or Pod volume directories.

**Verify** — Free inodes recover and remain stable. Check that the pressure condition clears after the transition period and a new workload can start.

## 28 Memory pressure and eviction

**Evidence** — A Pod shows `Failed` with reason `Evicted`. The message names low available node memory. Another Pod on that node increased its usage.

```bash
kubectl -n "$NS" describe pod "$POD"
kubectl describe node "$NODE"
kubectl top pods -A --sort-by=memory
sudo journalctl -u kubelet --since '20 min ago' --no-pager
```

**Reasoning** — The kubelet evicted the Pod under node pressure. The evicted Pod may be a victim of another workload's usage. `kubectl top` needs a metrics API and shows a current sample. Consult historical data for the incident window. Contrast with [container OOM](workloads.md#03-oomkilled).

**Repair** — Reclaim capacity through approved scaling or workload changes. Address the actual growth source and review requests, priority and limits. Increasing every limit can worsen node pressure.

**Verify** — Check available memory over a representative period, replacement readiness, the node condition and the absence of new evictions.

## 29 Pod sandbox creation fails

**Evidence** — Pods are assigned to one node but stuck in `ContainerCreating`. Repeated `FailedCreatePodSandBox` Events include `failed to allocate IP`.

```bash
kubectl -n "$NS" describe pod "$POD"
kubectl get pods -A --field-selector "spec.nodeName=$NODE" -o wide
kubectl get daemonsets -A
sudo journalctl -u kubelet -u containerd --since '20 min ago' --no-pager
```

**Reasoning** — The runtime reaches network setup but the CNI plugin has exhausted its address allocation. Compare plugin health and address accounting on a healthy node. Cloud CNI providers can have per-node and subnet limits.

**Repair** — Use the provider's supported procedure to restore IP capacity or add nodes with available addresses. Reconcile stale allocations through the plugin. Avoid editing network state files by hand.

**Verify** — A replacement sandbox acquires an address. Confirm DNS, same-node and cross-node requests with the intended policy in force.

## 30 CoreDNS cannot watch EndpointSlices

**Evidence** — Multiple clients get `SERVFAIL` for new headless Service names. CoreDNS is Running. Logs contain `forbidden` when watching EndpointSlices.

```bash
kubectl -n kube-system get svc kube-dns
kubectl -n kube-system get endpointslices -l kubernetes.io/service-name=kube-dns
kubectl -n kube-system logs deploy/coredns --since=10m
kubectl -n kube-system get deploy coredns -o jsonpath='{.spec.template.spec.serviceAccountName}'
kubectl get clusterrole system:coredns -o yaml
```

**Reasoning** — A recent RBAC change removed list or watch access. A healthy DNS process still needs API data. Compare role bindings and the actual ServiceAccount with the distribution's supported configuration. Names can vary across installations.

**Repair** — Restore the required read permissions through the managed add-on or reviewed RBAC source. Avoid granting cluster-admin. Reconcile the add-on and check for successful cache synchronization.

**Verify** — Test a known name and a newly created fixture from two namespaces. Include both A or AAAA resolution as applicable and a real application request. Check for fresh permission errors.

## 31 Persistent volume cannot attach to a second node

**Evidence** — A StatefulSet Pod moved nodes and remains in `ContainerCreating` with a multi-attach error. Its PVC is Bound.

```bash
kubectl -n "$NS" describe pod "$POD"
kubectl -n "$NS" describe pvc "$PVC"
kubectl get volumeattachments.storage.k8s.io -o wide
kubectl get nodes -o wide
```

**Reasoning** — A single-node writable disk is still attached to the previous node. Bound describes claim selection. It does not prove the disk was attached, mounted or made available to this process. `ReadWriteOnce` permits multiple consumers on one node when the driver supports it.

**Repair** — Confirm the old writer has stopped or is fenced. Coordinate the supported CSI detach and attach procedure with the storage owner. Preserve the PVC and never force-detach a live writer.

**Verify** — Confirm one intended attachment, a successful mount, correct application data, and a controlled read or write consistency check approved by the data owner.

## 32 A claim and its consumer disagree on topology

**Evidence** — The claim remains Pending with `WaitForFirstConsumer`. The scheduler reports no matching storage topology. A new node selector restricts the Pod to a different zone.

```bash
kubectl -n "$NS" describe pvc "$PVC"
kubectl -n "$NS" describe pod "$POD"
kubectl get storageclass "$SC" -o yaml
kubectl get nodes -L topology.kubernetes.io/zone
```

**Reasoning** — Waiting before a consumer exists is expected with delayed binding. Here a consumer exists, but its required placement and the StorageClass's allowed zones have an empty intersection. Compare CSI capacity and any existing PV node affinity too.

**Repair** — Choose compatible compute and storage placement for new data. For an existing bound volume, evaluate moving compute to its zone or using a reviewed snapshot and migration plan.

**Verify** — The expected volume binds, the node falls in the supported topology, and the workload can access its data.

## 33 API endpoint presents an expired certificate

**Evidence** — Multiple clients report `x509: certificate has expired or is not yet valid`. The host clock and the certificate issuer need independent checks.

```bash
date -u
timedatectl status
openssl s_client -connect "$API_HOST:6443" -servername "$API_HOST" </dev/null 2>/dev/null | openssl x509 -noout -subject -issuer -dates
sudo kubeadm certs check-expiration
```

**Reasoning** — Set `API_HOST` to an authorized API DNS name and use its actual port. Inspect validity dates without sending credentials. The final command applies to a kubeadm-managed host. In this case clients agree on time and the API serving certificate is expired. A load balancer could also terminate TLS.

**Repair** — Identify the certificate owner and use the supported rotation and staged restart process for that component. For a managed control plane, involve the provider. Keep normal TLS validation enabled.

**Verify** — Validate the new chain and hostname with the trusted CA. Confirm `kubectl get --raw='/readyz?verbose'` and routine authenticated reads against each intended API endpoint.

## 34 etcd loses quorum

**Evidence** — API writes time out. A three-member etcd cluster has two members isolated after a network change. One endpoint remains reachable.

```bash
kubectl get --raw='/readyz?verbose'
etcdctl endpoint status --cluster --write-out=table
etcdctl endpoint health --cluster
etcdctl member list --write-out=table
```

**Reasoning** — Use the platform's authorized etcd administration environment with endpoints and mutual TLS already configured. The health command tests proposal commitment. A three-member voting cluster requires two votes. One responding member cannot make progress by itself. Check peer connectivity, leader state, storage latency and member logs. A failed API request may prevent the first command from returning.

**Repair** — Restore connectivity among the existing members first. If quorum cannot be recovered, escalate to the tested disaster recovery procedure with verified snapshots. Avoid ad hoc member changes, data-directory deletion or competing restores.

**Verify** — Confirm a stable leader, converging applied indices, healthy endpoints and API readiness. Observe an approved canary write and its subsequent controller reconciliation.

## 35 Scheduler stops binding Pods

**Evidence** — New Pods remain Pending across namespaces with no assigned nodes and no recent scheduling attempts. Existing traffic still works.

```bash
kubectl -n "$NS" get pod "$POD" -o jsonpath='{.spec.schedulerName} {.spec.schedulingGates} {.spec.nodeName}'
kubectl -n kube-system get lease kube-scheduler -o yaml
kubectl -n kube-system get pods -l component=kube-scheduler -o wide
kubectl -n kube-system logs -l component=kube-scheduler --since=10m
```

**Reasoning** — First rule out a custom scheduler, scheduling gates and normal resource failures. Here the default scheduler Lease is stale and logs show a rejected configuration after a change. Old Events can expire. Check the control-plane component directly where available.

**Repair** — Restore the validated scheduler configuration through the control-plane management process. For a managed cluster, provide the timing, Pod UIDs and observed Lease evidence to the provider.

**Verify** — Lease renewals resume, new scheduling Events appear and recent Pods receive a node assignment. Confirm that the scheduling backlog drains.

## 36 Deployment controller stops reconciling

**Evidence** — The API accepted a replica change. Deployment generation advanced, observed generation remained stale, and no new ReplicaSet activity appeared across several namespaces.

```bash
kubectl -n "$NS" get deploy "$DEPLOY" -o jsonpath='{.metadata.generation} {.status.observedGeneration} {.spec.paused} {.spec.replicas}'
kubectl -n "$NS" get rs,pods -o wide
kubectl -n kube-system get lease kube-controller-manager -o yaml
kubectl -n kube-system logs -l component=kube-controller-manager --since=10m
```

**Reasoning** — A brief generation gap is normal. A persistent gap across workloads, an expired leader Lease and authentication errors point to controller-manager access failure. A ReplicaSet with `FailedCreate` would instead point toward an admission or quota problem.

**Repair** — Restore the component's approved API client identity and connectivity through the cluster's control-plane runbook. Avoid creating unmanaged Pods to imitate the missing reconciliation.

**Verify** — The Lease renews, the observed generation catches up, desired and ready replica counts converge, and a Service request reaches an intended backend.

## Operator references

- [Nodes and heartbeats](https://kubernetes.io/docs/concepts/architecture/nodes/) and [Leases](https://kubernetes.io/docs/concepts/architecture/leases/)
- [Debug with crictl](https://kubernetes.io/docs/tasks/debug/debug-cluster/crictl/) and [node-pressure eviction](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/)
- [DNS investigation](https://kubernetes.io/docs/tasks/administer-cluster/dns-debugging-resolution/) and [persistent volume lifecycle](https://kubernetes.io/docs/concepts/storage/persistent-volumes/)
- [Certificate management](https://kubernetes.io/docs/tasks/administer-cluster/kubeadm/kubeadm-certs/) and [operating etcd](https://kubernetes.io/docs/tasks/administer-cluster/configure-upgrade-etcd/)
