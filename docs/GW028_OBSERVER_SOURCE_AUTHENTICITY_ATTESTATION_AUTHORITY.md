# GW-028 – Observer Source Authenticity / Attestation Authority

Version: **0.28.0 candidate**  
Parent: **GW-027 Chef-Planer v0.27.1**  
Status: **READY FOR CHEF-PLANER REVIEW – NOT SELF-FROZEN**

## 1. Purpose

GW-027 answers: *which authorized observer contract issued this field, for which mission cycle, and is the resulting observation receipt still fresh for the current use boundary?*

GW-028 answers the next narrower question: *which exact source-adapter path supplied the GW-027 ObserverInput, and can the runtime prove that the source statement was emitted under the configured adapter trust anchor and current authority issuance ledger?*

GW-028 does not change GW-026 profile semantics, GW-025 hard feasibility, GW-021 ranking authority, GW-022 residency, or GW-023 physical-eviction claims.

## 2. Authority chain

```text
SourceAdapterInput
        ↓
exact adapter contract + exact frozen GW-027 observer contract
        ↓
authority issues single-use cycle nonce
        ↓
reference adapter signs canonical statement with Ed25519
        ↓
SourceAdapterAttestation
        ↓
verify:
  policy/context/mission
  adapter ID/version/fingerprint
  observer ID/version
  source class
  measurement path
  trust anchor/public-key SHA
  cycle
  source-input fingerprint
  field set/values
  challenge nonce
  Ed25519 signature
  authority issuance ledger
        ↓
ValidatedSourceAdapterReceipt
        ↓
ObserverInput fingerprint must exactly equal frozen GW-027 input
        ↓
GW-027 claim issuance and freshness
```

## 3. Reference source classes

GW-028 does not reinterpret the existing resource numbers as raw workstation telemetry.

### `gw028.resource_budget.reference.v1`

- Observer: `gw027.resources.reference.v1`
- Source class: `mission_resource_budget_controller_reference_v1`
- Measurement path: `bound_reference_resource_budget_values_v1`
- Fields: CPU availability, energy budget, RAM budget, storage budget

### `gw028.platform_availability.reference.v1`

- Observer: `gw027.platform.reference.v1`
- Source class: `mission_platform_availability_controller_reference_v1`
- Measurement path: `bound_reference_platform_availability_values_v1`
- Fields: GPU availability, hardware-health classification

### `gw028.connectivity_policy.reference.v1`

- Observer: `gw027.connectivity.reference.v1`
- Source class: `mission_connectivity_policy_controller_reference_v1`
- Measurement path: `bound_reference_connectivity_policy_values_v1`
- Fields: network availability, offline-required policy

These are effective mission-world inputs. Raw Windows RAM totals, raw GPU presence, or raw network adapter state are a different source scope and cannot silently replace them.

## 4. Cryptographic semantics

Algorithm: `Ed25519` (`ed25519_v1`).

Each adapter contract binds a 32-byte public key and SHA-256 of those exact public-key bytes. Each emitted attestation signs a canonical JSON statement containing the source path, adapter/observer identities, mission/cycle, authority-issued nonce, exact source-input fingerprint and values.

The verifier checks the signature **and** requires an exact issuance-ledger match. Therefore:

- changing values and recomputing only the outer SHA fails;
- signing with another adapter key fails;
- substituting another authority nonce fails;
- even a statement validly re-signed with the bundled reference fixture key does not gain current runtime authority unless it is an exact authority-issued ledger entry.

## 5. Key-protection boundary

The bundled reference private keys are deterministic test fixtures. This candidate intentionally records:

```text
reference_private_keys_are_test_fixtures = true
production_key_protection_claimed        = false
hardware_attestation_claimed             = false
underlying_os_hardware_source_authentication_claimed = false
```

Therefore the reference proves the protocol and trust-anchor/ledger behavior, not production-grade secret custody or a hardware root of trust.

A production descendant would need a separately authorized trust-root mechanism, for example protected machine/service keys, TPM-backed keys, signed service identity, or another explicitly frozen source-root architecture.

## 6. Nonce and freshness relationship

GW-028 nonce semantics:

`authority_issued_single_use_cycle_nonce_v1`

The nonce is issued for exactly one `(mission cycle, adapter)` attestation statement. Revalidation may occur repeatedly, but the nonce cannot authorize a different adapter/cycle/statement.

GW-028 does not replace GW-027 freshness. Current-use source receipts must match the current mission cycle, and the resulting GW-027 TrustedSituationSnapshotReceipt must still pass the frozen GW-027 `expected_target_cycle=current_cycle` check.

Historical audit remains possible when no current-use authority is claimed.

## 7. Reference run

Across the unchanged 10-cycle mission:

- 30 source-adapter attestations are issued;
- 30 source receipts are validated;
- 28 downstream GW-027 use boundaries occur;
- all 3 source receipts are revalidated at each boundary = 84 source-attestation revalidations.

The downstream profile sequence remains:

```text
nominal_gpu
 gpu_lost
 low_energy
 nominal_gpu
 gpu_lost
 low_energy
 low_energy
 nominal_gpu
 gpu_lost
 low_energy
```

The downstream selected Capability sequence, two physical evictions, generation-2 reload behavior and final Canonical Mission State remain unchanged.

## 8. Fail-closed cases

GW-028 tests reject:

- unauthorized source adapter;
- source input differing from frozen plan;
- field-set drift;
- adapter/observer identity drift;
- source-class or measurement-path drift;
- trust-anchor/public-key drift;
- wrong Ed25519 key;
- post-issuance mutation with recomputed outer fingerprint;
- challenge nonce substitution;
- validly signed but non-ledger-issued statement;
- previous-cycle attestation reused as current authority even when payload values are identical;
- semantic drift inside a validated source receipt;
- source-plan drift before runtime use.

## 9. Non-claims

GW-028 does not claim:

- TPM-backed attestation;
- secure boot measurement;
- Windows kernel/driver authenticity;
- hardware-origin authenticity of the reference budget values;
- production private-key secrecy;
- trusted wall-clock time;
- new hard-budget authority;
- Safety or Qualification authority;
- numeric RAM reclamation.

## 10. Why there is no GW-028 Windows hardware gate

A Windows gate would only be valid if the source being authorized were the raw Windows host state. The frozen reference mission instead consumes effective mission budgets and policy/availability values. On the actual development workstation, raw RAM/GPU values are intentionally very different from the 16GB/8GB/2GB reference mission budgets. Replacing the source would change semantics and could make GW-026 resolve UNKNOWN.

A future source-scope mission may add Windows OS/NVIDIA/network adapters as **additional explicitly authorized source classes**, with their own translation/authority rules. They must not overwrite the reference source semantics by implication.
