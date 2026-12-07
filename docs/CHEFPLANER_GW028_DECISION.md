# Chef-Planer Entscheidung – GW-028 v0.28.1

## Status

**FROZEN.** Parent: **GW-027 Chef-Planer v0.27.1**.

## Freeze-Entscheidung

GW-028 authenticates the exact reference source-adapter statements that feed the frozen GW-027 observation authority. Ed25519 signatures, exact adapter/observer/source-path bindings, cycle-bound authority nonces and issuance-ledger replay remain mandatory.

Chef-Planer v0.28.1 closes two authority semantics before freeze:

1. **Independent configured trust-root registry.** Public Ed25519 trust roots are held in `SourceTrustAnchorRegistry`. Policy and `SourceAuthenticityAuthorityContext` bind the registry fingerprint. Adapter contract, signer fixture, attestation and validated receipt must all close over that root. Replacing a Policy public key and its shipped test private key together no longer silently replaces the configured trust root.
2. **Nonce semantics are exact.** A nonce is unique per attestation issuance and bound to adapter+cycle. It is not a one-time-consumption token: validated receipts are intentionally replayable for historical audit and repeated pre-use revalidation.

## Frozen trust boundary

The registry is a **configured reference trust root**, not a production root of trust. The shipped private keys remain test fixtures. GW-028 does not claim TPM-backed identity, Secure Boot attestation, Windows kernel attestation, protected production keys, raw hardware authenticity, or trustworthy wall-clock time.

The reference source classes remain mission/deployment controllers, not raw host telemetry. Therefore no new Windows hardware gate is required.

## Authority ordering

```text
configured SourceTrustAnchorRegistry
        ↓
exact SourceAdapterContract
        ↓
authority-issued unique-per-attestation cycle nonce
        ↓
Ed25519 adapter statement
        ↓
trust-root + signature + source-path + source-input + ledger replay
        ↓
ValidatedSourceAdapterReceipt
        ↓
exact GW-027 ObserverInput
        ↓
GW-027 freshness / provenance
        ↓
GW-026 profile authority
```

A valid signature alone is insufficient. A valid Policy fingerprint alone is insufficient. Current-use authority still requires exact cycle equality inherited from GW-027.

## Frozen identities

- Trust Anchor Registry: `8e2d01b176a1aabcc0db4849d1d58b15de659038ee0ee6637957c350ff16bc64`
- Source Authenticity Policy: `4d8caaf1b2237a956959820f90c94bfb117adac11d01e104094456617b81590e`
- Authority Context: `194e83793808371824a946e68673f83391bd6d1b96e4d39fe631548032a2b605`
- Source Plan: `90fc9a2a1b56a688fb986dc9b68798b9655c0f56fdd94fa35f580040215e9566`
- Structural Reference: `a498b08ccf754c2f48bbc9d40d8493bebba93e983e568d609a4164def4b64e32`

## Test gate

`482/482` Source and `482/482` separately installed Wheel.

## Explicit non-claims

No production key protection, TPM/hardware attestation, OS-source authenticity, wall-clock freshness, new hard-budget authority, Safety authority, Qualification authority, numerical RAM reclamation, or Capability RAM ownership.
