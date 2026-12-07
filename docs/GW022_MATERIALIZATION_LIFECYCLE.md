# GW-022 – Materialization Lifecycle / Residency Policy v0.22.1

Status: **FROZEN – CHEF-PLANER**

## Purpose

GW-021 proved that current executable-body materialization can influence `ranking_only` planning. GW-022 adds a bounded temporal question: if a cold Capability is explicitly expected to be reused, how much of the already-frozen GW-021 materialization ranking penalty should be attributed to the current choice?

## Amortization

For a physically cold hard-feasible candidate:

```text
amortization denominator = 1 current use + expected additional uses
amortized materialization penalty = GW-021 materialization penalty / denominator
```

All non-materialization GW-021 penalties remain unchanged. Physically materialized code retains zero materialization penalty exactly as in GW-021.

GW-022 may not modify the hard-feasible candidate cohort.

## Reuse forecast contract

The v1 forecast is explicitly external:

```text
forecast_source = external_explicit_v1
authority       = ranking_hint
```

It is not inferred truth. It is a replayable planning input.

For the mutually exclusive analysis slot, every hard-feasible candidate must be present and:

```text
sum(expected_additional_uses) <= horizon_cycles
```

The forecast, including its mutable mapping payload, is fully revalidated at every use boundary.

## Residency clock

A Capability becomes logically resident only after real Compact-Registry materialization. Merely selecting it does not create residency.

Lifecycle time is monotone: observed use and reclamation events may not move to an earlier cycle than already recorded.

The reference policy keeps a used Capability warm for at least three cycles. Logical reclamation requires:

- zero expected additional uses;
- warm horizon elapsed;
- minimum idle threshold elapsed;
- Capability not protected as current/required body;
- exact forecast revalidation against parent GW-021 decision and actual Registry.

## Reclamation evidence

Every actual logical reclamation receipt binds the exact:

```text
Residency Policy
Reuse Forecast
GW-021 Parent Decision
Compact Registry identity
Residency State before
Residency State after
```

The receipt fingerprint is replayable from the serialized receipt.

## Physical-memory boundary

`CompactCapabilityRegistry` v1 has no verified physical unload/reclamation primitive. Therefore:

```text
logical_reclamation_performed = true
physical_unload_performed     = false
memory_reclaimed_bytes        = null
```

The Capability remains in `registry.materialized_ids`.

A future physical-unload mission must separately prove code/module/object reclamation and measured memory effect before eviction can become a resource claim.
