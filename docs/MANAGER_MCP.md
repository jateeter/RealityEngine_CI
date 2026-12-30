# Instance-scoped Manager MCP binding (V0.0.4)

This opt-in profile exposes Manager observations and bounded controls through the
existing Streamable HTTP MCP gateway. It complements Manager#494 per-window RE/PE
routing. V0.0.3 remains closed; this does not authorize MQTT production execution.

## Tools and boundaries

| Tool | Inputs | Scope |
|---|---|---|
| `manager.instances` | none | Registry inventory filtered to certificate capabilities |
| `manager.observe` | `instance`, `operation` | `re_state`, `pe_state`, `machines`, `machine_graph`, `re_health`, `pe_health`, `streams`, own `audit` |
| `manager.control` | `instance`, `operation`, `operationId` | `push`, `step`, `stop_auto` |

Use exact registered instance IDs, never runtime aliases. The instance selects both
RE and its paired PE through `X-RE-Instance`; an unknown/stopped instance refuses
rather than borrowing another engine. `push` invokes the PE push workflow; `step`
requires an already configured manual perceptual simulation. No arbitrary URLs,
paths, request bodies, shell commands, global engine switch or auto-start is exposed.
Additional operations require explicit tool mapping, capability review and tests.
`manager.observe/audit` returns only the caller's own selected-instance events.

## Secure deployment

Run a **dedicated** gateway with `RE_MCP_MANAGER_POLICY` set. This profile registers
only these three tools and disables legacy native tools/resources and global `/audit`.
Legacy gateway mode is preserved; its unconfigured Manager tools fail closed.
Manager tools through stdio are denied because no verified HTTP caller exists.

1. Keep Manager's browser/backend control origin on the private operator network.
   Routing headers are not authentication. MCP does not add authorization to existing
   browser REST endpoints; do not publish Manager REST as an alternative control path.
2. Issue a gateway certificate and individually managed client certificates using the
   existing lane CA. Set `RE_TLS_CERT`, `RE_TLS_KEY`, `RE_TLS_CA`, `RE_TLS_CRL` and
   `RE_MCP_HTTP_HOST`/`RE_MCP_HTTP_PORT`. Use the suite TLS 1.3 profile and CRL;
   no trust-verification bypass. The gateway-to-Manager leg uses the same lane.
3. Copy `config/manager-mcp-policy.DISABLED.json` to an absolute owner-private
   regular file (0600), supply the fixed HTTPS Manager origin, enabled flag and
   certificate capabilities. Fingerprints are SHA-256 of **certificate DER**, not
   PEM text or public key. For example:
   `openssl x509 -in client.pem -outform DER | openssl dgst -sha256`.
   Keep keys and enabled policy outside Git. Do not copy fixture identities.
4. Create a task/service-owned 0700 directory **outside every Git repository** for
   `RE_MCP_MANAGER_AUDIT_DIR`, on durable storage. Existing files must be 0600.
   Node 26 (including built-in `node:sqlite`) is the supported runtime here.
5. Set `RE_MCP_ACS_URL` to the trusted Manager `/api/acs`, configure the existing
   ACS signed-consult key securely, and set `RE_MCP_ADMISSION_MODE=enforce` and
   `RE_MCP_REQUIRE_CALLER=true`. Grant only needed tools through
   `RE_MCP_ALLOWED_TOOLS`; control needs this mutation gate in addition to the
   per-certificate capability and ACS approval. Keep Guardian's distinct approver
   certificate requirement. Client-supplied actor headers cannot grant capability
   or determine Manager-profile ACS attribution/deferred ownership.
6. Start `node mcp/src/http-server.js`; connect an MCP client using its own
   certificate to `https://<gateway>/mcp`. Initialize, retain the MCP session header,
   and use tools/list. An ACS ask returns 202; use the existing approver workflow,
   then retry the exact request with its ask ID. Do not interpret a pending ask as
   execution or auto-approve it. No authority is supplied by this document.

Policy JSON permits only minified or two-space serialization, rejecting duplicate
fields. Each principal has a unique ID and certificate fingerprint, exact instance
allowlist, observation names and control names. The file is re-read before each
operation and checked again before dispatch. Revocation/policy edits affect new
calls; an in-flight side effect cannot be atomically cancelled by editing policy.
Use CA/CRL rotation, bounded credentials and network controls as well.

## Audit, recovery and retention

Every parsed profile POST records its ingress admission allow/deny before dispatch.
Authorized operations durably record PREPARED (and control operation-ID reservation)
using one SQLite transaction with WAL and `synchronous=FULL`. COMPLETED contains the
response hash; errors after preparation are FAILED_OR_UNCERTAIN. A returned success
includes call ID and audit sequence/hash. Manager HTTP audit has the same call ID
and validated instance. Correlation headers themselves do not authenticate a caller.

Audit unavailability fails closed before side effects. A crash after PREPARED can
leave an uncertain outcome: inspect the Manager/PE state and correlated logs and
record accountable reconciliation. Never automatically replay. A unique
`(principal, operationId)` reservation survives restart; even a failed/uncertain
operation ID cannot be reused. This prevents replay, not cross-service atomicity or
proof of exactly-once physical actuation. Directory/file replacement is refused.

Retain the database, WAL, ACS ledger, Manager audit and receipt checkpoints with
normal access-controlled backup/retention policies. Do not copy a live database
without a SQLite-consistent backup. The owner CLI verifies and optionally exports:

```
node mcp/bin/manager-audit.js --dir /absolute/private/audit
node mcp/bin/manager-audit.js --dir /absolute/private/audit --export
```

Export into an independently retained audit system and retain checkpoints externally.
The SHA-256 chain detects corruption against retained history, but a host owner can
rewrite an entire unanchored chain; it is not external notarization. It records
bounded metadata/hashes rather than raw observation payloads, private keys or session
tokens. Operations and all their results still need application-specific safety
review. No production accreditation or physical-equipment qualification is claimed.

## Verification

`node --test mcp/test/*.test.js` covers capability denial, spoof resistance,
preflight, audit failure/corruption/replacement and restart duplicate refusal.
The ordinary native MCP smoke explicitly excludes unconfigured Manager tools;
that exclusion is not qualification. The dedicated on-demand lane is:

```
RE_FREE_PORTS=true python3 scripts/test-manager-window-binding.py \
  --output /absolute/new/task-directory \
  --manager /absolute/RealityEngine_Manager --cpp /absolute/RealityEngine_CPP \
  --lsp /absolute/RealityEngine_LSP --scala /absolute/RealityEngine_Scala
```

Coordinate the host live window first. It uses provenance-verified existing native
artifacts, private fixture PKI/free ports, Chrome and installed Playwright. It starts
only its own native pairs, Manager, MCP and fixture registry, tests real TLS/ACS
control approval and browser isolation, then stops its own children. It neither
installs dependencies nor changes global trust. Synthetic fixtures do not establish
production identity binding, five-voter parity, physical delivery or MQTT readiness.
