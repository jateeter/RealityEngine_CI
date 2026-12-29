# Secure MQTT/native hosted BOM correction (V0.0.4)

PR #1243 at head 5b57cc0 passed its native/wire qualification and received
non-author approval, but hosted Scripts Unit Tests correctly refused two new
transport links without serving BOM components. Test Summary failed downstream;
this was not a new broker/native execution failure and no gate is waived.

[Failure and correction receipt](mqtt-native-bom-hosted-correction.json) retains
the exact run/head, raw-log hashes and [failed-step transcript](mqtt-native-bom-hosted-failure.txt).
The corrected component map names the opt-in qualifier and all five native
serving engines. The existing generator regenerates config/transport-bom.json
and docs/TRANSPORT_BOM.md; no release service or source/image pin is changed.

The frozen [wire qualification packet](mqtt-native-shared-qualification-20261229/README.md),
its four earlier attempts, and every historical byte remain unchanged. BOM
currentness and its existing regressions, the wire boundary tests and portable
packet verification are rerun locally. Fresh hosted results and non-author
approval of the corrected head remain required before merge. Earlier-head
approval is not relabeled as review of this correction.

V0.0.3 stays CLOSED; all new work is V0.0.4 and remaining Mosquitto work stays OPEN.
