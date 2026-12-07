# GW-014 – Edge Demonstrator – Frozen Semantics v0.14.1

## Mission

Prove the Master-Project Edge Morphing claim:

> Same task, same Capability DNA, different hardware/resource envelope → different valid software Gestalt.

## Architecture

GW-014 deliberately does not widen frozen `CapabilityMeta`. Instead, a domain-specific `EdgeBudgetCatalog v2` supplies richer deployment estimates and binds every relevant stage to the exact Capability Meta SHA-256.

```text
Goal + Target Edge Profile
        +
Compact Capability Meta
        +
Meta-bound Edge Budget Catalog
        ↓
Domain Requirement Mapping
        ↓
Whole-Gestalt Hard Filtering
        ↓
Deterministic Ranking
        ↓
G*
        ↓
Deferred Materialization
        ↓
Execution
        ↓
Runtime Goal Postconditions
```

## Domain Requirement Mapping

The GW-014 Edge resolver supports exactly:

```text
Goal outcome:
edge_analysis_completed
        ↓
required domain capability:
edge_analysis
```

It refuses unrelated Goal outcomes rather than silently reusing the same mapping.

## Whole-Gestalt budget semantics

Budget validity is evaluated for:

```text
edge.payload.source
        >>
selected edge.analysis.*
        >>
edge.result.sink
```

not for the analysis stage alone.

For this sequential reference pipeline:

- `ram_peak_mb = max(stage ram_peak_mb)`
- `resident_storage_mb = sum(stage resident_storage_mb)`
- `cpu_units = max(stage cpu_units)`
- `energy_j = sum(stage energy_j)`
- `requires_gpu = OR(stage requires_gpu)`
- `requires_network = OR(stage requires_network)`

These aggregation rules are part of the GW-014 frozen domain contract.

### Hard deployment filters

- complete-Gestalt RAM peak must fit the profile
- complete-Gestalt resident storage must fit the profile
- complete-Gestalt peak CPU units must fit the profile
- complete-Gestalt energy per reference execution must fit the profile
- required GPU must be available
- required network must be available
- effective offline policy rejects network-dependent Gestalts

Effective offline policy is the stricter of Goal and deployment profile:

```text
effective_offline = goal.offline OR profile.offline_required
```

A hardware profile cannot weaken a hard Goal constraint.

## Quality authority boundary

The Edge catalog contains `expected_quality_estimate` only for analysis candidates.

It is **not** a hard eligibility assertion and is **not** GW-011 Qualification Authority. It may only rank candidates that already passed hard deployment filters.

The Goal's hard `quality.minimum` is enforced after actual reference execution:

```text
selected Gestalt executes
        ↓
result receipt produced
        ↓
observed reference quality >= Goal minimum ?
        ├── no  → run fails
        └── yes → runtime postcondition satisfied
```

This prevents the sidecar from authorizing a hard quality claim merely by containing a high number.

The current reference scores remain closed-world demonstrator values; they are not persisted as Qualification Authority and do not claim real-world accuracy.

## Reference stage budgets

| Capability | RAM MB | Storage MB | CPU | Energy J | GPU | Network | Quality estimate |
|---|---:|---:|---:|---:|---|---|---:|
| edge.payload.source | 64 | 12 | 0.10 | 0.20 | no | no | — |
| edge.analysis.rich_gpu | 4096 | 900 | 6.0 | 18.0 | yes | no | 0.97 |
| edge.analysis.balanced_cpu | 1200 | 300 | 3.0 | 8.0 | no | no | 0.90 |
| edge.analysis.minimal_cpu | 384 | 60 | 1.0 | 2.5 | no | no | 0.82 |
| edge.analysis.cloud | 256 | 40 | 0.5 | 1.0 | no | yes | 0.99 |
| edge.result.sink | 64 | 8 | 0.10 | 0.20 | no | no | — |

## Reference profiles and result

HIGH:

```text
RAM 16384 MB
Storage 4096 MB
CPU 8.0 units
Energy 50 J
GPU available
network unavailable
offline required

G* = edge.analysis.rich_gpu
complete Gestalt = 4096 MB peak RAM / 920 MB resident storage / CPU 6 / 18.4 J
```

LOW:

```text
RAM 2048 MB
Storage 512 MB
CPU 1.5 units
Energy 4 J
GPU unavailable
network unavailable
offline required

G* = edge.analysis.minimal_cpu
complete Gestalt = 384 MB peak RAM / 80 MB resident storage / CPU 1 / 2.9 J
```

The exact same Goal, bytes and Compact-DNA Registry are used for both decisions.

## Deferred loading

Candidate enumeration, budget filtering, ranking and composition use only compiled metadata plus deferred `CapabilityPackage` wrappers. Before runtime execution the materialized set is empty. After execution exactly source + selected transform + sink are loaded.

## Integrity

The domain budget catalog cannot silently describe a different semantic artifact. Every budget record used by the selected three-stage form is accepted only when its `capability_meta_sha256` equals the exact compiled Capability Meta hash.

## Behavioral eligibility checks

The reference `rich_gpu` implementation checks `gpu_available` at execution, and the network candidate checks `network_available`. This prevents hardware/network requirements from existing only in planning metadata.

## Honest boundary

This mission proves **deterministic planning under explicit target budgets**, not operating-system resource enforcement. CPU units and joules are declared reference estimates. The current `rich_gpu` implementation is pure Python and does not claim real GPU kernel execution.

The runtime quality postcondition is an execution-time mission check, not a replacement for GW-011 Qualification Authority.
