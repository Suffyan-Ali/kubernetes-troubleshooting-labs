# Run your first incident on Ubuntu

[Project home](../README.md) · [Architecture](architecture.md) · [Network cases](network.md) · [Incident report](incident-report.md)

## 1. Prepare a disposable workstation

Use an x86-64 Ubuntu host with a local Docker Engine, Git, Bash, Python 3.10 or newer, and Go 1.23 or newer. A practical starting budget is four CPU cores, 8 GiB of free RAM and 10 GiB of disk. CI uses Ubuntu 24.04 and Go 1.27.5. Use the [Docker installation guide](https://docs.docker.com/engine/install/ubuntu/) and [Go installation guide](https://go.dev/doc/install) if needed. Docker daemon access carries host privileges. Avoid shared production hosts and remote Docker contexts.

```bash
sudo apt-get update
sudo apt-get install -y git curl ca-certificates python3
docker context show
docker version
go version
python3 --version
mkdir -p "$HOME/projects"
cd "$HOME/projects"
git clone https://github.com/Suffyan-Ali/kubernetes-troubleshooting-labs.git
cd kubernetes-troubleshooting-labs
```

Both client and server should appear under `docker version`. Run subsequent commands at the repository root as an ordinary user. Do not commit `.state`. It contains the test cluster's admin kubeconfig.

## 2. Preview the exercise offline

```bash
python3 lab.py list
python3 lab.py render 22
python3 lab.py render 22 --fixed
python3 lab.py diff 22
python3 -m unittest discover -v -s tests
go test -race -v ./...
go vet ./...
```

The render commands emit standard Kubernetes JSON Lists. Case 22 changes one Service field. Inspect its diff before reading the solution or leave the diff until after step 4 for an interview drill. The race detector needs a C compiler on Linux. Install `build-essential` if your Go environment lacks one.

## 3. Build the test environment

```bash
bash cluster.sh tools
bash cluster.sh up
bash cluster.sh k get nodes -o wide
bash cluster.sh k -n kube-system get pods
```

The tools step downloads kind 0.33.0 and kubectl 1.37.0 to `.tools` and verifies their checksums. The setup compiles the Go binary, builds a local scratch image, creates a random single-node kind cluster, loads the image into containerd, then waits for CoreDNS. It uses a local kubeconfig under `.state`. Your default kubectl context stays unchanged.

The node should show `Ready`. Check the Docker daemon and registry access if creation times out. The first run downloads the pinned kind node image. There is no public push and no cloud account is required.

## 4. Reproduce a failed request

```bash
python3 lab.py break 22
python3 lab.py inspect 22
k() { bash cluster.sh k -n incident-22 "$@"; }
k get pods -o wide --show-labels
k get service demo -o yaml
k get endpointslices -l kubernetes.io/service-name=demo -o yaml
k get deployment demo -o jsonpath='{.spec.template.spec.containers[0].ports}'
k logs deploy/demo
k exec deploy/client -- /probe check
```

The final command is expected to fail before repair. Execute it interactively, outside a script that stops on errors. The client resolves `demo.incident-22.svc.cluster.local.` and connects to port 80. The demo Pod has a ready address. Compare the port in the EndpointSlice with the server's listening port in the logs. A Service can select the right Pods and still send traffic to the wrong socket.

## 5. Repair and prove recovery

```bash
python3 lab.py diff 22
python3 lab.py fix 22
k get endpointslices -l kubernetes.io/service-name=demo -o wide
k exec deploy/client -- /probe check
k get pods -l app=demo -o name
python3 lab.py clean 22
```

The Service target changes from 9090 to 8080. The client should print exactly the demo Pod name, without the `pod/` prefix. The runner also verifies the observed Deployment generation and ready EndpointSlice membership. Record the before and after evidence in the [report template](incident-report.md).

## 6. Run automation

```bash
python3 lab.py test 03
python3 lab.py test --jobs 3
python3 tests/summary.py
```

A single automated case creates its namespace, waits for a matching fault, applies the corrected resources, checks HTTP identity and removes the namespace. The suite runs up to four cases at once. Use `--jobs 1` on a constrained laptop. Each successful case writes `reports/NN.json`. A local report directory can retain older cases, so check timestamps or use a fresh checkout for a complete evidence set. CI begins with an empty checkout.

Never run interactive and automated copies of the same ID simultaneously. If `break` times out, inspect the resources before cleanup. Automatic tests print diagnostics before removing the namespace. A stale interactive namespace must be cleaned explicitly.

## 7. Tear down

```bash
cat .state/name
bash cluster.sh down
.tools/kind get clusters
```

The recorded cluster and its namespaces are removed. The local Docker image, downloaded tools, binary and reports can remain for reuse. If setup stops before the cluster exists, inspect the recorded name, then run `down`. Do not use broad Docker prune commands.

## When the lab itself needs attention

| Symptom | First check | Safe next step |
| --- | --- | --- |
| Missing `.state/name` | Was `up` successful in this checkout? | Finish cluster setup before using an online command. |
| Refused loopback or ownership check | Confirm the generated cluster name and namespace labels. | Use a fresh lab. Never bypass the guard on a shared cluster. |
| `ErrImageNeverPull` for the local image | Inspect `bash cluster.sh k describe pod -n incident-01` and kind load output. | Build and load the image again in a fresh lab. Case 02 deliberately uses a different image. |
| Many unrelated failures | Check node conditions, CoreDNS readiness, Docker disk and memory. | Reduce concurrency after correcting the shared problem. |
| `kubectl logs -p` has no content | Check whether a previous container actually ran. | Inspect Events and waiting reasons for pre-start failures. |
| A test times out | Compare the exact event text with [the predicates](../labs/evidence.py). | Capture the unexpected signal before changing the test. Never substitute a generic timeout for a proven fault. |
