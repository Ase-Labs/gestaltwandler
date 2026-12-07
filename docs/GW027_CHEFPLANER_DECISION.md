# Chef-Planer Decision – GW-027 v0.27.1

## Decision

GW-027 is frozen as the first observation provenance/freshness authority before GW-026. The candidate contract `bound_input_plus_issuance_ledger_replay_v1` is accepted with one additional mandatory pre-use rule.

## Freeze patch

A receipt is not current-use-authoritative merely because its payload equals the current SituationSnapshot. Before every resolution/planning/reclamation use, `TrustedSituationSnapshotReceipt.target_cycle` must equal the explicit current mission cycle. This prevents an earlier receipt from bypassing `max_age_cycles=0` when consecutive cycles happen to contain identical values.

Historical replay remains permitted without a current-use authority claim.

## Frozen boundaries

- source: `external_explicit_reference_observer_v1`
- freshness: mission-cycle-relative only
- single authorized observer per field; no fusion rule
- fingerprint integrity is not source authority; issuance-ledger membership is required
- no hardware attestation
- no cryptographic source authentication
- no trusted wall-clock freshness
- no direct profile-selection authority in GW-027
- no new hard-feasibility, Safety, Qualification, or RAM-reclamation authority

## Result

Source and installed wheel pass 454/454 tests. Structural mission fingerprint remains `0c33fdc0bba02417efc321ca8513b02220594a26020a0ab2d2aac085805cd4ee`.
