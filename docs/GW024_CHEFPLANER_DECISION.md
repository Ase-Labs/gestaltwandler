# Chef-Planer Decision – GW-024 v0.24.1

## Decision

**FREEZE APPROVED.** GW-024 becomes the binding `Physical Residency Mission Runtime` parented by GW-023 Chef-Planer v0.23.2.

## Accepted architecture

The latest committed Canonical Mission State remains parent-owned mission authority. A GW-023 eviction checkpoint remains exact execution-body continuity evidence, but it is not automatically the latest mission state once another Capability has continued the mission.

The reference mission proves two physical evictions and one later rebirth:

```text
low_power.full gen1 -> physical eviction at state 4
balanced_cpu continues -> canonical state 5
balanced_cpu -> physical eviction
low_power.full gen2 -> restore checkpoint 4 -> import newer canonical 5 -> execute 6 -> 7
```

## Chef-Planer hardening over v0.24.0

### 1. No implicit worker rebirth

The v0.24.0 worker proxy could auto-create a replacement worker after an unexpected process death. That could execute a fresh/default body before the later canonical progression check noticed a rollback. v0.24.1 makes this fail-closed:

- cycle-boundary logical residency must equal active worker residency;
- `current_analysis` must have an active worker;
- mission execution uses `execute_active()` and never auto-creates a missing body;
- canonical import/export require an already-active body.

Unexpected worker death is therefore **not** treated as an authorized eviction/reload.

### 2. Explicit checkpoint/canonical freshness

Before a reloaded worker may receive parent state, v0.24.1 revalidates the exact GW-023 checkpoint and the Canonical Mission State and proves:

```text
canonical progress >= checkpoint progress
```

For equal progress the full payload must be identical. For a newer canonical state the reference payload's execution/byte progression must be consistent.

Reference Cycle 9:

```text
checkpoint cycles = 4
canonical cycles  = 5
relation          = canonical_newer
```

### 3. Canonical record integrity

The Canonical Mission State fingerprint and CanonicalState digest are both revalidated immediately before import/use.

## Boundaries retained

- planning is still `ranking_only`;
- reuse forecast is still `ranking_hint`;
- logical reclamation precedes physical eviction;
- physical eviction is still `worker_process_terminated_and_absent_v1`;
- no numeric reclaimed-RAM claim;
- no security-sandbox claim;
- no durable parent-process crash-recovery claim;
- no arbitrary descendant-process cleanup claim;
- no hard-budget/Safety/Qualification authority change.

## Test gate

Source: **380/380 passed**.  
Separately installed Wheel: **380/380 passed**.

The full suite is executed disjoint per test file because monolithic sandbox runs hit an infrastructure timeout and physical worker/import tests intentionally require fresh process boundaries.

## Frozen identities

- Policy: `73576a7b6036b1b0b8648cfb9a060c3db8dbb9eba6ab49bfc914055b68ef2f0a`
- Mission Plan: `d867c61ca58b7ef6c0f55a0a7f0df08da092814b68a4bbf10c429b3b42717f08`
- Structural Mission: `0ff1f44e3ff73e4a406e141b73142a6e7e7819a9b5eedb514745d9dea30522fe`
- Integration Evidence: `9e4130f342e98a3246b062798a2a5ca083e89b30ecde80a50f5f69fd44dbb81f`
- Freeze Evidence: `6cb7003eaaabbfcec37ed1d914d91595fd13732f0a5919c0b83ef5147af44598`
- Wheel Reproduction: `844209ae628fd3671039d732337afb4aecee06d5f14826a2e5007766bf89c581`
