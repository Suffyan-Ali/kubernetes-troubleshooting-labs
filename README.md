# Kubernetes Production Troubleshooting Lab

[![Incident lab](https://github.com/Suffyan-Ali/kubernetes-troubleshooting-labs/actions/workflows/verify.yml/badge.svg)](https://github.com/Suffyan-Ali/kubernetes-troubleshooting-labs/actions/workflows/verify.yml)

**A Pod is Ready. Its Service has an endpoint. Why does the client still get a connection error?**

[Case 22](docs/start.md) recreates this failure on a real Kubernetes cluster. Follow the request from DNS to the Service, compare the EndpointSlice port with the application listener, then fix one field. The test succeeds only when the client receives the name of the expected Pod.

**36 investigations** · 24 runnable incidents on kind · 12 infrastructure case studies · Ubuntu, Kubernetes, Linux, containerd, CoreDNS, Python, Go and Bash

[Ubuntu walkthrough](docs/start.md) · [Architecture](docs/architecture.md) · [CI evidence](https://github.com/Suffyan-Ali/kubernetes-troubleshooting-labs/actions/workflows/verify.yml) · [Incident report](docs/incident-report.md)

![Kubernetes Service case study showing how targetPort affects a real request](docs/routing.svg)

## Run a first incident

Start on an x86-64 Ubuntu host with a working local Docker Engine, Go 1.23+, Python 3.10+, Bash, Git and curl. Allow extra time for the first image download. See the [setup guide](docs/start.md) for prerequisites and cleanup.

```bash
git clone https://github.com/Suffyan-Ali/kubernetes-troubleshooting-labs.git
cd kubernetes-troubleshooting-labs
bash cluster.sh tools
bash cluster.sh up
python3 lab.py break 22
python3 lab.py inspect 22
python3 lab.py diff 22
python3 lab.py fix 22
bash cluster.sh k -n incident-22 exec deploy/client -- /probe check
python3 lab.py clean 22
bash cluster.sh down
```

The script creates a dedicated kind cluster and private kubeconfig. The Kubernetes API endpoint is local. No cloud credentials or pre-existing cluster are needed. The lab does not publish images. Use a disposable workstation with trusted Docker access.

## Incident index

| Cases | Guide | What to investigate |
| --- | --- | --- |
| 01–04 | [Container lifecycle](docs/workloads.md#01-crashloopbackoff-after-a-configuration-error) | CrashLoopBackOff, image pulls, OOMKilled and init failure |
| 05–10 | [Configuration and health](docs/workloads.md#05-missing-secret-reference) | Secret and ConfigMap references, probe behavior and read-only filesystems |
| 11–14 | [Scheduling](docs/placement.md#11-no-node-matches-the-selector) | Selectors, CPU, memory and required affinity |
| 15–17 | [Volume setup](docs/placement.md#15-missing-claim-for-temporary-storage) | Missing PVC, ConfigMap mounts and projected Secret keys |
| 18–20 | [Admission and rollout](docs/placement.md#18-replicaset-cannot-create-the-pod) | Missing identity, namespace quota and progress deadlines |
| 21–24 | [Service routing and DNS](docs/network.md) | Empty EndpointSlices, wrong target port, namespace and resolver errors |
| 25–28 | [Node operations](docs/systems.md#25-nodenotready-after-a-lost-heartbeat) | NodeNotReady, containerd, inode exhaustion and eviction |
| 29–32 | [Cluster dependencies](docs/systems.md#29-pod-sandbox-creation-fails) | CNI addresses, CoreDNS permissions, volume attachment and storage topology |
| 33–36 | [Control plane](docs/systems.md#33-api-endpoint-presents-an-expired-certificate) | TLS expiry, etcd quorum, scheduler and controller reconciliation |

Cases 01–24 have paired manifests and live assertions. Cases 25–36 are diagnostic exercises with illustrative evidence. There is no automation that deliberately disrupts a host or the control plane.

## How recovery is verified

![Architecture of the incident runner and verification loop](docs/architecture.svg)

The [scenario builder](labs/scenarios.py) creates a broken and a corrected configuration for each runnable case. The [runner](lab.py) applies the fault, waits for a [specific observation](labs/evidence.py), applies the repair and correlates the Deployment generation, ready Pod, EndpointSlice and HTTP response. Cases 01–20 use the Kubernetes API Service proxy. Cases 21–24 make a request from a separate client Pod through cluster DNS and the Service.

| Task | Command |
| --- | --- |
| List runnable incidents | `python3 lab.py list` |
| Inspect a manifest offline | `python3 lab.py render 03` |
| Compare the fault and repair offline | `python3 lab.py diff 03` |
| Test the application and lab contracts | `go test -race ./...` and `python3 -m unittest discover -s tests -v` |
| Run a single automated exercise on the lab cluster | `python3 lab.py test 03` |
| Run all 24 with bounded concurrency | `python3 lab.py test --jobs 3` |
| Read saved results from this checkout | `python3 tests/summary.py` |

Open [GitHub Actions](https://github.com/Suffyan-Ali/kubernetes-troubleshooting-labs/actions/workflows/verify.yml) and select a completed run. Its job summary lists the actual fault, responding Pod and elapsed time for each case. The [workflow](.github/workflows/verify.yml) also runs offline tests and removes the cluster. The [worked incident report](docs/incident-report.md) shows how a real test failure improved the diagnostic code.

## Project boundaries

This is a single-node troubleshooting environment. It does not establish production availability, real storage durability or multi-node failover. The [architecture guide](docs/architecture.md) explains the tradeoffs and includes a diagnostic decision tree.

**Suffyan Ali** · [GitHub profile](https://github.com/Suffyan-Ali) · [01 — EKS with Terraform](https://github.com/Suffyan-Ali/aws-eks-terraform-platform) · [02 — CI/CD and GitOps](https://github.com/Suffyan-Ali/kubernetes-gitops-cicd)
