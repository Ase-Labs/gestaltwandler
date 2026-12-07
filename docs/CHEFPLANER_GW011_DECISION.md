# Chef-Planer Decision – GW-011 v0.11.1

## Decision

**GW-011 Qualification Authority / Evidence Trust is released and frozen as v0.11.1.**

The submitted v0.11.0 passed 144/144 tests but had two authority-boundary defects:

1. resolver time was caller-controlled via `as_of`, allowing expiry to be bypassed by supplying an old timestamp;
2. a `QualificationRunObservation` was self-hashed but externally constructible, so a new date could be asserted without making the Issuer causally perform the requalification itself.

## Freeze patch

v0.11.1 introduces:

- `SystemAuthorityClock` and `FixedAuthorityClock`;
- non-temporal `QualificationEvaluationContext`;
- issuer-controlled requalification and issuance timestamps;
- exact trusted evidence tuple binding instead of independent allow-lists;
- `QualificationScope(workload_class, environment_class)`;
- grant schema v2 and policy schema v2;
- semantic checks that the Assimilation Receipt closed the original no-provider gap and ended specifically at `constraints_unverified`.

## Authority boundaries

GW-011 may resolve **only** qualification gaps. It may not override:

- `no_provider`;
- `contract_incompatible`;
- Safety;
- Genesis eligibility;
- CapabilityMeta;
- GW-010 Experience authority boundaries.

Qualification quality is authoritative only inside the exact trusted suite/profile/scope contract. It is not generalized to arbitrary real-world distributions.

## Security boundary

The authority policy, grant store and revocation registry remain explicitly trusted local roots. This release does **not** claim resistance to a hostile host that can rewrite both executable code and trust-root files. Signed grants, TPM/TEE, remote attestation or multi-party authority require a separate security mission.

## Evidence

- Source tests: `148/148 passed`
- Installed wheel tests: `148/148 passed`
- Source reference decision fingerprint: `296fae760daf70b4e63ace92fe194599e2b7c62cfb3e10efd7e6c1de3748024c`
- Wheel reference decision fingerprint: identical

## Roadmap decision

The original roadmap can resume after this hardening step. Recommended next mission: **GW-012 – Compact DNA / Meta Compiler**, preserving GW-011 authority as a separate trust layer.
