# Lab architecture and verification design

[Overview](../README.md) · [Ubuntu setup](start.md) · [Case index](../README.md#incident-index)

![Incident runner, Kubernetes control path and evidence checks](architecture.svg)

## One incident from start to finish

1. **Render a pair.** [The scenario builder](../labs/scenarios.py) produces two Kubernetes object sets in memory. A case has its own namespace, one demo Deployment and a Service. The network cases add an independent client. The same builder powers the human-readable diff and live exercise.
2. **Establish isolation.** [The cluster script](../cluster.sh) creates a new kind cluster with a random name. The runner reads the local kubeconfig, selects its recorded context and checks for a loopback API address. The namespace must be new for a fault, and must bear the matching owner label for cleanup. These are accidental-use safeguards. They assume a trusted workstation and trusted checkout.
3. **Submit the faulty desired state.** A server-side apply request goes through the API server. For a valid Deployment, its controller creates a ReplicaSet. The ReplicaSet controller attempts to create a Pod. Admission can reject that creation even if the Deployment was accepted.
4. **Observe the first failing layer.** The scheduler selects a node when placement is possible. The kubelet coordinates volume setup, sandbox creation and container execution through the runtime and related plugins. Container state, Events and Deployment conditions expose different failures. The [evidence predicates](../labs/evidence.py) select the signal appropriate to the case.
5. **Repair through the same resources.** Apply the corrected object set with the same field manager. The demo uses `Recreate` to make changes unambiguous in a single-replica lab. It allows an interruption. It is unsuitable as a zero-downtime rollout demonstration.
6. **Correlate identity.** The Deployment must observe its latest generation with a single updated and available replica. Exactly one non-terminating demo Pod must be Ready. The Service's ready EndpointSlice target and the response from `/identity` must both name that Pod.
7. **Preserve evidence and clean up.** The automated path records both observations in `reports/NN.json` and requests namespace deletion in a `finally` block. CI separately deletes the temporary cluster on its final step. Hard interruption of a local process can leave resources for manual cleanup.

## Choosing the next diagnostic command

```mermaid
flowchart TD
    A["A request fails"] --> B{"Pod exists?"}
    B -->|No| C["Inspect ReplicaSet events and quota"]
    B -->|Yes| D{"Node assigned?"}
    D -->|No| E["Inspect scheduling and claims"]
    D -->|Yes| F{"Pod ready?"}
    F -->|No| G["Check mounts, prior exit and probes"]
    F -->|Yes| H{"Ready endpoint?"}
    H -->|No| I["Compare labels and selector"]
    H -->|Yes| J["Test name, target port and listener"]
```

This flow is a starting point. One failed HTTP request can also come from a client-side issue. If several unrelated namespaces fail at once, check shared dependencies before changing each workload.

## Two independent request paths

| Cases | How traffic is tested | Scope |
| --- | --- | --- |
| 01–20 | Kubernetes API Service proxy to the ready backend | Confirms endpoint discovery and the backend identity. It bypasses the normal in-cluster Service IP path. |
| 21–24 | `kubectl exec` launches the Go client inside a different Pod | Exercises Pod DNS, Service routing, the listening port and the HTTP response. |
| 25–36 | Diagnostic reasoning from supplied example evidence | No node, control-plane, CNI or CSI infrastructure is deliberately damaged. |

The [Go server](../probe.go) exposes `/ready` and `/identity`. Its modes include a deterministic invalid input, a bounded 48 MiB allocation, a cache write and an init check. The image contains a static executable and a placeholder cache file. It runs as user 10001 with dropped capabilities, no service account token, a read-only root filesystem and the runtime default seccomp profile. The image is loaded directly into the kind node. Only the pull-failure exercise deliberately requests an invalid external registry name.

## Why similar failures need different evidence

| Observation | What it rules in or out |
| --- | --- |
| No Pod object and a ReplicaSet `FailedCreate` event | Investigate admission, identity or quota before scheduling. |
| A Pod without a node and a scheduling error | The container has no previous logs to inspect. Review constraints and allocatable resources. |
| A terminated container with `OOMKilled` | Memory pressure affected that process. Correlate its limit and node evidence. Exit 137 alone is ambiguous. |
| A ready address with a failed TCP connection | Check targetPort, listening socket, client path and network policy. A selector change alone could introduce a second fault. |
| A healthy Deployment but a stale HTTP identity | Reject the recovery result until the service endpoint and application identity agree. |

## Reproducibility and boundaries

The [workflow](../.github/workflows/verify.yml) uses a read-only repository token, pinned checkout and Go setup actions, verified Linux tools, and a pinned kind node image. There is no external registry push or long-lived kubeconfig in the repository. The live suite needs a Docker-capable machine, Linux container support and enough memory to run the node. It polls for evidence for up to 150 seconds per phase. Some assertions recognize Kubernetes event wording, so recheck them during version upgrades.

The single-node lab cannot establish multi-node failover, persistent volume durability, cloud networking behavior, external ingress availability or production recovery times. Parallel test timing includes setup and controller convergence. Use the measured timings to investigate CI regressions only.

## Reference material

[Pod lifecycle](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/) · [Debugging Services](https://kubernetes.io/docs/tasks/debug/debug-application/debug-service/) · [Cluster troubleshooting](https://kubernetes.io/docs/tasks/debug/debug-cluster/) · [kind quick start](https://kind.sigs.k8s.io/docs/user/quick-start/)
