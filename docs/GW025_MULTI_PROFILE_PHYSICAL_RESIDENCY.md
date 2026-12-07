# GW-025 – Multi-Profile Planning Scope / Situation-Aware Physical Residency

Status: **FROZEN – CHEF-PLANER v0.25.1**

GW-025 couples the physical software-body lifecycle from GW-024 back to changing deployment situations. It does not broaden hard-budget, Safety, Qualification, or RAM authority.

## Exact multi-profile scope

The GW-021 application scope is deliberately extended from only `mission.gpu_lost` to exactly three existing mission profiles:

- `mission.nominal_gpu`
- `mission.gpu_lost`
- `mission.low_energy`

Authorization is not based on profile id alone. Each profile is bound to the canonical SHA-256 of its complete `EdgeHardwareProfile`. A caller cannot keep an authorized id while altering RAM, storage, CPU, energy, GPU, network, or offline fields.

GW-020 evidence still crosses into the long-lived runtime only through `fresh_process_to_long_lived_ranking_hint_v1` and remains `ranking_only`.

## Reference mission

The ten cycle reference proves:

```text
C1 nominal_gpu    -> rich_gpu gen1        -> state 1
C2 gpu_lost       -> balanced_cpu gen1    -> state 2
C3 low_energy     -> low_power.full gen1  -> state 3
C4 nominal pause  -> rich_gpu physically evicted (checkpoint state 3)
C5 gpu_lost pause -> balanced_cpu physically evicted (checkpoint state 3)
C6 low_energy     -> low_power.full       -> state 4
C7 low_energy     -> low_power.full       -> state 5
C8 nominal_gpu    -> rich_gpu gen2        -> restore 3 -> import canonical 5 -> state 6
C9 gpu_lost       -> balanced_cpu gen2    -> restore 3 -> import canonical 6 -> state 7
C10 low_energy    -> low_power.full       -> state 8
```

Situation changes therefore alter the hard-feasible cohort before ranking:

```text
nominal_gpu:  rich_gpu + balanced_cpu + low_power.full
gpu_lost:     balanced_cpu + low_power.full
low_energy:   low_power.full only
```

Every cycle performs a fresh re-resolve against the exact current profile.

## Physical-body semantics

GW-025 reuses GW-023's narrow physical definition: an evicted execution body is a dedicated worker process that has terminated and is absent. GW-025 adds no numerical RAM-reclamation claim.

The main process still does not import `gestaltwandler.mission_implementations`; the underlying Compact Registry remains executable-code-unmaterialized. Physical execution bodies live in workers only.

## State authority

The GW-024 parent-owned Canonical Mission State remains authoritative. When a profile-specific organ returns, GW-023 first restores its exact eviction checkpoint. GW-024/GW-025 then prove that the parent canonical state is equal or newer before importing it.

Reference reactivations:

- `rich_gpu`: checkpoint 3, canonical 5 -> `canonical_newer`
- `balanced_cpu`: checkpoint 3, canonical 6 -> `canonical_newer`

No profile change may roll mission state backwards.

## Boundaries

- planning remains `ranking_only`;
- reuse forecast remains `ranking_hint`;
- exact profile binding does not change hard feasibility rules;
- no Safety or Qualification authority change;
- no numeric reclaimed-RAM claim;
- no security-sandbox claim;
- no durable parent-process crash-recovery claim.
