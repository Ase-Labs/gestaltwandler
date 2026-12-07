# GW-029 – Trust Root Provisioning / External Signer Authority v0.29.0

Status: **READY FOR CHEF-PLANER REVIEW – NOT SELF-FROZEN**  
Parent: **GW-028 Chef-Planer v0.28.1**

## Purpose

GW-028 proves that a source statement is signed by a key matching an independently configured public trust root. GW-029 moves the signing operation behind an explicit signer-provider boundary so the normal reference runtime no longer loads the private-key fixture into its own objects.

The reference runtime uses:

```text
Gestaltwandler Main Runtime
        |
        | public policy / provider registry / GW-028 trust roots only
        v
ExternalProcessSignerProvider
        |
        | JSON request over stdin/stdout
        v
Dedicated signer child process
        |
        | opens reference_signers.yaml
        | holds Ed25519 private keys in child memory
        v
Ed25519 signature
        |
        v
GW-028 verifies again against SourceTrustAnchorRegistry
```

## Provider classes

### `gw029.reference_fixture_provider.v1`

Development-only in-process provider. It loads `ReferenceSignerStore` into the caller and therefore **does not** satisfy the GW-029 main-runtime key-boundary invariant. It exists only so development/unit scenarios can explicitly choose the old fixture semantics.

### `gw029.external_process_provider.v1`

Reference-runtime provider. The parent process launches a dedicated Python child. The child opens the fixture-key file and validates every private key against the existing GW-028 trust root before serving requests.

The main runtime holds only:

- provider identity and contract;
- provider-registry fingerprint;
- public trust-root identities;
- child PID and worker-instance nonce;
- signing request/operation receipts;
- the **path** to the fixture key store.

It does not instantiate `ReferenceSignerStore` and does not load private-key bytes through the GW-029 runtime path.

## Session handshake

A new external signer process returns a `SignerProviderSessionReceipt` binding:

- provider ID/kind;
- provider contract fingerprint;
- provider registry fingerprint;
- GW-028 trust-anchor registry fingerprint;
- child PID;
- child instance nonce;
- exact adapter → public-key SHA-256 identities.

The main runtime rejects a session if any public-key identity differs from the existing GW-028 configured trust root.

## Sign request

For each GW-028 attestation body, GW-029 sends:

- request nonce;
- provider ID;
- adapter ID;
- trust-anchor ID;
- public-key SHA-256;
- exact signing body;
- SHA-256 of the canonical signing body.

The child rechecks all of those bindings before signing.

The main then verifies the returned signature against the GW-028 `SourceTrustAnchorRegistry` **before** handing the signature back to `SourceAuthenticityAuthority`. GW-028 performs its own existing signature, source, nonce and issuance-ledger checks afterwards.

Therefore GW-029 does not replace or weaken GW-028 verification.

## Fail-closed provider death

If the external signer is absent or dies:

```text
sign request
    ↓
external process unavailable
    ↓
STOP
```

There is no automatic transition to the in-process fixture provider.

## Reference evidence

The 10-cycle reference mission creates:

- 1 validated external signer session;
- 30 external signing operations;
- 30 GW-028 source attestations/receipts;
- the unchanged GW-028/GW-027/GW-026/GW-025 downstream mission.

Final downstream state remains:

```text
cycles_completed = 8
bytes_processed  = 1,064,000
```

## Authority boundary

GW-029 proves a **process-memory lifecycle boundary**, not a production security boundary.

It may claim:

```text
reference signer uses distinct child process        ✓
main GW-029 runtime does not load ReferenceSignerStore ✓
child signs with key matching GW-028 trust root     ✓
provider session/request provenance is bound        ✓
provider death is fail-closed                       ✓
```

It does **not** claim:

```text
OS privilege separation                ✗
security sandbox                        ✗
TPM/CNG key non-exportability           ✗
production key protection               ✗
same-user inability to read fixture file ✗
hardware root of trust                  ✗
raw hardware authenticity               ✗
```

The reference fixture file remains present in the project for reproducible tests. A same-user parent process could read it if malicious code deliberately chose to do so. GW-029 only proves that the **normal reference runtime path** does not load it and that signing is delegated to a distinct process.

## Hard authority remains unchanged

GW-029 cannot:

- select a profile;
- create/remove hard feasibility;
- change Safety;
- change Qualification Authority;
- promote observations into hard RAM/CPU truth;
- claim reclaimed RAM.

All existing `ranking_only` and physical-memory boundaries remain frozen.


## Chef-Planer v0.29.1 normative amendment

The external signer transport is `serialized_nonce_correlated_single_stream_v1`; the session PID must equal the parent-observed `Popen.pid`; startup is transactional and kills the spawned signer on handshake/validation failure; and detached session/signing receipts require semantic validation against the current policy/registry/trust/body/signature context. Fingerprint replay alone is integrity evidence, not signer authority.
