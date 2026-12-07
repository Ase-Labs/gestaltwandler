# Chef-Planer-Entscheidung – GW-004 v0.4.1

## Status

**FREIGEGEBEN / STAMM-FREEZE**

GW-004 proves the first external runtime-driven morph of Gestaltwandler.

## What is accepted

- one controller lives across multiple Situation snapshots,
- identical snapshots do not cause re-planning,
- changed snapshots produce explicit Situation evidence,
- changed Situation causes deterministic re-evaluation,
- a Gestalt change produces a separate ReconfigurationEvent,
- changed Situation without a new optimum does not fake a morph,
- morphing is reversible when the Situation recovers,
- real execution and payload integrity are preserved across all cycles,
- GW-001/GW-002/GW-003 behavior remains green.

## Freeze patch

The original v0.4.0 re-used the initially resolved candidate set and only re-ran the Composer on Situation changes. In v0.4.1, every real Situation change re-runs **Resolver + Composer**.

For the current SimpleResolver this produces the same candidates and therefore the same visible behavior. The change is architectural: later Situation-/Hardware-aware resolution must be able to alter the candidate set itself without rewriting the runtime controller.

## Important boundary

GW-004 is **cycle-boundary reconfiguration**, not stateful hot-swap. No claim of State Migration is made. That work starts in GW-005.
