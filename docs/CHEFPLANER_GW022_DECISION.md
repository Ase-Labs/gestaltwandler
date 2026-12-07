# Chef-Planer Decision – GW-022 v0.22.1

## Decision

**FROZEN.** GW-022 is accepted as the first bounded Materialization Lifecycle / logical Residency policy layered strictly above GW-021 `ranking_only` planning.

## Freeze corrections from v0.22.0

1. **Coherent mutually-exclusive reuse horizon**  
   Expected additional uses across the hard-feasible analysis cohort may not sum to more than `horizon_cycles`.

2. **Pre-use forecast validation**  
   `ReuseForecast` is reconstructed and validated at every ranking/reclamation boundary so mutable nested mappings or unvalidated `model_copy(update=...)` changes cannot bypass invariants.

3. **Explicit forecast trust**  
   v1 forecast source is frozen as `external_explicit_v1`, authority `ranking_hint`. No stronger provenance is implied.

4. **Monotone lifecycle time**  
   Residency use/reclamation may not move the mission clock backwards.

5. **Reclamation scope revalidation**  
   Reclamation independently revalidates the forecast against the exact parent GW-021 decision, Registry, Goal/application context, profile and hard-feasible cohort.

6. **Reclamation provenance**  
   Each receipt binds Policy, Forecast, Parent Decision, Registry, Residency State Before and Residency State After.

## Accepted reference policy

- `gw022.reference_residency_policy_v1`
- warm horizon = 3 cycles
- minimum idle = 3 cycles
- max forecast horizon = 8 cycles
- deterministic order = oldest last use, then Capability ID

These values are a reference policy for the exact frozen scope, not universal lifecycle constants.

## Authority boundary

GW-022 may alter only amortization of the existing GW-021 materialization ranking component. It may not:

- rescue hard-infeasible candidates;
- create a new hard rejection;
- change Safety;
- change Qualification Authority;
- rewrite CapabilityMeta;
- claim physical module unload;
- claim reclaimed bytes.

## Physical reclamation

Deferred. Logical reclamation changes only `ResidencyState`. `CompactCapabilityRegistry.materialized_ids` remains authoritative for what has actually been materialized into the Python process.

A future physical eviction/unload mechanism requires a separate architecture and hardware-evidence mission.

## Test freeze

- Source: **336/336**
- installed Wheel: **336/336**
- Source↔Wheel reference JSON: byte-identical
