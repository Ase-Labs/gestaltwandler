# GW-011 – Qualification Authority / Evidence Trust

## Mission

Make bounded GW-009 Qualification Evidence resolver-authoritative without
turning empirical Experience, arbitrary metadata, or self-asserted claims into
hard-constraint truth.

## Why a separate authority layer

GW-008 was correctly frozen with `constraints_unverified` because CapabilityMeta
could not prove `offline`, `cpu_only`, or `quality_min`. GW-009 created evidence,
but deliberately did not grant it resolver authority. GW-010 preserved that
boundary.

GW-011 adds a separate authority overlay instead of retroactively changing the
meaning of old CapabilityMeta or old Gap proofs.

```text
CapabilityMeta
     │
     ├── semantic/typed contract
     │
Qualification Evidence v2
     │
     ├── exact suite/policy/profile/artifacts
     │
Fresh Run Observation
     │
Authority Policy + Grant Store + Revocations
     │
     ▼
QualificationAuthorityResolver
     │
     ▼
resolver-authoritative eligibility
```

## Authority inputs

### QualificationAuthorityPolicy

Freezes:

- trusted authority ID and trust level,
- accepted Evidence schema,
- trusted qualification suite SHA-256,
- trusted qualification policy SHA-256,
- trusted execution profiles,
- claims the authority may make,
- minimum sample count,
- process-isolation/output-contract requirements,
- maximum grant lifetime,
- maximum age of the fresh qualification observation,
- mandatory re-qualification after expiry.

### QualificationRunObservation

Evidence v2 can intentionally reproduce exactly. Freshness is therefore a
separate fact. The authority re-runs the frozen `GenesisQualifier` and records:

- `run_id`,
- `performed_at`,
- exact capability code + MetaLayer identity,
- Evidence v2 fingerprint,
- exact suite/policy/profile,
- observation fingerprint.

### QualificationAuthorityGrant

A grant binds the exact trusted evidence/observation to the exact capability
artifact and gives it `resolver_authoritative` status for a bounded time window.

### QualificationRevocationRegistry

Revocation wins over every other condition. A grant can be revoked by exact
grant fingerprint or revocation ID.

## Resolver rules

GW-011 may promote only a frozen GW-008 `constraints_unverified` gap.
It cannot turn these into SATISFIED:

```text
no_provider
contract_incompatible
```

For a qualification gap, all of the following must hold:

1. Grant fingerprint is internally valid.
2. Grant authority and policy hash match the trusted current policy.
3. Grant is `resolver_authoritative`.
4. Capability ID/version/code SHA/full Meta SHA match exactly.
5. Qualification suite/policy remain trusted.
6. Current execution profile equals the qualified profile.
7. Grant is inside `[not_before, not_after)`.
8. Grant is not revoked.
9. Requested claim is allowed by authority policy.
10. Offline/CPU-only evidence is true when required.
11. Measured quality meets the requested minimum.
12. Output-contract proof and minimum sample count are intact.

If any gate fails, the base gap remains unresolved.

## Determinism

Time is not read from a hidden wall clock. `as_of` is an explicit
`QualificationEvaluationContext` input and participates in the GW-011 analysis
fingerprint. The execution profile is also explicit.

Thus identical:

```text
Goal
Situation
Registry
Requirement Knowledge
Authority Policy
Authority Grant Store
Revocations
Evaluation Context
```

produce the same authority result.

## Trust boundary

The current reference implementation is a **local configured trust root**.
Policy/store/revocation files are explicit trusted inputs and are fingerprinted
into the decision. GW-011 does not claim a public-key PKI, remote attestation,
TPM-backed identity, OS sandbox, or resistance to an attacker who can replace
all trusted local configuration and code. Adding cryptographic authority
signatures is a separate future security architecture decision.

## Separation from Experience

GW-010 remains unchanged:

```text
Experience
→ storage_factor cost calibration only
```

GW-011 qualification authority does not consume Experience Store quality,
runtime duration, or cache data. A cache remains non-authoritative.

## Re-Qualification semantics

At expiry:

```text
valid grant
   ↓
not_after reached
   ↓
BLOCK
   ↓
requalification_required=true
```

A new grant requires a fresh qualification observation. The authority policy
limits how old that observation may be at issuance. Merely changing grant dates
around an old observation is rejected.

## Real result

Reference authority resolution fingerprint:

```text
ea50e65148cc67098df475128f9da93229c059f2d7c70604805fa5432b0285fc
```

Result:

```text
terrain_classification
→ genesis.terrain_classification.5b19b2b1722e
→ SATISFIED
```

The frozen GW-008 analysis in the same current Registry remains a
`constraints_unverified` proof when run without GW-011 authority.
