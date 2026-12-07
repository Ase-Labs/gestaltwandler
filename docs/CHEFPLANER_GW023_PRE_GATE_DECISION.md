# Chef-Planer Decision – GW-023 v0.23.1 Pre-Gate

Status: **SOFTWARE FROZEN FOR WINDOWS HARDWARE GATE – NOT FINAL PROJECT FREEZE**

## Accepted architecture

GW-023 introduces a process-isolated executable body after the frozen GW-022 logical Residency lifecycle. The main process keeps Compact DNA, MetaLayer, resolver/planning authority and canonical checkpoint control. Executable Capability implementation is imported only inside the dedicated worker process.

The first frozen physical-eviction definition is intentionally narrow:

`worker_process_terminated_v1`.

This proves that the old executable worker body has terminated. It does not by itself prove a numerical amount of RAM returned to the OS.

## v0.23.1 freeze hardening

1. A physical eviction accepts only a replay-valid GW-022 ReclamationReceipt whose `policy_fingerprint` equals the exact parent Residency Policy bound by the GW-023 PhysicalEvictionPolicy.
2. Reload revalidates the PhysicalEvictionReceipt and its checkpoint binding before creating a new worker.
3. The PhysicalEvictionPolicy itself is fingerprint-frozen across worker/eviction/reload boundaries.
4. A worker owns one ordered stdin/stdout RPC stream; all request/response exchanges are serialized per worker.
5. Windows Working-Set observation uses explicit 64-bit HANDLE signatures and K32GetProcessMemoryInfo with PSAPI fallback.
6. The Windows gate now has an independent raw-evidence validator. It replays the GW-022 receipt, checkpoint, PhysicalEvictionReceipt, ReloadReceipt, exact artifact identity, state continuity, worker nonces, Working Set presence, old-process absence and authority boundaries before emitting `valid=true`.

## Worker granularity

v1 remains **one worker per Capability**. This gives the clearest eviction/reload boundary. Worker pooling is not silently introduced because it would weaken per-Capability physical-eviction semantics and change the cost model.

## Checkpoint durability

The canonical checkpoint remains held by the parent process. It proves controlled worker death/reload with state continuity, not host-process crash recovery or durable persistence.

## Security and descendants

The worker is an execution-lifecycle boundary, not a security sandbox. Trusted reference Capabilities do not spawn descendant processes. Arbitrary child/grandchild process reclamation is not claimed.

## Memory authority

Before the Windows gate, the only allowed memory statement is observational:

- pre-eviction worker Working Set may be observed;
- old process absence may be verified after termination;
- new-worker Working Set and reload wall time may be observed;
- `memory_reclaimed_bytes` remains `null`;
- `physical_memory_reclamation_verified` remains `false`.

No value is promoted to Capability RAM ownership, `ram_peak_mb`, Safety, Qualification or hard-feasibility authority.

## Test gate

- Source: **357/357 passed**
- Separately installed wheel: **357/357 passed**
- Structural Source↔Wheel fingerprint: `e24f818967647fcc59c19b3d056d1c3f33136cf0f3b4d7e5b95b57ab6a7e83ef`

Final freeze requires the five-run Windows hardware Return ZIP from the exact frozen workstation.
