# Chef-Planer Decision – GW-025 v0.25.1

Status: **FROZEN**  
Parent: **GW-024 Chef-Planer v0.24.1**

## Decision

GW-025 is accepted as the first exact multi-profile Planning/Physical-Residency scope. The authorized situations remain exactly `mission.nominal_gpu`, `mission.gpu_lost`, and `mission.low_energy`, each bound by the canonical SHA-256 of its full hardware/resource profile.

## Freeze hardening

1. The declared `parent_gw024_policy_fingerprint` is verified against the actual frozen GW-024 mission policy.
2. The expanded planning, residency and physical-eviction contracts form one exact child chain and are revalidated before cycle use, ranking and reclamation.
3. Authorized profile order/hash bindings must match the expanded GW-021 application scope exactly.
4. Authority is split explicitly: changing Situation/Profile may change the hard-feasible cohort; the GW-021 `ranking_only` bridge may not create, remove, rescue or reject hard-feasible candidates.

## Frozen runtime proof

`nominal_gpu → gpu_lost → low_energy` changes the hard-feasible cohort before ranking. Warm workers may survive profile changes, later be physically evicted under the frozen GW-023 definition, and return only through authorized generation reload plus GW-024 canonical-state freshness checks.

No numerical RAM-reclamation, Capability-RAM ownership, new Safety authority, new Qualification authority or security-sandbox claim is added.

Final test gate: **399/399 Source** and **399/399 separately installed Wheel**.
