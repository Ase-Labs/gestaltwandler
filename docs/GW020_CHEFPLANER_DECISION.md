# GW-020 – Chef-Planer Freeze Decision v0.20.2

Status: **FROZEN**  
Parent: **GW-019 Chef-Planer v0.19.2**

## Decision

The Windows Capability-Isolation hardware gate is accepted and frozen into the project lineage.

The evidence is bound to hardware identity `3af60baabe8c3237bef351a29ec5e127dddae9f354372fb3f01ab2ccd08b5a88` and to the frozen GW-019 hardware evidence fingerprint `367d6cac02b5d23c41f7add82e0ab9f39c23ad8b4fcb18dd3475251659c629a6`.

The final gate proves:

- 4 exact Capability profiles × 5 fresh-process runs = 20 Capability runs
- 3 exact Transition profiles × 5 fresh-process runs = 15 Transition runs
- 35/35 unique worker-instance nonces
- non-null Win32 Working-Set observations for materialization and execution/transition envelopes
- exact Capability/Transformer ID, version, code SHA-256 and full Meta SHA-256 binding
- profile re-aggregation from raw runs reproduces the stored profiles
- `nearest_rank_v1` percentile semantics
- `minimum_distinct_runs = 5`
- evidence remains `observational_non_authoritative`

## Frozen identities

Measurement Profile: `a10be11111ffb5b3d99cbae6942a38b571f81ffe8621484c7d9255ec40929c23`  
Scope: `99f65ba4013248e9eb7dd1a3df0ffd4ab3c6246212fa67ee730df66364db9bf6`  
Structural Evidence: `639e398ba2f30fc24f37529036e3fdc461b1a1fb2768a1729ee93307e8f2eaeb`  
Concrete Evidence: `b2cee3c21909d0cf34b3ebfa72e380590cd17d63946d9457a4caf1cb9e0ef6aa`  
Raw Evidence file SHA-256: `60c565d43542dc7316729c1963849b28bfaebf727d6b832eef83d5ac089b636a`  
Validation file SHA-256: `a1be7cc96d4ab961c2ff4c56db3c7d9ef026c2a4f321024f05fd99c581d870e6`  
Original Return ZIP SHA-256: `0e9685659c2794fdfaa9cca9a9a154d5f4a8def3075efa47b6a4decb3a5b3cf1`

## Authority boundary

No measured incremental Working Set becomes RAM ownership or `ram_peak_mb`. No process CPU nanoseconds become `cpu_units`. No measured transition duration becomes transition-cost authority. Safety, hard budgets, CapabilityMeta and Qualification Authority remain unchanged.

## Test state

**288/288 passed** after adding the real hardware freeze test. Source and separately installed wheel are required to pass the same frozen lineage.
