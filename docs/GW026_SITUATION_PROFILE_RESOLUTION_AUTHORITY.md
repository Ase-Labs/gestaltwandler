# GW-026 – Situation → Profile Resolution Authority

Version: **0.26.1 – Chef-Planer frozen**  
Parent: **GW-025 Chef-Planer v0.25.1**  
Status: **FROZEN – CHEF-PLANER v0.26.1**

## Purpose

GW-025 proved that three exact deployment profiles can change the hard-feasible Capability cohort and drive a real physical worker body. Its reference mission still supplied the chosen `profile_id` per cycle.

GW-026 removes that implementation decision from the mission input. A cycle supplies a raw `SituationSnapshot` only:

```text
RAM / storage / CPU / energy
GPU available?
network available?
offline required?
hardware-health class
        ↓
SituationProfileResolver
        ↓
0 exact authorized matches  → UNKNOWN → STOP
1 exact authorized match    → RESOLVED
>1 exact authorized matches → AMBIGUOUS → STOP
        ↓
only RESOLVED may enter GW-025
```

The resolver never creates a new profile, interpolates budgets, or uses ranking to break ambiguity.

## Snapshot contract

`SituationSnapshot` deliberately has **no `profile_id` field** and rejects unknown fields.

Reference fields:

- `ram_available_mb`
- `storage_available_mb`
- `cpu_available_units`
- `energy_available_j`
- `gpu_available`
- `network_available`
- `offline_required`
- `hardware_health`

The snapshot source is frozen as `external_explicit_observation_v1`. GW-026 does **not** claim that these inputs are cryptographically attested sensor readings or OS hardware measurements.

## Exact matching semantics

The frozen candidate semantics are:

`exact_profile_resource_projection_plus_health_v1`

For each profile already authorized by GW-025, GW-026 compares the snapshot against the exact resource/hardware projection of the loaded `EdgeHardwareProfile`. The only GW-026-specific classifier is the bound hardware-health class.

Reference bindings:

| Profile | Exact GW-025 profile SHA-256 | Hardware health |
|---|---|---|
| `mission.nominal_gpu` | `2101cdcfa947802888f41db581082d7b95fae345fa6f307b11f95c405eea7608` | `nominal` |
| `mission.gpu_lost` | `d971103b3fb69ee60391fe15de3ff15787889ad6855e06341ca6a3a70388fd47` | `gpu_unavailable` |
| `mission.low_energy` | `263b2db594d634dda48a51132c9f732d98f74f363940e6ca9c0c9227e7a367a2` | `resource_constrained` |

There are no fuzzy thresholds and no nearest-profile fallback in v1.

## Authority chain

Before every cycle, before ranking use, and before reclamation use, GW-026 replays the frozen chain:

```text
GW-025 Chef-Planer policy
        ↓ exact fingerprint
GW-026 profile-resolution policy
        ↓
exact loaded profile hashes
        ↓
Registry / Goal / Budget Catalog / Application Context
        ↓
SituationSnapshot
        ↓
replayable ProfileResolutionDecision
        ↓ unique match only
GW-025 Physical Residency
```

A loaded profile mutated after initial construction fails profile SHA revalidation. A resolution receipt whose serialized inputs no longer reproduce its fingerprint also fails closed.

## Resolution receipts

Every cycle records a replay-complete `SituationProfileResolutionDecision` containing:

- exact policy fingerprint;
- exact parent GW-025 policy fingerprint;
- full snapshot;
- snapshot fingerprint;
- all matched profile identities;
- resolution status;
- selected profile identity only when exactly one match exists;
- decision fingerprint.

The decision fingerprint is the canonical SHA-256 of the serialized decision with only the `fingerprint` field removed.

## Real reference mission

The mission file contains raw snapshots, not profile ids. Resolution produces:

```text
C1  nominal snapshot          → mission.nominal_gpu
C2  GPU unavailable snapshot → mission.gpu_lost
C3  constrained snapshot     → mission.low_energy
C4  nominal snapshot          → mission.nominal_gpu   (analysis paused)
C5  GPU unavailable snapshot → mission.gpu_lost      (analysis paused)
C6  constrained snapshot     → mission.low_energy
C7  constrained snapshot     → mission.low_energy
C8  nominal snapshot          → mission.nominal_gpu
C9  GPU unavailable snapshot → mission.gpu_lost
C10 constrained snapshot     → mission.low_energy
```

Only after those resolutions does the frozen GW-025 body lifecycle run. The resulting Capability sequence remains:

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

Physical evictions remain:

```text
Cycle 4: rich_gpu generation 1
Cycle 5: balanced_cpu generation 1
```

Reactivation remains:

```text
Cycle 8: rich_gpu generation 1 → 2
Cycle 9: balanced_cpu generation 1 → 2
```

Final parent-owned Canonical Mission State remains:

```text
cycles_completed = 8
bytes_processed  = 1,064,000
```

## Negative proof

GW-026 includes explicit tests that prove:

1. `profile_id` injection into a snapshot is schema-invalid.
2. A resource vector matching no authorized profile returns `UNKNOWN` and stops before any worker exists.
3. A synthetic valid authority set with two exact matching profiles returns `AMBIGUOUS`; no ranking or tie-break is attempted.
4. Hardware-health mismatch is part of the match and yields `UNKNOWN` when no profile matches.
5. Loaded profile drift after construction is detected from the exact profile hash.
6. Parent-policy drift is detected before cycle use.
7. A tampered resolution receipt fails replay verification.

## Authority boundaries

GW-026 does **not** change any of these frozen facts:

```text
Situation/Profile resolution
    may select which exact authorized hardware profile applies.

Resolved Situation Profile
    may therefore change the hard-feasible cohort.

GW-021 Planning Bridge
    remains ranking_only and cannot change hard feasibility.

GW-022 Reuse Forecast
    remains ranking_hint.

GW-023 physical eviction
    remains worker_process_terminated_and_absent_v1.

memory_reclaimed_bytes
    remains null.

physical_memory_reclamation_verified
    remains false.
```

GW-026 also makes **no new hardware-measurement claim**. It proves deterministic authority over explicit SituationSnapshot inputs, not authenticity/freshness of the observations themselves.

## Reproducibility

Source and a separately installed wheel reproduce the same:

- profile-resolution decision fingerprints;
- profile sequence;
- hard-feasible cohorts;
- Capability selection sequence;
- physical-eviction sequence;
- generation-2 reload sequence;
- final Canonical Mission State;
- deterministic structural mission fingerprint.

Full reference JSON is intentionally not byte-identical because physical worker PIDs/nonces are run-specific.


## Chef-Planer v0.26.1 authority closure

The resolution receipt is not authoritative merely because its SHA-256 fingerprint replays. `SituationProfileResolutionDecision.validate_against()` must replay it against a resolver whose `ResolutionAuthorityContext` exactly matches the policy-bound Registry, Goal, Budget Catalog, and Application Context. Resolved receipts must select their sole match exactly; duplicate or non-canonically ordered match lists are invalid.
