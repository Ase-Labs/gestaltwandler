from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
import yaml

from .capability_isolation import validate_isolation_evidence
from .compact_dna import CompactCapabilityRegistry, meta_sha256
from .edge import EdgeBudgetCatalog, EdgeCandidateEvaluation, EdgeHardwareProfile
from .experience import canonical_sha256, goal_sha256
from .goal_model import GoalModel
from .mission import MissionResolution, MissionResolver
from .meta_parser import MetaParser


CONTRACT_SCHEMA = "gestaltwandler.gw021_resource_planning_contract.v2"
DECISION_SCHEMA = "gestaltwandler.gw021_resource_planning_decision.v2"
REFERENCE_SCHEMA = "gestaltwandler.gw021_resource_planning_reference.v2"

CapabilityMetric = Literal[
    "materialization_incremental_peak_rss_bytes",
    "execution_wall_time_ns",
    "execution_incremental_peak_rss_bytes",
]
TransitionMetric = Literal[
    "transition_wall_time_ns",
    "transition_incremental_peak_rss_bytes",
]


class EvidenceSourceBinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hardware_identity_sha256: str
    measurement_profile_fingerprint: str
    scope_sha256: str
    structure_fingerprint: str
    evidence_fingerprint: str
    minimum_distinct_runs: int = Field(ge=1)
    percentile_method: Literal["nearest_rank_v1"]
    workload_class: str = Field(min_length=1)
    environment_class: str = Field(min_length=1)
    fixture_sha256: str

    @field_validator(
        "hardware_identity_sha256",
        "measurement_profile_fingerprint",
        "scope_sha256",
        "structure_fingerprint",
        "evidence_fingerprint",
        "fixture_sha256",
    )
    @classmethod
    def sha256_hex(cls, value: str) -> str:
        value = value.lower()
        if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
            raise ValueError("GW-021 evidence source identities must be SHA-256 hex")
        return value


class PlanningApplicationBinding(BaseModel):
    """Exact target scope in which frozen evidence may influence ranking.

    GW-020 measured in fresh worker processes.  GW-021 deliberately transfers
    those observations into a long-lived planning context only as a ranking
    hint, and only for this explicitly bound target workload/hardware/registry
    planning cohort.
    """

    model_config = ConfigDict(extra="forbid")

    workload_class: str = Field(min_length=1)
    environment_class: str = Field(min_length=1)
    fixture_sha256: str
    target_hardware_identity_sha256: str
    registry_sha256: str
    budget_catalog_fingerprint: str
    goal_sha256: str
    profile_ids: tuple[str, ...] = Field(min_length=1)

    @field_validator(
        "fixture_sha256",
        "target_hardware_identity_sha256",
        "registry_sha256",
        "budget_catalog_fingerprint",
        "goal_sha256",
    )
    @classmethod
    def sha256_hex(cls, value: str) -> str:
        value = value.lower()
        if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
            raise ValueError("GW-021 application identities must be SHA-256 hex")
        return value

    @field_validator("profile_ids")
    @classmethod
    def unique_profiles(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if len(value) != len(set(value)):
            raise ValueError("GW-021 application profile ids must be unique")
        return value

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json"))


class PlanningApplicationContext(BaseModel):
    """Caller-declared target context checked against the frozen bridge contract."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    workload_class: str = Field(min_length=1)
    environment_class: str = Field(min_length=1)
    fixture_sha256: str
    target_hardware_identity_sha256: str

    @field_validator("fixture_sha256", "target_hardware_identity_sha256")
    @classmethod
    def sha256_hex(cls, value: str) -> str:
        value = value.lower()
        if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
            raise ValueError("GW-021 planning context identities must be SHA-256 hex")
        return value

    @classmethod
    def from_yaml(cls, path: str | Path) -> "PlanningApplicationContext":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json"))


class TransformerIdentityCatalog:
    """Metadata-only identity catalog for state-transformer artifacts.

    It parses MetaLayer manifests but never imports transformer implementation code.
    Runtime execution remains responsible for the existing code↔meta verification.
    """

    def __init__(self, identities: dict[str, dict[str, str]]) -> None:
        self._identities = dict(identities)

    @classmethod
    def from_manifest_dir(cls, directory: str | Path) -> "TransformerIdentityCatalog":
        identities: dict[str, dict[str, str]] = {}
        for path in sorted(Path(directory).glob("*.yaml")):
            meta = MetaParser.parse_file(path)
            if meta.kind != "state_transformer":
                continue
            identity = {
                "capability_id": meta.id,
                "capability_version": meta.version,
                "code_sha256": meta.code_sha256,
                "meta_sha256": meta_sha256(meta),
            }
            if meta.id in identities:
                raise ValueError(f"duplicate GW-021 transformer identity: {meta.id}")
            identities[meta.id] = identity
        return cls(identities)

    def identity_for(self, capability_id: str) -> dict[str, str] | None:
        identity = self._identities.get(capability_id)
        return None if identity is None else dict(identity)

    @property
    def fingerprint(self) -> str:
        return canonical_sha256({key: self._identities[key] for key in sorted(self._identities)})


class RankingRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_metric: str = Field(min_length=1)
    target_dimension: str = Field(min_length=1)
    percentile: Literal["p95"] = "p95"
    weight: float = Field(gt=0.0, allow_inf_nan=False)
    authority: Literal["ranking_only"] = "ranking_only"

    @model_validator(mode="after")
    def observed_only(self) -> "RankingRule":
        if not self.target_dimension.startswith("observed."):
            raise ValueError("GW-021 ranking-only targets must remain in observed.* dimensions")
        return self


class ResourcePlanningContract(BaseModel):
    """Versioned bridge from frozen GW-020 evidence to ranking-only signals.

    The contract may reorder candidates that already passed the frozen whole-Gestalt
    hard-budget checks.  It may never change feasibility, CapabilityMeta, Safety,
    Qualification Authority, or any declared planning unit such as ram_peak_mb or
    cpu_units.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    schema_id: Literal[CONTRACT_SCHEMA] = Field(alias="schema")
    authority: Literal["ranking_only"]
    policy_id: Literal["gw021.reference_policy_v1"]
    scope_transfer: Literal["fresh_process_to_long_lived_ranking_hint_v1"]
    normalization: Literal["cohort_max_ratio_v1"]
    coverage_policy: Literal["all_feasible_candidates_or_disable_dimension"]
    transition_coverage_policy: Literal["all_changed_candidates_or_disable_transition_dimensions"]
    source: EvidenceSourceBinding
    application: PlanningApplicationBinding
    capability_rules: list[RankingRule] = Field(min_length=1)
    transition_rules: list[RankingRule] = Field(min_length=1)
    may_change_hard_feasibility: Literal[False]
    may_replace_ram_peak_mb: Literal[False]
    may_replace_cpu_units: Literal[False]
    may_replace_transition_cost_units: Literal[False]
    may_change_safety: Literal[False]
    may_change_qualification_authority: Literal[False]

    @model_validator(mode="after")
    def validate_rules(self) -> "ResourcePlanningContract":
        allowed_capability = {
            "materialization_incremental_peak_rss_bytes",
            "execution_wall_time_ns",
            "execution_incremental_peak_rss_bytes",
        }
        allowed_transition = {
            "transition_wall_time_ns",
            "transition_incremental_peak_rss_bytes",
        }
        seen_targets: set[str] = set()
        for rule in self.capability_rules:
            if rule.source_metric not in allowed_capability:
                raise ValueError(f"unsupported GW-021 capability metric: {rule.source_metric}")
            if rule.target_dimension in seen_targets:
                raise ValueError("GW-021 target dimensions must be unique")
            seen_targets.add(rule.target_dimension)
        for rule in self.transition_rules:
            if rule.source_metric not in allowed_transition:
                raise ValueError(f"unsupported GW-021 transition metric: {rule.source_metric}")
            if rule.target_dimension in seen_targets:
                raise ValueError("GW-021 target dimensions must be unique")
            seen_targets.add(rule.target_dimension)
        if self.application.target_hardware_identity_sha256 != self.source.hardware_identity_sha256:
            raise ValueError("GW-021 application hardware must match the frozen evidence hardware")
        if self.application.workload_class != self.source.workload_class:
            raise ValueError("GW-021 application workload must match the frozen evidence workload")
        if self.application.fixture_sha256 != self.source.fixture_sha256:
            raise ValueError("GW-021 application fixture must match the frozen evidence fixture")
        return self

    @classmethod
    def from_yaml(cls, path: str | Path) -> "ResourcePlanningContract":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))


@dataclass(frozen=True, slots=True)
class CapabilityPlanningSignal:
    capability_id: str
    exact_profile_available: bool
    materialization_required: bool
    raw_p95: dict[str, int | None]
    normalized: dict[str, float]
    applied_dimensions: tuple[str, ...]
    penalty: float


@dataclass(frozen=True, slots=True)
class TransitionPlanningSignal:
    source_capability: str
    target_capability: str
    exact_profile_available: bool
    raw_p95: dict[str, int | None]
    normalized: dict[str, float]
    applied_dimensions: tuple[str, ...]
    penalty: float


@dataclass(frozen=True, slots=True)
class ResourcePlanningEvaluation:
    base: EdgeCandidateEvaluation
    capability_signal: CapabilityPlanningSignal
    transition_signal: TransitionPlanningSignal | None
    calibrated_score: float | None


@dataclass(frozen=True, slots=True)
class ResourcePlanningDecision:
    profile_id: str
    profile: dict
    goal_sha256: str
    registry_sha256: str
    budget_catalog_fingerprint: str
    base_resolution_fingerprint: str
    base_selected: str | None
    selected_capability: str | None
    current_analysis: str | None
    materialized_ids: tuple[str, ...]
    capability_dimensions_enabled: bool
    transition_dimensions_enabled: bool
    evaluations: tuple[ResourcePlanningEvaluation, ...]
    contract_fingerprint: str
    source_evidence_fingerprint: str
    application_scope_fingerprint: str
    application_context_fingerprint: str
    transformer_catalog_fingerprint: str | None
    fingerprint: str

    def to_dict(self) -> dict:
        return {
            "schema": DECISION_SCHEMA,
            "profile_id": self.profile_id,
            "profile": self.profile,
            "goal_sha256": self.goal_sha256,
            "registry_sha256": self.registry_sha256,
            "budget_catalog_fingerprint": self.budget_catalog_fingerprint,
            "base_resolution_fingerprint": self.base_resolution_fingerprint,
            "base_selected": self.base_selected,
            "selected_capability": self.selected_capability,
            "current_analysis": self.current_analysis,
            "materialized_ids": list(self.materialized_ids),
            "capability_dimensions_enabled": self.capability_dimensions_enabled,
            "transition_dimensions_enabled": self.transition_dimensions_enabled,
            "contract_fingerprint": self.contract_fingerprint,
            "source_evidence_fingerprint": self.source_evidence_fingerprint,
            "application_scope_fingerprint": self.application_scope_fingerprint,
            "application_context_fingerprint": self.application_context_fingerprint,
            "transformer_catalog_fingerprint": self.transformer_catalog_fingerprint,
            "evaluations": [
                {
                    "base": asdict(item.base),
                    "capability_signal": asdict(item.capability_signal),
                    "transition_signal": None if item.transition_signal is None else asdict(item.transition_signal),
                    "calibrated_score": item.calibrated_score,
                }
                for item in self.evaluations
            ],
            "fingerprint": self.fingerprint,
        }


class IsolationPlanningEvidence:
    """Validated exact-artifact index over the frozen GW-020 Windows evidence."""

    def __init__(self, evidence: dict, contract: ResourcePlanningContract) -> None:
        validation = validate_isolation_evidence(
            evidence,
            minimum_distinct_runs=contract.source.minimum_distinct_runs,
            expected_hardware_identity_sha256=contract.source.hardware_identity_sha256,
            require_windows_working_set=True,
            require_fresh_process_proof=True,
        )
        source = contract.source
        checks = {
            "measurement_profile_fingerprint": validation["measurement_profile_fingerprint"],
            "scope_sha256": validation["scope_sha256"],
            "structure_fingerprint": validation["structure_fingerprint"],
            "evidence_fingerprint": validation["evidence_fingerprint"],
        }
        for field, actual in checks.items():
            expected = getattr(source, field)
            if actual != expected:
                raise ValueError(f"GW-021 frozen evidence binding mismatch: {field}")
        profiles = evidence["profiles"]
        if profiles.get("percentile_method") != source.percentile_method:
            raise ValueError("GW-021 percentile method drift")
        scope = evidence.get("scope", {})
        semantic_scope = {
            "workload_class": source.workload_class,
            "environment_class": source.environment_class,
            "fixture_sha256": source.fixture_sha256,
        }
        for field, expected in semantic_scope.items():
            if scope.get(field) != expected:
                raise ValueError(f"GW-021 frozen evidence semantic scope mismatch: {field}")
        self.contract = contract
        self.evidence = evidence
        self.validation = validation
        self.capabilities = {
            item["artifact"]["capability_id"]: item
            for item in profiles["capability_profiles"]
        }
        self.transitions = {
            (item["source"]["capability_id"], item["target"]["capability_id"]): item
            for item in profiles["transition_profiles"]
        }
        self._frozen_contract_fingerprint = contract.fingerprint
        self._frozen_evidence_fingerprint = validation["evidence_fingerprint"]
        self._frozen_index_fingerprint = self._index_fingerprint()

    def _index_fingerprint(self) -> str:
        transition_items = [
            {"source": source, "target": target, "profile": profile}
            for (source, target), profile in sorted(self.transitions.items())
        ]
        return canonical_sha256({
            "capabilities": {key: self.capabilities[key] for key in sorted(self.capabilities)},
            "transitions": transition_items,
        })

    def preflight_integrity(self) -> None:
        """Revalidate the exact evidence and derived index immediately before use."""
        if self.contract.fingerprint != self._frozen_contract_fingerprint:
            raise RuntimeError("GW-021 planning contract drift after validation")
        try:
            validation = validate_isolation_evidence(
                self.evidence,
                minimum_distinct_runs=self.contract.source.minimum_distinct_runs,
                expected_hardware_identity_sha256=self.contract.source.hardware_identity_sha256,
                require_windows_working_set=True,
                require_fresh_process_proof=True,
            )
        except Exception as exc:
            raise RuntimeError("GW-021 source evidence failed pre-use revalidation") from exc
        if validation["evidence_fingerprint"] != self._frozen_evidence_fingerprint:
            raise RuntimeError("GW-021 source evidence drift after validation")
        if self._index_fingerprint() != self._frozen_index_fingerprint:
            raise RuntimeError("GW-021 planning evidence index drift after validation")

    @classmethod
    def from_files(
        cls,
        evidence_path: str | Path,
        contract_path: str | Path,
    ) -> "IsolationPlanningEvidence":
        contract = ResourcePlanningContract.from_yaml(contract_path)
        evidence = json.loads(Path(evidence_path).read_text(encoding="utf-8"))
        return cls(evidence, contract)

    @staticmethod
    def _artifact_identity(package) -> dict[str, str]:
        return {
            "capability_id": package.meta.id,
            "capability_version": package.meta.version,
            "code_sha256": package.meta.code_sha256,
            "meta_sha256": meta_sha256(package.meta),
        }

    def capability_profile(self, package) -> dict | None:
        profile = self.capabilities.get(package.meta.id)
        if profile is None:
            return None
        if profile["artifact"] != self._artifact_identity(package):
            raise RuntimeError(f"GW-021 capability evidence artifact drift: {package.meta.id}")
        if profile.get("eligible_for_evidence_use") is not True:
            return None
        return profile

    def transition_profile(
        self,
        source_package,
        target_package,
        *,
        transformer_catalog: TransformerIdentityCatalog | None = None,
    ) -> dict | None:
        profile = self.transitions.get((source_package.meta.id, target_package.meta.id))
        if profile is None:
            return None
        if profile["source"] != self._artifact_identity(source_package):
            raise RuntimeError(f"GW-021 transition source evidence artifact drift: {source_package.meta.id}")
        if profile["target"] != self._artifact_identity(target_package):
            raise RuntimeError(f"GW-021 transition target evidence artifact drift: {target_package.meta.id}")
        transformer = profile.get("transformer")
        if transformer is not None:
            if transformer_catalog is None:
                return None
            transformer_id = transformer.get("capability_id")
            actual = transformer_catalog.identity_for(transformer_id)
            if actual is None:
                return None
            if transformer != actual:
                raise RuntimeError(f"GW-021 transition transformer evidence artifact drift: {transformer_id}")
        if profile.get("eligible_for_evidence_use") is not True:
            return None
        return profile


class ResourceAwareMissionResolver:
    """Ranking-only bridge layered *after* the frozen GW-015 hard resolver.

    All hard feasibility is inherited unchanged from MissionResolver.  The bridge
    may only subtract bounded, unitless evidence penalties from the already-feasible
    base scores.  Missing evidence disables an entire dimension for the cohort so
    unknown evidence can never look artificially cheap.
    """

    def __init__(self, planning_evidence: IsolationPlanningEvidence) -> None:
        self.planning_evidence = planning_evidence
        self.contract = planning_evidence.contract
        self.base_resolver = MissionResolver()

    @staticmethod
    def _p95(profile: dict, metric: str) -> int | None:
        value = profile.get(metric)
        if not isinstance(value, dict):
            return None
        p95 = value.get("p95")
        return p95 if isinstance(p95, int) and p95 >= 0 else None

    @staticmethod
    def _norm(value: int | None, cohort_max: int | None) -> float:
        if value is None or cohort_max in (None, 0):
            return 0.0
        return round(float(value) / float(cohort_max), 9)

    def _validate_application_scope(
        self,
        *,
        registry: CompactCapabilityRegistry,
        catalog: EdgeBudgetCatalog,
        profile: EdgeHardwareProfile,
        goal: GoalModel,
        application_context: PlanningApplicationContext,
    ) -> None:
        expected = self.contract.application
        context_checks = {
            "workload_class": application_context.workload_class,
            "environment_class": application_context.environment_class,
            "fixture_sha256": application_context.fixture_sha256,
            "target_hardware_identity_sha256": application_context.target_hardware_identity_sha256,
        }
        for field, actual in context_checks.items():
            if actual != getattr(expected, field):
                raise RuntimeError(f"GW-021 planning application scope mismatch: {field}")
        if registry.source_registry_sha256 != expected.registry_sha256:
            raise RuntimeError("GW-021 planning application registry drift")
        if catalog.fingerprint != expected.budget_catalog_fingerprint:
            raise RuntimeError("GW-021 planning application budget catalog drift")
        if goal_sha256(goal) != expected.goal_sha256:
            raise RuntimeError("GW-021 planning application goal drift")
        if profile.id not in expected.profile_ids:
            raise RuntimeError(f"GW-021 planning profile outside frozen application scope: {profile.id}")

    def resolve(
        self,
        *,
        registry: CompactCapabilityRegistry,
        catalog: EdgeBudgetCatalog,
        profile: EdgeHardwareProfile,
        goal: GoalModel,
        application_context: PlanningApplicationContext,
        current_analysis: str | None = None,
        transformer_catalog: TransformerIdentityCatalog | None = None,
    ) -> ResourcePlanningDecision:
        self.planning_evidence.preflight_integrity()
        self._validate_application_scope(
            registry=registry,
            catalog=catalog,
            profile=profile,
            goal=goal,
            application_context=application_context,
        )
        before = registry.materialized_ids
        base = self.base_resolver.resolve(
            registry=registry,
            catalog=catalog,
            profile=profile,
            goal=goal,
        )
        if registry.materialized_ids != before:
            raise RuntimeError("GW-021 planning bridge materialized executable code during ranking")
        if current_analysis is not None and current_analysis not in registry.materialized_ids:
            raise RuntimeError("GW-021 current analysis must be materialized in the long-lived target body")

        feasible = [item for item in base.evaluations if item.feasible]
        packages = {item.capability_id: registry.get(item.capability_id) for item in feasible}
        cap_profiles = {
            cid: self.planning_evidence.capability_profile(pkg)
            for cid, pkg in packages.items()
        }
        capability_enabled = bool(feasible) and all(cap_profiles[cid] is not None for cid in packages)

        transition_profiles: dict[str, dict | None] = {}
        transition_enabled = False
        if current_analysis is not None:
            try:
                source_package = registry.get(current_analysis)
            except KeyError as exc:
                raise RuntimeError(f"GW-021 current analysis not present in Compact DNA: {current_analysis}") from exc
            changed = [item.capability_id for item in feasible if item.capability_id != current_analysis]
            for cid in changed:
                transition_profiles[cid] = self.planning_evidence.transition_profile(
                    source_package, packages[cid], transformer_catalog=transformer_catalog
                )
            transition_enabled = bool(changed) and all(transition_profiles[cid] is not None for cid in changed)

        cap_max: dict[str, int | None] = {}
        if capability_enabled:
            for rule in self.contract.capability_rules:
                values = [self._p95(cap_profiles[item.capability_id], rule.source_metric) for item in feasible]
                clean = [value for value in values if value is not None]
                if len(clean) != len(values):
                    capability_enabled = False
                    break
                cap_max[rule.source_metric] = max(clean) if clean else None

        trans_max: dict[str, int | None] = {}
        if transition_enabled:
            for rule in self.contract.transition_rules:
                values = [
                    self._p95(transition_profiles[item.capability_id], rule.source_metric)
                    for item in feasible
                    if item.capability_id != current_analysis
                ]
                clean = [value for value in values if value is not None]
                if len(clean) != len(values):
                    transition_enabled = False
                    break
                trans_max[rule.source_metric] = max(clean) if clean else None

        materialized = set(registry.materialized_ids)
        evaluations: list[ResourcePlanningEvaluation] = []
        for base_eval in base.evaluations:
            if not base_eval.feasible:
                empty = CapabilityPlanningSignal(
                    capability_id=base_eval.capability_id,
                    exact_profile_available=False,
                    materialization_required=base_eval.capability_id not in materialized,
                    raw_p95={},
                    normalized={},
                    applied_dimensions=(),
                    penalty=0.0,
                )
                evaluations.append(ResourcePlanningEvaluation(base=base_eval, capability_signal=empty, transition_signal=None, calibrated_score=None))
                continue

            cid = base_eval.capability_id
            raw: dict[str, int | None] = {}
            normalized: dict[str, float] = {}
            applied: list[str] = []
            cap_penalty = 0.0
            cap_profile = cap_profiles.get(cid)
            if capability_enabled and cap_profile is not None:
                for rule in self.contract.capability_rules:
                    value = self._p95(cap_profile, rule.source_metric)
                    if rule.source_metric == "materialization_incremental_peak_rss_bytes" and cid in materialized:
                        norm = 0.0
                    else:
                        norm = self._norm(value, cap_max[rule.source_metric])
                    raw[rule.source_metric] = value
                    normalized[rule.target_dimension] = norm
                    applied.append(rule.target_dimension)
                    cap_penalty += rule.weight * norm
            cap_signal = CapabilityPlanningSignal(
                capability_id=cid,
                exact_profile_available=cap_profile is not None,
                materialization_required=cid not in materialized,
                raw_p95=raw,
                normalized=normalized,
                applied_dimensions=tuple(applied),
                penalty=round(cap_penalty, 9),
            )

            transition_signal: TransitionPlanningSignal | None = None
            transition_penalty = 0.0
            if current_analysis is not None:
                if cid == current_analysis:
                    transition_signal = TransitionPlanningSignal(
                        source_capability=current_analysis,
                        target_capability=cid,
                        exact_profile_available=True,
                        raw_p95={},
                        normalized={},
                        applied_dimensions=tuple(rule.target_dimension for rule in self.contract.transition_rules) if transition_enabled else (),
                        penalty=0.0,
                    )
                else:
                    tprofile = transition_profiles.get(cid)
                    traw: dict[str, int | None] = {}
                    tnorm: dict[str, float] = {}
                    tapplied: list[str] = []
                    if transition_enabled and tprofile is not None:
                        for rule in self.contract.transition_rules:
                            value = self._p95(tprofile, rule.source_metric)
                            norm = self._norm(value, trans_max[rule.source_metric])
                            traw[rule.source_metric] = value
                            tnorm[rule.target_dimension] = norm
                            tapplied.append(rule.target_dimension)
                            transition_penalty += rule.weight * norm
                    transition_signal = TransitionPlanningSignal(
                        source_capability=current_analysis,
                        target_capability=cid,
                        exact_profile_available=tprofile is not None,
                        raw_p95=traw,
                        normalized=tnorm,
                        applied_dimensions=tuple(tapplied),
                        penalty=round(transition_penalty, 9),
                    )

            calibrated = None if base_eval.score is None else round(float(base_eval.score) - cap_penalty - transition_penalty, 9)
            evaluations.append(
                ResourcePlanningEvaluation(
                    base=base_eval,
                    capability_signal=cap_signal,
                    transition_signal=transition_signal,
                    calibrated_score=calibrated,
                )
            )

        feasible_calibrated = [item for item in evaluations if item.base.feasible and item.calibrated_score is not None]
        winner = None if not feasible_calibrated else sorted(
            feasible_calibrated,
            key=lambda item: (-float(item.calibrated_score), item.base.capability_id),
        )[0]
        selected = None if winner is None else winner.base.capability_id
        payload = {
            "schema": DECISION_SCHEMA,
            "profile_id": profile.id,
            "profile": profile.model_dump(mode="json"),
            "goal_sha256": goal_sha256(goal),
            "registry_sha256": registry.source_registry_sha256,
            "budget_catalog_fingerprint": catalog.fingerprint,
            "base_resolution_fingerprint": base.fingerprint,
            "base_selected": base.selected_capability,
            "selected_capability": selected,
            "current_analysis": current_analysis,
            "materialized_ids": list(registry.materialized_ids),
            "capability_dimensions_enabled": capability_enabled,
            "transition_dimensions_enabled": transition_enabled,
            "contract_fingerprint": self.contract.fingerprint,
            "source_evidence_fingerprint": self.contract.source.evidence_fingerprint,
            "application_scope_fingerprint": self.contract.application.fingerprint,
            "application_context_fingerprint": application_context.fingerprint,
            "transformer_catalog_fingerprint": None if transformer_catalog is None else transformer_catalog.fingerprint,
            "evaluations": [
                {
                    "base": asdict(item.base),
                    "capability_signal": asdict(item.capability_signal),
                    "transition_signal": None if item.transition_signal is None else asdict(item.transition_signal),
                    "calibrated_score": item.calibrated_score,
                }
                for item in evaluations
            ],
        }
        return ResourcePlanningDecision(
            profile_id=profile.id,
            profile=profile.model_dump(mode="json"),
            goal_sha256=goal_sha256(goal),
            registry_sha256=registry.source_registry_sha256,
            budget_catalog_fingerprint=catalog.fingerprint,
            base_resolution_fingerprint=base.fingerprint,
            base_selected=base.selected_capability,
            selected_capability=selected,
            current_analysis=current_analysis,
            materialized_ids=registry.materialized_ids,
            capability_dimensions_enabled=capability_enabled,
            transition_dimensions_enabled=transition_enabled,
            evaluations=tuple(evaluations),
            contract_fingerprint=self.contract.fingerprint,
            source_evidence_fingerprint=self.contract.source.evidence_fingerprint,
            application_scope_fingerprint=self.contract.application.fingerprint,
            application_context_fingerprint=application_context.fingerprint,
            transformer_catalog_fingerprint=None if transformer_catalog is None else transformer_catalog.fingerprint,
            fingerprint=canonical_sha256(payload),
        )

    def known_transition_signal(
        self,
        *,
        registry: CompactCapabilityRegistry,
        source_id: str,
        target_id: str,
        transformer_catalog: TransformerIdentityCatalog | None = None,
    ) -> dict:
        """Return exact measured p95 transition evidence without granting authority.

        This helper exists so GW-021 can prove that transition evidence is usable
        when an exact pair exists, while still refusing to invent cost for unmeasured
        pairs inside a live candidate cohort.
        """
        self.planning_evidence.preflight_integrity()
        source = registry.get(source_id)
        target = registry.get(target_id)
        profile = self.planning_evidence.transition_profile(
            source, target, transformer_catalog=transformer_catalog
        )
        if profile is None:
            return {
                "source": source_id,
                "target": target_id,
                "available": False,
                "authority": "ranking_only_when_cohort_coverage_complete",
            }
        return {
            "source": source_id,
            "target": target_id,
            "available": True,
            "authority": "ranking_only_when_cohort_coverage_complete",
            "transition_wall_time_ns_p95": self._p95(profile, "transition_wall_time_ns"),
            "transition_incremental_peak_rss_bytes_p95": self._p95(profile, "transition_incremental_peak_rss_bytes"),
            "structure_fingerprint": profile["structure_fingerprint"],
            "transformer": profile.get("transformer"),
        }
