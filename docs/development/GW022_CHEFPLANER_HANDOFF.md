# GW-022 Chef-Planer Handoff – Reviewed

Status: **FROZEN AS CHEF-PLANER v0.22.1**

The submitted v0.22.0 candidate has been reviewed and hardened. See `CHEFPLANER_GW022_DECISION.md` for the binding freeze decisions.

Key retained behavior:

```text
cold / one-shot                  → balanced_cpu
cold / expected reuse            → low_power.full
real materialization             → logical residency
cycle 4 / zero reuse             → logical reclamation
physical Compact Registry        → still materialized
```

Freeze additions:

- explicit `external_explicit_v1` forecast source, `ranking_hint` only;
- mutually-exclusive cohort reuse sum cannot exceed horizon;
- forecast revalidation at every use boundary;
- monotone Residency clock;
- reclamation revalidates exact parent/scope/Registry;
- receipts bind Policy + Forecast + Parent + Registry + State Before/After.

Tests: **336/336 Source**, **336/336 installed Wheel**.
