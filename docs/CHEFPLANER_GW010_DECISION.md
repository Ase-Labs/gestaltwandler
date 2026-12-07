# Chef-Planer Entscheidung – GW-010

## Entscheidung

**GW-010 Experience Adaptation ist in Version 0.10.1 freigegeben und eingefroren.**

## Freeze-Korrekturen gegenüber v0.10.0

### 1. Experience Scope ist verpflichtend

Erfahrung darf nicht stillschweigend von einem Payload-Typ auf beliebige andere Workloads generalisieren. Jede Observation ist deshalb an einen kanonischen `ExperienceScope` gebunden.

Für den Demonstrator:

```text
workload_class    = demo.text.sample.v1
environment_class = local.python.v1
```

Profile, Kalibrierungen und Cache-Entscheidungen bleiben strikt innerhalb dieses Scopes.

### 2. Gestalt Cache besitzt keine Entscheidungsautorität

Der Cache ist nur ein verwerfbarer Hinweis. Bei jedem Zugriff wird die deterministische Rangfolge der aktuellen Kandidaten erneut berechnet. Ein manipuliertes, veraltetes oder malformed Cache-Artefakt darf `G*` nicht ändern.

## Autoritätsgrenzen

GW-010 darf ausschließlich eine bereits existierende Optimizer-Kostendimension (`storage_factor`) mit scoped, exact-artifact-bound Experience kalibrieren.

GW-010 darf **nicht**:

- Hard Constraints qualifizieren,
- Safety-Regeln verändern,
- Genesis Eligibility beeinflussen,
- externe GW-009 Qualification Evidence resolver-authoritativ machen,
- CapabilityMeta überschreiben,
- gemessene Laufzeit als Ersatz für deklarierte CPU-Kosten verwenden.

## Evidenz

- 128/128 Tests grün.
- 128/128 Tests auch gegen separat installiertes Wheel grün.
- echte sechs Läufe; Experience Store bleibt vom Cache getrennt.
- Situation B wechselt unter demselben Scope real von `compress.strong` auf `compress.fast`.
- Decision-Fingerprint Source↔Wheel identisch.
- Experience-Scope Source↔Wheel identisch.

## Nächste Architekturentscheidung

Die weiterhin offene Grenze aus GW-009 bleibt bestehen: **Qualification Evidence muss einen eigenen autoritativen Vertrauens-/Provenance-Vertrag erhalten, bevor `constraints_unverified` für qualifizierte Genesis-Capabilities sicher aufgelöst werden darf.**

Empfohlene nächste Mission: **GW-011 – Qualification Authority / Evidence Trust**.
