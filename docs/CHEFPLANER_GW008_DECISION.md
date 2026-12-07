# Chef-Planer-Entscheidung – GW-008 v0.8.1

**Status:** FREIGEGEBEN / FROZEN

GW-008 is accepted with two freeze protections before GW-009:

1. The analysis fingerprint is bound to the complete validated Goal via `goal_sha256`, not only outcome type + hard constraints. Goal parameters or preferences therefore change the proof identity.
2. Every negative requirement result has a machine-readable resolution class and Genesis gate.

```text
no_provider            → capability_missing      → genesis_eligible=true
contract_incompatible  → capability_contract_gap → genesis_eligible=false
constraints_unverified → qualification_gap       → genesis_eligible=false
```

This prevents Capability Genesis from producing duplicate code merely because metadata qualification is missing, and preserves Reuse/Adapt-before-Generate.

Frozen test state: **95/95**.

Next mission: **GW-009 – Capability Genesis**. GW-009 may accept only exact GW-008 evidence with `genesis_eligible=true`; all other resolution classes must stop or route back to planning/qualification rather than generating code.
