from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
import yaml

from .compact_dna import CompactDNACompiler, CompactCapabilityRegistry, load_compact_registry, meta_sha256
from .degradation import DegradationEvent, DegradationLadder, DegradationRequest, LEVEL_ORDER
from .edge import EdgeBudgetCatalog, EdgeCandidateEvaluation, EdgeComposer, EdgeDemonstrator, EdgeHardwareProfile
from .experience import canonical_sha256, goal_sha256
from .goal_model import GoalModel
from .mission import MissionReference, MissionResolution, MissionResolver
from .runtime_executor import ExecutionResult, RuntimeExecutor
from .state_migration import StateMigrationEvent, StateMigrationManager


RECOVERY_POLICY_SCHEMA = "gestaltwandler.recovery_policy_catalog.v1"
RECOVERY_RESULT_SCHEMA = "gestaltwandler.recovery_hysteresis_runtime.v1"
RECOVERY_DECISION_SCHEMA = "gestaltwandler.recovery_hysteresis_decision.v1"
ResourceDimension = Literal["cpu", "storage"]


class RecoveryPolicyEntry(BaseModel):
    """Exact-artifact-bound one-step upward recovery policy.

    GW-016 intentionally keeps this as a separate runtime policy layer instead of
    silently changing the frozen CapabilityMeta contract.  The entry is bound to
    the complete source and target MetaLayer hashes and may authorize only one
    explicitly named adjacent upward transition.
    """

    model_config = ConfigDict(extra="forbid")

    source_capability: str = Field(min_length=1)
    source_meta_sha256: str = Field(min_length=64, max_length=64)
    target_capability: str = Field(min_length=1)
    target_meta_sha256: str = Field(min_length=64, max_length=64)
    resource: ResourceDimension
    exit_headroom_ratio: float = Field(gt=0.0, lt=1.0)
    stable_cycles: int = Field(ge=2)
    cooldown_cycles: int = Field(ge=1)
    estimated_transition_cost_units: float = Field(ge=0.0)
    max_transition_cost_units: float = Field(ge=0.0)

    @field_validator("source_meta_sha256", "target_meta_sha256")
    @classmethod
    def validate_sha(cls, value: str) -> str:
        if any(ch not in "0123456789abcdef" for ch in value):
            raise ValueError("recovery MetaLayer hashes must be lowercase SHA-256 hex")
        return value

    @model_validator(mode="after")
    def transition_cost_is_bounded(self) -> "RecoveryPolicyEntry":
        if self.estimated_transition_cost_units > self.max_transition_cost_units:
            raise ValueError("recovery transition estimate exceeds policy maximum")
        return self


class RecoveryPolicyCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    schema_id: Literal[RECOVERY_POLICY_SCHEMA] = Field(alias="schema")
    entries: list[RecoveryPolicyEntry] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_sources(self) -> "RecoveryPolicyCatalog":
        sources = [entry.source_capability for entry in self.entries]
        if len(sources) != len(set(sources)):
            raise ValueError("GW-016 permits exactly one recovery policy per source tier")
        return self

    @classmethod
    def from_yaml(cls, path: str | Path) -> "RecoveryPolicyCatalog":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))

    @property
    def by_source(self) -> dict[str, RecoveryPolicyEntry]:
        return {entry.source_capability: entry for entry in self.entries}

    def validate_against_registry(self, registry: CompactCapabilityRegistry) -> None:
        for entry in self.entries:
            source = registry.get(entry.source_capability)
            target = registry.get(entry.target_capability)
            if meta_sha256(source.meta) != entry.source_meta_sha256:
                raise RuntimeError(f"GW-016 recovery source MetaLayer drift: {entry.source_capability}")
            if meta_sha256(target.meta) != entry.target_meta_sha256:
                raise RuntimeError(f"GW-016 recovery target MetaLayer drift: {entry.target_capability}")
            _validate_recovery_edge(source, target, registry=registry, policy_resource=entry.resource)


@dataclass(frozen=True, slots=True)
class RecoveryAssessment:
    cycle: int
    source_capability: str
    target_capability: str
    resource: ResourceDimension
    target_feasible: bool
    headroom_ratio: float
    required_headroom_ratio: float
    stable_count: int
    required_stable_cycles: int
    cooldown_elapsed_cycles: int
    required_cooldown_cycles: int
    transition_cost_units: float
    max_transition_cost_units: float
    recovery_allowed: bool
    reason: str


@dataclass(frozen=True, slots=True)
class RecoveryEvent:
    cycle: int
    source_capability: str
    target_capability: str
    source_level: str
    target_level: str
    resource: ResourceDimension
    headroom_ratio: float
    stable_cycles: int
    cooldown_elapsed_cycles: int
    transition_cost_units: float


class RecoveryController:
    """Hysteresis gate for one-level upward recovery.

    Resource stability and transition cooldown are separate gates.  A target must
    already satisfy all current whole-Gestalt hard budgets, then exceed the named
    resource budget by the policy headroom margin for N consecutive cycles.  A
    recovery transition may never skip a degradation level.
    """

    def __init__(self, policy: RecoveryPolicyCatalog) -> None:
        self.policy = policy
        self._streaks: dict[str, int] = {}
        self._last_transition_cycle: int | None = None

    def note_transition(self, cycle: int) -> None:
        self._last_transition_cycle = cycle
        self._streaks.clear()

    def reset_source(self, source_capability: str) -> None:
        self._streaks[source_capability] = 0

    def assess(
        self,
        *,
        cycle: int,
        current_id: str,
        target_eval: EdgeCandidateEvaluation,
        profile: EdgeHardwareProfile,
    ) -> RecoveryAssessment | None:
        entry = self.policy.by_source.get(current_id)
        if entry is None:
            return None
        if entry.resource == "cpu":
            budget = profile.cpu_budget_units
            usage = target_eval.cpu_units
        else:
            budget = float(profile.storage_budget_mb)
            usage = target_eval.resident_storage_mb
        headroom = 0.0 if budget <= 0 else max(0.0, (budget - usage) / budget)
        resource_stable = target_eval.feasible and headroom >= entry.exit_headroom_ratio
        if resource_stable:
            self._streaks[current_id] = self._streaks.get(current_id, 0) + 1
        else:
            self._streaks[current_id] = 0
        stable_count = self._streaks[current_id]

        if self._last_transition_cycle is None:
            cooldown_elapsed = 10**9
        else:
            cooldown_elapsed = cycle - self._last_transition_cycle
        cooldown_ok = cooldown_elapsed > entry.cooldown_cycles
        stable_ok = stable_count >= entry.stable_cycles
        cost_ok = entry.estimated_transition_cost_units <= entry.max_transition_cost_units
        allowed = resource_stable and stable_ok and cooldown_ok and cost_ok

        if not target_eval.feasible:
            reason = "target_not_feasible"
        elif headroom < entry.exit_headroom_ratio:
            reason = "hysteresis_headroom_not_reached"
        elif not stable_ok:
            reason = "stability_window_not_reached"
        elif not cooldown_ok:
            reason = "transition_cooldown_active"
        elif not cost_ok:
            reason = "transition_cost_exceeded"
        else:
            reason = "recovery_allowed"

        return RecoveryAssessment(
            cycle=cycle,
            source_capability=current_id,
            target_capability=entry.target_capability,
            resource=entry.resource,
            target_feasible=target_eval.feasible,
            headroom_ratio=round(headroom, 9),
            required_headroom_ratio=entry.exit_headroom_ratio,
            stable_count=stable_count,
            required_stable_cycles=entry.stable_cycles,
            cooldown_elapsed_cycles=cooldown_elapsed,
            required_cooldown_cycles=entry.cooldown_cycles,
            transition_cost_units=entry.estimated_transition_cost_units,
            max_transition_cost_units=entry.max_transition_cost_units,
            recovery_allowed=allowed,
            reason=reason,
        )


@dataclass(frozen=True, slots=True)
class RecoveryMissionCycle:
    cycle: int
    event: str
    observation_class: str
    profile: EdgeHardwareProfile
    resolution: MissionResolution
    selected_analysis: str
    selected_budget: EdgeCandidateEvaluation
    execution: ExecutionResult
    degradation_event: DegradationEvent | None
    recovery_assessment: RecoveryAssessment | None
    recovery_event: RecoveryEvent | None
    state_migration_event: StateMigrationEvent | None
    materialized_before_resolution: tuple[str, ...]
    materialized_after_resolution: tuple[str, ...]
    materialized_after_execution: tuple[str, ...]

    @property
    def receipt(self) -> dict:
        if not isinstance(self.execution.output, dict):
            raise TypeError("GW-016 recovery sink did not return a mapping receipt")
        return dict(self.execution.output)


@dataclass(frozen=True, slots=True)
class RecoveryMissionResult:
    schema: str
    mission_id: str
    mission_fingerprint: str
    goal_sha256: str
    input_sha256: str
    compact_dna_fingerprint: str
    compact_registry_sha256: str
    recovery_policy_fingerprint: str
    budget_catalog_fingerprint: str
    cycles: tuple[RecoveryMissionCycle, ...]
    decision_fingerprint: str

    def decision_payload(self) -> dict:
        return {
            "schema": RECOVERY_DECISION_SCHEMA,
            "mission_id": self.mission_id,
            "mission_fingerprint": self.mission_fingerprint,
            "goal_sha256": self.goal_sha256,
            "input_sha256": self.input_sha256,
            "compact_dna_fingerprint": self.compact_dna_fingerprint,
            "compact_registry_sha256": self.compact_registry_sha256,
            "recovery_policy_fingerprint": self.recovery_policy_fingerprint,
            "budget_catalog_fingerprint": self.budget_catalog_fingerprint,
            "cycles": [
                {
                    "cycle": c.cycle,
                    "event": c.event,
                    "profile": c.profile.model_dump(mode="json"),
                    "resolution_fingerprint": c.resolution.fingerprint,
                    "selected_analysis": c.selected_analysis,
                    "selected_budget": asdict(c.selected_budget),
                    "receipt": c.receipt,
                    "degradation": None if c.degradation_event is None else asdict(c.degradation_event),
                    "recovery_assessment": None if c.recovery_assessment is None else asdict(c.recovery_assessment),
                    "recovery": None if c.recovery_event is None else asdict(c.recovery_event),
                    "state_migration": None if c.state_migration_event is None else {
                        "source": c.state_migration_event.source_capability,
                        "target": c.state_migration_event.target_capability,
                        "exported_type": c.state_migration_event.exported_type,
                        "imported_type": c.state_migration_event.imported_type,
                        "transformer_id": c.state_migration_event.transformer_id,
                        "state_digest": c.state_migration_event.state_digest,
                    },
                }
                for c in self.cycles
            ],
        }

    def to_dict(self) -> dict:
        payload = self.decision_payload()
        payload["schema"] = self.schema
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


def _validate_recovery_edge(source, target, *, registry, policy_resource: ResourceDimension) -> None:
    source_spec = source.meta.degradation
    target_spec = target.meta.degradation
    if source_spec is None or target_spec is None:
        raise RuntimeError("GW-016 recovery requires both tiers to belong to a degradation ladder")
    source_index = LEVEL_ORDER.index(source_spec.level)
    if source_index == 0:
        raise RuntimeError("GW-016 FULL has no upward recovery edge")
    if target_spec.level != LEVEL_ORDER[source_index - 1]:
        raise RuntimeError(
            f"GW-016 recovery may move only one adjacent level upward: {source_spec.level}->{target_spec.level}"
        )
    if target_spec.next_capability != source.meta.id:
        raise RuntimeError(
            f"GW-016 recovery target {target.meta.id} is not the declared parent of {source.meta.id}"
        )
    # Recovery is the inverse of an already-authoritative degradation edge.  The
    # sidecar may define hysteresis thresholds, but it may not invent a different
    # resource meaning from the target tier's frozen MetaLayer relief contract.
    if policy_resource not in target_spec.resource_relief:
        raise RuntimeError(
            "GW-016 recovery resource is not authorized by the inverse degradation MetaLayer: "
            f"target={target.meta.id} resource={policy_resource} "
            f"declared_relief={target_spec.resource_relief}"
        )
    for attr in ("kind", "provides", "requires", "input_ports", "output_ports", "context_inputs"):
        if getattr(source.meta, attr) != getattr(target.meta, attr):
            raise RuntimeError(f"GW-016 recovery changes frozen stage contract field: {attr}")
    missing = sorted(set(source.meta.invariants) - set(target.meta.invariants))
    if missing:
        raise RuntimeError(f"GW-016 recovery would weaken hard invariants: {missing}")
    _validate_recovery_state_path(source, target, registry=registry)


def _validate_recovery_state_path(source, target, *, registry) -> None:
    """Preflight a canonical-state route without materializing executable code.

    GW-005 already enforces the route again during the real migration.  GW-016
    adds this metadata-only preflight so an approved recovery edge cannot wait
    until a live mission transition to discover that its state is not portable.
    """
    source_state = source.meta.state
    target_state = target.meta.state
    if source_state is None or target_state is None:
        raise RuntimeError("GW-016 recovery requires canonical state contracts on both tiers")
    if len(source_state.exports) != 1:
        raise RuntimeError("GW-016 recovery source must declare exactly one canonical state export")
    if not target_state.imports:
        raise RuntimeError("GW-016 recovery target must declare at least one canonical state import")

    exported_type = source_state.exports[0]
    if exported_type in target_state.imports:
        # Identical semantic state type must also mean identical structural payload
        # schema; otherwise the type name would hide an incompatible representation.
        if source_state.schemas[exported_type] != target_state.schemas[exported_type]:
            raise RuntimeError(
                f"GW-016 recovery canonical state schema drift for shared type {exported_type}"
            )
        return

    routes: list[tuple[str, str]] = []
    for package in registry.all():
        meta = package.meta
        if meta.kind != "state_transformer":
            continue
        if len(meta.input_ports) != 1 or len(meta.output_ports) != 1:
            continue
        if meta.input_ports[0].type != exported_type:
            continue
        if meta.output_ports[0].type not in target_state.imports:
            continue
        if meta.input_ports[0].runtime != "mapping" or meta.output_ports[0].runtime != "mapping":
            continue
        routes.append((meta.id, meta.output_ports[0].type))
    if not routes:
        raise RuntimeError(
            f"GW-016 recovery has no declared canonical state path: "
            f"{source.meta.id}({exported_type}) -> {target.meta.id}({target_state.imports})"
        )
    if len(routes) > 1:
        raise RuntimeError(
            f"GW-016 recovery has ambiguous canonical state paths: "
            f"{source.meta.id} -> {target.meta.id}: {routes}"
        )


class RecoveryMissionRuntime:
    """GW-016 controlled upward recovery with hysteresis over the GW-015 runtime."""

    def __init__(self, project_root: str | Path, *, compact_artifact: str | Path | None = None) -> None:
        self.root = Path(project_root).resolve()
        self.capability_dir = self.root / "config" / "mission_capabilities"
        self.config_dir = self.root / "config" / "recovery"
        self.data_dir = self.root / "data" / "recovery"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.compact_artifact = None if compact_artifact is None else Path(compact_artifact)
        if self.compact_artifact is not None and not self.compact_artifact.is_absolute():
            self.compact_artifact = (self.root / self.compact_artifact).resolve()
        self.resolver = MissionResolver()
        self.composer = EdgeComposer()
        self.executor = RuntimeExecutor()
        self.state_migration = StateMigrationManager()

    def _artifact(self) -> Path:
        if self.compact_artifact is not None:
            if not self.compact_artifact.is_file():
                raise FileNotFoundError(self.compact_artifact)
            return self.compact_artifact
        output = self.data_dir / "recovery_registry.gwdna"
        CompactDNACompiler().compile((self.capability_dir,), output, source_root=self.root)
        return output

    def _load_inputs(self):
        mission = MissionReference.from_yaml(self.config_dir / "reference_mission.yaml")
        catalog = EdgeBudgetCatalog.from_yaml(self.config_dir / "capability_budgets.yaml")
        goal = GoalModel.from_yaml(self.config_dir / "goal.yaml")
        policy = RecoveryPolicyCatalog.from_yaml(self.config_dir / "recovery_policy.yaml")
        payload = (self.root / "data" / "input" / "sample.txt").read_bytes()
        return mission, catalog, goal, policy, payload

    def _derive_degradation_request(self, *, registry, catalog, profile, goal, current_analysis_id):
        current = registry.get(current_analysis_id)
        spec = current.meta.degradation
        if spec is None or spec.level == "safe_state" or "resource_limit" not in spec.when:
            raise RuntimeError(f"GW-016 cannot degrade current tier: {current_analysis_id}")
        current_eval = self.resolver.evaluate_specific(
            registry=registry, catalog=catalog, profile=profile, goal=goal, analysis_id=current_analysis_id
        )
        rejection_by_resource = {"cpu": "cpu_budget_exceeded", "storage": "storage_budget_exceeded"}
        eligible = [r for r in spec.resource_relief if rejection_by_resource[r] in current_eval.rejection_reasons]
        if len(eligible) != 1:
            raise RuntimeError(
                "GW-016 refuses ambiguous or unsupported degradation relief: "
                f"capability={current_analysis_id} eligible={eligible} reasons={current_eval.rejection_reasons}"
            )
        return DegradationRequest(trigger="resource_limit", resource=eligible[0])

    def run(self) -> RecoveryMissionResult:
        artifact = self._artifact()
        registry = load_compact_registry(artifact)
        mission, catalog, goal, policy, payload = self._load_inputs()
        if registry.materialized_count != 0:
            raise RuntimeError("GW-016 materialized code before planning")
        policy.validate_against_registry(registry)
        if registry.materialized_count != 0:
            raise RuntimeError("GW-016 recovery policy validation materialized executable code")
        controller = RecoveryController(policy)

        regular = [p for p in registry.providers_for("edge_analysis") if self.resolver._regular_candidate(p)]
        ladders: dict[str, DegradationLadder] = {}
        for package in regular:
            ladders[package.meta.id] = DegradationLadder.from_registry(registry, start_capability=package.meta.id)
        if registry.materialized_count != 0:
            raise RuntimeError("GW-016 ladder validation materialized executable code")

        cycles: list[RecoveryMissionCycle] = []
        current_id: str | None = None
        active_ladder: DegradationLadder | None = None

        for snapshot in mission.snapshots:
            before = registry.materialized_ids
            resolution = self.resolver.resolve(
                registry=registry, catalog=catalog, profile=snapshot.profile, goal=goal
            )
            after_resolution = registry.materialized_ids
            if after_resolution != before:
                raise RuntimeError("GW-016 resolver materialized executable code")

            degradation_event = None
            recovery_assessment = None
            recovery_event = None
            state_event = None

            if current_id is None:
                if resolution.selected_capability is None:
                    raise RuntimeError("GW-016 has no feasible initial Gestalt")
                selected_id = resolution.selected_capability
                selected_budget = next(x for x in resolution.evaluations if x.capability_id == selected_id)
            else:
                current_pkg = registry.get(current_id)
                current_spec = current_pkg.meta.degradation
                current_eval = self.resolver.evaluate_specific(
                    registry=registry, catalog=catalog, profile=snapshot.profile, goal=goal, analysis_id=current_id
                )
                if current_spec is not None and current_spec.level != "full":
                    if not current_eval.feasible:
                        if current_spec.level == "safe_state":
                            raise RuntimeError("GW-016 SAFE_STATE no longer satisfies the deployment envelope")
                        if active_ladder is None:
                            raise RuntimeError("GW-016 degraded without active ladder")
                        request = self._derive_degradation_request(
                            registry=registry, catalog=catalog, profile=snapshot.profile, goal=goal,
                            current_analysis_id=current_id,
                        )
                        step = active_ladder.step(current_pkg, request=request)
                        target_eval = self.resolver.evaluate_specific(
                            registry=registry, catalog=catalog, profile=snapshot.profile, goal=goal,
                            analysis_id=step.target.meta.id,
                        )
                        if not target_eval.feasible:
                            raise RuntimeError(f"GW-016 next degradation tier infeasible: {step.target.meta.id}")
                        selected_id = step.target.meta.id
                        selected_budget = target_eval
                        degradation_event = DegradationEvent(
                            cycle=snapshot.cycle,
                            trigger=step.trigger,
                            resource=step.resource,
                            source_capability=step.source.meta.id,
                            target_capability=step.target.meta.id,
                            source_level=step.source_level,
                            target_level=step.target_level,
                        )
                    else:
                        entry = policy.by_source.get(current_id)
                        if entry is None:
                            selected_id = current_id
                            selected_budget = current_eval
                        else:
                            target_eval = self.resolver.evaluate_specific(
                                registry=registry, catalog=catalog, profile=snapshot.profile, goal=goal,
                                analysis_id=entry.target_capability,
                            )
                            recovery_assessment = controller.assess(
                                cycle=snapshot.cycle,
                                current_id=current_id,
                                target_eval=target_eval,
                                profile=snapshot.profile,
                            )
                            if recovery_assessment is not None and recovery_assessment.recovery_allowed:
                                selected_id = entry.target_capability
                                selected_budget = target_eval
                                source_level = current_spec.level
                                target_level = registry.get(selected_id).meta.degradation.level
                                recovery_event = RecoveryEvent(
                                    cycle=snapshot.cycle,
                                    source_capability=current_id,
                                    target_capability=selected_id,
                                    source_level=source_level,
                                    target_level=target_level,
                                    resource=entry.resource,
                                    headroom_ratio=recovery_assessment.headroom_ratio,
                                    stable_cycles=recovery_assessment.stable_count,
                                    cooldown_elapsed_cycles=recovery_assessment.cooldown_elapsed_cycles,
                                    transition_cost_units=entry.estimated_transition_cost_units,
                                )
                            else:
                                selected_id = current_id
                                selected_budget = current_eval
                else:
                    if resolution.selected_capability is not None:
                        selected_id = resolution.selected_capability
                        selected_budget = next(x for x in resolution.evaluations if x.capability_id == selected_id)
                    else:
                        if current_spec is None or current_spec.level != "full":
                            raise RuntimeError(f"GW-016 current regular tier has no FULL ladder entry: {current_id}")
                        active_ladder = ladders[current_id]
                        request = self._derive_degradation_request(
                            registry=registry, catalog=catalog, profile=snapshot.profile, goal=goal,
                            current_analysis_id=current_id,
                        )
                        step = active_ladder.step(current_pkg, request=request)
                        target_eval = self.resolver.evaluate_specific(
                            registry=registry, catalog=catalog, profile=snapshot.profile, goal=goal,
                            analysis_id=step.target.meta.id,
                        )
                        if not target_eval.feasible:
                            raise RuntimeError(f"GW-016 first degradation tier infeasible: {step.target.meta.id}")
                        selected_id = step.target.meta.id
                        selected_budget = target_eval
                        degradation_event = DegradationEvent(
                            cycle=snapshot.cycle, trigger=step.trigger, resource=step.resource,
                            source_capability=step.source.meta.id, target_capability=step.target.meta.id,
                            source_level=step.source_level, target_level=step.target_level,
                        )

            if current_id is not None and selected_id != current_id:
                state_event = self.state_migration.migrate(
                    cycle=snapshot.cycle, source=registry.get(current_id), target=registry.get(selected_id)
                )
                controller.note_transition(snapshot.cycle)
                if registry.get(selected_id).meta.degradation is not None and registry.get(selected_id).meta.degradation.level == "full":
                    active_ladder = ladders.get(selected_id)
            elif current_id is None:
                selected_spec = registry.get(selected_id).meta.degradation
                if selected_spec is not None and selected_spec.level == "full":
                    active_ladder = ladders.get(selected_id)

            gestalt = self.composer.compose(registry=registry, selected_analysis_id=selected_id)
            execution = self.executor.run(
                gestalt,
                {
                    "input_bytes": payload,
                    "gpu_available": snapshot.profile.gpu_available,
                    "network_available": snapshot.profile.network_available,
                },
            )
            EdgeDemonstrator._validate_runtime_goal_constraints(goal, execution)
            if not isinstance(execution.output, dict):
                raise RuntimeError("GW-016 runtime did not produce a receipt")
            if execution.output.get("sha256") != hashlib.sha256(payload).hexdigest():
                raise RuntimeError("GW-016 payload identity drift")
            if int(execution.output.get("cycles_completed", -1)) != snapshot.cycle:
                raise RuntimeError("GW-016 state migration did not preserve cycle state")

            cycles.append(
                RecoveryMissionCycle(
                    cycle=snapshot.cycle,
                    event=snapshot.event,
                    observation_class=snapshot.observation_class,
                    profile=snapshot.profile,
                    resolution=resolution,
                    selected_analysis=selected_id,
                    selected_budget=selected_budget,
                    execution=execution,
                    degradation_event=degradation_event,
                    recovery_assessment=recovery_assessment,
                    recovery_event=recovery_event,
                    state_migration_event=state_event,
                    materialized_before_resolution=before,
                    materialized_after_resolution=after_resolution,
                    materialized_after_execution=registry.materialized_ids,
                )
            )
            current_id = selected_id

        result = RecoveryMissionResult(
            schema=RECOVERY_RESULT_SCHEMA,
            mission_id=mission.mission_id,
            mission_fingerprint=mission.fingerprint,
            goal_sha256=goal_sha256(goal),
            input_sha256=hashlib.sha256(payload).hexdigest(),
            compact_dna_fingerprint=registry.fingerprint,
            compact_registry_sha256=registry.source_registry_sha256,
            recovery_policy_fingerprint=policy.fingerprint,
            budget_catalog_fingerprint=catalog.fingerprint,
            cycles=tuple(cycles),
            decision_fingerprint="",
        )
        return replace(result, decision_fingerprint=canonical_sha256(result.decision_payload()))


def write_recovery_result(result: RecoveryMissionResult, path: str | Path) -> None:
    Path(path).write_text(json.dumps(result.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
