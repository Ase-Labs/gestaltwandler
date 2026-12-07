# Chef-Planer Decision – GW-005 v0.5.1

## Status

**FREIGEGEBEN / VERBINDLICHE STAMMVERSION**

Parent: GW-004 Chef-Planer v0.4.1.

## Freeze patch

The submitted v0.5.0 correctly implemented cycle-boundary State Migration and passed 44 tests. Before freeze, the Canonical State contract was tightened so a canonical state type is not merely an opaque string attached to an arbitrary mapping.

From v0.5.1 onward:

- every `state.exports` / `state.imports` type must have a machine-readable payload schema in the Capability MetaLayer,
- `export_state()` validates the produced payload before creating `CanonicalState`,
- `import_state()` validates the incoming payload before the implementation receives it,
- undeclared state fields are rejected unless the schema explicitly allows them,
- the Canonical State digest binds `type + payload + source_capability`, not payload alone.

This is a GW-005 contract-hardening patch, not a new mission or a general-purpose state ontology. Multi-hop routing, live hot-swap, degradation and safety remain outside GW-005.

## Evidence

- frozen GW-004 regression baseline preserved,
- GW-005 migration sequence Fast(v1) → Strong(v2) → Fast(v1) remains real and lossless,
- malformed export state is rejected,
- undeclared imported state fields are rejected,
- state digest distinguishes type and origin,
- total expected tests: **47 passed**.

## Next mission

**GW-006 – Degradation Ladder**.
