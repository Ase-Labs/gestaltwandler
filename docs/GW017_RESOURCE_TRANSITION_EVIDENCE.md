# GW-017 – Resource & Transition Evidence v0.17.1

Parent: **GW-016 Chef-Planer v0.16.1**

Status: **CHEF-PLANER FROZEN v0.17.1**

## Mission

GW-017 adds a real observation layer around the frozen 19-cycle recovery mission without granting those observations planning, Safety, Qualification, or Resolver authority.

The mission measures:

- whole-process resident memory (RSS) sampled during each runtime cycle,
- process CPU time for each runtime cycle,
- monotonic wall time for each runtime cycle,
- existing per-stage wall observations with exact code/meta artifact binding,
- real StateMigrationManager call cost for every state transition,
- exported/imported canonical-state payload byte sizes.

## Mandatory separation

```text
PLANNING DATA
GW-014 / GW-015
cpu_units / energy_j / planned RAM / storage
        │
        │ remains planning truth
        │
        ├─────────────────────────┐
        │                         │
        ▼                         ▼
RUNTIME OBSERVATION        TRANSITION OBSERVATION
wall / process CPU / RSS   state bytes / wall / CPU / RSS
        │                         │
        └────────────┬────────────┘
                     ▼
              EVIDENCE STORE
                     │
                     ▼
             NON-AUTHORITATIVE
```

Measured nanoseconds are **not** treated as `cpu_units`. Process RSS is **not** interpreted as per-Capability resident RAM. Measured state-migration time is **not** silently converted into the abstract GW-016 transition-cost units.

## Measurement profile

Reference environment:

```text
collector:       gestaltwandler.gw017.process_observer.v1
platform:        Linux / x86_64
Python:          CPython 3.13.5
wall clock:      time.perf_counter_ns
CPU clock:       time.process_time_ns
RAM metric:      sampled whole-process RSS via /proc/self/statm
execution scope: RuntimeExecutor.run only
observer cost:   concurrent sampling overhead included; sampler shutdown/final RSS read outside timed interval
sample interval: 500 µs
```

The measurement-profile fingerprint is:

```text
5bd546b5e7224cb5e170695427cbf1c5a9140a09998dc3d4b1389f9ff887776d
```

## Reference evidence

The frozen GW-016 decision remains:

```text
d29a0005d9458578121ab55ca0eb5452a66af72dbf4c195a05db3bf61b536b7a
```

Reference observation:

```text
Runtime cycles observed:       19
State migrations observed:     10
Sampled process RSS peak:      117,698,560 bytes
Cycle wall time total:         18,856,471 ns
Cycle process CPU total:       20,096,858 ns
Migration wall time total:      5,662,642 ns
Migration process CPU total:    6,134,016 ns
```

Resolver/Composer time is excluded from the cycle execution measurement; State Migration is measured separately. Concurrent RSS-sampler overhead during the observed call is included; sampler shutdown/join and the final RSS read occur after the timed interval.

These timing and RSS values are run-specific evidence. They are not expected to reproduce byte-for-byte between separate executions.

Structural fingerprint:

```text
424e734e5e9cbee7efc9c5e3da45c2ca42e64fcedcdd9149c94c11dfc74af3a8
```

Reference full evidence fingerprint:

```text
647c6a1cfee7219dc1b793378029140c0ee39f4c341bcf6e8404256e33904a2d
```

## Transition evidence

Observed state-migration cycles:

```text
2, 3, 6, 7, 8, 9, 12, 15, 17, 19
```

For each transition GW-017 binds evidence to:

- source Capability ID/version/code SHA/full Meta SHA,
- target Capability ID/version/code SHA/full Meta SHA,
- transformer ID/version/code SHA/full Meta SHA when applicable,
- exported/imported canonical-state type,
- canonical-state digest,
- exported/imported payload byte sizes,
- measured StateMigrationManager wall time,
- measured process CPU time,
- process RSS before/after/peak.

The four recovery transitions retain their frozen abstract policy estimate, but the evidence explicitly marks it as dimensionally incomparable to measured ns/RSS.

## Chef-Planer provenance hardening v0.17.1

A measured fallback stage may have executed more than one Capability implementation. Its stage wall interval therefore now carries `attempted_artifacts[]`, each bound by Capability ID/version/code SHA/full Meta SHA. The successful `executed_capability_id` remains explicit.

If canonical-state conversion uses a `state_transformer`, transition evidence now binds that transformer by ID/version/code SHA/full Meta SHA in addition to source and target artifacts. This closes provenance gaps without granting the evidence any new decision authority.

## Authority boundary

GW-017 evidence may not:

- overwrite CapabilityMeta,
- satisfy hard constraints,
- alter Safety,
- alter GW-011 Qualification Authority,
- directly replace GW-014/GW-015 planning budgets,
- claim physical energy measurement,
- claim GPU/VRAM measurement,
- claim per-Capability owned RSS.

A later Chef-Planer mission may define calibration/trust rules for selected resource dimensions, but GW-017 itself only creates the evidence contract.

## Deployment

GW-017 preserves GW-012/GW-015 deployment semantics. The evidence mission can run from the precompiled `.gwdna` with Capability YAML removed.

## Tests

```text
221 frozen GW-016 tests
 12 GW-017 evidence tests
---------------------------
233 PASSED
```

## Source ↔ Wheel reproduction

The separately installed v0.17.1 wheel passes **233/233** tests. Source and Wheel reproduce the same frozen GW-016 decision fingerprint, measurement-profile fingerprint, structural evidence fingerprint and transition sequence.

The full evidence fingerprint intentionally differs because actual timing/RSS measurements are run-specific.
