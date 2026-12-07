# GW-002 – Typed Capability Composition

## Mission

GW-002 baut direkt auf dem eingefrorenen GW-001 First Morph auf. Die Gestaltwahl bleibt situation-driven und deterministisch; neu ist, dass eine ausgewählte Kette erst dann zur ausführbaren Gestalt wird, wenn ihre Datenflussverträge typkompatibel sind.

## Neue Contract-Ebene

`provides` und `requires` bleiben die semantische Fähigkeitsbeschreibung für Resolver/Planning.

Zusätzlich besitzt jede Capability:

```yaml
input_ports:
  - name: data
    type: data.bytes.raw.v1
    runtime: bytes
output_ports:
  - name: compressed
    type: data.bytes.zlib.v1
    runtime: bytes
```

Die Ebenen werden nicht vermischt:

- `provides/requires`: **Welche Fähigkeit bzw. welches Ergebnis?**
- `input_ports/output_ports`: **Welche konkreten Daten dürfen über eine Graphkante fließen?**

## Formale Semantik von `A >> B` in GW-002

1. **Data Flow:** genau ein kompatibler Output-Port von A wird an genau einen Input-Port von B gebunden.
2. **Compatibility:** semantische Typ-ID muss exakt übereinstimmen; `runtime` muss ebenfalls passen oder explizit `any` sein.
3. **Control Flow:** B startet erst nach erfolgreichem Abschluss von A.
4. **Scheduling:** strikt links nach rechts.
5. **Error Semantics:** fail-stop. Kein Fallback in GW-002.
6. **State:** nur Payload-Weitergabe; Canonical State Migration bleibt spätere Mission.
7. **Timing:** B wird unmittelbar nach erfolgreicher Rückkehr von A ausführbar; Timeout-/Deadline-Semantik wird noch nicht eingeführt.
8. **Buffering:** eine In-Memory-Nutzlast pro Kante.
9. **Backpressure:** kein Streaming in GW-002, daher noch keine Queue-/Backpressure-Semantik.
10. **Transition Rule:** vollständige Port-Kompatibilitätsprüfung vor Materialisierung.
11. **Runtime Contract:** der grobe Python-Wertetyp jedes Capability-Outputs wird gegen den MetaLayer geprüft.

## Tatsächlicher Operator

`CapabilityPackage` und `TypedPipeline` implementieren Python `>>`:

```python
pipeline = source >> compressor >> sink
```

Eine ungültige Kette wie:

```python
source >> sink
```

wird abgelehnt, weil `data.bytes.raw.v1` nicht direkt an `data.bytes.zlib.v1` angeschlossen werden darf.

## Bewusste Grenze

GW-002 führt **nicht** ein:

- `??` Fallback Runtime – gehört zu GW-003,
- Runtime Situation Change – gehört zu GW-004,
- Canonical State Migration – gehört zu GW-005,
- Degradation Ladder – gehört zu GW-006,
- Safety Engine oder Capability Genesis.

Damit bleibt die Reihenfolge der Master-Projektakte erhalten.

## Erfolgskriterien GW-002

GW-002 gilt als erfüllt, wenn:

1. alle GW-001-Tests weiterhin grün sind,
2. alle vier Demonstrator-Capabilities typisierte Ports besitzen,
3. die gewählte Gestalt vor Ausführung als `TypedPipeline` validiert wird,
4. `A >> B` reale, maschinenlesbare Portbindungen erzeugt,
5. inkompatible Ketten vor Runtime-Ausführung abgewiesen werden,
6. Situation A weiterhin `compress.fast` wählt,
7. Situation B weiterhin `compress.strong` wählt,
8. beide Gestalten weiterhin real und verlustfrei ausgeführt werden,
9. die Runtime den deklarierten Output-Wertetyp überprüft,
10. `??`, State Migration und spätere Mechanismen nicht vorgezogen werden.


## Externe Runtime-Kontexteingaben (Freeze Patch v0.2.1)

Datenflussports und externe Ausführungskonfiguration bleiben getrennt. Eine Capability, die Werte wie `input_file` oder `output_file` aus dem Runtime-Kontext benötigt, muss diese als `context_inputs` deklarieren. Die Runtime prüft alle erforderlichen Kontextwerte vor der ersten Capability-Ausführung. Dadurch bleiben Capability-Verträge selbstbeschreibend und versteckte Runtime-Abhängigkeiten werden verhindert.
