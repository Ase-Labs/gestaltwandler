# GW-030 – Chef-Planer Handoff

Candidate: **GW-030 Windows CNG / OS-Protected Signer Provider v0.30.0**  
Parent: **GW-029 Chef-Planer v0.29.1**  
Status: **AWAITING WINDOWS CNG HARDWARE GATE / NOT SELF-FROZEN**

## Implemented

1. Frozen GW-029 external Ed25519 signer remains mandatory.
2. Every GW-029 `SigningOperationReceipt` is additionally authorized by a GW-030 ECDSA P-256 signature.
3. CNG authorization binds the exact GW-029 operation receipt, request nonce, GW-028 Ed25519 signature digest, adapter identity, GW-028 trust-anchor identity and GW-030 provider session.
4. Outer receipt fingerprint alone is insufficient: ECDSA signature is replay-verified.
5. Local CI uses an explicit emulator that is fail-closed from being promoted to Windows CNG evidence.
6. Windows mode requires a provisioned binding generated from real CNG/Certificate Store state.
7. Real Windows signer uses `NCryptOpenStorageProvider`, `NCryptOpenKey`, and `NCryptSignHash`; private-key bytes are never returned to Python.
8. CNG public key is compared with the certificate public key.
9. Windows binding rejects exportable keys and hardware-provider semantics for this Microsoft Software KSP reference policy.
10. TPM/hardware attestation remains explicitly false.

## Candidate test state

```text
508 inherited GW-029 tests
 14 GW-030 tests
----------------------------
522 / 522 Source PASSED
```

The installed-wheel gate is built and run separately before delivery.

## Hardware gate required

Run `tools/GW030_Run_Windows_CNG_Gate.ps1` on the exact frozen workstation. The gate:

- rechecks the GW-019 hardware identity;
- provisions a non-exportable ECDSA P-256 key/certificate under Microsoft Software KSP / CurrentUser\My;
- probes NCrypt properties;
- verifies private export failure;
- runs the full 10-cycle mission with 30 dual authorizations;
- returns one ZIP for Chef-Planer review.

## Review boundaries

The key architectural decision for review is the **dual-root composition**:

```text
GW-028 Ed25519 = frozen source-adapter signature root
GW-030 CNG ECDSA = additional OS-managed authorization root
```

GW-030 intentionally does not replace the frozen Ed25519 root because Microsoft Software KSP does not provide the same Ed25519 signing primitive.
