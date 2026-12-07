# Chef-Planer-Entscheidung – GW-003 v0.3.1

## Ausgangsbasis

Verbindliche technische Basis ist `Gestaltwandler_GW002_Chefplaner_v0.2.1` mit 9/9 grünen Tests.

## Entscheidung

GW-003 wird als **stage-lokaler Fallback innerhalb des bestehenden typisierten Capability Graphen** realisiert. Es entsteht kein zweites paralleles Runtime-System.

Die konzeptionelle Semantik bleibt `A ?? B`. Da Python keinen `??`-Operator überladen kann, wird in Python `A.fallback_to(B, when=...)` verwendet. Der Graph selbst speichert `operator = "??"` und beschreibt die Gestalt entsprechend.

Diese Entscheidung ist eine Implementierungsabbildung der bereits festgelegten Master-Architektur und **keine Änderung des Composition-Operator-Modells**.

## Ersatzfähigkeit

Ein Fallback ist nur zulässig, wenn Primary und Replacement denselben semantischen und typisierten Außenvertrag besitzen. Dadurch kann die Stage ersetzt werden, ohne ihre Nachbarn umzubauen.

## Registry-Entscheidung

Der eingefrorene Basisordner `config/capabilities` bleibt bei exakt vier Capabilities. Der GW-003-Demonstrator liegt separat unter `config/fallback_capabilities` und wird nur für den Fallback-Demonstrator zugeladen.

So bleiben die GW-001-/GW-002-Freeze-Kriterien unverändert reproduzierbar.

## Triggergrenze

Der komplette Master-Triggerwortschatz wird im Schema eingefroren. GW-003 führt jedoch **keinen globalen Situation Observer** ein.

- capability-interne Laufzeitfehler können bereits Trigger erzeugen,
- Capability-lokale Beobachtungen können `FallbackSignal` melden,
- automatische Environment-/Hardware-/Resource-Events als laufende Systembeobachtung bleiben GW-004 und späteren Situational-Core-Schritten vorbehalten.

## Nicht vorgezogen

- Runtime Situation Replanning,
- Canonical State Migration,
- Degradation Ladder,
- Safety Engine,
- Genesis.

## Ergebnis

GW-003 beweist erstmals real:

```text
selbe Pipeline-Aufgabe
+
selber Input
+
Primary fällt unter erlaubter Bedingung aus
↓
vertraglich gültige Replacement-Capability übernimmt
↓
Pipeline erfüllt das Ziel weiter
```


## Chef-Planer Freeze-Patch v0.3.1 – MetaLayer Policy Authority

Vor dem Freeze wurde eine Drift-Lücke geschlossen: Die Python-API `fallback_to(...)` darf den im MetaLayer deklarierten Fallback-Vertrag nicht erweitern oder auf ein anderes Replacement umbiegen.

Verbindliche Regel:

```text
MetaLayer = erlaubter Fallback-Rahmen
Capability Graph = konkrete Instanz innerhalb dieses Rahmens
```

Daraus folgt:

- das Replacement muss exakt dem in `fallback.capability` deklarierten Capability-ID entsprechen,
- Graph-Trigger müssen eine Teilmenge von `fallback.when` sein,
- der Graph darf eine Policy bewusst einschränken, aber nie erweitern,
- eine Capability ohne deklarierte Fallback-Policy darf nicht über die API heimlich einen Fallback erhalten.

Damit bleibt die zweite Informationsebene die autoritative maschinenlesbare Quelle für zulässige Ersatzbeziehungen, ohne spätere situationsabhängige Einschränkungen zu verhindern.
