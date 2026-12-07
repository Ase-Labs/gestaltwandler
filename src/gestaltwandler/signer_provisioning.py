from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .experience import canonical_sha256
from .observation_authority import ObservationAuthorizedPhysicalResidencyRuntime
from .source_attestation import (
    ReferenceSignerStore,
    SourceAdapterContract,
    SourceAttestationMissionPlan,
    SourceAttestedObservationRuntime,
    SourceAuthenticityAuthority,
    SourceAuthenticityAuthorityContext,
    SourceAuthenticityError,
    SourceAuthenticityPolicy,
    SourceTrustAnchorRegistry,
    ValidatedSourceAdapterReceipt,
    structural_projection as gw028_structural_projection,
)

PROVISIONING_POLICY_SCHEMA = "gestaltwandler.gw029_signer_provisioning_policy.v2"
PROVIDER_REGISTRY_SCHEMA = "gestaltwandler.gw029_signer_provider_registry.v1"
PROVISIONING_CONTEXT_SCHEMA = "gestaltwandler.gw029_signer_provisioning_authority_context.v1"
SESSION_SCHEMA = "gestaltwandler.gw029_signer_provider_session_receipt.v2"
SIGNING_RECEIPT_SCHEMA = "gestaltwandler.gw029_signing_operation_receipt.v2"
REFERENCE_SCHEMA = "gestaltwandler.gw029_external_signer_reference.v2"
STRUCTURAL_SCHEMA = "gestaltwandler.gw029_external_signer_structure.v2"


def _valid_sha(value: str, *, label: str) -> str:
    value = value.lower()
    if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
        raise ValueError(f"{label} must be SHA-256 hex")
    return value


def _canonical_bytes(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


class SignerProviderContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider_id: str = Field(min_length=1)
    provider_version: str = Field(min_length=1)
    provider_kind: Literal["reference_fixture_provider", "external_process_provider"]
    private_key_location_semantics: Literal[
        "main_process_test_fixture_memory_v1",
        "child_process_fixture_memory_v1",
    ]
    process_boundary_required: bool
    privilege_separation_claimed: Literal[False]
    production_key_protection_claimed: Literal[False]
    reference_fixture_only: Literal[True]

    @model_validator(mode="after")
    def semantics(self) -> "SignerProviderContract":
        if self.provider_kind == "external_process_provider":
            if not self.process_boundary_required:
                raise ValueError("GW-029 external process provider must require process boundary")
            if self.private_key_location_semantics != "child_process_fixture_memory_v1":
                raise ValueError("GW-029 external process provider must keep fixture key in child process memory")
        else:
            if self.process_boundary_required:
                raise ValueError("GW-029 reference fixture provider is explicitly in-process")
            if self.private_key_location_semantics != "main_process_test_fixture_memory_v1":
                raise ValueError("GW-029 reference fixture provider semantics mismatch")
        return self

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json"))


class AdapterProviderBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    adapter_id: str = Field(min_length=1)
    provider_id: str = Field(min_length=1)
    trust_anchor_id: str = Field(min_length=1)
    public_key_sha256: str

    @field_validator("public_key_sha256")
    @classmethod
    def sha(cls, value: str) -> str:
        return _valid_sha(value, label="GW-029 provider binding public-key identity")


class SignerProviderRegistry(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[PROVIDER_REGISTRY_SCHEMA] = Field(alias="schema")
    registry_id: Literal["gw029.reference_signer_provider_registry_v1"]
    parent_gw028_policy_fingerprint: str
    trust_anchor_registry_fingerprint: str
    providers: tuple[SignerProviderContract, ...] = Field(min_length=2)
    adapter_bindings: tuple[AdapterProviderBinding, ...] = Field(min_length=1)

    @field_validator("parent_gw028_policy_fingerprint", "trust_anchor_registry_fingerprint")
    @classmethod
    def sha(cls, value: str) -> str:
        return _valid_sha(value, label="GW-029 provider registry identity")

    @model_validator(mode="after")
    def canonical(self) -> "SignerProviderRegistry":
        pids = [item.provider_id for item in self.providers]
        if pids != sorted(pids) or len(pids) != len(set(pids)):
            raise ValueError("GW-029 providers must be unique and canonical")
        bids = [item.adapter_id for item in self.adapter_bindings]
        if bids != sorted(bids) or len(bids) != len(set(bids)):
            raise ValueError("GW-029 adapter provider bindings must be unique and canonical")
        provider_ids = set(pids)
        if any(item.provider_id not in provider_ids for item in self.adapter_bindings):
            raise ValueError("GW-029 adapter binding references unknown provider")
        return self

    @classmethod
    def from_yaml(cls, path: str | Path) -> "SignerProviderRegistry":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))

    @property
    def provider_map(self) -> dict[str, SignerProviderContract]:
        return {item.provider_id: item for item in self.providers}

    @property
    def binding_map(self) -> dict[str, AdapterProviderBinding]:
        return {item.adapter_id: item for item in self.adapter_bindings}


class SignerProvisioningPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[PROVISIONING_POLICY_SCHEMA] = Field(alias="schema")
    policy_id: Literal["gw029.reference_signer_provisioning_policy_v1"]
    authority: Literal["signer_provider_selection_and_process_boundary_only"]
    parent_gw028_policy_fingerprint: str
    parent_gw028_authority_context_fingerprint: str
    trust_anchor_registry_fingerprint: str
    provider_registry_fingerprint: str
    authority_context_fingerprint: str
    main_runtime_provider_id: Literal["gw029.external_process_provider.v1"]
    development_provider_id: Literal["gw029.reference_fixture_provider.v1"]
    reference_runtime_requires_external_process: Literal[True]
    main_runtime_may_load_private_key_material: Literal[False]
    implicit_fallback_to_fixture_provider_allowed: Literal[False]
    external_process_pid_binding: Literal["session_reported_pid_equals_parent_observed_spawned_pid_v1"]
    rpc_exchange_semantics: Literal["serialized_nonce_correlated_single_stream_v1"]
    startup_failure_semantics: Literal["terminate_spawned_signer_fail_closed_v1"]
    signing_receipt_revalidation: Literal["session_registry_trust_body_signature_bound_v1"]
    provider_process_is_security_sandbox: Literal[False]
    privilege_separation_claimed: Literal[False]
    production_key_protection_claimed: Literal[False]
    trust_root_remains_gw028_configured_reference_root: Literal[True]
    may_change_gw028_verification_semantics: Literal[False]
    may_select_profile: Literal[False]
    may_change_hard_feasibility: Literal[False]
    may_change_safety: Literal[False]
    may_change_qualification_authority: Literal[False]

    @field_validator(
        "parent_gw028_policy_fingerprint",
        "parent_gw028_authority_context_fingerprint",
        "trust_anchor_registry_fingerprint",
        "provider_registry_fingerprint",
        "authority_context_fingerprint",
    )
    @classmethod
    def sha(cls, value: str) -> str:
        return _valid_sha(value, label="GW-029 provisioning policy identity")

    @classmethod
    def from_yaml(cls, path: str | Path) -> "SignerProvisioningPolicy":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))


class SignerProvisioningAuthorityContext(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    parent_gw028_policy_fingerprint: str
    parent_gw028_authority_context_fingerprint: str
    parent_gw028_source_plan_fingerprint: str
    trust_anchor_registry_fingerprint: str
    provider_registry_fingerprint: str
    mission_id: Literal["situation_profile_resolution.reference.v1"]
    cycle_count: int = Field(ge=1)

    @field_validator(
        "parent_gw028_policy_fingerprint",
        "parent_gw028_authority_context_fingerprint",
        "parent_gw028_source_plan_fingerprint",
        "trust_anchor_registry_fingerprint",
        "provider_registry_fingerprint",
    )
    @classmethod
    def sha(cls, value: str) -> str:
        return _valid_sha(value, label="GW-029 provisioning authority context identity")

    @classmethod
    def from_yaml(cls, path: str | Path) -> "SignerProvisioningAuthorityContext":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json"))


class SignerProviderSessionReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[SESSION_SCHEMA] = Field(alias="schema")
    provider_id: str
    provider_kind: Literal["external_process_provider"]
    provider_contract_fingerprint: str
    provisioning_policy_fingerprint: str
    provisioning_authority_context_fingerprint: str
    provider_registry_fingerprint: str
    trust_anchor_registry_fingerprint: str
    worker_pid: int = Field(gt=0)
    worker_instance_nonce: str = Field(min_length=32)
    adapter_public_key_identities: dict[str, str]
    fingerprint: str

    @field_validator(
        "provider_contract_fingerprint",
        "provisioning_policy_fingerprint",
        "provisioning_authority_context_fingerprint",
        "provider_registry_fingerprint",
        "trust_anchor_registry_fingerprint",
        "fingerprint",
    )
    @classmethod
    def sha(cls, value: str) -> str:
        return _valid_sha(value, label="GW-029 provider session identity")

    @model_validator(mode="after")
    def canonical(self) -> "SignerProviderSessionReceipt":
        if list(self.adapter_public_key_identities) != sorted(self.adapter_public_key_identities):
            raise ValueError("GW-029 provider session adapter identities must be canonical")
        for value in self.adapter_public_key_identities.values():
            _valid_sha(value, label="GW-029 provider session public-key identity")
        return self

    def replay_fingerprint(self) -> str:
        body = self.model_dump(mode="json", by_alias=True)
        claimed = body.pop("fingerprint")
        actual = canonical_sha256(body)
        if actual != claimed:
            raise RuntimeError("GW-029 provider session fingerprint mismatch")
        return actual

    def validate_against(
        self,
        *,
        provider_registry: "SignerProviderRegistry",
        provisioning_policy: "SignerProvisioningPolicy",
        trust_anchors: SourceTrustAnchorRegistry,
        expected_provider_id: str,
        expected_worker_pid: int | None = None,
    ) -> "SignerProviderSessionReceipt":
        self.replay_fingerprint()
        contract = provider_registry.provider_map.get(expected_provider_id)
        if contract is None or contract.provider_kind != "external_process_provider":
            raise RuntimeError("GW-029 provider session references unavailable external provider")
        if self.provider_id != expected_provider_id or self.provider_kind != "external_process_provider":
            raise RuntimeError("GW-029 provider session provider identity mismatch")
        if self.provider_contract_fingerprint != contract.fingerprint:
            raise RuntimeError("GW-029 provider session provider contract drift")
        if self.provisioning_policy_fingerprint != provisioning_policy.fingerprint:
            raise RuntimeError("GW-029 provider session provisioning policy drift")
        if self.provisioning_authority_context_fingerprint != provisioning_policy.authority_context_fingerprint:
            raise RuntimeError("GW-029 provider session provisioning authority context drift")
        if self.provider_registry_fingerprint != provider_registry.fingerprint:
            raise RuntimeError("GW-029 provider session provider registry drift")
        if self.trust_anchor_registry_fingerprint != trust_anchors.fingerprint:
            raise RuntimeError("GW-029 provider session trust-root registry drift")
        if expected_worker_pid is not None and self.worker_pid != expected_worker_pid:
            raise RuntimeError("GW-029 provider session PID does not match launched signer process")
        expected = {
            item.adapter_id: trust_anchors.adapter_anchor_map[item.adapter_id].public_key_sha256
            for item in provider_registry.adapter_bindings
            if item.provider_id == expected_provider_id
        }
        if self.adapter_public_key_identities != dict(sorted(expected.items())):
            raise RuntimeError("GW-029 provider session public-key identity set differs from trust roots")
        return self


class SigningOperationReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[SIGNING_RECEIPT_SCHEMA] = Field(alias="schema")
    provider_id: str
    provider_kind: Literal["external_process_provider"]
    provider_session_fingerprint: str
    provider_registry_fingerprint: str
    trust_anchor_registry_fingerprint: str
    worker_pid: int = Field(gt=0)
    worker_instance_nonce: str
    request_nonce: str = Field(min_length=32)
    adapter_id: str
    trust_anchor_id: str
    public_key_sha256: str
    signing_body_sha256: str
    signature_sha256: str
    fingerprint: str

    @field_validator(
        "provider_session_fingerprint",
        "provider_registry_fingerprint",
        "trust_anchor_registry_fingerprint",
        "public_key_sha256",
        "signing_body_sha256",
        "signature_sha256",
        "fingerprint",
    )
    @classmethod
    def sha(cls, value: str) -> str:
        return _valid_sha(value, label="GW-029 signing receipt identity")

    def replay_fingerprint(self) -> str:
        body = self.model_dump(mode="json", by_alias=True)
        claimed = body.pop("fingerprint")
        actual = canonical_sha256(body)
        if actual != claimed:
            raise RuntimeError("GW-029 signing receipt fingerprint mismatch")
        return actual

    def validate_against(
        self,
        *,
        session: SignerProviderSessionReceipt,
        provider_registry: "SignerProviderRegistry",
        provisioning_policy: "SignerProvisioningPolicy",
        trust_anchors: SourceTrustAnchorRegistry,
        signing_body: dict,
        signature: bytes,
    ) -> "SigningOperationReceipt":
        self.replay_fingerprint()
        session.validate_against(
            provider_registry=provider_registry,
            provisioning_policy=provisioning_policy,
            trust_anchors=trust_anchors,
            expected_provider_id=self.provider_id,
        )
        if self.provider_id != session.provider_id or self.provider_kind != session.provider_kind:
            raise RuntimeError("GW-029 signing receipt provider/session mismatch")
        if self.provider_session_fingerprint != session.fingerprint:
            raise RuntimeError("GW-029 signing receipt session fingerprint mismatch")
        if self.provider_registry_fingerprint != provider_registry.fingerprint:
            raise RuntimeError("GW-029 signing receipt provider registry drift")
        if self.trust_anchor_registry_fingerprint != trust_anchors.fingerprint:
            raise RuntimeError("GW-029 signing receipt trust-root registry drift")
        if self.worker_pid != session.worker_pid or self.worker_instance_nonce != session.worker_instance_nonce:
            raise RuntimeError("GW-029 signing receipt worker identity differs from provider session")
        binding = provider_registry.binding_map.get(self.adapter_id)
        if binding is None or binding.provider_id != self.provider_id:
            raise RuntimeError("GW-029 signing receipt adapter/provider binding mismatch")
        if self.trust_anchor_id != binding.trust_anchor_id or self.public_key_sha256 != binding.public_key_sha256:
            raise RuntimeError("GW-029 signing receipt trust-anchor/public-key binding mismatch")
        anchor = trust_anchors.anchor_map.get(self.trust_anchor_id)
        if anchor is None or anchor.adapter_id != self.adapter_id or anchor.public_key_sha256 != self.public_key_sha256:
            raise RuntimeError("GW-029 signing receipt does not match configured trust root")
        if signing_body.get("adapter_id") != self.adapter_id:
            raise RuntimeError("GW-029 signing receipt body adapter mismatch")
        if signing_body.get("trust_anchor_id") != self.trust_anchor_id:
            raise RuntimeError("GW-029 signing receipt body trust-anchor mismatch")
        if signing_body.get("public_key_sha256") != self.public_key_sha256:
            raise RuntimeError("GW-029 signing receipt body public-key mismatch")
        if signing_body.get("trust_anchor_registry_fingerprint") != trust_anchors.fingerprint:
            raise RuntimeError("GW-029 signing receipt body trust-root registry mismatch")
        if hashlib.sha256(_canonical_bytes(signing_body)).hexdigest() != self.signing_body_sha256:
            raise RuntimeError("GW-029 signing receipt signing-body digest mismatch")
        if hashlib.sha256(signature).hexdigest() != self.signature_sha256:
            raise RuntimeError("GW-029 signing receipt signature digest mismatch")
        public = Ed25519PublicKey.from_public_bytes(base64.b64decode(anchor.public_key_b64))
        try:
            public.verify(signature, _canonical_bytes(signing_body))
        except InvalidSignature as exc:
            raise RuntimeError("GW-029 signing receipt signature does not verify against configured trust root") from exc
        return self


class SignerProvisioningError(RuntimeError):
    pass


class ReferenceFixtureSignerProvider:
    """Development-only in-process provider. It intentionally violates the main-runtime key boundary."""

    def __init__(self, key_store: ReferenceSignerStore) -> None:
        self.key_store = key_store
        self.provider_id = "gw029.reference_fixture_provider.v1"
        self.provider_kind = "reference_fixture_provider"
        self.private_key_material_loaded_in_main_process = True
        self.adapter_ids = tuple(sorted(key_store.signer_map))

    def validate_bindings(self, *, policy: SourceAuthenticityPolicy, trust_anchors: SourceTrustAnchorRegistry) -> None:
        if set(self.adapter_ids) != set(policy.adapter_map):
            raise RuntimeError("GW-029 reference fixture provider coverage mismatch")
        for adapter_id, signer in self.key_store.signer_map.items():
            private = Ed25519PrivateKey.from_private_bytes(base64.b64decode(signer.private_key_b64))
            raw = private.public_key().public_bytes_raw()
            anchor = trust_anchors.adapter_anchor_map[adapter_id]
            if base64.b64encode(raw).decode("ascii") != anchor.public_key_b64:
                raise RuntimeError("GW-029 reference fixture provider key differs from trust root")

    def sign_attestation(self, *, adapter: SourceAdapterContract, body: dict) -> bytes:
        signer = self.key_store.signer_map[adapter.adapter_id]
        private = Ed25519PrivateKey.from_private_bytes(base64.b64decode(signer.private_key_b64))
        return private.sign(_canonical_bytes(body))


class ExternalProcessSignerProvider:
    """Reference external signer process.

    The parent process holds only public trust metadata and a path to the fixture key store.
    The key file is opened by the child process. This proves a process-memory boundary only;
    it does not claim OS privilege separation or production key protection.
    """

    def __init__(
        self,
        *,
        project_root: str | Path,
        provider_registry: SignerProviderRegistry,
        policy: SignerProvisioningPolicy,
        trust_anchors: SourceTrustAnchorRegistry,
        key_store_path: str | Path,
    ) -> None:
        self.root = Path(project_root).resolve()
        self.provider_registry = provider_registry
        self.provisioning_policy = policy
        self.trust_anchors = trust_anchors
        self.key_store_path = Path(key_store_path).resolve()
        self.provider_id = policy.main_runtime_provider_id
        self.contract = provider_registry.provider_map[self.provider_id]
        self.provider_kind = self.contract.provider_kind
        self.private_key_material_loaded_in_main_process = False
        self.adapter_ids = tuple(
            sorted(
                item.adapter_id
                for item in provider_registry.adapter_bindings
                if item.provider_id == self.provider_id
            )
        )
        self._receipts: list[SigningOperationReceipt] = []
        self._proc: subprocess.Popen[str] | None = None
        self._spawned_pid: int | None = None
        self._session: SignerProviderSessionReceipt | None = None
        self._io_lock = threading.RLock()
        self._start()

    @property
    def signing_receipts(self) -> tuple[SigningOperationReceipt, ...]:
        return tuple(self._receipts)

    @property
    def session_receipt(self) -> SignerProviderSessionReceipt:
        if self._session is None:
            raise SignerProvisioningError("GW-029 external signer has no validated session")
        return self._session

    @property
    def worker_pid(self) -> int:
        return self.session_receipt.worker_pid

    @property
    def spawned_pid(self) -> int:
        if self._spawned_pid is None:
            raise SignerProvisioningError("GW-029 external signer has no parent-observed spawned PID")
        return self._spawned_pid

    def _send(self, payload: dict) -> dict:
        # One stdin/stdout stream is shared by the signer process. Serialize the
        # entire request/response exchange so concurrent callers cannot interleave
        # writes or consume another request's response.
        with self._io_lock:
            proc = self._proc
            if proc is None or proc.poll() is not None or proc.stdin is None or proc.stdout is None:
                raise SignerProvisioningError(
                    "GW-029 external signer process is not active; implicit fixture fallback is forbidden"
                )
            proc.stdin.write(json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n")
            proc.stdin.flush()
            line = proc.stdout.readline()
            if not line:
                raise SignerProvisioningError("GW-029 external signer process closed response stream")
            try:
                data = json.loads(line)
            except json.JSONDecodeError as exc:
                raise SignerProvisioningError("GW-029 external signer returned invalid JSON") from exc
            expected_nonce = payload.get("request_nonce")
            if expected_nonce is not None and data.get("request_nonce") != expected_nonce:
                raise SignerProvisioningError("GW-029 external signer response request nonce mismatch")
            if data.get("ok") is not True:
                raise SignerProvisioningError(
                    f"GW-029 external signer rejected request: {data.get('error', 'unknown')}"
                )
            return data

    def _start(self) -> None:
        env = os.environ.copy()
        cmd = [
            sys.executable,
            "-m",
            "gestaltwandler.external_signer_worker",
            "--key-store",
            str(self.key_store_path),
            "--provider-registry",
            str(self.root / "config" / "signer_provisioning" / "provider_registry.yaml"),
            "--trust-anchors",
            str(self.root / "config" / "source_attestation" / "trust_anchors.yaml"),
            "--provider-id",
            self.provider_id,
        ]
        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            cwd=str(self.root),
            env=env,
        )
        self._spawned_pid = self._proc.pid
        try:
            hello_nonce = secrets.token_hex(24)
            hello = self._send({"op": "hello", "request_nonce": hello_nonce})
            body = {
                "schema": SESSION_SCHEMA,
                "provider_id": hello["provider_id"],
                "provider_kind": hello["provider_kind"],
                "provider_contract_fingerprint": hello["provider_contract_fingerprint"],
                "provisioning_policy_fingerprint": self.provisioning_policy.fingerprint,
                "provisioning_authority_context_fingerprint": self.provisioning_policy.authority_context_fingerprint,
                "provider_registry_fingerprint": hello["provider_registry_fingerprint"],
                "trust_anchor_registry_fingerprint": hello["trust_anchor_registry_fingerprint"],
                "worker_pid": hello["worker_pid"],
                "worker_instance_nonce": hello["worker_instance_nonce"],
                "adapter_public_key_identities": hello["adapter_public_key_identities"],
            }
            self._session = SignerProviderSessionReceipt.model_validate(
                {**body, "fingerprint": canonical_sha256(body)}
            )
            self._validate_session()
        except Exception:
            self.close(force=True)
            raise

    def _validate_session(self) -> None:
        session = self.session_receipt
        proc = self._proc
        if proc is None or proc.poll() is not None:
            raise SignerProvisioningError("GW-029 external signer process is not active")
        try:
            session.validate_against(
                provider_registry=self.provider_registry,
                provisioning_policy=self.provisioning_policy,
                trust_anchors=self.trust_anchors,
                expected_provider_id=self.provider_id,
                expected_worker_pid=self.spawned_pid,
            )
        except RuntimeError as exc:
            raise SignerProvisioningError(str(exc)) from exc
        if session.worker_pid == os.getpid():
            raise SignerProvisioningError("GW-029 external signer did not cross process boundary")

    def validate_bindings(self, *, policy: SourceAuthenticityPolicy, trust_anchors: SourceTrustAnchorRegistry) -> None:
        self._validate_session()
        if self.provisioning_policy.parent_gw028_policy_fingerprint != policy.fingerprint:
            raise RuntimeError("GW-029 provisioning policy parent GW-028 policy mismatch")
        if self.provider_registry.parent_gw028_policy_fingerprint != policy.fingerprint:
            raise RuntimeError("GW-029 provider registry parent GW-028 policy mismatch")
        if self.provisioning_policy.trust_anchor_registry_fingerprint != trust_anchors.fingerprint:
            raise RuntimeError("GW-029 provisioning policy trust-root mismatch")
        if self.provider_registry.trust_anchor_registry_fingerprint != trust_anchors.fingerprint:
            raise RuntimeError("GW-029 provider registry trust-root mismatch")
        bindings = self.provider_registry.binding_map
        if set(self.adapter_ids) != set(policy.adapter_map):
            raise RuntimeError("GW-029 external provider does not cover every GW-028 adapter")
        for adapter_id in self.adapter_ids:
            adapter = policy.adapter_map[adapter_id]
            binding = bindings[adapter_id]
            anchor = trust_anchors.adapter_anchor_map[adapter_id]
            if binding.provider_id != self.provider_id:
                raise RuntimeError("GW-029 adapter is not bound to active external provider")
            if binding.trust_anchor_id != adapter.trust_anchor_id or binding.trust_anchor_id != anchor.trust_anchor_id:
                raise RuntimeError("GW-029 provider binding trust anchor mismatch")
            if binding.public_key_sha256 != adapter.public_key_sha256 or binding.public_key_sha256 != anchor.public_key_sha256:
                raise RuntimeError("GW-029 provider binding public-key identity mismatch")

    def sign_attestation(self, *, adapter: SourceAdapterContract, body: dict) -> bytes:
        self._validate_session()
        binding = self.provider_registry.binding_map.get(adapter.adapter_id)
        if binding is None or binding.provider_id != self.provider_id:
            raise SignerProvisioningError("GW-029 adapter is not provisioned to active external signer")
        if body.get("adapter_id") != adapter.adapter_id:
            raise SignerProvisioningError("GW-029 sign request adapter/body mismatch")
        if body.get("trust_anchor_id") != binding.trust_anchor_id:
            raise SignerProvisioningError("GW-029 sign request trust-anchor mismatch")
        if body.get("public_key_sha256") != binding.public_key_sha256:
            raise SignerProvisioningError("GW-029 sign request public-key identity mismatch")
        if body.get("trust_anchor_registry_fingerprint") != self.trust_anchors.fingerprint:
            raise SignerProvisioningError("GW-029 sign request trust-root registry mismatch")
        request_nonce = secrets.token_hex(24)
        body_sha = hashlib.sha256(_canonical_bytes(body)).hexdigest()
        response = self._send(
            {
                "op": "sign",
                "request_nonce": request_nonce,
                "provider_id": self.provider_id,
                "adapter_id": adapter.adapter_id,
                "trust_anchor_id": binding.trust_anchor_id,
                "public_key_sha256": binding.public_key_sha256,
                "signing_body": body,
                "signing_body_sha256": body_sha,
            }
        )
        exact = {
            "request_nonce": request_nonce,
            "provider_id": self.provider_id,
            "adapter_id": adapter.adapter_id,
            "trust_anchor_id": binding.trust_anchor_id,
            "public_key_sha256": binding.public_key_sha256,
            "signing_body_sha256": body_sha,
            "worker_pid": self.session_receipt.worker_pid,
            "worker_instance_nonce": self.session_receipt.worker_instance_nonce,
        }
        for key, expected in exact.items():
            if response.get(key) != expected:
                raise SignerProvisioningError(f"GW-029 external signer response {key} mismatch")
        try:
            signature = base64.b64decode(response["signature_b64"], validate=True)
        except Exception as exc:  # noqa: BLE001
            raise SignerProvisioningError("GW-029 external signer returned invalid base64 signature") from exc
        if len(signature) != 64:
            raise SignerProvisioningError("GW-029 external signer returned invalid Ed25519 signature length")
        anchor = self.trust_anchors.anchor_map[binding.trust_anchor_id]
        public = Ed25519PublicKey.from_public_bytes(base64.b64decode(anchor.public_key_b64))
        try:
            public.verify(signature, _canonical_bytes(body))
        except InvalidSignature as exc:
            raise SignerProvisioningError("GW-029 external signer response does not verify against configured GW-028 trust root") from exc
        receipt_body = {
            "schema": SIGNING_RECEIPT_SCHEMA,
            "provider_id": self.provider_id,
            "provider_kind": "external_process_provider",
            "provider_session_fingerprint": self.session_receipt.fingerprint,
            "provider_registry_fingerprint": self.provider_registry.fingerprint,
            "trust_anchor_registry_fingerprint": self.trust_anchors.fingerprint,
            "worker_pid": self.session_receipt.worker_pid,
            "worker_instance_nonce": self.session_receipt.worker_instance_nonce,
            "request_nonce": request_nonce,
            "adapter_id": adapter.adapter_id,
            "trust_anchor_id": binding.trust_anchor_id,
            "public_key_sha256": binding.public_key_sha256,
            "signing_body_sha256": body_sha,
            "signature_sha256": hashlib.sha256(signature).hexdigest(),
        }
        receipt = SigningOperationReceipt.model_validate(
            {**receipt_body, "fingerprint": canonical_sha256(receipt_body)}
        )
        receipt.validate_against(
            session=self.session_receipt,
            provider_registry=self.provider_registry,
            provisioning_policy=self.provisioning_policy,
            trust_anchors=self.trust_anchors,
            signing_body=body,
            signature=signature,
        )
        self._receipts.append(receipt)
        return signature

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
                    proc.kill()
                    proc.wait(timeout=2)
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass
        self._proc = None


class TrustProvisionedSourceRuntime(SourceAttestedObservationRuntime):
    """GW-029 reference runtime using an external signer process, never the in-process fixture provider."""

    def __init__(self, project_root: str | Path) -> None:
        self.root = Path(project_root).resolve()
        self.parent = ObservationAuthorizedPhysicalResidencyRuntime(self.root)
        self.source_plan = SourceAttestationMissionPlan.from_yaml(
            self.root / "config" / "source_attestation" / "reference_sources.yaml"
        )
        self.context = SourceAuthenticityAuthorityContext.from_yaml(
            self.root / "config" / "source_attestation" / "authority_context.yaml"
        )
        self.policy = SourceAuthenticityPolicy.from_yaml(
            self.root / "config" / "source_attestation" / "policy.yaml"
        )
        self.trust_anchors = SourceTrustAnchorRegistry.from_yaml(
            self.root / "config" / "source_attestation" / "trust_anchors.yaml"
        )
        self.provider_registry = SignerProviderRegistry.from_yaml(
            self.root / "config" / "signer_provisioning" / "provider_registry.yaml"
        )
        self.provisioning_context = SignerProvisioningAuthorityContext.from_yaml(
            self.root / "config" / "signer_provisioning" / "authority_context.yaml"
        )
        self.provisioning_policy = SignerProvisioningPolicy.from_yaml(
            self.root / "config" / "signer_provisioning" / "policy.yaml"
        )
        self.signing_provider = ExternalProcessSignerProvider(
            project_root=self.root,
            provider_registry=self.provider_registry,
            policy=self.provisioning_policy,
            trust_anchors=self.trust_anchors,
            key_store_path=self.root / "config" / "source_attestation" / "reference_signers.yaml",
        )
        self.signers = None
        self.authority = SourceAuthenticityAuthority(
            policy=self.policy,
            context=self.context,
            plan=self.source_plan,
            signers=None,
            signing_provider=self.signing_provider,
            trust_anchors=self.trust_anchors,
            parent=self.parent,
        )
        self._source_receipts: dict[int, tuple[ValidatedSourceAdapterReceipt, ...]] = {}
        self._source_boundary_events = []
        self._validate_bindings()

    def _validate_bindings(self) -> None:
        self.parent._validate_bindings()
        if self.provisioning_policy.parent_gw028_policy_fingerprint != self.policy.fingerprint:
            raise RuntimeError("GW-029 provisioning policy parent GW-028 policy mismatch")
        if self.provisioning_policy.parent_gw028_authority_context_fingerprint != self.context.fingerprint:
            raise RuntimeError("GW-029 provisioning policy parent GW-028 authority context mismatch")
        if self.provisioning_policy.trust_anchor_registry_fingerprint != self.trust_anchors.fingerprint:
            raise RuntimeError("GW-029 provisioning policy trust-root mismatch")
        if self.provisioning_policy.provider_registry_fingerprint != self.provider_registry.fingerprint:
            raise RuntimeError("GW-029 provisioning policy provider registry mismatch")
        if self.provisioning_policy.authority_context_fingerprint != self.provisioning_context.fingerprint:
            raise RuntimeError("GW-029 provisioning policy authority context mismatch")
        if self.provisioning_context.parent_gw028_policy_fingerprint != self.policy.fingerprint:
            raise RuntimeError("GW-029 context parent GW-028 policy mismatch")
        if self.provisioning_context.parent_gw028_authority_context_fingerprint != self.context.fingerprint:
            raise RuntimeError("GW-029 context parent GW-028 authority mismatch")
        if self.provisioning_context.parent_gw028_source_plan_fingerprint != self.source_plan.fingerprint:
            raise RuntimeError("GW-029 context source plan mismatch")
        if self.provisioning_context.trust_anchor_registry_fingerprint != self.trust_anchors.fingerprint:
            raise RuntimeError("GW-029 context trust-root mismatch")
        if self.provisioning_context.provider_registry_fingerprint != self.provider_registry.fingerprint:
            raise RuntimeError("GW-029 context provider registry mismatch")
        if self.provisioning_context.mission_id != self.source_plan.mission_id:
            raise RuntimeError("GW-029 context mission mismatch")
        if self.provisioning_context.cycle_count != len(self.source_plan.cycles):
            raise RuntimeError("GW-029 context cycle-count mismatch")
        external = self.provider_registry.provider_map[self.provisioning_policy.main_runtime_provider_id]
        fixture = self.provider_registry.provider_map[self.provisioning_policy.development_provider_id]
        if external.provider_kind != "external_process_provider" or fixture.provider_kind != "reference_fixture_provider":
            raise RuntimeError("GW-029 provider role binding mismatch")
        self.signing_provider.validate_bindings(policy=self.policy, trust_anchors=self.trust_anchors)
        self.authority.validate_bindings()

    def run(self, *, observe_processes: bool = True) -> dict:
        parent = super().run(observe_processes=observe_processes)
        session = self.signing_provider.session_receipt
        receipts = [item.model_dump(mode="json", by_alias=True) for item in self.signing_provider.signing_receipts]
        result = {
            "schema": REFERENCE_SCHEMA,
            "authority": "gw029_external_signer_process_then_frozen_gw028_source_authenticity",
            "signer_provisioning_policy_fingerprint": self.provisioning_policy.fingerprint,
            "signer_provisioning_authority_context_fingerprint": self.provisioning_context.fingerprint,
            "signer_provider_registry_fingerprint": self.provider_registry.fingerprint,
            "source_trust_anchor_registry_fingerprint": self.trust_anchors.fingerprint,
            "parent_gw028_policy_fingerprint": self.policy.fingerprint,
            "parent_gw028_authority_context_fingerprint": self.context.fingerprint,
            "provider_contracts": [
                {**item.model_dump(mode="json"), "fingerprint": item.fingerprint}
                for item in self.provider_registry.providers
            ],
            "active_provider_session": session.model_dump(mode="json", by_alias=True),
            "signing_operation_receipts": receipts,
            "gw028_runtime": parent,
            "main_process": {
                "pid": os.getpid(),
                "signer_worker_pid": session.worker_pid,
                "spawned_signer_pid": self.signing_provider.spawned_pid,
                "session_pid_matches_spawned_process": session.worker_pid == self.signing_provider.spawned_pid,
                "distinct_signer_process": session.worker_pid != os.getpid(),
                "gw028_reference_signer_store_loaded": self.authority.signers is not None,
                "private_key_material_loaded_by_gw029_main_runtime": self.signing_provider.private_key_material_loaded_in_main_process,
                "implicit_fixture_fallback_allowed": False,
            },
            "boundaries": {
                "reference_runtime_provider": self.provisioning_policy.main_runtime_provider_id,
                "development_fixture_provider_available_but_not_used": True,
                "external_process_boundary_verified": (
                    session.worker_pid == self.signing_provider.spawned_pid and session.worker_pid != os.getpid()
                ),
                "external_process_pid_binding": self.provisioning_policy.external_process_pid_binding,
                "rpc_exchange_semantics": self.provisioning_policy.rpc_exchange_semantics,
                "startup_failure_semantics": self.provisioning_policy.startup_failure_semantics,
                "signing_receipt_revalidation": self.provisioning_policy.signing_receipt_revalidation,
                "privilege_separation_claimed": False,
                "provider_process_is_security_sandbox": False,
                "production_key_protection_claimed": False,
                "private_key_material_absent_from_main_runtime_objects": True,
                "same_user_can_still_read_fixture_key_file": True,
                "trust_root_semantics": "gw028_configured_reference_trust_root_unchanged_v1",
                "gw028_signature_verification_semantics_changed": False,
                "hardware_attestation_claimed": False,
                "planning_authority": "ranking_only",
                "memory_reclaimed_bytes": None,
                "physical_memory_reclamation_verified": False,
            },
        }
        result["structural_fingerprint"] = canonical_sha256(structural_projection(result))
        result["reference_fingerprint"] = canonical_sha256(result)
        return result

    def close(self) -> None:
        self.signing_provider.close()
        self.parent.parent.engine.registry.manager.shutdown_all()


def structural_projection(result: dict) -> dict:
    parent = result["gw028_runtime"]
    return {
        "schema": STRUCTURAL_SCHEMA,
        "signer_provisioning_policy_fingerprint": result["signer_provisioning_policy_fingerprint"],
        "signer_provisioning_authority_context_fingerprint": result[
            "signer_provisioning_authority_context_fingerprint"
        ],
        "signer_provider_registry_fingerprint": result["signer_provider_registry_fingerprint"],
        "source_trust_anchor_registry_fingerprint": result["source_trust_anchor_registry_fingerprint"],
        "parent_gw028_policy_fingerprint": result["parent_gw028_policy_fingerprint"],
        "parent_gw028_authority_context_fingerprint": result["parent_gw028_authority_context_fingerprint"],
        "provider_contracts": [
            {
                "provider_id": item["provider_id"],
                "provider_version": item["provider_version"],
                "provider_kind": item["provider_kind"],
                "private_key_location_semantics": item["private_key_location_semantics"],
                "process_boundary_required": item["process_boundary_required"],
                "privilege_separation_claimed": item["privilege_separation_claimed"],
                "production_key_protection_claimed": item["production_key_protection_claimed"],
                "reference_fixture_only": item["reference_fixture_only"],
                "fingerprint": item["fingerprint"],
            }
            for item in result["provider_contracts"]
        ],
        "active_provider": {
            "provider_id": result["active_provider_session"]["provider_id"],
            "provider_kind": result["active_provider_session"]["provider_kind"],
            "provider_contract_fingerprint": result["active_provider_session"]["provider_contract_fingerprint"],
            "provisioning_policy_fingerprint": result["active_provider_session"]["provisioning_policy_fingerprint"],
            "provisioning_authority_context_fingerprint": result["active_provider_session"]["provisioning_authority_context_fingerprint"],
            "provider_registry_fingerprint": result["active_provider_session"]["provider_registry_fingerprint"],
            "trust_anchor_registry_fingerprint": result["active_provider_session"]["trust_anchor_registry_fingerprint"],
            "adapter_public_key_identities": result["active_provider_session"]["adapter_public_key_identities"],
        },
        "signing_sequence": [
            {
                "adapter_id": item["adapter_id"],
                "trust_anchor_id": item["trust_anchor_id"],
                "public_key_sha256": item["public_key_sha256"],
            }
            for item in result["signing_operation_receipts"]
        ],
        "signing_operation_count": len(result["signing_operation_receipts"]),
        "external_process_boundary_verified": (
            result["main_process"]["distinct_signer_process"]
            and result["main_process"]["session_pid_matches_spawned_process"]
        ),
        "gw028_reference_signer_store_loaded": result["main_process"]["gw028_reference_signer_store_loaded"],
        "private_key_material_loaded_by_gw029_main_runtime": result["main_process"][
            "private_key_material_loaded_by_gw029_main_runtime"
        ],
        "implicit_fixture_fallback_allowed": result["main_process"]["implicit_fixture_fallback_allowed"],
        "parent_gw028_structural_fingerprint": parent["structural_fingerprint"],
        "profile_sequence": [
            item["selected_profile_id"]
            for item in parent["gw027_runtime"]["gw026_runtime"]["profile_resolution_decisions"]
        ],
        "selection_sequence": [
            item["selected_capability"]
            for item in parent["gw027_runtime"]["gw026_runtime"]["cycles"]
        ],
        "physical_eviction_sequence": [
            (item["cycle"], tuple(item["physical_evictions"]))
            for item in parent["gw027_runtime"]["gw026_runtime"]["cycles"]
            if item["physical_evictions"]
        ],
        "final_canonical_state": parent["gw027_runtime"]["gw026_runtime"]["final_canonical_state"]["state_payload"],
        "boundaries": result["boundaries"],
    }
