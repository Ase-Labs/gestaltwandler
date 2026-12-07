# Chef-Planer-Entscheidung – GW-002 v0.2.1

## Ausgangsbasis

Technische Basis ist unverändert **GW-001 Chef-Planer v0.1.1**. GW-002 ist darauf aufgebaut und ersetzt weder den situation-driven Resolver noch das deterministische Kostenmodell.

## Bewusste Architekturentscheidung innerhalb des bereits freigegebenen GW-002-Scope

Die bisher semantischen `provides/requires` werden **nicht** zu Datenports umgedeutet. Stattdessen erhält der bestehende Capability Contract zusätzlich konkrete `input_ports/output_ports`. Dadurch bleiben zwei Verantwortlichkeiten getrennt:

- `provides/requires` für Planner/Resolver und Fähigkeitsbedeutung,
- typisierte Ports für konkrete Graph-Kompatibilität und Runtime-Datenfluss.

Diese Trennung konkretisiert den bestehenden Master-Contract und verändert kein Kernprinzip.

## `>>` Freeze

GW-002 definiert ausschließlich die sequenzielle Komposition `A >> B`. Eine Kette wird vor Materialisierung vollständig auf Port-Kompatibilität geprüft. Laufzeit ist fail-stop, sequenziell und ohne Fallback.

## Nicht vorgezogen

- `??` bleibt GW-003 Fallback Morph.
- Runtime-Rekonfiguration bleibt GW-004.
- Canonical State Migration bleibt GW-005.
- Degradation Ladder bleibt GW-006.
- Safety, Genesis und Experience werden nicht vorgezogen.

Damit ist keine Rückfrage an den Chef-Planer wegen einer Richtungsänderung nötig: umgesetzt wurde genau der in der Projektakte freigegebene nächste Schritt.


## Freeze Patch v0.2.1

Vor dem Freeze wurde eine versteckte Abhängigkeit beseitigt: `data.source` und `store.data` bezogen `input_file` bzw. `output_file` aus dem Runtime-Kontext, ohne dies im MetaLayer zu deklarieren. Capability Meta besitzt deshalb jetzt `context_inputs`. Die Runtime validiert diese Anforderungen vollständig vor der ersten Capability-Ausführung. Das ist eine Contract-Vervollständigung, keine Richtungsänderung.
