# Incident report and debrief

[Project home](../README.md) · [Reproduce case 22](start.md) · [Networking](network.md)

## Worked example · Case 22

**Impact** — The test client in `incident-22` could not retrieve a response from the demo Service. This was a controlled failure confined to a disposable namespace.

**Signal** — The first [cluster exercise](https://github.com/Suffyan-Ali/kubernetes-troubleshooting-labs/actions/runs/52388101267/job/162045411156) recorded a ready endpoint and a failed TCP request. In the same case, a subsequent request returned `demo-599888698-22nrc`, matching the ready endpoint after repair. The initial run also identified a separate assertion failure in case 04. Use the [workflow history](https://github.com/Suffyan-Ali/kubernetes-troubleshooting-labs/actions/workflows/verify.yml) for the complete suite status.

**Investigation**

| Observation | Interpretation | Next check |
| --- | --- | --- |
| Client resolves the Service name but cannot connect | Investigate beyond name resolution. | Check ready endpoint membership. |
| The EndpointSlice includes the intended Pod | A missing selector match is unlikely. | Compare the endpoint port with the running server. |
| The slice directs connections to 9090 and the server logs a listener on 8080 | The Service routes to a closed port. | Compare the proposed change with the original object. |
| Only `targetPort` changes in the diff | A focused repair is possible. | Repeat the request from the same client. |

**Corrective action** — Change the Service's `targetPort` to 8080 while retaining its port 80, selector and backend Deployment. The lab runs `python3 lab.py fix 22`. In a managed environment, change the reviewed source of truth.

**Verification** — Check the EndpointSlice port, then compare the HTTP response with the ready Pod name. The [contract tests](../tests/test_lab.py) also check that every corrected Service targets the declared backend port.

**Prevention** — Prefer a named target port where it fits the application, validate Service and workload configuration together and retain an in-cluster request in CI. A static port match alone cannot prove that the process is listening.

## A defect in the diagnostic tool · Case 04

The first run showed `Init:Error` with four restarts and a separate `BackOff` Event naming `prepare`. The initial detector expected an ordinary container's waiting status and timed out. The corrected detector checks the named init container, the application's exit code 42, a positive restart count and the matching Event. A regression test rejects an unrelated container's Event and another exit code. This distinguishes a broken application from an incorrect monitoring assumption.

## Copy this template for a new incident

Record UTC times from your own observations. Do not present a synthetic exercise as a customer outage. Exclude credentials, private hostnames and sensitive log payloads.

| Field | Record |
| --- | --- |
| Scope and severity | Affected workload, namespace, clients and observed impact |
| Timeline | First signal, investigation, mitigation, confirmed recovery |
| Last change | Release, configuration diff or infrastructure event |
| Evidence | Relevant Pod UID, conditions, Events, previous logs and request output |
| Hypotheses | Plausible causes and the check that eliminated each one |
| Root cause | The specific configuration or component that explains the evidence |
| Mitigation | Change made, risk, owner and rollback conditions |
| Verification | Same client operation, actual identity, endpoint membership and observation window |
| Follow-up | Preventive test or alert, accountable owner and target date |

## Interview drill

1. Explain why a ready endpoint can still be unreachable.
2. Show the difference between a scheduler failure and an admission failure without reading application logs.
3. Explain why exit code 137 is insufficient to establish an OOM kill.
4. Describe one incident where restarting a component could destroy useful evidence or endanger stored data.
5. Identify one condition the automated recovery checks cannot prove, then propose an additional measurement.
