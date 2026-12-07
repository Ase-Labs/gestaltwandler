# Chef-Planer Decision – GW-029 v0.29.1

## Decision

**FROZEN – GW-029 Chef-Planer v0.29.1**. Parent: **GW-028 Chef-Planer v0.28.1**.

The external-process signer architecture is accepted, with the process-boundary claim deliberately narrower than privilege or hardware-backed key isolation.

## Candidate findings fixed before freeze

### 1. Session PID was self-reported only

v0.29.0 accepted a re-fingerprinted session with a forged `worker_pid` as long as it was not the main PID. v0.29.1 requires `session.worker_pid == parent_observed_Popen.pid != main_pid`.

### 2. Shared signer RPC was not concurrency-safe

The provider has one stdin/stdout stream. v0.29.1 serializes the complete request/response exchange and independently verifies exact request-nonce correlation for every operation.

### 3. Failed handshake could leave a signer process alive

Signer startup is now transactional. Any failure after process spawn terminates the child before the constructor fails.

### 4. Signing receipts were integrity-replayable but not authority-replayable

`SignerProviderSessionReceipt` now binds the exact GW-029 provisioning policy and authority-context identity. `SigningOperationReceipt.validate_against(...)` revalidates the receipt against the session, provisioning policy, provider registry, GW-028 trust root, canonical signing body and actual Ed25519 signature. Recomputing a receipt SHA after changing worker identity is therefore insufficient.

## Frozen claim

GW-029 proves that the normal reference runtime delegates signing to a distinct spawned process and does not load the reference private-key bytes through its normal signer objects. The parent observes and binds the exact spawned PID; signer death is fail-closed and no fixture-provider fallback occurs.

GW-029 does **not** prove that the parent cannot intentionally open the fixture file, that the child has a different privilege identity, that the signer is sandboxed, or that keys are OS/TPM protected or non-exportable.

## Identities

- Trust Root Registry: `8e2d01b176a1aabcc0db4849d1d58b15de659038ee0ee6637957c350ff16bc64`
- Signer Provisioning Policy: `5b333e7030da62b85aeba1d36a105d71373cf1c50736402e5d52ada9582e0698`
- Provisioning Authority Context: `4bf36f6679b078ba434bbd79fe5ddb9851ceaac27d679dea2962deb42527f828`
- Provider Registry: `9f73edbe528c29619c1bdf388a9edf0cdc1625b14dd6f27889d18eb193ed2d8f`
- Structural Reference: `73ac95bf56c7f0344c0f26236dcb317a90bd101439649c1011c7990ffc6823ce`

## Verification state

Source: **508/508 passed**, with process-sensitive test files executed in fresh Pytest processes where required by the inherited runtime boundary. Final Wheel evidence is stored with the release artifacts.

## Next architecture boundary

The next trust step should be an OS-backed signer provider, not another ordinary Python worker: e.g. Windows CNG/Certificate Store first, then separately TPM-backed/non-exportable-key semantics. Such a mission requires a targeted D:\ Windows/OS hardware gate because the new claim would depend on real platform key-provider behavior.


## Final evidence

- Source: **508/508 passed**
- Separately installed final Wheel: **508/508 passed**
- Structural Reference: `73ac95bf56c7f0344c0f26236dcb317a90bd101439649c1011c7990ffc6823ce`
- Integration Evidence: `61c8164ecb54e39d308f52a82d8ff70bb72f9eaef9d34a96389e2c4270a47d21`
- Freeze Evidence: `6931e79cbe1a1c850f000b555acef03352a0f03ab2e183cc0d65300421e450ff`
- Wheel Reproduction: `6d494695e7a33a3bc9cc8e3063817676fe46b62bcaac6db5824ba7bc62514d08`
- Test Gate: `123a60841fadf535df74c08811b5e260b54e25925dee8ee66316cab2b3db20d1`
- Final Wheel SHA-256: `f41567c39e203a03768da49b8e2de80c8e65ff38e3f58921b4ae5128134f2518`
