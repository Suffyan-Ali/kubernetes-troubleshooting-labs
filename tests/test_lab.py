import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import lab
from labs.evidence import backend, diagnose, endpoints
from labs.scenarios import CASES, IMAGE, build, ns


def fixture(state=None, previous=None):
    return {"items": [
        {"kind": "Deployment", "metadata": {"name": "demo", "generation": 2},
         "status": {"observedGeneration": 2, "updatedReplicas": 1, "availableReplicas": 1, "replicas": 1}},
        {"kind": "Pod", "metadata": {"name": "demo-1", "labels": {"app": "demo"}},
         "status": {"conditions": [{"type": "Ready", "status": "True"}], "containerStatuses": [
             {"state": state or {}, "lastState": {"terminated": previous or {}}}]}},
        {"kind": "EndpointSlice", "metadata": {"labels": {"kubernetes.io/service-name": "demo"}},
         "endpoints": [{"conditions": {"ready": True}, "targetRef": {"name": "demo-1"}}]}
    ]}


class Contracts(unittest.TestCase):
    def test_render_every_pair(self):
        self.assertEqual(set(CASES), set(range(1, 25)))
        for i in CASES:
            with self.subTest(i=i):
                a, b = build(i), build(i, False)
                self.assertNotEqual(a, b)
                self.assertEqual(build(i), a)
                self.assertEqual(json.loads(lab.render(i, False))["items"], b)
                for obj in a+b:
                    self.assertEqual(obj["metadata"]["namespace"], ns(i))
                    self.assertIn(obj["kind"], ["Deployment", "Service", "Secret", "ConfigMap", "ResourceQuota"])

    def test_sandbox(self):
        for i in CASES:
            for broken in (True, False):
                for obj in build(i, broken):
                    if obj["kind"] != "Deployment":
                        continue
                    spec = obj["spec"]["template"]["spec"]
                    self.assertTrue(spec["securityContext"]["runAsNonRoot"])
                    self.assertFalse(spec["automountServiceAccountToken"])
                    for vol in spec.get("volumes", []):
                        self.assertNotIn("hostPath", vol)
                    for c in spec["containers"] + spec.get("initContainers", []):
                        self.assertTrue(c["securityContext"]["readOnlyRootFilesystem"])
                        self.assertFalse(c["securityContext"]["allowPrivilegeEscalation"])
                        if not broken:
                            self.assertEqual(c["image"], IMAGE)
                            self.assertEqual(c["imagePullPolicy"], "Never")

    def test_service_matches_repaired_backend(self):
        for i in CASES:
            service, dep = build(i, False)[-2:]
            template = dep["spec"]["template"]
            self.assertEqual(service["spec"]["selector"], template["metadata"]["labels"])
            port = template["spec"]["containers"][0]["ports"][0]["containerPort"]
            self.assertEqual(port, service["spec"]["ports"][0]["targetPort"])

    def test_healthy_is_not_fault_evidence(self):
        for i in CASES:
            self.assertIsNone(diagnose(i, fixture()))

    def test_exit_137_is_insufficient(self):
        f = fixture(previous={"exitCode": 137})
        self.assertIsNone(diagnose(3, f))
        f = fixture(previous={"exitCode": 137, "reason": "OOMKilled"})
        self.assertIn("OOMKilled", diagnose(3, f))

    def test_crashloop_needs_specific_exit(self):
        waiting = {"waiting": {"reason": "CrashLoopBackOff"}}
        self.assertIsNone(diagnose(1, fixture(waiting)))
        self.assertIn("42", diagnose(1, fixture(waiting, {"exitCode": 42})))

    def test_init_error_and_separate_backoff_event(self):
        f = fixture()
        init = {"name": "prepare", "restartCount": 4,
                "state": {"terminated": {"reason": "Error", "exitCode": 42}}}
        f["items"][1]["status"] = {"initContainerStatuses": [init]}
        self.assertIsNone(diagnose(4, f))
        event = {"kind": "Event", "reason": "BackOff",
                 "message": "Back-off restarting failed container demo in pod demo-1"}
        f["items"].append(event)
        self.assertIsNone(diagnose(4, f))
        event["message"] = "Back-off restarting failed container prepare in pod demo-1"
        self.assertIn("exited 42", diagnose(4, f))
        init["state"]["terminated"]["exitCode"] = 1
        self.assertIsNone(diagnose(4, f))

    def test_scheduling_causes_are_distinct(self):
        f = fixture()
        f["items"].append({"kind": "Event", "reason": "FailedScheduling", "message": "Insufficient cpu"})
        self.assertTrue(diagnose(12, f))
        for i in (11, 13, 14, 15):
            self.assertIsNone(diagnose(i, f))

    def test_incomplete_slices(self):
        f = fixture()
        self.assertEqual(endpoints(f), ["demo-1"])
        f["items"][-1]["endpoints"][0]["conditions"]["ready"] = False
        self.assertEqual(endpoints(f), [])
        f["items"][-1]["endpoints"] = None
        self.assertEqual(endpoints(f), [])

    def test_old_or_terminating_backend_is_not_recovery(self):
        f = fixture()
        self.assertEqual(backend(f), "demo-1")
        f["items"][0]["metadata"]["generation"] += 1
        self.assertIsNone(backend(f))
        f = fixture()
        f["items"][1]["metadata"]["deletionTimestamp"] = "now"
        self.assertIsNone(backend(f))

    @patch("lab.command")
    @patch("lab.Path.read_text", return_value="triage-abcdef123456")
    def test_reject_remote_cluster(self, _, command):
        command.return_value = SimpleNamespace(stdout="https://cluster.example.com:6443")
        with self.assertRaisesRegex(RuntimeError, "loopback"):
            lab.guard()

    @patch("lab.guard", return_value=([], "triage-abcdef123456"))
    @patch.object(lab.Lab, "k")
    def test_unowned_namespace_is_not_deleted(self, k, _):
        k.return_value = SimpleNamespace(stdout='{"metadata": {"labels": {}}}')
        with self.assertRaisesRegex(RuntimeError, "ownership"):
            lab.Lab(1).clean()
        self.assertEqual(k.call_count, 1)

    def test_render_unknown_case(self):
        with self.assertRaises(ValueError):
            build(0)
