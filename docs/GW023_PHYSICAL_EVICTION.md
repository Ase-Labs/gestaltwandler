# GW-023 – Physical Eviction / Reclamation Architecture

## Purpose

GW-022 can decide that a Capability is logically no longer worth retaining, but deliberately cannot unload Python code or claim RAM reclamation. GW-023 introduces an execution boundary whose lifecycle is actually controllable: one isolated Python worker process per materially active Capability.

## Runtime boundary

`ProcessIsolatedCompactRegistry` preserves the existing Registry/CapabilityPackage contracts while changing where executable implementation code lives.

- `meta_for`, `providers_for` and `all` remain metadata-only.
- the underlying `CompactCapabilityRegistry` never materializes implementation code in the main process;
- a `CapabilityPackage` uses an isolated execution proxy;
- first execute/state access starts a worker;
- worker bootstrap validates full CapabilityMeta plus exact code SHA-256;
- active workers are the physical-body materialization state exposed to existing planning/lifecycle logic.

This deliberately avoids treating `sys.modules` deletion as a reliable unload mechanism.

## Worker protocol

The worker receives validated CapabilityMeta from the parent over a private stdin/stdout JSON-lines protocol. It revalidates Meta SHA-256, imports only the trusted local `gestaltwandler.*` implementation reference, computes the callable source hash and refuses to run if the code identity differs.

Supported operations:

- execute;
- export canonical-state payload;
- import canonical-state payload;
- ping;
- graceful shutdown.

Binary payloads are transported through an explicit tagged base64 codec. Every reply binds request ID, PID, worker nonce, generation and exact Capability artifact identity.

## Controlled physical eviction

Physical eviction is allowed only after a replay-valid GW-022 `ReclamationReceipt` proves that logical reclamation has already happened. GW-023 additionally verifies that:

- receipt Capability and Registry match;
- the current logical ResidencyState still equals the receipt's post-state;
- the Capability is not logically resident;
- an active worker actually exists.

For a stateful Capability, canonical state is exported and validated against its frozen MetaLayer schema before shutdown. The resulting checkpoint binds:

- Capability ID/version/code SHA/full Meta SHA;
- state type and payload;
- canonical state digest;
- source worker generation and nonce;
- checkpoint fingerprint.

The worker is then shut down. The `PhysicalEvictionReceipt` records whether a graceful acknowledgement was received, whether forced termination was needed, exit code and final liveness.

## Reload

Reload requires a prior physical-eviction receipt. Stateful Capabilities require an exact checkpoint. Before import, checkpoint fingerprint, artifact identity, state type, state schema and canonical digest are revalidated.

A new worker generation must have a distinct process identity. The reference then executes the Capability again and proves state continuity:

```text
first worker: cycles_completed = 1
physical eviction
new worker: checkpoint restored
second execution: cycles_completed = 2
```

## Evidence boundary

Process termination proves that the isolated execution body no longer exists. It does not by itself prove a precise amount of reclaimed physical memory. Shared pages, allocator behavior, page cache and OS accounting make `old Working Set = reclaimed bytes` an invalid equation.

Therefore GW-023 records:

```text
execution_body_evicted = true
process_terminated = true
memory_reclaimed_bytes = null
physical_memory_reclamation_verified = false
```

The supplied Windows hardware gate records five real pre-eviction worker Working Sets, proves process absence after eviction, measures reload Working Set and reload wall time, and returns the raw evidence for a later freeze review. Exact reclaimed-byte authority remains explicitly deferred.

## Non-goals

GW-023 is not an OS security sandbox. Worker and parent run under the same user account. Checkpoints live in parent memory and are not crash-durable. The reference capabilities do not spawn descendant processes; descendant-process reclamation is not claimed.
