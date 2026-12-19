# V0.0.4 owned MQTT TLS component evidence

The owner explicitly approved the isolated Mosquitto image pull and task-owned test containers. The pinned image reports Mosquitto 2.1.4. The fixture uses an internal-only Docker network, no host published ports, non-root read-only containers, dropped capabilities, resource limits, exact telemetry-topic ACLs and separate task-owned producer/consumer identities issued by the existing CI PKI helper with an explicitly task-owned `RE_PKI_DIR`. No install CA, owner private key or global trust store is accessed.

The final source-bound run passes **27 checks**. [Portable evidence](mqtt-v004-component-evidence.json) records every result, exact image and Machines source/module pins, runner/log commitments, the explicit owner authorization and five retained failed attempts. It grants no certificate, operational permission or acceptance closure.

Observed: TLS 1.3 and approved cipher negotiation; exact QoS1 payload delivery; explicit MQTT reason-135 ACL refusals for consumer publishing, unknown identity, foreign-session and command topics; wrong-CA and revoked-certificate rejection with an independent CRL oracle; plaintext/TLS1.2 refusal; actual wire duplicate, retained, expired and quality/unit/owner/epoch refusal at the receiver; owned retained-message deletion with absence readback; rejected observations leaving the cursor unchanged; broker restart refusing old state and subsequent fresh observation acceptance; labeled container and network absence after cleanup.

## Findings retained

Five initial attempts failed and remain failures. They established the missing host-port mapping on an internal network, unsupported publisher timeout flag and differing CLI/TLS diagnostics. Most importantly, **mosquitto_pub can exit 0 while reporting a denied publish**. The harness now checks correlated broker Denied PUBLISH/PUBACK reason 135 and actual subscriber payloads. Neither process exit nor broker acknowledgement alone establishes operational actuation/readback.

The final run retains its logs, restricted private test PKI and exact executed runner outside source. Only the curated non-secret record is committed. All snapshots and scripts needed for the component logic are source-controlled; a retained worktree path is not required for reading the findings.

## Reproduce and remaining qualification

```bash
python3 scripts/tests/test-energy-mqtt-fixture.py
python3 scripts/test-energy-mqtt-tls.py --run-dir /absolute/new/task-directory --machines /absolute/RealityEngine_Machines
```

The runner refuses reused evidence directories before touching Docker. It never pulls images or changes shared services. The broker and probe digests must already exist locally; a new installation requires the operator's approval. It removes only exact resources bearing its random ownership label, retaining source evidence and private PKI. The four offline guard tests cover evidence overwrite and foreign container/network cleanup refusal; they run in the existing hosted unit-test lane.

Docker Scout required a login, so vulnerability scanning is **blocked**, not passed. Do not represent this component result as production security qualification. This is one actual MQTT Source-point payload, with all 49 mappings covered offline, using synthetic collector-shaped input. A live BACnet collector feed, full 49-point wire sweep, PE/RE ingestion and Source retirement through the guarded cleanup API, restart-durable consumer replay state, certificate rotation/renewal, the exact LoRa variant and independently authorized actuation/BACnet readback remain open under [CI #1066](https://github.com/jateeter/RealityEngine_CI/issues/1066) and [Machines #547](https://github.com/jateeter/RealityEngine_Machines/issues/547). Existing model/template evidence does not waive EI04–EI24.

V0.0.3 remains closed for the bounded factory/workflow-proof deliverable. This work is exclusively V0.0.4; no canonical acceptance baseline, corpus admission or suite release state is changed.

## Hosted finding

The first hosted run [50505840952](https://github.com/jateeter/RealityEngine_CI/actions/runs/50505840952) failed before the new MQTT guard tests because the latest LSP test corpus introduced two plaintext fixture URLs (28 → 30). Shared-core was skipped, not passed. [LSP PR #261](https://github.com/jateeter/RealityEngine_LSP/pull/261) changes only those two unused fixture configuration values to HTTPS; its exact checker count returns to 28, with no baseline/exemption change. [Retained finding](mqtt-v004-hosted-finding.json) records the failure, log commitment and merged repair. Fresh hosted validation remains required; the original failure is never relabeled.

The second hosted attempt [50506363501](https://github.com/jateeter/RealityEngine_CI/actions/runs/50506363501) passed the transport guard but found a new workflow integration mistake: the MQTT guard step lacked `working-directory: RealityEngine_CI`. The explicit checkout path is now set. Its failure and skipped shared-core result remain retained; another fresh hosted run is required.

The final guard also rejects every nonempty output directory before writes or Docker calls. Its new guard test and a fresh 27-check live rerun pass; the earlier passing packet remains reconstructable at its recorded Git commit, rather than being relabeled or discarded.
