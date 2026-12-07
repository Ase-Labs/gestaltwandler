# GW-012 – Compact DNA / Meta Compiler v0.12.1

## Mission

Compile the validated human-readable Capability MetaLayer into a deterministic compact runtime artifact without granting the compiler new architecture authority.

```text
Capability YAML
  ↓ MetaParser + CapabilityMeta validation
full validated MetaLayer
  ↓ canonical compiler
*.gwdna
  ↓ integrity + derived lookup indexes
CompactCapabilityRegistry
  ↓ metadata-only resolver/composer work
selected stage executes
  ↓ deferred implementation load + code SHA verification
existing Runtime
```

## Authority rule

YAML/validated `CapabilityMeta` remains the authoring source of truth. `.gwdna` is deterministic derivative runtime data. It may not invent, weaken or override MetaLayer semantics, Qualification Authority, Experience Authority, Safety, Genesis eligibility, WorkDNA or code identities.

## Binary format v1

```text
MAGIC: GWDNA12\0
uncompressed canonical JSON length: uint32 big endian
zlib level-9 compressed canonical JSON
```

Payload includes schema/compiler version, exact source Registry SHA-256, derived `provides` index, complete validated CapabilityMeta records, per-record full MetaLayer SHA-256, relative origin information and an outer deterministic fingerprint.

## v0.12.1 execution-laziness freeze

Opening the registry imports no Capability implementation. `meta_for()`, `get()` and `providers_for()` can return contracts/packages without importing implementation code. A `CapabilityPackage` from Compact DNA carries a deferred executable proxy. The actual callable is imported and checked against frozen `code_sha256` only when execution or state access first requires it.

This prevents losing candidate implementations from consuming executable-code memory merely because the Resolver considered them.

Reference 13-Capability proof:

```text
open registry:                         0/13
meta lookup:                           0/13
provider lookup:                       0/13
execute selected terrain provider:     1/13
```

First Morph B:

```text
resolver + optimizer: 0/4 implementations loaded
runtime execution:    data.source + compress.strong + store.data = 3/4
compress.fast remains unloaded
```

## Reference compactness

```text
4 Capability YAMLs:  3040 → 1314 bytes, ratio 0.43223684
13 Capability YAMLs: 12646 → 3461 bytes, ratio 0.27368338
```

## Semantic equivalence

```text
Situation A
YAML Registry    → compress.fast   → 5514 bytes
Compact Registry → compress.fast   → 5514 bytes

Situation B
YAML Registry    → compress.strong → 3374 bytes
Compact Registry → compress.strong → 3374 bytes
```

Outputs are byte-identical and lossless. Source Registry SHA remains identical to the frozen registry identity. Capability YAML may be removed after compilation for runtime startup.

## Integrity failures

Loader/materialization rejects damaged compressed bytes, fingerprint mismatch, invalid CapabilityMeta, MetaLayer hash drift, duplicate IDs, source Registry identity drift, derived index drift and executable callable SHA drift.

## Explicit non-claims

1. Shared executable-code extraction is not part of GW-012. It would modify code hashes, provenance and ownership boundaries.
2. `.gwdna` is not a public-key signed/remote-attested artifact. The existing local trust-root threat model remains unchanged.
3. The v1 format reduces serialized footprint and avoids eager code imports, but it still eagerly decodes/validates the complete MetaLayer in memory at registry load. Reduced resident MetaLayer RAM is therefore not claimed. A segmented/paged format is a separate future architecture decision.
