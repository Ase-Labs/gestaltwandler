# Chef-Planer Decision – GW-012 v0.12.1

## Decision

**GW-012 – Compact DNA / Meta Compiler is released and frozen as v0.12.1.**

## Freeze patch

The v0.12.0 candidate materialized implementations during `get()` / `providers_for()`. That meant all matching candidates could be imported before the optimizer selected the actual Gestalt. For a resource-scarcity architecture this was too early.

v0.12.1 introduces deferred implementation callables inside otherwise normal `CapabilityPackage` objects. Resolver, Composer and typed contracts remain unchanged. Metadata lookup and candidate ranking do not import executable code. The selected runtime stage triggers materialization and code-hash verification at first execution/state access.

## Frozen invariants

- Human-readable/validated MetaLayer remains source of truth.
- Compact DNA is derivative and non-authoritative.
- Exact source Registry identity is preserved.
- Full MetaLayer hash is preserved per Capability.
- Code identity is rechecked before executable use.
- Derived indexes cannot override MetaLayer content.
- Losing candidate implementations remain unloaded.
- Existing Resolver/Composer/Runtime semantics are preserved.
- No shared executable-code extraction.
- No claim of lower resident MetaLayer RAM for v1.

## Test state

`160/160` source tests and `160/160` separately installed-wheel tests pass.
