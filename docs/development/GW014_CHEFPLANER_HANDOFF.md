# GW-014 – Chef-Planer Handoff Result

Status: **REVIEWED AND FROZEN AS GW-014 CHEF-PLANER v0.14.1**

Parent: **GW-013 Chef-Planer v0.13.1**

The v0.14.0 candidate was accepted after a freeze patch. See `CHEFPLANER_GW014_DECISION.md` for the authoritative decision.

Key freeze changes:

1. Edge budgets now apply to the complete `source >> analysis >> sink` Gestalt.
2. `expected_quality_estimate` is ranking-only and cannot satisfy hard Goal quality.
3. hard Goal quality is a runtime postcondition in the reference mission.
4. Goal `offline=true` cannot be weakened by a permissive hardware profile.
5. the Edge resolver refuses unrelated Goal outcomes.

Frozen test target: **192/192**.
