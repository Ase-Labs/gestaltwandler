# GW-016 – Recovery / Hysteresis v0.16.1

## Auftrag

GW-016 ergänzt die in GW-006/GW-015 bewusst nur abwärts gerichtete Degradation um eine kontrollierte Gegenrichtung. Recovery ist **kein inverses `if feasible: jump to best`**. Eine degradierte Gestalt darf nur über eine explizite, exact-MetaLayer-bound Recovery-Policy genau eine benachbarte Stufe aufsteigen.

## Verbindlicher Ablauf

```text
Ressourcen erholen sich
        ↓
aktuelle degradierte Gestalt bleibt zunächst aktiv
        ↓
Recovery-Policy für exakt dieses Artefakt vorhanden?
        ↓
benachbartes Ziel gegen aktuelle Whole-Gestalt-Budgets prüfen
        ↓
Exit-Headroom überschritten?
        ↓
Stabilitätsfenster erfüllt?
        ↓
Cooldown erfüllt?
        ↓
Transition-Cost-Estimate <= Policy-Maximum?
        ↓
Contracts + Hard Invariants + State Contract erhalten?
        ↓
Canonical State Migration
        ↓
EXAKT EINE Stufe nach oben
```

## Hysterese

Abstieg bleibt an der harten Budgetgrenze: Wird die aktuelle Gestalt unzulässig, darf GW-006 eine deklarierte Stufe absteigen. Aufstieg verlangt dagegen zusätzliche Reserve. Im Referenzlauf beträgt `exit_headroom_ratio = 0.20` für CPU. Eine Zielstufe, die zwar gerade noch passt, aber weniger als 20 % CPU-Reserve besitzt, bleibt blockiert.

Damit existieren zwei getrennte Grenzen:

```text
DOWN: Budget verletzt
UP:   Ziel passt + mindestens 20 % Headroom + stabil + Cooldown
```

Das verhindert Grenzflattern.

## Recovery Policy als separater, exact-bound Runtime-Vertrag

GW-016 verändert den eingefrorenen `CapabilityMeta`-Vertrag nicht stillschweigend. Die Recovery-Regeln liegen in `gestaltwandler.recovery_policy_catalog.v1` und sind an `source_meta_sha256` und `target_meta_sha256` gebunden. Ändert sich eine Capability-Metaebene, ist die Policy nicht mehr gültig.

Jede Policy nennt:

- Source und genau ein Target,
- exakte MetaLayer-Hashes,
- die beobachtete Ressource (`cpu`/`storage`),
- Exit-Headroom,
- notwendige stabile Zyklen,
- Cooldown,
- geschätzte Transition Cost,
- maximal erlaubte Transition Cost.

Die tatsächliche Transition Cost in GW-016 ist ein **expliziter Planungswert**, keine Messung von Joule, Downtime oder realem RAM-Umschichtungsaufwand.

## Ein-Stufen-Regel

Recovery darf nur entlang der inversen benachbarten Ladder-Kante erfolgen:

```text
SAFE_STATE → MINIMAL → FALLBACK → DEGRADED → FULL
```

Ein Sprung `SAFE_STATE → DEGRADED` wird blockiert. Ebenso muss das Recovery-Target im eingefrorenen Degradation-MetaLayer tatsächlich zurück auf die Source-Stufe zeigen (`target.degradation.next_capability == source`).

## Hard Invariants und State

Recovery darf den typisierten Stage-Vertrag nicht ändern und keine Hard Invariants verlieren. Beide Seiten benötigen Canonical State Contracts. Vor jeder tatsächlichen Recovery wird GW-005 State Migration ausgeführt.

## Referenzmission

Zyklen 1–9 reproduzieren GW-015:

```text
rich_gpu → balanced_cpu → low_power.full
→ degraded → fallback → minimal → safe_state
```

Danach erholen sich die Ressourcen. Das System steigt nicht sofort auf:

```text
10 SAFE_STATE   CPU 0.31  → Ziel MINIMAL zwar feasible, aber nur 3.2 % Headroom → BLOCK
11 SAFE_STATE   CPU 0.40  → 25 % Headroom, erst 1 stabiler Zyklus → BLOCK
12 MINIMAL      CPU 0.40  → 2 stabil → RECOVER
13 MINIMAL      CPU 0.52  → FALLBACK nur 3.8 % Headroom → BLOCK
14 MINIMAL      CPU 0.70  → stabil 1 → BLOCK
15 FALLBACK     CPU 0.70  → stabil 2 → RECOVER
16 FALLBACK     CPU 0.90  → stabil 1 → BLOCK
17 DEGRADED     CPU 0.90  → stabil 2 → RECOVER
18 DEGRADED     CPU 1.30  → stabil 1 → BLOCK
19 FULL         CPU 1.30  → stabil 2 → RECOVER
```

Der Canonical State läuft durchgehend `1..19`; es gibt keinen Reset.

## Nicht behauptet

GW-016 behauptet weiterhin keinen Mid-Stage-Hot-Swap, keine physisch gemessenen Transition Costs, keine globale Safety-Zertifizierung und keine automatische Recovery von `FULL` zu einem beliebigen leistungsstärkeren FULL-Kandidaten innerhalb desselben Cycles. Nach Erreichen von FULL übernimmt in späteren Cycles wieder die normale GW-004/GW-015 Re-Resolve-Logik.


## Chef-Planer Freeze v0.16.1

Der Recovery-Sidecar darf die Ressource einer inversen Degradationskante nicht umdeuten: `RecoveryPolicy.resource` muss durch `target.degradation.resource_relief` autorisiert sein. Außerdem wird die Canonical-State-Kompatibilität jeder Recovery-Kante bereits metadata-only vor der Mission geprüft. Direkter gemeinsamer State-Typ verlangt dasselbe Payload-Schema; andernfalls muss genau ein deklarierter State-Transformer-Pfad existieren.

Teststand: **221/221** gegen Source und separat installiertes Wheel.
