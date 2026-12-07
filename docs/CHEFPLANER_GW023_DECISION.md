# Chef-Planer Decision – GW-023 v0.23.2 Final Freeze

Status: **FROZEN**  
Parent: **GW-022 Chef-Planer v0.22.1**

## Decision

GW-023 is accepted with a deliberately narrow physical-reclamation claim.

The execution body of a materially active Capability may live in a dedicated Python worker process. After an exact, replay-valid GW-022 logical-reclamation receipt, stateful eviction creates a canonical checkpoint, terminates that worker, verifies process absence, and permits a later reload only into a distinct worker generation after exact artifact and checkpoint revalidation.

The final frozen physical definition is:

`worker_process_terminated_and_absent_v1`.

This is stronger than GW-022 logical reclamation because the old executable process body demonstrably no longer exists. It is intentionally weaker than a numerical RAM-reclamation claim.

## Windows gate result

Five independent runs on Hardware Identity:

`3af60baabe8c3237bef351a29ec5e127dddae9f354372fb3f01ab2ccd08b5a88`

all prove:

1. old worker exists and has a measurable Working Set before eviction;
2. canonical checkpoint binds exact Capability ID/version/code/meta and worker generation/nonce;
3. graceful shutdown acknowledgement succeeds, forced termination is not required, exit code is 0;
4. old worker PID has no observable Working Set after eviction and is treated as absent;
5. reload starts a distinct PID and worker nonce;
6. exact artifact identity is preserved;
7. checkpoint restore succeeds;
8. second execution continues state from `cycles_completed=1` to `2` and bytes from `133000` to `266000`;
9. main process still does not import the target implementation and Compact Registry implementation materialization remains empty.

## Memory authority

The hardware gate observed old-worker Working Set before eviction and new-worker Working Set after reload. It did **not** measure a causal OS-level quantity named “bytes reclaimed because this worker terminated”. Therefore the freeze keeps:

```text
memory_reclaimed_bytes = null
physical_memory_reclamation_verified = false
```

The observed difference between two process Working Sets is not promoted to reclaimed RAM. Shared pages, runtime state, allocator behavior, page cache and time-varying OS accounting make that inference invalid.

No observation replaces `ram_peak_mb`, changes `cpu_units`, Safety, Qualification Authority or hard feasibility.

## Worker granularity

v1 remains one worker per Capability. Pooling is explicitly deferred because it would change the per-Capability eviction boundary and the planning cost model.

## Durability / security / descendants

- checkpoint lives in parent memory: no host-process crash recovery claim;
- worker is an execution-lifecycle boundary, not a security sandbox;
- arbitrary descendant-process cleanup is not claimed.

## Frozen identities

- Parent Residency Policy: `0ac73e3549b8d188a71b2a61911ec6cc513d1fdd133d9530556955f0000de181`
- Physical Eviction Policy: `34d364a7ee630fb7ec4ca2bf085a8fd1f778578ef91679001b3c4e832d5f716a`
- Registry: `9aac45734f969f65c8331402df82c7cd85b623af526f375351c70b238b92ed09`
- Frozen GW-022 ReclamationReceipt: `876cb5512615592733ec932326031d559a7e712aeed607979032fbb676cd813b`
- Structural Physical-Eviction fingerprint: `e24f818967647fcc59c19b3d056d1c3f33136cf0f3b4d7e5b95b57ab6a7e83ef`
- Windows validation fingerprint: `a933909747293cff5ff2ce016e5697e011e6b08169ca4f3c2a82a3e7fc1abc4b`
- Windows hardware freeze fingerprint: `77e06a156e1a90f307a687e45733fdf20e9019fbe11134c4f38264b750f6400f`

## Test gate

Final source test state: **358/358 passed**. Installed-wheel result is recorded in the final wheel reproduction artifact.

## Final evidence fingerprints

- Integration Evidence: `8b83a8c2e3bbec60511d4188b7fba63d05104da5434bc02575eae2568d36403b`
- Freeze Evidence: `64bd13289ca95a30b945e7baa26183ca60f4153c64a9c48cb0b6e7b76dc50b45`
- Wheel Reproduction: `e70f373f9ccf7f5d9bdf3f85ed189178b78f440e5f5c29c777a655a9bc83ff96`
- Installed wheel test gate: **358/358 passed**
