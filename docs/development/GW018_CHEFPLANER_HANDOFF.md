# GW-018 – Chef-Planer Handoff

Status: **REVIEWED – SEE `CHEFPLANER_GW018_DECISION.md` / FROZEN AS v0.18.1**

Parent: **GW-017 Chef-Planer v0.17.1**

## Was implementiert wurde

- `EvidenceProfileScope`
- `EvidenceProfileBuilder`
- `ObservedRuntimeProfile`
- `ObservedTransitionProfile`
- p50/p95 via `nearest_rank_v1`
- exakte Artifact-/Scope-/Measurement-Profile-Bindung
- Mindest-Evidenz aus getrennten Runs
- `PlanningCalibrationContract`
- `PlanningCalibrationGate`
- maschinelle Trennung `ranking_only` vs. `prohibited`
- CLI `gestaltwandler-evidence-profile`

## Referenzvertrag

Der Contract ist selbst SHA-256-fingerprinted und bindet:

```text
Scope SHA-256
Measurement Profile SHA-256
Minimum distinct runs
Minimum observations
Exact scope match
Exact artifact match
Calibration rules
```

## Bewusste Architekturgrenze

GW-018 autorisiert nur evidence-native `observed.*` Ranking-Hinweise. Es gibt noch keine semantische Brücke von:

```text
process CPU ns → cpu_units
whole-process RSS → ram_peak_mb
transition wall ns → transition_cost_units
```

Diese Brücken benötigen entweder eine spätere empirisch/physikalisch definierte Kalibrierungsfunktion oder einen neuen Planungsdimensionen-Vertrag.

## Empfohlener nächster Schritt

Erst nach Chef-Planer-Freeze von GW-018 ist ein eigener Hardware-Evidence-Scope sinnvoll. Dann kann Windows/GPU/VRAM als **neuer Measurement Profile + neuer Environment Scope** aufgenommen werden, ohne Linux-/Process-Evidence zu vermischen.
