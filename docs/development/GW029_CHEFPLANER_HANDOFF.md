# GW-029 Chef-Planer Handoff / Freeze Record

Status: **FROZEN – CHEF-PLANER v0.29.1**  
Parent: **GW-028 Chef-Planer v0.28.1**

The submitted v0.29.0 candidate introduced the external signer process. Chef-Planer v0.29.1 freezes the architecture only after adding exact parent-observed PID binding, serialized request/response RPC with nonce correlation, transactional child cleanup on failed startup, and semantic session/signing-receipt replay.

Frozen identities:

- GW-028 Trust Root Registry: `8e2d01b176a1aabcc0db4849d1d58b15de659038ee0ee6637957c350ff16bc64`
- GW-029 Provisioning Policy: `5b333e7030da62b85aeba1d36a105d71373cf1c50736402e5d52ada9582e0698`
- GW-029 Authority Context: `4bf36f6679b078ba434bbd79fe5ddb9851ceaac27d679dea2962deb42527f828`
- GW-029 Provider Registry: `9f73edbe528c29619c1bdf388a9edf0cdc1625b14dd6f27889d18eb193ed2d8f`
- Structural Reference: `73ac95bf56c7f0344c0f26236dcb317a90bd101439649c1011c7990ffc6823ce`

Frozen claim: the normal reference runtime delegates exact GW-028 signing bodies to a distinct spawned signer process and does not load the reference private-key bytes through its normal signer objects. This is **not** privilege separation, a sandbox, OS-protected key storage, CNG/TPM non-exportability, production key protection, or hardware attestation.

Final gate: **508/508 Source** and **508/508 separately installed final Wheel**. No Windows workstation gate is required because GW-029 makes no Windows-/TPM-/CNG-specific claim.
