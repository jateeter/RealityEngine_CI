# Issue #1139

Checked regression entrypoints, machine-count/load checks, and MQTT parity. No services started; no full regression, GitHub writes, or changes outside this repository.

Changed `scripts/verify-mqtt-parity.py`: accepted MQTT mapping counts now use complete agreement across at least two instances first, then each report's declared mapping count as the registry fallback. Missing registry-listed PE reports are represented as missing observations. The JSON report records the deciding source and the stage prints it. Connectivity, positive declared mappings, activity, and source-region safety checks remain separate.

Added `scripts/tests/test_numeric_consensus.py`. Ran only `python3 -m unittest discover -s scripts/tests -p test_numeric_consensus.py`: 4 tests passed (agreement overriding declarations, disagreement fallback, missing/invalid observations, single instance).

Interpretation and remaining work: this change covers the concrete registry-backed numeric comparison identified in MQTT parity. The fallback is the mapping declaration recorded in the MQTT stage report, not the instance discovery registry. Machine load deltas and timing/behavioral invariants were not changed: these verify actions or bounds rather than registry-backed cross-instance numeric expectations. Broader coverage of other numeric checks may still be needed if the issue intends those invariants too. No live verification was performed.
