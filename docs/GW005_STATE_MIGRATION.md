# GW-005 – State Migration

## Mission

Preserve declared Capability state when a GW-004 Situation change selects a different Gestalt at a cycle boundary.

GW-005 does not move the reconfiguration boundary. The old Capability finishes its cycle first. Only after that may its state be exported, transformed if necessary, imported into the newly selected Capability, and then the new cycle execute.

## Binding flow

```text
Gestalt A executes
      ↓
Cycle completed
      ↓
Situation changed
      ↓
Resolver + Composer
      ↓
Gestalt B selected
      ↓
old Capability export_state()
      ↓
CanonicalState
      ↓
compatible directly?
  ┌───┴────┐
 yes      no
  │        ↓
  │   State Transformer Capability
  │        ↓
  └────┬───┘
       ↓
new Capability import_state()
       ↓
Gestalt B executes
```

## Capability State Contract

State is optional. Existing stateless Capabilities remain valid without any migration behavior.

A stateful Capability declares its permitted canonical state surface in MetaLayer:

```yaml
state:
  exports:
    - compression.progress.v1
  imports:
    - compression.progress.v1
```

GW-005 freezes these rules:

1. State export is impossible unless MetaLayer declares an export type.
2. State import is impossible unless MetaLayer explicitly accepts the state type.
3. `export_state()` must return a mapping.
4. `import_state()` belongs to the executable implementation bound to that Capability.
5. GW-005 allows at most one canonical export type per Capability to keep export selection deterministic.
6. Multiple import types may be declared.
7. Hidden Python-only state policy is rejected by the public Capability API.

## Canonical State

`CanonicalState` carries:

- semantic state type,
- detached mapping payload,
- source Capability id,
- deterministic payload digest for evidence.

State remains separate from the ordinary payload dataflow ports.

## State Transformer is a Capability

A crucial GW-005 decision is that a transformer is not an untracked callback. It is loaded by the existing Capability loader and therefore receives the same MetaLayer/code SHA-256 binding as ordinary executable Capabilities.

Example:

```yaml
capability:
  id: state.compression_progress.v1_to_v2
  kind: state_transformer
  input_ports:
    - name: state
      type: compression.progress.v1
      runtime: mapping
  output_ports:
    - name: state
      type: compression.progress.v2
      runtime: mapping
```

The `StateTransformerRegistry` is only a deterministic route index over these Capability packages.

GW-005 uses one-hop routing only. If zero routes exist, migration fails. If more than one eligible route exists, migration fails as ambiguous. Multi-hop path planning is intentionally deferred.

## Runtime integration

`RuntimeSituationController` retains all GW-004 behavior. It accepts an optional `StateMigrationManager`.

On a real Gestalt change:

1. `ReconfigurationEvent` is formed.
2. If the old transform is stateful, state migration must succeed before the target executes.
3. `StateMigrationEvent` records source, target, exported/imported type, transformer id, digest and canonical snapshots.
4. Only after successful import is the newly selected Gestalt executed.

A missing manager may never silently reset a declared stateful source Capability.

## Demonstrator

Fast uses:

```text
compression.progress.v1
cycles
input_bytes_total
```

Strong uses:

```text
compression.progress.v2
cycles_completed
total_input_bytes
```

The shipped bidirectional State Transformer Capabilities preserve the same semantic information across both schemas.

Observed A → B → A sequence:

```text
Cycle 1 Fast executes
cycles = 1

Cycle 2 boundary
Fast exports v1 with cycles = 1
v1 → v2
Strong imports cycles_completed = 1
Strong executes
cycles_completed = 2

Cycle 3 boundary
Strong exports v2 with cycles_completed = 2
v2 → v1
Fast imports cycles = 2
Fast executes
cycles = 3
```

This is the GW-005 proof: changing implementation does not reset declared execution state.

## Explicit mission boundary

Not part of GW-005:

- state transfer while a Capability is still executing,
- thread/process quiescence protocols,
- distributed state consensus,
- multi-hop transformer planning,
- transition-cost optimization,
- hysteresis,
- Degradation Ladder,
- Safe State,
- Capability Genesis,
- Experience learning.
