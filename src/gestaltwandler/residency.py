from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
import yaml

from .compact_dna import CompactCapabilityRegistry
from .edge import EdgeBudgetCatalog, EdgeHardwareProfile
from .experience import canonical_sha256
from .goal_model import GoalModel
from .resource_planning import (
    PlanningApplicationContext,
    ResourceAwareMissionResolver,
    ResourcePlanningDecision,
    TransformerIdentityCatalog,
)

POLICY_SCHEMA = "gestaltwandler.gw022_residency_policy.v1"
FORECAST_SCHEMA = "gestaltwandler.gw022_reuse_forecast.v1"
DECISION_SCHEMA = "gestaltwandler.gw022_residency_planning_decision.v1"
RECLAMATION_SCHEMA = "gestaltwandler.gw022_reclamation_receipt.v1"
STATE_SCHEMA = "gestaltwandler.gw022_residency_state.v1"
REFERENCE_SCHEMA = "gestaltwandler.gw022_materialization_lifecycle_reference.v1"


class ResidencyPolicyContract(BaseModel):
    """Ranking-only lifecycle policy layered on the frozen GW-021 bridge.

    The policy may amortize the already-frozen materialization ranking signal across
    an explicitly forecast reuse horizon. It does not reinterpret the underlying
    Windows evidence, does not change hard feasibility, and has no authority to
    claim physical Python module unloading or reclaimed bytes.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[POLICY_SCHEMA] = Field(alias="schema")
    authority: Literal["ranking_only"]
    policy_id: Literal["gw022.reference_residency_policy_v1"]
    parent_planning_contract_fingerprint: str
    parent_application_scope_fingerprint: str
    amortization: Literal["materialization_over_current_plus_expected_reuse_v1"]
    warm_horizon_cycles: int = Field(ge=1)
    max_forecast_horizon_cycles: int = Field(ge=1)
    minimum_idle_cycles_before_reclamation: int = Field(ge=1)
    forecast_coverage: Literal["all_hard_feasible_candidates"]
    forecast_semantics: Literal["mutually_exclusive_analysis_slot_expected_uses_v1"]
    accepted_forecast_source: Literal["external_explicit_v1"]
    reclamation_order: Literal["oldest_last_use_then_capability_id_v1"]
    physical_unload_supported: Literal[False]
    may_claim_memory_reclaimed: Literal[False]
    may_change_hard_feasibility: Literal[False]
    may_change_safety: Literal[False]
    may_change_qualification_authority: Literal[False]
    may_mutate_compact_registry_materialization_state: Literal[False]

    @field_validator("parent_planning_contract_fingerprint", "parent_application_scope_fingerprint")
    @classmethod
    def sha256_hex(cls, value: str) -> str:
        value = value.lower()
        if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
            raise ValueError("GW-022 parent identities must be SHA-256 hex")
        return value

    @model_validator(mode="after")
    def coherent_windows(self) -> "ResidencyPolicyContract":
        if self.minimum_idle_cycles_before_reclamation < self.warm_horizon_cycles:
            raise ValueError("GW-022 reclamation idle window may not be shorter than warm horizon")
        return self

    @classmethod
    def from_yaml(cls, path: str | Path) -> "ResidencyPolicyContract":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))


class ReuseForecast(BaseModel):
    """Replayable ranking forecast; never a hard resource claim."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[FORECAST_SCHEMA] = Field(alias="schema")
    authority: Literal["ranking_hint"]
    forecast_source: Literal["external_explicit_v1"]
    cycle: int = Field(ge=1)
    horizon_cycles: int = Field(ge=1)
    profile_id: str = Field(min_length=1)
    registry_sha256: str
    goal_sha256: str
    application_context_fingerprint: str
    expected_additional_uses: dict[str, int]

    @field_validator("registry_sha256", "goal_sha256", "application_context_fingerprint")
    @classmethod
    def sha256_hex(cls, value: str) -> str:
        value = value.lower()
        if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
            raise ValueError("GW-022 forecast identities must be SHA-256 hex")
        return value

    @field_validator("expected_additional_uses")
    @classmethod
    def non_negative_uses(cls, value: dict[str, int]) -> dict[str, int]:
        if not value:
            raise ValueError("GW-022 forecast must contain capability reuse entries")
        for capability_id, uses in value.items():
            if not capability_id or not isinstance(uses, int) or uses < 0:
                raise ValueError("GW-022 expected additional uses must be non-negative integers")
        return dict(sorted(value.items()))

    @model_validator(mode="after")
    def bounded_reuse(self) -> "ReuseForecast":
        if any(uses > self.horizon_cycles for uses in self.expected_additional_uses.values()):
            raise ValueError("GW-022 expected additional uses may not exceed forecast horizon")
        if sum(self.expected_additional_uses.values()) > self.horizon_cycles:
            raise ValueError("GW-022 mutually exclusive expected uses may not exceed total forecast horizon")
        return self

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))


@dataclass(frozen=True, slots=True)
class LifecycleCandidateEvaluation:
    capability_id: str
    hard_feasible: bool
    parent_score: float | None
    expected_additional_uses: int | None
    amortization_denominator: int | None
    original_materialization_penalty: float
    amortized_materialization_penalty: float
    lifecycle_adjustment: float
    lifecycle_score: float | None
    physically_materialized: bool


@dataclass(frozen=True, slots=True)
class ResidencyPlanningDecision:
    parent_decision: dict
    forecast: dict
    policy_fingerprint: str
    residency_state_fingerprint: str
    evaluations: tuple[LifecycleCandidateEvaluation, ...]
    selected_capability: str | None
    hard_feasibility_changed: bool
    fingerprint: str

    def to_dict(self) -> dict:
        return {
            "schema": DECISION_SCHEMA,
            "authority": "ranking_only",
            "parent_decision": self.parent_decision,
            "forecast": self.forecast,
            "policy_fingerprint": self.policy_fingerprint,
            "residency_state_fingerprint": self.residency_state_fingerprint,
            "evaluations": [asdict(item) for item in self.evaluations],
            "selected_capability": self.selected_capability,
            "hard_feasibility_changed": self.hard_feasibility_changed,
            "fingerprint": self.fingerprint,
        }


@dataclass(slots=True)
class _ResidencyEntry:
    capability_id: str
    first_resident_cycle: int
    last_used_cycle: int
    use_count: int
    logical_resident: bool = True
    logical_reclaimed_cycle: int | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class ReclamationReceipt:
    capability_id: str
    cycle: int
    last_used_cycle: int
    idle_cycles: int
    expected_additional_uses: int
    policy_fingerprint: str
    forecast_fingerprint: str
    parent_decision_fingerprint: str
    registry_sha256: str
    residency_state_before_fingerprint: str
    residency_state_after_fingerprint: str
    logical_reclamation_performed: bool
    physical_unload_performed: bool
    memory_reclaimed_bytes: int | None
    physically_materialized_after: bool
    reason: str
    fingerprint: str

    def to_dict(self) -> dict:
        return {
            "schema": RECLAMATION_SCHEMA,
            **asdict(self),
        }


def _assert_parent_decision_integrity(parent: ResourcePlanningDecision) -> None:
    payload = parent.to_dict()
    claimed = payload.pop("fingerprint")
    if canonical_sha256(payload) != claimed:
        raise RuntimeError("GW-022 parent planning decision integrity mismatch")


def _validate_forecast_against_parent(
    *,
    policy: ResidencyPolicyContract,
    parent: ResourcePlanningDecision,
    forecast: ReuseForecast,
    registry: CompactCapabilityRegistry | None = None,
) -> set[str]:
    # Pydantic frozen models can still contain mutable mappings and model_copy(update=...)
    # does not re-run validation. Re-validate at every use boundary.
    policy = ResidencyPolicyContract.model_validate(policy.model_dump(mode="json", by_alias=True))
    forecast = ReuseForecast.model_validate(forecast.model_dump(mode="json", by_alias=True))
    _assert_parent_decision_integrity(parent)
    if parent.contract_fingerprint != policy.parent_planning_contract_fingerprint:
        raise RuntimeError("GW-022 parent decision planning contract mismatch")
    if parent.application_scope_fingerprint != policy.parent_application_scope_fingerprint:
        raise RuntimeError("GW-022 parent decision application scope mismatch")
    if forecast.forecast_source != policy.accepted_forecast_source:
        raise RuntimeError("GW-022 forecast source outside frozen policy")
    if forecast.profile_id != parent.profile_id:
        raise RuntimeError("GW-022 forecast profile mismatch")
    if forecast.registry_sha256 != parent.registry_sha256:
        raise RuntimeError("GW-022 forecast registry mismatch")
    if forecast.goal_sha256 != parent.goal_sha256:
        raise RuntimeError("GW-022 forecast goal mismatch")
    if forecast.application_context_fingerprint != parent.application_context_fingerprint:
        raise RuntimeError("GW-022 forecast application context mismatch")
    if forecast.horizon_cycles > policy.max_forecast_horizon_cycles:
        raise RuntimeError("GW-022 forecast horizon exceeds frozen policy maximum")
    if registry is not None and parent.registry_sha256 != registry.source_registry_sha256:
        raise RuntimeError("GW-022 reclamation registry differs from parent decision")
    feasible = {item.base.capability_id for item in parent.evaluations if item.base.feasible}
    if set(forecast.expected_additional_uses) != feasible:
        raise RuntimeError("GW-022 forecast must cover exactly all hard-feasible candidates")
    return feasible


class ResidencyState:
    """Logical retention state separate from Compact Registry physical imports."""

    def __init__(self) -> None:
        self._entries: dict[str, _ResidencyEntry] = {}
        self._last_cycle_seen: int = 0

    @property
    def logical_resident_ids(self) -> tuple[str, ...]:
        return tuple(sorted(cid for cid, entry in self._entries.items() if entry.logical_resident))

    @property
    def last_cycle_seen(self) -> int:
        return self._last_cycle_seen

    def snapshot(self, registry: CompactCapabilityRegistry) -> dict:
        payload = {
            "schema": STATE_SCHEMA,
            "entries": [self._entries[cid].to_dict() for cid in sorted(self._entries)],
            "logical_resident_ids": list(self.logical_resident_ids),
            "last_cycle_seen": self._last_cycle_seen,
            "physically_materialized_ids": list(registry.materialized_ids),
            "physical_unload_supported": False,
        }
        payload["fingerprint"] = canonical_sha256(payload)
        return payload

    def observe_use(self, *, registry: CompactCapabilityRegistry, capability_id: str, cycle: int) -> None:
        if cycle < 1:
            raise RuntimeError("GW-022 residency cycle must be positive")
        if cycle < self._last_cycle_seen:
            raise RuntimeError("GW-022 residency time may not move backwards")
        if capability_id not in registry.materialized_ids:
            raise RuntimeError("GW-022 cannot mark a capability resident before real materialization")
        self._last_cycle_seen = cycle
        entry = self._entries.get(capability_id)
        if entry is None:
            self._entries[capability_id] = _ResidencyEntry(
                capability_id=capability_id,
                first_resident_cycle=cycle,
                last_used_cycle=cycle,
                use_count=1,
            )
            return
        entry.last_used_cycle = cycle
        entry.use_count += 1
        entry.logical_resident = True
        entry.logical_reclaimed_cycle = None

    def evaluate_reclamation(
        self,
        *,
        registry: CompactCapabilityRegistry,
        policy: ResidencyPolicyContract,
        parent_decision: ResourcePlanningDecision,
        forecast: ReuseForecast,
        protected_ids: tuple[str, ...] = (),
    ) -> tuple[ReclamationReceipt, ...]:
        _validate_forecast_against_parent(
            policy=policy, parent=parent_decision, forecast=forecast, registry=registry
        )
        if forecast.cycle < self._last_cycle_seen:
            raise RuntimeError("GW-022 reclamation time may not move backwards")
        protected = set(protected_ids)
        candidates: list[_ResidencyEntry] = []
        for entry in self._entries.values():
            if not entry.logical_resident or entry.capability_id in protected:
                continue
            expected = forecast.expected_additional_uses.get(entry.capability_id)
            if expected is None or expected != 0:
                continue
            idle = forecast.cycle - entry.last_used_cycle
            if idle < policy.warm_horizon_cycles:
                continue
            if idle < policy.minimum_idle_cycles_before_reclamation:
                continue
            candidates.append(entry)
        candidates.sort(key=lambda item: (item.last_used_cycle, item.capability_id))

        receipts: list[ReclamationReceipt] = []
        clock_advanced = False
        for entry in candidates:
            before = self.snapshot(registry)["fingerprint"]
            if not clock_advanced:
                self._last_cycle_seen = forecast.cycle
                clock_advanced = True
            entry.logical_resident = False
            entry.logical_reclaimed_cycle = forecast.cycle
            after = self.snapshot(registry)["fingerprint"]
            body = {
                "capability_id": entry.capability_id,
                "cycle": forecast.cycle,
                "last_used_cycle": entry.last_used_cycle,
                "idle_cycles": forecast.cycle - entry.last_used_cycle,
                "expected_additional_uses": 0,
                "policy_fingerprint": policy.fingerprint,
                "forecast_fingerprint": forecast.fingerprint,
                "parent_decision_fingerprint": parent_decision.fingerprint,
                "registry_sha256": registry.source_registry_sha256,
                "residency_state_before_fingerprint": before,
                "residency_state_after_fingerprint": after,
                "logical_reclamation_performed": True,
                "physical_unload_performed": False,
                "memory_reclaimed_bytes": None,
                "physically_materialized_after": entry.capability_id in registry.materialized_ids,
                "reason": "logical_reclamation_only_physical_python_unload_not_supported",
            }
            receipts.append(ReclamationReceipt(**body, fingerprint=canonical_sha256({"schema": RECLAMATION_SCHEMA, **body})))
        if not clock_advanced:
            self._last_cycle_seen = forecast.cycle
        return tuple(receipts)


class LifecycleAwareMissionResolver:
    """GW-022 wrapper that amortizes only the GW-021 materialization ranking signal."""

    def __init__(
        self,
        parent: ResourceAwareMissionResolver,
        policy: ResidencyPolicyContract,
        residency: ResidencyState,
    ) -> None:
        self.parent = parent
        self.policy = ResidencyPolicyContract.model_validate(policy.model_dump(mode="json", by_alias=True))
        self.residency = residency
        policy = self.policy
        if policy.parent_planning_contract_fingerprint != parent.contract.fingerprint:
            raise ValueError("GW-022 parent planning contract fingerprint mismatch")
        if policy.parent_application_scope_fingerprint != parent.contract.application.fingerprint:
            raise ValueError("GW-022 parent application scope fingerprint mismatch")
        materialization_rules = [
            rule for rule in parent.contract.capability_rules
            if rule.source_metric == "materialization_incremental_peak_rss_bytes"
        ]
        if len(materialization_rules) != 1:
            raise ValueError("GW-022 requires exactly one frozen GW-021 materialization rule")
        self._materialization_rule = materialization_rules[0]

    def _validate_forecast(self, parent: ResourcePlanningDecision, forecast: ReuseForecast) -> set[str]:
        return _validate_forecast_against_parent(policy=self.policy, parent=parent, forecast=forecast)

    def resolve(
        self,
        *,
        registry: CompactCapabilityRegistry,
        catalog: EdgeBudgetCatalog,
        profile: EdgeHardwareProfile,
        goal: GoalModel,
        application_context: PlanningApplicationContext,
        forecast: ReuseForecast,
        current_analysis: str | None = None,
        transformer_catalog: TransformerIdentityCatalog | None = None,
    ) -> ResidencyPlanningDecision:
        parent = self.parent.resolve(
            registry=registry,
            catalog=catalog,
            profile=profile,
            goal=goal,
            application_context=application_context,
            current_analysis=current_analysis,
            transformer_catalog=transformer_catalog,
        )
        feasible = self._validate_forecast(parent, forecast)
        if forecast.cycle < self.residency.last_cycle_seen:
            raise RuntimeError("GW-022 planning forecast time may not move backwards")
        materialization_target = self._materialization_rule.target_dimension
        weight = float(self._materialization_rule.weight)
        evaluations: list[LifecycleCandidateEvaluation] = []
        materialized = set(registry.materialized_ids)
        for item in parent.evaluations:
            cid = item.base.capability_id
            if cid not in feasible or item.calibrated_score is None:
                evaluations.append(LifecycleCandidateEvaluation(
                    capability_id=cid,
                    hard_feasible=item.base.feasible,
                    parent_score=item.calibrated_score,
                    expected_additional_uses=None,
                    amortization_denominator=None,
                    original_materialization_penalty=0.0,
                    amortized_materialization_penalty=0.0,
                    lifecycle_adjustment=0.0,
                    lifecycle_score=None,
                    physically_materialized=cid in materialized,
                ))
                continue
            additional = forecast.expected_additional_uses[cid]
            denominator = 1 + additional
            normalized_mat = float(item.capability_signal.normalized.get(materialization_target, 0.0))
            original = round(weight * normalized_mat, 9)
            if cid in materialized:
                amortized = 0.0
            else:
                amortized = round(original / denominator, 9)
            adjustment = round(original - amortized, 9)
            score = round(float(item.calibrated_score) + adjustment, 9)
            evaluations.append(LifecycleCandidateEvaluation(
                capability_id=cid,
                hard_feasible=True,
                parent_score=item.calibrated_score,
                expected_additional_uses=additional,
                amortization_denominator=denominator,
                original_materialization_penalty=original,
                amortized_materialization_penalty=amortized,
                lifecycle_adjustment=adjustment,
                lifecycle_score=score,
                physically_materialized=cid in materialized,
            ))

        ranked = [item for item in evaluations if item.hard_feasible and item.lifecycle_score is not None]
        winner = None if not ranked else sorted(ranked, key=lambda item: (-float(item.lifecycle_score), item.capability_id))[0]
        selected = None if winner is None else winner.capability_id
        parent_dict = parent.to_dict()
        forecast_dict = forecast.model_dump(mode="json", by_alias=True)
        state = self.residency.snapshot(registry)
        payload = {
            "schema": DECISION_SCHEMA,
            "authority": "ranking_only",
            "parent_decision": parent_dict,
            "forecast": forecast_dict,
            "policy_fingerprint": self.policy.fingerprint,
            "residency_state_fingerprint": state["fingerprint"],
            "evaluations": [asdict(item) for item in evaluations],
            "selected_capability": selected,
            "hard_feasibility_changed": False,
        }
        return ResidencyPlanningDecision(
            parent_decision=parent_dict,
            forecast=forecast_dict,
            policy_fingerprint=self.policy.fingerprint,
            residency_state_fingerprint=state["fingerprint"],
            evaluations=tuple(evaluations),
            selected_capability=selected,
            hard_feasibility_changed=False,
            fingerprint=canonical_sha256(payload),
        )
