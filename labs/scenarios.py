"""Return ordinary Kubernetes objects. Offline rendering never contacts a cluster."""

CASES = {
    1: "CrashLoopBackOff after invalid configuration",
    2: "ImagePullBackOff on an invalid registry",
    3: "OOMKilled under a container memory limit",
    4: "Init container exits before startup",
    5: "Missing Secret reference",
    6: "Missing ConfigMap key",
    7: "Running but never Ready",
    8: "Liveness probe restart loop",
    9: "Startup probe blocks readiness",
    10: "Read-only filesystem blocks the cache",
    11: "Node selector matches no node",
    12: "Unschedulable CPU request",
    13: "Unschedulable memory request",
    14: "Required Pod affinity cannot be met",
    15: "Missing PVC blocks a scratch workload",
    16: "Missing ConfigMap volume",
    17: "Missing key in a projected Secret",
    18: "ReplicaSet cannot find the service account",
    19: "ResourceQuota rejects Pod creation",
    20: "Deployment exceeds its progress deadline",
    21: "Service selector finds no backends",
    22: "Service routes to the wrong target port",
    23: "Client queries the wrong namespace",
    24: "Client bypasses cluster DNS",
}

IMAGE = "triage.local/probe:v1"


def ns(i):
    return f"incident-{i:02}"


def resource(kind, name, **body):
    version = "apps/v1" if kind == "Deployment" else "v1"
    return dict(apiVersion=version, kind=kind, metadata={"name": name}, **body)


def container(name):
    return dict(
        name=name, image=IMAGE, imagePullPolicy="Never",
        securityContext=dict(allowPrivilegeEscalation=False, readOnlyRootFilesystem=True,
                             capabilities={"drop": ["ALL"]}),
        resources={"requests": {"cpu": "25m", "memory": "12Mi"},
                   "limits": {"cpu": "250m", "memory": "96Mi"}},
    )


def deployment(name):
    labels = {"app": name}
    c = container(name)
    spec = dict(automountServiceAccountToken=False, terminationGracePeriodSeconds=1,
                securityContext={"runAsNonRoot": True, "runAsUser": 10001, "fsGroup": 10001,
                                 "seccompProfile": {"type": "RuntimeDefault"}},
                containers=[c])
    template = dict(metadata={"labels": labels.copy()}, spec=spec)
    return resource("Deployment", name, spec=dict(
        replicas=1, selector={"matchLabels": labels}, strategy={"type": "Recreate"},
        progressDeadlineSeconds=90, template=template))


def probe(path):
    return dict(httpGet={"path": path, "port": 8080}, periodSeconds=2,
                timeoutSeconds=1, failureThreshold=3)


def build(i, broken=True):
    if i not in CASES:
        raise ValueError("unknown case")
    objects = []
    d = deployment("demo")
    p = d["spec"]["template"]["spec"]
    c = p["containers"][0]
    c["ports"] = [{"name": "web", "containerPort": 8080}]
    c["readinessProbe"] = probe("/ready")
    svc = resource("Service", "demo", spec={
        "selector": {"app": "demo"},
        "ports": [{"name": "http", "port": 80, "targetPort": 8080}]})
    if i == 1:
        c["args"] = ["invalid" if broken else "serve"]
    elif i == 2 and broken:
        c.update(image="registry.invalid/demo:missing", imagePullPolicy="Always")
    elif i == 3:
        c["args"] = ["allocate"]
        if broken:
            c["resources"]["limits"]["memory"] = "24Mi"
    elif i == 4:
        init = container("prepare")
        init["args"] = ["invalid" if broken else "validate"]
        p["initContainers"] = [init]
    elif i in (5, 6):
        kind, field = ("Secret", "secretKeyRef") if i == 5 else ("ConfigMap", "configMapKeyRef")
        # Synthetic region name only. No operator credentials.
        data = {"region": "d2VzdA==" if i == 5 else "west"}
        objects.append(resource(kind, "settings", data=data))
        c["env"] = [{"name": "REGION", "valueFrom": {field: {
            "name": "absent" if broken and i == 5 else "settings",
            "key": "zone" if broken and i == 6 else "region"}}}]
    elif i in (7, 8, 9, 20):
        field = {8: "livenessProbe", 9: "startupProbe"}.get(i, "readinessProbe")
        c[field] = probe("/wrong" if broken else "/ready")
        if i == 20:
            d["spec"]["progressDeadlineSeconds"] = 15
    elif i == 10:
        c["args"] = ["write"]
        if not broken:
            p["volumes"] = [{"name": "cache", "emptyDir": {"sizeLimit": "8Mi"}}]
            c["volumeMounts"] = [{"name": "cache", "mountPath": "/tmp"}]
    elif i == 11:
        p["nodeSelector"] = {"lab.example/missing": "true"} if broken else {"kubernetes.io/os": "linux"}
    elif i in (12, 13) and broken:
        key, value = ("cpu", "100000") if i == 12 else ("memory", "1Pi")
        for field in ("requests", "limits"):
            c["resources"][field][key] = value
    elif i == 14 and broken:
        p["affinity"] = {"podAffinity": {"requiredDuringSchedulingIgnoredDuringExecution": [
            {"labelSelector": {"matchLabels": {"app": "absent"}},
             "topologyKey": "kubernetes.io/hostname"}]}}
    elif i in (15, 16, 17):
        if i == 15:
            source = ({"persistentVolumeClaim": {"claimName": "missing-scratch"}}
                      if broken else {"emptyDir": {"sizeLimit": "8Mi"}})
        elif i == 16:
            objects.append(resource("ConfigMap", "settings", data={"region": "west"}))
            source = {"configMap": {"name": "absent" if broken else "settings"}}
        else:
            objects.append(resource("Secret", "settings", data={"region": "d2VzdA=="}))
            source = {"projected": {"sources": [{"secret": {"name": "settings", "items": [
                {"key": "zone" if broken else "region", "path": "region"}]}}]}}
        p["volumes"] = [{"name": "files", **source}]
        c["volumeMounts"] = [{"name": "files", "mountPath": "/files", "readOnly": i != 15}]
    elif i == 18:
        p["serviceAccountName"] = "absent" if broken else "default"
    elif i == 19:
        objects.append(resource("ResourceQuota", "budget", spec={"hard": {"requests.cpu": "100m"}}))
        if broken:
            c["resources"]["requests"]["cpu"] = "200m"
    elif i == 21 and broken:
        svc["spec"]["selector"]["app"] = "absent"
    elif i == 22 and broken:
        svc["spec"]["ports"][0]["targetPort"] = 9090
    if i >= 21:
        client = deployment("client")
        cp = client["spec"]["template"]["spec"]
        dest = "absent" if i == 23 and broken else ns(i)
        url = f"http://demo.{dest}.svc.cluster.local./identity"
        cp["containers"][0]["env"] = [{"name": "CHECK_URL", "value": url}]
        if i == 24 and broken:
            cp.update(dnsPolicy="None", dnsConfig={"nameservers": ["127.0.0.1"]})
        objects.append(client)
    objects.extend([svc, d])
    for obj in objects:
        obj["metadata"]["namespace"] = ns(i)
    return objects
