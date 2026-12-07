# GW-009 – Chef-Planer Handoff

## Status

**SUPERSEDED BY CHEF-PLANER FREEZE v0.9.1**

## Delivered

- hard `genesis_eligible` entry gate,
- Gap fingerprint verification,
- Goal/Situation/Registry/Requirement-Knowledge freshness verification,
- deterministic Genesis Specification,
- deterministic Genesis Work Order,
- backend protocol plus real terrain reference backend,
- generated source and generated Capability Meta manifest,
- process-isolated qualification,
- measured quality gate,
- offline/CPU-only probes,
- code↔Meta binding,
- Reuse-before-Generate race gate,
- assimilation receipt,
- persistent generated manifest,
- Registry update,
- post-assimilation GW-008 re-analysis.

## Real identifiers

Source Gap:

`5b19b2b1722e79f7033806d72e2ede660d42be3f17c410bf55fb406663fa772a`

Genesis Specification:

`083a03c228474137d588ccbc671f371f8ef2ba57d99eb6e2e04e38804bc52733`

Generated Capability:

`genesis.terrain_classification.5b19b2b1722e`

Qualification Evidence:

`fe45aca66de3e1c4d9dd4eab14460fa81f46493dbeb9c35aca953e2c36f65039`

Assimilation Receipt:

`d35472108c0aa4c7449698e3bdd838b4ca26fe50455343a55b9db91a89b8cae6`

Registry before:

`22ed04ae3478c533ad871c62cd67f4dd76c39d97112d2bde009b2b036a36ea78`

Registry after:

`f59475447088332426895e9be1b59ad0981058a42081d1acb7f121416e2c13d6`

## Test state

```text
95 frozen GW-008 Chef-Planer v0.8.1 tests
18 GW-009 tests
───────────────────────────────────────
113 passed
```

## Architecture decision intentionally NOT taken

The generated candidate has external Genesis Qualification Evidence for `cpu_only`, `offline` and measured quality. The frozen `CapabilityMeta` does not yet have the complete eligibility fields required by GW-008 to treat that evidence as runtime-authoritative.

GW-009 therefore closes `no_provider`, but the same hard-constrained Goal becomes `constraints_unverified` in the frozen GW-008 detector.

Do **not** silently solve this by adding fields to `CapabilityMeta` inside GW-009. The Chef-Planer should decide whether the next freeze introduces a `qualification`/evidence contract, and how resolver trust, provenance, expiry and reproducibility are represented.



## Chef-Planer v0.9.1 outcome

The handoff question remains intentionally open, but GW-009 itself is frozen. Qualification evidence is now stronger and reproducible (suite/policy/profile hashes), while still external to resolver-authoritative CapabilityMeta.
