# Chef-Planer Decision – GW-026 v0.26.1

## Decision

**FROZEN.** GW-026 is accepted as the authority layer that maps an explicit SituationSnapshot to exactly one already-authorized GW-025 profile.

## Candidate behavior retained

- no `profile_id` in the mission snapshot;
- exact resource projection + hardware-health matching;
- zero matches → UNKNOWN → fail closed;
- one match → resolved profile;
- multiple matches → AMBIGUOUS → fail closed;
- no nearest profile, interpolation, tie-break ranking, profile synthesis, or Genesis;
- GW-025 physical-residency mission semantics remain unchanged.

## Chef-Planer freeze corrections

### 1. Receipt semantic closure

A resolved receipt must bind exactly one match and the selected `(profile_id, profile_sha256)` must equal that sole match. Duplicate matches and non-canonical match order are invalid.

### 2. Integrity is not authority

A recomputable SHA-256 fingerprint proves deterministic integrity only. Imported or stored receipts must call `validate_against(resolver)` before handoff to GW-025.

### 3. Resolver authority context

The resolver is explicitly bound to:

- Compact Registry SHA-256;
- Goal SHA-256;
- Budget Catalog fingerprint;
- GW-025 Application Context fingerprint.

The policy fields are therefore no longer decorative outside the integrated demo runtime. Any mismatch fails closed during resolver construction/resolution/replay.

### 4. Snapshot trust remains outside GW-026

`snapshot_source = external_explicit_observation_v1` remains non-attested. GW-026 proves deterministic interpretation of supplied observations, not their freshness, authenticity, or sensor/OS origin.

## Authority boundaries

- Situation profile resolution: `authorized_profile_resolution_only`
- Situation may change hard-feasible cohort: yes
- GW-021 planning bridge may change hard feasibility: no
- Planning authority: `ranking_only`
- Forecast authority: `ranking_hint`
- Hardware measurement authority: none added
- Physical memory reclamation verified: false
- Safety changed: false
- Qualification Authority changed: false

## Test freeze

`427/427` Source and `427/427` separately installed Wheel tests passed.
