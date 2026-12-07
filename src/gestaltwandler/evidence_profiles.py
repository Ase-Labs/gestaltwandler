from __future__ import annotations

from dataclasses import asdict, dataclass
from math import ceil
from pathlib import Path
import json
from typing import Iterable, Literal, Sequence

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .experience import canonical_sha256
from .resource_evidence import ResourceTransitionEvidenceResult, ResourceTransitionEvidenceRuntime


SCOPE_SCHEMA = "gestaltwandler.evidence_profile_scope.v2"
RUNTIME_PROFILE_SCHEMA = "gestaltwandler.observed_runtime_profile.v2"
TRANSITION_PROFILE_SCHEMA = "gestaltwandler.observed_transition_profile.v2"
PROFILE_SET_SCHEMA = "gestaltwandler.observed_evidence_profiles.v2"
CONTRACT_SCHEMA = "gestaltwandler.planning_calibration_contract.v2"
DECISION_SCHEMA = "gestaltwandler.planning_calibration_decision.v2"
DEMO_SCHEMA = "gestaltwandler.gw018_evidence_profile_demo.v2"


class EvidenceProfileScope(BaseModel):
    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    schema_id: str = Field(default=SCOPE_SCHEMA, alias="schema")
    workload_class: str = Field(min_length=1)
    environment_class: str = Field(min_length=1)
    source_mission_id: str = Field(min_length=1)

    @field_validator("workload_class", "environment_class", "source_mission_id")
    @classmethod
    def clean(cls, value: str) -> str:
        if value != value.strip() or not value:
            raise ValueError("Evidence profile scope values must be trimmed and non-empty")
        return value

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json"))

    @classmethod
    def from_yaml(cls, path: str | Path) -> "EvidenceProfileScope":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))


class Distribution(BaseModel):
    model_config = ConfigDict(extra="forbid")

    count: int = Field(ge=1)
    minimum: int = Field(ge=0)
    p50: int = Field(ge=0)
    p95: int = Field(ge=0)
    maximum: int = Field(ge=0)


class ArtifactIdentityModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    capability_id: str
    capability_version: str
    code_sha256: str = Field(min_length=64, max_length=64)
    meta_sha256: str = Field(min_length=64, max_length=64)


class StageStructure(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage_index: int = Field(ge=0)
    stage_id: str
    executed_capability_id: str
    artifact: ArtifactIdentityModel
    attempted_artifacts: tuple[ArtifactIdentityModel, ...] = Field(min_length=1)


class ObservedRuntimeProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    schema_id: str = Field(default=RUNTIME_PROFILE_SCHEMA, alias="schema")
    profile_kind: Literal["gestalt_runtime"] = "gestalt_runtime"
    selected_analysis: str
    scope: EvidenceProfileScope
    scope_sha256: str
    measurement_profile_fingerprint: str
    base_decision_fingerprint: str
    gestalt_structure_sha256: str
    stages: tuple[StageStructure, ...]
    distinct_runs: int = Field(ge=1)
    observations: int = Field(ge=1)
    eligible_for_calibration: bool
    percentile_method: Literal["nearest_rank_v1"]
    wall_time_ns: Distribution
    process_cpu_time_ns: Distribution
    sampled_peak_rss_bytes: Distribution | None
    rss_metric_semantics: str
    evidence_fingerprints: tuple[str, ...]
    profile_structure_fingerprint: str
    profile_evidence_fingerprint: str


class TransitionStructure(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: ArtifactIdentityModel
    target: ArtifactIdentityModel
    transformer: ArtifactIdentityModel | None
    exported_type: str
    imported_type: str


class ObservedTransitionProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    schema_id: str = Field(default=TRANSITION_PROFILE_SCHEMA, alias="schema")
    profile_kind: Literal["state_transition"] = "state_transition"
    scope: EvidenceProfileScope
    scope_sha256: str
    measurement_profile_fingerprint: str
    base_decision_fingerprint: str
    transition_structure_sha256: str
    transition: TransitionStructure
    distinct_runs: int = Field(ge=1)
    observations: int = Field(ge=1)
    eligible_for_calibration: bool
    percentile_method: Literal["nearest_rank_v1"]
    wall_time_ns: Distribution
    process_cpu_time_ns: Distribution
    sampled_peak_rss_bytes: Distribution | None
    exported_state_bytes: Distribution
    imported_state_bytes: Distribution
    evidence_fingerprints: tuple[str, ...]
    profile_structure_fingerprint: str
    profile_evidence_fingerprint: str


class EvidenceProfileSet(BaseModel):
    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    schema_id: str = Field(default=PROFILE_SET_SCHEMA, alias="schema")
    scope: EvidenceProfileScope
    scope_sha256: str
    measurement_profile_fingerprint: str
    base_decision_fingerprint: str
    source_structural_fingerprint: str
    run_count: int = Field(ge=1)
    distinct_run_count: int = Field(ge=1)
    minimum_distinct_runs: int = Field(ge=1)
    minimum_observations: int = Field(ge=1)
    percentile_method: str
    runtime_profiles: tuple[ObservedRuntimeProfile, ...]
    transition_profiles: tuple[ObservedTransitionProfile, ...]
    authority: dict
    structure_fingerprint: str
    evidence_fingerprint: str


class CalibrationRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_metric: str
    target_dimension: str
    profile_kind: Literal["gestalt_runtime", "state_transition"]
    statistic: Literal["p50", "p95"]
    authority: Literal["ranking_only", "prohibited"]
    conversion: Literal["identity", "none"]
    reason: str

    @model_validator(mode="after")
    def semantic_guard(self) -> "CalibrationRule":
        if self.authority == "prohibited" and self.conversion != "none":
            raise ValueError("Prohibited calibration rules cannot define a conversion")
        if self.authority == "ranking_only" and self.conversion != "identity":
            raise ValueError("GW-018 ranking rules only permit evidence-native identity mapping")
        if self.authority == "ranking_only" and not self.target_dimension.startswith("observed."):
            raise ValueError("GW-018 cannot grant ranking authority directly over frozen abstract planning dimensions")
        if self.authority == "prohibited" and self.target_dimension.startswith("observed."):
            raise ValueError("Evidence-native observed.* dimensions must be expressed by an explicit ranking rule, not a contradictory prohibition")
        return self


class PlanningCalibrationContract(BaseModel):
    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    schema_id: str = Field(default=CONTRACT_SCHEMA, alias="schema")
    contract_id: str
    scope_sha256: str = Field(min_length=64, max_length=64)
    measurement_profile_fingerprint: str = Field(min_length=64, max_length=64)
    minimum_distinct_runs: int = Field(ge=3)
    minimum_observations: int = Field(ge=3)
    scope_match: Literal["exact"]
    artifact_match: Literal["exact"]
    percentile_method: Literal["nearest_rank_v1"]
    rules: tuple[CalibrationRule, ...] = Field(min_length=1)

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json"))

    @classmethod
    def from_yaml(cls, path: str | Path) -> "PlanningCalibrationContract":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    def rule_for(self, source_metric: str, target_dimension: str) -> CalibrationRule:
        matches = [
            rule for rule in self.rules
            if rule.source_metric == source_metric and rule.target_dimension == target_dimension
        ]
        if len(matches) != 1:
            raise ValueError(
                f"GW-018 requires exactly one calibration rule for {source_metric} -> {target_dimension}; "
                f"found {len(matches)}"
            )
        return matches[0]


class CalibrationDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    schema_id: str = Field(default=DECISION_SCHEMA, alias="schema")
    contract_fingerprint: str
    profile_structure_fingerprint: str
    profile_evidence_fingerprint: str
    scope_sha256: str
    source_metric: str
    target_dimension: str
    statistic: str
    percentile_method: Literal["nearest_rank_v1"]
    authority: Literal["ranking_only", "prohibited"]
    authorized: bool
    value: int | None
    reason: str
    may_modify_capability_meta: bool = False
    may_satisfy_hard_budget: bool = False
    may_change_safety: bool = False
    may_change_qualification_authority: bool = False

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json"))


def _runtime_profile_structure_payload(profile: ObservedRuntimeProfile) -> dict:
    return {
        "schema": RUNTIME_PROFILE_SCHEMA,
        "selected_analysis": profile.selected_analysis,
        "scope_sha256": profile.scope_sha256,
        "measurement_profile_fingerprint": profile.measurement_profile_fingerprint,
        "base_decision_fingerprint": profile.base_decision_fingerprint,
        "gestalt_structure_sha256": profile.gestalt_structure_sha256,
        "stages": [stage.model_dump(mode="json") for stage in profile.stages],
        "distinct_runs": profile.distinct_runs,
        "observations": profile.observations,
        "eligible_for_calibration": profile.eligible_for_calibration,
        "percentile_method": profile.percentile_method,
    }


def _transition_profile_structure_payload(profile: ObservedTransitionProfile) -> dict:
    return {
        "schema": TRANSITION_PROFILE_SCHEMA,
        "scope_sha256": profile.scope_sha256,
        "measurement_profile_fingerprint": profile.measurement_profile_fingerprint,
        "base_decision_fingerprint": profile.base_decision_fingerprint,
        "transition_structure_sha256": profile.transition_structure_sha256,
        "transition": profile.transition.model_dump(mode="json"),
        "distinct_runs": profile.distinct_runs,
        "observations": profile.observations,
        "eligible_for_calibration": profile.eligible_for_calibration,
        "percentile_method": profile.percentile_method,
    }


def _verify_profile_integrity(profile: ObservedRuntimeProfile | ObservedTransitionProfile) -> None:
    if profile.scope_sha256 != profile.scope.fingerprint:
        raise ValueError("scope fingerprint mismatch")
    evidence_ids = tuple(profile.evidence_fingerprints)
    if tuple(sorted(set(evidence_ids))) != evidence_ids:
        raise ValueError("evidence fingerprints must be unique and canonically sorted")
    if profile.distinct_runs != len(evidence_ids):
        raise ValueError("distinct run count does not match unique contributing evidence")

    if isinstance(profile, ObservedRuntimeProfile):
        structure_payload = _runtime_profile_structure_payload(profile)
        evidence_payload = {
            **structure_payload,
            "wall_time_ns": profile.wall_time_ns.model_dump(),
            "process_cpu_time_ns": profile.process_cpu_time_ns.model_dump(),
            "sampled_peak_rss_bytes": None if profile.sampled_peak_rss_bytes is None else profile.sampled_peak_rss_bytes.model_dump(),
            "evidence_fingerprints": list(evidence_ids),
        }
    else:
        structure_payload = _transition_profile_structure_payload(profile)
        evidence_payload = {
            **structure_payload,
            "wall_time_ns": profile.wall_time_ns.model_dump(),
            "process_cpu_time_ns": profile.process_cpu_time_ns.model_dump(),
            "sampled_peak_rss_bytes": None if profile.sampled_peak_rss_bytes is None else profile.sampled_peak_rss_bytes.model_dump(),
            "exported_state_bytes": profile.exported_state_bytes.model_dump(),
            "imported_state_bytes": profile.imported_state_bytes.model_dump(),
            "evidence_fingerprints": list(evidence_ids),
        }
    if canonical_sha256(structure_payload) != profile.profile_structure_fingerprint:
        raise ValueError("profile structure fingerprint mismatch")
    if canonical_sha256(evidence_payload) != profile.profile_evidence_fingerprint:
        raise ValueError("profile evidence fingerprint mismatch")


class PlanningCalibrationGate:
    def __init__(self, contract: PlanningCalibrationContract) -> None:
        self.contract = contract

    def evaluate(
        self,
        profile: ObservedRuntimeProfile | ObservedTransitionProfile,
        *,
        scope: EvidenceProfileScope,
        source_metric: str,
        target_dimension: str,
    ) -> CalibrationDecision:
        rule = self.contract.rule_for(source_metric, target_dimension)
        try:
            _verify_profile_integrity(profile)
        except ValueError as exc:
            return self._deny(profile, scope, rule, f"profile integrity failure: {exc}")
        if profile.percentile_method != self.contract.percentile_method:
            return self._deny(profile, scope, rule, "percentile method is not trusted by this calibration contract")
        if self.contract.scope_sha256 != scope.fingerprint:
            return self._deny(profile, scope, rule, "requested scope is not the contract-authorized scope")
        if profile.measurement_profile_fingerprint != self.contract.measurement_profile_fingerprint:
            return self._deny(profile, scope, rule, "measurement profile is not trusted by this calibration contract")
        if profile.profile_kind != rule.profile_kind:
            return self._deny(profile, scope, rule, "profile kind does not match calibration rule")
        if profile.scope_sha256 != scope.fingerprint:
            return self._deny(profile, scope, rule, "evidence scope mismatch")
        if not profile.eligible_for_calibration:
            return self._deny(profile, scope, rule, "insufficient repeated evidence")
        if profile.distinct_runs < self.contract.minimum_distinct_runs:
            return self._deny(profile, scope, rule, "insufficient distinct runs")
        if profile.observations < self.contract.minimum_observations:
            return self._deny(profile, scope, rule, "insufficient observations")
        if rule.authority == "prohibited":
            return self._deny(profile, scope, rule, rule.reason)

        distribution = _distribution_for_metric(profile, source_metric)
        value = getattr(distribution, rule.statistic)
        return CalibrationDecision(
            contract_fingerprint=self.contract.fingerprint,
            profile_structure_fingerprint=profile.profile_structure_fingerprint,
            profile_evidence_fingerprint=profile.profile_evidence_fingerprint,
            scope_sha256=scope.fingerprint,
            source_metric=source_metric,
            target_dimension=target_dimension,
            statistic=rule.statistic,
            percentile_method=profile.percentile_method,
            authority=rule.authority,
            authorized=True,
            value=value,
            reason=rule.reason,
        )

    def _deny(
        self,
        profile: ObservedRuntimeProfile | ObservedTransitionProfile,
        scope: EvidenceProfileScope,
        rule: CalibrationRule,
        reason: str,
    ) -> CalibrationDecision:
        return CalibrationDecision(
            contract_fingerprint=self.contract.fingerprint,
            profile_structure_fingerprint=profile.profile_structure_fingerprint,
            profile_evidence_fingerprint=profile.profile_evidence_fingerprint,
            scope_sha256=scope.fingerprint,
            source_metric=rule.source_metric,
            target_dimension=rule.target_dimension,
            statistic=rule.statistic,
            percentile_method=profile.percentile_method,
            authority=rule.authority,
            authorized=False,
            value=None,
            reason=reason,
        )


def _distribution_for_metric(
    profile: ObservedRuntimeProfile | ObservedTransitionProfile,
    source_metric: str,
) -> Distribution:
    mapping = {
        "runtime.wall_time_ns": "wall_time_ns",
        "runtime.process_cpu_time_ns": "process_cpu_time_ns",
        "runtime.sampled_peak_rss_bytes": "sampled_peak_rss_bytes",
        "transition.wall_time_ns": "wall_time_ns",
        "transition.process_cpu_time_ns": "process_cpu_time_ns",
        "transition.sampled_peak_rss_bytes": "sampled_peak_rss_bytes",
        "transition.exported_state_bytes": "exported_state_bytes",
        "transition.imported_state_bytes": "imported_state_bytes",
    }
    attribute = mapping.get(source_metric)
    if attribute is None or not hasattr(profile, attribute):
        raise ValueError(f"Unsupported GW-018 metric for profile kind: {source_metric}")
    value = getattr(profile, attribute)
    if value is None:
        raise ValueError(f"GW-018 metric unavailable in this measurement profile: {source_metric}")
    return value


def _nearest_rank(values: Sequence[int], percentile: float) -> int:
    if not values:
        raise ValueError("Cannot calculate percentile of empty observation set")
    ordered = sorted(int(value) for value in values)
    index = max(0, min(len(ordered) - 1, ceil(percentile * len(ordered)) - 1))
    return ordered[index]


def _distribution(values: Iterable[int | None]) -> Distribution | None:
    clean = [int(value) for value in values if value is not None]
    if not clean:
        return None
    return Distribution(
        count=len(clean),
        minimum=min(clean),
        p50=_nearest_rank(clean, 0.50),
        p95=_nearest_rank(clean, 0.95),
        maximum=max(clean),
    )


def _runtime_structure(cycle: dict) -> tuple[str, tuple[StageStructure, ...], str]:
    stages: list[StageStructure] = []
    for raw in cycle["stages"]:
        attempted = tuple(ArtifactIdentityModel.model_validate(item) for item in raw["attempted_artifacts"])
        artifact = ArtifactIdentityModel(
            capability_id=raw["executed_capability_id"],
            capability_version=raw["capability_version"],
            code_sha256=raw["code_sha256"],
            meta_sha256=raw["meta_sha256"],
        )
        stages.append(
            StageStructure(
                stage_index=raw["stage_index"],
                stage_id=raw["stage_id"],
                executed_capability_id=raw["executed_capability_id"],
                artifact=artifact,
                attempted_artifacts=attempted,
            )
        )
    payload = {
        "selected_analysis": cycle["selected_analysis"],
        "stages": [item.model_dump(mode="json") for item in stages],
    }
    return cycle["selected_analysis"], tuple(stages), canonical_sha256(payload)


def _transition_structure(item: dict) -> tuple[TransitionStructure, str]:
    source = ArtifactIdentityModel(
        capability_id=item["source_capability"],
        capability_version=item["source_version"],
        code_sha256=item["source_code_sha256"],
        meta_sha256=item["source_meta_sha256"],
    )
    target = ArtifactIdentityModel(
        capability_id=item["target_capability"],
        capability_version=item["target_version"],
        code_sha256=item["target_code_sha256"],
        meta_sha256=item["target_meta_sha256"],
    )
    transformer = None
    if item["transformer_id"] is not None:
        transformer = ArtifactIdentityModel(
            capability_id=item["transformer_id"],
            capability_version=item["transformer_version"],
            code_sha256=item["transformer_code_sha256"],
            meta_sha256=item["transformer_meta_sha256"],
        )
    structure = TransitionStructure(
        source=source,
        target=target,
        transformer=transformer,
        exported_type=item["exported_type"],
        imported_type=item["imported_type"],
    )
    return structure, canonical_sha256(structure.model_dump(mode="json"))


class EvidenceProfileBuilder:
    def __init__(self, *, minimum_distinct_runs: int = 3, minimum_observations: int = 3) -> None:
        if minimum_distinct_runs < 1 or minimum_observations < 1:
            raise ValueError("GW-018 minimum evidence counts must be positive")
        self.minimum_distinct_runs = minimum_distinct_runs
        self.minimum_observations = minimum_observations

    def build(
        self,
        runs: Sequence[ResourceTransitionEvidenceResult],
        *,
        scope: EvidenceProfileScope,
    ) -> EvidenceProfileSet:
        if not runs:
            raise ValueError("GW-018 requires at least one resource-evidence run")
        mission_ids = {run.base_runtime.mission_id for run in runs}
        if mission_ids != {scope.source_mission_id}:
            raise ValueError("GW-018 evidence scope does not match the observed source mission")
        measurement_profiles = {run.measurement_profile.fingerprint for run in runs}
        decisions = {run.base_runtime.decision_fingerprint for run in runs}
        structures = {run.structural_fingerprint for run in runs}
        if len(measurement_profiles) != 1:
            raise ValueError("GW-018 refuses to aggregate different measurement profiles")
        if len(decisions) != 1:
            raise ValueError("GW-018 refuses to aggregate different base decisions")
        if len(structures) != 1:
            raise ValueError("GW-018 refuses to aggregate structurally different evidence runs")

        runtime_groups: dict[str, list[tuple[str, dict, tuple[StageStructure, ...], str]]] = {}
        transition_groups: dict[str, list[tuple[str, dict, TransitionStructure]]] = {}
        for run in runs:
            run_identity = run.evidence_fingerprint
            for cycle in run.cycles:
                selected, stage_structure, structure_sha = _runtime_structure(cycle)
                runtime_groups.setdefault(structure_sha, []).append(
                    (run_identity, cycle, stage_structure, selected)
                )
            for item in run.transitions:
                structure, structure_sha = _transition_structure(item)
                transition_groups.setdefault(structure_sha, []).append((run_identity, item, structure))

        distinct_evidence_ids = tuple(sorted({run.evidence_fingerprint for run in runs}))
        runtime_profiles = tuple(
            self._runtime_profile(key, grouped, scope, next(iter(measurement_profiles)), next(iter(decisions)))
            for key, grouped in sorted(runtime_groups.items())
        )
        transition_profiles = tuple(
            self._transition_profile(key, grouped, scope, next(iter(measurement_profiles)), next(iter(decisions)))
            for key, grouped in sorted(transition_groups.items())
        )

        structure_payload = {
            "schema": PROFILE_SET_SCHEMA,
            "scope_sha256": scope.fingerprint,
            "measurement_profile_fingerprint": next(iter(measurement_profiles)),
            "base_decision_fingerprint": next(iter(decisions)),
            "source_structural_fingerprint": next(iter(structures)),
            "run_count": len(runs),
            "distinct_run_count": len(distinct_evidence_ids),
            "minimum_distinct_runs": self.minimum_distinct_runs,
            "minimum_observations": self.minimum_observations,
            "percentile_method": "nearest_rank_v1",
            "runtime_profile_structures": [p.profile_structure_fingerprint for p in runtime_profiles],
            "transition_profile_structures": [p.profile_structure_fingerprint for p in transition_profiles],
        }
        structure_fingerprint = canonical_sha256(structure_payload)
        evidence_payload = {
            **structure_payload,
            "runtime_profile_evidence": [p.profile_evidence_fingerprint for p in runtime_profiles],
            "transition_profile_evidence": [p.profile_evidence_fingerprint for p in transition_profiles],
        }
        return EvidenceProfileSet(
            scope=scope,
            scope_sha256=scope.fingerprint,
            measurement_profile_fingerprint=next(iter(measurement_profiles)),
            base_decision_fingerprint=next(iter(decisions)),
            source_structural_fingerprint=next(iter(structures)),
            run_count=len(runs),
            distinct_run_count=len(distinct_evidence_ids),
            minimum_distinct_runs=self.minimum_distinct_runs,
            minimum_observations=self.minimum_observations,
            percentile_method="nearest_rank_v1",
            runtime_profiles=runtime_profiles,
            transition_profiles=transition_profiles,
            authority={
                "class": "profiled_observational_non_authoritative",
                "may_override_capability_meta": False,
                "may_satisfy_hard_constraints": False,
                "may_change_safety": False,
                "may_change_qualification_authority": False,
                "may_directly_replace_abstract_planning_units": False,
            },
            structure_fingerprint=structure_fingerprint,
            evidence_fingerprint=canonical_sha256(evidence_payload),
        )

    def _runtime_profile(
        self,
        structure_sha: str,
        grouped: list[tuple[str, dict, tuple[StageStructure, ...], str]],
        scope: EvidenceProfileScope,
        measurement_profile: str,
        decision: str,
    ) -> ObservedRuntimeProfile:
        run_ids = {item[0] for item in grouped}
        evidence_ids = tuple(sorted(run_ids))
        cycles = [item[1] for item in grouped]
        selected = grouped[0][3]
        stages = grouped[0][2]
        wall = _distribution(c["measurement"]["wall_time_ns"] for c in cycles)
        cpu = _distribution(c["measurement"]["process_cpu_time_ns"] for c in cycles)
        rss = _distribution(c["measurement"]["sampled_peak_rss_bytes"] for c in cycles)
        assert wall is not None and cpu is not None
        eligible = len(run_ids) >= self.minimum_distinct_runs and len(cycles) >= self.minimum_observations
        structure_payload = {
            "schema": RUNTIME_PROFILE_SCHEMA,
            "selected_analysis": selected,
            "scope_sha256": scope.fingerprint,
            "measurement_profile_fingerprint": measurement_profile,
            "base_decision_fingerprint": decision,
            "gestalt_structure_sha256": structure_sha,
            "stages": [stage.model_dump(mode="json") for stage in stages],
            "distinct_runs": len(run_ids),
            "observations": len(cycles),
            "eligible_for_calibration": eligible,
            "percentile_method": "nearest_rank_v1",
        }
        profile_structure = canonical_sha256(structure_payload)
        evidence_payload = {
            **structure_payload,
            "wall_time_ns": wall.model_dump(),
            "process_cpu_time_ns": cpu.model_dump(),
            "sampled_peak_rss_bytes": None if rss is None else rss.model_dump(),
            "evidence_fingerprints": list(evidence_ids),
        }
        return ObservedRuntimeProfile(
            selected_analysis=selected,
            scope=scope,
            scope_sha256=scope.fingerprint,
            measurement_profile_fingerprint=measurement_profile,
            base_decision_fingerprint=decision,
            gestalt_structure_sha256=structure_sha,
            stages=stages,
            distinct_runs=len(run_ids),
            observations=len(cycles),
            eligible_for_calibration=eligible,
            percentile_method="nearest_rank_v1",
            wall_time_ns=wall,
            process_cpu_time_ns=cpu,
            sampled_peak_rss_bytes=rss,
            rss_metric_semantics="whole_process_rss_not_capability_owned_memory",
            evidence_fingerprints=evidence_ids,
            profile_structure_fingerprint=profile_structure,
            profile_evidence_fingerprint=canonical_sha256(evidence_payload),
        )

    def _transition_profile(
        self,
        structure_sha: str,
        grouped: list[tuple[str, dict, TransitionStructure]],
        scope: EvidenceProfileScope,
        measurement_profile: str,
        decision: str,
    ) -> ObservedTransitionProfile:
        run_ids = {item[0] for item in grouped}
        evidence_ids = tuple(sorted(run_ids))
        transitions = [item[1] for item in grouped]
        structure = grouped[0][2]
        wall = _distribution(t["measurement"]["wall_time_ns"] for t in transitions)
        cpu = _distribution(t["measurement"]["process_cpu_time_ns"] for t in transitions)
        rss = _distribution(t["measurement"]["sampled_peak_rss_bytes"] for t in transitions)
        exported = _distribution(t["exported_state_bytes"] for t in transitions)
        imported = _distribution(t["imported_state_bytes"] for t in transitions)
        assert wall is not None and cpu is not None and exported is not None and imported is not None
        eligible = len(run_ids) >= self.minimum_distinct_runs and len(transitions) >= self.minimum_observations
        structure_payload = {
            "schema": TRANSITION_PROFILE_SCHEMA,
            "scope_sha256": scope.fingerprint,
            "measurement_profile_fingerprint": measurement_profile,
            "base_decision_fingerprint": decision,
            "transition_structure_sha256": structure_sha,
            "transition": structure.model_dump(mode="json"),
            "distinct_runs": len(run_ids),
            "observations": len(transitions),
            "eligible_for_calibration": eligible,
            "percentile_method": "nearest_rank_v1",
        }
        profile_structure = canonical_sha256(structure_payload)
        evidence_payload = {
            **structure_payload,
            "wall_time_ns": wall.model_dump(),
            "process_cpu_time_ns": cpu.model_dump(),
            "sampled_peak_rss_bytes": None if rss is None else rss.model_dump(),
            "exported_state_bytes": exported.model_dump(),
            "imported_state_bytes": imported.model_dump(),
            "evidence_fingerprints": list(evidence_ids),
        }
        return ObservedTransitionProfile(
            scope=scope,
            scope_sha256=scope.fingerprint,
            measurement_profile_fingerprint=measurement_profile,
            base_decision_fingerprint=decision,
            transition_structure_sha256=structure_sha,
            transition=structure,
            distinct_runs=len(run_ids),
            observations=len(transitions),
            eligible_for_calibration=eligible,
            percentile_method="nearest_rank_v1",
            wall_time_ns=wall,
            process_cpu_time_ns=cpu,
            sampled_peak_rss_bytes=rss,
            exported_state_bytes=exported,
            imported_state_bytes=imported,
            evidence_fingerprints=evidence_ids,
            profile_structure_fingerprint=profile_structure,
            profile_evidence_fingerprint=canonical_sha256(evidence_payload),
        )


@dataclass(frozen=True, slots=True)
class GW018DemoResult:
    profiles: EvidenceProfileSet
    contract: PlanningCalibrationContract
    decisions: tuple[CalibrationDecision, ...]
    run_evidence_fingerprints: tuple[str, ...]
    decision_fingerprint: str

    def to_dict(self) -> dict:
        return {
            "schema": DEMO_SCHEMA,
            "profiles": self.profiles.model_dump(mode="json"),
            "contract": self.contract.model_dump(mode="json"),
            "contract_fingerprint": self.contract.fingerprint,
            "decisions": [
                {**decision.model_dump(mode="json"), "fingerprint": decision.fingerprint}
                for decision in self.decisions
            ],
            "run_evidence_fingerprints": list(self.run_evidence_fingerprints),
            "decision_fingerprint": self.decision_fingerprint,
        }


class GW018EvidenceProfileRuntime:
    def __init__(
        self,
        project_root: str | Path,
        *,
        runs: int = 5,
        sampling_interval_us: int = 500,
    ) -> None:
        if runs < 3:
            raise ValueError("GW-018 reference runtime requires at least three distinct runs")
        self.root = Path(project_root).resolve()
        self.runs = runs
        self.sampling_interval_us = sampling_interval_us

    def run(self, *, raw_output_dir: str | Path | None = None) -> GW018DemoResult:
        scope = EvidenceProfileScope.from_yaml(
            self.root / "config" / "evidence_profiles" / "reference_scope.yaml"
        )
        contract = PlanningCalibrationContract.from_yaml(
            self.root / "config" / "evidence_profiles" / "planning_calibration_contract.yaml"
        )
        evidence_runs: list[ResourceTransitionEvidenceResult] = []
        output_dir = None if raw_output_dir is None else Path(raw_output_dir)
        if output_dir is not None:
            output_dir.mkdir(parents=True, exist_ok=True)
        for index in range(1, self.runs + 1):
            evidence = ResourceTransitionEvidenceRuntime(
                self.root, sampling_interval_us=self.sampling_interval_us
            ).run()
            evidence_runs.append(evidence)
            if output_dir is not None:
                (output_dir / f"run_{index:02d}.json").write_text(
                    json.dumps(evidence.to_dict(), indent=2, sort_keys=True) + "\n",
                    encoding="utf-8",
                )

        if scope.fingerprint != contract.scope_sha256:
            raise RuntimeError("GW-018 reference scope does not match the calibration contract")
        profiles = EvidenceProfileBuilder(
            minimum_distinct_runs=contract.minimum_distinct_runs,
            minimum_observations=contract.minimum_observations,
        ).build(evidence_runs, scope=scope)
        if profiles.measurement_profile_fingerprint != contract.measurement_profile_fingerprint:
            raise RuntimeError("GW-018 measurement profile is not authorized by the reference calibration contract")
        gate = PlanningCalibrationGate(contract)

        runtime_profile = next(
            profile for profile in profiles.runtime_profiles
            if profile.selected_analysis == "mission.analysis.low_power.full"
        )
        transition_profile = profiles.transition_profiles[0]
        decisions = (
            gate.evaluate(
                runtime_profile,
                scope=scope,
                source_metric="runtime.wall_time_ns",
                target_dimension="observed.runtime.wall_time_ns",
            ),
            gate.evaluate(
                transition_profile,
                scope=scope,
                source_metric="transition.wall_time_ns",
                target_dimension="observed.transition.wall_time_ns",
            ),
            gate.evaluate(
                transition_profile,
                scope=scope,
                source_metric="transition.imported_state_bytes",
                target_dimension="observed.transition.state_bytes",
            ),
            gate.evaluate(
                runtime_profile,
                scope=scope,
                source_metric="runtime.process_cpu_time_ns",
                target_dimension="cpu_units",
            ),
            gate.evaluate(
                runtime_profile,
                scope=scope,
                source_metric="runtime.sampled_peak_rss_bytes",
                target_dimension="ram_peak_mb",
            ),
            gate.evaluate(
                transition_profile,
                scope=scope,
                source_metric="transition.wall_time_ns",
                target_dimension="transition_cost_units",
            ),
        )
        decision_payload = {
            "profile_structure_fingerprint": profiles.structure_fingerprint,
            "contract_fingerprint": contract.fingerprint,
            "scope_sha256": scope.fingerprint,
            "decisions": [
                {
                    "source_metric": item.source_metric,
                    "target_dimension": item.target_dimension,
                    "authority": item.authority,
                    "authorized": item.authorized,
                    "statistic": item.statistic,
                    "profile_structure_fingerprint": item.profile_structure_fingerprint,
                    "percentile_method": item.percentile_method,
                }
                for item in decisions
            ],
        }
        return GW018DemoResult(
            profiles=profiles,
            contract=contract,
            decisions=decisions,
            run_evidence_fingerprints=tuple(run.evidence_fingerprint for run in evidence_runs),
            decision_fingerprint=canonical_sha256(decision_payload),
        )


def write_gw018_demo(result: GW018DemoResult, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
