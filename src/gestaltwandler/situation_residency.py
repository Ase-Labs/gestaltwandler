from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
import yaml

from .edge import EdgeBudgetCatalog, EdgeHardwareProfile
from .experience import canonical_sha256, goal_sha256
from .goal_model import GoalModel
from .mission import MissionReference
from .physical_eviction import PhysicalEvictionPolicy, ProcessIsolatedCompactRegistry, observe_process_working_set_bytes
from .physical_residency_mission import (
    CanonicalMissionStateRecord,
    PhysicalResidencyMissionPolicy,
    PhysicalResidencyMissionRuntime,
)
from .resource_planning import IsolationPlanningEvidence, PlanningApplicationContext, ResourceAwareMissionResolver
from .residency import LifecycleAwareMissionResolver, ResidencyPolicyContract, ResidencyState, ReuseForecast
from .state_migration import StateMigrationManager

POLICY_SCHEMA = "gestaltwandler.gw025_situation_physical_residency_policy.v2"
MISSION_SCHEMA = "gestaltwandler.gw025_situation_physical_residency_mission.v1"
REFERENCE_SCHEMA = "gestaltwandler.gw025_situation_physical_residency_reference.v1"
STRUCTURAL_SCHEMA = "gestaltwandler.gw025_situation_physical_residency_structure.v1"


class AuthorizedProfileBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    profile_id: str = Field(min_length=1)
    profile_sha256: str

    @field_validator("profile_sha256")
    @classmethod
    def valid_sha(cls, value: str) -> str:
        value = value.lower()
        if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
            raise ValueError("GW-025 profile identity must be SHA-256 hex")
        return value


class SituationPhysicalResidencyPolicy(BaseModel):
    """Exact-scope authorization for multi-profile physical residency.

    The policy does not relax GW-021/GW-022 authority. It only says which exact
    already-defined deployment profiles may reuse the frozen ranking-only evidence
    and lifecycle semantics in one mission. Each profile is bound by its complete
    canonical profile hash, not by a caller-controlled profile id alone.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[POLICY_SCHEMA] = Field(alias="schema")
    policy_id: Literal["gw025.reference_situation_physical_residency_policy_v1"]
    authority: Literal["multi_profile_ranking_and_execution_body_lifecycle_orchestration"]
    scope_extension_semantics: Literal["explicit_exact_profile_binding_v1"]
    parent_gw024_policy_fingerprint: str
    expanded_planning_contract_fingerprint: str
    expanded_application_scope_fingerprint: str
    expanded_residency_policy_fingerprint: str
    expanded_physical_eviction_policy_fingerprint: str
    registry_sha256: str
    goal_sha256: str
    budget_catalog_fingerprint: str
    application_context_fingerprint: str
    authorized_profiles: tuple[AuthorizedProfileBinding, ...] = Field(min_length=2)
    canonical_state_type: Literal["edge.mission.analysis_state.v1"]
    profile_change_requires_re_resolve: Literal[True]
    current_profile_must_match_exact_binding: Literal[True]
    forecast_remains_ranking_hint: Literal[True]
    physical_eviction_definition: Literal["worker_process_terminated_and_absent_v1"]
    max_analysis_executions_per_cycle: Literal[1]
    situation_profile_may_change_hard_feasible_cohort: Literal[True]
    planning_bridge_may_change_hard_feasibility: Literal[False]
    may_change_safety: Literal[False]
    may_change_qualification_authority: Literal[False]
    may_claim_memory_reclaimed_bytes: Literal[False]
    physical_memory_reclamation_verified: Literal[False]

    @field_validator(
        "parent_gw024_policy_fingerprint",
        "expanded_planning_contract_fingerprint",
        "expanded_application_scope_fingerprint",
        "expanded_residency_policy_fingerprint",
        "expanded_physical_eviction_policy_fingerprint",
        "registry_sha256",
        "goal_sha256",
        "budget_catalog_fingerprint",
        "application_context_fingerprint",
    )
    @classmethod
    def valid_sha(cls, value: str) -> str:
        value = value.lower()
        if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
            raise ValueError("GW-025 bound identities must be SHA-256 hex")
        return value

    @field_validator("authorized_profiles")
    @classmethod
    def unique_profiles(cls, value: tuple[AuthorizedProfileBinding, ...]) -> tuple[AuthorizedProfileBinding, ...]:
        ids = [item.profile_id for item in value]
        if len(ids) != len(set(ids)):
            raise ValueError("GW-025 authorized profile ids must be unique")
        return value

    @classmethod
    def from_yaml(cls, path: str | Path) -> "SituationPhysicalResidencyPolicy":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))

    @property
    def profile_map(self) -> dict[str, str]:
        return {item.profile_id: item.profile_sha256 for item in self.authorized_profiles}


class SituationResidencyCycle(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    cycle: int = Field(ge=1)
    event: str = Field(min_length=1)
    observation_class: str = Field(min_length=1)
    profile_id: str = Field(min_length=1)
    analysis_required: bool
    horizon_cycles: int = Field(ge=1)
    expected_additional_uses: dict[str, int]

    @field_validator("expected_additional_uses")
    @classmethod
    def valid_forecast(cls, value: dict[str, int]) -> dict[str, int]:
        if not value:
            raise ValueError("GW-025 cycle requires explicit forecast coverage")
        if any(not cid or not isinstance(count, int) or count < 0 for cid, count in value.items()):
            raise ValueError("GW-025 expected uses must be non-negative integer values")
        return dict(sorted(value.items()))


class SituationResidencyMissionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[MISSION_SCHEMA] = Field(alias="schema")
    mission_id: Literal["situation_physical_residency.reference.v1"]
    cycles: tuple[SituationResidencyCycle, ...] = Field(min_length=2)

    @model_validator(mode="after")
    def monotone_cycles(self) -> "SituationResidencyMissionPlan":
        actual = [item.cycle for item in self.cycles]
        if actual != list(range(1, len(actual) + 1)):
            raise ValueError("GW-025 cycles must be contiguous and strictly monotone from 1")
        return self

    @classmethod
    def from_yaml(cls, path: str | Path) -> "SituationResidencyMissionPlan":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))


@dataclass(frozen=True, slots=True)
class ProfileResolutionEvent:
    cycle: int
    event: str
    observation_class: str
    previous_profile_id: str | None
    current_profile_id: str
    previous_profile_sha256: str | None
    current_profile_sha256: str
    profile_changed: bool
    re_resolve_performed: bool

    def to_dict(self) -> dict:
        return asdict(self)


class SituationAwarePhysicalResidencyRuntime(PhysicalResidencyMissionRuntime):
    """GW-025: GW-024 physical organs coupled back to exact changing situations."""

    def __init__(self, project_root: str | Path) -> None:
        self.root = Path(project_root).resolve()
        self.policy = SituationPhysicalResidencyPolicy.from_yaml(
            self.root / "config" / "situation_residency" / "policy.yaml"
        )
        self.plan = SituationResidencyMissionPlan.from_yaml(
            self.root / "config" / "situation_residency" / "reference_mission.yaml"
        )
        self.parent_gw024_policy = PhysicalResidencyMissionPolicy.from_yaml(
            self.root / "config" / "physical_residency" / "mission_policy.yaml"
        )
        self.eviction_policy = PhysicalEvictionPolicy.from_yaml(
            self.root / "config" / "situation_residency" / "physical_eviction_policy.yaml"
        )
        self.registry = ProcessIsolatedCompactRegistry.from_file(
            self.root / "data" / "mission" / "mission_registry.gwdna", self.eviction_policy
        )
        self.catalog = EdgeBudgetCatalog.from_yaml(self.root / "config" / "mission" / "capability_budgets.yaml")
        self.goal = GoalModel.from_yaml(self.root / "config" / "mission" / "goal.yaml")
        frozen_mission = MissionReference.from_yaml(self.root / "config" / "mission" / "reference_mission.yaml")
        self.profiles: dict[str, EdgeHardwareProfile] = {item.profile.id: item.profile for item in frozen_mission.snapshots}
        evidence = IsolationPlanningEvidence.from_files(
            self.root / "data" / "isolation" / "windows" / "windows_capability_isolation_evidence.json",
            self.root / "config" / "situation_residency" / "planning_bridge_contract.yaml",
        )
        self.parent = ResourceAwareMissionResolver(evidence)
        self.application = PlanningApplicationContext.from_yaml(
            self.root / "config" / "resource_planning" / "reference_application.yaml"
        )
        self.residency_policy = ResidencyPolicyContract.from_yaml(
            self.root / "config" / "situation_residency" / "residency_policy.yaml"
        )
        self.residency = ResidencyState()
        self.lifecycle = LifecycleAwareMissionResolver(self.parent, self.residency_policy, self.residency)
        self.state_migration = StateMigrationManager()
        self.payload = (self.root / "data" / "input" / "sample.txt").read_bytes()
        self.current_analysis: str | None = None
        self.canonical_state: CanonicalMissionStateRecord | None = None
        self.evicted_ids: set[str] = set()
        self._validate_bindings()

    @staticmethod
    def _profile_fingerprint(profile: EdgeHardwareProfile) -> str:
        return canonical_sha256(profile.model_dump(mode="json"))

    def _validate_bindings(self) -> None:
        # GW-025 is a scope extension of the *frozen GW-024 orchestration contract*,
        # not a replacement for it.  Bind the declared parent lineage to the actual
        # parent policy before checking the expanded child contracts.
        if self.policy.parent_gw024_policy_fingerprint != self.parent_gw024_policy.fingerprint:
            raise RuntimeError("GW-025 frozen GW-024 parent policy mismatch")
        if self.policy.physical_eviction_definition != self.parent_gw024_policy.physical_eviction_definition:
            raise RuntimeError("GW-025 physical eviction semantics drift from GW-024 parent")
        if self.policy.expanded_planning_contract_fingerprint != self.parent.contract.fingerprint:
            raise RuntimeError("GW-025 expanded GW-021 planning contract mismatch")
        if self.policy.expanded_application_scope_fingerprint != self.parent.contract.application.fingerprint:
            raise RuntimeError("GW-025 expanded application scope mismatch")
        if self.policy.expanded_residency_policy_fingerprint != self.residency_policy.fingerprint:
            raise RuntimeError("GW-025 expanded GW-022 residency policy mismatch")
        if self.policy.expanded_physical_eviction_policy_fingerprint != self.eviction_policy.fingerprint:
            raise RuntimeError("GW-025 expanded GW-023 physical eviction policy mismatch")
        if self.residency_policy.parent_planning_contract_fingerprint != self.parent.contract.fingerprint:
            raise RuntimeError("GW-025 expanded residency policy is not chained to expanded planning contract")
        if self.eviction_policy.parent_residency_policy_fingerprint != self.residency_policy.fingerprint:
            raise RuntimeError("GW-025 expanded physical eviction policy is not chained to expanded residency policy")
        if self.policy.registry_sha256 != self.registry.source_registry_sha256:
            raise RuntimeError("GW-025 Compact Registry identity mismatch")
        if self.policy.goal_sha256 != goal_sha256(self.goal):
            raise RuntimeError("GW-025 Goal identity mismatch")
        if self.policy.budget_catalog_fingerprint != self.catalog.fingerprint:
            raise RuntimeError("GW-025 budget catalog identity mismatch")
        if self.policy.application_context_fingerprint != self.application.fingerprint:
            raise RuntimeError("GW-025 application context identity mismatch")
        ordered_ids = tuple(item.profile_id for item in self.policy.authorized_profiles)
        if ordered_ids != tuple(self.parent.contract.application.profile_ids):
            raise RuntimeError("GW-025 exact profile bindings differ from expanded GW-021 profile scope")
        ids = set(ordered_ids)
        if not set(item.profile_id for item in self.plan.cycles).issubset(ids):
            raise RuntimeError("GW-025 mission references profile outside authorized scope")
        for pid in ids:
            if pid not in self.profiles:
                raise RuntimeError(f"GW-025 authorized profile missing from frozen mission reference: {pid}")
            self._assert_profile_authorized(self.profiles[pid])

    def _assert_profile_authorized(self, profile: EdgeHardwareProfile) -> str:
        expected = self.policy.profile_map.get(profile.id)
        if expected is None:
            raise RuntimeError(f"GW-025 profile outside authorized multi-profile scope: {profile.id}")
        actual = self._profile_fingerprint(profile)
        if actual != expected:
            raise RuntimeError(f"GW-025 exact profile drift: {profile.id}")
        return actual

    def _parent_decision_for(self, profile: EdgeHardwareProfile, current_analysis: str | None = None):
        self._assert_profile_authorized(profile)
        return self.parent.resolve(
            registry=self.registry,
            catalog=self.catalog,
            profile=profile,
            goal=self.goal,
            application_context=self.application,
            current_analysis=current_analysis,
        )

    def run(self, *, observe_processes: bool = True) -> dict:
        cycle_records: list[dict] = []
        profile_events: list[dict] = []
        logical_receipts: list[dict] = []
        physical_evictions: list[dict] = []
        reloads: list[dict] = []
        migrations: list[dict] = []
        syncs: list[dict] = []
        freshness_checks: list[dict] = []
        old_process_absence: list[dict] = []
        eviction_checkpoints: list[dict] = []
        target_module = "gestaltwandler.mission_implementations"
        import sys
        target_module_loaded_before = target_module in sys.modules
        previous_profile: EdgeHardwareProfile | None = None

        try:
            for spec in self.plan.cycles:
                self._validate_bindings()
                self._assert_cycle_boundary_body_consistency(cycle=spec.cycle)
                profile = self.profiles[spec.profile_id]
                profile_sha = self._assert_profile_authorized(profile)
                previous_sha = None if previous_profile is None else self._profile_fingerprint(previous_profile)
                profile_events.append(ProfileResolutionEvent(
                    cycle=spec.cycle,
                    event=spec.event,
                    observation_class=spec.observation_class,
                    previous_profile_id=None if previous_profile is None else previous_profile.id,
                    current_profile_id=profile.id,
                    previous_profile_sha256=previous_sha,
                    current_profile_sha256=profile_sha,
                    profile_changed=previous_profile is None or previous_profile.id != profile.id,
                    re_resolve_performed=True,
                ).to_dict())
                previous_profile = profile

                active_before = list(self.registry.materialized_ids)
                parent_for_forecast = self._parent_decision_for(
                    profile, self.current_analysis if spec.analysis_required else None
                )
                forecast = self._forecast(spec, parent_for_forecast)
                decision = None
                selected: str | None = None
                execution = None
                canonical_after = None

                if spec.analysis_required:
                    # Revalidate the complete scope/parent chain immediately before use.
                    self._validate_bindings()
                    self._assert_profile_authorized(profile)
                    decision = self.lifecycle.resolve(
                        registry=self.registry,
                        catalog=self.catalog,
                        profile=profile,
                        goal=self.goal,
                        application_context=self.application,
                        forecast=forecast,
                        current_analysis=self.current_analysis,
                    )
                    selected = decision.selected_capability
                    if selected is None:
                        raise RuntimeError("GW-025 active analysis cycle produced no G*")
                    reload_receipt, migration, activation_sync, freshness = self._activate_target(
                        cycle=spec.cycle, target=selected
                    )
                    if reload_receipt is not None:
                        reloads.append(reload_receipt.to_dict())
                    if migration is not None:
                        migrations.append({
                            "cycle": migration.cycle,
                            "source_capability": migration.source_capability,
                            "target_capability": migration.target_capability,
                            "exported_type": migration.exported_type,
                            "imported_type": migration.imported_type,
                            "transformer_id": migration.transformer_id,
                            "state_digest": migration.state_digest,
                        })
                    if activation_sync is not None:
                        syncs.append(activation_sync.to_dict())
                    if freshness is not None:
                        freshness_checks.append(freshness.to_dict())
                    self.current_analysis = selected
                    execution = self.registry.manager.execute_active(
                        selected,
                        self.payload,
                        {
                            "gpu_available": profile.gpu_available,
                            "network_available": profile.network_available,
                            "offline_required": profile.offline_required,
                        },
                    )
                    self.residency.observe_use(registry=self.registry, capability_id=selected, cycle=spec.cycle)
                    canonical_after = self._commit_canonical_state(spec.cycle, selected).to_dict()
                else:
                    self.current_analysis = None

                # Revalidate again because reclamation is an independent lifecycle authority boundary.
                self._validate_bindings()
                self._assert_profile_authorized(profile)
                parent_for_reclamation = self._parent_decision_for(
                    profile, self.current_analysis if self.current_analysis is not None else None
                )
                reclamation_forecast = self._forecast(spec, parent_for_reclamation)
                protected = set() if self.current_analysis is None else {self.current_analysis}
                for sync in self._pre_eviction_sync_candidates(
                    cycle=spec.cycle, forecast=reclamation_forecast, protected=protected
                ):
                    syncs.append(sync.to_dict())
                receipts = self.residency.evaluate_reclamation(
                    registry=self.registry,
                    policy=self.residency_policy,
                    parent_decision=parent_for_reclamation,
                    forecast=reclamation_forecast,
                    protected_ids=tuple(sorted(protected)),
                )
                cycle_evictions: list[str] = []
                for logical in receipts:
                    logical_receipts.append(logical.to_dict())
                    identity = self.registry.manager.worker_identity(logical.capability_id)
                    old_pid = None if identity is None else identity.pid
                    physical = self.registry.manager.evict_after_logical_reclamation(
                        capability_id=logical.capability_id,
                        logical_receipt=logical,
                        residency=self.residency,
                        registry_view=self.registry,
                    )
                    self.evicted_ids.add(logical.capability_id)
                    physical_evictions.append(physical.to_dict())
                    checkpoint = self.registry.manager._checkpoints.get(logical.capability_id)
                    if checkpoint is None:
                        raise RuntimeError("GW-025 physical eviction did not leave bound checkpoint")
                    eviction_checkpoints.append(checkpoint.to_dict())
                    cycle_evictions.append(logical.capability_id)
                    if observe_processes and old_pid is not None:
                        after = observe_process_working_set_bytes(old_pid)
                        old_process_absence.append({
                            "cycle": spec.cycle,
                            "capability_id": logical.capability_id,
                            "old_pid": old_pid,
                            "working_set_after_eviction_bytes": after,
                            "process_absent": after is None,
                        })
                        if after is not None:
                            raise RuntimeError("GW-025 physically evicted worker PID still observable")

                cycle_records.append({
                    "cycle": spec.cycle,
                    "event": spec.event,
                    "observation_class": spec.observation_class,
                    "profile_id": profile.id,
                    "profile_sha256": profile_sha,
                    "profile": profile.model_dump(mode="json"),
                    "analysis_required": spec.analysis_required,
                    "base_selected": parent_for_forecast.base_selected,
                    "hard_feasible_candidates": sorted(
                        item.base.capability_id for item in parent_for_forecast.evaluations if item.base.feasible
                    ),
                    "forecast_fingerprint": reclamation_forecast.fingerprint,
                    "decision_fingerprint": None if decision is None else decision.fingerprint,
                    "selected_capability": selected,
                    "execution": execution,
                    "canonical_state_after_execution": canonical_after,
                    "active_workers_before": active_before,
                    "active_workers_after": list(self.registry.materialized_ids),
                    "logical_resident_after": list(self.residency.logical_resident_ids),
                    "physical_evictions": cycle_evictions,
                })

            if self.canonical_state is None:
                raise RuntimeError("GW-025 reference mission produced no canonical state")
            result = {
                "schema": REFERENCE_SCHEMA,
                "authority": "multi_profile_ranking_and_execution_body_lifecycle_orchestration",
                "policy_fingerprint": self.policy.fingerprint,
                "mission_plan_fingerprint": self.plan.fingerprint,
                "expanded_planning_contract_fingerprint": self.parent.contract.fingerprint,
                "expanded_application_scope_fingerprint": self.parent.contract.application.fingerprint,
                "expanded_residency_policy_fingerprint": self.residency_policy.fingerprint,
                "expanded_physical_eviction_policy_fingerprint": self.eviction_policy.fingerprint,
                "registry_sha256": self.registry.source_registry_sha256,
                "authorized_profiles": [item.model_dump(mode="json") for item in self.policy.authorized_profiles],
                "profile_resolution_events": profile_events,
                "cycles": cycle_records,
                "state_migrations": migrations,
                "state_syncs": syncs,
                "reactivation_freshness_checks": freshness_checks,
                "logical_reclamation_receipts": logical_receipts,
                "physical_eviction_receipts": physical_evictions,
                "reload_receipts": reloads,
                "eviction_checkpoints": eviction_checkpoints,
                "old_process_absence": old_process_absence,
                "final_canonical_state": self.canonical_state.to_dict(),
                "main_process": {
                    "target_module": target_module,
                    "target_module_loaded_before": target_module_loaded_before,
                    "target_module_loaded_after": target_module in sys.modules,
                    "underlying_compact_materialized_ids": list(self.registry.compact.materialized_ids),
                    "active_worker_ids": list(self.registry.materialized_ids),
                },
                "boundaries": {
                    "planning_authority": "ranking_only",
                    "forecast_authority": "ranking_hint",
                    "profile_scope_extension": "explicit_exact_profile_binding_v1",
                    "physical_eviction_definition": self.policy.physical_eviction_definition,
                    "memory_reclaimed_bytes": None,
                    "physical_memory_reclamation_verified": False,
                    "situation_profile_changes_hard_feasible_cohort": True,
                    "planning_bridge_may_change_hard_feasibility": False,
                    "safety_changed": False,
                    "qualification_authority_changed": False,
                    "profile_ids_alone_are_authoritative": False,
                },
            }
            result["structural_fingerprint"] = canonical_sha256(structural_projection(result))
            result["reference_fingerprint"] = canonical_sha256(result)
            return result
        finally:
            self.registry.manager.shutdown_all()


def structural_projection(result: dict) -> dict:
    cycles = [
        {
            "cycle": item["cycle"],
            "event": item["event"],
            "observation_class": item["observation_class"],
            "profile_id": item["profile_id"],
            "profile_sha256": item["profile_sha256"],
            "analysis_required": item["analysis_required"],
            "base_selected": item["base_selected"],
            "hard_feasible_candidates": item["hard_feasible_candidates"],
            "selected_capability": item["selected_capability"],
            "execution_cycles_completed": None if item["execution"] is None else item["execution"]["cycles_completed"],
            "execution_bytes_processed": None if item["execution"] is None else item["execution"]["bytes_processed"],
            "physical_evictions": item["physical_evictions"],
            "active_worker_count_after": len(item["active_workers_after"]),
        }
        for item in result["cycles"]
    ]
    return {
        "schema": STRUCTURAL_SCHEMA,
        "policy_fingerprint": result["policy_fingerprint"],
        "mission_plan_fingerprint": result["mission_plan_fingerprint"],
        "expanded_planning_contract_fingerprint": result["expanded_planning_contract_fingerprint"],
        "expanded_application_scope_fingerprint": result["expanded_application_scope_fingerprint"],
        "expanded_residency_policy_fingerprint": result["expanded_residency_policy_fingerprint"],
        "expanded_physical_eviction_policy_fingerprint": result["expanded_physical_eviction_policy_fingerprint"],
        "registry_sha256": result["registry_sha256"],
        "authorized_profiles": result["authorized_profiles"],
        "profile_resolution_events": result["profile_resolution_events"],
        "cycles": cycles,
        "state_migrations": result["state_migrations"],
        "state_syncs": [
            {k: v for k, v in item.items() if k != "worker_generation"} | {"worker_generation": item["worker_generation"]}
            for item in result["state_syncs"]
        ],
        "reactivation_freshness_checks": [
            {k: v for k, v in item.items() if k not in {"schema", "fingerprint", "checkpoint_fingerprint"}}
            for item in result["reactivation_freshness_checks"]
        ],
        "evictions": [
            {
                "capability_id": item["capability_id"],
                "process_terminated": item["process_terminated"],
                "execution_body_evicted": item["execution_body_evicted"],
                "graceful_shutdown_ack": item["graceful_shutdown_ack"],
                "forced_termination": item["forced_termination"],
                "exit_code": item["exit_code"],
                "memory_reclaimed_bytes": item["memory_reclaimed_bytes"],
                "physical_memory_reclamation_verified": item["physical_memory_reclamation_verified"],
            }
            for item in result["physical_eviction_receipts"]
        ],
        "reloads": [
            {
                "capability_id": item["capability_id"],
                "old_generation": item["old_worker"]["generation"],
                "new_generation": item["new_worker"]["generation"],
                "state_restored": item["state_restored"],
                "exact_artifact_identity_preserved": item["exact_artifact_identity_preserved"],
            }
            for item in result["reload_receipts"]
        ],
        "checkpoints": [
            {
                "capability_id": item["capability_id"],
                "cycles_completed": item["state_payload"]["cycles_completed"],
                "bytes_processed": item["state_payload"]["bytes_processed"],
                "source_worker_generation": item["source_worker_generation"],
            }
            for item in result["eviction_checkpoints"]
        ],
        "final_state": {
            "state_type": result["final_canonical_state"]["state_type"],
            "state_digest": result["final_canonical_state"]["state_digest"],
            "cycles_completed": result["final_canonical_state"]["state_payload"]["cycles_completed"],
            "bytes_processed": result["final_canonical_state"]["state_payload"]["bytes_processed"],
        },
        "main_process": {
            "target_module_loaded_before": result["main_process"]["target_module_loaded_before"],
            "target_module_loaded_after": result["main_process"]["target_module_loaded_after"],
            "underlying_compact_materialized_ids": result["main_process"]["underlying_compact_materialized_ids"],
            "active_worker_count": len(result["main_process"]["active_worker_ids"]),
        },
        "boundaries": result["boundaries"],
    }
