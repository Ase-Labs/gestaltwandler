# Chef-Planer Decision – GW-021 v0.21.1

Status: **FROZEN**  
Parent: **GW-020 Chef-Planer v0.20.2**  
Mission: **Capability Resource Calibration / Planning Bridge**

## Decision

GW-021 is accepted only as a **ranking-only reference planning policy**. It does not promote GW-020 observations into hard RAM, CPU, transition-cost, Safety, CapabilityMeta, or Qualification authority.

The first policy is frozen as `gw021.reference_policy_v1` with `cohort_max_ratio_v1` normalization and these explicit weights:

```text
materialization incremental Working Set  4.00
execution wall time                     0.50
execution incremental Working Set       0.25
transition wall time                    0.50
transition incremental Working Set      0.25
```

These weights are accepted **only for the exact GW-021 application scope**. They are not a universal cost law.

## Chef-Planer freeze fixes

### 1. Pre-use evidence integrity

The candidate validated GW-020 evidence only when `IsolationPlanningEvidence` was created. Afterwards, mutable in-memory profile values could be changed while a new decision still cited the old frozen evidence fingerprint.

v0.21.1 therefore revalidates the complete raw GW-020 evidence immediately before every planning use and also fingerprints the derived capability/transition index. Post-validation p95 mutation, profile removal, or contract mutation is fail-closed.

### 2. Explicit source → application scope transfer

GW-020 measured under:

```text
fresh_python_process.capability_isolation.v1
```

GW-021 applies those observations in:

```text
long_lived_compact_registry.reference_planning.v1
```

This transfer is now explicit as:

```text
fresh_process_to_long_lived_ranking_hint_v1
```

and is allowed only as `ranking_only`.

The application contract binds:

- workload class;
- exact fixture SHA-256;
- target hardware identity;
- Compact Registry SHA-256;
- budget-catalog fingerprint;
- Goal SHA-256;
- allowed target profile IDs.

The frozen reference profile is `mission.gpu_lost` only.

### 3. Current-body consistency

If `current_analysis` is supplied, that capability must already be materially present in the Compact Registry. A caller cannot claim a current executable body that has never been materialized.

### 4. Transformer provenance for measured transitions

A transition profile that used a State Transformer is exact only if the current transformer identity matches the measured:

```text
capability_id
version
code_sha256
meta_sha256
```

If no transformer identity catalog is supplied, transformer-dependent transition evidence remains unavailable. It is never guessed.

### 5. Replay-complete decision identity

The serialized `ResourcePlanningDecision` now contains every input used in its fingerprint:

- full target profile;
- Goal SHA-256;
- Registry SHA-256;
- budget-catalog fingerprint;
- frozen base-resolution fingerprint;
- contract/evidence fingerprints;
- application scope/context fingerprints;
- optional transformer-catalog fingerprint;
- materialization state;
- all candidate evaluations.

The decision fingerprint is directly recomputable from the serialized decision with the `fingerprint` field removed.

### 6. Policy numeric hygiene

Non-finite weights are rejected. The policy may intentionally reorder hard-feasible candidates, but cannot create or remove hard feasibility.

## Frozen reference behavior

```text
Cold body:
base balanced_cpu → GW-021 balanced_cpu

Only low_power.full materialized:
base balanced_cpu → GW-021 low_power.full

Both materialized:
base balanced_cpu → GW-021 balanced_cpu
```

Hard-feasible candidates are unchanged in every case.

## Frozen identities

```text
GW-020 source Evidence:
b2cee3c21909d0cf34b3ebfa72e380590cd17d63946d9457a4caf1cb9e0ef6aa

Planning Contract:
ef5fa773e5af7cd1a95192a4855603099789e012586c753e7de82c4d3f5c9e81

Application Scope:
b3dbb648e360ea669967e04161fb18fb869de6df2c65443b3a15cdcd6b997826

Application Context:
be12246a9b5d421b2677c269a513545b874dcf7638d37066744a2ba4229bb034

Reference:
371c2e9a0d486ee33fa8a3273701ad1450c8a727574484cb38881766f68e98d3

Integration Evidence:
b7b64c60c7e26b4da99f2e00a6ac92c0bb4fffc971a3010f5ba805bb3a5cc313

Freeze Evidence:
c5ede46c5a14cd184206a7ee8eded682ba073f4b10daa6b760fee6ed18935fd0
```

## Test gate

```text
288 frozen GW-020 lineage
 24 GW-021 tests
────────────────────────
312 / 312 Source PASSED
312 / 312 installed Wheel PASSED
```

Source and Wheel produce byte-identical reference JSON.

## Remaining boundary

GW-021 proves that materialization state can influence ranking. It does **not** yet define a lifecycle for eviction, expected reuse horizon, amortized materialization cost, or physical module unloading/reclamation.
