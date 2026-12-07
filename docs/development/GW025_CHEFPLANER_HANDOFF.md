# GW-025 Chef-Planer Handoff

Status: **FROZEN – CHEF-PLANER v0.25.1**

## Implemented

GW-025 extends the already-frozen GW-021/GW-022 reference planning scope to three exact existing mission profiles and integrates that scope with GW-024 physical residency.

The extension is explicit and replayable:

```text
GW-020 Windows isolation evidence
        ↓ ranking_only scope transfer
GW-025 expanded GW-021 contract
        ↓ exact profile-id + profile-hash authorization
current Situation / Hardware profile
        ↓ mandatory re-resolve every cycle
hard-feasible cohort
        ↓ GW-021 ranking
        ↓ GW-022 lifecycle amortization / warm policy
G*
        ↓ GW-024/GW-023 worker lifecycle
```

## Real reference result

Selection sequence:

```text
rich_gpu
balanced_cpu
low_power.full
PAUSE
PAUSE
low_power.full
low_power.full
rich_gpu
balanced_cpu
low_power.full
```

Physical evictions:

```text
Cycle 4: rich_gpu generation 1
Cycle 5: balanced_cpu generation 1
```

Reactivations:

```text
Cycle 8: rich_gpu generation 1 -> 2, checkpoint 3 -> canonical 5
Cycle 9: balanced_cpu generation 1 -> 2, checkpoint 3 -> canonical 6
```

Final Canonical Mission State: 8 executions / 1,064,000 bytes.

## Review-sensitive boundaries

1. **Profile authorization** – v1 authorizes exactly three complete profile fingerprints. Do not generalize to arbitrary profile IDs or interpolate budgets.
2. **Evidence transfer** – the same GW-020 fresh-process evidence is still only a ranking hint in the long-lived runtime. Multi-profile authorization does not make it hard-budget truth.
3. **Forecast** – remains external `ranking_hint`; current-cycle coverage is still exactly the current hard-feasible cohort.
4. **Physical eviction** – retains GW-023 process-termination semantics; no numeric memory-reclamation authority.
5. **State authority** – parent Canonical Mission State remains newer-state authority across profile-specific worker deaths/rebirths.

## Suggested next decision

If GW-025 freezes, the next useful direction is not automatically another lifecycle feature. A meaningful next mission would be a **Mission Policy / Profile Forecast Contract**: define whether future situation-profile probabilities or schedules may influence which profile-specific organs are kept warm across transitions. That should remain separate from current hard feasibility and should not be inferred silently from history.
