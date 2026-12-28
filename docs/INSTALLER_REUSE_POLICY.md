# Installer image reuse and optional OpenClaw

Owner request, 2026-12-28: pull Open WebUI, Ollama, Prometheus, Loki and Grafana
only when needed, and offer OpenClaw as an optional deployment.

## Behavior

- Container images remain pinned to release digests. A cached matching image
  is reused; a missing or changed digest is pulled. The init-image preflight
  checks the local image cache before pulling. Compose pull and up both use
  the `missing` policy, including fallback paths. No arbitrary newer tag is
  substituted, and foreign containers/volumes/configuration are not adopted.
- Ollama remains native for Apple Silicon MLX. The bootstrap uses the running
  server's version when available; existing compatible installations and model
  artifacts are reused. Missing/below-minimum installations are repaired.
  Merely being behind a newer upstream release does not force an update.
- `--update-host-services` explicitly requests current Ollama and selected
  OpenClaw versions. `realityengine host-check --update` also requests current
  versions; plain host-check reports only. Failed lookups remain disclosed.
  `RE_HOST_UPDATE=0` continues to prohibit CLI updates.
- Fresh bootstrap/CLI installs default to OpenClaw off. Existing installs keep
  `CONF_OPENCLAW` or their previous generated `.env` selection. Explicit flags
  override saved state, and the CLI saves the choice for later commands.
- `install.sh --with-openclaw` installs or repairs OpenClaw when necessary and
  enables its native gateway, generated agents and optional browser sidecar.
  Compatible existing OpenClaw is reused. `--without-openclaw` skips its npm
  lookup/install/update and compatibility probes, disables gateway/browser and
  leaves an existing host package intact. Explicit enablement requires a usable
  gateway/Node; it cannot silently claim deployment while falling back.
- Node is still required for the native Ollama TLS front. Disabling OpenClaw
  does not remove that independent host dependency. TLS and digest policies
  remain unchanged; Open WebUI uses Ollama directly and LangChain A2A remains
  the default agent path when OpenClaw is off.
- The bootstrap handles chosen host services once and sets `RE_HOST_UPDATE=0`
  for its CLI child, preventing a historical pinned CLI from redundantly
  updating the same host or an OpenClaw deployment the operator declined.

## Examples

```bash
bash install.sh --check
bash install.sh --with-openclaw
bash install.sh --without-openclaw
bash install.sh --update-host-services
./realityengine up --with-openclaw       # gateway must already be installed
./realityengine up --without-openclaw
./realityengine host-check --update
```

## Delivery and verification

This follow-up builds on the clean-Mac fixes in PR #1211. Published V0.0.3 and
the already-built RC2 images/installers remain unchanged. The new CLI requires
a fresh candidate source pin, image build and installer hash/catalog refresh;
existing certification receipts cannot certify these source changes. Do not
replace any published or previously recorded RC2 digest to conceal this change.
The main GA bootstrap constants stay pinned to their published release until
that release workflow selects a new candidate.

Tests exercise actual CLI parsing and function bodies with isolated external
command doubles: cache hit/miss and digest change, Compose missing policies,
minimum versus explicit-current host update behavior, declined OpenClaw without
npm/probes, explicit on/off and saved choice, and bootstrap host-service branches.
The existing live Compose fixture also verifies cached-image pull behavior and
all-profile cleanup. These checks do not install/update host services, claim
actual optional gateway delivery or replace fresh release certification.
