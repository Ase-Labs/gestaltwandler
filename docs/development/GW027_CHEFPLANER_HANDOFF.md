# GW-027 – Chef-Planer Handoff

Candidate reviewed: **GW-027 Chef-Planer v0.27.1**  
Parent: **GW-026 Chef-Planer v0.26.1**  
Status: **REVIEWED / FROZEN**

## Candidate result

GW-027 places a field-level observation provenance and freshness authority before the frozen GW-026 Situation→Profile resolver.

Reference evidence:

```text
10 trusted SituationSnapshot receipts
30 authorized ObservationClaims
80 field-provenance records
28 pre-use revalidations
  10 resolution
   8 planning
  10 reclamation
```

The complete downstream GW-026/GW-025 physical-residency behavior is unchanged.

## Candidate identities

- Observation Policy: `28efc440b54ea5a1dadf0adee5658f8bff18978655d27f8f68c7f1e2039d87fa`
- Observation Authority Context: `190931c6295efa90ac344b716f32c0ba6293d40dffe6f0b212bda3d890d03013`
- Observation Plan: `2f2784a914a8d5c55a1c40b994c1ee61cd47fa330f40d5259f9ab6685d0257ec`
- Structural Reference: `0c33fdc0bba02417efc321ca8513b02220594a26020a0ab2d2aac085805cd4ee`

Observer contracts:

- Connectivity: `17b7a4d7b45d9ced328894727fb1fc87fe75b7d3aaf29a81922d2db6f8947d05`
- Platform: `558c579b80771233279d185690a0aa6c7cdc13f8617798f6f02d267267bf58e0`
- Resources: `fdf4bb272142a7c0aec410cd9f99d26545691b258a01abde742caa776aac185f`

## Test state

```text
427 frozen GW-026 lineage
 24 new GW-027 tests
────────────────────────
451 / 451 Source PASSED
451 / 451 separately installed Wheel PASSED
```

Source and wheel reproduce the same:

- Observation Policy / Context / Plan identities;
- all ten trusted snapshot receipt fingerprints;
- all field-provenance structures;
- GW-026 profile-resolution sequence;
- hard-feasible cohorts;
- capability-selection sequence;
- physical-eviction sequence;
- final Canonical Mission State;
- GW-027 structural fingerprint.

Full runtime JSON is not byte-identical because downstream worker PIDs/nonces are real runtime data.

## Decisions intentionally left to Chef-Planer

### 1. Freshness window policy

Candidate v1 uses `max_age_cycles = 0` for every dynamic SituationSnapshot field. This is simple and strongest for the reference proof, but is not claimed to be universally optimal.

### 2. Single observer per field

Candidate v1 freezes no fusion rule. Exactly one observer is authorized per field. Supporting redundant observers would require explicit disagreement/consensus authority.

### 3. Source authenticity

The reference source is `external_explicit_reference_observer_v1`. Issuance-ledger replay prevents post-issuance mutation inside the authority session, but there is no cryptographic device authentication or hardware attestation.

### 4. Clock authority

Freshness is mission-cycle-relative, not wall-clock-based. A later trusted time authority could add monotonic host time, but that is outside this candidate.

### 5. Cross-process durability

The issuance ledger is runtime memory. GW-027 makes no crash-durable provenance claim. Durable signed observation logs would be a separate mission.

## Recommended review question

The central freeze question is whether `bound_input_plus_issuance_ledger_replay_v1` plus exact mission-cycle freshness is the right **first** observation-authority level, while leaving cryptographic/hardware attestation explicitly deferred.
