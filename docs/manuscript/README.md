# RealityEngine V0.21 — reference document

**Authoritative rollup of the comprehensive academic view of RealityEngine**
(owner, 2026-12-29). It is the one place the theory, the architecture, the
release accounting and the status of every claim are stated together. Contracts
and code stay authoritative for what is implemented: when the two disagree,
the repository wins, and the difference is recorded for the next version in
the open corrections issue (V0.22: #1252), never patched into this PDF.

`RealityEngine_V0.21.pdf` (rev. 2026-12-29, 84 pp.) is the current single statement of RealityEngine: theory, architecture, release v0.0.3 as delivered, and the plan for v0.0.4 and v0.0.5. It supersedes V0.20.

Use it as guidance and as a validation baseline for operational deployments:

- **Section 17 / Table 16** and `V0.21_mapping_table.md` map every component, mechanism and claim to one status (Implemented, Partial, Design, Hypothesis) and one target release, with issue evidence. A deployment check should confirm that each item marked Implemented for v0.0.3 is present, and that no Design item is presented as running.
- **Section 17.8** records where the repositories and earlier documents disagreed. The repository was followed.
- **Section 18** describes the targeted deployed architecture. Each element carries its status and target.
- `V0.21_CHANGELOG.md` lists what changed from V0.20.

Where this document and the repositories disagree, the repositories win; open an issue so the next version can be corrected.

Claims are self-tested or self-attested, never certified.
