# Chef-Planer Entscheidung – GW-017

## Entscheidung

**GW-017 Resource & Transition Evidence ist in Version 0.17.1 freigegeben und eingefroren.**

Parent: **GW-016 Chef-Planer v0.16.1**.

## Freeze-Korrekturen gegenüber v0.17.0

### 1. Fallback-Messung bindet alle tatsächlich ausgeführten Artefakte

Die Wall-/CPU-/RSS-Messung einer `A ?? B`-Stage umfasst bei aktiviertem Fallback Arbeit von Primary und Fallback. v0.17.1 hält deshalb neben dem erfolgreichen `executed_capability_id` ein `attempted_artifacts[]` fest. Jeder Eintrag bindet Capability ID, Version, `code_sha256` und vollständigen `meta_sha256`.

Damit wird eine fehlgeschlagene Primary nicht aus der Provenance entfernt, obwohl ihre Arbeit in der gemessenen Stage-Zeit steckt.

### 2. State Transformer wird vollständig artefaktgebunden

Wenn eine Canonical-State-Migration einen `state_transformer` verwendet, enthält Transition Evidence nun zusätzlich:

- Transformer ID,
- Version,
- `code_sha256`,
- vollständigen `meta_sha256`.

Source und Target bleiben unverändert vollständig gebunden. Direkte Migrationen ohne Transformer tragen `null` in diesen Feldern.

## Eingefrorene Autoritätsgrenzen

GW-017 bleibt **observational_non_authoritative**. Messwerte dürfen nicht:

- CapabilityMeta überschreiben,
- Hard Constraints erfüllen,
- Safety verändern,
- Qualification Authority verändern,
- abstrakte Planungswerte (`cpu_units`, `energy_j`, transition-cost units) direkt ersetzen.

Whole-process RSS bleibt Whole-process RSS. Process CPU ns bleiben Process CPU ns. Physische Energie, GPU/VRAM und per-Capability isolierter RAM werden nicht behauptet.

## Evidenz

- 233/233 Source-Tests grün.
- 221 eingefrorene GW-016-Lineage-Tests unverändert.
- 12 GW-017-Tests inklusive der beiden neuen Provenance-Nachweise.
- 19 Recovery-Zyklen und 10 State-Migrationen bleiben erhalten.
- GW-016 Decision Fingerprint bleibt unverändert.
- Compact-DNA-only Deployment bleibt erhalten.

Structural Evidence Fingerprint:

`424e734e5e9cbee7efc9c5e3da45c2ca42e64fcedcdd9149c94c11dfc74af3a8`

## Nächste Architekturentscheidung

Resource Evidence darf erst in einer eigenen späteren Mission kalibrieren oder Planungsautorität beeinflussen. Zuvor ist explizit festzulegen, welche Messdimension semantisch mit welcher Planungsdimension vergleichbar ist und welcher Scope/Trust dafür erforderlich ist.
