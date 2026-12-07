# GW-017 – Chef-Planer Handoff

Status: **SUPERSEDED BY CHEF-PLANER FREEZE v0.17.1**

Parent: **GW-016 Chef-Planer v0.16.1**

## Implemented

- real whole-process RSS sampling for each mission cycle,
- real process CPU-time measurement,
- real monotonic wall-time measurement,
- exact-artifact-bound stage evidence,
- real StateMigrationManager transition evidence,
- canonical-state payload byte sizes,
- deterministic measurement-profile fingerprint,
- deterministic structural fingerprint excluding run-specific timing/RSS values,
- non-authoritative full evidence fingerprint,
- Compact-DNA-only evidence run,
- unchanged GW-016 decision fingerprint.

## Frozen boundaries preserved

- no measured value overwrites CapabilityMeta,
- no runtime evidence satisfies a hard Goal constraint,
- no evidence changes Safety or Qualification Authority,
- no conversion from process CPU ns to `cpu_units`,
- no conversion from measured transition time to abstract transition-cost units,
- no physical energy, GPU, VRAM, or certified hardware measurement claim.

## Important interpretation

The RAM metric is **whole Python process RSS**, not isolated memory owned by the selected Capability. It is therefore valid evidence about the executing process under this measurement profile, but not yet a replacement for the GW-014 planned per-stage RAM budget.

Likewise the measured migration interval covers the actual `StateMigrationManager.migrate()` call, including export/import and any deferred materialization triggered inside that call. It does not claim to cover full OS-level unload/startup, hardware transfer, or Joule cost.

## Chef-Planer decision requested

The next architecture decision should determine whether GW-018 should:

1. define a trusted Resource Evidence → Planning Calibration contract for dimensions that are semantically comparable, or
2. first broaden measurement scope with external/OS hardware observers (Windows counters, GPU/VRAM, energy where available).

Recommendation: freeze GW-017 as observation-only first. Keep hardware-specific authority separate from this generic evidence layer.


## Chef-Planer v0.17.1 additions

- A fallback stage now records every actually attempted Capability artifact inside its measured stage interval.
- A state migration that executes a transformer now records transformer ID/version/code SHA/full Meta SHA.
- The evidence layer remains observation-only and does not acquire planning authority.
