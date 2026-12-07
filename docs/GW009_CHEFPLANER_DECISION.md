# GW-009 – Chef-Planer Decision v0.9.1

## Status

**FREIGEGEBEN – VERBINDLICHE STAMMVERSION**

Parent: `GW-008 Chef-Planer v0.8.1`

## Freeze result

GW-009 Capability Genesis is accepted with five hardening changes:

1. **Transactional assimilation** – candidate + post-analysis run in a staging Registry; the live Registry changes only after all gates pass.
2. **Materialization integrity** – exact generated source and manifest bytes are checked before qualification.
3. **Post-qualification integrity** – changing source or manifest after qualification blocks assimilation.
4. **Qualification Evidence v2** – evidence binds the exact qualification suite, qualification policy, execution profile and candidate artifacts.
5. **Honest constraint semantics** – `offline_constraint_verified` and `cpu_only_constraint_verified` are scoped to `pure_python_closed_world_v1`; this is not an OS-level network namespace or hardware sandbox claim.

## Frozen identifiers

```text
Source Gap:
5b19b2b1722e79f7033806d72e2ede660d42be3f17c410bf55fb406663fa772a

Genesis Specification:
083a03c228474137d588ccbc671f371f8ef2ba57d99eb6e2e04e38804bc52733

Genesis Work Order:
36ba13de47c1efa259482c0783bd79b6c3f1aca1c23dbf9b4c60961ebb54f67a

Qualification Evidence v2:
fe45aca66de3e1c4d9dd4eab14460fa81f46493dbeb9c35aca953e2c36f65039

Qualification Suite SHA-256:
350641605d7bb536dc55ba01c0e6173842265c830d167067938c74b91fb5fd44

Qualification Policy SHA-256:
ae6a4ad30151ca10ccf446485ae5e63c9e417e24990f263c032264063690a1c7

Assimilation Receipt:
d35472108c0aa4c7449698e3bdd838b4ca26fe50455343a55b9db91a89b8cae6

Registry before:
22ed04ae3478c533ad871c62cd67f4dd76c39d97112d2bde009b2b036a36ea78

Registry after:
f59475447088332426895e9be1b59ad0981058a42081d1acb7f121416e2c13d6
```

## Test evidence

`113/113 passed` = 95 frozen lineage tests + 18 GW-009 tests.

## Source ↔ Wheel

All four primary Genesis fingerprints are identical between source execution and separately installed wheel execution.

## Architecture boundary intentionally retained

The generated capability exists and is executable, but frozen `CapabilityMeta` still cannot treat external qualification evidence as resolver-authoritative eligibility. Post-analysis therefore remains `constraints_unverified`.

The next architecture decision must define a qualification/evidence contract with provenance, exact suite/policy identity, reproducibility, trust, validity/expiry and revocation semantics before resolver authority is granted.
