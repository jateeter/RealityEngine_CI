# #668 transport review

Checked transport security/BOM/profile/inventory, native startup TLS selection, compose defaults, and release Qdrant/Ollama front generation. Created [draft inventory and exceptions](docs/V0_0_3_TRANSPORT_EXCEPTIONS.md).

**70 logical links: 51 meets / 14 partial / 5 does not meet.** Historical evidence, conditional on TLS-enabled lanes; includes test-only peers. No current handshake certification.

Riskiest three recorded gaps:

1. Yuma MQTT: external plaintext, no transport compensation.
2. Release-to-Ollama: recorded plaintext across Docker host gateway, carrying prompts/completions.
3. Browser-to-Open WebUI: recorded plaintext, including login/session and conversation traffic; loopback isolation is the compensation.

Documentation/configuration disagreements:

- Historical compliant flags coexist with HTTP notes; native and compose default to TLS off (startUniverse.sh:414,2726; docker-compose.yml:5,54). These counts cannot certify default startup.
- Release-to-Ollama remains plaintext in inventory despite implemented host TLS front (release/init/reinit.py:123,741,1175). Retained conservatively pending route verification.
- Qdrant client deficiencies predate its front, now generated in release/init/reinit.py:741,755,765. Separate client route verification from the deficient backend hop.
- BOM labels Rust/Go non-voting followers; CLAUDE.md describes five voters. Go inventory omits release despite a release image in BOM.
- Profile's externalParties rule refuses exceptions, yet inventory/docs permit MQTT, Epic and npm package version-check deficiencies. Owner must reconcile this policy conflict explicitly.
- Compliant flags with deficiencies (Go egress, OpenClaw, CSS) count as partial here; missing lane evidence also counts as partial. Hybrid fallback is permitted by the current profile and is disclosed per lane.

Remaining: owner signatures/dates, confirmation or creation of closure issues, reconciliation of stale records, fresh release-lane probes under #728. All exception targets are proposals. Only Markdown files changed; no services, runtime configuration changes, GitHub writes or tests. Checked complete coverage of canonical inventory IDs while generating the tables.
