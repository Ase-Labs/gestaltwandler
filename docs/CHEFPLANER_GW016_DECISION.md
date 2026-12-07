# Chef-Planer-Entscheidung – GW-016 Recovery / Hysteresis v0.16.1

Status: **FROZEN / VERBINDLICHE STAMMVERSION**

Parent: **GW-015 Chef-Planer v0.15.1**

## Freigabe

GW-016 ist als kontrollierte Aufwärts-Recovery der eingefrorenen Degradation Ladder freigegeben. Der Referenzlauf steigt nach SAFE_STATE nur über unmittelbare inverse Ladder-Kanten wieder auf und verlangt Whole-Gestalt-Feasibility, Exit-Headroom, Stability Window, Cooldown, Transition-Cost-Policy, Contract-/Invariant-Erhalt und Canonical State Migration.

## Chef-Planer Freeze-Patch gegenüber v0.16.0

### 1. Recovery-Ressource bleibt MetaLayer-autoritativ

Eine externe Recovery Policy darf die Ressourcensemantik der inversen GW-006-Kante nicht neu erfinden. `RecoveryPolicy.resource` muss in `target.degradation.resource_relief` der höheren Stufe deklariert sein. Der Negativtest `storage` gegen eine ausschließlich `cpu`-relief deklarierte Kante wird beim Policy-Preflight blockiert.

### 2. Canonical State wird vor der Mission als Recovery-Pfad geprüft

Eine Recovery-Kante ist nicht freigabefähig, wenn erst während des realen Morphs entdeckt würde, dass der Zustand nicht übertragbar ist. Der metadata-only Preflight verlangt deshalb entweder denselben Canonical-State-Typ mit identischem Payload-Schema oder genau einen deklarierten State-Transformer-Pfad. Inkompatible oder mehrdeutige State-Pfade werden vor Ausführung blockiert und materialisieren keinen Capability-Code.

## Verbindliche Semantik

- Abstieg: aktuelle Gestalt verletzt Hard Budget → GW-006 darf exakt eine deklarierte Stufe absteigen.
- Aufstieg: Zielgestalt ist vollständig feasible **und** besitzt den Policy-Headroom für die MetaLayer-autorisierte Ressource **und** Stability/Cooldown/Transition-Cost-Gates sind erfüllt.
- Recovery überspringt keine Stufe.
- Vor jedem tatsächlichen Upward-Morph wird GW-005 Canonical State Migration ausgeführt.
- Nach FULL übernimmt in späteren Cycles wieder normale Re-Resolve-Logik; FULL-zu-FULL-Hysterese ist nicht Bestandteil von GW-016.
- Transition Costs sind Planungswerte, keine physisch gemessene Transition Evidence.

## Nachweis

- Source: **221/221 PASSED**
- Separat installiertes Wheel: **221/221 PASSED**
- Recovery Cycles: **12, 15, 17, 19**
- State: **1 → ... → 19** ohne Reset
- Bytes processed final: **2,527,000**
- Decision Fingerprint: `d29a0005d9458578121ab55ca0eb5452a66af72dbf4c195a05db3bf61b536b7a`
- Recovery Policy Fingerprint: `18cef007909f2805e256ed6f57051d09071e06cfe82319a47faf309c82342e91`
- Compact DNA Fingerprint: `d563279dd9255b4aad26d7f7b97d3d7acd19c6702890e4fa055f662948d099a5`
- `.gwdna` SHA-256: `4a978a5c04cafd34c147142d7d2650f7f7c2513b1da10ae685dd94c998d1991e`

## Scope

GW-016 ist weiterhin ein deterministischer Software-/Deployment-Demonstrator. Keine Behauptung über Mid-Stage-Hot-Swap, physisch gemessene Joule/Downtime/RAM-Migrationspeaks oder zertifizierte Safety.
