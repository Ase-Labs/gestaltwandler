from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
import yaml

from .compact_dna import CompactDNACompiler, CompactCapabilityRegistry, load_compact_registry
from .degradation import DegradationEvent, DegradationLadder, DegradationRequest
from .edge import (
    EdgeBudgetCatalog,
    EdgeCandidateEvaluation,
    EdgeComposer,
    EdgeDemonstrator,
    EdgeHardwareProfile,
    EdgeResolver,
)
from .experience import canonical_sha256, goal_sha256
from .goal_model import GoalModel
from .runtime_executor import ExecutionResult, RuntimeExecutor
from .state_migration import StateMigrationEvent, StateMigrationManager


MISSION_SCHEMA = "gestaltwandler.mission_adaptive_runtime.v1"
MISSION_DECISION_SCHEMA = "gestaltwandler.mission_adaptive_decision.v1"
MISSION_REFERENCE_SCHEMA = "gestaltwandler.mission_reference.v2"


class MissionSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cycle: int = Field(ge=1)
    event: str = Field(min_length=1)
    observation_class: str = Field(min_length=1)
    profile: EdgeHardwareProfile

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json"))


class MissionReference(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    schema_id: Literal[MISSION_REFERENCE_SCHEMA] = Field(alias="schema")
    mission_id: str = Field(min_length=1)
    snapshots: list[MissionSnapshot] = Field(min_length=2)

    @model_validator(mode="after")
    def sequential_cycles(self) -> "MissionReference":
        actual = [item.cycle for item in self.snapshots]
        expected = list(range(1, len(self.snapshots) + 1))
        if actual != expected:
            raise ValueError(f"Mission cycles must be sequential: expected={expected} actual={actual}")
        return self

    @classmethod
    def from_yaml(cls, path: str | Path) -> "MissionReference":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))


@dataclass(frozen=True, slots=True)
class MissionResolution:
    profile_id: str
    selected_capability: str | None
    evaluations: tuple[EdgeCandidateEvaluation, ...]
    fingerprint: str

    @property
    def feasible(self) -> bool:
        return self.selected_capability is not None


@dataclass(frozen=True, slots=True)
class MissionReconfigurationEvent:
    cycle: int
    trigger: str
    previous_analysis: str
    new_analysis: str
    mode: Literal["re_resolve", "degradation"]


@dataclass(frozen=True, slots=True)
class MissionCycle:
    cycle: int
    event: str
    observation_class: str
    snapshot_fingerprint: str
    profile: EdgeHardwareProfile
    resolution: MissionResolution
    selected_analysis: str
    selected_budget: EdgeCandidateEvaluation
    execution: ExecutionResult
    reconfiguration_event: MissionReconfigurationEvent | None
    state_migration_event: StateMigrationEvent | None
    degradation_event: DegradationEvent | None
    materialized_before_resolution: tuple[str, ...]
    materialized_after_resolution: tuple[str, ...]
    materialized_after_execution: tuple[str, ...]

    @property
    def receipt(self) -> dict:
        if not isinstance(self.execution.output, dict):
            raise TypeError("GW-015 mission sink did not return a mapping receipt")
        return dict(self.execution.output)


@dataclass(frozen=True, slots=True)
class MissionAdaptiveResult:
    schema: str
    mission_id: str
    mission_fingerprint: str
    goal_sha256: str
    input_sha256: str
    compact_dna_fingerprint: str
    compact_registry_sha256: str
    compact_capability_count: int
    budget_catalog_fingerprint: str
    cycles: tuple[MissionCycle, ...]
    decision_fingerprint: str

    def decision_payload(self) -> dict:
        return {
            "schema": MISSION_DECISION_SCHEMA,
            "mission_id": self.mission_id,
            "mission_fingerprint": self.mission_fingerprint,
            "goal_sha256": self.goal_sha256,
            "input_sha256": self.input_sha256,
            "compact_dna_fingerprint": self.compact_dna_fingerprint,
            "compact_registry_sha256": self.compact_registry_sha256,
            "budget_catalog_fingerprint": self.budget_catalog_fingerprint,
            "cycles": [
                {
                    "cycle": cycle.cycle,
                    "event": cycle.event,
                    "observation_class": cycle.observation_class,
                    "snapshot_fingerprint": cycle.snapshot_fingerprint,
                    "profile": cycle.profile.model_dump(mode="json"),
                    "resolution_fingerprint": cycle.resolution.fingerprint,
                    "selected_analysis": cycle.selected_analysis,
                    "selected_budget": asdict(cycle.selected_budget),
                    "gestalt": list(cycle.execution.gestalt),
                    "receipt": cycle.receipt,
                    "reconfiguration": None if cycle.reconfiguration_event is None else asdict(cycle.reconfiguration_event),
                    "state_migration": None if cycle.state_migration_event is None else {
                        "source": cycle.state_migration_event.source_capability,
                        "target": cycle.state_migration_event.target_capability,
                        "exported_type": cycle.state_migration_event.exported_type,
                        "imported_type": cycle.state_migration_event.imported_type,
                        "transformer_id": cycle.state_migration_event.transformer_id,
                        "state_digest": cycle.state_migration_event.state_digest,
                    },
                    "degradation": None if cycle.degradation_event is None else asdict(cycle.degradation_event),
                }
                for cycle in self.cycles
            ],
        }

    def to_dict(self) -> dict:
        payload = self.decision_payload()
        payload["schema"] = self.schema
        payload["compact_capability_count"] = self.compact_capability_count
        payload["decision_fingerprint"] = self.decision_fingerprint
        for serialized, cycle in zip(payload["cycles"], self.cycles):
            serialized["resolution"] = {
                "selected_capability": cycle.resolution.selected_capability,
                "evaluations": [asdict(item) for item in cycle.resolution.evaluations],
            }
            serialized["materialized_before_resolution"] = list(cycle.materialized_before_resolution)
            serialized["materialized_after_resolution"] = list(cycle.materialized_after_resolution)
            serialized["materialized_after_execution"] = list(cycle.materialized_after_execution)
        return payload


class MissionResolver:
    """GW-015 metadata-only re-resolver over regular mission candidates.

    Degradation-only tiers are deliberately excluded from normal optimization.
    They may be entered only through the frozen GW-006 MetaLayer ladder after no
    regular candidate satisfies the complete current deployment envelope.
    """

    @staticmethod
    def _regular_candidate(package) -> bool:
        spec = package.meta.degradation
        return spec is None or spec.level == "full"

    @staticmethod
    def _evaluate_reasons(*, total: dict, profile: EdgeHardwareProfile, goal: GoalModel) -> list[str]:
        reasons: list[str] = []
        if total["ram_peak_mb"] > profile.ram_budget_mb:
            reasons.append("ram_budget_exceeded")
        if total["resident_storage_mb"] > profile.storage_budget_mb:
            reasons.append("storage_budget_exceeded")
        if total["cpu_units"] > profile.cpu_budget_units:
            reasons.append("cpu_budget_exceeded")
        if total["energy_j"] > profile.energy_budget_j:
            reasons.append("energy_budget_exceeded")
        if total["requires_gpu"] and not profile.gpu_available:
            reasons.append("gpu_unavailable")
        if total["requires_network"] and not profile.network_available:
            reasons.append("network_unavailable")
        if (profile.offline_required or EdgeResolver._goal_requires_offline(goal)) and total["requires_network"]:
            reasons.append("offline_policy_violation")
        return sorted(reasons)

    def evaluate_specific(
        self,
        *,
        registry: CompactCapabilityRegistry,
        catalog: EdgeBudgetCatalog,
        profile: EdgeHardwareProfile,
        goal: GoalModel,
        analysis_id: str,
    ) -> EdgeCandidateEvaluation:
        EdgeResolver._validate_supported_goal(goal)
        sources = registry.providers_for("edge_payload")
        sinks = registry.providers_for("edge_result_stored")
        if len(sources) != 1 or len(sinks) != 1:
            raise RuntimeError("GW-015 requires exactly one mission source and result sink")
        package = registry.get(analysis_id)
        catalog_map = catalog.by_capability
        budgets = [
            EdgeResolver._bound_budget(sources[0], catalog_map),
            EdgeResolver._bound_budget(package, catalog_map),
            EdgeResolver._bound_budget(sinks[0], catalog_map),
        ]
        total = EdgeResolver._aggregate_gestalt_budget(budgets)
        reasons = self._evaluate_reasons(total=total, profile=profile, goal=goal)
        feasible = not reasons
        quality_estimate = budgets[1].expected_quality_estimate
        score = None
        if feasible:
            pressure = (
                float(total["ram_peak_mb"]) / profile.ram_budget_mb
                + float(total["resident_storage_mb"]) / profile.storage_budget_mb
                + float(total["cpu_units"]) / profile.cpu_budget_units
                + float(total["energy_j"]) / profile.energy_budget_j
            )
            score = round((quality_estimate or 0.0) * 100.0 - pressure, 9)
        return EdgeCandidateEvaluation(
            capability_id=analysis_id,
            feasible=feasible,
            rejection_reasons=tuple(reasons),
            quality_estimate=quality_estimate,
            ram_peak_mb=float(total["ram_peak_mb"]),
            resident_storage_mb=float(total["resident_storage_mb"]),
            cpu_units=float(total["cpu_units"]),
            energy_j=float(total["energy_j"]),
            requires_gpu=bool(total["requires_gpu"]),
            requires_network=bool(total["requires_network"]),
            score=score,
        )

    def resolve(
        self,
        *,
        registry: CompactCapabilityRegistry,
        catalog: EdgeBudgetCatalog,
        profile: EdgeHardwareProfile,
        goal: GoalModel,
    ) -> MissionResolution:
        EdgeResolver._validate_supported_goal(goal)
        candidates = [
            package for package in registry.providers_for("edge_analysis")
            if self._regular_candidate(package)
        ]
        if not candidates:
            raise RuntimeError("GW-015 registry has no regular edge_analysis provider")
        evaluations = tuple(
            self.evaluate_specific(
                registry=registry,
                catalog=catalog,
                profile=profile,
                goal=goal,
                analysis_id=package.meta.id,
            )
            for package in sorted(candidates, key=lambda item: item.meta.id)
        )
        feasible = [item for item in evaluations if item.feasible]
        winner = None if not feasible else sorted(feasible, key=lambda item: (-float(item.score), item.capability_id))[0]
        payload = {
            "schema": "gestaltwandler.mission_resolution.v1",
            "profile": profile.model_dump(mode="json"),
            "goal_sha256": goal_sha256(goal),
            "catalog_fingerprint": catalog.fingerprint,
            "registry_sha256": registry.source_registry_sha256,
            "selected": None if winner is None else winner.capability_id,
            "evaluations": [asdict(item) for item in evaluations],
        }
        return MissionResolution(
            profile_id=profile.id,
            selected_capability=None if winner is None else winner.capability_id,
            evaluations=evaluations,
            fingerprint=canonical_sha256(payload),
        )


class MissionAdaptiveRuntime:
    """GW-015 cycle-boundary mission adaptation over Compact DNA.

    Order at every snapshot:
      1. re-resolve metadata against the complete current deployment envelope,
      2. if a regular G* exists, compose it,
      3. otherwise allow exactly one declared GW-006 degradation step,
      4. migrate canonical state before executing a changed stateful analysis,
      5. enforce the Goal quality postcondition after execution.
    """

    def __init__(
        self,
        project_root: str | Path,
        *,
        compact_artifact: str | Path | None = None,
    ) -> None:
        self.root = Path(project_root).resolve()
        self.capability_dir = self.root / "config" / "mission_capabilities"
        self.config_dir = self.root / "config" / "mission"
        self.data_dir = self.root / "data" / "mission"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        if compact_artifact is None:
            self.compact_artifact = None
        else:
            artifact = Path(compact_artifact)
            if not artifact.is_absolute():
                artifact = self.root / artifact
            self.compact_artifact = artifact.resolve()
        self.resolver = MissionResolver()
        self.composer = EdgeComposer()
        self.executor = RuntimeExecutor()
        self.state_migration = StateMigrationManager()

    def compile_mission_dna(self):
        output = self.data_dir / "mission_registry.gwdna"
        result = CompactDNACompiler().compile((self.capability_dir,), output, source_root=self.root)
        return output, result

    def _mission_dna_artifact(self):
        """Return an explicit deployment artifact or compile one for development runs.

        GW-012 froze Compact DNA as a runtime representation that does not require
        Capability YAML after compilation.  GW-015 therefore accepts an already
        compiled artifact as the authoritative runtime input.  Compilation remains
        available as a development convenience when no artifact is supplied.
        """
        if self.compact_artifact is not None:
            if not self.compact_artifact.is_file():
                raise FileNotFoundError(f"GW-015 Compact DNA artifact not found: {self.compact_artifact}")
            return self.compact_artifact, None
        return self.compile_mission_dna()

    def _load_inputs(self):
        mission = MissionReference.from_yaml(self.config_dir / "reference_mission.yaml")
        catalog = EdgeBudgetCatalog.from_yaml(self.config_dir / "capability_budgets.yaml")
        goal = GoalModel.from_yaml(self.config_dir / "goal.yaml")
        payload = (self.root / "data" / "input" / "sample.txt").read_bytes()
        return mission, catalog, goal, payload

    def _derive_degradation_request(
        self,
        *,
        registry: CompactCapabilityRegistry,
        catalog: EdgeBudgetCatalog,
        profile: EdgeHardwareProfile,
        goal: GoalModel,
        current_analysis_id: str,
    ) -> DegradationRequest:
        """Derive one legal GW-006 resource-limit step from situation + MetaLayer.

        The mission scenario must not pre-script implementation action.  When normal
        resolution has no feasible G*, the current Gestalt is evaluated against the
        current deployment envelope.  Only resource dimensions explicitly declared
        by the current Capability MetaLayer as relief dimensions may trigger the next
        ladder step.  Ambiguous multi-resource relief is rejected rather than guessed.
        """
        current = registry.get(current_analysis_id)
        spec = current.meta.degradation
        if spec is None or spec.level == "safe_state":
            raise RuntimeError(
                f"GW-015 cannot derive degradation from {current_analysis_id}: no non-terminal policy"
            )
        if "resource_limit" not in spec.when:
            raise RuntimeError(
                f"GW-015 current MetaLayer does not permit resource_limit degradation: {current_analysis_id}"
            )

        current_eval = self.resolver.evaluate_specific(
            registry=registry,
            catalog=catalog,
            profile=profile,
            goal=goal,
            analysis_id=current_analysis_id,
        )
        rejection_by_resource = {
            "cpu": "cpu_budget_exceeded",
            "storage": "storage_budget_exceeded",
        }
        eligible = [
            resource
            for resource in spec.resource_relief
            if rejection_by_resource[resource] in current_eval.rejection_reasons
        ]
        if not eligible:
            raise RuntimeError(
                "GW-015 no regular Gestalt is feasible, but the current MetaLayer declares no "
                "resource relief matching the current Gestalt budget violations: "
                f"capability={current_analysis_id} reasons={current_eval.rejection_reasons} "
                f"declared_relief={spec.resource_relief}"
            )
        if len(eligible) != 1:
            raise RuntimeError(
                "GW-015 refuses to guess between multiple simultaneously applicable degradation "
                f"resources: capability={current_analysis_id} eligible={eligible}"
            )
        return DegradationRequest(trigger="resource_limit", resource=eligible[0])

    def run(self) -> MissionAdaptiveResult:
        artifact_path, _compile_result = self._mission_dna_artifact()
        registry = load_compact_registry(artifact_path)
        mission, catalog, goal, payload = self._load_inputs()
        if registry.materialized_count != 0:
            raise RuntimeError("GW-015 Compact DNA materialized code before mission resolution")

        regular_packages = [
            package for package in registry.providers_for("edge_analysis")
            if self.resolver._regular_candidate(package)
        ]
        degradation_ladders: dict[str, DegradationLadder] = {}
        for package in regular_packages:
            spec = package.meta.degradation
            if spec is None or spec.level != "full":
                raise RuntimeError(
                    "GW-015 requires every regular mission analysis to declare a FULL degradation "
                    f"entry path to SAFE_STATE: {package.meta.id}"
                )
            degradation_ladders[package.meta.id] = DegradationLadder.from_registry(
                registry,
                start_capability=package.meta.id,
            )
        if registry.materialized_count != 0:
            raise RuntimeError("GW-015 degradation validation materialized executable code")

        cycles: list[MissionCycle] = []
        current_analysis_id: str | None = None
        active_degradation_ladder: DegradationLadder | None = None

        for snapshot in mission.snapshots:
            before_resolution = registry.materialized_ids
            resolution = self.resolver.resolve(
                registry=registry,
                catalog=catalog,
                profile=snapshot.profile,
                goal=goal,
            )
            after_resolution = registry.materialized_ids
            if after_resolution != before_resolution:
                raise RuntimeError("GW-015 resolver materialized executable code before G* selection")

            degradation_event: DegradationEvent | None = None
            if resolution.selected_capability is not None:
                if current_analysis_id is not None:
                    current_spec = registry.get(current_analysis_id).meta.degradation
                    if current_spec is not None and current_spec.level in {"degraded", "fallback", "minimal", "safe_state"}:
                        raise RuntimeError(
                            "GW-015 does not introduce upward recovery from a GW-006 degradation tier; "
                            "a future recovery policy requires a separate architecture decision"
                        )
                selected_id = resolution.selected_capability
                selected_budget = next(
                    item for item in resolution.evaluations if item.capability_id == selected_id
                )
                mode: Literal["re_resolve", "degradation"] = "re_resolve"
            else:
                if current_analysis_id is None:
                    raise RuntimeError("GW-015 mission has no feasible initial Gestalt")
                current = registry.get(current_analysis_id)
                current_spec = current.meta.degradation
                if current_spec is None:
                    raise RuntimeError(
                        f"GW-015 current mission analysis has no declared degradation path: {current_analysis_id}"
                    )
                if current_spec.level == "full":
                    active_degradation_ladder = degradation_ladders.get(current_analysis_id)
                if active_degradation_ladder is None:
                    raise RuntimeError(
                        "GW-015 entered a degradation tier without an active MetaLayer ladder"
                    )
                request = self._derive_degradation_request(
                    registry=registry,
                    catalog=catalog,
                    profile=snapshot.profile,
                    goal=goal,
                    current_analysis_id=current_analysis_id,
                )
                step = active_degradation_ladder.step(current, request=request)
                target_eval = self.resolver.evaluate_specific(
                    registry=registry,
                    catalog=catalog,
                    profile=snapshot.profile,
                    goal=goal,
                    analysis_id=step.target.meta.id,
                )
                if not target_eval.feasible:
                    raise RuntimeError(
                        "GW-015 next declared degradation tier does not satisfy the current whole-Gestalt budget: "
                        f"{step.target.meta.id} reasons={target_eval.rejection_reasons}"
                    )
                selected_id = step.target.meta.id
                selected_budget = target_eval
                mode = "degradation"
                degradation_event = DegradationEvent(
                    cycle=snapshot.cycle,
                    trigger=step.trigger,
                    resource=step.resource,
                    source_capability=step.source.meta.id,
                    target_capability=step.target.meta.id,
                    source_level=step.source_level,
                    target_level=step.target_level,
                )

            state_event: StateMigrationEvent | None = None
            reconfiguration: MissionReconfigurationEvent | None = None
            if current_analysis_id is not None and selected_id != current_analysis_id:
                source = registry.get(current_analysis_id)
                target = registry.get(selected_id)
                state_event = self.state_migration.migrate(
                    cycle=snapshot.cycle,
                    source=source,
                    target=target,
                )
                reconfiguration = MissionReconfigurationEvent(
                    cycle=snapshot.cycle,
                    trigger=snapshot.event,
                    previous_analysis=current_analysis_id,
                    new_analysis=selected_id,
                    mode=mode,
                )

            gestalt = self.composer.compose(
                registry=registry,
                selected_analysis_id=selected_id,
            )
            context = {
                "input_bytes": payload,
                "gpu_available": snapshot.profile.gpu_available,
                "network_available": snapshot.profile.network_available,
            }
            execution = self.executor.run(gestalt, context)
            EdgeDemonstrator._validate_runtime_goal_constraints(goal, execution)
            if not isinstance(execution.output, dict):
                raise RuntimeError("GW-015 runtime did not produce a receipt")
            if execution.output.get("sha256") != hashlib.sha256(payload).hexdigest():
                raise RuntimeError("GW-015 payload identity drifted across mission adaptation")
            if int(execution.output.get("cycles_completed", -1)) != snapshot.cycle:
                raise RuntimeError("GW-015 canonical mission state was not preserved across reconfiguration")

            cycles.append(
                MissionCycle(
                    cycle=snapshot.cycle,
                    event=snapshot.event,
                    observation_class=snapshot.observation_class,
                    snapshot_fingerprint=snapshot.fingerprint,
                    profile=snapshot.profile,
                    resolution=resolution,
                    selected_analysis=selected_id,
                    selected_budget=selected_budget,
                    execution=execution,
                    reconfiguration_event=reconfiguration,
                    state_migration_event=state_event,
                    degradation_event=degradation_event,
                    materialized_before_resolution=before_resolution,
                    materialized_after_resolution=after_resolution,
                    materialized_after_execution=registry.materialized_ids,
                )
            )
            current_analysis_id = selected_id

        result = MissionAdaptiveResult(
            schema=MISSION_SCHEMA,
            mission_id=mission.mission_id,
            mission_fingerprint=mission.fingerprint,
            goal_sha256=goal_sha256(goal),
            input_sha256=hashlib.sha256(payload).hexdigest(),
            compact_dna_fingerprint=registry.fingerprint,
            compact_registry_sha256=registry.source_registry_sha256,
            compact_capability_count=registry.capability_count,
            budget_catalog_fingerprint=catalog.fingerprint,
            cycles=tuple(cycles),
            decision_fingerprint="",
        )
        decision_fingerprint = canonical_sha256(result.decision_payload())
        return MissionAdaptiveResult(
            schema=result.schema,
            mission_id=result.mission_id,
            mission_fingerprint=result.mission_fingerprint,
            goal_sha256=result.goal_sha256,
            input_sha256=result.input_sha256,
            compact_dna_fingerprint=result.compact_dna_fingerprint,
            compact_registry_sha256=result.compact_registry_sha256,
            compact_capability_count=result.compact_capability_count,
            budget_catalog_fingerprint=result.budget_catalog_fingerprint,
            cycles=result.cycles,
            decision_fingerprint=decision_fingerprint,
        )


def write_mission_result(result: MissionAdaptiveResult, path: str | Path) -> None:
    Path(path).write_text(json.dumps(result.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
