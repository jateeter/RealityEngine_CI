## Automated non-author review — changes required; do not merge

GitHub Copilot submitted exact-head reviews on all six PRs. Each is `COMMENTED`
with a **Changes recommended** assessment; none is an approval. The following
validation is author triage of those external findings, not an independent
organizational certificate. No source or PR head was changed during this review.

### High priority

1. **Scala can erase a new unrelated OSRE contribution.** Reply-vector adoption
   and its matching ownership map use separate monitor acquisitions in `doPush`.
   A controlled engine-level interleaving accepted retirement between them and
   changed an expected foreign value of **0.75 to 0.0**. Publish the vector and
   ownership map atomically, with an interleaving regression.
   [External finding](https://github.com/jateeter/RealityEngine_Scala/pull/296#discussion_r5064801219)

2. **CI can publish a false READY/fence receipt after PE restart.** The Source
   inventory and zero-vector proof come from different reads. An actual private
   C++ PE restart at that boundary changed **49 Sources to 0**, yet the receiver
   returned **READY** with `cacheFenceVerified=true`. Validate original inactive
   Sources, expiry/conflicts and zero cells from the same state snapshot.
   [External finding](https://github.com/jateeter/RealityEngine_CI/pull/1185#discussion_r5064802578)

### Other confirmed correctness findings

3. **Rust rejects whole-valued HTTP snapshots.** An expired `[1]` observation
   copied directly from GET into retirement returned **409 in Rust** and **200
   on the other four voters**. Raw serde JSON equality distinguishes the native
   floating representation from the canonical HTTP integer. Compare numeric
   samples correctly without accepting mismatched types/lengths, and test the
   actual HTTP round trip.
   [External finding](https://github.com/jateeter/RealityEngine_Rust/pull/144#discussion_r5064799810)

4. **Empty foreign regions incorrectly block retirement on all five voters.**
   Retiring `[4,8)` with a distinct, empty `[6,6)` Source returned **409 on all
   five**, although it owns no cells. Require positive foreign length for the
   interval-overlap branch while preserving the independent alias/negative-region
   refusals.
   [C++](https://github.com/jateeter/RealityEngine_CPP/pull/281#discussion_r5064798402),
   [Rust](https://github.com/jateeter/RealityEngine_Rust/pull/144#discussion_r5064799818),
   [Go](https://github.com/jateeter/RealityEngine_GO/pull/95#discussion_r5064798965)

5. **Empty attribution is accepted in Lisp and Scala.** Native HTTP retirement
   with `origin: ""` returned **200 in Lisp/Scala** and **409 in C++/Rust/Go**.
   This conflicts with the explicitly-attributed-sensor contract. Require a
   non-empty origin consistently.
   [External Lisp finding](https://github.com/jateeter/RealityEngine_LSP/pull/279#discussion_r5064802260)

### Validation gaps

6. **The shared runner asserts inputs but only records outputs.** Unanimous
   wrong outputs could therefore qualify. Add the declared output oracle to
   every push verdict. A separate audit of the existing run found **25/25 actual
   recorded outputs do match** the oracle; retain that historical result rather
   than relabeling its observed outputs as wrong.
   [External finding](https://github.com/jateeter/RealityEngine_CI/pull/1185#discussion_r5064802600)

7. **Scala's new core unit test omits ownership-refusal paths.** Add paused
   overlap, sensor-alias and OSRE-conflict cases and assert no mutation on refusal.
   Existing native HTTP qualification already covers those paths, so this is a
   component-regression gap, not a claim that no integration coverage exists.
   [External finding](https://github.com/jateeter/RealityEngine_Scala/pull/296#discussion_r5064801236)

### Review scope and disposition

- Six submitted reviews, nine inline comments, seven consolidated triage items.
- The CI review explicitly flags **62 files** as potentially unreviewed, including
  large evidence/archived-source files and the harness. Its inline harness finding
  does not establish full file coverage. Focused re-review is needed after fixes;
  this is not a complete audit of every evidence file.
- Runtime probes used private TLS identities/free ports and stopped their own
  children. The Scala reproduction is a deterministic legal monitor interleaving,
  not a claim that random concurrent HTTP load triggered the race.
- Reviewed heads and full external review links are listed below. Code, existing
  evidence and review heads were preserved. Original bounded passes remain
  historical observations; these additional failing cases prevent acceptance.
- **Next:** address the defects in the native implementations and CI receiver,
  add targeted regressions, rerun the complete five-voter lane and obtain fresh
  non-author review of the new exact heads. Keep all six PRs unmerged meanwhile.
- All work stays in **V0.0.4**. **V0.0.3 stays CLOSED**; remaining Mosquitto work,
  production authorization and domain admission remain OPEN.

### Exact-head review records

- [jateeter/RealityEngine_CPP #281](https://github.com/jateeter/RealityEngine_CPP/pull/281#pullrequestreview-6519580667): `4ffdce1567999beeb3805733d5ee9547716e42f4`
- [jateeter/RealityEngine_LSP #279](https://github.com/jateeter/RealityEngine_LSP/pull/279#pullrequestreview-6519585405): `e23d893f8945d4df10aed808d6f35d1199581dfd`
- [jateeter/RealityEngine_Scala #296](https://github.com/jateeter/RealityEngine_Scala/pull/296#pullrequestreview-6519584186): `fffabb53a09e70418072a7ca0b9e20c49e0fb323`
- [jateeter/RealityEngine_Rust #144](https://github.com/jateeter/RealityEngine_Rust/pull/144#pullrequestreview-6519582476): `74799e3e18821d7f80d75938b6bf49e94aca3a86`
- [jateeter/RealityEngine_GO #95](https://github.com/jateeter/RealityEngine_GO/pull/95#pullrequestreview-6519581412): `68da6297097d1210216c3c904ce3ed1324656b5c`
- [jateeter/RealityEngine_CI #1185](https://github.com/jateeter/RealityEngine_CI/pull/1185#pullrequestreview-6519585801): `0fb522fa5115e72cecb7a1c8417e18bab05a6b56`
