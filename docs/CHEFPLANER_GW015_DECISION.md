# Chef-Planer Entscheidung – GW-015

## Entscheidung

**GW-015 Mission Adaptive Runtime ist in Version 0.15.1 freigegeben und eingefroren.**

Parent: **GW-014 Chef-Planer v0.14.1**.

## Freeze-Korrekturen gegenüber v0.15.0

### 1. Degradation wird nicht mehr vom Missionsskript vorgegeben

`MissionReference v2` enthält nur Situation/Beobachtung/Deployment-Profile. Ein `degradation_request` ist nicht mehr zulässig. Wenn kein reguläres G* die aktuelle Whole-Gestalt-Hülle erfüllt, leitet die Runtime einen GW-006 `resource_limit`-Request ausschließlich aus:

- den aktuellen Budgetverletzungen der laufenden Gestalt und
- den im Capability-MetaLayer deklarierten `resource_relief`-Dimensionen

ab. Mehrdeutige Relief-Dimensionen werden nicht geraten.

### 2. Jede reguläre Mission-Gestalt besitzt einen MetaLayer-deklarierten Degradations-Einstieg

`rich_gpu`, `balanced_cpu` und `low_power.full` sind jeweils FULL-Einstiege in einen gültigen `FULL → DEGRADED → FALLBACK → MINIMAL → SAFE_STATE`-Pfad. Dadurch hängt kontrollierte Degradation nicht mehr davon ab, dass die Mission vorher zufällig `low_power.full` erreicht hat.

Ein abrupter Referenz-Stresstest beweist:

```text
rich_gpu
  ↓ abrupter GPU+CPU/Ressourcen-Kollaps
kein reguläres G*
  ↓ MetaLayer CPU relief
low_power.degraded
```

Es bleibt exakt **ein** Degradationsschritt pro Cycle Boundary.

### 3. Compact DNA ist wieder ein echtes Deployment-Artefakt

GW-015 kann mit `--artifact <registry.gwdna>` direkt aus einer vorkompilierten Compact DNA starten. Capability-YAML-Manifeste werden dann zur Laufzeit nicht benötigt. Ohne explizites Artifact bleibt Compile-on-run als Entwicklungsmodus verfügbar.

## Eingefrorene Grenzen

- Reconfiguration nur an Cycle Boundaries; kein Mid-Stage Hot Swap.
- Keine automatische Aufwärts-Recovery aus DEGRADED/FALLBACK/MINIMAL/SAFE_STATE.
- Keine physische RAM/CPU/Energie-Enforcement-Behauptung.
- Quality bleibt Runtime-Postcondition/Referenzwert und wird nicht zu GW-011 Qualification Authority.
- Mehrdeutige gleichzeitige Degradations-Ressourcen werden nicht automatisch priorisiert.

## Evidenz

- 209/209 Source-Tests grün.
- 209/209 Tests gegen separat installiertes Wheel grün.
- Source und Wheel reproduzieren Decision Fingerprint, Compact-DNA Fingerprint, Registry-Identität und byte-identische `.gwdna`.
- 9-Zyklen-Referenzzustand bleibt `1 → ... → 9`.
- Precompiled-only Lauf ohne Capability-YAML ist identisch zum Development-Lauf.
- Abrupter Collapse kann kontrolliert aus `rich_gpu` in die deklarierte Degradationsleiter eintreten.

## Nächste Architekturentscheidung

Die wichtigste verbleibende Lücke der laufenden Adaptation ist nun bewusst sichtbar: **Recovery/Hysterese**. Ein später wieder reichhaltiges Profil darf nicht unkontrolliert `MINIMAL → FULL` springen, aber ein dauerhaftes Verbleiben in SAFE_STATE ist ebenfalls keine allgemeine Lösung. Eine eigene Mission sollte Enter/Exit-Schwellen, Cooldown, Transition Cost, State Migration und Safety-Gates für Aufwärts-Recovery definieren.
