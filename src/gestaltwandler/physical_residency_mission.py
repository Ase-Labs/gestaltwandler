from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
import yaml

from .edge import EdgeBudgetCatalog, EdgeHardwareProfile
from .experience import canonical_sha256
from .goal_model import GoalModel
from .mission import MissionReference
from .physical_eviction import (
    EvictionCheckpoint,
    PhysicalEvictionPolicy,
    PhysicalEvictionReceipt,
    PhysicalReloadReceipt,
    ProcessIsolatedCompactRegistry,
    observe_process_working_set_bytes,
)
from .resource_planning import (
    IsolationPlanningEvidence,
    PlanningApplicationContext,
    ResourceAwareMissionResolver,
)
from .residency import (
    LifecycleAwareMissionResolver,
    ReclamationReceipt,
    ResidencyPlanningDecision,
    ResidencyPolicyContract,
    ResidencyState,
    ReuseForecast,
)
from .state_migration import StateMigrationEvent, StateMigrationManager
from .state_types import CanonicalState

POLICY_SCHEMA = "gestaltwandler.gw024_physical_residency_mission_policy.v1"
MISSION_SCHEMA = "gestaltwandler.gw024_physical_residency_mission.v1"
REFERENCE_SCHEMA = "gestaltwandler.gw024_physical_residency_mission_reference.v1"
STRUCTURAL_SCHEMA = "gestaltwandler.gw024_physical_residency_mission_structure.v1"


class PhysicalResidencyMissionPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[POLICY_SCHEMA] = Field(alias="schema")
    policy_id: Literal["gw024.reference_physical_residency_mission_policy_v1"]
    authority: Literal["execution_body_lifecycle_orchestration"]
    parent_planning_contract_fingerprint: str
    parent_residency_policy_fingerprint: str
    parent_physical_eviction_policy_fingerprint: str
    registry_sha256: str
    profile_id: Literal["mission.gpu_lost"]
    canonical_state_type: Literal["edge.mission.analysis_state.v1"]
    canonical_state_authority: Literal["parent_owned_latest_committed_state_v1"]
    reactivation_semantics: Literal["gw023_reload_then_latest_canonical_import_v1"]
    inactive_worker_sync_before_eviction: Literal[True]
    analysis_slot_pause_supported: Literal[True]
    physical_eviction_definition: Literal["worker_process_terminated_and_absent_v1"]
    max_analysis_executions_per_cycle: Literal[1]
    may_claim_memory_reclaimed_bytes: Literal[False]
    physical_memory_reclamation_verified: Literal[False]
    may_change_hard_feasibility: Literal[False]
    may_change_safety: Literal[False]
    may_change_qualification_authority: Literal[False]
    may_mutate_capability_meta: Literal[False]

    @field_validator(
        "parent_planning_contract_fingerprint",
        "parent_residency_policy_fingerprint",
        "parent_physical_eviction_policy_fingerprint",
        "registry_sha256",
    )
    @classmethod
    def sha256_hex(cls, value: str) -> str:
        value = value.lower()
        if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
            raise ValueError("GW-024 bound identities must be SHA-256 hex")
        return value

    @classmethod
    def from_yaml(cls, path: str | Path) -> "PhysicalResidencyMissionPolicy":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))


class PhysicalResidencyCycle(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    cycle: int = Field(ge=1)
    event: str = Field(min_length=1)
    analysis_required: bool
    horizon_cycles: int = Field(ge=1)
    expected_additional_uses: dict[str, int]

    @field_validator("expected_additional_uses")
    @classmethod
    def sorted_nonnegative(cls, value: dict[str, int]) -> dict[str, int]:
        if not value:
            raise ValueError("GW-024 cycle requires explicit reuse forecast")
        if any(not key or not isinstance(count, int) or count < 0 for key, count in value.items()):
            raise ValueError("GW-024 expected uses must be non-negative integer values")
        return dict(sorted(value.items()))


class PhysicalResidencyMissionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[MISSION_SCHEMA] = Field(alias="schema")
    mission_id: Literal["physical_residency.reference.v1"]
    profile_id: Literal["mission.gpu_lost"]
    cycles: tuple[PhysicalResidencyCycle, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def monotone_contiguous_cycles(self) -> "PhysicalResidencyMissionPlan":
        actual = [item.cycle for item in self.cycles]
        expected = list(range(1, len(actual) + 1))
        if actual != expected:
            raise ValueError("GW-024 mission cycles must be contiguous and strictly monotone from 1")
        return self

    @classmethod
    def from_yaml(cls, path: str | Path) -> "PhysicalResidencyMissionPlan":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))


@dataclass(frozen=True, slots=True)
class CanonicalMissionStateRecord:
    committed_cycle: int
    state_type: str
    state_payload: dict
    state_digest: str
    source_capability: str
    fingerprint: str

    @classmethod
    def from_state(cls, cycle: int, state: CanonicalState) -> "CanonicalMissionStateRecord":
        body = {
            "committed_cycle": cycle,
            "state_type": state.type,
            "state_payload": dict(state.payload),
            "state_digest": state.digest(),
            "source_capability": state.source_capability,
        }
        return cls(**body, fingerprint=canonical_sha256({"schema": "gestaltwandler.gw024_canonical_mission_state.v1", **body}))

    def canonical_state(self) -> CanonicalState:
        body = {
            "committed_cycle": self.committed_cycle,
            "state_type": self.state_type,
            "state_payload": dict(self.state_payload),
            "state_digest": self.state_digest,
            "source_capability": self.source_capability,
        }
        if canonical_sha256({"schema": "gestaltwandler.gw024_canonical_mission_state.v1", **body}) != self.fingerprint:
            raise RuntimeError("GW-024 canonical mission state fingerprint mismatch")
        state = CanonicalState(type=self.state_type, payload=dict(self.state_payload), source_capability=self.source_capability)
        if state.digest() != self.state_digest:
            raise RuntimeError("GW-024 canonical mission state digest mismatch")
        return state

    def to_dict(self) -> dict:
        return {"schema": "gestaltwandler.gw024_canonical_mission_state.v1", **asdict(self)}


@dataclass(frozen=True, slots=True)
class StateSyncEvent:
    cycle: int
    target_capability: str
    reason: str
    canonical_state_fingerprint: str
    state_digest: str
    worker_generation: int

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class ReactivationFreshnessEvent:
    cycle: int
    capability_id: str
    checkpoint_fingerprint: str
    canonical_state_fingerprint: str
    checkpoint_cycles_completed: int
    canonical_cycles_completed: int
    checkpoint_bytes_processed: int
    canonical_bytes_processed: int
    relation: Literal["equal", "canonical_newer"]
    fingerprint: str

    @classmethod
    def build(
        cls,
        *,
        cycle: int,
        capability_id: str,
        checkpoint: EvictionCheckpoint,
        canonical: CanonicalMissionStateRecord,
        relation: Literal["equal", "canonical_newer"],
    ) -> "ReactivationFreshnessEvent":
        body = {
            "cycle": cycle,
            "capability_id": capability_id,
            "checkpoint_fingerprint": checkpoint.fingerprint,
            "canonical_state_fingerprint": canonical.fingerprint,
            "checkpoint_cycles_completed": int(checkpoint.state_payload["cycles_completed"]),
            "canonical_cycles_completed": int(canonical.state_payload["cycles_completed"]),
            "checkpoint_bytes_processed": int(checkpoint.state_payload["bytes_processed"]),
            "canonical_bytes_processed": int(canonical.state_payload["bytes_processed"]),
            "relation": relation,
        }
        return cls(**body, fingerprint=canonical_sha256({"schema": "gestaltwandler.gw024_reactivation_freshness.v1", **body}))

    def to_dict(self) -> dict:
        return {"schema": "gestaltwandler.gw024_reactivation_freshness.v1", **asdict(self)}


class PhysicalResidencyMissionRuntime:
    """GW-024 integrated mission-level worker residency lifecycle.

    The latest committed canonical mission state lives in the parent process. Worker
    state is an execution-body cache. A reactivated worker must first pass the frozen
    GW-023 reload path, then receive the latest parent-owned canonical mission state
    before it may execute again. This prevents an old eviction checkpoint from
    rolling mission state backwards after another Capability continued the mission.
    """

    def __init__(self, project_root: str | Path) -> None:
        self.root = Path(project_root).resolve()
        self.policy = PhysicalResidencyMissionPolicy.from_yaml(
            self.root / "config" / "physical_residency" / "mission_policy.yaml"
        )
        self.plan = PhysicalResidencyMissionPlan.from_yaml(
            self.root / "config" / "physical_residency" / "reference_mission.yaml"
        )
        self.eviction_policy = PhysicalEvictionPolicy.from_yaml(
            self.root / "config" / "eviction" / "physical_eviction_policy.yaml"
        )
        self.registry = ProcessIsolatedCompactRegistry.from_file(
            self.root / "data" / "mission" / "mission_registry.gwdna", self.eviction_policy
        )
        self.catalog = EdgeBudgetCatalog.from_yaml(self.root / "config" / "mission" / "capability_budgets.yaml")
        self.goal = GoalModel.from_yaml(self.root / "config" / "mission" / "goal.yaml")
        frozen_mission = MissionReference.from_yaml(self.root / "config" / "mission" / "reference_mission.yaml")
        profiles = [item.profile for item in frozen_mission.snapshots if item.profile.id == self.plan.profile_id]
        if len(profiles) != 1:
            raise RuntimeError("GW-024 frozen reference profile must resolve exactly once")
        self.profile: EdgeHardwareProfile = profiles[0]
        evidence = IsolationPlanningEvidence.from_files(
            self.root / "data" / "isolation" / "windows" / "windows_capability_isolation_evidence.json",
            self.root / "config" / "resource_planning" / "planning_bridge_contract.yaml",
        )
        self.parent = ResourceAwareMissionResolver(evidence)
        self.application = PlanningApplicationContext.from_yaml(
            self.root / "config" / "resource_planning" / "reference_application.yaml"
        )
        self.residency_policy = ResidencyPolicyContract.from_yaml(
            self.root / "config" / "residency" / "residency_policy.yaml"
        )
        self.residency = ResidencyState()
        self.lifecycle = LifecycleAwareMissionResolver(self.parent, self.residency_policy, self.residency)
        self.state_migration = StateMigrationManager()
        self.payload = (self.root / "data" / "input" / "sample.txt").read_bytes()
        self.current_analysis: str | None = None
        self.canonical_state: CanonicalMissionStateRecord | None = None
        self.evicted_ids: set[str] = set()
        self._validate_parent_bindings()

    def _validate_parent_bindings(self) -> None:
        if self.policy.parent_planning_contract_fingerprint != self.parent.contract.fingerprint:
            raise RuntimeError("GW-024 parent GW-021 planning contract mismatch")
        if self.policy.parent_residency_policy_fingerprint != self.residency_policy.fingerprint:
            raise RuntimeError("GW-024 parent GW-022 residency policy mismatch")
        if self.policy.parent_physical_eviction_policy_fingerprint != self.eviction_policy.fingerprint:
            raise RuntimeError("GW-024 parent GW-023 physical eviction policy mismatch")
        if self.policy.registry_sha256 != self.registry.source_registry_sha256:
            raise RuntimeError("GW-024 Compact Registry identity mismatch")
        if self.plan.profile_id != self.policy.profile_id:
            raise RuntimeError("GW-024 mission/policy profile mismatch")

    def _assert_cycle_boundary_body_consistency(self, *, cycle: int) -> None:
        """Fail closed if a worker disappeared outside the authorized GW-023 eviction path.

        At cycle boundaries, logical residency and physical worker residency must agree exactly.
        This prevents the auto-materializing proxy from silently creating a replacement body
        after an unexpected worker crash.
        """
        active = set(self.registry.materialized_ids)
        logical = set(self.residency.logical_resident_ids)
        if active != logical:
            missing = sorted(logical - active)
            untracked = sorted(active - logical)
            raise RuntimeError(
                f"GW-024 cycle {cycle} execution-body/residency drift: "
                f"missing_active={missing}, untracked_active={untracked}"
            )
        if self.current_analysis is not None and self.current_analysis not in active:
            raise RuntimeError(
                f"GW-024 cycle {cycle} current analysis body missing; implicit worker rebirth is forbidden"
            )

    def _parent_decision(self, current_analysis: str | None = None):
        return self.parent.resolve(
            registry=self.registry,
            catalog=self.catalog,
            profile=self.profile,
            goal=self.goal,
            application_context=self.application,
            current_analysis=current_analysis,
        )

    def _forecast(self, spec: PhysicalResidencyCycle, parent_decision) -> ReuseForecast:
        return ReuseForecast.model_validate({
            "schema": "gestaltwandler.gw022_reuse_forecast.v1",
            "authority": "ranking_hint",
            "forecast_source": "external_explicit_v1",
            "cycle": spec.cycle,
            "horizon_cycles": spec.horizon_cycles,
            "profile_id": parent_decision.profile_id,
            "registry_sha256": parent_decision.registry_sha256,
            "goal_sha256": parent_decision.goal_sha256,
            "application_context_fingerprint": self.application.fingerprint,
            "expected_additional_uses": spec.expected_additional_uses,
        })

    def _commit_canonical_state(self, cycle: int, capability_id: str) -> CanonicalMissionStateRecord:
        state = self.registry.manager.export_active_state(capability_id)
        if state.type != self.policy.canonical_state_type:
            raise RuntimeError("GW-024 committed state type outside mission policy")
        record = CanonicalMissionStateRecord.from_state(cycle, state)
        if self.canonical_state is not None:
            previous_cycles = int(self.canonical_state.state_payload["cycles_completed"])
            current_cycles = int(record.state_payload["cycles_completed"])
            if current_cycles != previous_cycles + 1:
                raise RuntimeError("GW-024 canonical mission state did not advance exactly one execution")
            previous_bytes = int(self.canonical_state.state_payload["bytes_processed"])
            current_bytes = int(record.state_payload["bytes_processed"])
            if current_bytes != previous_bytes + len(self.payload):
                raise RuntimeError("GW-024 canonical mission bytes did not advance exactly one payload")
        self.canonical_state = record
        return record

    def _import_latest_canonical(self, *, cycle: int, capability_id: str, reason: str) -> StateSyncEvent | None:
        if self.canonical_state is None:
            return None
        state = self.canonical_state.canonical_state()
        identity_before = self.registry.manager.worker_identity(capability_id)
        if identity_before is None:
            raise RuntimeError("GW-024 canonical import requires an already-active execution body")
        self.registry.manager.import_active_state(capability_id, state)
        identity = self.registry.manager.worker_identity(capability_id)
        if identity is None or identity.worker_nonce != identity_before.worker_nonce or identity.generation != identity_before.generation:
            raise RuntimeError("GW-024 execution body changed during canonical state synchronization")
        exported = self.registry.manager.export_active_state(capability_id)
        if exported.type != state.type or dict(exported.payload) != dict(state.payload):
            raise RuntimeError("GW-024 worker did not accept exact canonical mission state payload")
        return StateSyncEvent(
            cycle=cycle,
            target_capability=capability_id,
            reason=reason,
            canonical_state_fingerprint=self.canonical_state.fingerprint,
            state_digest=state.digest(),
            worker_generation=identity.generation,
        )

    def _assert_reactivation_freshness(
        self, *, cycle: int, capability_id: str
    ) -> ReactivationFreshnessEvent:
        checkpoint = self.registry.manager._checkpoints.get(capability_id)
        if checkpoint is None:
            raise RuntimeError("GW-024 reactivation requires the exact GW-023 eviction checkpoint")
        meta = self.registry.compact.meta_for(capability_id)
        self.registry.manager._validate_checkpoint(checkpoint, meta)
        if self.canonical_state is None:
            raise RuntimeError("GW-024 reactivation requires parent-owned canonical mission state")
        self.canonical_state.canonical_state()
        cp_cycles = int(checkpoint.state_payload["cycles_completed"])
        cp_bytes = int(checkpoint.state_payload["bytes_processed"])
        canonical_cycles = int(self.canonical_state.state_payload["cycles_completed"])
        canonical_bytes = int(self.canonical_state.state_payload["bytes_processed"])
        if canonical_cycles < cp_cycles or canonical_bytes < cp_bytes:
            raise RuntimeError("GW-024 parent canonical state is older than the eviction checkpoint")
        if canonical_cycles == cp_cycles:
            if canonical_bytes != cp_bytes or dict(self.canonical_state.state_payload) != dict(checkpoint.state_payload):
                raise RuntimeError("GW-024 canonical/checkpoint states diverge at equal progress")
            relation: Literal["equal", "canonical_newer"] = "equal"
        else:
            expected_bytes = cp_bytes + (canonical_cycles - cp_cycles) * len(self.payload)
            if canonical_bytes != expected_bytes:
                raise RuntimeError("GW-024 canonical/checkpoint progress relation is inconsistent")
            relation = "canonical_newer"
        return ReactivationFreshnessEvent.build(
            cycle=cycle,
            capability_id=capability_id,
            checkpoint=checkpoint,
            canonical=self.canonical_state,
            relation=relation,
        )

    def _activate_target(self, *, cycle: int, target: str) -> tuple[PhysicalReloadReceipt | None, StateMigrationEvent | None, StateSyncEvent | None, ReactivationFreshnessEvent | None]:
        reload_receipt = None
        migration = None
        sync = None
        freshness = None
        if target == self.current_analysis:
            if target not in self.registry.materialized_ids:
                raise RuntimeError("GW-024 current analysis worker disappeared outside authorized eviction")
            return reload_receipt, migration, sync, freshness

        old = self.current_analysis
        if target not in self.registry.materialized_ids and target in self.evicted_ids:
            reload_receipt = self.registry.manager.reload(target)
            freshness = self._assert_reactivation_freshness(cycle=cycle, capability_id=target)
            sync = self._import_latest_canonical(cycle=cycle, capability_id=target, reason="post_reload_latest_canonical")
        elif old is not None:
            migration = self.state_migration.migrate(
                cycle=cycle,
                source=self.registry.get(old),
                target=self.registry.get(target),
            )
            # migrate() imports the exact latest state from the currently executing body.
            if migration is not None:
                state = migration.imported_state
                if self.canonical_state is not None and state.digest() != self.canonical_state.state_digest:
                    raise RuntimeError("GW-024 migration source differs from latest committed canonical mission state")
        else:
            self.registry.manager.ensure_worker(target)
            sync = self._import_latest_canonical(cycle=cycle, capability_id=target, reason="activation_latest_canonical")
        return reload_receipt, migration, sync, freshness

    def _pre_eviction_sync_candidates(self, *, cycle: int, forecast: ReuseForecast, protected: set[str]) -> list[StateSyncEvent]:
        if self.canonical_state is None:
            return []
        snapshot = self.residency.snapshot(self.registry)
        syncs: list[StateSyncEvent] = []
        for entry in snapshot["entries"]:
            cid = entry["capability_id"]
            if cid in protected or not entry["logical_resident"] or cid not in self.registry.materialized_ids:
                continue
            if forecast.expected_additional_uses.get(cid) != 0:
                continue
            idle = cycle - int(entry["last_used_cycle"])
            if idle < self.residency_policy.warm_horizon_cycles or idle < self.residency_policy.minimum_idle_cycles_before_reclamation:
                continue
            sync = self._import_latest_canonical(cycle=cycle, capability_id=cid, reason="pre_eviction_latest_canonical")
            if sync is not None:
                syncs.append(sync)
        return syncs

    def run(self, *, observe_processes: bool = True) -> dict:
        cycle_records: list[dict] = []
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

        try:
            for spec in self.plan.cycles:
                self._assert_cycle_boundary_body_consistency(cycle=spec.cycle)
                active_before = list(self.registry.materialized_ids)
                parent_for_forecast = self._parent_decision(self.current_analysis if spec.analysis_required else None)
                forecast = self._forecast(spec, parent_for_forecast)
                decision: ResidencyPlanningDecision | None = None
                selected: str | None = None
                reload_receipt = None
                migration = None
                activation_sync = None
                execution = None
                canonical_after = None

                if spec.analysis_required:
                    decision = self.lifecycle.resolve(
                        registry=self.registry,
                        catalog=self.catalog,
                        profile=self.profile,
                        goal=self.goal,
                        application_context=self.application,
                        forecast=forecast,
                        current_analysis=self.current_analysis,
                    )
                    selected = decision.selected_capability
                    if selected is None:
                        raise RuntimeError("GW-024 active analysis cycle produced no G*")
                    reload_receipt, migration, activation_sync, freshness = self._activate_target(cycle=spec.cycle, target=selected)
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
                    execution = self.registry.manager.execute_active(selected, self.payload, {"gpu_available": False})
                    self.residency.observe_use(registry=self.registry, capability_id=selected, cycle=spec.cycle)
                    canonical_after = self._commit_canonical_state(spec.cycle, selected).to_dict()
                else:
                    self.current_analysis = None

                # Re-evaluate the exact parent state after any new worker materialization.
                parent_for_reclamation = self._parent_decision(self.current_analysis if self.current_analysis is not None else None)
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
                        raise RuntimeError("GW-024 physical eviction did not leave a bound checkpoint")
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
                            raise RuntimeError("GW-024 physically evicted worker PID still observable")

                cycle_records.append({
                    "cycle": spec.cycle,
                    "event": spec.event,
                    "analysis_required": spec.analysis_required,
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
                raise RuntimeError("GW-024 reference mission produced no canonical state")
            result = {
                "schema": REFERENCE_SCHEMA,
                "authority": "execution_body_lifecycle_orchestration",
                "policy_fingerprint": self.policy.fingerprint,
                "mission_plan_fingerprint": self.plan.fingerprint,
                "parent_planning_contract_fingerprint": self.parent.contract.fingerprint,
                "parent_residency_policy_fingerprint": self.residency_policy.fingerprint,
                "parent_physical_eviction_policy_fingerprint": self.eviction_policy.fingerprint,
                "registry_sha256": self.registry.source_registry_sha256,
                "profile_id": self.profile.id,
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
                    "physical_eviction_definition": self.policy.physical_eviction_definition,
                    "memory_reclaimed_bytes": None,
                    "physical_memory_reclamation_verified": False,
                    "hard_feasibility_changed": False,
                    "safety_changed": False,
                    "qualification_authority_changed": False,
                    "checkpoint_is_latest_mission_state_authority": False,
                    "parent_canonical_state_is_latest_mission_state_authority": True,
                },
            }
            result["structural_fingerprint"] = canonical_sha256(structural_projection(result))
            result["reference_fingerprint"] = canonical_sha256(result)
            return result
        finally:
            self.registry.manager.shutdown_all()


def structural_projection(result: dict) -> dict:
    """Deterministic mission semantics without PID/nonce/run-specific receipt hashes."""
    cycles = [
        {
            "cycle": item["cycle"],
            "event": item["event"],
            "analysis_required": item["analysis_required"],
            "selected_capability": item["selected_capability"],
            "execution_cycles_completed": None if item["execution"] is None else item["execution"]["cycles_completed"],
            "execution_bytes_processed": None if item["execution"] is None else item["execution"]["bytes_processed"],
            "physical_evictions": item["physical_evictions"],
            "active_worker_count_after": len(item["active_workers_after"]),
        }
        for item in result["cycles"]
    ]
    evictions = [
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
    ]
    reloads = [
        {
            "capability_id": item["capability_id"],
            "old_generation": item["old_worker"]["generation"],
            "new_generation": item["new_worker"]["generation"],
            "state_restored": item["state_restored"],
            "exact_artifact_identity_preserved": item["exact_artifact_identity_preserved"],
        }
        for item in result["reload_receipts"]
    ]
    return {
        "schema": STRUCTURAL_SCHEMA,
        "policy_fingerprint": result["policy_fingerprint"],
        "mission_plan_fingerprint": result["mission_plan_fingerprint"],
        "registry_sha256": result["registry_sha256"],
        "profile_id": result["profile_id"],
        "cycles": cycles,
        "state_migrations": result["state_migrations"],
        "state_syncs": [
            {k: v for k, v in item.items() if k != "worker_generation"} | {"worker_generation": item["worker_generation"]}
            for item in result["state_syncs"]
        ],
        "reactivation_freshness_checks": [
            {k: v for k, v in item.items() if k not in {"schema", "fingerprint", "checkpoint_fingerprint"}}
            for item in result.get("reactivation_freshness_checks", [])
        ],
        "evictions": evictions,
        "reloads": reloads,
        "eviction_checkpoints": [
            {
                "capability_id": item["capability_id"],
                "state_type": item["state_type"],
                "state_digest": item["state_digest"],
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
        "main_process_target_module_loaded_before": result["main_process"]["target_module_loaded_before"],
        "main_process_target_module_loaded_after": result["main_process"]["target_module_loaded_after"],
        "underlying_compact_materialized_ids": result["main_process"]["underlying_compact_materialized_ids"],
        "boundaries": result["boundaries"],
    }
