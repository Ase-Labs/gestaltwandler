# GW-024 – Physical Residency Mission Runtime v0.24.1

Status: **FROZEN – CHEF-PLANER v0.24.1**  
Parent: **GW-023 Chef-Planer v0.23.2**

## Mission

GW-024 integrates the previously separate planning, logical residency and physical-worker mechanisms into one running mission. It does not introduce a stronger memory claim.

The mission-level execution body is now:

```text
Parent / Mission Runtime
├── Compact DNA + MetaLayer
├── frozen GW-021 ranking-only planning bridge
├── frozen GW-022 reuse / logical residency
├── latest committed Canonical Mission State
└── GW-023 isolated Capability workers
```

A worker is an execution body, not the authoritative long-term mission state. The parent-owned canonical state is the latest committed mission state.

## Reference flow

The frozen GW-021 application scope permits only `mission.gpu_lost`, therefore GW-024 deliberately keeps Goal, hardware profile, Registry and fixture fixed and changes only the explicit GW-022 reuse forecast / analysis-slot activity. It does not silently widen the GW-021 scope.

```text
Cycle 1  low_power.full       worker A generation 1, state 1
Cycle 2  balanced_cpu         worker B generation 1, A remains warm, state 2
Cycle 3  balanced_cpu                              state 3
Cycle 4  balanced_cpu         A idle=3 -> logical reclaim -> physical evict, state 4
Cycle 5  balanced_cpu                              state 5
Cycle 6  analysis slot pause
Cycle 7  analysis slot pause
Cycle 8  analysis slot pause  B idle=3 -> logical reclaim -> physical evict
Cycle 9  low_power.full       A reload generation 2, latest canonical state 5 -> execute -> state 6
Cycle 10 low_power.full                            state 7
```

## Why the parent-owned canonical state is necessary

At Cycle 4 the low-power worker is evicted with a valid GW-023 checkpoint containing `cycles_completed=4`. The balanced worker then continues the mission and commits state 5 in Cycle 5. Therefore the old eviction checkpoint is no longer the latest mission state.

At Cycle 9 GW-024 requires:

1. replay-valid GW-023 reload into a distinct worker generation;
2. exact artifact revalidation;
3. restoration of the old eviction checkpoint as required by GW-023;
4. **then import of the latest parent-owned canonical mission state**;
5. only then may the reactivated worker execute.

The reactivated low-power worker therefore executes from state 5 and commits state 6. An old checkpoint cannot roll the mission backwards.

## Pre-eviction state synchronization

A warm but inactive stateful worker can contain stale state. Immediately before a GW-022 logical reclamation becomes eligible, GW-024 synchronizes that worker with the latest committed canonical mission state without counting this as a capability use. GW-023 then checkpoints the synchronized worker and terminates it.

This preserves two separate facts:

- `last_used_cycle` remains the last cycle in which the capability actually performed mission work;
- the eviction checkpoint still represents the latest committed mission state available at eviction time.

## Authority boundaries

GW-024 does not change:

- GW-015/GW-021 hard feasibility;
- GW-021 evidence authority (`ranking_only`);
- GW-022 forecast authority (`ranking_hint`);
- Safety or Qualification Authority;
- CapabilityMeta;
- the GW-023 RAM boundary.

It still records:

```text
memory_reclaimed_bytes = null
physical_memory_reclamation_verified = false
```

Physical eviction means only `worker_process_terminated_and_absent_v1` in the GW-023 sense: the old execution-body process is terminated and absent.

## No hidden scope expansion

GW-021 is frozen to `mission.gpu_lost`. GW-024 therefore does **not** claim that the planning bridge is already valid for every GW-015 hardware profile. The reference mission isolates lifecycle economics inside the exact previously authorized planning scope.

## Review questions intentionally left to Chef-Planer

1. Should future GW-021 application scopes be widened to support physical-residency planning across changing hardware profiles?
2. Should parent-owned canonical mission state become a general Runtime contract rather than a GW-024 mission adapter?
3. Should inactive warm workers be synchronized continuously, only at eviction eligibility, or by a future cost-aware synchronization policy?
4. Should future physical residency introduce worker pooling? GW-023 currently freezes one worker per Capability, so GW-024 does not pool.


## Chef-Planer v0.24.1 freeze hardening

The final freeze adds two fail-closed invariants beyond the original v0.24.0 reference:

1. unexpected disappearance of a logically resident/current worker cannot trigger an implicit auto-materialized rebirth; cycle-boundary worker residency must match logical residency and mission execution/state I/O uses active-only worker APIs;
2. a parent Canonical Mission State may overwrite a restored GW-023 eviction checkpoint only after proving it is equal to or newer than that checkpoint. Equal-progress payload divergence is rejected.

The reference Cycle-9 proof is checkpoint state 4 -> canonical state 5 (`canonical_newer`) -> execute state 6.
