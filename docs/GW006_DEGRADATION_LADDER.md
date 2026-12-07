# GW-006 – Degradation Ladder

## Mission

Implement the Master Project degradation sequence as an executable Capability mechanism without collapsing it into GW-003 fallback, GW-004 Situation reconfiguration, or GW-005 State Migration.

## Frozen external order

```text
FULL → DEGRADED → FALLBACK → MINIMAL → SAFE_STATE
```

Each transition is one-way and exactly one level per Cycle Boundary.

### Freeze additions in v0.6.1

- Hard invariants declared by a source tier must remain present in the target tier.
- A `resource_limit` request must name the pressured resource.
- The MetaLayer declares `resource_relief` for each resource-limit step.
- The validator verifies that the target really improves that declared resource profile.
- The shipped compression ladder relieves CPU only; it is intentionally not valid as a storage-pressure degradation path.

## Contract

A degradation-participating Capability carries:

```yaml
degradation:
  level: <full|degraded|fallback|minimal|safe_state>
  next_capability: <id|null>
  when: [<declared trigger>...]
  resource_relief: [<cpu|storage>...]
```

Rules:

1. FULL must be the root of a complete five-level chain.
2. Every non-terminal level declares exactly one next Capability.
3. SAFE_STATE declares no next Capability and no further trigger.
4. The runtime reads the next target from MetaLayer; it does not accept a caller-selected replacement.
5. Levels cannot be skipped or reordered.
6. Adjacent tiers must preserve capability kind, semantic provides/requires, typed input/output ports and runtime context contract.
7. Trigger names use the already-frozen event vocabulary, but a degradation trigger creates a `DegradationEvent`, not a GW-003 `FallbackEvent`.
8. A stateful tier change delegates state preservation to the unchanged GW-005 `StateMigrationManager`.
9. No trigger means no tier change and no event.
10. Upward recovery is outside GW-006.

## Demonstrator

The data-storage pipeline remains:

```text
DataSource >> CompressionTier >> StoreData
```

Only the middle Capability descends through the declared ladder. Every tier remains lossless and exposes:

```text
input  data.bytes.raw.v1
output data.bytes.zlib.v1
```

This proves controlled quality/resource degradation while keeping the external graph contract stable.

## SAFE_STATE scope

`compress.safe_state` is a domain-local conservative terminal tier. It uses zlib level 0 so the original payload is still preserved while compression work is nearly eliminated. This does not define the future generic Safety Engine and does not assert that all domains should continue processing in SAFE_STATE.

## Evidence

- full five-level chain loads from MetaLayer,
- complete ladder executes in real cycles,
- all five outputs are lossless,
- FALLBACK tier produces zero GW-003 fallback events,
- undeclared trigger is blocked,
- level skipping is blocked,
- contract drift between adjacent levels is blocked,
- hidden degradation on a capability without Meta policy is blocked,
- SAFE_STATE is terminal,
- stateful degradation reuses GW-005 migration,
- stateful degradation without migration manager cannot silently reset.

Test status: **66 passed**.
