from __future__ import annotations

import base64
import hashlib
import json
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictStr, field_validator, model_validator

from .experience import canonical_sha256
from .observation_authority import (
    ObservationAuthorizedPhysicalResidencyRuntime,
    ObserverInput,
    SITUATION_FIELDS,
    SituationObservationError,
    TrustedSituationSnapshotReceipt,
    structural_projection as gw027_structural_projection,
)
from .situation_profile_resolution import SituationSnapshot

POLICY_SCHEMA = "gestaltwandler.gw028_source_authenticity_policy.v1"
SOURCE_PLAN_SCHEMA = "gestaltwandler.gw028_source_attestation_mission.v1"
SIGNER_SCHEMA = "gestaltwandler.gw028_reference_signers.v1"
TRUST_ANCHOR_SCHEMA = "gestaltwandler.gw028_source_trust_anchor_registry.v1"
ATTESTATION_SCHEMA = "gestaltwandler.gw028_source_adapter_attestation.v1"
RECEIPT_SCHEMA = "gestaltwandler.gw028_validated_source_adapter_receipt.v1"
REFERENCE_SCHEMA = "gestaltwandler.gw028_source_authenticity_reference.v1"
STRUCTURAL_SCHEMA = "gestaltwandler.gw028_source_authenticity_structure.v1"

Scalar = StrictFloat | StrictBool | StrictStr


def _valid_sha(value: str, *, label: str) -> str:
    value = value.lower()
    if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
        raise ValueError(f"{label} must be SHA-256 hex")
    return value


def _canonical_bytes(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _valid_b64(value: str, *, label: str, expected_len: int | None = None) -> str:
    try:
        raw = base64.b64decode(value, validate=True)
    except Exception as exc:  # noqa: BLE001 - pydantic error normalization
        raise ValueError(f"{label} must be canonical base64") from exc
    if base64.b64encode(raw).decode("ascii") != value:
        raise ValueError(f"{label} must use canonical base64 encoding")
    if expected_len is not None and len(raw) != expected_len:
        raise ValueError(f"{label} must decode to {expected_len} bytes")
    return value


class SourceAdapterContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    adapter_id: str = Field(min_length=1)
    adapter_version: str = Field(min_length=1)
    observer_id: str = Field(min_length=1)
    observer_version: str = Field(min_length=1)
    source_class: Literal[
        "mission_connectivity_policy_controller_reference_v1",
        "mission_platform_availability_controller_reference_v1",
        "mission_resource_budget_controller_reference_v1",
    ]
    measurement_path_id: Literal[
        "bound_reference_connectivity_policy_values_v1",
        "bound_reference_platform_availability_values_v1",
        "bound_reference_resource_budget_values_v1",
    ]
    attestation_kind: Literal["ed25519_adapter_statement_v1"]
    trust_anchor_id: str = Field(min_length=1)
    public_key_b64: str
    public_key_sha256: str
    fields: tuple[str, ...] = Field(min_length=1)
    underlying_os_hardware_source_attested: Literal[False]

    @field_validator("public_key_b64")
    @classmethod
    def valid_pubkey(cls, value: str) -> str:
        return _valid_b64(value, label="GW-028 Ed25519 public key", expected_len=32)

    @field_validator("public_key_sha256")
    @classmethod
    def valid_pubkey_sha(cls, value: str) -> str:
        return _valid_sha(value, label="GW-028 public-key identity")

    @model_validator(mode="after")
    def canonical(self) -> "SourceAdapterContract":
        if list(self.fields) != sorted(self.fields) or len(self.fields) != len(set(self.fields)):
            raise ValueError("GW-028 adapter fields must be unique and canonical")
        if any(field not in SITUATION_FIELDS for field in self.fields):
            raise ValueError("GW-028 adapter field is not a SituationSnapshot field")
        raw = base64.b64decode(self.public_key_b64)
        if hashlib.sha256(raw).hexdigest() != self.public_key_sha256:
            raise ValueError("GW-028 adapter public-key SHA does not bind public key bytes")
        return self

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json"))


class SourceAuthenticityPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[POLICY_SCHEMA] = Field(alias="schema")
    policy_id: Literal["gw028.reference_source_authenticity_policy_v1"]
    authority: Literal["cryptographic_source_adapter_authenticity_only"]
    signature_algorithm: Literal["ed25519_v1"]
    attestation_semantics: Literal["adapter_signed_bound_source_claim_v1"]
    nonce_semantics: Literal["authority_issued_unique_per_attestation_cycle_nonce_replayable_receipt_v1"]
    source_path_semantics: Literal["exact_adapter_source_path_binding_v1"]
    parent_gw027_policy_fingerprint: str
    parent_gw027_authority_context_fingerprint: str
    parent_gw027_observation_plan_fingerprint: str
    source_plan_fingerprint: str
    authority_context_fingerprint: str
    trust_anchor_registry_fingerprint: str
    mission_id: Literal["situation_profile_resolution.reference.v1"]
    cryptographic_adapter_authentication_claimed: Literal[True]
    underlying_os_hardware_source_authentication_claimed: Literal[False]
    hardware_attestation_claimed: Literal[False]
    production_key_protection_claimed: Literal[False]
    reference_private_keys_are_test_fixtures: Literal[True]
    wall_clock_freshness_claimed: Literal[False]
    parent_gw027_freshness_still_required: Literal[True]
    may_select_profile: Literal[False]
    may_change_hard_feasibility_directly: Literal[False]
    may_change_safety: Literal[False]
    may_change_qualification_authority: Literal[False]
    adapters: tuple[SourceAdapterContract, ...] = Field(min_length=1)

    @field_validator(
        "parent_gw027_policy_fingerprint",
        "parent_gw027_authority_context_fingerprint",
        "parent_gw027_observation_plan_fingerprint",
        "source_plan_fingerprint",
        "authority_context_fingerprint",
        "trust_anchor_registry_fingerprint",
    )
    @classmethod
    def valid_sha(cls, value: str) -> str:
        return _valid_sha(value, label="GW-028 policy identity")

    @model_validator(mode="after")
    def canonical(self) -> "SourceAuthenticityPolicy":
        ids = [item.adapter_id for item in self.adapters]
        if ids != sorted(ids) or len(ids) != len(set(ids)):
            raise ValueError("GW-028 adapter contracts must be unique and canonical")
        observers = [item.observer_id for item in self.adapters]
        if len(observers) != len(set(observers)):
            raise ValueError("GW-028 each GW-027 observer must have exactly one source adapter")
        trust_anchors = [item.trust_anchor_id for item in self.adapters]
        if len(trust_anchors) != len(set(trust_anchors)):
            raise ValueError("GW-028 trust-anchor ids must be unique")
        return self

    @classmethod
    def from_yaml(cls, path: str | Path) -> "SourceAuthenticityPolicy":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))

    @property
    def adapter_map(self) -> dict[str, SourceAdapterContract]:
        return {item.adapter_id: item for item in self.adapters}

    @property
    def observer_adapter_map(self) -> dict[str, SourceAdapterContract]:
        return {item.observer_id: item for item in self.adapters}


class SourceAuthenticityAuthorityContext(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    parent_gw027_policy_fingerprint: str
    parent_gw027_authority_context_fingerprint: str
    parent_gw027_observation_plan_fingerprint: str
    source_plan_fingerprint: str
    trust_anchor_registry_fingerprint: str
    mission_id: Literal["situation_profile_resolution.reference.v1"]
    cycle_count: int = Field(ge=1)

    @field_validator(
        "parent_gw027_policy_fingerprint",
        "parent_gw027_authority_context_fingerprint",
        "parent_gw027_observation_plan_fingerprint",
        "source_plan_fingerprint",
        "trust_anchor_registry_fingerprint",
    )
    @classmethod
    def valid_sha(cls, value: str) -> str:
        return _valid_sha(value, label="GW-028 authority context identity")

    @classmethod
    def from_yaml(cls, path: str | Path) -> "SourceAuthenticityAuthorityContext":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json"))


class SourceAdapterInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    adapter_id: str = Field(min_length=1)
    values: dict[str, object]

    @model_validator(mode="after")
    def canonical(self) -> "SourceAdapterInput":
        keys = list(self.values)
        if not keys or keys != sorted(keys):
            raise ValueError("GW-028 source adapter input fields must be non-empty and canonical")
        return self

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json"))


class SourceCycleInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    cycle: int = Field(ge=1)
    sources: tuple[SourceAdapterInput, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def canonical(self) -> "SourceCycleInput":
        ids = [item.adapter_id for item in self.sources]
        if ids != sorted(ids) or len(ids) != len(set(ids)):
            raise ValueError("GW-028 cycle source inputs must be unique and canonical")
        return self


class SourceAttestationMissionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[SOURCE_PLAN_SCHEMA] = Field(alias="schema")
    mission_id: Literal["situation_profile_resolution.reference.v1"]
    cycles: tuple[SourceCycleInput, ...] = Field(min_length=2)

    @model_validator(mode="after")
    def monotone(self) -> "SourceAttestationMissionPlan":
        cycles = [item.cycle for item in self.cycles]
        if cycles != list(range(1, len(cycles) + 1)):
            raise ValueError("GW-028 source cycles must be contiguous and monotone from 1")
        return self

    @classmethod
    def from_yaml(cls, path: str | Path) -> "SourceAttestationMissionPlan":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))

    @property
    def cycle_map(self) -> dict[int, SourceCycleInput]:
        return {item.cycle: item for item in self.cycles}


class ReferenceSigner(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    adapter_id: str = Field(min_length=1)
    private_key_b64: str
    reference_test_fixture_only: Literal[True]

    @field_validator("private_key_b64")
    @classmethod
    def valid_key(cls, value: str) -> str:
        return _valid_b64(value, label="GW-028 reference private key", expected_len=32)


class ReferenceSignerStore(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[SIGNER_SCHEMA] = Field(alias="schema")
    signers: tuple[ReferenceSigner, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def canonical(self) -> "ReferenceSignerStore":
        ids = [item.adapter_id for item in self.signers]
        if ids != sorted(ids) or len(ids) != len(set(ids)):
            raise ValueError("GW-028 reference signers must be unique and canonical")
        return self

    @classmethod
    def from_yaml(cls, path: str | Path) -> "ReferenceSignerStore":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def signer_map(self) -> dict[str, ReferenceSigner]:
        return {item.adapter_id: item for item in self.signers}


class SourceTrustAnchor(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    trust_anchor_id: str = Field(min_length=1)
    adapter_id: str = Field(min_length=1)
    public_key_b64: str
    public_key_sha256: str
    trust_semantics: Literal["configured_reference_ed25519_public_key_v1"]
    production_root_of_trust: Literal[False]

    @field_validator("public_key_b64")
    @classmethod
    def valid_pubkey(cls, value: str) -> str:
        return _valid_b64(value, label="GW-028 trust-anchor public key", expected_len=32)

    @field_validator("public_key_sha256")
    @classmethod
    def valid_pubkey_sha(cls, value: str) -> str:
        return _valid_sha(value, label="GW-028 trust-anchor public-key identity")

    @model_validator(mode="after")
    def bind_key(self) -> "SourceTrustAnchor":
        raw = base64.b64decode(self.public_key_b64)
        if hashlib.sha256(raw).hexdigest() != self.public_key_sha256:
            raise ValueError("GW-028 trust-anchor public-key SHA does not bind key bytes")
        return self


class SourceTrustAnchorRegistry(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[TRUST_ANCHOR_SCHEMA] = Field(alias="schema")
    registry_id: Literal["gw028.reference_source_trust_roots_v1"]
    anchors: tuple[SourceTrustAnchor, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def canonical(self) -> "SourceTrustAnchorRegistry":
        ids = [item.trust_anchor_id for item in self.anchors]
        if ids != sorted(ids) or len(ids) != len(set(ids)):
            raise ValueError("GW-028 trust anchors must be unique and canonical")
        adapters = [item.adapter_id for item in self.anchors]
        if len(adapters) != len(set(adapters)):
            raise ValueError("GW-028 each adapter must map to exactly one trust anchor")
        return self

    @classmethod
    def from_yaml(cls, path: str | Path) -> "SourceTrustAnchorRegistry":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))

    @property
    def anchor_map(self) -> dict[str, SourceTrustAnchor]:
        return {item.trust_anchor_id: item for item in self.anchors}

    @property
    def adapter_anchor_map(self) -> dict[str, SourceTrustAnchor]:
        return {item.adapter_id: item for item in self.anchors}


class SourceAdapterAttestation(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True, strict=True)

    schema_id: Literal[ATTESTATION_SCHEMA] = Field(alias="schema")
    authority: Literal["cryptographically_authenticated_source_adapter_claim_only"]
    policy_fingerprint: str
    authority_context_fingerprint: str
    trust_anchor_registry_fingerprint: str
    adapter_id: str = Field(min_length=1)
    adapter_version: str = Field(min_length=1)
    adapter_contract_fingerprint: str
    observer_id: str = Field(min_length=1)
    observer_version: str = Field(min_length=1)
    source_class: str = Field(min_length=1)
    measurement_path_id: str = Field(min_length=1)
    attestation_kind: Literal["ed25519_adapter_statement_v1"]
    trust_anchor_id: str = Field(min_length=1)
    public_key_sha256: str
    mission_id: Literal["situation_profile_resolution.reference.v1"]
    observed_cycle: int = Field(ge=1)
    issued_at_cycle: int = Field(ge=1)
    challenge_nonce: str = Field(min_length=32, max_length=128)
    source_input_fingerprint: str
    values: dict[str, Scalar]
    signature_algorithm: Literal["ed25519_v1"]
    signature_b64: str
    fingerprint: str

    @field_validator(
        "policy_fingerprint",
        "authority_context_fingerprint",
        "trust_anchor_registry_fingerprint",
        "adapter_contract_fingerprint",
        "public_key_sha256",
        "source_input_fingerprint",
        "fingerprint",
    )
    @classmethod
    def valid_sha(cls, value: str) -> str:
        return _valid_sha(value, label="GW-028 attestation identity")

    @field_validator("signature_b64")
    @classmethod
    def valid_sig(cls, value: str) -> str:
        return _valid_b64(value, label="GW-028 Ed25519 signature", expected_len=64)

    @model_validator(mode="after")
    def canonical(self) -> "SourceAdapterAttestation":
        if self.issued_at_cycle != self.observed_cycle:
            raise ValueError("GW-028 v1 attestation must be issued in the observed mission cycle")
        if list(self.values) != sorted(self.values):
            raise ValueError("GW-028 attestation values must be canonical")
        return self

    def signing_body(self) -> dict:
        body = self.model_dump(mode="json", by_alias=True)
        body.pop("signature_b64")
        body.pop("fingerprint")
        return body

    def replay_fingerprint(self) -> str:
        body = self.model_dump(mode="json", by_alias=True)
        claimed = body.pop("fingerprint")
        actual = canonical_sha256(body)
        if actual != claimed:
            raise RuntimeError("GW-028 source attestation fingerprint mismatch")
        return actual


class ValidatedSourceAdapterReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[RECEIPT_SCHEMA] = Field(alias="schema")
    authority: Literal["validated_source_adapter_attestation_only"]
    verification: Literal["ed25519_valid_ledger_bound_exact_source_path_v1"]
    policy_fingerprint: str
    authority_context_fingerprint: str
    trust_anchor_registry_fingerprint: str
    mission_id: Literal["situation_profile_resolution.reference.v1"]
    target_cycle: int = Field(ge=1)
    adapter_id: str
    adapter_version: str
    adapter_contract_fingerprint: str
    observer_id: str
    observer_version: str
    source_class: str
    measurement_path_id: str
    trust_anchor_id: str
    public_key_sha256: str
    source_input_fingerprint: str
    observer_input_fingerprint: str
    attestation: SourceAdapterAttestation
    fingerprint: str

    @field_validator(
        "policy_fingerprint",
        "authority_context_fingerprint",
        "adapter_contract_fingerprint",
        "public_key_sha256",
        "source_input_fingerprint",
        "observer_input_fingerprint",
        "fingerprint",
    )
    @classmethod
    def valid_sha(cls, value: str) -> str:
        return _valid_sha(value, label="GW-028 validated source receipt identity")

    @model_validator(mode="after")
    def semantic_closure(self) -> "ValidatedSourceAdapterReceipt":
        a = self.attestation
        if self.target_cycle != a.observed_cycle:
            raise ValueError("GW-028 receipt target cycle must equal attestation cycle")
        pairs = (
            (self.policy_fingerprint, a.policy_fingerprint),
            (self.authority_context_fingerprint, a.authority_context_fingerprint),
            (self.trust_anchor_registry_fingerprint, a.trust_anchor_registry_fingerprint),
            (self.adapter_id, a.adapter_id),
            (self.adapter_version, a.adapter_version),
            (self.adapter_contract_fingerprint, a.adapter_contract_fingerprint),
            (self.observer_id, a.observer_id),
            (self.observer_version, a.observer_version),
            (self.source_class, a.source_class),
            (self.measurement_path_id, a.measurement_path_id),
            (self.trust_anchor_id, a.trust_anchor_id),
            (self.public_key_sha256, a.public_key_sha256),
            (self.source_input_fingerprint, a.source_input_fingerprint),
        )
        if any(left != right for left, right in pairs):
            raise ValueError("GW-028 validated source receipt does not semantically close over attestation")
        observer_input = ObserverInput(observer_id=self.observer_id, values=dict(a.values))
        if observer_input.fingerprint != self.observer_input_fingerprint:
            raise ValueError("GW-028 observer-input fingerprint does not bind attested values")
        return self

    def replay_fingerprint(self) -> str:
        body = self.model_dump(mode="json", by_alias=True)
        claimed = body.pop("fingerprint")
        actual = canonical_sha256(body)
        if actual != claimed:
            raise RuntimeError("GW-028 validated source receipt fingerprint mismatch")
        return actual

    def validate_against(
        self,
        authority: "SourceAuthenticityAuthority",
        *,
        expected_target_cycle: int | None = None,
    ) -> "ValidatedSourceAdapterReceipt":
        return authority.revalidate_receipt(self, expected_target_cycle=expected_target_cycle)


class SourceAuthenticityError(RuntimeError):
    pass


class SourceAuthenticityAuthority:
    """GW-028 cryptographic adapter-authenticity authority.

    The Ed25519 signature proves that an attestation was emitted by the private key
    corresponding to the policy trust anchor *inside this reference environment*.
    The reference private keys are deliberately shipped as test fixtures, so GW-028
    does not claim production key protection, OS/hardware root of trust, TPM identity,
    or hardware attestation. The authority also requires exact source-path bindings,
    a cycle-bound authority-issued nonce, issuance-ledger replay, and exact handoff to
    the frozen GW-027 ObserverInput.
    """

    def __init__(
        self,
        *,
        policy: SourceAuthenticityPolicy,
        context: SourceAuthenticityAuthorityContext,
        plan: SourceAttestationMissionPlan,
        signers: ReferenceSignerStore | None = None,
        signing_provider: object | None = None,
        trust_anchors: SourceTrustAnchorRegistry,
        parent: ObservationAuthorizedPhysicalResidencyRuntime,
    ) -> None:
        if (signers is None) == (signing_provider is None):
            raise RuntimeError("GW-028 requires exactly one signing source: reference signers or external provider")
        self.policy = policy
        self.context = context
        self.plan = plan
        self.signers = signers
        self.signing_provider = signing_provider
        self.trust_anchors = trust_anchors
        self.parent = parent
        self.current_cycle = 0
        self._expected_inputs: dict[tuple[int, str], SourceAdapterInput] = {}
        self._challenges: dict[str, tuple[int, str]] = {}
        self._issued_attestations: dict[str, dict] = {}
        for cycle in self.plan.cycles:
            for source in cycle.sources:
                self._expected_inputs[(cycle.cycle, source.adapter_id)] = source
        self.validate_bindings()

    def validate_bindings(self) -> None:
        self.parent._validate_bindings()
        if self.policy.parent_gw027_policy_fingerprint != self.parent.policy.fingerprint:
            raise RuntimeError("GW-028 frozen GW-027 policy mismatch")
        if self.policy.parent_gw027_authority_context_fingerprint != self.parent.context.fingerprint:
            raise RuntimeError("GW-028 frozen GW-027 authority context mismatch")
        if self.policy.parent_gw027_observation_plan_fingerprint != self.parent.observation_plan.fingerprint:
            raise RuntimeError("GW-028 frozen GW-027 observation plan mismatch")
        if self.policy.source_plan_fingerprint != self.plan.fingerprint:
            raise RuntimeError("GW-028 source plan identity mismatch")
        if self.policy.authority_context_fingerprint != self.context.fingerprint:
            raise RuntimeError("GW-028 source authority context mismatch")
        if self.policy.trust_anchor_registry_fingerprint != self.trust_anchors.fingerprint:
            raise RuntimeError("GW-028 policy trust-anchor registry mismatch")
        if self.context.parent_gw027_policy_fingerprint != self.parent.policy.fingerprint:
            raise RuntimeError("GW-028 context parent policy mismatch")
        if self.context.parent_gw027_authority_context_fingerprint != self.parent.context.fingerprint:
            raise RuntimeError("GW-028 context parent authority mismatch")
        if self.context.parent_gw027_observation_plan_fingerprint != self.parent.observation_plan.fingerprint:
            raise RuntimeError("GW-028 context parent observation plan mismatch")
        if self.context.source_plan_fingerprint != self.plan.fingerprint:
            raise RuntimeError("GW-028 context source plan mismatch")
        if self.context.trust_anchor_registry_fingerprint != self.trust_anchors.fingerprint:
            raise RuntimeError("GW-028 context trust-anchor registry mismatch")
        if self.context.mission_id != self.plan.mission_id or self.context.mission_id != self.policy.mission_id:
            raise RuntimeError("GW-028 mission identity mismatch")
        if self.context.cycle_count != len(self.plan.cycles):
            raise RuntimeError("GW-028 context cycle count mismatch")
        if len(self.plan.cycles) != len(self.parent.observation_plan.cycles):
            raise RuntimeError("GW-028 source plan cycle count differs from frozen GW-027 plan")

        adapter_by_observer = self.policy.observer_adapter_map
        if set(adapter_by_observer) != set(self.parent.policy.observer_map):
            raise RuntimeError("GW-028 adapters must cover every frozen GW-027 observer exactly once")
        signer_map = self.signers.signer_map if self.signers is not None else None
        if signer_map is not None and set(signer_map) != set(self.policy.adapter_map):
            raise RuntimeError("GW-028 reference signer set must exactly match adapter contracts")
        if self.signing_provider is not None:
            provider_ids = set(getattr(self.signing_provider, "adapter_ids", ()))
            if provider_ids != set(self.policy.adapter_map):
                raise RuntimeError("GW-028 external signing provider must exactly cover adapter contracts")
            validate = getattr(self.signing_provider, "validate_bindings", None)
            if not callable(validate):
                raise RuntimeError("GW-028 external signing provider lacks binding validation")
            validate(policy=self.policy, trust_anchors=self.trust_anchors)
        anchor_by_adapter = self.trust_anchors.adapter_anchor_map
        if set(anchor_by_adapter) != set(self.policy.adapter_map):
            raise RuntimeError("GW-028 trust-anchor registry must exactly cover adapter contracts")

        for adapter in self.policy.adapters:
            parent_observer = self.parent.policy.observer_map.get(adapter.observer_id)
            if parent_observer is None:
                raise RuntimeError("GW-028 adapter targets an unauthorized GW-027 observer")
            if adapter.observer_version != parent_observer.observer_version:
                raise RuntimeError("GW-028 adapter observer version mismatch")
            parent_fields = tuple(field.field_name for field in parent_observer.fields)
            if adapter.fields != parent_fields:
                raise RuntimeError("GW-028 adapter field set differs from frozen GW-027 observer contract")
            anchor = anchor_by_adapter[adapter.adapter_id]
            if anchor.trust_anchor_id != adapter.trust_anchor_id:
                raise RuntimeError("GW-028 adapter trust-anchor id differs from configured trust root")
            if anchor.public_key_b64 != adapter.public_key_b64 or anchor.public_key_sha256 != adapter.public_key_sha256:
                raise RuntimeError("GW-028 adapter public key differs from configured trust root")
            if signer_map is not None:
                signer = signer_map[adapter.adapter_id]
                private = Ed25519PrivateKey.from_private_bytes(base64.b64decode(signer.private_key_b64))
                public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
                if base64.b64encode(public).decode("ascii") != anchor.public_key_b64:
                    raise RuntimeError("GW-028 reference signer does not match configured trust root")

        for source_cycle, parent_cycle in zip(self.plan.cycles, self.parent.observation_plan.cycles, strict=True):
            if source_cycle.cycle != parent_cycle.cycle:
                raise RuntimeError("GW-028 source cycle does not align with frozen GW-027 cycle")
            parent_inputs = {item.observer_id: item for item in parent_cycle.observations}
            expected_adapters = set(self.policy.adapter_map)
            actual_adapters = {item.adapter_id for item in source_cycle.sources}
            if actual_adapters != expected_adapters:
                raise RuntimeError(f"GW-028 cycle {source_cycle.cycle} adapter coverage mismatch")
            for source in source_cycle.sources:
                adapter = self.policy.adapter_map[source.adapter_id]
                if tuple(source.values) != adapter.fields:
                    raise RuntimeError("GW-028 source input field set differs from adapter authorization")
                parent_input = parent_inputs[adapter.observer_id]
                if dict(source.values) != dict(parent_input.values):
                    raise RuntimeError("GW-028 reference source values drift from frozen GW-027 observation semantics")

    def advance_cycle(self, cycle: int) -> None:
        self.validate_bindings()
        if cycle != self.current_cycle + 1:
            raise SourceAuthenticityError("GW-028 authority clock must advance monotonically by one")
        if cycle > len(self.plan.cycles):
            raise SourceAuthenticityError("GW-028 authority clock exceeds source mission plan")
        self.current_cycle = cycle

    def _new_challenge(self, *, cycle: int, adapter_id: str) -> str:
        nonce = secrets.token_hex(24)
        if nonce in self._challenges:
            raise SourceAuthenticityError("GW-028 challenge nonce collision")
        self._challenges[nonce] = (cycle, adapter_id)
        return nonce

    def issue_cycle_attestations(self, cycle: int) -> tuple[SourceAdapterAttestation, ...]:
        if cycle != self.current_cycle:
            raise SourceAuthenticityError("GW-028 source attestations may only be issued for current cycle")
        source_cycle = self.plan.cycle_map.get(cycle)
        if source_cycle is None:
            raise SourceAuthenticityError("GW-028 source plan has no current cycle")
        result = tuple(self._issue_attestation(cycle, item) for item in source_cycle.sources)
        keys = [(item.adapter_id, item.fingerprint) for item in result]
        if keys != sorted(keys):
            raise SourceAuthenticityError("GW-028 issued attestation order drift")
        return result

    def _issue_attestation(self, cycle: int, source: SourceAdapterInput) -> SourceAdapterAttestation:
        adapter = self.policy.adapter_map.get(source.adapter_id)
        if adapter is None:
            raise SourceAuthenticityError("GW-028 source adapter is not authorized")
        expected = self._expected_inputs.get((cycle, source.adapter_id))
        if expected is None or expected.fingerprint != source.fingerprint:
            raise SourceAuthenticityError("GW-028 source input is not bound to current authority")
        if tuple(source.values) != adapter.fields:
            raise SourceAuthenticityError("GW-028 source input field set differs from adapter contract")
        challenge = self._new_challenge(cycle=cycle, adapter_id=adapter.adapter_id)
        observer_input = ObserverInput(observer_id=adapter.observer_id, values=dict(source.values))
        body = {
            "schema": ATTESTATION_SCHEMA,
            "authority": "cryptographically_authenticated_source_adapter_claim_only",
            "policy_fingerprint": self.policy.fingerprint,
            "authority_context_fingerprint": self.context.fingerprint,
            "trust_anchor_registry_fingerprint": self.trust_anchors.fingerprint,
            "adapter_id": adapter.adapter_id,
            "adapter_version": adapter.adapter_version,
            "adapter_contract_fingerprint": adapter.fingerprint,
            "observer_id": adapter.observer_id,
            "observer_version": adapter.observer_version,
            "source_class": adapter.source_class,
            "measurement_path_id": adapter.measurement_path_id,
            "attestation_kind": adapter.attestation_kind,
            "trust_anchor_id": adapter.trust_anchor_id,
            "public_key_sha256": adapter.public_key_sha256,
            "mission_id": self.plan.mission_id,
            "observed_cycle": cycle,
            "issued_at_cycle": self.current_cycle,
            "challenge_nonce": challenge,
            "source_input_fingerprint": source.fingerprint,
            "values": observer_input.values,
            "signature_algorithm": "ed25519_v1",
        }
        if self.signers is not None:
            signer = self.signers.signer_map[adapter.adapter_id]
            private = Ed25519PrivateKey.from_private_bytes(base64.b64decode(signer.private_key_b64))
            signature = private.sign(_canonical_bytes(body))
        else:
            sign = getattr(self.signing_provider, "sign_attestation", None)
            if not callable(sign):
                raise SourceAuthenticityError("GW-028 external signing provider cannot sign attestations")
            signature = sign(adapter=adapter, body=body)
            if not isinstance(signature, bytes) or len(signature) != 64:
                raise SourceAuthenticityError("GW-028 external signing provider returned invalid Ed25519 signature")
        signed = {**body, "signature_b64": base64.b64encode(signature).decode("ascii")}
        attestation = SourceAdapterAttestation.model_validate(
            {**signed, "fingerprint": canonical_sha256(signed)}
        )
        self._issued_attestations[attestation.fingerprint] = attestation.model_dump(mode="json", by_alias=True)
        return attestation

    def _verify_attestation(
        self,
        attestation: SourceAdapterAttestation,
        *,
        expected_target_cycle: int,
        require_current_cycle: bool,
    ) -> ObserverInput:
        self.validate_bindings()
        attestation.replay_fingerprint()
        if require_current_cycle and expected_target_cycle != self.current_cycle:
            raise SourceAuthenticityError("GW-028 current-use target cycle must equal authority cycle")
        if attestation.observed_cycle != expected_target_cycle or attestation.issued_at_cycle != expected_target_cycle:
            raise SourceAuthenticityError("GW-028 attestation cycle does not match current use boundary")
        if attestation.policy_fingerprint != self.policy.fingerprint:
            raise SourceAuthenticityError("GW-028 attestation policy drift")
        if attestation.authority_context_fingerprint != self.context.fingerprint:
            raise SourceAuthenticityError("GW-028 attestation authority context drift")
        if attestation.trust_anchor_registry_fingerprint != self.trust_anchors.fingerprint:
            raise SourceAuthenticityError("GW-028 attestation trust-anchor registry drift")
        if attestation.mission_id != self.plan.mission_id:
            raise SourceAuthenticityError("GW-028 attestation mission drift")
        adapter = self.policy.adapter_map.get(attestation.adapter_id)
        if adapter is None:
            raise SourceAuthenticityError("GW-028 attestation adapter is no longer authorized")
        exact_fields = {
            "adapter_version": adapter.adapter_version,
            "adapter_contract_fingerprint": adapter.fingerprint,
            "observer_id": adapter.observer_id,
            "observer_version": adapter.observer_version,
            "source_class": adapter.source_class,
            "measurement_path_id": adapter.measurement_path_id,
            "attestation_kind": adapter.attestation_kind,
            "trust_anchor_id": adapter.trust_anchor_id,
            "public_key_sha256": adapter.public_key_sha256,
        }
        for name, expected in exact_fields.items():
            if getattr(attestation, name) != expected:
                raise SourceAuthenticityError(f"GW-028 attestation {name} drift")
        expected_source = self._expected_inputs.get((expected_target_cycle, adapter.adapter_id))
        if expected_source is None or expected_source.fingerprint != attestation.source_input_fingerprint:
            raise SourceAuthenticityError("GW-028 attestation source input is not authority-bound")
        if tuple(attestation.values) != adapter.fields or dict(attestation.values) != dict(expected_source.values):
            raise SourceAuthenticityError("GW-028 attestation values drift from bound source input")
        challenge = self._challenges.get(attestation.challenge_nonce)
        if challenge != (expected_target_cycle, adapter.adapter_id):
            raise SourceAuthenticityError("GW-028 attestation challenge nonce is not authority-issued for this adapter/cycle")
        anchor = self.trust_anchors.anchor_map.get(adapter.trust_anchor_id)
        if anchor is None or anchor.adapter_id != adapter.adapter_id:
            raise SourceAuthenticityError("GW-028 configured trust anchor missing for adapter")
        if anchor.public_key_sha256 != attestation.public_key_sha256:
            raise SourceAuthenticityError("GW-028 attestation public key differs from configured trust root")
        public = Ed25519PublicKey.from_public_bytes(base64.b64decode(anchor.public_key_b64))
        try:
            public.verify(base64.b64decode(attestation.signature_b64), _canonical_bytes(attestation.signing_body()))
        except InvalidSignature as exc:
            raise SourceAuthenticityError("GW-028 Ed25519 source-adapter signature invalid") from exc
        ledger = self._issued_attestations.get(attestation.fingerprint)
        actual = attestation.model_dump(mode="json", by_alias=True)
        if ledger is None or ledger != actual:
            raise SourceAuthenticityError("GW-028 attestation is not an exact authority-issued statement")
        return ObserverInput(observer_id=adapter.observer_id, values=dict(attestation.values))

    def validate_attestation(
        self,
        attestation: SourceAdapterAttestation,
        *,
        expected_target_cycle: int,
    ) -> ValidatedSourceAdapterReceipt:
        observer_input = self._verify_attestation(
            attestation, expected_target_cycle=expected_target_cycle, require_current_cycle=True
        )
        adapter = self.policy.adapter_map[attestation.adapter_id]
        body = {
            "schema": RECEIPT_SCHEMA,
            "authority": "validated_source_adapter_attestation_only",
            "verification": "ed25519_valid_ledger_bound_exact_source_path_v1",
            "policy_fingerprint": self.policy.fingerprint,
            "authority_context_fingerprint": self.context.fingerprint,
            "trust_anchor_registry_fingerprint": self.trust_anchors.fingerprint,
            "mission_id": self.plan.mission_id,
            "target_cycle": expected_target_cycle,
            "adapter_id": adapter.adapter_id,
            "adapter_version": adapter.adapter_version,
            "adapter_contract_fingerprint": adapter.fingerprint,
            "observer_id": adapter.observer_id,
            "observer_version": adapter.observer_version,
            "source_class": adapter.source_class,
            "measurement_path_id": adapter.measurement_path_id,
            "trust_anchor_id": adapter.trust_anchor_id,
            "public_key_sha256": adapter.public_key_sha256,
            "source_input_fingerprint": attestation.source_input_fingerprint,
            "observer_input_fingerprint": observer_input.fingerprint,
            "attestation": attestation.model_dump(mode="json", by_alias=True),
        }
        return ValidatedSourceAdapterReceipt.model_validate(
            {**body, "fingerprint": canonical_sha256(body)}
        )

    def revalidate_receipt(
        self,
        receipt: ValidatedSourceAdapterReceipt,
        *,
        expected_target_cycle: int | None = None,
    ) -> ValidatedSourceAdapterReceipt:
        self.validate_bindings()
        receipt.replay_fingerprint()
        cycle = receipt.target_cycle if expected_target_cycle is None else expected_target_cycle
        if expected_target_cycle is not None and receipt.target_cycle != expected_target_cycle:
            raise SourceAuthenticityError("GW-028 source receipt target cycle does not match current use boundary")
        observer_input = self._verify_attestation(
            receipt.attestation,
            expected_target_cycle=cycle,
            require_current_cycle=expected_target_cycle is not None,
        )
        adapter = self.policy.adapter_map[receipt.adapter_id]
        body = {
            "schema": RECEIPT_SCHEMA,
            "authority": "validated_source_adapter_attestation_only",
            "verification": "ed25519_valid_ledger_bound_exact_source_path_v1",
            "policy_fingerprint": self.policy.fingerprint,
            "authority_context_fingerprint": self.context.fingerprint,
            "trust_anchor_registry_fingerprint": self.trust_anchors.fingerprint,
            "mission_id": self.plan.mission_id,
            "target_cycle": cycle,
            "adapter_id": adapter.adapter_id,
            "adapter_version": adapter.adapter_version,
            "adapter_contract_fingerprint": adapter.fingerprint,
            "observer_id": adapter.observer_id,
            "observer_version": adapter.observer_version,
            "source_class": adapter.source_class,
            "measurement_path_id": adapter.measurement_path_id,
            "trust_anchor_id": adapter.trust_anchor_id,
            "public_key_sha256": adapter.public_key_sha256,
            "source_input_fingerprint": receipt.attestation.source_input_fingerprint,
            "observer_input_fingerprint": observer_input.fingerprint,
            "attestation": receipt.attestation.model_dump(mode="json", by_alias=True),
        }
        rebuilt = ValidatedSourceAdapterReceipt.model_validate(
            {**body, "fingerprint": canonical_sha256(body)}
        )
        if rebuilt.fingerprint != receipt.fingerprint:
            raise SourceAuthenticityError("GW-028 source receipt does not replay from signed authority evidence")
        return receipt


@dataclass(frozen=True, slots=True)
class SourceAuthenticityBoundaryEvent:
    cycle: int
    boundary: str
    source_receipt_fingerprints: tuple[str, ...]
    adapters: tuple[str, ...]
    attestation_revalidation_performed: bool
    parent_gw027_revalidation_performed: bool

    def to_dict(self) -> dict:
        return {
            "cycle": self.cycle,
            "boundary": self.boundary,
            "source_receipt_fingerprints": list(self.source_receipt_fingerprints),
            "adapters": list(self.adapters),
            "attestation_revalidation_performed": self.attestation_revalidation_performed,
            "parent_gw027_revalidation_performed": self.parent_gw027_revalidation_performed,
        }


class SourceAttestedObservationRuntime:
    """GW-028: source-adapter attestation -> frozen GW-027 -> GW-026/GW-025 runtime."""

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
        self.signers = ReferenceSignerStore.from_yaml(
            self.root / "config" / "source_attestation" / "reference_signers.yaml"
        )
        self.trust_anchors = SourceTrustAnchorRegistry.from_yaml(
            self.root / "config" / "source_attestation" / "trust_anchors.yaml"
        )
        self.authority = SourceAuthenticityAuthority(
            policy=self.policy,
            context=self.context,
            plan=self.source_plan,
            signers=self.signers,
            trust_anchors=self.trust_anchors,
            parent=self.parent,
        )
        self._source_receipts: dict[int, tuple[ValidatedSourceAdapterReceipt, ...]] = {}
        self._source_boundary_events: list[SourceAuthenticityBoundaryEvent] = []
        self._validate_bindings()

    def _validate_bindings(self) -> None:
        self.parent._validate_bindings()
        self.authority.validate_bindings()

    def _snapshot_provider(self, cycle: int) -> SituationSnapshot:
        self._validate_bindings()
        self.authority.advance_cycle(cycle)
        attestations = self.authority.issue_cycle_attestations(cycle)
        receipts = tuple(
            self.authority.validate_attestation(item, expected_target_cycle=cycle)
            for item in attestations
        )
        observer_receipt_map = {item.observer_id: item for item in receipts}
        parent_cycle = self.parent.observation_plan.cycle_map[cycle]
        for parent_input in parent_cycle.observations:
            source_receipt = observer_receipt_map.get(parent_input.observer_id)
            if source_receipt is None:
                raise RuntimeError("GW-028 missing attested source before frozen GW-027 ObserverInput issuance")
            if source_receipt.observer_input_fingerprint != parent_input.fingerprint:
                raise RuntimeError("GW-028 attested source does not bind exact frozen GW-027 ObserverInput")
        self._source_receipts[cycle] = receipts

        self.parent.authority.advance_cycle(cycle)
        claims = self.parent.authority.issue_cycle_claims(cycle)
        trusted = self.parent.authority.assemble_snapshot(target_cycle=cycle, claims=claims)
        # Close GW-028 receipt -> GW-027 claim linkage before any GW-026 use.
        by_observer = {item.observer_id: item for item in receipts}
        for claim in claims:
            source_receipt = by_observer[claim.observer_id]
            if claim.source_input_fingerprint != source_receipt.observer_input_fingerprint:
                raise RuntimeError("GW-028 signed source does not bind the GW-027 claim source input")
        expected = self.parent.parent.plan.cycles[cycle - 1].situation_snapshot
        if trusted.snapshot != expected:
            raise RuntimeError("GW-028 attested source world drifts from frozen downstream mission semantics")
        self.parent._receipts[cycle] = trusted
        return trusted.snapshot

    def _source_guard(self, cycle: int, snapshot: SituationSnapshot, boundary: str) -> None:
        self._validate_bindings()
        receipts = self._source_receipts.get(cycle)
        if receipts is None:
            raise RuntimeError("GW-028 missing source-attestation receipts before GW-027 use")
        for receipt in receipts:
            self.authority.revalidate_receipt(receipt, expected_target_cycle=cycle)
        parent_receipt: TrustedSituationSnapshotReceipt | None = self.parent._receipts.get(cycle)
        if parent_receipt is None:
            raise RuntimeError("GW-028 missing frozen GW-027 trusted snapshot receipt")
        by_observer = {item.observer_id: item for item in receipts}
        for claim in parent_receipt.claims:
            source_receipt = by_observer.get(claim.observer_id)
            if source_receipt is None or claim.source_input_fingerprint != source_receipt.observer_input_fingerprint:
                raise RuntimeError("GW-028 source provenance drift before GW-027/GW-026 use")
        self.parent._observation_guard(cycle, snapshot, boundary)
        ordered = tuple(sorted(receipts, key=lambda item: item.adapter_id))
        self._source_boundary_events.append(
            SourceAuthenticityBoundaryEvent(
                cycle=cycle,
                boundary=boundary,
                source_receipt_fingerprints=tuple(item.fingerprint for item in ordered),
                adapters=tuple(item.adapter_id for item in ordered),
                attestation_revalidation_performed=True,
                parent_gw027_revalidation_performed=True,
            )
        )

    def _build_gw027_result(self, gw026_result: dict) -> dict:
        receipts = [
            self.parent._receipts[cycle].model_dump(mode="json", by_alias=True)
            for cycle in sorted(self.parent._receipts)
        ]
        result = {
            "schema": "gestaltwandler.gw027_observation_authority_reference.v1",
            "authority": "authorized_observation_then_gw026_profile_resolution_then_gw025_physical_residency",
            "observation_policy_fingerprint": self.parent.policy.fingerprint,
            "observation_authority_context_fingerprint": self.parent.context.fingerprint,
            "observation_plan_fingerprint": self.parent.observation_plan.fingerprint,
            "parent_gw026_policy_fingerprint": self.parent.parent.policy.fingerprint,
            "parent_resolution_authority_context_fingerprint": self.parent.parent.resolution_authority_context.fingerprint,
            "parent_gw026_mission_plan_fingerprint": self.parent.parent.plan.fingerprint,
            "trusted_snapshot_receipts": receipts,
            "observation_boundary_events": [item.to_dict() for item in self.parent._boundary_events],
            "gw026_runtime": gw026_result,
            "boundaries": {
                "observation_authority": self.parent.policy.authority,
                "observation_source_semantics": self.parent.policy.observation_source_semantics,
                "freshness_semantics": self.parent.policy.freshness_semantics,
                "authority_clock": self.parent.policy.authority_clock,
                "field_authority_semantics": self.parent.policy.field_authority_semantics,
                "source_integrity_semantics": self.parent.policy.source_integrity_semantics,
                "receipt_replay_required_before_gw026": True,
                "wall_clock_freshness_claimed": False,
                "cryptographic_source_authentication_claimed": False,
                "hardware_attestation_claimed": False,
                "profile_id_supplied_by_observation_plan": False,
                "observation_authority_may_select_profile": False,
                "observation_authority_may_change_hard_feasibility_directly": False,
                "snapshot_values_may_resolve_to_different_authorized_profile": True,
                "planning_authority": "ranking_only",
                "memory_reclaimed_bytes": None,
                "physical_memory_reclamation_verified": False,
            },
        }
        result["structural_fingerprint"] = canonical_sha256(gw027_structural_projection(result))
        result["reference_fingerprint"] = canonical_sha256(result)
        return result

    def run(self, *, observe_processes: bool = True) -> dict:
        self._source_receipts = {}
        self._source_boundary_events = []
        self.parent._receipts = {}
        self.parent._boundary_events = []
        gw026_result = self.parent.parent.run(
            observe_processes=observe_processes,
            snapshot_provider=self._snapshot_provider,
            observation_guard=self._source_guard,
        )
        gw027_result = self._build_gw027_result(gw026_result)

        source_receipts = [
            {
                "cycle": cycle,
                "receipts": [
                    item.model_dump(mode="json", by_alias=True)
                    for item in sorted(receipts, key=lambda x: x.adapter_id)
                ],
            }
            for cycle, receipts in sorted(self._source_receipts.items())
        ]
        result = {
            "schema": REFERENCE_SCHEMA,
            "authority": "gw028_source_attestation_then_frozen_gw027_observation_authority",
            "source_authenticity_policy_fingerprint": self.policy.fingerprint,
            "source_authenticity_authority_context_fingerprint": self.context.fingerprint,
            "source_attestation_plan_fingerprint": self.source_plan.fingerprint,
            "source_trust_anchor_registry_fingerprint": self.trust_anchors.fingerprint,
            "parent_gw027_policy_fingerprint": self.parent.policy.fingerprint,
            "parent_gw027_authority_context_fingerprint": self.parent.context.fingerprint,
            "parent_gw027_observation_plan_fingerprint": self.parent.observation_plan.fingerprint,
            "source_adapter_contracts": [
                {**item.model_dump(mode="json"), "fingerprint": item.fingerprint}
                for item in self.policy.adapters
            ],
            "source_receipts": source_receipts,
            "source_boundary_events": [item.to_dict() for item in self._source_boundary_events],
            "gw027_runtime": gw027_result,
            "boundaries": {
                "cryptographic_adapter_authentication_claimed": True,
                "signature_algorithm": "ed25519_v1",
                "nonce_semantics": self.policy.nonce_semantics,
                "nonce_replay_semantics": "nonce_unique_per_issuance_receipt_replay_allowed_v1",
                "configured_trust_root_registry": True,
                "configured_trust_root_is_production_root": False,
                "source_path_semantics": self.policy.source_path_semantics,
                "underlying_os_hardware_source_authentication_claimed": False,
                "hardware_attestation_claimed": False,
                "production_key_protection_claimed": False,
                "reference_private_keys_are_test_fixtures": True,
                "wall_clock_freshness_claimed": False,
                "parent_gw027_cycle_freshness_required": True,
                "source_authenticity_may_select_profile": False,
                "source_authenticity_may_change_hard_feasibility_directly": False,
                "source_authenticity_may_change_safety": False,
                "source_authenticity_may_change_qualification_authority": False,
                "planning_authority": "ranking_only",
                "memory_reclaimed_bytes": None,
                "physical_memory_reclamation_verified": False,
            },
        }
        result["structural_fingerprint"] = canonical_sha256(structural_projection(result))
        result["reference_fingerprint"] = canonical_sha256(result)
        return result


def structural_projection(result: dict) -> dict:
    adapters = result["source_adapter_contracts"]
    receipts = result["source_receipts"]
    parent = result["gw027_runtime"]
    return {
        "schema": STRUCTURAL_SCHEMA,
        "source_authenticity_policy_fingerprint": result["source_authenticity_policy_fingerprint"],
        "source_authenticity_authority_context_fingerprint": result[
            "source_authenticity_authority_context_fingerprint"
        ],
        "source_attestation_plan_fingerprint": result["source_attestation_plan_fingerprint"],
        "source_trust_anchor_registry_fingerprint": result["source_trust_anchor_registry_fingerprint"],
        "parent_gw027_policy_fingerprint": result["parent_gw027_policy_fingerprint"],
        "parent_gw027_authority_context_fingerprint": result[
            "parent_gw027_authority_context_fingerprint"
        ],
        "parent_gw027_observation_plan_fingerprint": result[
            "parent_gw027_observation_plan_fingerprint"
        ],
        "adapter_contracts": [
            {
                "adapter_id": item["adapter_id"],
                "adapter_version": item["adapter_version"],
                "observer_id": item["observer_id"],
                "observer_version": item["observer_version"],
                "source_class": item["source_class"],
                "measurement_path_id": item["measurement_path_id"],
                "attestation_kind": item["attestation_kind"],
                "trust_anchor_id": item["trust_anchor_id"],
                "public_key_sha256": item["public_key_sha256"],
                "fields": item["fields"],
                "underlying_os_hardware_source_attested": item[
                    "underlying_os_hardware_source_attested"
                ],
                "fingerprint": item["fingerprint"],
            }
            for item in adapters
        ],
        "source_receipt_structure": [
            {
                "cycle": cycle["cycle"],
                "receipts": [
                    {
                        "adapter_id": receipt["adapter_id"],
                        "adapter_version": receipt["adapter_version"],
                        "adapter_contract_fingerprint": receipt["adapter_contract_fingerprint"],
                        "observer_id": receipt["observer_id"],
                        "observer_version": receipt["observer_version"],
                        "source_class": receipt["source_class"],
                        "measurement_path_id": receipt["measurement_path_id"],
                        "trust_anchor_id": receipt["trust_anchor_id"],
                        "public_key_sha256": receipt["public_key_sha256"],
                        "source_input_fingerprint": receipt["source_input_fingerprint"],
                        "observer_input_fingerprint": receipt["observer_input_fingerprint"],
                        "target_cycle": receipt["target_cycle"],
                        "signature_algorithm": receipt["attestation"]["signature_algorithm"],
                        "signature_verified": True,
                    }
                    for receipt in cycle["receipts"]
                ],
            }
            for cycle in receipts
        ],
        "source_boundary_sequence": [
            (item["cycle"], item["boundary"], tuple(item["adapters"]))
            for item in result["source_boundary_events"]
        ],
        "source_preuse_attestation_revalidations": sum(
            len(item["adapters"]) for item in result["source_boundary_events"]
        ),
        "parent_gw027_structural_fingerprint": parent["structural_fingerprint"],
        "profile_sequence": [
            item["selected_profile_id"]
            for item in parent["gw026_runtime"]["profile_resolution_decisions"]
        ],
        "selection_sequence": [
            item["selected_capability"] for item in parent["gw026_runtime"]["cycles"]
        ],
        "physical_eviction_sequence": [
            (item["cycle"], tuple(item["physical_evictions"]))
            for item in parent["gw026_runtime"]["cycles"]
            if item["physical_evictions"]
        ],
        "final_canonical_state": parent["gw026_runtime"]["final_canonical_state"],
        "boundaries": result["boundaries"],
    }
