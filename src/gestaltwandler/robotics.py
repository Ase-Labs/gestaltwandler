from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Literal
import json
import yaml

from pydantic import BaseModel, ConfigDict, Field

from .bootstrap import load_registry
from .capability_gap import CapabilityGapDetector, RequirementCatalogSpec, registry_sha256
from .compact_dna import CompactDNACompiler, CompactCapabilityRegistry, load_compact_registry
from .degradation import DegradationEvent, DegradationLadder, DegradationRequest
from .experience import (
    CapabilityExperienceObservation,
    ExperienceRecord,
    ExperienceScope,
    ExperienceStore,
    canonical_sha256,
    full_meta_sha256,
)
from .genesis import (
    CapabilityAssimilator,
    GenesisPlanner,
    GenesisQualifier,
    ReferenceTerrainGenesisBackend,
    load_verified_gap,
    verify_gap_context,
    write_json as write_genesis_json,
)
from .goal_model import GoalModel
from .qualification_authority import (
    FixedAuthorityClock,
    QualificationAuthorityPolicy,
    QualificationAuthorityResolver,
    QualificationAuthorityStore,
    QualificationEvaluationContext,
    QualificationRevocationRegistry,
    QualificationScope,
)
from .runtime_executor import ExecutionResult, RuntimeExecutor
from .state_migration import StateMigrationEvent, StateMigrationManager
from .situation_model import SituationModel
from .typed_composition import FallbackStage, TypedPipeline


ROBOTICS_SCHEMA = "gestaltwandler.robotics_demonstrator.v1"
ROBOTICS_DECISION_SCHEMA = "gestaltwandler.robotics_decision.v1"


class RoboticsSituation(BaseModel):
    """GW-013 domain snapshot layered above the frozen generic SituationModel.

    This demonstrator type does not change GW-004's frozen SituationModel. It is a
    robot-domain adapter that supplies the hardware/environment fields already
    named by the Master Project's robotics scenario.
    """

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    battery_percent: float = Field(ge=0.0, le=100.0)
    lidar_available: bool
    low_light: bool
    communication_available: bool
    cpu_available: Literal["high", "medium", "low", "critical"] = "high"
    target_distance_m: float = Field(gt=0.0, default=12.0)
    obstacle_distance_m: float = Field(gt=0.0, default=4.0)

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json"))

    def execution_context(self) -> dict:
        return {
            "battery_percent": self.battery_percent,
            "lidar_available": self.lidar_available,
            "low_light": self.low_light,
            "communication_available": self.communication_available,
            "target_distance_m": self.target_distance_m,
            "obstacle_distance_m": self.obstacle_distance_m,
        }




@dataclass(frozen=True, slots=True)
class RoboticsCandidates:
    source_id: str
    perception_primary_id: str
    perception_replacement_id: str
    nominal_navigation_id: str
    low_power_navigation_id: str
    sink_id: str


class RoboticsResolver:
    """Metadata-only GW-013 resolver for the fixed robotics mission topology."""

    def resolve(self, registry: CompactCapabilityRegistry) -> RoboticsCandidates:
        sources = registry.providers_for("robot_sensor_snapshot")
        perceptions = registry.providers_for("robot_perception")
        navigations = registry.providers_for("robot_motion_command")
        sinks = registry.providers_for("motion_applied")
        if len(sources) != 1 or len(sinks) != 1:
            raise RuntimeError("GW-013 robotics registry requires exactly one sensor source and motor sink")
        primaries = [item for item in perceptions if item.meta.fallback is not None]
        if len(primaries) != 1:
            raise RuntimeError("GW-013 requires exactly one declared primary perception fallback policy")
        primary = primaries[0]
        replacement_id = primary.meta.fallback.capability
        if replacement_id not in {item.meta.id for item in perceptions}:
            raise RuntimeError("GW-013 perception fallback replacement is absent from Registry")
        nominal = [item for item in navigations if item.meta.degradation is None]
        low_power_full = [
            item for item in navigations
            if item.meta.degradation is not None and item.meta.degradation.level == "full"
        ]
        if len(nominal) != 1 or len(low_power_full) != 1:
            raise RuntimeError("GW-013 requires one nominal and one FULL low-power navigation candidate")
        return RoboticsCandidates(
            source_id=sources[0].meta.id,
            perception_primary_id=primary.meta.id,
            perception_replacement_id=replacement_id,
            nominal_navigation_id=nominal[0].meta.id,
            low_power_navigation_id=low_power_full[0].meta.id,
            sink_id=sinks[0].meta.id,
        )


@dataclass(frozen=True, slots=True)
class RoboticsGestalt:
    source_id: str
    perception_stage: FallbackStage
    navigation_id: str
    sink_id: str
    pipeline: TypedPipeline

    @property
    def capability_ids(self) -> tuple[str, ...]:
        return self.pipeline.capability_ids


@dataclass(frozen=True, slots=True)
class RoboticsReconfigurationEvent:
    cycle: int
    trigger: str
    previous_navigation: str
    new_navigation: str
    reason: str


@dataclass(frozen=True, slots=True)
class RoboticsCycle:
    cycle: int
    situation: RoboticsSituation
    navigation_capability: str
    execution: ExecutionResult
    replanned: bool = False
    reconfiguration_event: RoboticsReconfigurationEvent | None = None
    state_migration_event: StateMigrationEvent | None = None
    degradation_event: DegradationEvent | None = None
    experience_fingerprint: str | None = None
    materialized_after_cycle: tuple[str, ...] = ()

    @property
    def fallback_trigger(self) -> str | None:
        return self.execution.fallback_events[0].trigger if self.execution.fallback_events else None

    @property
    def motor_receipt(self) -> dict:
        if not isinstance(self.execution.output, dict):
            raise TypeError("GW-013 robot cycle did not return a motor receipt")
        return dict(self.execution.output)


@dataclass(frozen=True, slots=True)
class TerrainPreflightEvidence:
    base_gap_status: str
    base_gap_reason: str
    base_gap_fingerprint: str
    genesis_specification_fingerprint: str
    genesis_work_order_fingerprint: str
    qualification_fingerprint: str
    assimilation_fingerprint: str
    authority_status: str
    authority_fingerprint: str
    authority_grants: tuple[str, ...]
    terrain_result: dict


@dataclass(frozen=True, slots=True)
class RoboticsDemonstrationResult:
    schema: str
    compact_dna_fingerprint: str
    compact_registry_sha256: str
    compact_capability_count: int
    compact_materialized_initial: int
    compact_materialized_after_metadata_lookup: int
    terrain_preflight: TerrainPreflightEvidence
    cycles: tuple[RoboticsCycle, ...]
    experience_scope: dict
    experience_scope_sha256: str
    experience_records: int
    materialized_final: tuple[str, ...]
    decision_fingerprint: str = ""

    def decision_payload(self) -> dict:
        return {
            "schema": ROBOTICS_DECISION_SCHEMA,
            "compact_dna_fingerprint": self.compact_dna_fingerprint,
            "compact_registry_sha256": self.compact_registry_sha256,
            "terrain": {
                "base_gap_status": self.terrain_preflight.base_gap_status,
                "base_gap_reason": self.terrain_preflight.base_gap_reason,
                "base_gap_fingerprint": self.terrain_preflight.base_gap_fingerprint,
                "genesis_specification_fingerprint": self.terrain_preflight.genesis_specification_fingerprint,
                "genesis_work_order_fingerprint": self.terrain_preflight.genesis_work_order_fingerprint,
                "qualification_fingerprint": self.terrain_preflight.qualification_fingerprint,
                "assimilation_fingerprint": self.terrain_preflight.assimilation_fingerprint,
                "authority_status": self.terrain_preflight.authority_status,
                "authority_fingerprint": self.terrain_preflight.authority_fingerprint,
                "authority_grants": list(self.terrain_preflight.authority_grants),
                "terrain_result": self.terrain_preflight.terrain_result,
            },
            "experience_scope": self.experience_scope,
            "experience_scope_sha256": self.experience_scope_sha256,
            "cycles": [
                {
                    "cycle": cycle.cycle,
                    "scenario": cycle.situation.name,
                    "situation_sha256": cycle.situation.fingerprint,
                    "navigation": cycle.navigation_capability,
                    "replanned": cycle.replanned,
                    "executed_gestalt": list(cycle.execution.gestalt),
                    "fallback_trigger": cycle.fallback_trigger,
                    "motor_receipt": cycle.motor_receipt,
                    "reconfiguration": (
                        None
                        if cycle.reconfiguration_event is None
                        else asdict(cycle.reconfiguration_event)
                    ),
                    "state_migration": (
                        None
                        if cycle.state_migration_event is None
                        else {
                            "source_capability": cycle.state_migration_event.source_capability,
                            "target_capability": cycle.state_migration_event.target_capability,
                            "exported_type": cycle.state_migration_event.exported_type,
                            "imported_type": cycle.state_migration_event.imported_type,
                            "transformer_id": cycle.state_migration_event.transformer_id,
                            "state_digest": cycle.state_migration_event.state_digest,
                        }
                    ),
                    "degradation": (
                        None
                        if cycle.degradation_event is None
                        else asdict(cycle.degradation_event)
                    ),
                    "materialized_after_cycle": list(cycle.materialized_after_cycle),
                }
                for cycle in self.cycles
            ],
        }

    def to_dict(self) -> dict:
        return {
            "schema": self.schema,
            "compact_dna_fingerprint": self.compact_dna_fingerprint,
            "compact_registry_sha256": self.compact_registry_sha256,
            "compact_capability_count": self.compact_capability_count,
            "compact_materialized_initial": self.compact_materialized_initial,
            "compact_materialized_after_metadata_lookup": self.compact_materialized_after_metadata_lookup,
            "terrain_preflight": asdict(self.terrain_preflight),
            "cycles": [
                {
                    "cycle": cycle.cycle,
                    "situation": cycle.situation.model_dump(mode="json"),
                    "situation_sha256": cycle.situation.fingerprint,
                    "navigation_capability": cycle.navigation_capability,
                    "replanned": cycle.replanned,
                    "gestalt": list(cycle.execution.gestalt),
                    "fallback_events": [asdict(item) for item in cycle.execution.fallback_events],
                    "motor_receipt": cycle.motor_receipt,
                    "reconfiguration_event": None if cycle.reconfiguration_event is None else asdict(cycle.reconfiguration_event),
                    "state_migration_event": None if cycle.state_migration_event is None else {
                        "cycle": cycle.state_migration_event.cycle,
                        "source_capability": cycle.state_migration_event.source_capability,
                        "target_capability": cycle.state_migration_event.target_capability,
                        "exported_type": cycle.state_migration_event.exported_type,
                        "imported_type": cycle.state_migration_event.imported_type,
                        "transformer_id": cycle.state_migration_event.transformer_id,
                        "state_digest": cycle.state_migration_event.state_digest,
                    },
                    "degradation_event": None if cycle.degradation_event is None else asdict(cycle.degradation_event),
                    "experience_fingerprint": cycle.experience_fingerprint,
                    "materialized_after_cycle": list(cycle.materialized_after_cycle),
                }
                for cycle in self.cycles
            ],
            "experience_scope": self.experience_scope,
            "experience_scope_sha256": self.experience_scope_sha256,
            "experience_records": self.experience_records,
            "materialized_final": list(self.materialized_final),
            "decision_fingerprint": self.decision_fingerprint,
        }


class RoboticsComposer:
    """Deterministic GW-013 domain adapter using frozen Capability contracts.

    Battery is interpreted only here, in the demonstrator. It does not alter the
    generic GW-001 cost model or silently add a new global ResourceModel field.
    """

    LOW_ENERGY_THRESHOLD = 20.0

    def select_navigation(
        self, situation: RoboticsSituation, candidates: RoboticsCandidates
    ) -> str:
        if situation.battery_percent < self.LOW_ENERGY_THRESHOLD:
            return candidates.low_power_navigation_id
        return candidates.nominal_navigation_id

    def compose(
        self,
        *,
        registry: CompactCapabilityRegistry,
        candidates: RoboticsCandidates,
        situation: RoboticsSituation,
        navigation_id: str | None = None,
    ) -> RoboticsGestalt:
        source = registry.get(candidates.source_id)
        lidar = registry.get(candidates.perception_primary_id)
        stereo = registry.get(candidates.perception_replacement_id)
        sink = registry.get(candidates.sink_id)
        fallback = lidar.meta.fallback
        if fallback is None or fallback.capability != stereo.meta.id:
            raise RuntimeError("GW-013 LiDAR fallback policy is missing or drifted")
        perception_stage = lidar.fallback_to(stereo, when=fallback.when)
        chosen_id = navigation_id or self.select_navigation(situation, candidates)
        navigation = registry.get(chosen_id)
        pipeline = source >> perception_stage >> navigation >> sink
        return RoboticsGestalt(
            source_id=source.meta.id,
            perception_stage=perception_stage,
            navigation_id=navigation.meta.id,
            sink_id=sink.meta.id,
            pipeline=pipeline,
        )


class RoboticsDemonstrator:
    """GW-013 integrated closed-world robot mission demonstration.

    This class composes existing frozen mechanisms rather than rewriting them:
    - GW-003 local fallback in perception,
    - GW-004-style situation-driven whole-Gestalt selection at cycle boundaries,
    - GW-005 state migration between navigation modes,
    - GW-006 MetaLayer-authoritative degradation,
    - GW-008/009 gap + Genesis for terrain classification,
    - GW-010 scoped Experience recording,
    - GW-011 Qualification Authority for hard suitability claims,
    - GW-012 Compact DNA with deferred executable loading.
    """

    def __init__(self, project_root: str | Path) -> None:
        self.root = Path(project_root).resolve()
        self.robot_manifest_dir = self.root / "config" / "robotics_capabilities"
        self.data_dir = self.root / "data" / "robotics"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.executor = RuntimeExecutor()
        self.resolver = RoboticsResolver()
        self.composer = RoboticsComposer()
        self.state_migration = StateMigrationManager()

    def compile_robot_dna(self) -> tuple[Path, object]:
        output = self.data_dir / "robotics_registry.gwdna"
        result = CompactDNACompiler().compile(
            (self.robot_manifest_dir,),
            output,
            source_root=self.root,
        )
        return output, result

    def _terrain_preflight(self) -> TerrainPreflightEvidence:
        base_registry = load_registry(self.root / "config" / "capabilities")
        goal = GoalModel.from_yaml(self.root / "config" / "goals" / "terrain_assessed.yaml")
        situation = SituationModel.from_yaml(
            self.root / "config" / "situations" / "gap_cpu_only_offline.yaml"
        )
        catalog = RequirementCatalogSpec.from_yaml(
            self.root / "config" / "requirements" / "outcome_requirements.yaml"
        )

        detector = CapabilityGapDetector()
        gap_analysis = detector.analyze(
            goal=goal,
            situation=situation,
            registry=base_registry,
            catalog=catalog,
        )
        if gap_analysis.status != "gap" or len(gap_analysis.gaps) != 1:
            raise RuntimeError("GW-013 terrain preflight expected one explicit capability gap")
        gap = gap_analysis.gaps[0]
        if not (
            gap.reason == "no_provider"
            and gap.resolution_class == "capability_missing"
            and gap.genesis_eligible is True
        ):
            raise RuntimeError("GW-013 terrain gap is not Genesis-eligible under GW-008 freeze")

        gap_path = self.data_dir / "terrain_capability_gap.json"
        gap_path.write_text(gap_analysis.to_json(indent=2) + "\n", encoding="utf-8")
        envelope = load_verified_gap(gap_path)
        verify_gap_context(
            envelope,
            goal=goal,
            situation=situation,
            registry=base_registry,
            catalog=catalog,
        )
        specification, work_order = GenesisPlanner().plan(envelope)
        candidate = ReferenceTerrainGenesisBackend().materialize(
            specification,
            work_order,
            project_root=self.root,
        )
        candidate = GenesisQualifier().qualify(candidate)
        receipt = CapabilityAssimilator().assimilate(
            candidate,
            gap=envelope,
            registry=base_registry,
            goal=goal,
            situation=situation,
            catalog=catalog,
        )
        if candidate.qualification is None:
            raise RuntimeError("GW-013 Genesis candidate lost qualification evidence")

        write_genesis_json(specification, self.data_dir / "terrain_genesis_specification.json")
        write_genesis_json(work_order, self.data_dir / "terrain_genesis_work_order.json")
        write_genesis_json(candidate.qualification, self.data_dir / "terrain_qualification_evidence.json")
        write_genesis_json(receipt, self.data_dir / "terrain_assimilation_receipt.json")

        policy = QualificationAuthorityPolicy.from_yaml(
            self.root / "config" / "qualification" / "authority_policy.yaml"
        )
        store = QualificationAuthorityStore.from_json(
            self.root / "config" / "qualification" / "authority_grants.json"
        )
        revocations = QualificationRevocationRegistry.from_json(
            self.root / "config" / "qualification" / "revocations.json"
        )
        context = QualificationEvaluationContext(
            execution_profile="pure_python_closed_world_v1",
            qualification_scope=QualificationScope(
                workload_class="terrain.rgb.synthetic_reference.v1",
                environment_class="local.closed_world_python.v1",
            ),
        )
        authority = QualificationAuthorityResolver(
            clock=FixedAuthorityClock("2026-08-13T05:46:00Z")
        ).resolve(
            goal=goal,
            situation=situation,
            registry=base_registry,
            catalog=catalog,
            policy=policy,
            store=store,
            revocations=revocations,
            context=context,
        )
        if authority.status != "satisfied":
            raise RuntimeError("GW-013 terrain qualification did not become resolver-authoritative")
        grants = tuple(
            grant
            for item in authority.satisfied
            if item.requirement_id == "terrain_classification"
            for grant in item.grant_fingerprints
        )
        image = (self.root / "data" / "genesis" / "terrain_vegetation.ppm").read_bytes()
        terrain_result = candidate.package.execute(image, {})
        if not isinstance(terrain_result, dict):
            raise RuntimeError("GW-013 terrain classifier returned invalid result")

        (self.data_dir / "terrain_authority_resolution.json").write_text(
            json.dumps(authority.to_dict(), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        return TerrainPreflightEvidence(
            base_gap_status=gap_analysis.status,
            base_gap_reason=gap.reason,
            base_gap_fingerprint=gap_analysis.fingerprint,
            genesis_specification_fingerprint=specification.fingerprint,
            genesis_work_order_fingerprint=work_order.fingerprint,
            qualification_fingerprint=candidate.qualification.fingerprint,
            assimilation_fingerprint=receipt.fingerprint,
            authority_status=authority.status,
            authority_fingerprint=authority.fingerprint,
            authority_grants=grants,
            terrain_result=dict(terrain_result),
        )

    def _load_mission_scenarios(self) -> tuple[tuple[RoboticsSituation, ...], tuple[RoboticsSituation, ...]]:
        path = self.root / "config" / "robotics" / "reference_mission.yaml"
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if raw.get("schema") != "gestaltwandler.robotics_reference_mission.v1":
            raise ValueError("Unsupported GW-013 robotics reference mission schema")
        scenarios = tuple(RoboticsSituation.model_validate(item) for item in raw.get("scenarios", []))
        degradation = tuple(
            RoboticsSituation.model_validate(item) for item in raw.get("degradation_scenarios", [])
        )
        if len(scenarios) != 5 or len(degradation) != 4:
            raise ValueError("GW-013 reference mission requires five base and four degradation scenarios")
        if any(item.cpu_available != "critical" for item in degradation):
            raise ValueError("GW-013 degradation scenarios must declare critical CPU availability")
        return scenarios, degradation

    def _record_experience(
        self,
        *,
        store: ExperienceStore,
        scope: ExperienceScope,
        registry: CompactCapabilityRegistry,
        cycle: int,
        situation: RoboticsSituation,
        gestalt: RoboticsGestalt,
        execution: ExecutionResult,
    ) -> str:
        observations: list[CapabilityExperienceObservation] = []
        for stage in execution.stage_observations:
            package = registry.get(stage.executed_capability_id)
            observations.append(
                CapabilityExperienceObservation(
                    capability_id=package.meta.id,
                    capability_version=package.meta.version,
                    code_sha256=package.meta.code_sha256,
                    meta_sha256=full_meta_sha256(package),
                    stage_index=stage.stage_index,
                    duration_ns=stage.duration_ns,
                    input_bytes=stage.input_bytes,
                    output_bytes=stage.output_bytes,
                    storage_factor=None,
                    quality=None,
                )
            )
        record = ExperienceRecord(
            run_id=f"gw013-robot-cycle-{cycle:02d}",
            goal_sha256=canonical_sha256({"outcome": "robot_mission_operational"}),
            situation_sha256=situation.fingerprint,
            registry_sha256=registry_sha256(registry),
            scope=scope,
            gestalt=list(gestalt.capability_ids),
            observations=observations,
            success=True,
            outcome={"motor_receipt": execution.output},
        ).with_fingerprint()
        store.append(record)
        return record.fingerprint

    def run(self) -> RoboticsDemonstrationResult:
        terrain = self._terrain_preflight()
        artifact_path, compile_result = self.compile_robot_dna()
        registry = load_compact_registry(artifact_path)
        initial_materialized = registry.materialized_count

        # Full robot candidate resolution is metadata-only under the GW-012.1 freeze.
        candidates = self.resolver.resolve(registry)
        after_metadata = registry.materialized_count
        if initial_materialized != 0 or after_metadata != 0:
            raise RuntimeError("GW-013 violated deferred executable loading before G* execution")

        scope = ExperienceScope(
            workload_class="robotics.reference_mission.v1",
            environment_class="closed_world.robot_sim.v1",
        )
        experience_root = self.data_dir / "experience_store"
        if experience_root.exists():
            for item in sorted(experience_root.rglob("*"), reverse=True):
                if item.is_file():
                    item.unlink()
                elif item.is_dir():
                    item.rmdir()
        store = ExperienceStore(experience_root)

        cycles: list[RoboticsCycle] = []
        current_navigation = None
        current_gestalt: RoboticsGestalt | None = None
        previous_situation_fingerprint: str | None = None

        reference_scenarios, degradation_situations = self._load_mission_scenarios()
        for cycle_number, situation in enumerate(reference_scenarios, start=1):
            # Preserve the GW-004 freeze in the domain adapter: every real
            # Situation change re-runs resolver + composer. Today the robotics
            # resolver is still metadata/topology-only, so the candidate set is
            # usually identical; later hardware-aware resolution may change it.
            replanned = cycle_number == 1
            if previous_situation_fingerprint is not None and situation.fingerprint != previous_situation_fingerprint:
                candidates = self.resolver.resolve(registry)
                replanned = True
            desired_navigation = self.composer.select_navigation(situation, candidates)
            migration: StateMigrationEvent | None = None
            reconfiguration: RoboticsReconfigurationEvent | None = None
            if current_navigation is not None and desired_navigation != current_navigation:
                previous = registry.get(current_navigation)
                target = registry.get(desired_navigation)
                migration = self.state_migration.migrate(
                    cycle=cycle_number,
                    source=previous,
                    target=target,
                )
                reconfiguration = RoboticsReconfigurationEvent(
                    cycle=cycle_number,
                    trigger="SITUATION_CHANGED",
                    previous_navigation=current_navigation,
                    new_navigation=desired_navigation,
                    reason=(
                        "battery_percent below 20 selects the low-energy navigation Gestalt"
                    ),
                )
            current_gestalt = self.composer.compose(
                registry=registry,
                candidates=candidates,
                situation=situation,
                navigation_id=desired_navigation,
            )
            execution = self.executor.run(current_gestalt, situation.execution_context())
            experience_fp = self._record_experience(
                store=store,
                scope=scope,
                registry=registry,
                cycle=cycle_number,
                situation=situation,
                gestalt=current_gestalt,
                execution=execution,
            )
            cycles.append(
                RoboticsCycle(
                    cycle=cycle_number,
                    situation=situation,
                    navigation_capability=desired_navigation,
                    execution=execution,
                    replanned=replanned,
                    reconfiguration_event=reconfiguration,
                    state_migration_event=migration,
                    experience_fingerprint=experience_fp,
                    materialized_after_cycle=registry.materialized_ids,
                )
            )
            current_navigation = desired_navigation
            previous_situation_fingerprint = situation.fingerprint

        if current_navigation != "robot.navigation.low_power.full":
            raise RuntimeError("GW-013 reference mission did not enter low-power navigation")

        ladder = DegradationLadder.from_registry(
            registry,
            start_capability="robot.navigation.low_power.full",
        )
        current = registry.get(current_navigation)
        for situation in degradation_situations:
            cycle_number = len(cycles) + 1
            replanned = False
            if previous_situation_fingerprint is None or situation.fingerprint != previous_situation_fingerprint:
                candidates = self.resolver.resolve(registry)
                replanned = True
            step = ladder.step(
                current,
                request=DegradationRequest(trigger="resource_limit", resource="cpu"),
            )
            migration = self.state_migration.migrate(
                cycle=cycle_number,
                source=current,
                target=step.target,
            )
            degradation_event = DegradationEvent(
                cycle=cycle_number,
                trigger=step.trigger,
                resource=step.resource,
                source_capability=step.source.meta.id,
                target_capability=step.target.meta.id,
                source_level=step.source_level,
                target_level=step.target_level,
            )
            current = step.target
            current_gestalt = self.composer.compose(
                registry=registry,
                candidates=candidates,
                situation=situation,
                navigation_id=current.meta.id,
            )
            execution = self.executor.run(current_gestalt, situation.execution_context())
            experience_fp = self._record_experience(
                store=store,
                scope=scope,
                registry=registry,
                cycle=cycle_number,
                situation=situation,
                gestalt=current_gestalt,
                execution=execution,
            )
            cycles.append(
                RoboticsCycle(
                    cycle=cycle_number,
                    situation=situation,
                    navigation_capability=current.meta.id,
                    execution=execution,
                    replanned=replanned,
                    state_migration_event=migration,
                    degradation_event=degradation_event,
                    experience_fingerprint=experience_fp,
                    materialized_after_cycle=registry.materialized_ids,
                )
            )
            previous_situation_fingerprint = situation.fingerprint

        staged = RoboticsDemonstrationResult(
            schema=ROBOTICS_SCHEMA,
            compact_dna_fingerprint=registry.fingerprint,
            compact_registry_sha256=registry.source_registry_sha256,
            compact_capability_count=registry.capability_count,
            compact_materialized_initial=initial_materialized,
            compact_materialized_after_metadata_lookup=after_metadata,
            terrain_preflight=terrain,
            cycles=tuple(cycles),
            experience_scope=scope.model_dump(mode="json"),
            experience_scope_sha256=scope.fingerprint,
            experience_records=len(store.records()),
            materialized_final=registry.materialized_ids,
        )
        return replace(
            staged,
            decision_fingerprint=canonical_sha256(staged.decision_payload()),
        )


def write_robotics_result(result: RoboticsDemonstrationResult, path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(result.to_dict(), indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return target
