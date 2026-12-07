# GW-016 – Chef-Planer Handoff

## Status

**REVIEWED – SUPERSEDED BY CHEF-PLANER FREEZE v0.16.1**

Parent: **GW-015 Chef-Planer v0.15.1**

## Implementiert

- exact-MetaLayer-bound RecoveryPolicyCatalog
- nur benachbarte Upward-Transitions
- CPU/Storage-spezifische Exit-Bedingung
- Headroom-Hysterese
- Stability Window
- Transition Cooldown
- explizites Transition-Cost-Gate
- Contract-/Invariant-Prüfung
- Canonical State Migration vor Recovery
- Compact-DNA-only Runtime weiterhin möglich
- deterministische Source↔Wheel-Reproduktion

## Bewusst keine Änderung

- `CapabilityMeta` wurde nicht stillschweigend um Recovery-Felder erweitert.
- GW-006 Degradation bleibt unverändert.
- GW-015 Re-Resolve-/Budget-Semantik bleibt unverändert.
- Kein Mid-Stage-Hot-Swap.
- Kein globaler Safety-Engine-Ausbau.
- Transition Cost ist noch Planungsmetrik, nicht physisch gemessene Transition Evidence.

## Chef-Planer-Entscheidungspunkt

Vor einem späteren allgemeinen v1.0 Capability-Contract-Freeze sollte entschieden werden, ob Recovery dauerhaft als exact-bound externe Runtime-Policy bestehen bleibt oder in eine neue Capability-Contract-Version aufgenommen wird. GW-016 selbst braucht diese Entscheidung nicht, um den Recovery-/Hysterese-Mechanismus real zu beweisen.
