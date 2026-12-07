# GW-010 – Experience Adaptation v0.10.1

Status: **FROZEN – CHEF-PLANER APPROVED**

Parent: **GW-009 Chef-Planer v0.9.1**

## Mission

GW-010 adds the first bounded experience loop without changing the frozen Capability Contract or the GW-009 qualification-authority boundary.

```text
real Gestalt execution
        ↓
Stage observations
        ↓
Experience Record + explicit Experience Scope
        ↓
append-only Experience Store
        ↓
Scoped Observed Capability Profile
        ↓
Scoped Meta Calibration sidecar
        ↓
existing cost dimension is re-evaluated
        ↓
new candidate ranking
```

## Experience Scope

GW-010.1 forbids silent generalization of data-dependent experience. Every record is bound to a canonical scope:

```text
workload_class
environment_class (optional)
```

The packaged demonstrator uses:

```text
workload_class    = demo.text.sample.v1
environment_class = local.python.v1
```

Profiles from different scopes are never merged. Calibration for one scope cannot be applied to another.

## Separate artifacts

### Experience Store
Historical fingerprinted evidence. It is not the Gestalt cache.

### Observed Profiles
Aggregate measured duration, actual input/output ratios and externally assessed quality for an exact Capability artifact **and exact Experience Scope**.

### Meta Calibration
Sidecar bound to `capability_id`, version, `code_sha256`, full `meta_sha256` and Experience Scope. Capability YAML remains immutable.

GW-010 calibrates only the existing `storage_factor` optimizer dimension. Runtime duration remains evidence and does not replace declared `cpu_cost`. Observed quality remains evidence and does not become resolver, Safety or qualification authority.

### Gestalt Cache
Disposable, non-authoritative hint cache. Goal, Situation, Registry, decision policy and Experience Scope are bound in the cache key. The deterministic ranking is recomputed before a cache entry is trusted; stale, malformed or tampered cache content cannot change `G*`.

## Real demonstrator

Same input payload: **133,000 bytes**.

```text
compress.fast   → 5514 bytes  → storage_factor ≈ 0.041458646617
compress.strong → 3374 bytes  → storage_factor ≈ 0.025368421053
```

Both are lossless for the demonstrator. Under Situation B, frozen declarations select `compress.strong`; scoped observed calibration selects `compress.fast` because the measured storage difference is much smaller than the early declarations implied.

This is a real decision change derived from execution history, but only within the declared Experience Scope.

## Evidence versus decision fingerprint

Real durations are run-dependent. GW-010 therefore separates:

- full calibration evidence fingerprint,
- decision calibration fingerprint.

Timing-only evidence may change the full evidence fingerprint without changing the deterministic decision fingerprint.

## Frozen architecture protections

- Experience never mutates CapabilityMeta.
- Calibration is ignored after code, MetaLayer or Experience-Scope drift.
- Quality evidence does not become resolver authority.
- GW-009 `constraints_unverified` remains unchanged.
- `cpu_cost` is not replaced by wall-clock time.
- Experience Store and Gestalt Cache remain separate.
- Gestalt Cache cannot override deterministic ranking.
- Safety, hard constraints and Genesis admission are unchanged.

## Test evidence

```text
113 GW-009 lineage tests
 15 GW-010 tests
────────────────────
128 passed
```

The same 128 tests pass against the separately installed v0.10.1 wheel.
