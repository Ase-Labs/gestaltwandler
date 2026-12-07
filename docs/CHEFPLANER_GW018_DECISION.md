# Chef-Planer-Entscheidung – GW-018 v0.18.1

Status: **FROZEN / VERBINDLICHE STAMMVERSION**

Parent: `GW-017 Chef-Planer v0.17.1`

## Freigabe

GW-018 – Evidence Profiles / Planning Calibration Contract ist freigegeben als **Chef-Planer v0.18.1**.

## Freeze-Patch gegenüber v0.18.0

1. **Distinct-run replay protection** – Mindest-Evidenz wird über eindeutige `evidence_fingerprint`-Identitäten gezählt, nicht über Listenpositionen. Derselbe Run kann durch Replay keine drei getrennten Runs vortäuschen.
2. **Scope provenance** – `EvidenceProfileScope` bindet jetzt `source_mission_id`; der Builder verweigert Evidence, deren tatsächlich beobachtete Mission nicht exakt zum Scope passt.
3. **Percentile contract binding** – `nearest_rank_v1` ist Teil des Planning Calibration Contracts und jedes Runtime-/Transition-Profils.
4. **Profile integrity preflight** – vor jeder Calibration werden Scope-, Structure- und Evidence-Fingerprints neu berechnet und geprüft.
5. **Evidence-bound calibration decisions** – ein `CalibrationDecision` bindet zusätzlich den konkreten `profile_evidence_fingerprint`, aus dem der p50/p95-Wert stammt.
6. **Order-independent aggregation** – dieselbe Menge eindeutiger Evidence-Runs erzeugt unabhängig von Eingabereihenfolge dieselbe Profil-Evidence-Identität.

## Autoritätsgrenze

GW-018 autorisiert ausschließlich evidence-native `observed.*`-Dimensionen als `ranking_only`. Es gilt weiterhin:

- Process CPU ns sind **keine** `cpu_units`.
- Whole-process RSS ist **kein** Capability-/Gestalt-Hard-RAM-Budget.
- Transition wall ns sind **keine** `transition_cost_units`.
- Evidence Profile darf CapabilityMeta, Safety, Qualification Authority oder Hard Budgets nicht verändern.

## Verbindliche Identitäten

- Scope SHA-256: `f76f6ec0f401f619ebdf4b299eeba45a179fe8dc243aec562e0ff35e4ef46463`
- Measurement Profile: `5bd546b5e7224cb5e170695427cbf1c5a9140a09998dc3d4b1389f9ff887776d`
- Profile Structure: `15e1afb6b4be0b59318325edcbc180d13a817d8c4481460c7ba5c2d5e89f5303`
- Calibration Contract: `ff3c9223387035d2f4be144f4ab29b0416aa15cabcc8e46226363c8d0187fdb7`
- Calibration Authority Decision: `f80ebb6c37bc893f7e86be899f86a9dbbb608877c5f0cbad3a491830a555ac66`
- Frozen GW-016 Decision: `d29a0005d9458578121ab55ca0eb5452a66af72dbf4c195a05db3bf61b536b7a`

## Prüfstand

`253/253 passed` = 233 eingefrorene GW-017-Lineage-Tests + 20 GW-018-Tests.

Separat installiertes Wheel: `253/253 passed`.

Source und Wheel stimmen bei Scope, Measurement Profile, Profile Structure, Calibration Contract und Authority Decision exakt überein. Vollständige Profil-Evidence darf wegen realer Timing-/RSS-Werte abweichen.
