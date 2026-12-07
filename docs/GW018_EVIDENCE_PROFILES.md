# GW-018 – Evidence Profiles / Planning Calibration Contract

## Mission

GW-017 hat reale Messwerte erzeugt, aber absichtlich keinerlei Planungsautorität vergeben. GW-018 führt den dazwischen fehlenden Vertrag ein: Mehrere echte Beobachtungen werden zu reproduzierbar strukturierten, scope- und artefaktgebundenen Profilen aggregiert. Erst danach entscheidet ein expliziter Calibration Contract, ob eine Messdimension als Planungshinweis verwendet werden darf.

## Drei getrennte Identitäten

### 1. Full Evidence

Enthält reale Laufzeiten/RSS und darf zwischen Runs variieren.

### 2. Profile Structure

Bindet Scope, Measurement Profile, exakte Capability-/Gestalt-Artefakte, Anzahl getrennter Runs und Profilgruppierung. Diese Identität enthält keine konkreten Timing-Werte.

### 3. Calibration Contract

Definiert die maschinelle Autoritätsregel unabhängig von den konkreten Messwerten.

## Evidence Scope

Referenz:

```text
workload_class    = recovery.reference_mission.v1
environment_class = local.python.process_observer.v1
```

Zusätzlich wird der exakte GW-017 Measurement-Profile-Fingerprint gebunden. Ein späterer Windows-/GPU-Scope darf daher nicht automatisch dieselbe Calibration Authority erben.

## Mindest-Evidenz

Ein Profil wird erst calibration-eligible bei mindestens:

```text
3 distinct runs
3 observations
```

Der Referenznachweis verwendet fünf getrennte Runs.

## Observed Runtime Profile

Gruppierung erfolgt nur bei identischer Gestaltstruktur inklusive exakter Stage-Artefakte und `attempted_artifacts[]`.

Erfasst werden Distributionen für:

- RuntimeExecutor wall time,
- process CPU time,
- sampled whole-process RSS.

## Observed Transition Profile

Gruppierung erfolgt nur bei identischer Source-/Target-/Transformer-Artefaktkette sowie identischem Canonical-State-Typ.

Erfasst werden Distributionen für:

- transition wall time,
- transition process CPU time,
- sampled process RSS,
- exported state bytes,
- imported state bytes.

## Percentile Contract

GW-018 verwendet `nearest_rank_v1` für p50/p95. Damit ist die Aggregationssemantik explizit und deterministisch.

## Planning Calibration Contract

GW-018 führt keine dimensionsfremde Konvertierung ein. Es gibt zwei Klassen:

```text
ranking_only
prohibited
```

`ranking_only` darf ausschließlich auf neue `observed.*`-Dimensionen zielen. Das Schema blockiert einen Contract, der z. B. `process_cpu_time_ns` direkt zu `cpu_units` autorisieren möchte.

### Erlaubte Referenzregeln

- Runtime Wall-Time → `observed.runtime.wall_time.ns`, p95, ranking-only.
- Transition Wall-Time → `observed.transition.wall_time.ns`, p95, ranking-only.
- Imported State Bytes → `observed.transition.state_bytes`, p95, ranking-only.

### Blockierte Referenzregeln

- Process CPU ns → `cpu_units`.
- Whole-process RSS → `ram_peak_mb`.
- Transition Wall ns → `transition_cost_units`.

## Autoritätsgrenze

GW-018 darf nicht:

- CapabilityMeta überschreiben,
- Hard Budgets erfüllen,
- Safety verändern,
- Qualification Authority verändern,
- abstrakte Planungswerte ersetzen,
- Evidence zwischen unterschiedlichen Scopes generalisieren.

## Noch nicht enthalten

- Windows-/GPU-/VRAM-Messscope,
- physische Energie,
- per-Capability isolierter RAM,
- dimensionsbegründete CPU-unit-Kalibrierung,
- automatische Optimizer-Integration von `observed.*`,
- Hard-Budget-Autorität.

## Chef-Planer Freeze v0.18.1

- Distinct Runs werden anhand eindeutiger Full-Evidence-Fingerprints gezählt; Replay desselben Runs erfüllt das Mindest-Evidence-Gate nicht.
- `EvidenceProfileScope` bindet `source_mission_id`; Scope-Label und tatsächlich beobachtete Mission müssen übereinstimmen.
- `nearest_rank_v1` ist Teil des Calibration Contracts und der Profilstruktur.
- Vor Calibration werden Structure- und Evidence-Fingerprints des Profils neu verifiziert.
- Der einzelne Calibration Decision bindet den konkreten `profile_evidence_fingerprint`; die übergeordnete Authority-Entscheidung bleibt strukturell und Source↔Wheel-reproduzierbar.
- Die Aggregation derselben Evidence-Menge ist unabhängig von der Eingabereihenfolge.
