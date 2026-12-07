# CHEF-PLANER DECISION – GW-006 v0.6.1

## Decision

GW-006 is **FREIGEGEBEN** as the new binding lineage after a focused freeze patch.

## Accepted mission result

The project now implements a real MetaLayer-authoritative degradation ladder:

`FULL → DEGRADED → FALLBACK → MINIMAL → SAFE_STATE`

Each transition occurs at a Cycle Boundary, follows exactly the MetaLayer-declared next capability, and remains semantically separate from:

- GW-003 local `A ?? B` fallback,
- GW-004 external Situation re-planning,
- GW-005 Canonical State Migration.

## Freeze patch

The submitted v0.6.0 allowed two forms of semantic drift:

1. a lower tier could keep the same ports/provides while silently dropping a hard invariant;
2. the generic `resource_limit` trigger did not say *which* resource was constrained, although a degradation can relieve one resource while worsening another.

v0.6.1 closes both gaps.

### Invariant authority

For every adjacent degradation step:

`source.invariants ⊆ target.invariants`

A tier may add invariants but may not weaken inherited hard invariants.

### Resource-scoped degradation

A `resource_limit` request must name the pressured resource.
The current capability MetaLayer declares the dimensions that the next step is intended to relieve using `resource_relief`.

For GW-006 the supported explicit dimensions are:

- `cpu`
- `storage`

The ladder validator checks that the next tier actually improves the declared resource profile.

The shipped compression ladder declares only CPU relief, because descending reduces compression effort but increases stored output size. A storage-pressure request is therefore rejected instead of causing counterproductive degradation.

## Evidence

- 66/66 tests pass.
- The full five-level ladder executes for explicit CPU pressure.
- Output sizes: 3374 → 3858 → 4368 → 5514 → 133021 bytes.
- Every output remains lossless against the 133,000-byte source.
- No GW-003 `FallbackEvent` is produced by the GW-006 FALLBACK level.

## Next mission

GW-007 remains the planned WorkDNA / Agent Handoff step. It must build on v0.6.1 without silently weakening the runtime MetaLayer authority established through GW-001…GW-006.
