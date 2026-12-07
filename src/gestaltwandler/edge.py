from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
import yaml

from .compact_dna import CompactDNACompiler, CompactCapabilityRegistry, load_compact_registry, meta_sha256
from .experience import canonical_sha256, goal_sha256
from .goal_model import GoalModel
from .runtime_executor import ExecutionResult, RuntimeExecutor
from .typed_composition import TypedPipeline


EDGE_SCHEMA = "gestaltwandler.edge_demonstrator.v2"
EDGE_DECISION_SCHEMA = "gestaltwandler.edge_decision.v2"


class EdgeHardwareProfile(BaseModel):
    """Explicit GW-014 Edge budget envelope.

    Budgets are demonstrator planning inputs, not measurements of the host running
    this Python process. They model the target deployment class described by the
    Master Project's Edge phase.
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    ram_budget_mb: float = Field(gt=0)
    storage_budget_mb: float = Field(gt=0)
    cpu_budget_units: float = Field(gt=0)
    energy_budget_j: float = Field(gt=0)
    gpu_available: bool
    network_available: bool
    offline_required: bool


class EdgeCapabilityBudget(BaseModel):
    """Domain-side suitability envelope bound to one exact Capability MetaLayer."""

    model_config = ConfigDict(extra="forbid")

    capability_id: str = Field(min_length=1)
    capability_meta_sha256: str
    ram_peak_mb: float = Field(gt=0)
    resident_storage_mb: float = Field(gt=0)
    cpu_units: float = Field(gt=0)
    energy_j: float = Field(gt=0)
    requires_gpu: bool = False
    requires_network: bool = False
    expected_quality_estimate: float | None = Field(default=None, ge=0.0, le=1.0)

    @field_validator("capability_meta_sha256")
    @classmethod
    def valid_sha256(cls, value: str) -> str:
        normalized = value.lower()
        if len(normalized) != 64 or any(ch not in "0123456789abcdef" for ch in normalized):
            raise ValueError("capability_meta_sha256 must be SHA-256 hex")
        return normalized


class EdgeBudgetCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    schema_id: Literal["gestaltwandler.edge_budget_catalog.v2"] = Field(alias="schema")
    entries: list[EdgeCapabilityBudget] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_capabilities(self) -> "EdgeBudgetCatalog":
        ids = [item.capability_id for item in self.entries]
        if len(ids) != len(set(ids)):
            raise ValueError("Edge budget catalog capability ids must be unique")
        return self

    @classmethod
    def from_yaml(cls, path: str | Path) -> "EdgeBudgetCatalog":
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        return cls.model_validate(raw)

    @property
    def by_capability(self) -> dict[str, EdgeCapabilityBudget]:
        return {item.capability_id: item for item in self.entries}

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))


@dataclass(frozen=True, slots=True)
class EdgeCandidateEvaluation:
    capability_id: str
    feasible: bool
    rejection_reasons: tuple[str, ...]
    quality_estimate: float | None
    ram_peak_mb: float
    resident_storage_mb: float
    cpu_units: float
    energy_j: float
    requires_gpu: bool
    requires_network: bool
    score: float | None


@dataclass(frozen=True, slots=True)
class EdgeSelection:
    profile_id: str
    selected_capability: str
    evaluations: tuple[EdgeCandidateEvaluation, ...]
    fingerprint: str


@dataclass(frozen=True, slots=True)
class EdgeGestalt:
    source_id: str
    analysis_id: str
    sink_id: str
    pipeline: TypedPipeline

    @property
    def capability_ids(self) -> tuple[str, ...]:
        return self.pipeline.capability_ids


@dataclass(frozen=True, slots=True)
class EdgeProfileRun:
    profile: EdgeHardwareProfile
    selection: EdgeSelection
    execution: ExecutionResult
    materialized_before_execution: tuple[str, ...]
    materialized_after_execution: tuple[str, ...]

    @property
    def receipt(self) -> dict:
        if not isinstance(self.execution.output, dict):
            raise TypeError("GW-014 edge sink did not return a mapping receipt")
        return dict(self.execution.output)


@dataclass(frozen=True, slots=True)
class EdgeDemonstrationResult:
    schema: str
    goal_sha256: str
    input_sha256: str
    compact_dna_fingerprint: str
    compact_registry_sha256: str
    compact_capability_count: int
    budget_catalog_fingerprint: str
    high: EdgeProfileRun
    low: EdgeProfileRun
    decision_fingerprint: str = ""

    def decision_payload(self) -> dict:
        return {
            "schema": EDGE_DECISION_SCHEMA,
            "goal_sha256": self.goal_sha256,
            "input_sha256": self.input_sha256,
            "compact_dna_fingerprint": self.compact_dna_fingerprint,
            "compact_registry_sha256": self.compact_registry_sha256,
            "budget_catalog_fingerprint": self.budget_catalog_fingerprint,
            "profiles": [
                {
                    "profile": run.profile.model_dump(mode="json"),
                    "selection_fingerprint": run.selection.fingerprint,
                    "selected": run.selection.selected_capability,
                    "gestalt": list(run.execution.gestalt),
                    "receipt": run.receipt,
                }
                for run in (self.high, self.low)
            ],
        }

    def to_dict(self) -> dict:
        def run_dict(run: EdgeProfileRun) -> dict:
            return {
                "profile": run.profile.model_dump(mode="json"),
                "selection": {
                    "selected_capability": run.selection.selected_capability,
                    "fingerprint": run.selection.fingerprint,
                    "evaluations": [asdict(item) for item in run.selection.evaluations],
                },
                "gestalt": list(run.execution.gestalt),
                "receipt": run.receipt,
                "materialized_before_execution": list(run.materialized_before_execution),
                "materialized_after_execution": list(run.materialized_after_execution),
            }
        return {
            "schema": self.schema,
            "goal_sha256": self.goal_sha256,
            "input_sha256": self.input_sha256,
            "compact_dna_fingerprint": self.compact_dna_fingerprint,
            "compact_registry_sha256": self.compact_registry_sha256,
            "compact_capability_count": self.compact_capability_count,
            "budget_catalog_fingerprint": self.budget_catalog_fingerprint,
            "high": run_dict(self.high),
            "low": run_dict(self.low),
            "decision_fingerprint": self.decision_fingerprint,
        }


class EdgeResolver:
    """Metadata-only hard filtering + deterministic ranking for GW-014.

    The richer Edge budget envelope deliberately stays in the domain adapter. It
    is bound to the exact compiled Capability MetaLayer and may not drift from it.
    """

    @staticmethod
    def _minimum_quality(goal: GoalModel) -> float:
        quality = goal.constraints.get("quality", {})
        return float(quality.get("minimum", 0.0))

    @staticmethod
    def _goal_requires_offline(goal: GoalModel) -> bool:
        execution = goal.constraints.get("execution", {})
        return bool(execution.get("offline", False))

    @staticmethod
    def _validate_supported_goal(goal: GoalModel) -> None:
        outcome_types = [item.type for item in goal.outcomes]
        if outcome_types != ["edge_analysis_completed"]:
            raise RuntimeError(
                "GW-014 EdgeResolver supports exactly the edge_analysis_completed outcome; "
                f"received {outcome_types}"
            )

    @staticmethod
    def _aggregate_gestalt_budget(stages: list[EdgeCapabilityBudget]) -> dict[str, float | bool]:
        """Aggregate the sequential three-stage Edge Gestalt.

        Semantics are explicit for the GW-014 reference pipeline:
        - RAM is peak stage RAM (stages execute sequentially; each estimate is inclusive).
        - resident storage is additive because all selected implementations are materialized.
        - CPU is peak stage CPU for the sequential pipeline.
        - energy is additive per complete pipeline execution.
        - hardware/network requirements are the OR across all stages.
        """
        return {
            "ram_peak_mb": max(item.ram_peak_mb for item in stages),
            "resident_storage_mb": sum(item.resident_storage_mb for item in stages),
            "cpu_units": max(item.cpu_units for item in stages),
            "energy_j": sum(item.energy_j for item in stages),
            "requires_gpu": any(item.requires_gpu for item in stages),
            "requires_network": any(item.requires_network for item in stages),
        }

    @staticmethod
    def _bound_budget(package, catalog_map: dict[str, EdgeCapabilityBudget]) -> EdgeCapabilityBudget:
        budget = catalog_map.get(package.meta.id)
        if budget is None:
            raise RuntimeError(f"Missing Edge budget profile for {package.meta.id}")
        actual_meta_hash = meta_sha256(package.meta)
        if actual_meta_hash != budget.capability_meta_sha256:
            raise RuntimeError(
                f"Edge budget/meta binding drift for {package.meta.id}: "
                f"catalog={budget.capability_meta_sha256} actual={actual_meta_hash}"
            )
        return budget

    def resolve(
        self,
        *,
        registry: CompactCapabilityRegistry,
        catalog: EdgeBudgetCatalog,
        profile: EdgeHardwareProfile,
        goal: GoalModel,
    ) -> EdgeSelection:
        self._validate_supported_goal(goal)
        candidates = registry.providers_for("edge_analysis")
        if not candidates:
            raise RuntimeError("GW-014 registry has no edge_analysis provider")
        sources = registry.providers_for("edge_payload")
        sinks = registry.providers_for("edge_result_stored")
        if len(sources) != 1 or len(sinks) != 1:
            raise RuntimeError("GW-014 requires exactly one Edge source and result sink")
        catalog_map = catalog.by_capability
        source_budget = self._bound_budget(sources[0], catalog_map)
        sink_budget = self._bound_budget(sinks[0], catalog_map)
        evaluations: list[EdgeCandidateEvaluation] = []
        for package in sorted(candidates, key=lambda item: item.meta.id):
            analysis_budget = self._bound_budget(package, catalog_map)
            total = self._aggregate_gestalt_budget([source_budget, analysis_budget, sink_budget])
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
            effective_offline_required = profile.offline_required or self._goal_requires_offline(goal)
            if effective_offline_required and total["requires_network"]:
                reasons.append("offline_policy_violation")
            feasible = not reasons
            score = None
            if feasible:
                # The sidecar quality value is a NON-AUTHORITATIVE planning estimate.
                # It may rank already-feasible candidates but may not satisfy the
                # Goal's hard quality constraint; that is checked as a runtime
                # postcondition below.
                quality_estimate = analysis_budget.expected_quality_estimate or 0.0
                pressure = (
                    float(total["ram_peak_mb"]) / profile.ram_budget_mb
                    + float(total["resident_storage_mb"]) / profile.storage_budget_mb
                    + float(total["cpu_units"]) / profile.cpu_budget_units
                    + float(total["energy_j"]) / profile.energy_budget_j
                )
                score = round(quality_estimate * 100.0 - pressure, 9)
            evaluations.append(
                EdgeCandidateEvaluation(
                    capability_id=package.meta.id,
                    feasible=feasible,
                    rejection_reasons=tuple(sorted(reasons)),
                    quality_estimate=analysis_budget.expected_quality_estimate,
                    ram_peak_mb=float(total["ram_peak_mb"]),
                    resident_storage_mb=float(total["resident_storage_mb"]),
                    cpu_units=float(total["cpu_units"]),
                    energy_j=float(total["energy_j"]),
                    requires_gpu=bool(total["requires_gpu"]),
                    requires_network=bool(total["requires_network"]),
                    score=score,
                )
            )
        feasible = [item for item in evaluations if item.feasible]
        if not feasible:
            raise RuntimeError(f"No Edge capability satisfies profile {profile.id}")
        winner = sorted(feasible, key=lambda item: (-float(item.score), item.capability_id))[0]
        payload = {
            "schema": "gestaltwandler.edge_selection.v1",
            "profile": profile.model_dump(mode="json"),
            "goal_sha256": goal_sha256(goal),
            "goal_offline_required": self._goal_requires_offline(goal),
            "catalog_fingerprint": catalog.fingerprint,
            "registry_sha256": registry.source_registry_sha256,
            "selected": winner.capability_id,
            "evaluations": [asdict(item) for item in evaluations],
        }
        return EdgeSelection(
            profile_id=profile.id,
            selected_capability=winner.capability_id,
            evaluations=tuple(evaluations),
            fingerprint=canonical_sha256(payload),
        )


class EdgeComposer:
    def compose(
        self,
        *,
        registry: CompactCapabilityRegistry,
        selected_analysis_id: str,
    ) -> EdgeGestalt:
        sources = registry.providers_for("edge_payload")
        sinks = registry.providers_for("edge_result_stored")
        if len(sources) != 1 or len(sinks) != 1:
            raise RuntimeError("GW-014 requires exactly one Edge source and result sink")
        source = sources[0]
        analysis = registry.get(selected_analysis_id)
        sink = sinks[0]
        pipeline = source >> analysis >> sink
        return EdgeGestalt(
            source_id=source.meta.id,
            analysis_id=analysis.meta.id,
            sink_id=sink.meta.id,
            pipeline=pipeline,
        )


class EdgeDemonstrator:
    """GW-014 same-goal/same-DNA Edge morph across two target hardware profiles."""

    def __init__(self, project_root: str | Path) -> None:
        self.root = Path(project_root).resolve()
        self.edge_dir = self.root / "config" / "edge_capabilities"
        self.edge_config_dir = self.root / "config" / "edge"
        self.data_dir = self.root / "data" / "edge"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.resolver = EdgeResolver()
        self.composer = EdgeComposer()
        self.executor = RuntimeExecutor()

    def compile_edge_dna(self):
        output = self.data_dir / "edge_registry.gwdna"
        result = CompactDNACompiler().compile((self.edge_dir,), output, source_root=self.root)
        return output, result

    def _profiles(self) -> tuple[EdgeHardwareProfile, EdgeHardwareProfile]:
        raw = yaml.safe_load((self.edge_config_dir / "hardware_profiles.yaml").read_text(encoding="utf-8"))
        if raw.get("schema") != "gestaltwandler.edge_hardware_profiles.v1":
            raise ValueError("Unsupported GW-014 hardware profile schema")
        items = {item["id"]: EdgeHardwareProfile.model_validate(item) for item in raw.get("profiles", [])}
        return items["edge.high"], items["edge.low"]

    @staticmethod
    def _validate_runtime_goal_constraints(goal: GoalModel, execution: ExecutionResult) -> None:
        if not isinstance(execution.output, dict):
            raise RuntimeError("GW-014 cannot validate runtime quality without a result receipt")
        minimum_quality = EdgeResolver._minimum_quality(goal)
        if minimum_quality <= 0.0:
            return
        observed = execution.output.get("quality")
        if observed is None:
            raise RuntimeError("GW-014 runtime result did not provide an observed reference quality")
        if float(observed) < minimum_quality:
            raise RuntimeError(
                f"GW-014 runtime quality postcondition failed: observed={float(observed):.6f} "
                f"required={minimum_quality:.6f}"
            )

    def _run_profile(
        self,
        *,
        artifact_path: Path,
        profile: EdgeHardwareProfile,
        catalog: EdgeBudgetCatalog,
        goal: GoalModel,
        payload: bytes,
    ) -> EdgeProfileRun:
        registry = load_compact_registry(artifact_path)
        selection = self.resolver.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal)
        gestalt = self.composer.compose(registry=registry, selected_analysis_id=selection.selected_capability)
        before = registry.materialized_ids
        if before:
            raise RuntimeError("GW-014 candidate resolution/composition loaded executable code before execution")
        execution = self.executor.run(
            gestalt,
            {
                "input_bytes": payload,
                "gpu_available": profile.gpu_available,
                "network_available": profile.network_available,
            },
        )
        self._validate_runtime_goal_constraints(goal, execution)
        return EdgeProfileRun(
            profile=profile,
            selection=selection,
            execution=execution,
            materialized_before_execution=before,
            materialized_after_execution=registry.materialized_ids,
        )

    def run(self) -> EdgeDemonstrationResult:
        artifact_path, compile_result = self.compile_edge_dna()
        goal = GoalModel.from_yaml(self.edge_config_dir / "goal.yaml")
        catalog = EdgeBudgetCatalog.from_yaml(self.edge_config_dir / "capability_budgets.yaml")
        high, low = self._profiles()
        payload = (self.root / "data" / "input" / "sample.txt").read_bytes()
        high_run = self._run_profile(
            artifact_path=artifact_path,
            profile=high,
            catalog=catalog,
            goal=goal,
            payload=payload,
        )
        low_run = self._run_profile(
            artifact_path=artifact_path,
            profile=low,
            catalog=catalog,
            goal=goal,
            payload=payload,
        )
        if high_run.selection.selected_capability == low_run.selection.selected_capability:
            raise RuntimeError("GW-014 did not morph across Edge hardware profiles")
        staged = EdgeDemonstrationResult(
            schema=EDGE_SCHEMA,
            goal_sha256=goal_sha256(goal),
            input_sha256=hashlib.sha256(payload).hexdigest(),
            compact_dna_fingerprint=compile_result.fingerprint,
            compact_registry_sha256=compile_result.source_registry_sha256,
            compact_capability_count=compile_result.capability_count,
            budget_catalog_fingerprint=catalog.fingerprint,
            high=high_run,
            low=low_run,
        )
        return replace(staged, decision_fingerprint=canonical_sha256(staged.decision_payload()))


def write_edge_result(result: EdgeDemonstrationResult, path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return target
