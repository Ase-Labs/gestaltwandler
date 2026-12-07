# GW-004 – Runtime Situation Change

## Mission

Prove that one live Gestaltwandler controller can keep the same Goal and Capability Registry authoritative while external Situation snapshots change over time, and can deterministically re-evaluate and select a different valid Gestalt when the changed Situation makes another Gestalt preferable.

## Binding runtime semantics

1. A `SituationSource` yields complete immutable `SituationModel` snapshots in temporal order.
2. The first snapshot produces the initial Gestalt.
3. Every snapshot is canonically serialized and SHA-256 hashed.
4. Identical snapshots do **not** trigger re-planning.
5. A real model delta produces a `SituationEvent` containing exact changed paths and previous/current hashes.
6. On every real Situation change, the **Resolver and Composer are re-run** against the same Goal and Registry.
7. A `ReconfigurationEvent` is emitted only when the concrete selected Gestalt changes.
8. A changed Situation may therefore cause re-planning without a morph.
9. Reconfiguration occurs at a **cycle boundary**. GW-004 does not hot-swap a Capability during its execution.
10. Every cycle executes a real typed Gestalt through the existing RuntimeExecutor.
11. The same Goal object and Registry remain authoritative for the run.
12. GW-003 local fallback remains a separate mechanism and is not conflated with external Situation reconfiguration.

## Demonstrator

Scenario A:

```text
CPU LOW / Storage HIGH
DataSource >> CompressFast >> StoreData
```

Scenario B:

```text
CPU HIGH / Storage CRITICAL
DataSource >> CompressStrong >> StoreData
```

Recovery A:

```text
CPU LOW / Storage HIGH
DataSource >> CompressFast >> StoreData
```

Expected real output sizes for the shipped sample payload:

```text
5514 -> 3374 -> 5514 bytes
```

Every output must decompress to the exact original payload.

## Explicit mission boundary

Not part of GW-004:

- state migration between heterogeneous Gestalten,
- mid-stage hot-swap,
- hysteresis,
- transition-cost optimization,
- degradation ladder,
- safety engine,
- capability genesis.

These remain later missions. The next mission is **GW-005 – State Migration**.
