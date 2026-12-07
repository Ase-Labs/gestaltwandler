# Chef-Planer Entscheidung – GW-007

## Entscheidung

**GW-007 WorkDNA / Agent Handoff ist in Version 0.7.1 freigegeben und eingefroren.**

## Freeze-Korrekturen gegenüber v0.7.0

1. `AgentHandoffPacket.identity` bindet nun neben `code_sha256` auch `meta_sha256` des vollständigen validierten Capability MetaLayers.
2. Der Context Catalog darf denselben physischen Pfad nicht über mehrere Required-Schlüssel doppelt laden.
3. Ein Required- und ein Irrelevant-Schlüssel dürfen nicht auf dieselbe physische Datei zeigen.

## Architekturgrund

WorkDNA darf nicht nur an den ausführbaren Code gebunden sein. Ein Agenten-Handoff muss die **exakte semantische Version der Capability** identifizieren. Änderungen an Ports, Ressourcenprofil, State-, Fallback- oder Degradationsvertrag müssen deshalb den Handoff-Beweiswert verändern, auch wenn die Implementierungsdatei unverändert bleibt.

## Evidenz

- 80/80 Tests grün.
- Handoff wird real aus der Registry erzeugt.
- Fingerprint ist deterministisch.
- Kontextdateien sind einzeln gehasht.
- Runtime-Auswahlmechanismen GW-001 bis GW-006 bleiben unverändert.

## Nächste Mission

**GW-008 – Capability Gap**
