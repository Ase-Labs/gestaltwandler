# GW-006 Chef-Planer Handoff

## Status

**REVIEW COMPLETED – FROZEN AS CHEF-PLANER v0.6.1**

Parent: **GW-005 Chef-Planer v0.5.1**.

## Delivered

- MetaLayer `DegradationSpec`
- fixed five-level order `FULL → DEGRADED → FALLBACK → MINIMAL → SAFE_STATE`
- `DegradationLadder`
- `DegradationController`
- `DegradationGestalt`
- `DegradationStep`
- `DegradationEvent`
- real five-tier lossless Capability demonstrator
- CLI degradation mode
- reuse of GW-005 State Migration for stateful tier changes

## Architecture decisions preserved

- GW-003 `A ?? B` remains local fallback only.
- GW-004 remains Situation → Resolver → Composer → new Gestalt.
- GW-005 remains the only state migration mechanism.
- GW-006 is a separate downward operating-level policy.
- Changes happen only at Cycle Boundaries.
- MetaLayer is authoritative over next target and allowed trigger.
- Hard invariants may not weaken across degradation.
- `resource_limit` is resource-scoped and MetaLayer-declared resource relief is validated.
- No GoalModel change was made.
- No hidden threshold evaluator was invented.
- No global Safety Engine was claimed.

## Demonstrator evidence

```text
FULL        3374 bytes
DEGRADED    3858 bytes
FALLBACK    4368 bytes
MINIMAL     5514 bytes
SAFE_STATE  133021 bytes
```

All outputs decompress to the original payload.

## Tests

```text
47 parent tests preserved
14 GW-006 tests added
66 passed total (47 parent + 14 original GW-006 + 5 freeze tests)
```

## Questions intentionally left for later architecture decisions

- Which component decides that a Goal may be relaxed?
- How are automatic degradation thresholds expressed without embedding policy in runtime code?
- When and how may a system recover upward?
- How does hysteresis interact with recovery?
- Which SAFE_STATE semantics are domain-specific versus global Safety Engine rules?

These are not silently answered by v0.6.0.
