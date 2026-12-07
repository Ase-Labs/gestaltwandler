# GW-030 – Windows CNG / OS-Protected Signer Provider v0.30.0

Status: **CANDIDATE – AWAITING WINDOWS CNG HARDWARE GATE – NOT SELF-FROZEN**

Parent: **GW-029 Chef-Planer v0.29.1**

## Purpose

GW-030 adds an OS-managed Windows CNG authorization layer without reinterpreting the frozen GW-028 Ed25519 trust root.

The frozen chain remains:

```text
GW-029 external Ed25519 signer
        ↓
GW-028 Ed25519 trust-root validation
        ↓
GW-027 provenance/freshness
        ↓
GW-026 profile authority
```

GW-030 adds an additional required authorization:

```text
GW-029 SigningOperationReceipt
        ↓
canonical GW-030 authorization body
        ↓ SHA-256
Windows CNG ECDSA P-256 key handle
        ↓
CngAuthorizationReceipt
        ↓
only then may the frozen GW-028/GW-027/GW-026 chain continue
```

## Why GW-030 does not replace Ed25519

The Microsoft Software Key Storage Provider documents ECDSA P-256/P-384/P-521 signing support. The frozen GW-028 root is Ed25519. GW-030 therefore does **not** silently change GW-028 signature semantics. The CNG signature is an additional authorization over the exact frozen GW-029 signing operation.

## Windows reference provider

The hardware gate provisions a dedicated self-signed ECDSA P-256 certificate in:

```text
Cert:\CurrentUser\My
```

using:

```text
Microsoft Software Key Storage Provider
KeyExportPolicy = NonExportable
KeyUsage = DigitalSignature
```

The Python signer child opens the persisted key by **NCrypt key handle**. It receives no private-key bytes.

The real gate must prove:

- exact previously frozen GW-019 workstation identity;
- exact KSP name;
- CurrentUser/My certificate-store binding;
- ECDSA P-256 key identity;
- CNG export policy value `0`;
- private-key export attempt fails;
- CNG public point equals certificate public key;
- signer child PID differs from main PID;
- 30/30 GW-029 operations also receive valid CNG authorization;
- GW-028 Ed25519 verification remains required and unchanged.

## Deliberate non-claims

GW-030 does **not** claim:

- TPM backing;
- Microsoft Platform Crypto Provider use;
- hardware attestation;
- Secure Boot attestation;
- kernel attestation;
- machine-store identity;
- privilege separation by Windows user;
- a security sandbox;
- universal production key protection;
- that a certificate-store identity is hardware identity.

`Microsoft Software Key Storage Provider` is explicitly treated as a software KSP. A future TPM provider requires a separate mission and separate hardware scope.

## Local reference emulator

Non-Windows CI uses `gw030.reference_cng_emulator.v1` only to exercise the dual-authorization contract. Its key exists in Python memory and is exportable. It is explicitly **not CNG evidence** and **not OS-protection evidence**.

## Authority boundary

GW-030 cannot:

- select a profile;
- alter hard feasibility;
- alter Safety;
- alter Qualification Authority;
- alter GW-028 verification semantics.

The downstream planning authority remains `ranking_only`.
