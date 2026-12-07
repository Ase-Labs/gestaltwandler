# GW-003 – Fallback Morph

## Mission

GW-003 erweitert den typisierten Capability Graph um einen realen Ersatzpfad. Eine Capability darf eine andere Capability nur dann als Fallback verwenden, wenn sie vor der Ausführung als gültige Substitution nachgewiesen wurde.

Konzeptionell:

```text
A ?? B
```

Python-Repräsentation:

```python
A.fallback_to(B, when=(...))
```

Der Graph speichert weiterhin den Operator `??`.

## MetaLayer

Eine Primary-Capability kann deklarieren:

```yaml
fallback:
  capability: compress.fast
  when:
    - exception
    - timeout
```

Die Triggerliste ist schema-validiert und kann nur Werte aus der Master-Triggerfamilie enthalten.

## Substitutionsvertrag

`A ?? B` ist nur gültig, wenn:

```text
kind(A) == kind(B)
provides(A) == provides(B)
requires(A) == requires(B)
input_ports(A) == input_ports(B)
output_ports(A) == output_ports(B)
```

Damit bleibt die Fallback-Stage für Upstream und Downstream typtransparent.

Kontextabhängigkeiten dürfen unterschiedlich sein, werden aber für Primary **und** Replacement vor dem Start der Pipeline geprüft. So existiert kein Fallback, der erst im Fehlerfall als unausführbar entdeckt wird.

## Formale Operatorsemantik

### Data Flow

Der Upstream-Payload wird an A gegeben. Bis die Fallback-Stage erfolgreich beendet ist, bleibt derselbe Payload verfügbar. Wird B aktiviert, erhält B exakt diesen ursprünglichen Stage-Input.

### Control Flow

```text
INPUT
  ↓
A
  ├── success ─────────────→ OUTPUT
  │
  └── eligible trigger
          ↓
          B
          ├── success ─────→ OUTPUT
          └── failure ─────→ FallbackExhaustedError
```

### Scheduling

Strikt sequenziell. B darf niemals parallel zu A anlaufen.

### Error Semantics

Ein Primary-Fehler wird zunächst einem Trigger zugeordnet. Nur wenn dieser Trigger in `fallback.when` enthalten ist, darf B laufen. Andernfalls propagiert der Originalfehler.

Automatische Klassifikation in GW-003:

```text
TimeoutError            → timeout
RuntimeContractError    → dependency_failure
sonstige Exception      → exception
```

Capability-lokal erkannte Bedingungen können über `FallbackSignal` explizit bezeichnet werden.

### State Behaviour

GW-003 besitzt noch keinen Canonical State Transfer. Die Fallback-Stage erhält lediglich denselben unveränderten Input-Payload. State Migration bleibt GW-005.

### Timing

Ein von der Primary-Capability erzeugter `TimeoutError` ist ein gültiger Trigger. GW-003 führt noch keinen allgemeinen Deadline-/Watchdog-Scheduler ein.

### Buffering

Eine In-Memory-Nutzlast wird über die Dauer der Fallback-Stage gehalten, damit B im Fehlerfall denselben Input erhält.

### Backpressure

Kein Streaming, keine Queue und keine Backpressure-Regel in GW-003. Die GW-002-Grenze bleibt bestehen.

### Transition Rules

Vor Materialisierung werden geprüft:

1. Primary Contract,
2. Replacement Contract,
3. Substitutionsgleichheit,
4. `>>`-Eingang der Fallback-Stage,
5. `>>`-Ausgang der Fallback-Stage,
6. erforderliche Runtime-Kontextwerte für beide Varianten.

Erst danach darf die Gestalt ausgeführt werden.

## Demonstrator

Primary:

```text
compress.unstable_strong
```

Replacement:

```text
compress.fast
```

Beide liefern:

```text
data.bytes.zlib.v1
```

und verlangen:

```text
data.bytes.raw.v1
```

Ohne Fehler läuft die Primary-Capability. Bei deklarierter Exception oder Timeout wird `compress.fast` auf demselben Raw-Payload ausgeführt. Beide Wege bleiben verlustfrei.

## Freeze-Kriterien GW-003

GW-003 ist erfüllt, wenn:

1. alle 9 Tests der Chefplaner-v0.2.1 weiter bestehen,
2. `fallback` maschinenlesbar im MetaLayer deklariert ist,
3. der Triggerwortschatz schema-validiert ist,
4. `A ?? B` nur bei substituierbaren typisierten Verträgen aufgebaut werden kann,
5. die Fallback-Stage weiterhin normal über `>>` mit Upstream/Downstream komponierbar ist,
6. die Primary bei Erfolg allein ausgeführt wird,
7. eine reale Primary-Exception den deklarierten Replacement-Pfad aktiviert,
8. ein Timeout denselben Replacement-Pfad aktivieren kann,
9. ein nicht deklarierter Trigger **keinen** Fallback auslöst,
10. der Replacement-Pfad denselben ursprünglichen Input erhält,
11. Output-Contract und Datenintegrität nach Fallback erhalten bleiben,
12. Runtime-Kontextverträge für Primary und Replacement vorab geprüft werden,
13. Fallback-Aktivierungen als `FallbackEvent` sichtbar werden,
14. GW-004 Runtime Situation Change, GW-005 State Migration und GW-006 Degradation nicht vorgezogen werden.

## Stand

Alle Freeze-Kriterien werden durch die Implementierung und Tests von v0.3.1 abgedeckt.
