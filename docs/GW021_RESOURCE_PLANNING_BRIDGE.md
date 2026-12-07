# GW-021 – Capability Resource Calibration / Planning Bridge

Status: **FROZEN – Chef-Planer v0.21.1**

Parent: **GW-020 Chef-Planer v0.20.2**

## Purpose

GW-021 introduces a versioned evidence-to-planning bridge. It first executes the unchanged hard MissionResolver and only then applies scope-bound observed signals to the hard-feasible cohort.

```text
Goal + Situation + frozen Whole-Gestalt hard budgets
        ↓
MissionResolver
        ↓
hard-feasible cohort only
        ↓
GW-021 ranking_only bridge
        ↓
materialization / execution / exact-transition hints
        ↓
G*
```

## Authority boundary

Allowed:

```text
GW-020 observed values
→ normalized observed.* dimensions
→ ranking_only
```

Forbidden:

```text
incremental Working Set → ram_peak_mb            ✗
Process CPU ns          → cpu_units              ✗
Transition Wall ns      → transition_cost_units ✗
Evidence                → Safety                ✗
Evidence                → Qualification          ✗
Evidence                → hard feasibility       ✗
```

## Source evidence binding

GW-021 accepts the exact frozen GW-020 Windows isolation evidence:

- hardware: `3af60baabe8c3237bef351a29ec5e127dddae9f354372fb3f01ab2ccd08b5a88`;
- measurement profile: `a10be11111ffb5b3d99cbae6942a38b571f81ffe8621484c7d9255ec40929c23`;
- scope: `99f65ba4013248e9eb7dd1a3df0ffd4ab3c6246212fa67ee730df66364db9bf6`;
- structure: `639e398ba2f30fc24f37529036e3fdc461b1a1fb2768a1729ee93307e8f2eaeb`;
- evidence: `b2cee3c21909d0cf34b3ebfa72e380590cd17d63946d9457a4caf1cb9e0ef6aa`;
- 5 distinct fresh-process runs;
- `nearest_rank_v1`;
- workload `mission.analysis.reference_payload.v1`;
- source environment `fresh_python_process.capability_isolation.v1`;
- fixture `86a1c97a91c01f420356c970551dd108c1473744adce1ae9fc871e62da6f13b9`.

Every planning use revalidates the raw evidence and the derived profile index.

## Explicit application scope

The fresh-process observations are not silently treated as if they were measured in the running planner. The contract freezes the transfer:

```text
fresh_python_process.capability_isolation.v1
        ↓
fresh_process_to_long_lived_ranking_hint_v1
        ↓
long_lived_compact_registry.reference_planning.v1
        ↓
ranking_only
```

The target application is bound to:

- the same workload class and fixture;
- hardware identity `3af60...a88`;
- Registry `9aac45734f969f65c8331402df82c7cd85b623af526f375351c70b238b92ed09`;
- budget catalog `67d72f3acbc1d24225311d824978b57f082a088d5b1c2c412ad073e58286a2eb`;
- Goal `27f02fdf0528de1cbe4b009af5e67691c25d6640f0b7bb904f5d57be50bb9841`;
- profile `mission.gpu_lost`.

Evidence from this contract cannot be applied to another profile/goal/registry by merely reusing the resolver object.

## Policy

Frozen policy ID: `gw021.reference_policy_v1`.

Normalization: `cohort_max_ratio_v1`.

```text
materialization incremental WS  4.00
execution wall                   0.50
execution incremental WS         0.25
transition wall                  0.50
transition incremental WS        0.25
```

The maximum-ratio normalization is cohort-relative. The weights are accepted only for this exact reference policy and application scope. They are not physical units or a future universal optimizer policy.

## Materialization state

```text
not materialized
→ measured materialization ranking signal applies

already materialized in Compact Registry
→ one-time materialization ranking signal = 0
```

`materialized` is a real Registry state, but not proof of exclusive physical memory ownership or later OS reclamation.

If `current_analysis` is supplied, it must already be materialized. This prevents transition ranking from starting from an impossible current executable body.

## Transition evidence

Transition evidence is exact-pair only. If every changed candidate lacks exact coverage, transition dimensions are disabled rather than treating unknown transitions as free.

Transformer-bearing evidence additionally requires the exact measured transformer identity:

```text
ID + version + code_sha256 + meta_sha256
```

Without a matching metadata-only TransformerIdentityCatalog, that transition profile is unavailable. Planning itself imports no transformer implementation code.

## Frozen reference result

```text
Cold:
base balanced_cpu → GW-021 balanced_cpu

Only low_power.full materialized:
base balanced_cpu → GW-021 low_power.full

Both materialized:
base balanced_cpu → GW-021 balanced_cpu
```

Hard feasibility is unchanged in all three decisions.

## Replay identity

The serialized decision now exposes all inputs used in its SHA-256 fingerprint. Removing only `fingerprint` and hashing the canonical remaining decision object reproduces the claimed fingerprint.

Frozen identities:

```text
Planning Contract:
ef5fa773e5af7cd1a95192a4855603099789e012586c753e7de82c4d3f5c9e81

Application Scope:
b3dbb648e360ea669967e04161fb18fb869de6df2c65443b3a15cdcd6b997826

Application Context:
be12246a9b5d421b2677c269a513545b874dcf7638d37066744a2ba4229bb034

Reference:
371c2e9a0d486ee33fa8a3273701ad1450c8a727574484cb38881766f68e98d3
```

## Test gate

```text
288 frozen GW-020 lineage
 24 GW-021 tests
────────────────────────
312 / 312 Source PASSED
312 / 312 installed Wheel PASSED
```

Source and Wheel reference JSON are byte-identical.

## Remaining boundary

GW-021 has no eviction/reclamation lifecycle, no expected reuse horizon and no amortization across future cycles. Those belong to a later mission.
