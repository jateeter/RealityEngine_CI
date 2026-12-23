# V0.0.4 sqlite-libs active-path correction

Historical Mosquitto scans recorded eleven distinct SQLite CVEs in the original
`sqlite-libs` 3.53.4-r0 package. The earlier patched 3.54.1-r0 still had the
recorded HIGH CVE-2026-119586, whose fixed package revision is **3.54.1-r1**.
The historical reconciliation and BusyBox candidate already showed r1; those
reports remain unchanged. This follow-up enforces that correction on new builds
and on supplied operating-fixture images.

The image recipe now requires `sqlite-libs>=3.54.1-r1`, alongside the existing
BusyBox constraints. The fixture checks the actual installed inventory from the
selected content-addressed image and records `SQLITE_FIXED_PACKAGE_FLOOR` before
PKI, broker startup or telemetry. Missing, ambiguous, unsupported or older SQLite
packages are refused, including the superficially similar **3.54.1-r0**. Both the
MQTT and synthetic ChirpStack fixtures use this check. The prior no-fallback,
BusyBox, non-root, TLS/identity and cleanup controls remain in effect.

The exact-candidate scan gate also refuses any `sqlite-libs` finding, in addition
to BusyBox findings, before live regressions. This adds one current component
check to each live suite; historical counts and packets are never rewritten.
Eleven fixture guard tests cover the combined profile, including the r0/r1
boundary and SQLite refusal before PKI or broker startup. Historical provenance9,
reconciliation6 and the 72-observation ledger remain separately verified.

This corrects the broker image's OS library selection and qualification path.
It neither migrates application databases nor changes durable domain evidence.
The version floor covers the recorded fixes, not unknown future vulnerabilities;
each rebuilt image still requires its own scan and actual runtime qualification.
Old-image retirement/deployment inventory, immutable broker delivery, manually
compiled broker/production security qualification and broader integration remain
OPEN. V0.0.3/CI #1087 stays CLOSED; all new work stays **release-v0.0.4**.

## Observed qualification

[Hosted ARM64 run 51221930243](https://github.com/jateeter/RealityEngine_CI/actions/runs/51221930243)
passed at source `17ed79f14fc17277784a3eace1537a29b6100deb`. Exact candidate image ID
`sha256:22bd32a4e6cecf91138af472c509b88242b82f66e3decead7b890c615097c16f`
contains `sqlite-libs` **3.54.1-r1**, with all three BusyBox-family packages still
**1.37.0-r35**. The completed exact-candidate scan reported zero package
vulnerabilities. Actual MQTT **30/30** and synthetic ChirpStack **19/19** checks
passed on that same image, including both package-floor checks.

The [qualification record](sqlite-active-path-qualification.json) persists exact
source/image/scanner/report identities, the eleven recorded SQLite CVEs, observed
versions and test counts. All historical and BusyBox records remain byte-identical.
Raw downloaded evidence remains in `.ei-task-runs/mosquitto-sqlite-evidence`.
This is candidate/component qualification, not a production rollout or old-image
retirement. The following documentation commit changes no tested runtime code.
