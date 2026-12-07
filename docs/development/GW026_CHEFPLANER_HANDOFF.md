# GW-026 Chef-Planer Handoff

Status: **REVIEWED – SUPERSEDED BY CHEF-PLANER v0.26.1 FREEZE**  
Parent: **GW-025 Chef-Planer v0.25.1**

## Implemented

GW-026 removes `profile_id` from the per-cycle mission decision. The mission now supplies only a raw `SituationSnapshot`; a new metadata-only authority resolves it against the exact three profiles already authorized by frozen GW-025.

```text
SituationSnapshot
        ↓
exact authorized-profile matcher
        ↓
0 matches  → UNKNOWN → STOP
1 match    → exact profile receipt
>1 matches → AMBIGUOUS → STOP
        ↓
GW-025 hard-feasibility / ranking / physical residency
```

No nearest-profile fallback, interpolation, tie-break ranking, Genesis, or profile synthesis is introduced.

## Real reference result

Resolved profile sequence:

```text
nominal_gpu
gpu_lost
low_energy
nominal_gpu
gpu_lost
low_energy
low_energy
nominal_gpu
gpu_lost
low_energy
```

Capability sequence remains:

```text
rich_gpu
balanced_cpu
low_power.full
PAUSE
PAUSE
low_power.full
low_power.full
rich_gpu
balanced_cpu
low_power.full
```

Physical evictions remain Cycle 4 `rich_gpu` and Cycle 5 `balanced_cpu`; both later return as generation 2 with current Canonical Mission State. Final state remains 8 executions / 1,064,000 bytes.

## Review-sensitive decisions

1. **Exact-match semantics** – candidate v1 uses exact equality against the loaded authorized profile resource projection plus a bound hardware-health class. It does not use ranges, tolerance, nearest-neighbor behavior, or probabilistic classification.
2. **Snapshot trust** – `external_explicit_observation_v1` is only an input contract. GW-026 does not attest that RAM/CPU/energy/GPU/network values came from real sensors or a trusted OS observer.
3. **UNKNOWN** – zero matches stop before GW-025. There is no default profile.
4. **AMBIGUOUS** – multiple matches stop. Ranking is forbidden from choosing between profile interpretations.
5. **Parent authority** – the output may only be one exact profile already bound by GW-025; GW-026 cannot create or rewrite a profile.
6. **Hard feasibility** – the resolved Situation Profile may change the hard-feasible cohort exactly as GW-025 already proved. The GW-021 bridge itself remains `ranking_only` and still cannot.
7. **Hardware/RAM claims** – no new hardware measurement, RAM ownership, or numeric reclamation claim is introduced.

## Negative evidence

The candidate includes explicit fail-closed tests for:

- profile-id injection;
- UNKNOWN snapshot;
- UNKNOWN before any worker creation;
- synthetic AMBIGUOUS match;
- hardware-health mismatch;
- loaded-profile SHA drift;
- parent-policy drift;
- resolution-receipt tamper.

## Test state

```text
399 frozen/inherited GW-025 tests
 22 GW-026 tests
─────────────────────────────
421 / 421 Source PASSED
421 / 421 separately installed Wheel PASSED
```

Worker/Main-Process boundary tests are executed in fresh pytest processes so that an earlier test cannot pre-import `gestaltwandler.mission_implementations` and invalidate the intended isolation assertion.

## Candidate identities

See:

- `data/situation_profile_resolution/real_situation_profile_mission.json`
- `data/situation_profile_resolution/integration_evidence_v0260.json`
- `data/situation_profile_resolution/wheel_reproduction_v0260.json`
- `data/situation_profile_resolution/test_gate_v0260.json`

## Suggested next architecture boundary

If GW-026 freezes, the next unresolved authority is **not profile selection** but the trustworthiness and temporal validity of the SituationSnapshot itself.

A natural GW-027 would be **Situation Observation Provenance / Freshness Authority**:

```text
observer / sensor / OS source identity
        +
observation time / cycle binding
        +
freshness window
        +
field provenance
        ↓
trusted SituationSnapshot
        ↓
GW-026 Profile Resolution Authority
```

That should remain separate from GW-026 so a profile resolver never silently becomes a sensor-trust authority.
