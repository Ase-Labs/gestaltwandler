# GW-010 – Chef-Planer Handoff

Status: **FROZEN AS CHEF-PLANER v0.10.1**

Parent: `GW-009 Chef-Planer v0.9.1`

## Frozen implementation

- additive Runtime stage observations
- append-only fingerprinted Experience Store
- observed resource profile aggregation
- observed quality storage (evidence only)
- exact code+full-MetaLayer-bound calibration sidecar
- **explicit workload/environment Experience Scope**
- minimum sample gate
- p95 observed `storage_factor` calibration
- experience-aware candidate ranking
- disposable **non-authoritative** Gestalt Cache
- cache key binding to Goal/Situation/Registry/decision policy/**Experience Scope**
- decision fingerprint separated from timing-heavy evidence fingerprint
- real six-run adaptation demonstration
- `gestaltwandler-experience` CLI

## Frozen boundaries preserved

1. External GW-009 Qualification Evidence is still not resolver-authoritative.
2. Observed GW-010 quality is also not resolver-authoritative.
3. Safety is not optimized or calibrated.
4. Capability manifests are not rewritten.
5. Declared `cpu_cost` remains declared; measured duration is evidence only.
6. No Genesis behavior changed.
7. Experience from one scope cannot calibrate another scope.
8. Gestalt Cache cannot override deterministic ranking.

## Real decision change

```text
Scope: demo.text.sample.v1 / local.python.v1

Situation B before experience:
compress.strong

Situation B after scoped experience:
compress.fast
```

## Test state

`128/128 passed` = 113 frozen GW-009 lineage tests + 15 GW-010 tests.

The same 128 tests pass against the separately installed wheel.

## Next mission

**GW-011 – Qualification Authority / Evidence Trust**

Purpose: define how bounded, reproducible Qualification Evidence can become resolver-authoritative without weakening provenance, trust, validity/expiry, revocation or policy identity.
