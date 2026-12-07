from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import subprocess
import sys
import threading
from pathlib import Path
from typing import Literal

import yaml
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .experience import canonical_sha256
from .signer_provisioning import (
    ExternalProcessSignerProvider,
    SignerProvisioningPolicy,
    SigningOperationReceipt,
    TrustProvisionedSourceRuntime,
)
from .source_attestation import SourceAdapterContract, SourceTrustAnchorRegistry

POLICY_SCHEMA = "gestaltwandler.gw030_windows_cng_policy.v1"
BINDING_SCHEMA = "gestaltwandler.gw030_cng_provisioned_binding.v1"
SESSION_SCHEMA = "gestaltwandler.gw030_cng_provider_session.v1"
AUTH_RECEIPT_SCHEMA = "gestaltwandler.gw030_cng_authorization_receipt.v1"
REFERENCE_SCHEMA = "gestaltwandler.gw030_cng_reference.v1"
STRUCTURAL_SCHEMA = "gestaltwandler.gw030_cng_structure.v1"
WINDOWS_GATE_SCHEMA = "gestaltwandler.gw030_windows_cng_gate_validation.v1"


def _canonical_bytes(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _valid_sha(value: str, *, label: str) -> str:
    value = value.lower()
    if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
        raise ValueError(f"{label} must be SHA-256 hex")
    return value


def _valid_hex_thumbprint(value: str) -> str:
    clean = value.replace(" ", "").upper()
    if not clean or any(ch not in "0123456789ABCDEF" for ch in clean):
        raise ValueError("GW-030 certificate thumbprint must be hex")
    return clean


def _p1363_from_der(signature_der: bytes) -> bytes:
    r, s = utils.decode_dss_signature(signature_der)
    return r.to_bytes(32, "big") + s.to_bytes(32, "big")


def _der_from_p1363(signature: bytes) -> bytes:
    if len(signature) != 64:
        raise ValueError("GW-030 ECDSA P-256 signature must be 64-byte IEEE-P1363")
    r = int.from_bytes(signature[:32], "big")
    s = int.from_bytes(signature[32:], "big")
    return utils.encode_dss_signature(r, s)


class WindowsCngProvisioningPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[POLICY_SCHEMA] = Field(alias="schema")
    policy_id: Literal["gw030.windows_cng_software_ksp_reference_policy_v1"]
    authority: Literal["additional_os_protected_signing_authorization_only"]
    parent_gw029_policy_fingerprint: str
    parent_gw029_authority_context_fingerprint: str
    parent_gw029_provider_registry_fingerprint: str
    parent_gw028_trust_anchor_registry_fingerprint: str
    windows_provider_id: Literal["gw030.windows_cng_software_ksp_provider.v1"]
    reference_emulator_id: Literal["gw030.reference_cng_emulator.v1"]
    required_platform: Literal["Windows"]
    required_ksp_name: Literal["Microsoft Software Key Storage Provider"]
    required_certificate_store: Literal["CurrentUser/My"]
    required_algorithm: Literal["ECDSA_P256"]
    required_hash_algorithm: Literal["SHA256"]
    required_export_policy: Literal["non_exportable"]
    private_key_access_semantics: Literal["os_managed_key_handle_no_python_private_bytes_v1"]
    cng_authorization_semantics: Literal["cng_ecdsa_authorizes_each_gw029_ed25519_signing_operation_v1"]
    cng_directly_replaces_gw028_ed25519: Literal[False]
    gw029_ed25519_signature_remains_required: Literal[True]
    microsoft_software_ksp_is_tpm: Literal[False]
    tpm_backing_claimed: Literal[False]
    hardware_attestation_claimed: Literal[False]
    secure_boot_attestation_claimed: Literal[False]
    certificate_store_identity_is_hardware_identity: Literal[False]
    private_key_non_exportability_requires_windows_gate: Literal[True]
    main_python_runtime_may_receive_cng_private_key_bytes: Literal[False]
    may_change_gw028_verification_semantics: Literal[False]
    may_select_profile: Literal[False]
    may_change_hard_feasibility: Literal[False]
    may_change_safety: Literal[False]
    may_change_qualification_authority: Literal[False]

    @field_validator(
        "parent_gw029_policy_fingerprint",
        "parent_gw029_authority_context_fingerprint",
        "parent_gw029_provider_registry_fingerprint",
        "parent_gw028_trust_anchor_registry_fingerprint",
    )
    @classmethod
    def sha(cls, value: str) -> str:
        return _valid_sha(value, label="GW-030 parent identity")

    @classmethod
    def from_yaml(cls, path: str | Path) -> "WindowsCngProvisioningPolicy":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))


class CngProvisionedBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[BINDING_SCHEMA] = Field(alias="schema")
    provider_kind: Literal["reference_emulator", "windows_cng"]
    provider_id: str = Field(min_length=1)
    platform: str = Field(min_length=1)
    ksp_name: str = Field(min_length=1)
    certificate_store: str = Field(min_length=1)
    certificate_thumbprint: str = Field(min_length=1)
    certificate_subject: str = Field(min_length=1)
    certificate_der_b64: str = Field(min_length=1)
    certificate_sha256: str
    key_name: str = Field(min_length=1)
    unique_key_name: str = Field(min_length=1)
    algorithm_group: str = Field(min_length=1)
    algorithm_name: str = Field(min_length=1)
    key_length_bits: int = Field(gt=0)
    export_policy_value: int = Field(ge=0)
    key_usage_value: int = Field(ge=0)
    key_type_value: int = Field(ge=0)
    provider_impl_type_value: int = Field(ge=0)
    public_spki_b64: str = Field(min_length=1)
    public_key_sha256: str
    non_exportable_policy_observed: bool
    private_export_attempt_succeeded: bool
    private_key_bytes_exported_to_python: Literal[False]
    tpm_backed_claimed: Literal[False]
    hardware_attestation_claimed: Literal[False]

    @field_validator("certificate_sha256", "public_key_sha256")
    @classmethod
    def sha(cls, value: str) -> str:
        return _valid_sha(value, label="GW-030 CNG binding identity")

    @field_validator("certificate_thumbprint")
    @classmethod
    def thumbprint(cls, value: str) -> str:
        return _valid_hex_thumbprint(value)

    @model_validator(mode="after")
    def bind_public_material(self) -> "CngProvisionedBinding":
        try:
            cert = base64.b64decode(self.certificate_der_b64, validate=True)
            spki = base64.b64decode(self.public_spki_b64, validate=True)
        except Exception as exc:  # noqa: BLE001
            raise ValueError("GW-030 binding public material is invalid base64") from exc
        if hashlib.sha256(cert).hexdigest() != self.certificate_sha256:
            raise ValueError("GW-030 certificate SHA does not bind certificate bytes")
        if hashlib.sha256(spki).hexdigest() != self.public_key_sha256:
            raise ValueError("GW-030 public-key SHA does not bind SPKI bytes")
        try:
            public = serialization.load_der_public_key(spki)
        except Exception as exc:  # noqa: BLE001
            raise ValueError("GW-030 SPKI cannot be parsed") from exc
        if not isinstance(public, ec.EllipticCurvePublicKey) or not isinstance(public.curve, ec.SECP256R1):
            raise ValueError("GW-030 reference provider requires ECDSA P-256 public key")
        return self

    @classmethod
    def from_json(cls, path: str | Path) -> "CngProvisionedBinding":
        return cls.model_validate(json.loads(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))

    def validate_against_policy(self, policy: WindowsCngProvisioningPolicy, *, require_windows: bool) -> "CngProvisionedBinding":
        if require_windows:
            if self.provider_kind != "windows_cng":
                raise RuntimeError("GW-030 hardware use requires windows_cng binding")
            if self.provider_id != policy.windows_provider_id:
                raise RuntimeError("GW-030 Windows provider identity mismatch")
            if self.platform != policy.required_platform:
                raise RuntimeError("GW-030 Windows binding platform mismatch")
            if self.ksp_name != policy.required_ksp_name:
                raise RuntimeError("GW-030 Windows binding KSP mismatch")
            if self.certificate_store != policy.required_certificate_store:
                raise RuntimeError("GW-030 Windows certificate-store scope mismatch")
            if self.algorithm_group != "ECDSA" or self.algorithm_name not in {"ECDSA_P256", "ECDSA"}:
                raise RuntimeError("GW-030 Windows binding algorithm mismatch")
            if self.key_length_bits != 256:
                raise RuntimeError("GW-030 Windows binding key length mismatch")
            if self.export_policy_value != 0 or not self.non_exportable_policy_observed:
                raise RuntimeError("GW-030 Windows key is not proven non-exportable by CNG export policy")
            if self.private_export_attempt_succeeded:
                raise RuntimeError("GW-030 Windows private-key export attempt unexpectedly succeeded")
            # Microsoft Software KSP is software based. A TPM claim belongs to a later provider/scope.
            if self.provider_impl_type_value & 0x1:
                raise RuntimeError("GW-030 Microsoft Software KSP reference unexpectedly reports hardware provider")
        else:
            if self.provider_kind != "reference_emulator" or self.provider_id != policy.reference_emulator_id:
                raise RuntimeError("GW-030 local reference requires explicit non-authoritative emulator binding")
        return self


class CngProviderSessionReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[SESSION_SCHEMA] = Field(alias="schema")
    provider_kind: Literal["reference_emulator", "windows_cng"]
    provider_id: str
    policy_fingerprint: str
    binding_fingerprint: str
    parent_gw029_session_fingerprint: str
    worker_pid: int | None
    parent_observed_spawned_pid: int | None
    worker_instance_nonce: str = Field(min_length=16)
    process_boundary_verified: bool
    os_protected_private_key_verified: bool
    fingerprint: str

    @field_validator("policy_fingerprint", "binding_fingerprint", "parent_gw029_session_fingerprint", "fingerprint")
    @classmethod
    def sha(cls, value: str) -> str:
        return _valid_sha(value, label="GW-030 session identity")

    def replay_fingerprint(self) -> str:
        body = self.model_dump(mode="json", by_alias=True)
        claimed = body.pop("fingerprint")
        actual = canonical_sha256(body)
        if actual != claimed:
            raise RuntimeError("GW-030 CNG provider session fingerprint mismatch")
        return actual

    def validate_against(
        self,
        *,
        policy: WindowsCngProvisioningPolicy,
        binding: CngProvisionedBinding,
        parent_gw029_session_fingerprint: str,
        require_windows: bool,
    ) -> "CngProviderSessionReceipt":
        self.replay_fingerprint()
        binding.validate_against_policy(policy, require_windows=require_windows)
        if self.policy_fingerprint != policy.fingerprint:
            raise RuntimeError("GW-030 CNG session policy drift")
        if self.binding_fingerprint != binding.fingerprint:
            raise RuntimeError("GW-030 CNG session binding drift")
        if self.parent_gw029_session_fingerprint != parent_gw029_session_fingerprint:
            raise RuntimeError("GW-030 CNG session parent GW-029 session drift")
        if self.provider_id != binding.provider_id or self.provider_kind != binding.provider_kind:
            raise RuntimeError("GW-030 CNG session provider identity drift")
        if require_windows:
            if not self.process_boundary_verified or not self.os_protected_private_key_verified:
                raise RuntimeError("GW-030 Windows CNG session lacks required process/OS protection evidence")
            if self.worker_pid is None or self.parent_observed_spawned_pid is None:
                raise RuntimeError("GW-030 Windows CNG session lacks process identity")
            if self.worker_pid != self.parent_observed_spawned_pid:
                raise RuntimeError("GW-030 CNG session reported PID differs from parent-observed PID")
            if self.worker_pid == os.getpid():
                raise RuntimeError("GW-030 CNG signer did not cross process boundary")
        else:
            if self.os_protected_private_key_verified:
                raise RuntimeError("GW-030 reference emulator may not claim OS-protected private key")
        return self


def build_cng_authorization_body(
    *,
    policy: WindowsCngProvisioningPolicy,
    binding: CngProvisionedBinding,
    session: CngProviderSessionReceipt,
    gw029_receipt: SigningOperationReceipt,
    ed25519_signature: bytes,
) -> dict:
    return {
        "schema": "gestaltwandler.gw030_cng_authorization_body.v1",
        "authority": "cng_additional_authorization_over_frozen_gw029_signing_operation",
        "policy_fingerprint": policy.fingerprint,
        "binding_fingerprint": binding.fingerprint,
        "provider_session_fingerprint": session.fingerprint,
        "parent_gw029_signing_receipt_fingerprint": gw029_receipt.fingerprint,
        "parent_gw029_provider_session_fingerprint": gw029_receipt.provider_session_fingerprint,
        "adapter_id": gw029_receipt.adapter_id,
        "gw028_trust_anchor_id": gw029_receipt.trust_anchor_id,
        "gw028_public_key_sha256": gw029_receipt.public_key_sha256,
        "gw028_signing_body_sha256": gw029_receipt.signing_body_sha256,
        "gw028_ed25519_signature_sha256": hashlib.sha256(ed25519_signature).hexdigest(),
        "gw029_request_nonce": gw029_receipt.request_nonce,
        "cng_public_key_sha256": binding.public_key_sha256,
    }


class CngAuthorizationReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[AUTH_RECEIPT_SCHEMA] = Field(alias="schema")
    provider_session_fingerprint: str
    binding_fingerprint: str
    policy_fingerprint: str
    parent_gw029_signing_receipt_fingerprint: str
    adapter_id: str
    authorization_body_sha256: str
    signature_format: Literal["ieee_p1363_fixed_field_concatenation_64_v1"]
    signature_b64: str
    signature_sha256: str
    fingerprint: str

    @field_validator(
        "provider_session_fingerprint",
        "binding_fingerprint",
        "policy_fingerprint",
        "parent_gw029_signing_receipt_fingerprint",
        "authorization_body_sha256",
        "signature_sha256",
        "fingerprint",
    )
    @classmethod
    def sha(cls, value: str) -> str:
        return _valid_sha(value, label="GW-030 authorization identity")

    @model_validator(mode="after")
    def signature_shape(self) -> "CngAuthorizationReceipt":
        try:
            sig = base64.b64decode(self.signature_b64, validate=True)
        except Exception as exc:  # noqa: BLE001
            raise ValueError("GW-030 CNG authorization signature is invalid base64") from exc
        if len(sig) != 64:
            raise ValueError("GW-030 CNG authorization signature must be 64-byte P1363")
        if hashlib.sha256(sig).hexdigest() != self.signature_sha256:
            raise ValueError("GW-030 CNG authorization signature SHA mismatch")
        return self

    def replay_fingerprint(self) -> str:
        body = self.model_dump(mode="json", by_alias=True)
        claimed = body.pop("fingerprint")
        actual = canonical_sha256(body)
        if actual != claimed:
            raise RuntimeError("GW-030 CNG authorization receipt fingerprint mismatch")
        return actual

    def validate_against(
        self,
        *,
        policy: WindowsCngProvisioningPolicy,
        binding: CngProvisionedBinding,
        session: CngProviderSessionReceipt,
        gw029_receipt: SigningOperationReceipt,
        ed25519_signature: bytes,
        require_windows: bool,
    ) -> "CngAuthorizationReceipt":
        self.replay_fingerprint()
        session.validate_against(
            policy=policy,
            binding=binding,
            parent_gw029_session_fingerprint=gw029_receipt.provider_session_fingerprint,
            require_windows=require_windows,
        )
        if self.policy_fingerprint != policy.fingerprint or self.binding_fingerprint != binding.fingerprint:
            raise RuntimeError("GW-030 CNG authorization policy/binding drift")
        if self.provider_session_fingerprint != session.fingerprint:
            raise RuntimeError("GW-030 CNG authorization session drift")
        if self.parent_gw029_signing_receipt_fingerprint != gw029_receipt.fingerprint:
            raise RuntimeError("GW-030 CNG authorization parent signing receipt drift")
        if self.adapter_id != gw029_receipt.adapter_id:
            raise RuntimeError("GW-030 CNG authorization adapter drift")
        body = build_cng_authorization_body(
            policy=policy,
            binding=binding,
            session=session,
            gw029_receipt=gw029_receipt,
            ed25519_signature=ed25519_signature,
        )
        digest = hashlib.sha256(_canonical_bytes(body)).digest()
        if self.authorization_body_sha256 != digest.hex():
            raise RuntimeError("GW-030 CNG authorization body digest drift")
        signature = base64.b64decode(self.signature_b64, validate=True)
        public = serialization.load_der_public_key(base64.b64decode(binding.public_spki_b64))
        if not isinstance(public, ec.EllipticCurvePublicKey):
            raise RuntimeError("GW-030 provisioned CNG public key is not EC")
        try:
            public.verify(_der_from_p1363(signature), digest, ec.ECDSA(utils.Prehashed(hashes.SHA256())))
        except InvalidSignature as exc:
            raise RuntimeError("GW-030 CNG authorization signature does not verify") from exc
        return self


class ReferenceCngEmulatorProvider:
    """Non-authoritative contract emulator.

    It exercises the GW-030 dual-authorization data model on non-Windows CI, but the
    private key deliberately exists in the Python process. It MUST NOT be used as
    evidence of CNG, OS key protection, non-exportability, or Certificate Store use.
    """

    def __init__(self, *, policy: WindowsCngProvisioningPolicy, parent_session_fingerprint: str) -> None:
        self.policy = policy
        self._private = ec.generate_private_key(ec.SECP256R1())
        spki = self._private.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        fake_cert = b"GW030-REFERENCE-EMULATOR-CERTIFICATE-NOT-X509" + spki
        self.binding = CngProvisionedBinding.model_validate(
            {
                "schema": BINDING_SCHEMA,
                "provider_kind": "reference_emulator",
                "provider_id": policy.reference_emulator_id,
                "platform": sys.platform,
                "ksp_name": "GW030 Reference Emulator - NOT CNG",
                "certificate_store": "none",
                "certificate_thumbprint": hashlib.sha1(fake_cert).hexdigest(),  # noqa: S324 - identifier only
                "certificate_subject": "CN=GW030 Reference Emulator - NOT CNG",
                "certificate_der_b64": base64.b64encode(fake_cert).decode("ascii"),
                "certificate_sha256": hashlib.sha256(fake_cert).hexdigest(),
                "key_name": "ephemeral-python-fixture",
                "unique_key_name": secrets.token_hex(16),
                "algorithm_group": "ECDSA",
                "algorithm_name": "ECDSA_P256",
                "key_length_bits": 256,
                "export_policy_value": 1,
                "key_usage_value": 2,
                "key_type_value": 0,
                "provider_impl_type_value": 2,
                "public_spki_b64": base64.b64encode(spki).decode("ascii"),
                "public_key_sha256": hashlib.sha256(spki).hexdigest(),
                "non_exportable_policy_observed": False,
                "private_export_attempt_succeeded": True,
                "private_key_bytes_exported_to_python": False,
                "tpm_backed_claimed": False,
                "hardware_attestation_claimed": False,
            }
        )
        body = {
            "schema": SESSION_SCHEMA,
            "provider_kind": "reference_emulator",
            "provider_id": policy.reference_emulator_id,
            "policy_fingerprint": policy.fingerprint,
            "binding_fingerprint": self.binding.fingerprint,
            "parent_gw029_session_fingerprint": parent_session_fingerprint,
            "worker_pid": None,
            "parent_observed_spawned_pid": None,
            "worker_instance_nonce": secrets.token_hex(24),
            "process_boundary_verified": False,
            "os_protected_private_key_verified": False,
        }
        self.session = CngProviderSessionReceipt.model_validate({**body, "fingerprint": canonical_sha256(body)})
        self.receipts: list[CngAuthorizationReceipt] = []

    def authorize(self, *, gw029_receipt: SigningOperationReceipt, ed25519_signature: bytes) -> CngAuthorizationReceipt:
        body = build_cng_authorization_body(
            policy=self.policy,
            binding=self.binding,
            session=self.session,
            gw029_receipt=gw029_receipt,
            ed25519_signature=ed25519_signature,
        )
        digest = hashlib.sha256(_canonical_bytes(body)).digest()
        der = self._private.sign(digest, ec.ECDSA(utils.Prehashed(hashes.SHA256())))
        sig = _p1363_from_der(der)
        receipt_body = {
            "schema": AUTH_RECEIPT_SCHEMA,
            "provider_session_fingerprint": self.session.fingerprint,
            "binding_fingerprint": self.binding.fingerprint,
            "policy_fingerprint": self.policy.fingerprint,
            "parent_gw029_signing_receipt_fingerprint": gw029_receipt.fingerprint,
            "adapter_id": gw029_receipt.adapter_id,
            "authorization_body_sha256": digest.hex(),
            "signature_format": "ieee_p1363_fixed_field_concatenation_64_v1",
            "signature_b64": base64.b64encode(sig).decode("ascii"),
            "signature_sha256": hashlib.sha256(sig).hexdigest(),
        }
        receipt = CngAuthorizationReceipt.model_validate(
            {**receipt_body, "fingerprint": canonical_sha256(receipt_body)}
        )
        receipt.validate_against(
            policy=self.policy,
            binding=self.binding,
            session=self.session,
            gw029_receipt=gw029_receipt,
            ed25519_signature=ed25519_signature,
            require_windows=False,
        )
        self.receipts.append(receipt)
        return receipt

    def close(self) -> None:
        self._private = None  # type: ignore[assignment]


class WindowsCngExternalAuthorizationProvider:
    """Windows-only CNG signer using a persisted CNG key handle in a child process."""

    def __init__(
        self,
        *,
        project_root: str | Path,
        policy: WindowsCngProvisioningPolicy,
        binding: CngProvisionedBinding,
        parent_session_fingerprint: str,
    ) -> None:
        if os.name != "nt":
            raise RuntimeError("GW-030 Windows CNG provider can only run on Windows")
        self.root = Path(project_root).resolve()
        self.policy = policy
        self.binding = binding.validate_against_policy(policy, require_windows=True)
        self.parent_session_fingerprint = parent_session_fingerprint
        self._proc: subprocess.Popen[str] | None = None
        self._spawned_pid: int | None = None
        self._session: CngProviderSessionReceipt | None = None
        self._receipts: list[CngAuthorizationReceipt] = []
        self._io_lock = threading.RLock()
        self._start()

    @property
    def session(self) -> CngProviderSessionReceipt:
        if self._session is None:
            raise RuntimeError("GW-030 Windows CNG provider lacks validated session")
        return self._session

    @property
    def receipts(self) -> tuple[CngAuthorizationReceipt, ...]:
        return tuple(self._receipts)

    def _send(self, payload: dict) -> dict:
        with self._io_lock:
            proc = self._proc
            if proc is None or proc.poll() is not None or proc.stdin is None or proc.stdout is None:
                raise RuntimeError("GW-030 Windows CNG signer process is not active")
            proc.stdin.write(json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n")
            proc.stdin.flush()
            line = proc.stdout.readline()
            if not line:
                raise RuntimeError("GW-030 Windows CNG signer closed response stream")
            data = json.loads(line)
            if data.get("request_nonce") != payload.get("request_nonce"):
                raise RuntimeError("GW-030 Windows CNG signer request nonce mismatch")
            if data.get("ok") is not True:
                raise RuntimeError(f"GW-030 Windows CNG signer rejected request: {data.get('error')}")
            return data

    def _start(self) -> None:
        binding_path = self.root / "data" / "windows_cng" / "provisioned_binding.json"
        if not binding_path.exists():
            raise RuntimeError("GW-030 provisioned Windows CNG binding file is missing")
        cmd = [
            sys.executable,
            "-m",
            "gestaltwandler.windows_cng_worker",
            "--binding",
            str(binding_path),
        ]
        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            cwd=str(self.root),
        )
        self._spawned_pid = self._proc.pid
        try:
            hello = self._send({"op": "hello", "request_nonce": secrets.token_hex(24)})
            body = {
                "schema": SESSION_SCHEMA,
                "provider_kind": "windows_cng",
                "provider_id": self.binding.provider_id,
                "policy_fingerprint": self.policy.fingerprint,
                "binding_fingerprint": self.binding.fingerprint,
                "parent_gw029_session_fingerprint": self.parent_session_fingerprint,
                "worker_pid": hello["worker_pid"],
                "parent_observed_spawned_pid": self._spawned_pid,
                "worker_instance_nonce": hello["worker_instance_nonce"],
                "process_boundary_verified": hello["worker_pid"] == self._spawned_pid and hello["worker_pid"] != os.getpid(),
                "os_protected_private_key_verified": bool(hello["os_protected_private_key_verified"]),
            }
            self._session = CngProviderSessionReceipt.model_validate(
                {**body, "fingerprint": canonical_sha256(body)}
            )
            self.session.validate_against(
                policy=self.policy,
                binding=self.binding,
                parent_gw029_session_fingerprint=self.parent_session_fingerprint,
                require_windows=True,
            )
            if hello.get("binding_fingerprint") != self.binding.fingerprint:
                raise RuntimeError("GW-030 Windows CNG child binding fingerprint mismatch")
            if hello.get("public_key_sha256") != self.binding.public_key_sha256:
                raise RuntimeError("GW-030 Windows CNG child public-key identity mismatch")
        except Exception:
            self.close(force=True)
            raise

    def authorize(self, *, gw029_receipt: SigningOperationReceipt, ed25519_signature: bytes) -> CngAuthorizationReceipt:
        body = build_cng_authorization_body(
            policy=self.policy,
            binding=self.binding,
            session=self.session,
            gw029_receipt=gw029_receipt,
            ed25519_signature=ed25519_signature,
        )
        digest = hashlib.sha256(_canonical_bytes(body)).hexdigest()
        response = self._send(
            {
                "op": "sign_hash",
                "request_nonce": secrets.token_hex(24),
                "binding_fingerprint": self.binding.fingerprint,
                "digest_hex": digest,
            }
        )
        if response.get("digest_hex") != digest:
            raise RuntimeError("GW-030 Windows CNG signer digest response mismatch")
        sig = base64.b64decode(response["signature_b64"], validate=True)
        receipt_body = {
            "schema": AUTH_RECEIPT_SCHEMA,
            "provider_session_fingerprint": self.session.fingerprint,
            "binding_fingerprint": self.binding.fingerprint,
            "policy_fingerprint": self.policy.fingerprint,
            "parent_gw029_signing_receipt_fingerprint": gw029_receipt.fingerprint,
            "adapter_id": gw029_receipt.adapter_id,
            "authorization_body_sha256": digest,
            "signature_format": "ieee_p1363_fixed_field_concatenation_64_v1",
            "signature_b64": base64.b64encode(sig).decode("ascii"),
            "signature_sha256": hashlib.sha256(sig).hexdigest(),
        }
        receipt = CngAuthorizationReceipt.model_validate(
            {**receipt_body, "fingerprint": canonical_sha256(receipt_body)}
        )
        receipt.validate_against(
            policy=self.policy,
            binding=self.binding,
            session=self.session,
            gw029_receipt=gw029_receipt,
            ed25519_signature=ed25519_signature,
            require_windows=True,
        )
        self._receipts.append(receipt)
        return receipt

    def close(self, *, force: bool = False) -> None:
        proc = self._proc
        if proc is None:
            return
        if proc.poll() is None and not force:
            try:
                self._send({"op": "shutdown", "request_nonce": secrets.token_hex(24)})
            except Exception:
                pass
        if proc.poll() is None:
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill(); proc.wait(timeout=2)
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass
        self._proc = None


class CngAuthorizedSignerProvider:
    """Wrap frozen GW-029 Ed25519 provider with required GW-030 CNG authorization."""

    def __init__(self, *, inner: ExternalProcessSignerProvider, cng_provider: object) -> None:
        self.inner = inner
        self.cng_provider = cng_provider
        self.provider_id = inner.provider_id
        self.provider_kind = inner.provider_kind
        self.private_key_material_loaded_in_main_process = inner.private_key_material_loaded_in_main_process
        self.adapter_ids = inner.adapter_ids
        self._cng_receipts: list[CngAuthorizationReceipt] = []

    @property
    def signing_receipts(self):
        return self.inner.signing_receipts

    @property
    def cng_authorization_receipts(self) -> tuple[CngAuthorizationReceipt, ...]:
        return tuple(self._cng_receipts)

    @property
    def session_receipt(self):
        return self.inner.session_receipt

    @property
    def spawned_pid(self):
        return self.inner.spawned_pid

    @property
    def worker_pid(self):
        return self.inner.worker_pid

    def validate_bindings(self, *, policy, trust_anchors: SourceTrustAnchorRegistry) -> None:
        self.inner.validate_bindings(policy=policy, trust_anchors=trust_anchors)

    def sign_attestation(self, *, adapter: SourceAdapterContract, body: dict) -> bytes:
        signature = self.inner.sign_attestation(adapter=adapter, body=body)
        op = self.inner.signing_receipts[-1]
        receipt = self.cng_provider.authorize(gw029_receipt=op, ed25519_signature=signature)
        self._cng_receipts.append(receipt)
        return signature

    def close(self) -> None:
        try:
            self.cng_provider.close()
        finally:
            self.inner.close()


class CngAuthorizedSourceRuntime(TrustProvisionedSourceRuntime):
    """GW-030 reference runtime.

    Local mode uses an explicit emulator and therefore proves only contract composition.
    Windows mode requires the provisioned CNG binding generated by the hardware gate.
    """

    def __init__(self, project_root: str | Path, *, mode: Literal["reference_emulator", "windows_cng"] = "reference_emulator") -> None:
        super().__init__(project_root)
        self.cng_policy = WindowsCngProvisioningPolicy.from_yaml(
            self.root / "config" / "windows_cng" / "policy.yaml"
        )
        self._validate_cng_parent_bindings()
        inner = self.signing_provider
        if mode == "reference_emulator":
            self.cng_provider = ReferenceCngEmulatorProvider(
                policy=self.cng_policy,
                parent_session_fingerprint=inner.session_receipt.fingerprint,
            )
            self.require_windows = False
        else:
            binding = CngProvisionedBinding.from_json(
                self.root / "data" / "windows_cng" / "provisioned_binding.json"
            )
            self.cng_provider = WindowsCngExternalAuthorizationProvider(
                project_root=self.root,
                policy=self.cng_policy,
                binding=binding,
                parent_session_fingerprint=inner.session_receipt.fingerprint,
            )
            self.require_windows = True
        self.gw029_signing_provider = inner
        self.signing_provider = CngAuthorizedSignerProvider(inner=inner, cng_provider=self.cng_provider)
        self.authority.signing_provider = self.signing_provider
        self.authority.validate_bindings()
        self.mode = mode

    def _validate_cng_parent_bindings(self) -> None:
        if self.cng_policy.parent_gw029_policy_fingerprint != self.provisioning_policy.fingerprint:
            raise RuntimeError("GW-030 parent GW-029 policy mismatch")
        if self.cng_policy.parent_gw029_authority_context_fingerprint != self.provisioning_context.fingerprint:
            raise RuntimeError("GW-030 parent GW-029 authority context mismatch")
        if self.cng_policy.parent_gw029_provider_registry_fingerprint != self.provider_registry.fingerprint:
            raise RuntimeError("GW-030 parent GW-029 provider registry mismatch")
        if self.cng_policy.parent_gw028_trust_anchor_registry_fingerprint != self.trust_anchors.fingerprint:
            raise RuntimeError("GW-030 parent GW-028 trust-root registry mismatch")

    def run(self, *, observe_processes: bool = True) -> dict:
        parent = super().run(observe_processes=observe_processes)
        cng_receipts = [r.model_dump(mode="json", by_alias=True) for r in self.signing_provider.cng_authorization_receipts]
        binding = self.cng_provider.binding
        session = self.cng_provider.session
        result = {
            "schema": REFERENCE_SCHEMA,
            "mode": self.mode,
            "authority": "gw030_additional_cng_authorization_then_frozen_gw029_gw028_chain",
            "cng_policy_fingerprint": self.cng_policy.fingerprint,
            "cng_binding": binding.model_dump(mode="json", by_alias=True),
            "cng_binding_fingerprint": binding.fingerprint,
            "cng_provider_session": session.model_dump(mode="json", by_alias=True),
            "cng_authorization_receipts": cng_receipts,
            "gw029_runtime": parent,
            "boundaries": {
                "gw028_ed25519_remains_required": True,
                "cng_is_additional_authorization_not_replacement": True,
                "reference_emulator_is_cng_evidence": False,
                "windows_cng_hardware_gate_required_for_os_protection_claim": True,
                "os_protected_private_key_verified": session.os_protected_private_key_verified,
                "private_key_bytes_exported_to_python": binding.private_key_bytes_exported_to_python,
                "non_exportable_policy_observed": binding.non_exportable_policy_observed,
                "private_export_attempt_succeeded": binding.private_export_attempt_succeeded,
                "tpm_backing_claimed": False,
                "hardware_attestation_claimed": False,
                "certificate_store_identity_is_hardware_identity": False,
                "microsoft_software_ksp_is_tpm": False,
                "planning_authority": "ranking_only",
                "memory_reclaimed_bytes": None,
                "physical_memory_reclamation_verified": False,
            },
        }
        result["structural_fingerprint"] = canonical_sha256(structural_projection(result))
        result["reference_fingerprint"] = canonical_sha256(result)
        return result


def structural_projection(result: dict) -> dict:
    parent = result["gw029_runtime"]
    return {
        "schema": STRUCTURAL_SCHEMA,
        "mode": result["mode"],
        "cng_policy_fingerprint": result["cng_policy_fingerprint"],
        "binding": {
            "provider_kind": result["cng_binding"]["provider_kind"],
            "provider_id": result["cng_binding"]["provider_id"],
            "platform": result["cng_binding"]["platform"],
            "ksp_name": result["cng_binding"]["ksp_name"],
            "certificate_store": result["cng_binding"]["certificate_store"],
            "algorithm_group": result["cng_binding"]["algorithm_group"],
            "algorithm_name": result["cng_binding"]["algorithm_name"],
            "key_length_bits": result["cng_binding"]["key_length_bits"],
            "non_exportable_policy_observed": result["cng_binding"]["non_exportable_policy_observed"],
            "private_export_attempt_succeeded": result["cng_binding"]["private_export_attempt_succeeded"],
        },
        "authorization_sequence": [
            {"adapter_id": item["adapter_id"]}
            for item in result["cng_authorization_receipts"]
        ],
        "authorization_count": len(result["cng_authorization_receipts"]),
        "gw029_structural_fingerprint": parent["structural_fingerprint"],
        "profile_sequence": [
            item["selected_profile_id"]
            for item in parent["gw028_runtime"]["gw027_runtime"]["gw026_runtime"]["profile_resolution_decisions"]
        ],
        "selection_sequence": [
            item["selected_capability"]
            for item in parent["gw028_runtime"]["gw027_runtime"]["gw026_runtime"]["cycles"]
        ],
        "final_canonical_state": parent["gw028_runtime"]["gw027_runtime"]["gw026_runtime"]["final_canonical_state"],
        "boundaries": result["boundaries"],
    }


def validate_windows_gate_result(result: dict, *, policy: WindowsCngProvisioningPolicy) -> dict:
    if result.get("mode") != "windows_cng":
        raise RuntimeError("GW-030 Windows gate result is not windows_cng mode")
    binding = CngProvisionedBinding.model_validate(result["cng_binding"])
    binding.validate_against_policy(policy, require_windows=True)
    session = CngProviderSessionReceipt.model_validate(result["cng_provider_session"])
    parent_session_fp = result["gw029_runtime"]["active_provider_session"]["fingerprint"]
    session.validate_against(
        policy=policy,
        binding=binding,
        parent_gw029_session_fingerprint=parent_session_fp,
        require_windows=True,
    )
    gw029_ops = [SigningOperationReceipt.model_validate(item) for item in result["gw029_runtime"]["signing_operation_receipts"]]
    attestations = [
        receipt["attestation"]
        for cycle in result["gw029_runtime"]["gw028_runtime"]["source_receipts"]
        for receipt in cycle["receipts"]
    ]
    cng_receipts = [CngAuthorizationReceipt.model_validate(item) for item in result["cng_authorization_receipts"]]
    if not (len(gw029_ops) == len(attestations) == len(cng_receipts) == 30):
        raise RuntimeError("GW-030 Windows gate requires exactly 30 dual-authorized source operations")
    for op, attestation, receipt in zip(gw029_ops, attestations, cng_receipts, strict=True):
        signature = base64.b64decode(attestation["signature_b64"], validate=True)
        receipt.validate_against(
            policy=policy,
            binding=binding,
            session=session,
            gw029_receipt=op,
            ed25519_signature=signature,
            require_windows=True,
        )
    projection = structural_projection(result)
    validation = {
        "schema": WINDOWS_GATE_SCHEMA,
        "valid": True,
        "policy_fingerprint": policy.fingerprint,
        "binding_fingerprint": binding.fingerprint,
        "cng_session_fingerprint": session.fingerprint,
        "dual_authorization_count": 30,
        "ksp_name": binding.ksp_name,
        "certificate_store": binding.certificate_store,
        "certificate_thumbprint": binding.certificate_thumbprint,
        "public_key_sha256": binding.public_key_sha256,
        "non_exportable_policy_observed": binding.non_exportable_policy_observed,
        "private_export_attempt_succeeded": binding.private_export_attempt_succeeded,
        "os_protected_private_key_verified": session.os_protected_private_key_verified,
        "tpm_backing_claimed": False,
        "hardware_attestation_claimed": False,
        "structural_fingerprint": canonical_sha256(projection),
    }
    validation["fingerprint"] = canonical_sha256(validation)
    return validation
