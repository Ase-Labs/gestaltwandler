# GESTALTWANDLER – Master Project Core

## Leitidee

**Situationsbedingte Problemlösung durch Flexibilität der Software.**

Nicht für jede Situation ein vollständiges Programm vorhalten. Eine semantisch beschriebene Capability-Basis soll unter Berücksichtigung von Ziel, Situation und Ressourcen die zweckmäßige Softwaregestalt bilden.

## Nicht verhandelbare Kernprinzipien

1. Capability-first.
2. MetaLayer ist maschinenlesbar und an ausführbaren Code gekoppelt.
3. Goal beschreibt den gewünschten Effekt, nicht die konkrete Implementierung.
4. Reuse → Compose → Parameterize → Adapt → Substitute → Degrade → Generate.
5. Safety liegt außerhalb normaler Kostenoptimierung.
6. Bekannte Gestaltwahl soll deterministisch möglich sein.
7. WorkDNA bleibt am Capability-Artefakt gebunden.
8. Generative KI ist Erweiterungs-/Genesisorgan, nicht zwingender Runtime-Kern.

## GW-001 – First Morph

### Ziel

Gleiche Goal-Datei + gleiche Capability Registry + nur veränderte Ressourcensituation erzeugen automatisch eine andere gültige, ausführbare Softwaregestalt.

### Capabilities

- `data.source`
- `compress.fast`
- `compress.strong`
- `store.data`

### Situation A

CPU knapp, Speicher reichlich → `compress.fast`.

### Situation B

CPU reichlich, Speicher kritisch → `compress.strong`.

### Freeze-Kriterien

GW-001 ist abgeschlossen, wenn:

1. dieselbe Goal-Datei verwendet wird,
2. dieselbe Registry verwendet wird,
3. nur die Situation wechselt,
4. beide Situationen unterschiedliche Transform-Capabilities wählen,
5. beide Gestalten real ausgeführt werden,
6. Datenintegrität erhalten bleibt,
7. die Meta-Code-Bindung vor Ausführung validiert wird,
8. automatisierte Tests den First Morph reproduzierbar nachweisen.

## Nächste Mission

**GW-002 – Typed Capability Composition**

Fokus: typisierte Ports, echte Contract-Kompatibilität und formale Semantik des `>>`-Operators; danach kontrollierte Erweiterung um `||` und `??`.

## GW-002 – Typed Capability Composition

### Ziel

Eine durch Resolver und Kostenmodell gewählte Capability-Kette wird nur dann zu einer ausführbaren Gestalt, wenn ihre konkreten Datenports typkompatibel sind.

### Verbindliche Erweiterung

Jede Capability erhält `input_ports` und `output_ports` mit versionierter semantischer Typ-ID und grober Runtime-Form. `provides/requires` bleiben davon getrennt und behalten ihre semantische Planner-/Resolver-Aufgabe.

### `>>` in GW-002

`A >> B` erzeugt eine deterministische Portbindung, wenn genau ein kompatibles Portpaar existiert. Keine kompatible Bindung führt zu einem Composition Error; mehrere implizite Bindungen gelten als mehrdeutig und werden ebenfalls abgelehnt.

Die gesamte Pipeline wird vor Materialisierung validiert. Die Runtime führt die Kette danach strikt sequenziell aus und kontrolliert die deklarierte Runtime-Form der Ergebnisse.

### Freeze-Kriterien

1. GW-001 bleibt rückwärtskompatibel und vollständig grün.
2. Alle Demonstrator-Capabilities besitzen konkrete Portverträge.
3. `data.source >> compressor >> store.data` ist formal typkompatibel.
4. `data.source >> store.data` wird vor Ausführung abgewiesen.
5. Situation A/B erzeugen weiterhin unterschiedliche Gestalten.
6. Beide gültigen Gestalten werden real ausgeführt.
7. Porttypen bleiben maschinenlesbar im MetaLayer gebunden.
8. `??`, Runtime-Rekonfiguration und State Migration werden nicht vorgezogen.

## Nächste Mission

**GW-003 – Fallback Morph**

Fokus: formale `A ?? B`-Semantik mit klaren Auslösern, gültigen Ersatz-Capabilities und realer Fallback-Ausführung.

## GW-003 – Fallback Morph

### Ziel

Eine typkompatible Primary-Capability kann bei einem klar deklarierten Laufzeitereignis durch eine bereits bekannte, vertraglich gültige Ersatz-Capability übernommen werden, ohne die Pipeline neu zu bauen.

### `A ?? B` in GW-003

`A ?? B` ist nur gültig, wenn A und B denselben semantischen Capability-Vertrag und identische typisierte Datenports besitzen. A wird immer zuerst ausgeführt. B wird nur aktiviert, wenn der erkannte Trigger in der MetaLayer-Fallback-Regel der Primary-Capability erlaubt ist.

Der ursprüngliche Stage-Input bleibt bis zum erfolgreichen Abschluss der Fallback-Stage verfügbar und wird im Fallback-Fall unverändert an B übergeben.

### Trigger

Verbindlicher Wortschatz:

```text
exception
timeout
quality_below
hardware_loss
resource_limit
confidence_below
environment_change
dependency_failure
```

GW-003 klassifiziert Capability-Laufzeitfehler und erlaubt Capability-lokale explizite Signale. Eine globale automatische Situationserkennung oder Replanung wird nicht vorgezogen.

### Freeze-Kriterien

1. GW-001 und GW-002 bleiben vollständig grün.
2. Fallback-Beziehungen sind maschinenlesbar im MetaLayer gebunden.
3. Nur typisierte, semantisch substituierbare Capabilities dürfen `??` bilden.
4. Nicht deklarierte Trigger aktivieren keinen Ersatz.
5. Primary-Erfolg führt zu keinem Fallback.
6. Deklarierte Exception aktiviert den Replacement-Pfad real.
7. Deklarierter Timeout aktiviert den Replacement-Pfad real.
8. Der Replacement-Pfad erhält denselben Stage-Input.
9. Datenintegrität und Output-Contract bleiben erhalten.
10. Runtime-Kontextabhängigkeiten beider Varianten werden vor Ausführung geprüft.
11. GW-004 Situation Change, GW-005 State Migration und GW-006 Degradation werden nicht vorgezogen.

## Nächste Mission

**GW-004 – Runtime Situation Change**

Fokus: relevante Situation Events während der Laufzeit erkennen und kontrolliert eine neue gültige Gestalt auswählen, ohne den deterministischen Kern oder die bisherigen Freeze-Verträge aufzubrechen.

## GW-004 – Runtime Situation Change

### Ziel

Ein laufender Gestaltwandler-Controller behält dasselbe Goal und dieselbe Registry, reagiert aber auf externe Situation-Snapshots. Eine echte Situationsänderung führt zu deterministischer Neuauflösung und Neubewertung. Nur wenn sich die ausgewählte konkrete Gestalt ändert, entsteht ein Reconfiguration Event.

### Verbindliche Semantik

- identischer Situation Snapshot → kein Replanning,
- geänderter Snapshot → `SituationEvent`,
- exakte geänderte Pfade werden protokolliert,
- bei Änderung werden Resolver **und** Composer erneut ausgeführt,
- Replanning darf ohne Gestaltwechsel enden,
- Gestaltwechsel erzeugt `ReconfigurationEvent`,
- Wechsel erfolgt nur an Cycle Boundaries,
- jede Cycle-Gestalt wird real ausgeführt,
- Goal und Registry bleiben über den gesamten Run unverändert autoritativ,
- State Migration wird nicht vorgezogen.

### Freeze-Kriterien

1. GW-001 bis GW-003 bleiben grün.
2. Erster Snapshot erzeugt eine gültige Anfangsgestalt.
3. Identischer Snapshot erzeugt weder SituationEvent noch Replanning.
4. Geänderter Snapshot erzeugt ein auditierbares SituationEvent.
5. Eine Situationänderung kann Replanning ohne Morph erzeugen.
6. A→B erzeugt Fast→Strong.
7. A→B→A erzeugt Fast→Strong→Fast.
8. Jede Cycle-Ausgabe ist real und verlustfrei.
9. Resolver + Composer werden bei echten Situationänderungen neu ausgeführt.
10. Kein Mid-Stage Hot-Swap oder State Migration wird behauptet.

## Nächste Mission

**GW-005 – State Migration**

Fokus: Zustand zwischen Gestalten kontrolliert über kanonische Zustandsrepräsentationen übertragen, ohne die GW-004 Cycle-Boundary-Semantik zu verwischen.

## GW-005 – State Migration

### Ziel

Wenn eine GW-004-Situationsänderung an einer definierten Cycle Boundary eine andere Gestalt auswählt, soll deklarierter interner Capability-Zustand kontrolliert erhalten bleiben, statt beim Wechsel still verworfen oder neu initialisiert zu werden.

### Verbindliche Semantik

```text
alte Capability beendet Cycle
        ↓
export_state()
        ↓
Canonical State
        ↓
bei kompatiblem Typ direkt
oder
explizite State Transformer Capability
        ↓
import_state()
        ↓
neue Capability startet nächsten Cycle
```

- Die GW-004 Cycle Boundary bleibt unverändert autoritativ.
- Kein State Transfer findet während einer laufenden Capability statt.
- State ist optional und wird ausschließlich über den Capability MetaLayer deklariert.
- `state.exports` bestimmt, welchen kanonischen Zustand eine Capability veröffentlichen darf.
- `state.imports` bestimmt, welche kanonischen Zustände sie akzeptieren darf.
- Jeder referenzierte Canonical-State-Typ besitzt im Capability MetaLayer ein maschinenlesbares Payload-Schema.
- Export und Import werden vor Annahme des Zustands gegen dieses Schema geprüft.
- Der State-Digest bindet Typ, Payload und Ursprungs-Capability.
- Der Runtime-Graph darf keine nicht deklarierte State Policy hinzufügen.
- GW-005 erlaubt höchstens einen kanonischen Exporttyp pro Capability; dies ist eine Missionsbegrenzung, keine allgemeine Endarchitektur.
- Direkt kompatibler kanonischer Zustand wird ohne Transformer importiert.
- Inkompatible Zustandsversionen benötigen eine explizite `state_transformer` Capability.
- State Transformer sind echte `CapabilityPackage`s mit typisierten Mapping-Ports, WorkDNA/MetaLayer und Code-Hash-Bindung.
- GW-005 routet Transformer deterministisch nur über einen Hop.
- Fehlender oder mehrdeutiger Migrationspfad stoppt die Reconfiguration vor Ausführung der Ziel-Capability.
- Eine deklarierte stateful Quell-Capability darf nicht ohne `StateMigrationManager` still auf eine andere Gestalt wechseln.
- Erfolgreiche Migration erzeugt ein auditierbares `StateMigrationEvent`.

### Demonstrator

```text
Situation A
CompressFastStateful
Canonical State: compression.progress.v1
cycles = 1
        ↓
Situation B
State Transformer v1 → v2
        ↓
CompressStrongStateful
cycles_completed = 2
        ↓
Situation A
State Transformer v2 → v1
        ↓
CompressFastStateful
cycles = 3
```

Die Ausführung bleibt gleichzeitig real und verlustfrei:

```text
5514 → 3374 → 5514 Bytes
```

### Freeze-Kriterien für Chef-Planer-Review

1. Alle 33 Tests des GW-004 Chef-Planer v0.4.1 Stamms bleiben grün.
2. Stateless Capabilities bleiben ohne State Contract vollständig rückwärtskompatibel.
3. State Export/Import ist durch den MetaLayer autoritativ begrenzt.
4. Versteckte State-Typen können nicht über die öffentliche API importiert/exportiert werden.
5. A→B migriert echten Zustand vor Ausführung von B.
6. B→A migriert den fortgeschriebenen Zustand zurück.
7. Der Zustandszähler verläuft über A→B→A monoton 1→2→3 und startet nicht neu.
8. State Transformer sind hash-gebundene, typisierte Capabilities.
9. Fehlender Transformer blockiert die Reconfiguration vor Ausführung des Ziels.
10. Fehlender Migration Manager darf bei stateful Morph keinen stillen Reset verursachen.
11. Keine Reconfiguration erzeugt auch kein künstliches StateMigrationEvent.
12. Datenintegrität bleibt über alle Zyklen erhalten.
13. Kein Mid-Stage Hot-Swap, keine Hysterese und keine Degradation werden vorgezogen.

### Implementierungsstand v0.5.1

```text
33 Parent-Tests
+14 GW-005 Tests
=47 passed
```

Status: **FREIGEGEBEN – verbindliche Stammversion GW-005 Chef-Planer v0.5.1.**

## Nächste Mission nach Freigabe

**GW-006 – Degradation Ladder**

Fokus: kontrollierte Abstufung `FULL → DEGRADED → FALLBACK → MINIMAL → SAFE STATE`, ohne State Migration, Fallback und situationsgetriebene Reconfiguration semantisch zu vermischen.

## GW-006 – Degradation Ladder

### Ziel

Wenn eine Capability/Gestalt ihr aktuelles Betriebsniveau nicht halten soll oder kann, muss der Abstieg kontrolliert, nachvollziehbar und durch den MetaLayer begrenzt erfolgen, statt beliebige Ersatzlogik in die Runtime einzubauen.

### Verbindliche Reihenfolge

```text
FULL
  ↓
DEGRADED
  ↓
FALLBACK
  ↓
MINIMAL
  ↓
SAFE_STATE
```

### Semantische Trennung

- GW-003 `A ?? B` bleibt lokaler Capability-Fallback nach einem deklarierten Fehlertrigger.
- GW-004 bleibt äußere Situation → Resolver → Composer → neue Gestalt.
- GW-005 bleibt zustandserhaltender Wechsel über Canonical State.
- GW-006 ist eine eigenständige, abwärts gerichtete Betriebsniveau-Policy.
- Die GW-006-Stufe `FALLBACK` ist kein `FallbackStage` und erzeugt kein `??`.

### MetaLayer Authority

Jede an der Ladder beteiligte Capability deklariert:

```yaml
degradation:
  level: full
  next_capability: compress.degraded
  when:
    - resource_limit
```

Der Runtime-Graph darf:

- nur zum deklarierten nächsten Ziel wechseln,
- nur einen für die aktuelle Capability deklarierten Trigger verwenden,
- nicht springen,
- nicht aufwärts wechseln,
- keine Capability ohne Degradation-Meta heimlich in eine Ladder aufnehmen.

SAFE_STATE ist terminal.

### Contract-Regel

Benachbarte Degradationsstufen müssen für GW-006 denselben äußeren Capability-Vertrag besitzen:

- `kind`,
- `provides`,
- `requires`,
- typisierte Input Ports,
- typisierte Output Ports,
- Runtime Context Inputs.

Damit bleibt der umgebende Capability Graph stabil, während sich das interne Betriebsniveau ändert.

### Cycle Boundary

Der Abstieg erfolgt nur nach Abschluss eines Cycles. Kein Mid-Stage-Hot-Swap wird behauptet.

### State

Ist die Quell-Capability stateful, wird der unveränderte GW-005 `StateMigrationManager` vor Ausführung des Zieltiers verwendet. Ohne Migration Manager darf kein stiller State Reset stattfinden.

### Demonstrator

```text
DataSource
   >>
CompressFull
   ↓ resource_limit
CompressDegraded
   ↓ resource_limit
CompressFallbackTier
   ↓ resource_limit
CompressMinimal
   ↓ resource_limit
CompressSafeState
   >>
StoreData
```

Reale Ausgaben des mitgelieferten Samples:

```text
FULL        3374 bytes
DEGRADED    3858 bytes
FALLBACK    4368 bytes
MINIMAL     5514 bytes
SAFE_STATE  133021 bytes
```

Alle fünf Ergebnisse sind verlustfrei rückführbar.

### Freeze-Kriterien für Chef-Planer-Review

1. Alle 47 Tests von GW-005 Chef-Planer v0.5.1 bleiben grün.
2. Eine vollständige fünfstufige Ladder wird ausschließlich aus MetaLayer-Deklarationen aufgebaut.
3. Der Runtime-Aufrufer kann kein alternatives Ziel einschleusen.
4. Undeklarierte Trigger werden blockiert.
5. Level-Sprünge und Reordering werden blockiert.
6. Contract-Drift zwischen benachbarten Stufen wird blockiert.
7. Ohne Trigger bleibt die Stufe unverändert und erzeugt kein künstliches Event.
8. FULL → DEGRADED → FALLBACK → MINIMAL → SAFE_STATE wird real ausgeführt.
9. Alle Demonstrator-Ausgaben bleiben verlustfrei.
10. Die FALLBACK-Ladderstufe erzeugt keinen GW-003 `FallbackEvent` und kein `??`.
11. SAFE_STATE ist terminal.
12. Stateful Degradation verwendet GW-005 State Migration.
13. Ohne StateMigrationManager darf stateful Degradation keinen stillen Reset durchführen.
14. Keine Goal-Relaxation, Hysterese, Recovery oder globale Safety-Engine wird vorgezogen.

### Implementierungsstand v0.6.1

```text
47 Parent-Tests
+14 GW-006 Tests
+5 Chef-Planer Freeze-Tests
=66 passed
```

### Chef-Planer Freeze-Patch v0.6.1

Zusätzlich verbindlich:

1. **Hard Invariants dürfen durch Degradation nicht abgeschwächt werden.**
   Für jede benachbarte Stufe gilt:

   `source.invariants ⊆ target.invariants`

2. **`resource_limit` ist nicht mehr dimensionslos.**
   Eine Degradationsanforderung muss die betroffene Ressource benennen.

3. Der MetaLayer deklariert mit `resource_relief`, welche Ressource der nächste Schritt tatsächlich entlasten soll.

4. Die Ladder validiert die Behauptung gegen das Ressourcenprofil:
   - CPU-Relief muss `cpu_cost` senken.
   - Storage-Relief muss `storage_factor` senken.

5. Der ausgelieferte Kompressions-Demonstrator deklariert ausschließlich CPU-Relief.
   Ein Storage-Limit darf diese Ladder daher nicht abwärts treiben, weil schwächere Kompression mehr Speicher benötigt.

Status: **FREIGEGEBEN – verbindliche Stammversion GW-006 Chef-Planer v0.6.1.**

## Nächste Mission nach Freigabe

**GW-007 – WorkDNA Agent Handoff**

Fokus: entwicklungsbezogener Capability-Kontext, Rollenübergabe und gezieltes Context Loading auf Basis der bereits am Artefakt gebundenen WorkDNA, ohne Runtime-Meta und Development-Meta semantisch zu vermischen.

## GW-007 – WorkDNA Agent Handoff

### Ziel

Entwicklungswissen, das bereits am Capability-Artefakt gebunden ist, wird erstmals maschinenlesbar für eine gezielte Rollenübergabe und minimales Context Loading verwendet.

### Verbindliche Semantik dieser Mission

Die bestehenden WorkDNA-v0-Felder bleiben erhalten:

```text
purpose
owner
status
architecture_reference
current_work
invariants
```

GW-007 ergänzt ausschließlich:

```text
handoff.next_role
handoff.task
context.required[]
context.irrelevant[]
```

Es entsteht **kein zweiter konkurrierender WorkDNA-Baum**.

Runtime-Meta und Development-Meta bleiben semantisch getrennt. Resolver, Composer, Kostenmodell, Fallback, State Migration und Degradation verwenden die GW-007-Handoffdaten nicht für Gestaltentscheidungen.

### MetaLayer Authority

Eine Agentenübergabe darf Rolle, Aufgabe, Invarianten oder Kontext nicht außerhalb des Capability-MetaLayers erfinden.

Capabilities ohne deklarierte `handoff` + `context` Policy können keinen versteckten Python-seitigen Handoff erhalten.

### Context Loading

Semantische Context Keys werden über einen separaten Development Context Catalog auf projektlokale Textressourcen aufgelöst.

Nur `context.required` wird geladen. `context.irrelevant` wird ausdrücklich nicht geladen.

Jede geladene Ressource wird per SHA-256 an das Handoff-Paket gebunden. Pfade außerhalb des Projektstamms und fehlende Pflichtkontexte werden abgelehnt.

### AgentHandoffPacket

Das deterministische Paket enthält:

```text
Capability Identity
Capability Version
Code SHA-256
Purpose
Owner
Status
Architecture Reference
Current Work
Hard Invariants
Next Role
Task
Required Context
Irrelevant Context
Loaded Context + SHA-256
Packet Fingerprint
```

Es enthält absichtlich keinen Zeitstempel, damit identischer Meta-/Context-Stand denselben Fingerprint erzeugt.

### Freeze-Kandidaten

1. Alle 66 GW-006-Freeze-Tests bleiben grün.
2. Handoff und Context müssen gemeinsam deklariert werden.
3. Ein Agent-Handoff benötigt mindestens ein Hard Invariant.
4. Required und Irrelevant Context dürfen sich nicht überschneiden.
5. Rolle und Aufgabe stammen ausschließlich aus dem Capability-MetaLayer.
6. Capabilities ohne Handoff-Meta können keinen versteckten Handoff erhalten.
7. Nur Required Context wird geladen.
8. Fehlender Required Context blockiert den Handoff.
9. Context Loading darf den Projektstamm nicht verlassen.
10. Jede Context-Ressource ist SHA-256-gebunden.
11. Das Handoff-Paket ist deterministisch; geänderter Kontext ändert seinen Fingerprint.

Status: **CHEF-PLANER FREIGEGEBEN / FROZEN v0.7.1**.

## Nächste Mission nach Freigabe

**GW-008 – Capability Gap**

Fokus: erstmals deterministisch erkennen und maschinenlesbar beschreiben, dass für ein Goal unter den aktuellen Constraints keine gültige Gestalt aus der vorhandenen Capability-Basis existiert – ohne bereits Capability Genesis vorwegzunehmen.


---

## GW-007-FREEZE-v0.7.1

Chef-Planer-Freigabe: WorkDNA / Agent Handoff ist mit vollständiger Capability-MetaLayer-Bindung und alias-sicherer Kontextselektion eingefroren. Teststand: **80/80**. Nächste Mission: **GW-008 – Capability Gap**.

---

## GW-008 – Capability Gap implementation candidate v0.8.0 (superseded by Chef-Planer freeze v0.8.1)

Status: **HISTORICAL CANDIDATE v0.8.0 – SUPERSEDED BY CHEF-PLANER v0.8.1**.

### Implemented vertical slice

GW-008 now deterministically expands an outcome-oriented Goal into an abstract capability requirement and proves whether the exact current Registry contains a compatible provider.

The demonstrator:

```text
terrain_assessed
      ↓
terrain_classification
      ↓
Registry retrieval
      ↓
no provider
      ↓
Capability Gap
```

The Gap is machine-readable and includes the missing semantic/typed contract, hard Goal constraints, current Situation, exact Registry identity and exact requirement-knowledge identity.

### Authority and honesty rules

- Goal continues to describe an outcome, not an implementation.
- Requirement expansion is explicit deterministic planner knowledge.
- Unknown outcomes are not guessed into fake gaps.
- A provider with an incompatible typed contract does not satisfy the requirement.
- Constraints that the frozen CapabilityMeta cannot prove are marked `constraints_unverified` rather than assumed true.
- GW-008 does not silently extend the Capability Contract.
- GW-008 does not generate, assimilate, register, or execute a new Capability.

### Test evidence

**Historical v0.8.0 evidence:** 91/91 passed. Current v0.8.1 freeze: **95/95 passed**.

### Next mission after Chef-Planer approval

**GW-009 – Capability Genesis**.


---

## GW-008-FREEZE-v0.8.1

Chef-Planer-Freigabe: Capability Gap ist eingefroren. Der Gap-Nachweis ist zusätzlich an den vollständigen validierten Goal-Hash (`goal_sha256`) gebunden. Negative Ergebnisse sind nach Auflösungsart klassifiziert; nur `no_provider → capability_missing` trägt `genesis_eligible=true`. `contract_incompatible` bleibt ein Adapt-/Planungsfall, `constraints_unverified` ein MetaLayer-/Qualifikationsfall. Teststand: **95/95**.

Nächste Mission: **GW-009 – Capability Genesis**, ausschließlich aus einem exakten GW-008-Gap mit `genesis_eligible=true`.

---

## GW-009 – Capability Genesis implementation candidate v0.9.0 (superseded by Chef-Planer v0.9.1)

Status: **HISTORICAL CANDIDATE v0.9.0 – SUPERSEDED BY CHEF-PLANER v0.9.1**.

### Mission

GW-009 may consume only a GW-008 Gap with the exact frozen disposition:

```text
no_provider
→ capability_missing
→ genesis_eligible = true
```

The implementation adds this bounded sequence:

```text
Verified Capability Gap
        ↓
Genesis Specification
        ↓
Genesis Work Order
        ↓
Implementation Backend
        ↓
Generated Candidate
        ↓
Isolation + Qualification
        ↓
Assimilation
        ↓
Registry Update
```

### Frozen-lineage protection

Before generation, the original Gap fingerprint and its complete Goal, Situation, Registry and Requirement-Knowledge identities are revalidated. Registry drift invalidates the Gap. Existing providers block duplicate assimilation.

### Real vertical slice

The `terrain_classification` no-provider Gap generates an executable offline CPU reference candidate with the exact typed contract from GW-008. The candidate passes a process-isolated 10-sample qualification suite at measured quality `1.0` against required `0.8`, is assimilated into a new Registry state, and is then loadable/executable through the existing Registry loader.

### Honest post-condition

GW-009 does not silently extend the frozen CapabilityMeta eligibility model. Therefore the original `no_provider` Gap is closed, while GW-008 post-analysis of the same hard-constrained Goal becomes `constraints_unverified` until the Chef-Planer decides how qualification evidence becomes authoritative MetaLayer data.

### Test evidence

Historical v0.9.0: **108/108 passed**. Current v0.9.1 freeze: **113/113 passed**.

### Open architecture decision

A later freeze must decide whether/how qualification evidence, provenance, reproducibility and trust become part of Capability Meta and resolver eligibility. This is intentionally not decided inside the GW-009 implementation candidate.



---

## GW-009-FREEZE-v0.9.1

Chef-Planer-Freigabe: Capability Genesis ist eingefroren. The frozen GW-008 entrance gate remains unchanged. Genesis qualification is now bound to exact source, manifest, qualification suite and qualification policy. Offline/CPU-only evidence is explicitly scoped to the deterministic `pure_python_closed_world_v1` profile rather than presented as an OS/hardware sandbox. Assimilation is transactional: candidate admission and post-analysis run against a staging Registry; the authoritative Registry changes only after all admission gates succeed. Teststand: **113/113**.

Open next architecture decision: a dedicated qualification/evidence contract that can become resolver-authoritative without silently weakening provenance, reproducibility, trust or expiry semantics.

---

## GW-010 – Experience Adaptation implementation candidate v0.10.0

Status: reviewed by Chef-Planer and superseded by freeze v0.15.1.

Parent: **GW-009 Chef-Planer v0.9.1**.

### Mission

GW-010 implements the Master-Project Experience layer while preserving the frozen separation between historical Experience and disposable Gestalt Cache.

```text
Situation + Goal + Gestalt execution
        ↓
actual runtime observations
        ↓
Experience Store
        ↓
Observed Profiles
        ↓
Meta Calibration sidecar
        ↓
experience-aware ranking of existing candidates
```

### Scope

- append-only Experience Records
- observed transform input/output ratios
- observed execution duration
- externally assessed per-Capability quality evidence
- aggregate mean/p95/peak profiles
- exact artifact-bound Meta Calibration
- conservative p95 calibration of the existing `storage_factor` dimension
- disposable Gestalt Cache

### Authority boundary

GW-010 does **not** use observed quality to satisfy hard Goal constraints, Safety, Genesis eligibility, or the unresolved GW-009 qualification-evidence authority problem. CapabilityMeta remains unchanged. Measured duration is not dimensionally substituted for declared `cpu_cost`.

### Real proof

Six real lossless executions of the frozen compression demonstrator produce observed profiles. Under Situation B, declared early resource estimates select `compress.strong`; experience-calibrated storage ratios select `compress.fast`. This is a real decision change derived from execution history, not a manifest edit.

### Test evidence

**124/124 passed** = 113 frozen lineage tests + 11 GW-010 tests.

### Explicit review boundary

The current calibration is exact-artifact-bound but not yet workload/data-class-bound. The demonstrator uses the same payload family; no generalization to arbitrary future payloads is claimed. A Chef-Planer freeze may add an explicit experience-scope model before production generalization.


---

## GW-010-FREEZE-v0.10.1

Chef-Planer-Freigabe: Experience Adaptation ist eingefroren. Gegenüber dem v0.10.0-Kandidaten ist jede Experience-/Calibration-Verwendung nun explizit an einen kanonischen Workload-/Environment-Scope gebunden; scope-fremde Erfahrung darf nicht in die Kostenentscheidung einfließen. Der Gestalt Cache ist nicht autoritativ und darf durch Stale/Tamper/Malformed-Inhalte niemals den deterministisch berechneten Gewinner verändern. CapabilityMeta, Safety, hard constraints, Resolver-Qualification, Genesis Eligibility und deklarierte CPU-Kosten bleiben unverändert. Teststand: **128/128** gegen Source und separat installiertes Wheel.

Nächste empfohlene Mission: **GW-011 – Qualification Authority / Evidence Trust**.

---

## GW-011 – Qualification Authority / Evidence Trust implementation candidate v0.11.0

Status: **READY FOR CHEF-PLANER REVIEW – NOT SELF-FROZEN**.

Parent: **GW-010 Chef-Planer v0.10.1**.

### Mission

Close the qualification-authority boundary intentionally left open by GW-009
and preserved by GW-010. Qualification Evidence may become resolver-authoritative
only through explicit provenance, exact policy/suite/profile identity, bounded
validity, revocation and fresh re-qualification semantics.

### Architecture

GW-011 does not rewrite frozen `CapabilityMeta` or GW-008. It adds an authority
overlay that can resolve only `constraints_unverified` qualification gaps.
`no_provider` and `contract_incompatible` remain outside its power.

```text
GW-009 Evidence v2
      +
fresh Qualification Run Observation
      +
Authority Policy
      +
Authority Grant Store
      +
Revocation Registry
      +
explicit Evaluation Context
      ↓
QualificationAuthorityResolver
      ↓
SATISFIED or unresolved qualification gap
```

### Real proof

The assimilated terrain capability remains `constraints_unverified` under the
frozen GW-008 detector alone. Under the exact trusted GW-011 profile and a valid,
non-revoked grant, the same requirement becomes **SATISFIED**. At grant expiry it
returns to unresolved state with `requalification_required=true`.

### Re-Qualification

Because GW-009 Evidence v2 is intentionally reproducible, freshness is modeled
separately. A `QualificationRunObservation` records a fresh actual rerun and has
its own performed-at/run identity. Authority policy limits observation age at
grant issuance, preventing date-only renewal of stale evidence.

### Test evidence

**144/144 passed** = 128 frozen lineage tests + 16 GW-011 authority tests.
The same 144/144 pass against a separately installed wheel, with an identical
authority decision fingerprint.

### Security scope

The reference authority uses explicitly trusted local policy/store/revocation
artifacts. It establishes semantic authority inside the current trusted runtime,
not public-key/remote-attestation security against a hostile host.

---

## GW-011-FREEZE-v0.11.1

Chef-Planer-Freigabe: Qualification Authority ist eingefroren. Gegenüber dem v0.11.0-Kandidaten ist Resolver-Zeit nicht mehr caller-autoritativ; Authority-Entscheidungen verwenden eine vertrauenswürdige Clock. Re-Qualification wird innerhalb des Issuer-Pfads tatsächlich erneut ausgeführt, statt eine extern konstruierbare Observation zu akzeptieren. Trust gilt nur für exakte Suite+Qualification-Policy+Execution-Profile-Tupel und ist zusätzlich an `QualificationScope(workload_class, environment_class)` gebunden. Der Issuer akzeptiert nur Assimilation Receipts, die den ursprünglichen `no_provider`-Gap geschlossen haben und exakt bei `constraints_unverified` enden. Teststand: **148/148** gegen Source und separat installiertes Wheel.

Nächste empfohlene Mission: **GW-012 – Compact DNA / Meta Compiler**.

---

# GW-012-FREEZE-v0.12.1

Chef-Planer-Freigabe: Compact DNA / Meta Compiler is frozen. The rich validated MetaLayer remains the authoring source of truth; `.gwdna` is a deterministic derivative runtime representation preserving exact Registry identity, full per-Capability Meta SHA and frozen code identities. Compared with candidate v0.12.0, provider lookup and candidate ranking are now metadata-only: implementation code is imported only for an actually executed/state-accessed stage. Losing candidates remain unloaded. Reference compaction: 3040→1314 bytes for four capabilities and 12646→3461 bytes for thirteen capabilities. First Morph behavior remains byte-identical. Test state: **160/160** against source and separately installed wheel. Shared executable-code extraction and paged/lazy MetaLayer decoding remain separate future architecture decisions.

---

## GW-013-FREEZE-v0.13.1

Chef-Planer-Freigabe: The first integrated closed-world Robotics Demonstrator is frozen. GW-013 composes fallback, situation morphing, canonical state migration, degradation, Gap/Genesis, scoped Experience, Qualification Authority and Compact DNA in one nine-cycle mission. Compared with candidate v0.13.0, every real robotics Situation change now re-runs the Resolver before recomposition (preserving the GW-004 freeze), and all low-power degradation Capabilities that declare `obstacle_aware_motion` now behaviorally react to close obstacles. No generic core contract was widened. Reference state remains continuous through cycle 9 and ends in robot-domain SAFE_STATE at 0.00 m/s. Test state: **173/173** against source and separately installed wheel.

GW-013 remains a software simulation, not a physical safety or sensor-accuracy claim.

Next mission is a Chef-Planer roadmap decision.

---

## GW-014 – Edge Demonstrator implementation candidate v0.14.0

Status: reviewed by Chef-Planer and superseded by freeze v0.14.1.

The candidate demonstrated same Goal + same input + same Compact DNA selecting different forms on HIGH and LOW Edge target profiles. Chef-Planer review identified two architecture gaps: analysis-only budget accounting and unauthorized use of Edge-sidecar quality as a hard Goal-quality proof.

---

## GW-014-FREEZE-v0.14.1

Chef-Planer-Freigabe: The Edge Demonstrator is frozen. Deployment budgets now apply to the complete sequential `source >> selected analysis >> sink` Gestalt using explicit aggregation semantics (RAM=max stage peak, resident storage=sum, CPU=max stage peak, energy=sum, hardware/network requirements=OR). The Edge sidecar's `expected_quality_estimate` is ranking-only and cannot become hard-constraint or GW-011 Qualification Authority. Goal `quality.minimum` is enforced as a runtime reference postcondition; Goal `offline=true` cannot be weakened by a permissive hardware profile. The Edge domain mapping accepts only `edge_analysis_completed` and refuses unrelated Goals. The generic CapabilityMeta and all earlier authority/runtime contracts remain unchanged. Compact DNA remains metadata-first/deferred-executable. Reference result: HIGH→`edge.analysis.rich_gpu`, LOW→`edge.analysis.minimal_cpu`. Test state: **192/192**.

GW-014 remains a deterministic software/deployment-planning demonstrator, not a claim of physical RAM/power enforcement, real GPU execution, hardware attestation, or production quality qualification.

Recommended next mission: **GW-015 – Mission Scenario / Mission Adaptive Runtime**.

---

## GW-015 – Mission Adaptive Runtime implementation candidate v0.15.0 (superseded)

Status: reviewed by Chef-Planer and superseded by freeze v0.15.1.

Parent: **GW-014 Chef-Planer v0.14.1**.

GW-015 converts the static Edge HIGH/LOW proof into one running nine-cycle mission. Every mission snapshot re-runs metadata-only resolution and complete-Gestalt budget evaluation. Regular candidates are chosen first; only when none fits may the current MetaLayer-authoritative GW-006 ladder descend exactly one step. Any changed stateful analysis receives GW-005 canonical state before execution. The frozen GW-014 Goal-quality postcondition and exact MetaHash-bound budget semantics remain unchanged.

Reference path:

```text
rich_gpu
→ balanced_cpu
→ low_power.full
→ low_power.full
→ low_power.full
→ low_power.degraded
→ low_power.fallback
→ low_power.minimal
→ safe_state
```

The reference state remains continuous `1 → ... → 9`. Communication loss and unexpected observation both trigger re-resolution without forcing a morph when the current Gestalt remains valid. Upward recovery from a degradation tier is intentionally not introduced and remains a future architecture decision.

Test state of submitted candidate: **205/205 source tests** = 192 frozen lineage + 13 GW-015 tests.


---

## GW-015-FREEZE-v0.15.1

Chef-Planer-Freigabe: Mission Adaptive Runtime is frozen. The mission reference is now situation-oriented only and may not pre-script `degradation_request` actions. When normal resolution has no feasible G*, degradation is derived deterministically from the current complete-Gestalt budget violations plus the current Capability MetaLayer's declared `resource_relief`; ambiguous multi-resource relief is rejected rather than guessed. Every regular mission analysis (`rich_gpu`, `balanced_cpu`, `low_power.full`) is a validated FULL entry into a MetaLayer-authoritative path terminating in SAFE_STATE, eliminating v0.15.0 path dependence under abrupt resource collapse while retaining exactly one degradation step per cycle boundary.

GW-012 deployment semantics are restored at integration level: GW-015 can start from an explicitly supplied precompiled `.gwdna` without Capability YAML manifests. Compile-on-run remains a development convenience only. Re-resolution, whole-Gestalt GW-014 budgets, GW-005 state migration, GW-006 one-step degradation, deferred executable loading and the GW-014 runtime quality postcondition remain unchanged. Upward recovery/hysteresis, mid-stage hot swap, physical resource enforcement and certified safety remain outside GW-015.

Reference mission remains `rich_gpu → balanced_cpu → low_power.full → low_power.full → low_power.full → degraded → fallback → minimal → safe_state`, state `1 → ... → 9`. Additional freeze proof: abrupt `rich_gpu → critical envelope` enters exactly one `FULL → DEGRADED` step. Test state: **209/209 source tests** and **209/209 separately installed wheel tests**.

Recommended next architecture mission: **GW-016 – Recovery / Hysteresis**, defining explicit upward recovery edges, enter/exit thresholds, cooldown, transition cost, state migration and safety gates.

---

# GW-016 – Recovery / Hysteresis

GW-016 is the controlled inverse direction of the GW-006 degradation ladder, integrated with the GW-015 Mission Adaptive Runtime.

```text
SAFE_STATE → MINIMAL → FALLBACK → DEGRADED → FULL
```

Upward movement is never triggered by simple feasibility alone. It requires an exact-artifact-bound Recovery Policy, whole-Gestalt feasibility, explicit exit headroom, a stability window, transition cooldown, acceptable transition-cost estimate, preserved typed contracts/hard invariants and GW-005 state migration. Maximum movement is one adjacent level per Cycle Boundary.

To preserve the frozen CapabilityMeta lineage, GW-016 represents Recovery Policy as a separate runtime-policy artifact cryptographically bound to the complete source/target MetaLayer hashes. A future Capability Contract revision may integrate this only through a conscious Chef-Planer architecture decision.

Version: **v0.16.1 Recovery / Hysteresis**


---

## GW-016-FREEZE-v0.16.1

Chef-Planer-Freigabe: Recovery / Hysteresis ist eingefroren. Gegenüber dem v0.16.0-Kandidaten darf die externe Recovery Policy die Ressourcensemantik der inversen GW-006-Kante nicht mehr neu erfinden: `RecoveryPolicy.resource` muss durch `target.degradation.resource_relief` autorisiert sein. Zusätzlich wird jede Upward-Kante vor Missionsausführung metadata-only auf einen realen Canonical-State-Pfad geprüft; gleicher State-Typ verlangt identisches Payload-Schema, andernfalls genau einen deklarierten State-Transformer-Pfad. Dadurch kann eine formal gültige Policy nicht erst während einer laufenden Recovery an State-Inkompatibilität scheitern. Deferred Loading bleibt dabei erhalten. Referenzlauf: Recovery in Cycles 12/15/17/19, State 1..19, final FULL. Teststand: **221/221** gegen Source und separat installiertes Wheel.

Transition Costs bleiben Planungswerte; Mid-Stage-Hot-Swap, physische Transition Evidence und globale Safety-Zertifizierung bleiben außerhalb von GW-016.

---

## GW-017 – Resource & Transition Evidence implementation candidate v0.17.0

Status: **READY FOR CHEF-PLANER REVIEW / NOT SELF-FROZEN**.

Parent: **GW-016 Chef-Planer v0.16.1**.

GW-017 adds an observation-only evidence layer around the frozen bidirectional adaptive mission. It measures real process wall time, process CPU time and sampled whole-process RSS for each of the 19 runtime cycles, and records real StateMigrationManager costs for every state transition. Stage observations are exact-artifact-bound by Capability version, code SHA-256 and full Meta SHA-256. Canonical-state payload sizes and state digests are recorded as transition evidence.

The evidence layer is explicitly non-authoritative. It cannot overwrite CapabilityMeta, satisfy hard Goal constraints, change Safety, alter Qualification Authority, or directly replace the GW-014/GW-015 planning budgets. Process CPU nanoseconds are not `cpu_units`; whole-process RSS is not per-Capability owned RAM; measured migration time is not the abstract GW-016 transition-cost unit.

Reference proof: 19 cycles, 10 state migrations, frozen GW-016 decision fingerprint unchanged. Test state: **231/231 source tests** = 221 frozen lineage + 10 GW-017 tests.


## GW-017 – Resource & Transition Evidence Chef-Planer Freeze v0.17.1

Parent: **GW-016 Chef-Planer v0.16.1**.

GW-017 remains an observation-only evidence layer. Chef-Planer hardening adds complete provenance for compound runtime work: a fallback stage binds all actually attempted Capability artifacts, and a transformed state migration binds the exact State Transformer artifact (ID/version/code SHA/full Meta SHA). Planning budgets, hard constraints, Safety and Qualification Authority remain unchanged.

Freeze test state: **233/233** = 221 frozen lineage + 12 GW-017 tests.

---

## GW-018 – Evidence Profiles / Planning Calibration Contract implementation candidate v0.18.1

Status: **READY FOR CHEF-PLANER REVIEW / NOT SELF-FROZEN**.

Parent: **GW-017 Chef-Planer v0.17.1**.

GW-018 aggregates repeated GW-017 observational evidence into exact-artifact, exact-scope Observed Runtime and State-Transition Profiles. Profiles bind workload/environment scope, the exact measurement profile, the frozen base decision, code/meta identities and repeated-run counts. Distribution semantics are explicit (`nearest_rank_v1`, p50/p95).

A separate Planning Calibration Contract is introduced before any measurement can affect planning. In v0.18.1 the only authorized mappings are evidence-native `observed.*` ranking hints. Direct mappings from process CPU ns to abstract `cpu_units`, whole-process RSS to `ram_peak_mb`, or transition wall ns to abstract transition-cost units are machine-prohibited. No hard-budget, Safety, Qualification or CapabilityMeta authority is added.

Reference proof: five repeated GW-017 runs, seven exact runtime profiles and ten exact transition profiles. Test state: **253/253 source tests** = 233 frozen lineage + 20 GW-018 tests.


### GW-018 Chef-Planer Freeze v0.18.1

GW-018 ist verbindlich eingefroren mit replay-sicherer Distinct-Run-Semantik, source-mission-bound Scope Provenance, contract-bound `nearest_rank_v1`, Profilintegritätsprüfung vor Calibration und evidence-bound Calibration Decisions. Teststand: **253/253**. Die Authority bleibt `ranking_only` auf evidence-native `observed.*`-Dimensionen; Hard Budgets, Safety, Qualification und abstrakte Planning Units bleiben unberührt.

---

## GW-019 – Windows / GPU Hardware Evidence Scope implementation candidate v0.19.0

Status: **AWAITING_WINDOWS_GPU_HARDWARE_GATE / NOT SELF-FROZEN**.

Parent: **GW-018 Chef-Planer v0.18.1**.

GW-019 introduces a separate Windows/NVIDIA hardware evidence scope instead of reinterpreting the frozen Linux process evidence. The scope binds exact OS/build, CPU/RAM identity, NVIDIA driver/CUDA report, GPU UUID/model/PCI/VRAM identity, Win32 whole-process Working Set semantics and NVIDIA device/process VRAM telemetry. Five real runs are required. Missing WDDM process attribution remains unavailable rather than becoming zero.

All evidence remains observational and non-authoritative. No process Working Set is converted into `ram_peak_mb`; no CPU nanoseconds become `cpu_units`; no GPU telemetry becomes per-Capability VRAM ownership; no CUDA-kernel or energy claim is inferred.

Local harness/contract state: **266/266 tests** = 253 frozen GW-018 lineage + 13 GW-019 tests; same against separately installed wheel. The mission cannot be frozen until the target Windows workstation returns `GW019_WINDOWS_GPU_EVIDENCE_RETURN.zip` and the artifact passes the shipped integrity validator.


---

## GW-019 – Windows / GPU Hardware Evidence Scope Chef-Planer Freeze v0.19.2

Status: **FROZEN**. Parent: **GW-018 Chef-Planer v0.18.1**.

The first real hardware gate exposed the v0.19.0 Win64 Working-Set collector defect. v0.19.1 fixed the collector and made missing mandatory Working-Set evidence fail closed. The second gate on the target Windows/NVIDIA workstation succeeded and is bundled as frozen evidence.

Frozen scope: Windows 10.0.26200, 2× Xeon Gold 6134, 32 logical CPUs, 274566696960 bytes reported physical RAM, NVIDIA 581.42 / CUDA report 13.0, 2× Quadro RTX 6000 with exact UUID/PCI identity. Five distinct full mission runs are present. Every cycle and transition contains non-null Win32 whole-process Working-Set evidence.

Authority remains observational/non-authoritative: no conversion to `ram_peak_mb`, `cpu_units`, `energy_j`, per-Capability VRAM, hard constraints, or CUDA-kernel claims.

Freeze test state: **269/269**.

---

## GW-020 – Hardware Evidence Isolation / Capability Resource Attribution v0.20.0

Status: **AWAITING WINDOWS CAPABILITY-ISOLATION HARDWARE GATE / NOT SELF-FROZEN**.

Parent: **GW-019 Chef-Planer v0.19.2**.

GW-020 adds fresh-process isolation evidence. Each Capability execution is observed in a newly started Python process, with artifact materialization measured separately from execution. The execution baseline is taken after exact artifact materialization and fixture loading; the observed peak above that baseline is an incremental process envelope, explicitly not exclusive memory ownership.

State Migration is measured after source state seeding and binds exact source/target artifacts, canonical state contracts and any executed State Transformer. Replayed evidence fingerprints do not count as additional distinct runs, and evidence integrity is revalidated before profile aggregation.

No abstract planning dimension is overwritten. `incremental_peak_rss_bytes` is not `ram_peak_mb`; process CPU nanoseconds are not `cpu_units`; measured transition time is not the abstract transition-cost unit. The layer remains observational/non-authoritative.

Local reference evidence proves the harness and contracts. Final freeze requires the shipped five-run Windows hardware gate against the exact hardware identity frozen by GW-019.


---

## GW-020 – Capability Resource Attribution Chef-Planer Freeze v0.20.2

Status: **FROZEN**. Parent: **GW-019 Chef-Planer v0.19.2**.

The final Windows gate on the exact frozen GW-019 workstation produced five distinct fresh-process runs for each of four exact Capability structures and three exact State-Transition structures. All 35 worker-instance proofs are unique and all required Win32 Working-Set samples are present. Stored profiles reproduce exactly from the raw run evidence.

The layer remains observational/non-authoritative: incremental process Working Set is not exclusive Capability RAM ownership and cannot replace `ram_peak_mb`; process CPU time cannot replace `cpu_units`; measured transition duration cannot replace transition-cost units. Safety, hard budgets, CapabilityMeta and Qualification Authority are unchanged.

Frozen identities: Measurement Profile `a10be11111ffb5b3d99cbae6942a38b571f81ffe8621484c7d9255ec40929c23`, Windows Scope `99f65ba4013248e9eb7dd1a3df0ffd4ab3c6246212fa67ee730df66364db9bf6`, Structural Evidence `639e398ba2f30fc24f37529036e3fdc461b1a1fb2768a1729ee93307e8f2eaeb`, Concrete Evidence `b2cee3c21909d0cf34b3ebfa72e380590cd17d63946d9457a4caf1cb9e0ef6aa`.

Freeze test state: **288/288** = 269 frozen GW-019 lineage + 19 GW-020 tests.

---

## Appendix – GW-021 Capability Resource Calibration / Planning Bridge v0.21.0

GW-021 introduces a non-authoritative planning bridge over the frozen GW-020 Windows capability-isolation evidence.

The frozen hard resolver remains authoritative for candidate feasibility. GW-021 may only rerank candidates that already pass Goal, Safety and Whole-Gestalt budget constraints.

The bridge is exact-hardware-, exact-scope-, exact-measurement-profile-, exact-evidence- and exact-artifact-bound. Missing cohort evidence disables a ranking dimension rather than making an unmeasured candidate appear free.

The first real proof uses the same `mission.gpu_lost` profile:

```text
cold:                      balanced_cpu
only low_power.full warm:  low_power.full
both warm:                 balanced_cpu
```

Thus materialization state can influence G* without becoming a hard budget or changing CapabilityMeta.

GW-021 remains explicitly `ranking_only`. Incremental Working Set does not become RAM ownership, Process CPU does not become `cpu_units`, and transition timing does not become GW-016 transition-cost authority.

## GW-021-FREEZE-v0.21.1 – Capability Resource Calibration / Planning Bridge

Status: **FROZEN**. Parent: GW-020 Chef-Planer v0.20.2.

Binding decisions:

- GW-020 isolated Windows measurements remain `observational_non_authoritative` and may influence only `observed.*` ranking dimensions.
- `gw021.reference_policy_v1` with `cohort_max_ratio_v1` and weights 4.00 / 0.50 / 0.25 / 0.50 / 0.25 is accepted only for the exact frozen reference application scope.
- Fresh-process source evidence may transfer into the long-lived Compact Registry only through explicit `fresh_process_to_long_lived_ranking_hint_v1` semantics.
- The bridge binds exact target hardware, workload fixture, Registry SHA, budget catalog, Goal and allowed profile (`mission.gpu_lost`).
- Raw Evidence, aggregated profiles, derived indexes and the Planning Contract are rechecked immediately before use; post-validation mutation is fail-closed.
- `current_analysis` must be materially present in the runtime body.
- Transformer-bearing transition evidence requires exact transformer ID/version/code/meta identity; unknown transformer paths remain unavailable.
- Serialized decisions contain all fingerprint inputs and are directly replay-verifiable.
- No observed value becomes `ram_peak_mb`, `cpu_units`, transition-cost, Safety, Qualification or hard-feasibility authority.

Frozen test gate: **312/312 Source + 312/312 installed Wheel**.

Frozen identities:

- Planning Contract: `ef5fa773e5af7cd1a95192a4855603099789e012586c753e7de82c4d3f5c9e81`
- Application Scope: `b3dbb648e360ea669967e04161fb18fb869de6df2c65443b3a15cdcd6b997826`
- Application Context: `be12246a9b5d421b2677c269a513545b874dcf7638d37066744a2ba4229bb034`
- Reference: `371c2e9a0d486ee33fa8a3273701ad1450c8a727574484cb38881766f68e98d3`
- Integration Evidence: `b7b64c60c7e26b4da99f2e00a6ac92c0bb4fffc971a3010f5ba805bb3a5cc313`
- Freeze Evidence: `c5ede46c5a14cd184206a7ee8eded682ba073f4b10daa6b760fee6ed18935fd0`

---

## Appendix – GW-022 Materialization Lifecycle / Residency Policy v0.22.1

Status: **FROZEN – CHEF-PLANER**. Parent: **GW-021 Chef-Planer v0.21.1**.

GW-022 adds bounded amortization of only the already-frozen GW-021 materialization ranking component. `ReuseForecast` is explicitly `external_explicit_v1` / `ranking_hint`, exact-scope-bound and pre-use revalidated. For the mutually-exclusive analysis slot the aggregate expected additional uses may not exceed the forecast horizon.

A separate `ResidencyState` records actual use only after real Compact-Registry materialization. Lifecycle time is monotone. Logical reclamation requires the reference warm/idle policy, zero expected reuse, protection checks and a forecast revalidated against the exact parent planning decision and Registry. Reclamation receipts bind Policy, Forecast, Parent Decision, Registry and Residency State before/after.

Physical unloading remains outside GW-022: `physical_unload_performed=false`, `memory_reclaimed_bytes=null`, and the Capability remains physically materialized. No hard resource, Safety or Qualification authority is added.

Freeze test state: **336/336 Source** and **336/336 installed Wheel** = 312 frozen GW-021 lineage + 24 GW-022 tests. Source and Wheel reference JSON are byte-identical.

---

## Appendix – GW-023 Physical Eviction / Reclamation Architecture v0.23.0

Status: **READY FOR CHEF-PLANER REVIEW – NOT SELF-FROZEN**. Parent: **GW-022 Chef-Planer v0.22.1**.

GW-023 introduces an isolated Python worker as an explicit executable-body boundary. Compact DNA, MetaLayer, resolver/planning authority and logical Residency remain in the parent. Implementation code is loaded only in the worker. A replay-valid GW-022 logical-reclamation receipt is required before a controlled physical eviction. Stateful workers export an exact MetaLayer-validated canonical checkpoint before termination; reload creates a new worker generation, revalidates exact artifact identity and restores the checkpoint.

The reference proves worker-process termination and state continuity across reload while the main-process target implementation module and underlying Compact Registry remain unmaterialized. Exact reclaimed RAM bytes remain unclaimed pending Windows hardware evidence.

---

## GW-023-PRE-GATE-v0.23.1 – Physical Eviction / Reclamation Architecture

Status: **SOFTWARE FROZEN FOR WINDOWS HARDWARE GATE – NOT FINAL PROJECT FREEZE**. Parent: GW-022 Chef-Planer v0.22.1.

GW-023 introduces one dedicated Python worker process per executable Capability. The main process retains Compact DNA/MetaLayer/planning and canonical checkpoint control. A replay-valid GW-022 logical reclamation must occur before physical worker eviction. Stateful eviction exports a schema-validated canonical checkpoint; reload creates a distinct worker generation and restores state only after exact artifact identity checks.

Chef-Planer v0.23.1 additionally freezes exact parent-policy receipt binding, pre-reload PhysicalEvictionReceipt revalidation, policy-drift rejection, serialized per-worker RPC, robust Win64 Working-Set probing and an independent fail-closed raw Windows evidence validator.

`physical eviction` means `worker_process_terminated_v1`. Exact reclaimed RAM bytes, exclusive Capability RAM ownership, security sandboxing, durable parent-crash recovery and arbitrary descendant-process cleanup remain outside the claim.

Pre-gate test state: **357/357 Source + 357/357 installed Wheel**. Structural Source↔Wheel fingerprint: `e24f818967647fcc59c19b3d056d1c3f33136cf0f3b4d7e5b95b57ab6a7e83ef`.

---

## GW-023-FREEZE-v0.23.2 – Physical Eviction / Reclamation Architecture

Status: **FROZEN**. Parent: **GW-022 Chef-Planer v0.22.1**.

The exact frozen Windows workstation completed five independent Evict→Reload hardware runs. Each run proves a replay-valid GW-022 logical reclamation, exact canonical checkpoint, graceful worker exit code 0, old-worker process absence, distinct reload PID/nonce, exact artifact identity restore and state continuation from cycle 1 to cycle 2. The main process does not import the target implementation and the underlying Compact Registry remains implementation-unmaterialized.

The final physical definition is `worker_process_terminated_and_absent_v1`. This proves physical eviction of the isolated executable process body. It does **not** establish a numerical quantity of RAM reclaimed by the OS. Working Set is observational only; `memory_reclaimed_bytes=null` and `physical_memory_reclamation_verified=false` remain frozen. No observation is promoted to Capability RAM ownership, `ram_peak_mb`, Safety, Qualification or hard feasibility.

Frozen Hardware Identity: `3af60baabe8c3237bef351a29ec5e127dddae9f354372fb3f01ab2ccd08b5a88`. Structural Physical-Eviction fingerprint: `e24f818967647fcc59c19b3d056d1c3f33136cf0f3b4d7e5b95b57ab6a7e83ef`. Windows validation fingerprint: `a933909747293cff5ff2ce016e5697e011e6b08169ca4f3c2a82a3e7fc1abc4b`.

Final test state: **358/358 Source** and **358/358 installed Wheel**.


---

## GW-024 Candidate Appendix – Physical Residency Mission Runtime

GW-024 integrates the frozen planning/residency/physical-eviction layers in one running mission. The parent process owns the latest committed Canonical Mission State. Dedicated Capability workers may remain warm, be logically reclaimed, be physically terminated after a replay-valid GW-022 receipt, and later be reloaded into a distinct worker generation. A reloaded worker must receive the latest parent-owned canonical mission state before its next execution, so an older eviction checkpoint cannot roll the mission backwards. No reclaimed-RAM quantity is claimed. This appendix is a candidate handoff and does not alter the Master architecture until Chef-Planer freeze.

---

## GW-024-FREEZE-v0.24.1 – Physical Residency Mission Runtime

Status: **FROZEN**. Parent: **GW-023 Chef-Planer v0.23.2**.

GW-024 integrates the frozen GW-021 ranking bridge, GW-022 logical residency/reclamation and GW-023 process-isolated physical eviction in a single running mission. The parent process owns the latest committed Canonical Mission State; an eviction checkpoint is execution-body continuity evidence and may be older than the mission state after another Capability continued execution.

The final reference physically evicts `mission.analysis.low_power.full` at state 4, continues with `mission.analysis.balanced_cpu` to state 5, later evicts balanced, and reactivates low-power as worker generation 2. Reactivation restores the GW-023 checkpoint and then proves `canonical state 5 > checkpoint state 4` before importing the latest parent state and continuing to states 6 and 7.

Chef-Planer v0.24.1 adds fail-closed execution-body consistency: unexpected worker disappearance cannot be silently auto-materialized into a replacement body. Cycle-boundary logical residency must match active worker residency, and mission execute/canonical state I/O use active-only worker operations. Reactivation also requires explicit checkpoint/canonical freshness; an older canonical state or equal-progress divergent payload is rejected. Canonical record fingerprint and state digest are revalidated before use.

The frozen physical boundary remains `worker_process_terminated_and_absent_v1`. `memory_reclaimed_bytes=null` and `physical_memory_reclamation_verified=false` remain binding. No hard-feasibility, Safety, Qualification, security-sandbox, parent-crash-durability or arbitrary descendant-process cleanup claim is added.

Final test state: **380/380 Source** and **380/380 separately installed Wheel**.

Frozen identities:

- GW-024 Policy: `73576a7b6036b1b0b8648cfb9a060c3db8dbb9eba6ab49bfc914055b68ef2f0a`
- Mission Plan: `d867c61ca58b7ef6c0f55a0a7f0df08da092814b68a4bbf10c429b3b42717f08`
- Structural Mission: `0ff1f44e3ff73e4a406e141b73142a6e7e7819a9b5eedb514745d9dea30522fe`
- Integration Evidence: `9e4130f342e98a3246b062798a2a5ca083e89b30ecde80a50f5f69fd44dbb81f`
- Freeze Evidence: `6cb7003eaaabbfcec37ed1d914d91595fd13732f0a5919c0b83ef5147af44598`
- Wheel Reproduction: `844209ae628fd3671039d732337afb4aecee06d5f14826a2e5007766bf89c581`


---

## GW-025-FREEZE-v0.25.1 – Multi-Profile Planning Scope / Situation-Aware Physical Residency

Status: **FROZEN**. Parent: **GW-024 Chef-Planer v0.24.1**.

GW-025 authorizes exactly three complete deployment profiles (`mission.nominal_gpu`, `mission.gpu_lost`, `mission.low_energy`) by full canonical profile SHA-256. Every cycle re-resolves against the exact active profile before ranking. Situation changes may change the hard-feasible cohort; the GW-021 Planning Bridge remains strictly `ranking_only` and may not change hard feasibility.

Chef-Planer v0.25.1 makes the declared GW-024 parent fingerprint real provenance, revalidates the complete expanded GW-021→GW-022→GW-023 chain at use boundaries, and binds authorized profile ordering/hashes exactly to the expanded application scope. Physical worker eviction and generation reload remain governed by GW-023; the parent-owned canonical mission state remains the freshest state authority under GW-024 semantics.

No numerical RAM reclamation, Capability RAM ownership, new Safety, Qualification or security authority is introduced. Final test state: **399/399 Source** and **399/399 installed Wheel**. Structural Mission fingerprint: `4bc707879456659c61f33e475f6a77d1862512cffc8e25e62b0358dcfc08adcb`.


---

## GW-026-FREEZE-v0.26.1

Situation → Profile Resolution Authority is frozen. Mission cycles supply only explicit SituationSnapshots. Resolution is exact and fail-closed for UNKNOWN/AMBIGUOUS outcomes. Chef-Planer v0.26.1 additionally freezes semantic receipt closure and a `ResolutionAuthorityContext` bound to Registry, Goal, Budget Catalog, and Application Context. Receipt fingerprints are integrity evidence only; imported/stored decisions must replay against the current resolver authority context before GW-025 handoff. Snapshot authenticity/freshness remains intentionally unresolved for a later authority layer. Final gate: 427/427 Source and 427/427 installed Wheel.


## GW-027-FREEZE-v0.27.1

GW-027 Situation Observation Provenance / Freshness Authority is frozen. Observation claims require exact observer-contract, bound-input, authority-context, issuance-ledger, and mission-cycle freshness replay. Chef-Planer v0.27.1 additionally freezes `preuse_receipt_target_cycle_equals_current_mission_cycle_v1`: historical receipts may be audited, but current-use authority requires exact target-cycle equality. No hardware-attestation, cryptographic-source-authentication, wall-clock, hard-budget, Safety, Qualification, or numerical RAM-reclamation claim is added. Test state: 454/454 Source and 454/454 installed wheel.


---

## GW-028-FREEZE-v0.28.1 – Observer Source Authenticity / Attestation Authority

Status: **FROZEN**. Parent: **GW-027 Chef-Planer v0.27.1**.

GW-028 authenticates the reference mission-controller source adapters before GW-027. Chef-Planer v0.28.1 separates Ed25519 public trust roots into a canonical `SourceTrustAnchorRegistry`, binds its fingerprint through Policy and Authority Context, and requires adapter contracts, signer fixtures, attestations and validated receipts to close over the same configured trust root. A simultaneous Policy+test-signer key substitution is fail-closed unless the configured trust-root identity changes. Nonces are unique per attestation issuance and cycle-bound; validated receipts remain replayable for audit/pre-use verification and are not falsely described as one-time-consumption tokens.

The trust root is reference configuration, not TPM/Secure-Boot/production key protection or raw hardware attestation. Source classes remain mission/deployment controllers, not raw Windows/NVIDIA host telemetry. No new hard-budget, Safety, Qualification or RAM-reclamation authority is added. Final test state: **482/482 Source** and **482/482 installed Wheel**. Structural fingerprint: `a498b08ccf754c2f48bbc9d40d8493bebba93e983e568d609a4164def4b64e32`.


---

## GW-029-FREEZE-v0.29.1 – Trust Root Provisioning / External Signer Authority

Status: **FROZEN**. Parent: **GW-028 Chef-Planer v0.28.1**.

GW-029 delegates the frozen GW-028 Ed25519 signing step to a dedicated external signer process while the normal main runtime keeps only public trust metadata and does not instantiate the reference private-key store. Chef-Planer v0.29.1 binds the child-reported PID to the parent-observed `Popen.pid`, serializes the single-stream RPC with exact request-nonce correlation, makes signer startup transactional/fail-closed, and upgrades provider-session/signing-operation receipts from self-hash replay to semantic replay against the exact Policy, Provider Registry, GW-028 Trust Root, signing body and signature.

This is a process boundary only. Same-user fixture access, privilege separation, sandboxing, CNG/TPM non-exportability, production key protection and hardware attestation remain explicitly unclaimed. No downstream Planning/Hard-Feasibility/Safety/Qualification/RAM authority is changed.

Final source test state: **508/508**. Structural fingerprint: `73ac95bf56c7f0344c0f26236dcb317a90bd101439649c1011c7990ffc6823ce`.
