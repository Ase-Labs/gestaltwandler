# Chef-Planer Decision – GW-009 v0.9.1

**Status:** FREIGEGEBEN / STAMMVERSION

GW-009 Capability Genesis is accepted with a freeze hardening patch.

## Frozen guarantees

1. Genesis accepts only `no_provider → capability_missing → genesis_eligible=true`.
2. Gap, Goal, Situation, Registry and Requirement Knowledge freshness are verified before materialization.
3. Genesis Specification and Work Order fingerprints are revalidated at qualification.
4. Exact source and manifest bytes are bound from materialization through qualification and assimilation.
5. Qualification Evidence v2 binds the candidate, exact suite and exact qualification policy.
6. Offline/CPU-only verification is explicitly scoped to `pure_python_closed_world_v1`; it is not an OS-level sandbox claim.
7. Assimilation is staged and transactional with respect to the authoritative Registry.
8. Reuse-before-Generate race gate is rechecked immediately before commit.
9. Frozen CapabilityMeta is not silently extended with qualification authority.

## Test evidence

`113/113 passed`

## Next architecture decision

Define how Qualification Evidence becomes resolver-authoritative MetaLayer data, including evidence provenance, policy/suite identity, reproducibility, trust level, validity/expiry and revocation.
