# GW-027 – Situation Observation Provenance / Freshness Authority

Version: **0.27.0 candidate**  
Parent: **GW-026 Chef-Planer v0.26.1**  
Status: **READY FOR CHEF-PLANER REVIEW – NOT SELF-FROZEN**

## 1. Problem closed by GW-027

GW-026 correctly answers:

```text
Given this SituationSnapshot,
which exact already-authorized profile does it mean?
```

It intentionally does not answer:

```text
Who supplied each field?
Was that source authorized?
For which mission cycle was it observed?
Is it still fresh?
Was the snapshot changed after observation?
```

GW-027 inserts that missing authority boundary.

## 2. Authority chain

```text
Reference Observation Input
        ↓
Authorized Observer Contract
        ↓
ObservationClaim
        ↓
Bound source-input check
        ↓
Issuance-ledger membership
        ↓
Per-field freshness
        ↓
Complete, non-overlapping field set
        ↓
TrustedSituationSnapshotReceipt
        ↓
Replay again before each use
        ↓
GW-026 SituationProfileResolver
```

The observation layer cannot select a profile. It can only authorize or reject the snapshot presented to GW-026.

## 3. Observer contracts

v1 deliberately uses a simple single-authority rule per field:

```text
single_authorized_observer_per_field_v1
```

Reference observers:

### `gw027.connectivity.reference.v1`

- `network_available`
- `offline_required`

### `gw027.platform.reference.v1`

- `gpu_available`
- `hardware_health`

### `gw027.resources.reference.v1`

- `cpu_available_units`
- `energy_available_j`
- `ram_available_mb`
- `storage_available_mb`

Every field is authorized by exactly one observer contract. Overlap is a policy error, not a runtime tie-break opportunity.

## 4. Freshness

Freshness semantics:

```text
mission_cycle_max_age_v1
```

Authority clock:

```text
mission_cycle_boundary_monotonic_v1
```

For the reference policy all fields have:

```text
max_age_cycles = 0
```

Therefore an observation issued for Cycle 1 cannot satisfy Cycle 2.

This is intentionally **not wall-clock freshness**. No trusted milliseconds, UTC source, NTP, TPM clock, or hardware monotonic timer is claimed in GW-027.

## 5. Why SHA-256 alone is insufficient

A caller able to modify a payload can also recompute a canonical SHA-256. Therefore GW-027 does not treat an outer fingerprint as source authority.

Every observation claim is causally tied to:

- the exact frozen observation plan;
- the exact cycle;
- the exact observer contract;
- the exact source input fingerprint;
- the current ObservationAuthorityContext;
- an in-memory issuance ledger containing the exact serialized claim.

A modified claim with a recomputed fingerprint is not present in that ledger and is rejected.

This is a runtime causal-authority mechanism, **not cryptographic adversarial authentication**.

## 6. Snapshot receipts

A `TrustedSituationSnapshotReceipt` binds:

- GW-027 policy fingerprint;
- ObservationAuthorityContext fingerprint;
- mission id;
- target cycle;
- all exact ObservationClaims;
- field-by-field provenance;
- reconstructed SituationSnapshot;
- snapshot fingerprint;
- receipt fingerprint.

Field provenance includes:

```text
field name
observer id/version
observer contract fingerprint
claim fingerprint
observed cycle
target cycle
age in cycles
maximum allowed age
```

Before GW-026 uses a snapshot, GW-027 revalidates and reassembles the receipt from the current authority.

## 7. Integration boundaries

The GW-026 runtime was changed only additively:

```python
run(
    snapshot_provider=...,
    observation_guard=...,
)
```

Without these optional hooks, the frozen GW-026 path behaves as before.

In the GW-027 reference run:

```text
Cycle start
  → issue claims
  → assemble trusted snapshot
  → guard before GW-026 resolution

Active analysis cycle
  → guard again before planning

Every cycle
  → guard again before reclamation
```

This creates 28 revalidation events over ten cycles.

## 8. Reference result

GW-027 reconstructs the exact world of the frozen GW-026 reference mission from observer inputs.

Resolved profiles remain:

```text
1  mission.nominal_gpu
2  mission.gpu_lost
3  mission.low_energy
4  mission.nominal_gpu
5  mission.gpu_lost
6  mission.low_energy
7  mission.low_energy
8  mission.nominal_gpu
9  mission.gpu_lost
10 mission.low_energy
```

Capability selection, hard-feasible cohorts, physical evictions, Generation-2 reloads, Canonical State freshness, and final state remain unchanged.

Final state:

```text
cycles_completed = 8
bytes_processed  = 1,064,000
```

## 9. Explicit failure cases

GW-027 tests fail closed on:

- unauthorized observer id;
- authorized observer supplying a changed source input;
- stale claim;
- non-monotone authority cycle;
- claim modified after issuance even with recomputed SHA-256;
- trusted snapshot modified even with recomputed outer SHA-256;
- missing field claim;
- policy/plan identity drift;
- untrusted receipt immediately before GW-026 handoff.

## 10. Non-claims and future boundary

GW-027 does not prove that the external reference values are authentic measurements of the physical workstation. In particular it does not provide:

- Windows observer implementation evidence;
- sensor/driver source identity;
- TPM/device signatures;
- cryptographic observer keys;
- trusted wall-clock timestamps;
- anti-replay across host crashes or independent processes;
- cross-observer fusion or disagreement policy.

Those would be later architecture decisions. GW-027's claim is narrower: **given an authorized runtime observer contract and a bound reference observation input, the exact field provenance and mission-cycle freshness are checked causally before GW-026 may consume the resulting snapshot.**
