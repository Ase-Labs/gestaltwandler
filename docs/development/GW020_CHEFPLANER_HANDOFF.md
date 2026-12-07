# GW-020 – Chef-Planer Handoff

Status: **FROZEN AS GW-020 CHEF-PLANER v0.20.2**

Parent: **GW-019 Chef-Planer v0.19.2**

## Mission result

GW-020 introduces fresh-process isolation evidence for individual Capability execution and State Migration. It separates artifact materialization from execution and reports incremental process-memory envelopes relative to a baseline taken inside the same fresh process.

This is **not memory ownership**. `incremental_peak_rss_bytes` / Windows Working-Set deltas are bounded process-envelope observations, not allocator attribution and not `ram_peak_mb` authority.

Each run binds exact Capability ID/version/code SHA/full Meta SHA. State transitions additionally bind source, target, canonical state types and the exact State Transformer artifact when one is executed.

## Local reference proof

The source environment successfully produced three fresh-process runs for four representative mission-analysis Capabilities and three representative transitions, including one real v1→v2 State Transformer path. The integrity validator passed.

## Required hardware gate

The final GW-020 freeze requires five fresh-process runs per structure on the exact Windows workstation already frozen by GW-019. The shipped PowerShell gate verifies the current hardware identity against the frozen GW-019 identity before collecting evidence and requires non-null Win32 Working-Set samples.

The returned evidence remains observational/non-authoritative. It may not replace RAM budgets, CPU units, transition-cost units, Safety or Qualification Authority.

## Chef-Planer v0.20.1 pre-hardware hardening

Before the Windows gate, the evidence contract was tightened without adding runtime authority:

1. `profiles.minimum_distinct_runs` must equal the exact number of requested Fresh-Process runs. The final Windows gate therefore carries 5/5 as its own profile contract.
2. Validation independently rebuilds all Capability and Transition profiles from the raw runs. A modified aggregate/p95 cannot be accepted merely by recomputing outer self-hashes.
3. Every worker process carries a process-instance nonce. The final Windows gate requires every measured operation to originate from a distinct worker instance.
4. Windows Working-Set measurements remain fail-closed and run/return staging is cleared before each gate.

The evidence remains `observational_non_authoritative` and cannot replace RAM budgets, CPU units, Transition Cost units, Safety, or Qualification Authority.


## Final Chef-Planer freeze v0.20.2

The real Windows gate succeeded on the exact frozen GW-019 hardware identity. Five distinct fresh-process runs were collected for each of four Capability structures and three Transition structures. All 35 worker-instance proofs are unique; Win32 Working-Set samples are non-null; aggregate profiles reproduce exactly from raw runs.

Hardware identity: `3af60baabe8c3237bef351a29ec5e127dddae9f354372fb3f01ab2ccd08b5a88`  
Scope: `99f65ba4013248e9eb7dd1a3df0ffd4ab3c6246212fa67ee730df66364db9bf6`  
Structural Evidence: `639e398ba2f30fc24f37529036e3fdc461b1a1fb2768a1729ee93307e8f2eaeb`  
Concrete Evidence: `b2cee3c21909d0cf34b3ebfa72e380590cd17d63946d9457a4caf1cb9e0ef6aa`

Authority remains observational/non-authoritative.
