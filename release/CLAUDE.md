# RealityEngine_CI release/ Guidance

This directory is the **release bundle**: what turns a certified set of commits
into images that a Mac with Apple Silicon on macOS 26 or later installs and runs
with no checkout (`docs/ReleaseRoadmap.md`, decisions A1–A11; `RELEASE.md`;
`INSTALL.md` for users).

| File | What it is |
|---|---|
| `images.json` | The image catalog: every first-party image, its repo, build context and Dockerfile (B1). `scripts/check-release-images.py` validates it |
| `build-images.py` | Builds the catalog natively for linux/arm64, labels each image with its commit, and writes an images file of digests (B4, B5) |
| `candidates/` | Each published candidate's images file (`<tag>.images.json`), committed unchanged from the release run's artifact, so a candidate installs without a GitHub login (the artifact needs one). A release's promotion run's file is committed the same way (`release-v0.0.1.images.json`); `install.sh`'s `IMAGES_SHA256` is the sha256 of the one it installs |
| `promote-images.py` | Retags certified candidates as a release, by digest, never moving a release tag |
| `compose.yml` | The fixed services of an install. Third-party images pinned by tag and digest; first-party by `${RE_IMAGE_*}` |
| `init/` | `re-init`: configures an install (engine services per instance spec, instance UUIDs, both instance-registry views, config, certificates, secrets and the ACS keys (`state/acs-master.key` for mcp, Manager and localAI; `assets/.secrets/acs-voter-keys.json` for the lifecycle's frame gate; generated once and kept, #1175), OpenClaw), serves the instance registry, and loads machines (C1, C2, C6) |
| `corpus/` | `re-corpus`: the regression corpus the engines boot with, the Load Machines catalog, localAI's machines (A8) |
| `config/` | Release-only config: Prometheus (file_sd per instance, and the `bridge-metrics` service running `scripts/bridge-metrics-exporter.mjs`), Promtail (Docker API, streams labelled `source=compose`; the dashboards select `source=~"host|compose"`), the TLS proxy |
| `host-requirements.json` | What the Mac's own Ollama must be, and OpenClaw and its Node when present (#592; OpenClaw optional, #847). The CLI carries the same constants; `scripts/tests/test-host-preflight.sh` keeps them equal |
| `realityengine` | The installer CLI. **Runs on the stock macOS `/bin/bash` 3.2**: no arrays of arrays, no `${v,,}`, no `mapfile`. All logic beyond checking the Mac and driving compose lives in `re-init` |

## Invariants

- **Nothing builds and nothing mounts a checkout** at install time. Host paths are
  the install directory's generated files; data is in named volumes.
- **Engine services are generated, never hand-written** (`reinit.py
  engine_services`), from the operator's spec (A7). Ports: a band per engine
  type (scala 6100, cpp 6300, lsp 6600, rust 6900; go 5850, its reserved
  5850/5851, owner 2026-12-13, #838), stride 10, PE then RE; up to 20 of a type.
  `test-release-init.sh` checks that no band lands on another or on a service
  port (the instance registry's 5999 sits between two Go instances).
  `--free-ports` (sticky, `CONF_FREE_PORTS`; `--fixed-ports` undoes it): the CLI,
  not re-init, picks free ports with `lsof` (the container cannot see the
  Mac's), records them in `state/free-ports.env`, exports `RE_PORT_*` and passes
  `RE_INSTANCE_PORTS=id=PE:RE,...`, which `instances()` honours. The CLI's
  `engine_band` and `SERVICE_PORTS` mirror `BAND` and `HOST_PORTS`;
  `scripts/tests/test-free-ports.sh` keeps them equal. `check_ports` now checks
  the engine ports too.
- **Instance UUIDs come from `scripts/lib/instance_uuids.py`, unchanged**, in lane
  `release`, kept in the install's `state/` (#296). Never mint one elsewhere.
- **Two views of one instance registry**: host addresses for tools on the Mac,
  container addresses for Manager, localAI and MCP.
- **A service that registers with the engines at start must restart when the
  spec changes.** localAI carries `RE_ENGINES` and PIM `HEALTHKIT_PE_SCOPE_URLS`
  in their environment for exactly that.
- **Machines load into every instance through Manager's own
  `POST /api/corpus/load`**, so the modal and the CLI share one path.
- **Each role's default model runs on MLX** (owner rule, #593): `nemotron-3-nano:4b-mlx`
  and the embedder `embeddinggemma-2:270m`. The embedder is written in
  `compose.yml` (localAI and Open WebUI) and the CLI's model check, and
  `scripts/tests/test-release-embed-default.sh` keeps them equal to localAIStack's
  registry default. Vectors from two embedders do not mix, so `up` and `upgrade`
  run `realityengine reembed` when the collections were filled by another model
  (`reembed_if_needed`); it execs `python -m reembed_cli` in the localAI image,
  which keeps the old collection until `reembed drop-old`.
- **Host services are kept current, never pinned** (#592, #663). `realityengine
  host-check` (also run by `install`, `up`, `upgrade`, `startUniverse.sh` and
  every regression run) finds Ollama, OpenClaw and the Node OpenClaw runs on,
  compares them with `host-requirements.json` and the current public releases,
  and records `state/host-services.json` (with `updated`, what it changed),
  which `configure` copies into `release.json` and every regression manifest
  embeds as `hostServices`: that record, not a pin, is what certification reads.
  `install`, `up`, `upgrade` and `host-check --update` update a service behind
  current or below the minimum, the way it was installed (Ollama.app from the
  signed release zip, checked against GitHub's digest and Ollama's Developer ID
  team; Homebrew; `npm install -g openclaw@<current> --allow-scripts=openclaw`),
  with the gateway stopped first. A plain `host-check` never changes the host.
  A failed update below the minimum fails; above it, the version is kept and
  one `host-update` issue is filed per service and version (or
  `state/host-updates.md` written where `gh` cannot file); a failed lookup says
  so, keeps what is installed, and is never read as current. `RE_HOST_UPDATE=0`
  turns updating off. `openclaw.required` is `false` (#847, the sunset in
  favour of localLangChainStack's A2A agent, the `langchain-agent` service): a
  missing OpenClaw, one below `openclaw.min` (after any update), or one on a
  Node other than `node.exact` is a warning, and `up` runs without the native
  gateway (`openclaw_usable`); `RE_OPENCLAW=off` skips it on a Mac that has
  one. With `required` back at `true` each of those fails install. re-init
  still generates the gateway's home and certificates, so an OpenClaw installed
  later is picked up by the next `up`. The probe resolves the `openclaw` the LaunchAgent runs
  (`RE_OPENCLAW_BIN`/`OPENCLAW_BIN`, Homebrew's prefix, then PATH).
- **The install's PKI and the TLS switch** (#729, #668). `re-init configure`
  issues, on every run, a CA per install under `<install>/pki` with the suite's
  `scripts/lib/re_pki.py` (ECDSA P-384, the transport profile's validities):
  a certificate per engine instance (its compose names, `urn:uuid:`), the
  instance registry, Manager's pair and the CLI's `harness`. `--tls on` (or
  `RE_TLS=on`; default off, recorded in `.env` and `release.json` with the
  profile id) puts the engines and the instance registry on TLS 1.3 with mTLS:
  `RE_TLS_*` and read-only mounts of the instance's certificate, the CA and the
  CRL (never the CA key), `https` URLs in both registry views and from each PE
  to its RE, health checks that present the certificate, and a generated
  `compose.tls.yml` for the registry, which serves through the suite's
  `re_tls_server.py`. Manager's visualizer backend takes the `manager`
  certificate (it reads the registry over https and reaches the engines with
  it), and tls-proxy serves `config/nginx.lane.conf`, generated from
  `config/nginx.conf` by the suite's `tls_proxy_lane_conf.py` (TLS 1.3 at the
  profile, the lane certificate, mTLS upstream). localAI, Qdrant and Redis
  (as localAIStack's docker-compose.tls.yml), re-mcp, PIM and its CSS (as PIM's
  docker-compose.tls.yml; `config/css-https.json` vendored from PIM), Loki,
  Promtail, Prometheus, Grafana and the bridge exporter (as
  docker-compose.observability-tls.yml; Promtail's and Prometheus's lane configs
  derived from the release's own) are on it too. **Not on it, by owner decision
  (2026-11-12), accepted v0.0.2 deficiencies:** Ollama (no host TLS front on a
  release Mac) and Open WebUI (which reaches the gateway over https, trusting
  the install CA). The native OpenClaw gateway serves the lane's certificate
  (`pki/openclaw` in localOpenClawStack#92's layout; `realityengine` passes
  `OPENCLAW_TLS_DIR`), its browser sidecar's CDP sits behind nginx with mTLS,
  and the PEs reach the gateway at `wss://`. `machines-load` presents the
  harness certificate and trusts the install CA; `urls` and `trust-ca` follow
  the switch, and `configure` keeps an install's switch across `up`; the default flips once all have (the release gate,
  `--require-compliant`). With TLS off the `certs/` pair serves the proxy, Manager
  and Loki as before, now issued by the same install CA (`web`, re_pki P-384;
  re-init's own RSA CA is retired and its key removed, #729).
- **K-lines** (#603, RealityEngine_Manager#372). Capture is off at boot unless the
  install is configured with `RE_KLINE_CAPTURE=on` (`reinit --kline-capture on`,
  kept in `.env`). Manager's K-line panel switches it at runtime, so
  `visualizer-backend` gets `RE_KLINE_CAPTURE` (shown as the boot setting).
  - The host's K-line archive (`${RE_KLINE_ARCHIVE_HOST:-~/.reality-engine/kline-archive}`)
    is mounted as `RE_KLINE_ARCHIVE_DIR`. It lives outside the install, so
    `uninstall --purge` keeps it; archive before purging, because the purge
    removes the engines' store volumes.
  - The panel's schedules live on the install's `manager-state` volume.
  - This is the one host path an install mounts that is not the install
    directory or the gateway's home. It is a host data directory, not a checkout.
- **The OpenClaw gateway is the Mac's own `openclaw`, not an image** (#592).
  `re-init configure` (and `machines-load`) generate its home in
  `<install>/openclaw` with localOpenClawStack's scripts, in the `entries`
  format with the Mac's paths (`HOST_INSTALL_DIR`, recorded in
  `state/host-install.json`), loopback bind, Ollama on 127.0.0.1 and the
  browser sidecar's CDP (`RE_PORT_BROWSER_CDP`, default 9222, published on
  127.0.0.1 only). It copies those scripts and the sandbox Dockerfile to
  `<install>/ocs`, with the token in a private `.env`. `realityengine up` then
  runs `ocs/scripts/native-gateway.sh up --no-generate`: the LaunchAgent
  `org.realityengine.openclaw-gateway` on `127.0.0.1:${RE_PORT_OPENCLAW}`;
  `down`, `upgrade` and `uninstall` stop it first. Containers reach it at
  `host.docker.internal`. The images are 12.

- **Sandbox replicas** (`realityengine sandbox`, #605) are not compose services.
  - **Logic:** re-init's `sandbox-*` jobs run RealityEngine_CI's
    `scripts/sandbox.py`, copied into the image with its four libraries.
  - **Launch:** the CLI starts each replica container from the instance's own
    image, on a network of its own, `<project>-sandbox-<name>`.
  - **Labels:** both the container and the network carry
    `org.realityengine.sandbox.project=<project>`. `uninstall` and
    `uninstall.sh` find replicas by that label.
  - **State:** `<install>/state/sandbox/<name>/`.
  - **TLS installs only**, with a certificate issued by the install's CA.

## Testing

- `scripts/tests/test-host-preflight.sh`: the host preflight against stubbed
  curl/ollama/openclaw/node/gh, under `/bin/bash`.
- `scripts/tests/test-release-init.sh`: `configure` and `sandbox-prepare`
  against a scratch install; no Docker.
- `scripts/tests/test-release-images.sh`: the catalog check's refusals.
- A live install builds the images locally and runs
  `release/realityengine install --local --dir <scratch>`. It starts the whole
  suite, so it needs the owner's go-ahead; it collides with the development
  stacks' ports (4000, 8080, 18789) and memory.

## Local exception: the installer runs on bash 3.2

The contract's bash rule does not apply to the installer CLI
(`realityengine`, `install.sh`, `uninstall.sh`): they ship to clean Macs
and must run on macOS `/bin/bash` 3.2.

## Standing rules

The standing rules are in
`../docs/ENGINEERING_CONTRACT.md`, which is
authoritative. They are not listed or summarised here, so this file never
falls behind the contract. Read it before changing anything here.
