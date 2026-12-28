"""Predicates operate on Kubernetes JSON, independent of the command runner."""
import re


def objects(snapshot, kind, name=None):
    return [o for o in snapshot["items"] if o["kind"] == kind
            and (not name or o["metadata"]["name"] == name)]


def pods(snapshot, label="demo"):
    return [p for p in objects(snapshot, "Pod")
            if p["metadata"].get("labels", {}).get("app") == label
            and not p["metadata"].get("deletionTimestamp")]


def ready(pod):
    return any(c["type"] == "Ready" and c["status"] == "True"
               for c in pod.get("status", {}).get("conditions") or [])


def endpoints(snapshot):
    return [ep.get("targetRef", {}).get("name")
            for sl in objects(snapshot, "EndpointSlice")
            if sl["metadata"].get("labels", {}).get("kubernetes.io/service-name") == "demo"
            for ep in sl.get("endpoints") or [] if ep.get("conditions", {}).get("ready") is True]


def at_generation(snapshot, label):
    ds = objects(snapshot, "Deployment", label)
    if len(ds) != 1:
        return False
    d = ds[0]
    status = d.get("status", {})
    return (status.get("observedGeneration") == d["metadata"]["generation"] and
            all(status.get(f) == 1 for f in ("updatedReplicas", "availableReplicas", "replicas")))


def backend(snapshot, label="demo"):
    ps = pods(snapshot, label)
    if at_generation(snapshot, label) and len(ps) == 1 and ready(ps[0]):
        return ps[0]["metadata"]["name"]


def event(snapshot, reason, pattern):
    for item in objects(snapshot, "Event"):
        msg = item.get("message") or item.get("note", "")
        if item.get("reason") == reason and re.search(pattern, msg, re.I):
            return f"{reason}: {msg[:220]}"


def diagnose(i, snapshot, previous="", client_error=""):
    """Return an observation only when the case-specific failure is present."""
    ps = pods(snapshot)
    status = ps[0].get("status", {}) if ps else {}
    key = "initContainerStatuses" if i == 4 else "containerStatuses"
    container = (status.get(key) or [{}])[0]
    current = container.get("state", {})
    waiting = current.get("waiting", {})
    last = (container.get("lastState", {}).get("terminated") or current.get("terminated") or {})
    restarts = container.get("restartCount", 0)
    if i == 1 and last.get("exitCode") == 42 and waiting.get("reason") == "CrashLoopBackOff":
        return "CrashLoopBackOff, exit 42"
    if i == 4 and container.get("name") == "prepare" and last.get("exitCode") == 42:
        # An init failure can stay Terminated (Init:Error) while kubelet emits
        # BackOff as a separate Event. Require this container's retry evidence.
        if restarts > 0 and event(snapshot, "BackOff", r"failed container prepare\b"):
            return "Init container prepare exited 42 and entered restart backoff"
    if i == 2 and waiting.get("reason") == "ImagePullBackOff":
        return "ImagePullBackOff for registry.invalid"
    if i == 3 and last.get("reason") == "OOMKilled":
        return f"OOMKilled, exit {last.get('exitCode')}"
    if i in (5, 6) and waiting.get("reason") == "CreateContainerConfigError":
        if ("absent" if i == 5 else "zone") in waiting.get("message", ""):
            return waiting["message"]
    if i == 7 and ps and not ready(ps[0]):
        return event(snapshot, "Unhealthy", "readiness probe failed.*404")
    if i in (8, 9) and restarts:
        probe = "liveness" if i == 8 else "startup"
        return event(snapshot, "Unhealthy", probe + " probe failed.*404")
    if i == 10 and "read-only file system" in previous:
        return "write to /tmp/status failed on read-only file system"
    if i in (11, 12, 13, 14, 15):
        pattern = {11: "node affinity/selector|node selector", 12: "insufficient cpu",
                   13: "insufficient memory", 14: "pod affinity|podaffinity",
                   15: "missing-scratch"}[i]
        return event(snapshot, "FailedScheduling", pattern)
    if i in (16, 17):
        return event(snapshot, "FailedMount", "absent" if i == 16 else "zone")
    if i in (18, 19):
        return event(snapshot, "FailedCreate", "absent" if i == 18 else "exceeded quota.*budget")
    if i == 20:
        for obj in objects(snapshot, "Deployment", "demo"):
            for cond in obj.get("status", {}).get("conditions") or []:
                if cond["type"] == "Progressing" and cond["status"] == "False" and \
                        cond.get("reason") == "ProgressDeadlineExceeded":
                    return "ProgressDeadlineExceeded"
    if i >= 21 and backend(snapshot) and backend(snapshot, "client"):
        if i == 21 and not endpoints(snapshot) and "dial tcp" in client_error and "lookup " not in client_error:
            return "Ready backend, no ready Service endpoints, TCP request failed"
        if endpoints(snapshot) != [backend(snapshot)]:
            return None
        if i == 22 and "dial tcp" in client_error and "lookup " not in client_error:
            return "Endpoint present but TCP request failed on misrouted port"
        if i == 23 and "no such host" in client_error and "demo.absent.svc" in client_error:
            return "DNS lookup for demo.absent.svc failed"
        if i == 24 and "lookup " in client_error and "127.0.0.1:53" in client_error:
            return "DNS lookup failed via loopback resolver"
    return None
