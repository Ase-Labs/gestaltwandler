# GW-028 Chef-Planer Handoff

Candidate: **GW-028 Observer Source Authenticity / Attestation Authority v0.28.0**  
Parent: **GW-027 Chef-Planer v0.27.1**  
Status: **READY FOR CHEF-PLANER REVIEW – NOT SELF-FROZEN**

## Candidate result

GW-028 adds an authority layer before GW-027 that cryptographically binds each exact source-adapter path to its frozen GW-027 ObserverInput.

Reference identities:

- Source Authenticity Policy: `bc60d8776149452c334143e23738d6db5dca6d62aba5084799323032d1dccbeb`
- Source Authority Context: `3039c2c8a222e249dfc323c948cec18d00bd93e994359c0953e79b89f9766d31`
- Source Attestation Plan: `90fc9a2a1b56a688fb986dc9b68798b9655c0f56fdd94fa35f580040215e9566`
- Structural Reference: `af0f8edb18c21f4dad4a0bc7788885813b73f3b194df3d24d31f10c2d5e8bfcd`

## What is proven

```text
exact SourceAdapterContract
+ exact configured Ed25519 trust anchor
+ exact mission/cycle
+ authority-issued nonce
+ exact source input
+ exact source class / measurement path
+ valid signature
+ exact issuance-ledger entry
        ↓
ValidatedSourceAdapterReceipt
        ↓
exact frozen GW-027 ObserverInput
```

30 source statements and 30 source receipts are created over the 10-cycle reference run. All 3 adapter receipts are revalidated at each of the 28 GW-027 current-use boundaries (84 adapter pre-use revalidations).

## Frozen-parent preservation

GW-027 freshness and target-cycle authority remain mandatory. GW-026 profile resolution and GW-025 hard-feasible cohorts remain unchanged. Planning remains `ranking_only`; physical-eviction and RAM boundaries remain unchanged.

## Review-sensitive boundary 1 – test trust anchors

The reference private keys are shipped as test fixtures. The Ed25519 protocol, public trust-anchor binding and signature verification are real, but this is not a production key-custody proof.

The candidate explicitly sets:

```text
reference_private_keys_are_test_fixtures = true
production_key_protection_claimed        = false
hardware_attestation_claimed             = false
```

Chef-Planer should decide whether this is the correct v1 demonstrator boundary or whether GW-028 itself must already introduce an external/protected trust-root mechanism.

## Review-sensitive boundary 2 – source semantics

The reference mission inputs are effective mission resource budgets and availability/policy values, not raw host telemetry. Therefore the candidate deliberately uses:

- mission resource-budget controller source;
- mission platform-availability controller source;
- mission connectivity-policy controller source.

No Windows hardware gate is requested in this candidate because substituting raw Windows telemetry would change the frozen meaning of the reference inputs.

Chef-Planer should preserve this distinction unless a new explicit translation/source-scope contract is introduced.

## Review-sensitive boundary 3 – signature versus authority

A cryptographically valid signature is insufficient by itself. Current runtime authority also requires an exact issuance-ledger entry and authority-issued nonce binding. This is intentional and tested.

## Tests

```text
454 frozen GW-027 lineage
 24 GW-028 tests
─────────────────────────
478 / 478 Source PASSED
478 / 478 separately installed Wheel PASSED
```

The test files were run disjointly in fresh pytest processes to preserve inherited process-boundary assumptions.

## Source↔Wheel

Deterministic structure matches, including policy/context/plan, adapter contracts, source-input fingerprints, observer-input fingerprints, profile/selection/eviction sequences and final Canonical Mission State.

Full reference fingerprints intentionally differ because each runtime issues fresh random challenge nonces and therefore fresh Ed25519 signatures.

## Suggested next boundary only after freeze

Do not silently replace the reference mission source controllers with host telemetry. A possible later mission could introduce a separate production/source-root scope for Windows OS, NVIDIA, network or device observers, including protected trust roots and an explicit semantic bridge from raw measurements to effective mission Situation fields.
