#!/usr/bin/env python3
"""Run or inspect an incident. Cluster operations are restricted to our private kind lab."""
import argparse
import concurrent.futures
import difflib
import json
from pathlib import Path
import re
import subprocess
import sys
import time

from labs.evidence import backend, diagnose, endpoints, pods
from labs.scenarios import CASES, build, ns, resource

ROOT = Path(__file__).resolve().parent
STATE = ROOT / ".state"
OWNER = "triage.lab/owner"
REPORTS = ROOT / "reports"


def command(args, body=None, optional=False):
    result = subprocess.run(args, text=True, input=json.dumps(body) if body else None,
                            capture_output=True, timeout=30)
    if result.returncode and not optional:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return result


def guard():
    name = (STATE / "name").read_text().strip()
    if not re.fullmatch(r"triage-[0-9a-f]{12}", name):
        raise RuntimeError("Unrecognized cluster name")
    args = ["kubectl", "--kubeconfig", str(STATE / "config"), "--context", "kind-" + name,
            "--request-timeout=12s"]
    server = command(args + ["config", "view", "--minify", "-o", "jsonpath={.clusters[0].cluster.server}"])
    if not re.fullmatch(r"https://127\.0\.0\.1:[0-9]+", server.stdout):
        raise RuntimeError("Expected the loopback endpoint of the disposable kind cluster")
    return args, name


class Lab:
    def __init__(self, i):
        self.i = i
        self.ns = ns(i)
        self.args, self.owner = guard()

    def k(self, *args, **options):
        return command(self.args + ["-n", self.ns, *args], **options)

    def ownership(self):
        data = self.k("get", "namespace", self.ns, "--ignore-not-found", "-o", "json").stdout
        if not data.strip():
            return False
        if json.loads(data)["metadata"].get("labels", {}).get(OWNER) != self.owner:
            raise RuntimeError("Refusing to touch a namespace without this lab's ownership label")
        return True

    def clean(self):
        if self.ownership():
            self.k("delete", "namespace", self.ns, "--wait=false")
            limit = time.monotonic() + 90
            while self.ownership():
                if time.monotonic() > limit:
                    raise RuntimeError("Namespace deletion is pending. Inspect finalizers.")
                time.sleep(2)

    def snapshot(self):
        out = self.k("get", "deploy,pods,events,endpointslices,svc", "-o", "json")
        return json.loads(out.stdout)

    def request(self, data):
        if self.i >= 21:
            client = backend(data, "client")
            if not client:
                return "", "client not ready"
            result = self.k("exec", client, "--", "/probe", "check", optional=True)
        else:
            url = f"/api/v1/namespaces/{self.ns}/services/http:demo:http/proxy/identity"
            result = self.k("get", "--raw", url, optional=True)
        return result.stdout.strip(), result.stderr.strip()

    def wait(self, broken):
        limit = time.monotonic() + 150
        while time.monotonic() < limit:
            data = self.snapshot()
            identity = backend(data)
            if broken:
                logs, error = "", ""
                if self.i == 10 and pods(data):
                    logs = self.k("logs", pods(data)[0]["metadata"]["name"], "-p", optional=True).stdout
                if self.i >= 21 and identity and backend(data, "client"):
                    _, error = self.request(data)
                observation = diagnose(self.i, data, logs, error)
                if observation:
                    return observation
            elif identity and endpoints(data) == [identity]:
                body, error = self.request(data)
                if body == identity and not error:
                    return f"Ready endpoint and HTTP /identity agree on {body}"
            time.sleep(2)
        self.inspect()
        raise RuntimeError(f"{self.ns}: timed out waiting for {'failure' if broken else 'recovery'}")

    def change(self, broken):
        exists = self.ownership()
        if broken:
            if exists:
                raise RuntimeError(f"{self.ns} exists. Inspect it or clean it before another attempt.")
            namespace = resource("Namespace", self.ns)
            namespace["metadata"]["labels"] = {OWNER: self.owner}
            self.k("create", "-f", "-", body=namespace)
            self.k("wait", "--for=create", "serviceaccount/default", "--timeout=10s")
        elif not exists:
            raise RuntimeError("Run break first")
        for obj in build(self.i, broken):
            self.k("apply", "--server-side", "--field-manager=triage-lab", "-f", "-", body=obj)
            if obj["kind"] == "ResourceQuota" and broken:
                for _ in range(20):
                    q = json.loads(self.k("get", "resourcequota/budget", "-o", "json").stdout)
                    if (q.get("status", {}).get("hard") or {}).get("requests.cpu") == "100m":
                        break
                    time.sleep(1)
                else:
                    raise RuntimeError("Quota controller did not initialize")
        result = self.wait(broken)
        print(f"{self.i:02} {'FAULT' if broken else 'FIXED'}  {result}", flush=True)
        return result

    def inspect(self):
        if not self.ownership():
            raise RuntimeError("No incident namespace")
        for args in (["get", "deploy,rs,pods,svc,endpointslices", "-o", "wide"],
                     ["get", "events", "--sort-by=.metadata.creationTimestamp"]):
            out = self.k(*args, optional=True)
            print(self.ns, out.stdout, out.stderr, flush=True)
        if self.i >= 21:
            print("Client request:", self.request(self.snapshot()))


def run_case(i):
    lab = Lab(i)
    if lab.ownership():
        raise RuntimeError(f"{lab.ns} already exists. Clean it first.")
    start = time.monotonic()
    try:
        before = lab.change(True)
        after = lab.change(False)
        evidence = dict(case=i, fault=before, repair=after, seconds=round(time.monotonic()-start, 1))
        REPORTS.mkdir(exist_ok=True)
        (REPORTS / f"{i:02}.json").write_text(json.dumps(evidence, indent=2) + "\n")
        return evidence
    finally:
        lab.clean()


def render(i, broken):
    return json.dumps({"apiVersion": "v1", "kind": "List", "items": build(i, broken)}, indent=2) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["list", "render", "diff", "break", "inspect", "fix", "clean", "test"])
    parser.add_argument("case", nargs="?", type=int, choices=CASES)
    parser.add_argument("--fixed", action="store_true", help="render the corrected manifest")
    parser.add_argument("--jobs", type=int, default=3, choices=range(1, 5))
    args = parser.parse_args()
    i = args.case
    if args.action == "list":
        for idx, title in CASES.items():
            print(f"{idx:02}  {title}")
    elif args.action == "test":
        failures = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
            results = {pool.submit(run_case, n): n for n in ([i] if i else CASES)}
            for fut in concurrent.futures.as_completed(results):
                try:
                    fut.result()
                except Exception as exc:
                    failures.append(results[fut])
                    print(f"FAIL {results[fut]:02}: {exc}", file=sys.stderr, flush=True)
        if failures:
            raise RuntimeError(f"Failed incidents: {sorted(failures)}")
    elif i is None:
        parser.error("select one incident number")
    elif args.action == "render":
        print(render(i, not args.fixed), end="")
    elif args.action == "diff":
        print("".join(difflib.unified_diff(render(i, True).splitlines(True),
                                            render(i, False).splitlines(True), "broken", "fixed")), end="")
    else:
        lab = Lab(i)
        if args.action in ("break", "fix"):
            lab.change(args.action == "break")
        elif args.action == "inspect":
            lab.inspect()
        else:
            lab.clean()


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
