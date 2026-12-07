# GW-015 – Mission Adaptive Runtime v0.15.1

## Mission

Convert the GW-014 two-start Edge demonstrator into one running mission where resource, hardware, energy, communication and observation changes can alter the software Gestalt at cycle boundaries.

## Frozen mechanism order

```text
Mission Snapshot
      ↓
Re-Resolve from Compact DNA metadata
      ↓
Whole-Gestalt hard budget evaluation
      ↓
regular G* exists?
  ├─ yes → compose G*
  └─ no  → inspect current Gestalt budget violations
             + current MetaLayer resource_relief
             ↓
          derive exactly one legal GW-006 resource_limit request
             ↓
          exactly one declared degradation step
      ↓
analysis changed?
  ├─ yes → GW-005 canonical state migration
  └─ no  → retain current stateful implementation
      ↓
execute selected Gestalt
      ↓
GW-014 runtime Goal-quality postcondition
```

The mission reference describes situation and observation only. It may not prescribe a degradation action.

## Degradation entry

Every regular mission analysis is a FULL entry into a validated MetaLayer ladder terminating in SAFE_STATE. This makes the system resilient to abrupt resource collapse from the currently running regular form while preserving the one-step-per-cycle GW-006 rule.

If more than one declared relief resource is simultaneously applicable, v0.15.1 fails closed instead of inventing an arbitration policy.

## Compact DNA deployment

`MissionAdaptiveRuntime(..., compact_artifact=...)` and CLI `--artifact` load precompiled `.gwdna` directly. Capability YAML is therefore a compile-time source of truth, not a runtime deployment dependency.

## Reference transitions

```text
rich_gpu
→ balanced_cpu
→ low_power.full
→ low_power.full
→ low_power.full
→ low_power.degraded
→ low_power.fallback
→ low_power.minimal
→ safe_state
```

An additional abrupt-collapse proof demonstrates:

```text
rich_gpu
→ [no regular G* under sudden critical envelope]
→ low_power.degraded
```

without first executing `low_power.full`.

## State

All analysis tiers use canonical state `edge.mission.analysis_state.v1`. The target imports the old state before its first execution. The reference sequence proves continuity through all regular morphs and degradation transitions.

## Non-claims

GW-015 does not add upward recovery/hysteresis, mid-stage switching, physical hardware enforcement, accumulated battery telemetry, automatic multi-resource relief arbitration, or certified safety.
