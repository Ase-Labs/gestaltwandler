# GW-008 – Capability Gap

## Purpose

Formally determine that the current Capability basis cannot satisfy a known Goal requirement under the declared conditions, and describe the missing ability as a deterministic machine-readable contract.

## Separation of responsibilities

```text
Goal
  ↓
Requirement expansion
  ↓
Abstract capability requirement
  ↓
Registry retrieval
  ↓
Contract comparison
  ↓
Satisfied OR Capability Gap
```

GW-008 stops here.

```text
Capability Gap
  X
  └── no generation in GW-008
```

GW-009 may consume this artifact only after its own architecture is approved.

## Gap truth conditions

A Gap may be emitted because:

1. no provider exists for the required semantic ability;
2. providers exist but fail the required semantic/typed contract;
3. hard Goal constraints exist that the currently frozen CapabilityMeta cannot yet prove.

The third state is explicitly `constraints_unverified`, not a fabricated failure or fabricated success.

## Determinism

The Gap fingerprint includes the Goal, Situation, exact Registry fingerprint and exact requirement knowledge fingerprint. The same inputs yield the same result.

## Demonstrator

`terrain_assessed` expands to `terrain_classification` with typed image input and typed terrain-classification output. The GW-007 base registry has no such provider, producing a real `no_provider` Gap.
