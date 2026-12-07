# GW-024 Chef-Planer Handoff

## Candidate

**GW-024 – Physical Residency Mission Runtime v0.24.0 (submitted candidate)**  
Status: **REVIEWED – SUPERSEDED BY CHEF-PLANER v0.24.1 FREEZE**

## Parent

**GW-023 Chef-Planer v0.23.2** is treated as immutable architecture authority.

GW-024 uses its narrow physical definition only: the old dedicated Capability worker terminates and is absent. No reclaimed-byte claim is introduced.

## What is newly demonstrated

A single running mission now combines:

- GW-021 ranking-only resource planning;
- GW-022 expected reuse, warm horizon and logical reclamation;
- GW-023 process-isolated execution bodies and physical eviction;
- GW-005 canonical state migration;
- a parent-owned latest Canonical Mission State for reactivation freshness.

Reference sequence:

```text
C1  low_power.full gen1   state 1
C2  balanced_cpu gen1     state 2; low_power stays warm
C3  balanced_cpu          state 3
C4  balanced_cpu          state 4; low_power logical+physical eviction
C5  balanced_cpu          state 5
C6  pause
C7  pause
C8  pause                  balanced logical+physical eviction
C9  low_power.full gen2   GW-023 checkpoint state 4 -> latest canonical state 5 -> execute state 6
C10 low_power.full gen2   state 7
```

## Key new architectural rule

**An eviction checkpoint is execution-body continuity evidence, not necessarily the latest mission-state authority.**

The latest committed parent-owned Canonical Mission State wins at reactivation. This is required because another Capability may have continued the mission after the old worker was evicted.

## Exact boundaries retained

- planning evidence remains `ranking_only`;
- reuse forecast remains `ranking_hint`;
- logical reclamation still precedes physical eviction;
- physical eviction remains worker-process termination/absence;
- `memory_reclaimed_bytes = null`;
- no Safety/Qualification/Hard-Budget authority changes;
- no main-process import of `gestaltwandler.mission_implementations`;
- underlying Compact Registry executable materialization remains empty;
- one worker per Capability remains unchanged.

## Scope note

The reference uses only `mission.gpu_lost`, because the frozen GW-021 application contract authorizes that profile only. GW-024 intentionally does not broaden that scope by construction.

## Review focus

The main Chef-Planer decision is whether `parent_owned_latest_committed_state_v1` should remain a mission adapter rule or become a future generic Runtime state authority contract. A second decision is whether a future scope-expansion mission should authorize GW-021/GW-022 planning across multiple changing hardware profiles.


## Review result

Frozen successor: **GW-024 Chef-Planer v0.24.1**. See `GW024_CHEFPLANER_DECISION.md`.
