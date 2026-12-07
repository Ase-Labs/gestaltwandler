from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictStr,
    field_validator,
    model_validator,
)
import yaml

from .experience import canonical_sha256
from .situation_profile_resolution import (
    SituationProfileResolvedPhysicalResidencyRuntime,
    SituationSnapshot,
    structural_projection as gw026_structural_projection,
)

POLICY_SCHEMA = "gestaltwandler.gw027_observation_authority_policy.v1"
MISSION_SCHEMA = "gestaltwandler.gw027_observation_mission.v1"
CLAIM_SCHEMA = "gestaltwandler.gw027_observation_claim.v1"
SNAPSHOT_RECEIPT_SCHEMA = "gestaltwandler.gw027_trusted_situation_snapshot_receipt.v1"
REFERENCE_SCHEMA = "gestaltwandler.gw027_observation_authority_reference.v1"
STRUCTURAL_SCHEMA = "gestaltwandler.gw027_observation_authority_structure.v1"

SITUATION_FIELDS = tuple(SituationSnapshot.model_fields.keys())
NUMERIC_FIELDS = {
    "ram_available_mb",
    "storage_available_mb",
    "cpu_available_units",
    "energy_available_j",
}
BOOLEAN_FIELDS = {"gpu_available", "network_available", "offline_required"}
STRING_FIELDS = {"hardware_health"}
Scalar = StrictFloat | StrictBool | StrictStr


def _valid_sha(value: str, *, label: str) -> str:
    value = value.lower()
    if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
        raise ValueError(f"{label} must be SHA-256 hex")
    return value


def _normalize_value(field_name: str, value: object) -> float | bool | str:
    if field_name in NUMERIC_FIELDS:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"GW-027 {field_name} must be numeric")
        return float(value)
    if field_name in BOOLEAN_FIELDS:
        if not isinstance(value, bool):
            raise ValueError(f"GW-027 {field_name} must be boolean")
        return value
    if field_name in STRING_FIELDS:
        if not isinstance(value, str) or not value:
            raise ValueError(f"GW-027 {field_name} must be a non-empty string")
        return value
    raise ValueError(f"GW-027 unknown SituationSnapshot field: {field_name}")


class AuthorizedObservedField(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    field_name: str = Field(min_length=1)
    max_age_cycles: int = Field(ge=0)

    @field_validator("field_name")
    @classmethod
    def known_field(cls, value: str) -> str:
        if value not in SITUATION_FIELDS:
            raise ValueError(f"GW-027 observer field is not a SituationSnapshot field: {value}")
        return value


class AuthorizedObserver(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    observer_id: str = Field(min_length=1)
    observer_version: str = Field(min_length=1)
    source_kind: Literal["external_explicit_reference_observer_v1"]
    fields: tuple[AuthorizedObservedField, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def canonical_fields(self) -> "AuthorizedObserver":
        names = [item.field_name for item in self.fields]
        if len(names) != len(set(names)):
            raise ValueError("GW-027 observer contract contains duplicate fields")
        if names != sorted(names):
            raise ValueError("GW-027 observer fields must be in canonical order")
        return self

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json"))

    @property
    def field_map(self) -> dict[str, AuthorizedObservedField]:
        return {item.field_name: item for item in self.fields}


class SituationObservationPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[POLICY_SCHEMA] = Field(alias="schema")
    policy_id: Literal["gw027.reference_situation_observation_authority_v1"]
    authority: Literal["authorized_observation_provenance_freshness_only"]
    observation_source_semantics: Literal["authorized_runtime_observer_issuance_v1"]
    freshness_semantics: Literal["mission_cycle_max_age_v1"]
    authority_clock: Literal["mission_cycle_boundary_monotonic_v1"]
    field_authority_semantics: Literal["single_authorized_observer_per_field_v1"]
    source_integrity_semantics: Literal["bound_input_plus_issuance_ledger_replay_v1"]
    wall_clock_freshness_claimed: Literal[False]
    cryptographic_source_authentication_claimed: Literal[False]
    hardware_attestation_claimed: Literal[False]
    receipt_replay_required_before_gw026: Literal[True]
    profile_id_input_permitted: Literal[False]
    parent_gw026_policy_fingerprint: str
    parent_resolution_authority_context_fingerprint: str
    parent_gw026_mission_plan_fingerprint: str
    observation_plan_fingerprint: str
    authority_context_fingerprint: str
    mission_id: Literal["situation_profile_resolution.reference.v1"]
    required_fields: tuple[str, ...]
    observers: tuple[AuthorizedObserver, ...] = Field(min_length=1)
    may_select_profile: Literal[False]
    may_change_hard_feasibility_directly: Literal[False]
    may_change_safety: Literal[False]
    may_change_qualification_authority: Literal[False]
    may_claim_hardware_measurement: Literal[False]

    @field_validator(
        "parent_gw026_policy_fingerprint",
        "parent_resolution_authority_context_fingerprint",
        "parent_gw026_mission_plan_fingerprint",
        "observation_plan_fingerprint",
        "authority_context_fingerprint",
    )
    @classmethod
    def valid_sha(cls, value: str) -> str:
        return _valid_sha(value, label="GW-027 policy identity")

    @model_validator(mode="after")
    def canonical_authority(self) -> "SituationObservationPolicy":
        if tuple(self.required_fields) != tuple(sorted(SITUATION_FIELDS)):
            raise ValueError("GW-027 required fields must be the canonical complete SituationSnapshot field set")
        observer_ids = [item.observer_id for item in self.observers]
        if len(observer_ids) != len(set(observer_ids)):
            raise ValueError("GW-027 observer ids must be unique")
        if observer_ids != sorted(observer_ids):
            raise ValueError("GW-027 observers must be in canonical order")
        owners: dict[str, str] = {}
        for observer in self.observers:
            for field in observer.fields:
                if field.field_name in owners:
                    raise ValueError(
                        f"GW-027 field has more than one authorized observer: {field.field_name}"
                    )
                owners[field.field_name] = observer.observer_id
        if tuple(sorted(owners)) != tuple(sorted(SITUATION_FIELDS)):
            raise ValueError("GW-027 observer contracts must cover every SituationSnapshot field exactly once")
        return self

    @classmethod
    def from_yaml(cls, path: str | Path) -> "SituationObservationPolicy":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))

    @property
    def observer_map(self) -> dict[str, AuthorizedObserver]:
        return {item.observer_id: item for item in self.observers}


class ObservationAuthorityContext(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    parent_gw026_policy_fingerprint: str
    parent_resolution_authority_context_fingerprint: str
    parent_gw026_mission_plan_fingerprint: str
    observation_plan_fingerprint: str
    mission_id: Literal["situation_profile_resolution.reference.v1"]
    cycle_count: int = Field(ge=1)

    @field_validator(
        "parent_gw026_policy_fingerprint",
        "parent_resolution_authority_context_fingerprint",
        "parent_gw026_mission_plan_fingerprint",
        "observation_plan_fingerprint",
    )
    @classmethod
    def valid_sha(cls, value: str) -> str:
        return _valid_sha(value, label="GW-027 authority context identity")

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json"))


class ObserverInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    observer_id: str = Field(min_length=1)
    values: dict[str, object]

    @model_validator(mode="after")
    def canonical_values(self) -> "ObserverInput":
        keys = list(self.values)
        if keys != sorted(keys):
            raise ValueError("GW-027 observer input fields must be in canonical order")
        if not keys:
            raise ValueError("GW-027 observer input must contain fields")
        return self

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json"))


class ObservationCycleInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    cycle: int = Field(ge=1)
    observations: tuple[ObserverInput, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def canonical_observers(self) -> "ObservationCycleInput":
        ids = [item.observer_id for item in self.observations]
        if len(ids) != len(set(ids)):
            raise ValueError("GW-027 cycle contains duplicate observer inputs")
        if ids != sorted(ids):
            raise ValueError("GW-027 cycle observer inputs must be in canonical order")
        return self


class ObservationMissionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[MISSION_SCHEMA] = Field(alias="schema")
    mission_id: Literal["situation_profile_resolution.reference.v1"]
    cycles: tuple[ObservationCycleInput, ...] = Field(min_length=2)

    @model_validator(mode="after")
    def monotone(self) -> "ObservationMissionPlan":
        actual = [item.cycle for item in self.cycles]
        if actual != list(range(1, len(actual) + 1)):
            raise ValueError("GW-027 observation cycles must be contiguous and monotone from 1")
        return self

    @classmethod
    def from_yaml(cls, path: str | Path) -> "ObservationMissionPlan":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))

    @property
    def cycle_map(self) -> dict[int, ObservationCycleInput]:
        return {item.cycle: item for item in self.cycles}


class ObservationClaim(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True, strict=True)

    schema_id: Literal[CLAIM_SCHEMA] = Field(alias="schema")
    authority: Literal["authorized_observer_claim_only"]
    policy_fingerprint: str
    authority_context_fingerprint: str
    observer_id: str = Field(min_length=1)
    observer_version: str = Field(min_length=1)
    observer_contract_fingerprint: str
    mission_id: Literal["situation_profile_resolution.reference.v1"]
    observed_cycle: int = Field(ge=1)
    issued_at_cycle: int = Field(ge=1)
    source_input_fingerprint: str
    values: dict[str, Scalar]
    fingerprint: str

    @field_validator(
        "policy_fingerprint",
        "authority_context_fingerprint",
        "observer_contract_fingerprint",
        "source_input_fingerprint",
        "fingerprint",
    )
    @classmethod
    def valid_sha(cls, value: str) -> str:
        return _valid_sha(value, label="GW-027 observation claim identity")

    @model_validator(mode="after")
    def canonical(self) -> "ObservationClaim":
        if self.issued_at_cycle < self.observed_cycle:
            raise ValueError("GW-027 observation cannot be issued before it was observed")
        keys = list(self.values)
        if keys != sorted(keys):
            raise ValueError("GW-027 claim fields must be in canonical order")
        return self

    def replay_fingerprint(self) -> str:
        body = self.model_dump(mode="json", by_alias=True)
        claimed = body.pop("fingerprint")
        actual = canonical_sha256(body)
        if actual != claimed:
            raise RuntimeError("GW-027 observation claim fingerprint mismatch")
        return actual


class FieldProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    field_name: str
    observer_id: str
    observer_version: str
    observer_contract_fingerprint: str
    claim_fingerprint: str
    observed_cycle: int
    target_cycle: int
    age_cycles: int = Field(ge=0)
    max_age_cycles: int = Field(ge=0)

    @field_validator("observer_contract_fingerprint", "claim_fingerprint")
    @classmethod
    def valid_sha(cls, value: str) -> str:
        return _valid_sha(value, label="GW-027 field provenance identity")


class TrustedSituationSnapshotReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[SNAPSHOT_RECEIPT_SCHEMA] = Field(alias="schema")
    authority: Literal["validated_observation_snapshot_only"]
    policy_fingerprint: str
    authority_context_fingerprint: str
    mission_id: Literal["situation_profile_resolution.reference.v1"]
    target_cycle: int = Field(ge=1)
    authority_cycle: int = Field(ge=1)
    claims: tuple[ObservationClaim, ...]
    field_provenance: tuple[FieldProvenance, ...]
    snapshot: SituationSnapshot
    snapshot_fingerprint: str
    fingerprint: str

    @field_validator(
        "policy_fingerprint",
        "authority_context_fingerprint",
        "snapshot_fingerprint",
        "fingerprint",
    )
    @classmethod
    def valid_sha(cls, value: str) -> str:
        return _valid_sha(value, label="GW-027 trusted snapshot identity")

    @model_validator(mode="after")
    def canonical(self) -> "TrustedSituationSnapshotReceipt":
        claim_keys = [(item.observer_id, item.fingerprint) for item in self.claims]
        if len(claim_keys) != len(set(claim_keys)):
            raise ValueError("GW-027 trusted snapshot contains duplicate claims")
        if claim_keys != sorted(claim_keys):
            raise ValueError("GW-027 trusted snapshot claims must be canonical")
        fields = [item.field_name for item in self.field_provenance]
        if len(fields) != len(set(fields)):
            raise ValueError("GW-027 trusted snapshot contains duplicate field provenance")
        if fields != sorted(fields):
            raise ValueError("GW-027 field provenance must be canonical")
        if self.snapshot_fingerprint != self.snapshot.fingerprint:
            raise ValueError("GW-027 trusted snapshot fingerprint does not match snapshot payload")
        return self

    def replay_fingerprint(self) -> str:
        body = self.model_dump(mode="json", by_alias=True)
        claimed = body.pop("fingerprint")
        actual = canonical_sha256(body)
        if actual != claimed:
            raise RuntimeError("GW-027 trusted snapshot receipt fingerprint mismatch")
        return actual

    def validate_against(
        self,
        authority: "SituationObservationAuthority",
        *,
        expected_target_cycle: int | None = None,
    ) -> "TrustedSituationSnapshotReceipt":
        return authority.revalidate_snapshot_receipt(
            self, expected_target_cycle=expected_target_cycle
        )


class SituationObservationError(RuntimeError):
    pass


class SituationObservationAuthority:
    """Causal, cycle-bound observation authority for GW-027.

    v1 does not claim cryptographic device authenticity. It does ensure that claims
    used by this runtime were issued through the current authorized observer
    contracts from the bound observation plan, remain in the issuance ledger,
    are fresh for the target mission cycle, and reassemble to the exact snapshot
    handed to GW-026.
    """

    def __init__(
        self,
        *,
        policy: SituationObservationPolicy,
        context: ObservationAuthorityContext,
        plan: ObservationMissionPlan,
        parent: SituationProfileResolvedPhysicalResidencyRuntime,
    ) -> None:
        self.policy = policy
        self.context = context
        self.plan = plan
        self.parent = parent
        self.current_cycle = 0
        self._issued_claims: dict[str, dict] = {}
        self._expected_inputs: dict[tuple[int, str], ObserverInput] = {}
        for cycle in self.plan.cycles:
            for item in cycle.observations:
                self._expected_inputs[(cycle.cycle, item.observer_id)] = item
        self.validate_bindings()

    def validate_bindings(self) -> None:
        self.parent._validate_bindings()
        if self.policy.parent_gw026_policy_fingerprint != self.parent.policy.fingerprint:
            raise RuntimeError("GW-027 frozen GW-026 policy mismatch")
        if (
            self.policy.parent_resolution_authority_context_fingerprint
            != self.parent.resolution_authority_context.fingerprint
        ):
            raise RuntimeError("GW-027 GW-026 resolution authority context mismatch")
        if self.policy.parent_gw026_mission_plan_fingerprint != self.parent.plan.fingerprint:
            raise RuntimeError("GW-027 frozen GW-026 mission-plan mismatch")
        if self.policy.observation_plan_fingerprint != self.plan.fingerprint:
            raise RuntimeError("GW-027 observation plan identity mismatch")
        if self.policy.authority_context_fingerprint != self.context.fingerprint:
            raise RuntimeError("GW-027 observation authority context mismatch")
        if self.context.parent_gw026_policy_fingerprint != self.parent.policy.fingerprint:
            raise RuntimeError("GW-027 context parent policy mismatch")
        if (
            self.context.parent_resolution_authority_context_fingerprint
            != self.parent.resolution_authority_context.fingerprint
        ):
            raise RuntimeError("GW-027 context parent resolution authority mismatch")
        if self.context.parent_gw026_mission_plan_fingerprint != self.parent.plan.fingerprint:
            raise RuntimeError("GW-027 context parent mission plan mismatch")
        if self.context.observation_plan_fingerprint != self.plan.fingerprint:
            raise RuntimeError("GW-027 context observation plan mismatch")
        if self.context.mission_id != self.plan.mission_id or self.context.mission_id != self.policy.mission_id:
            raise RuntimeError("GW-027 mission identity mismatch")
        if self.context.cycle_count != len(self.plan.cycles):
            raise RuntimeError("GW-027 authority context cycle count mismatch")
        if tuple(self.policy.required_fields) != tuple(sorted(SITUATION_FIELDS)):
            raise RuntimeError("GW-027 required SituationSnapshot field set drift")

        expected_observers = set(self.policy.observer_map)
        for cycle in self.plan.cycles:
            actual = {item.observer_id for item in cycle.observations}
            if actual != expected_observers:
                raise RuntimeError(f"GW-027 cycle {cycle.cycle} observer coverage mismatch")
            for item in cycle.observations:
                contract = self.policy.observer_map[item.observer_id]
                expected_fields = tuple(field.field_name for field in contract.fields)
                if tuple(item.values) != expected_fields:
                    raise RuntimeError(
                        f"GW-027 cycle {cycle.cycle} observer field coverage mismatch: {item.observer_id}"
                    )
                for field_name, value in item.values.items():
                    _normalize_value(field_name, value)

    def advance_cycle(self, cycle: int) -> None:
        self.validate_bindings()
        if cycle != self.current_cycle + 1:
            raise SituationObservationError(
                f"GW-027 authority cycle must advance monotonically by one: {self.current_cycle} -> {cycle}"
            )
        self.current_cycle = cycle

    def issue_cycle_claims(self, cycle: int) -> tuple[ObservationClaim, ...]:
        if cycle != self.current_cycle:
            raise SituationObservationError("GW-027 claims may only be issued at the active authority cycle")
        self.validate_bindings()
        spec = self.plan.cycle_map.get(cycle)
        if spec is None:
            raise SituationObservationError(f"GW-027 observation cycle missing: {cycle}")
        claims = tuple(self._issue_claim(cycle, item) for item in spec.observations)
        return tuple(sorted(claims, key=lambda item: (item.observer_id, item.fingerprint)))

    def _issue_claim(self, cycle: int, item: ObserverInput) -> ObservationClaim:
        contract = self.policy.observer_map.get(item.observer_id)
        if contract is None:
            raise SituationObservationError(f"GW-027 observer is not authorized: {item.observer_id}")
        expected = self._expected_inputs.get((cycle, item.observer_id))
        if expected is None or expected.fingerprint != item.fingerprint:
            raise SituationObservationError("GW-027 observation input is not the bound source input")
        expected_fields = tuple(field.field_name for field in contract.fields)
        if tuple(item.values) != expected_fields:
            raise SituationObservationError("GW-027 observer claim field set differs from authorization")
        normalized = {key: _normalize_value(key, item.values[key]) for key in expected_fields}
        body = {
            "schema": CLAIM_SCHEMA,
            "authority": "authorized_observer_claim_only",
            "policy_fingerprint": self.policy.fingerprint,
            "authority_context_fingerprint": self.context.fingerprint,
            "observer_id": contract.observer_id,
            "observer_version": contract.observer_version,
            "observer_contract_fingerprint": contract.fingerprint,
            "mission_id": self.plan.mission_id,
            "observed_cycle": cycle,
            "issued_at_cycle": self.current_cycle,
            "source_input_fingerprint": item.fingerprint,
            "values": normalized,
        }
        claim = ObservationClaim.model_validate({**body, "fingerprint": canonical_sha256(body)})
        self._issued_claims[claim.fingerprint] = claim.model_dump(mode="json", by_alias=True)
        return claim

    def revalidate_claim(self, claim: ObservationClaim, *, target_cycle: int) -> ObservationClaim:
        self.validate_bindings()
        claim.replay_fingerprint()
        if target_cycle < claim.observed_cycle:
            raise SituationObservationError("GW-027 future observation cannot satisfy an earlier target cycle")
        if target_cycle > self.current_cycle:
            raise SituationObservationError("GW-027 target cycle has not occurred in the authority clock")
        if claim.policy_fingerprint != self.policy.fingerprint:
            raise SituationObservationError("GW-027 claim policy identity drift")
        if claim.authority_context_fingerprint != self.context.fingerprint:
            raise SituationObservationError("GW-027 claim authority context drift")
        if claim.mission_id != self.plan.mission_id:
            raise SituationObservationError("GW-027 claim mission identity drift")
        contract = self.policy.observer_map.get(claim.observer_id)
        if contract is None:
            raise SituationObservationError("GW-027 claim observer is no longer authorized")
        if claim.observer_version != contract.observer_version or claim.observer_contract_fingerprint != contract.fingerprint:
            raise SituationObservationError("GW-027 claim observer identity drift")
        expected = self._expected_inputs.get((claim.observed_cycle, claim.observer_id))
        if expected is None or expected.fingerprint != claim.source_input_fingerprint:
            raise SituationObservationError("GW-027 claim source input is not bound to this authority")
        ledger = self._issued_claims.get(claim.fingerprint)
        actual = claim.model_dump(mode="json", by_alias=True)
        if ledger is None or ledger != actual:
            raise SituationObservationError("GW-027 claim is not an exact issued observation receipt")
        if tuple(claim.values) != tuple(field.field_name for field in contract.fields):
            raise SituationObservationError("GW-027 claim field set drift")
        for field in contract.fields:
            expected_value = _normalize_value(field.field_name, expected.values[field.field_name])
            if claim.values[field.field_name] != expected_value:
                raise SituationObservationError("GW-027 claim value drift from bound observation input")
            age = target_cycle - claim.observed_cycle
            if age > field.max_age_cycles:
                raise SituationObservationError(
                    f"GW-027 stale observation: {field.field_name} age={age} max={field.max_age_cycles}"
                )
        return claim

    def assemble_snapshot(
        self, *, target_cycle: int, claims: tuple[ObservationClaim, ...]
    ) -> TrustedSituationSnapshotReceipt:
        if target_cycle > self.current_cycle:
            raise SituationObservationError("GW-027 cannot assemble a future SituationSnapshot")
        claim_keys = [(item.observer_id, item.fingerprint) for item in claims]
        if claim_keys != sorted(claim_keys) or len(claim_keys) != len(set(claim_keys)):
            raise SituationObservationError("GW-027 snapshot claims must be unique and canonical")
        values: dict[str, float | bool | str] = {}
        provenance: list[FieldProvenance] = []
        for claim in claims:
            self.revalidate_claim(claim, target_cycle=target_cycle)
            contract = self.policy.observer_map[claim.observer_id]
            for field in contract.fields:
                if field.field_name in values:
                    raise SituationObservationError(
                        f"GW-027 duplicate field observation: {field.field_name}"
                    )
                age = target_cycle - claim.observed_cycle
                values[field.field_name] = claim.values[field.field_name]
                provenance.append(
                    FieldProvenance(
                        field_name=field.field_name,
                        observer_id=claim.observer_id,
                        observer_version=claim.observer_version,
                        observer_contract_fingerprint=claim.observer_contract_fingerprint,
                        claim_fingerprint=claim.fingerprint,
                        observed_cycle=claim.observed_cycle,
                        target_cycle=target_cycle,
                        age_cycles=age,
                        max_age_cycles=field.max_age_cycles,
                    )
                )
        if tuple(sorted(values)) != tuple(sorted(SITUATION_FIELDS)):
            missing = sorted(set(SITUATION_FIELDS) - set(values))
            extra = sorted(set(values) - set(SITUATION_FIELDS))
            raise SituationObservationError(f"GW-027 incomplete snapshot fields missing={missing} extra={extra}")
        snapshot = SituationSnapshot.model_validate(values)
        provenance.sort(key=lambda item: item.field_name)
        body = {
            "schema": SNAPSHOT_RECEIPT_SCHEMA,
            "authority": "validated_observation_snapshot_only",
            "policy_fingerprint": self.policy.fingerprint,
            "authority_context_fingerprint": self.context.fingerprint,
            "mission_id": self.plan.mission_id,
            "target_cycle": target_cycle,
            "authority_cycle": target_cycle,
            "claims": [item.model_dump(mode="json", by_alias=True) for item in claims],
            "field_provenance": [item.model_dump(mode="json") for item in provenance],
            "snapshot": snapshot.model_dump(mode="json"),
            "snapshot_fingerprint": snapshot.fingerprint,
        }
        return TrustedSituationSnapshotReceipt.model_validate(
            {**body, "fingerprint": canonical_sha256(body)}
        )

    def revalidate_snapshot_receipt(
        self,
        receipt: TrustedSituationSnapshotReceipt,
        *,
        expected_target_cycle: int | None = None,
    ) -> TrustedSituationSnapshotReceipt:
        self.validate_bindings()
        receipt.replay_fingerprint()
        if receipt.policy_fingerprint != self.policy.fingerprint:
            raise SituationObservationError("GW-027 trusted snapshot policy drift")
        if receipt.authority_context_fingerprint != self.context.fingerprint:
            raise SituationObservationError("GW-027 trusted snapshot authority context drift")
        if receipt.mission_id != self.plan.mission_id:
            raise SituationObservationError("GW-027 trusted snapshot mission drift")
        if receipt.authority_cycle != receipt.target_cycle:
            raise SituationObservationError("GW-027 reference snapshot must be issued at its target cycle")
        if expected_target_cycle is not None and receipt.target_cycle != expected_target_cycle:
            raise SituationObservationError(
                "GW-027 trusted snapshot target cycle does not match the current use boundary"
            )
        rebuilt = self.assemble_snapshot(target_cycle=receipt.target_cycle, claims=receipt.claims)
        if rebuilt.fingerprint != receipt.fingerprint:
            raise SituationObservationError(
                "GW-027 trusted snapshot does not replay from authoritative observation claims"
            )
        return receipt


@dataclass(frozen=True, slots=True)
class ObservationBoundaryEvent:
    cycle: int
    boundary: str
    trusted_snapshot_receipt_fingerprint: str
    snapshot_fingerprint: str
    authority_revalidation_performed: bool

    def to_dict(self) -> dict:
        return {
            "cycle": self.cycle,
            "boundary": self.boundary,
            "trusted_snapshot_receipt_fingerprint": self.trusted_snapshot_receipt_fingerprint,
            "snapshot_fingerprint": self.snapshot_fingerprint,
            "authority_revalidation_performed": self.authority_revalidation_performed,
        }


class ObservationAuthorizedPhysicalResidencyRuntime:
    """GW-027: authorized observations -> trusted SituationSnapshot -> frozen GW-026 runtime."""

    def __init__(self, project_root: str | Path) -> None:
        self.root = Path(project_root).resolve()
        self.parent = SituationProfileResolvedPhysicalResidencyRuntime(self.root)
        self.observation_plan = ObservationMissionPlan.from_yaml(
            self.root / "config" / "situation_observation" / "reference_observations.yaml"
        )
        self.context = ObservationAuthorityContext(
            parent_gw026_policy_fingerprint=self.parent.policy.fingerprint,
            parent_resolution_authority_context_fingerprint=self.parent.resolution_authority_context.fingerprint,
            parent_gw026_mission_plan_fingerprint=self.parent.plan.fingerprint,
            observation_plan_fingerprint=self.observation_plan.fingerprint,
            mission_id=self.parent.plan.mission_id,
            cycle_count=len(self.parent.plan.cycles),
        )
        self.policy = SituationObservationPolicy.from_yaml(
            self.root / "config" / "situation_observation" / "policy.yaml"
        )
        self.authority = SituationObservationAuthority(
            policy=self.policy,
            context=self.context,
            plan=self.observation_plan,
            parent=self.parent,
        )
        self._receipts: dict[int, TrustedSituationSnapshotReceipt] = {}
        self._boundary_events: list[ObservationBoundaryEvent] = []
        self._validate_bindings()

    def _validate_bindings(self) -> None:
        self.parent._validate_bindings()
        self.authority.validate_bindings()
        if len(self.observation_plan.cycles) != len(self.parent.plan.cycles):
            raise RuntimeError("GW-027 observation plan cycle count differs from frozen GW-026 mission")
        for parent_cycle, observation_cycle in zip(self.parent.plan.cycles, self.observation_plan.cycles, strict=True):
            if parent_cycle.cycle != observation_cycle.cycle:
                raise RuntimeError("GW-027 observation cycle does not align with frozen GW-026 mission cycle")

    def _snapshot_provider(self, cycle: int) -> SituationSnapshot:
        self._validate_bindings()
        self.authority.advance_cycle(cycle)
        claims = self.authority.issue_cycle_claims(cycle)
        receipt = self.authority.assemble_snapshot(target_cycle=cycle, claims=claims)
        # Prove that the new observer layer reconstructs the exact reference world used by GW-026,
        # without giving the parent snapshot any authority in GW-027.
        expected = self.parent.plan.cycles[cycle - 1].situation_snapshot
        if receipt.snapshot != expected:
            raise RuntimeError("GW-027 observed reference world drifts from frozen GW-026 mission semantics")
        self._receipts[cycle] = receipt
        return receipt.snapshot

    def _observation_guard(self, cycle: int, snapshot: SituationSnapshot, boundary: str) -> None:
        self._validate_bindings()
        receipt = self._receipts.get(cycle)
        if receipt is None:
            raise RuntimeError("GW-027 missing trusted observation receipt before GW-026 use")
        self.authority.revalidate_snapshot_receipt(
            receipt, expected_target_cycle=cycle
        )
        if snapshot.fingerprint != receipt.snapshot_fingerprint or snapshot != receipt.snapshot:
            raise RuntimeError("GW-027 snapshot drift before GW-026 authority handoff")
        self._boundary_events.append(
            ObservationBoundaryEvent(
                cycle=cycle,
                boundary=boundary,
                trusted_snapshot_receipt_fingerprint=receipt.fingerprint,
                snapshot_fingerprint=receipt.snapshot_fingerprint,
                authority_revalidation_performed=True,
            )
        )

    def run(self, *, observe_processes: bool = True) -> dict:
        self._receipts = {}
        self._boundary_events = []
        parent_result = self.parent.run(
            observe_processes=observe_processes,
            snapshot_provider=self._snapshot_provider,
            observation_guard=self._observation_guard,
        )
        receipts = [self._receipts[cycle].model_dump(mode="json", by_alias=True) for cycle in sorted(self._receipts)]
        result = {
            "schema": REFERENCE_SCHEMA,
            "authority": "authorized_observation_then_gw026_profile_resolution_then_gw025_physical_residency",
            "observation_policy_fingerprint": self.policy.fingerprint,
            "observation_authority_context_fingerprint": self.context.fingerprint,
            "observation_plan_fingerprint": self.observation_plan.fingerprint,
            "parent_gw026_policy_fingerprint": self.parent.policy.fingerprint,
            "parent_resolution_authority_context_fingerprint": self.parent.resolution_authority_context.fingerprint,
            "parent_gw026_mission_plan_fingerprint": self.parent.plan.fingerprint,
            "trusted_snapshot_receipts": receipts,
            "observation_boundary_events": [item.to_dict() for item in self._boundary_events],
            "gw026_runtime": parent_result,
            "boundaries": {
                "observation_authority": self.policy.authority,
                "observation_source_semantics": self.policy.observation_source_semantics,
                "freshness_semantics": self.policy.freshness_semantics,
                "authority_clock": self.policy.authority_clock,
                "field_authority_semantics": self.policy.field_authority_semantics,
                "source_integrity_semantics": self.policy.source_integrity_semantics,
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
        result["structural_fingerprint"] = canonical_sha256(structural_projection(result))
        result["reference_fingerprint"] = canonical_sha256(result)
        return result


def structural_projection(result: dict) -> dict:
    parent = result["gw026_runtime"]
    return {
        "schema": STRUCTURAL_SCHEMA,
        "observation_policy_fingerprint": result["observation_policy_fingerprint"],
        "observation_authority_context_fingerprint": result["observation_authority_context_fingerprint"],
        "observation_plan_fingerprint": result["observation_plan_fingerprint"],
        "parent_gw026_policy_fingerprint": result["parent_gw026_policy_fingerprint"],
        "parent_resolution_authority_context_fingerprint": result[
            "parent_resolution_authority_context_fingerprint"
        ],
        "parent_gw026_mission_plan_fingerprint": result["parent_gw026_mission_plan_fingerprint"],
        "trusted_snapshot_receipt_fingerprints": [
            item["fingerprint"] for item in result["trusted_snapshot_receipts"]
        ],
        "field_provenance": [
            [
                {
                    "field_name": field["field_name"],
                    "observer_id": field["observer_id"],
                    "observer_version": field["observer_version"],
                    "observer_contract_fingerprint": field["observer_contract_fingerprint"],
                    "observed_cycle": field["observed_cycle"],
                    "target_cycle": field["target_cycle"],
                    "age_cycles": field["age_cycles"],
                    "max_age_cycles": field["max_age_cycles"],
                }
                for field in receipt["field_provenance"]
            ]
            for receipt in result["trusted_snapshot_receipts"]
        ],
        "boundary_sequence": [
            (item["cycle"], item["boundary"], item["trusted_snapshot_receipt_fingerprint"])
            for item in result["observation_boundary_events"]
        ],
        "gw026_structural_fingerprint": parent["structural_fingerprint"],
        "gw026_profile_sequence": [item["selected_profile_id"] for item in parent["profile_resolution_decisions"]],
        "gw026_selection_sequence": [item["selected_capability"] for item in parent["cycles"]],
        "gw026_physical_evictions": [
            (item["cycle"], tuple(item["physical_evictions"]))
            for item in parent["cycles"]
            if item["physical_evictions"]
        ],
        "final_canonical_state": parent["final_canonical_state"],
        "boundaries": result["boundaries"],
    }
