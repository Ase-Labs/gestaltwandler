from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
import hashlib
import json
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .capability_package import CapabilityPackage
from .capability_registry import CapabilityRegistry
from .goal_model import GoalModel
from .meta_schema import PortSpec
from .situation_model import SituationModel


class RequirementExpansionError(RuntimeError):
    """The deterministic planner knowledge cannot expand a goal outcome."""


class GapContractError(RuntimeError):
    """A requirement/gap contract is malformed or cannot be evaluated safely."""


class GapConstraintSpec(BaseModel):
    """Hard conditions carried into a Capability Gap specification.

    These are conditions of the requested outcome, not implementation choices.
    GW-008 intentionally freezes only the three constraints used by the Master
    Project's Capability Gap example. Future dimensions require a planner-level
    architecture decision rather than silently accepting arbitrary keys.
    """

    model_config = ConfigDict(extra="forbid")

    cpu_only: bool | None = None
    offline: bool | None = None
    quality_min: float | None = Field(default=None, ge=0.0, le=1.0)


class CapabilityRequirementSpec(BaseModel):
    """Abstract capability contract derived from an outcome by planner knowledge."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    provides: list[str] = Field(min_length=1)
    requires: list[str] = Field(default_factory=list)
    input_ports: list[PortSpec] = Field(default_factory=list)
    output_ports: list[PortSpec] = Field(default_factory=list)

    @field_validator("id")
    @classmethod
    def clean_id(cls, value: str) -> str:
        if value != value.strip():
            raise ValueError("requirement id must be trimmed")
        return value

    @field_validator("provides", "requires")
    @classmethod
    def clean_semantics(cls, values: list[str]) -> list[str]:
        if any(not value or value != value.strip() for value in values):
            raise ValueError("requirement semantic ids must be non-empty and trimmed")
        if len(values) != len(set(values)):
            raise ValueError("requirement semantic ids must be unique")
        return values

    @model_validator(mode="after")
    def unique_port_names(self) -> "CapabilityRequirementSpec":
        for label, ports in (("input", self.input_ports), ("output", self.output_ports)):
            names = [port.name for port in ports]
            if len(names) != len(set(names)):
                raise ValueError(f"duplicate {label} port in requirement {self.id}")
        return self


class OutcomeRequirementRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: str = Field(min_length=1)
    requirements: list[CapabilityRequirementSpec] = Field(min_length=1)

    @field_validator("outcome")
    @classmethod
    def clean_outcome(cls, value: str) -> str:
        if value != value.strip():
            raise ValueError("outcome id must be trimmed")
        return value


class RequirementCatalogSpec(BaseModel):
    """Deterministic outcome -> abstract capability requirement knowledge."""

    model_config = ConfigDict(extra="forbid")

    rules: list[OutcomeRequirementRule] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_outcomes(self) -> "RequirementCatalogSpec":
        outcomes = [rule.outcome for rule in self.rules]
        if len(outcomes) != len(set(outcomes)):
            raise ValueError("requirement catalog outcomes must be unique")
        return self

    @classmethod
    def from_yaml(cls, path: str | Path) -> "RequirementCatalogSpec":
        with Path(path).open("r", encoding="utf-8") as handle:
            return cls.model_validate(yaml.safe_load(handle))

    def requirements_for(self, outcome: str) -> tuple[CapabilityRequirementSpec, ...]:
        for rule in self.rules:
            if rule.outcome == outcome:
                return tuple(rule.requirements)
        raise RequirementExpansionError(
            f"No deterministic requirement-expansion rule for outcome: {outcome}"
        )

    @property
    def sha256(self) -> str:
        canonical = json.dumps(
            self.model_dump(mode="json"),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()


GapReason = Literal["no_provider", "contract_incompatible", "constraints_unverified"]
GapResolution = Literal["capability_missing", "capability_contract_gap", "qualification_gap"]


@dataclass(frozen=True, slots=True)
class CandidateRejection:
    capability_id: str
    reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CapabilityGap:
    requirement_id: str
    reason: GapReason
    resolution_class: GapResolution
    genesis_eligible: bool
    provides: tuple[str, ...]
    requires: tuple[str, ...]
    input_ports: tuple[dict, ...]
    output_ports: tuple[dict, ...]
    constraints: dict
    candidate_rejections: tuple[CandidateRejection, ...] = ()


@dataclass(frozen=True, slots=True)
class SatisfiedRequirement:
    requirement_id: str
    compatible_capabilities: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CapabilityGapAnalysis:
    """Deterministic proof that an exact Registry + Goal + Situation has gaps."""

    schema: str
    goal_outcome: str
    goal_constraints: dict
    situation: dict
    goal_sha256: str
    requirement_catalog_sha256: str
    registry_sha256: str
    satisfied: tuple[SatisfiedRequirement, ...]
    gaps: tuple[CapabilityGap, ...]
    fingerprint: str = field(default="")

    @property
    def status(self) -> Literal["satisfied", "gap"]:
        return "gap" if self.gaps else "satisfied"

    def payload_without_fingerprint(self) -> dict:
        payload = asdict(self)
        payload.pop("fingerprint", None)
        payload["status"] = self.status
        return payload

    def to_dict(self) -> dict:
        payload = asdict(self)
        payload["status"] = self.status
        return payload

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent, sort_keys=True)


def _canonical_goal_sha256(goal: GoalModel) -> str:
    """Bind a Gap analysis to the complete validated Goal, including extras/preferences."""
    canonical = json.dumps(
        goal.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _gap_disposition(reason: GapReason) -> tuple[GapResolution, bool]:
    """Classify how a gap may be resolved without violating Reuse-before-Generate.

    Only a true ``no_provider`` absence is directly eligible for GW-009 Genesis.
    Contract mismatches must first be considered for adaptation, and an
    unverified constraint is a qualification/MetaLayer problem rather than proof
    that new executable code is needed.
    """
    if reason == "no_provider":
        return "capability_missing", True
    if reason == "contract_incompatible":
        return "capability_contract_gap", False
    return "qualification_gap", False


def _canonical_meta_sha256(capability: CapabilityPackage) -> str:
    canonical = json.dumps(
        capability.meta.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def registry_sha256(registry: CapabilityRegistry) -> str:
    """Fingerprint the exact semantic/code state against which the gap was proven."""
    identity = [
        {
            "id": cap.meta.id,
            "version": cap.meta.version,
            "code_sha256": cap.meta.code_sha256,
            "meta_sha256": _canonical_meta_sha256(cap),
        }
        for cap in sorted(registry.all(), key=lambda item: item.meta.id)
    ]
    canonical = json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _extract_gap_constraints(goal: GoalModel) -> GapConstraintSpec:
    """Map outcome constraints into the frozen GW-008 Gap vocabulary.

    Unknown goal constraints remain part of the top-level goal snapshot, but are
    not silently reinterpreted as capability constraints. This prevents an LLM
    or helper from inventing semantics for arbitrary Goal fields.
    """
    execution = goal.constraints.get("execution", {})
    quality = goal.constraints.get("quality", {})
    if not isinstance(execution, dict) or not isinstance(quality, dict):
        raise GapContractError("GW-008 execution/quality goal constraints must be mappings")
    return GapConstraintSpec(
        cpu_only=execution.get("cpu_only"),
        offline=execution.get("offline"),
        quality_min=quality.get("minimum"),
    )


def _port_contract(port: PortSpec) -> tuple[str, str, str, bool]:
    return (port.name, port.type, port.runtime, port.required)


def _contract_rejections(
    requirement: CapabilityRequirementSpec,
    candidate: CapabilityPackage,
) -> tuple[str, ...]:
    reasons: list[str] = []
    meta = candidate.meta

    missing_provides = sorted(set(requirement.provides) - set(meta.provides))
    if missing_provides:
        reasons.append(f"missing provides: {missing_provides}")

    # A candidate may require less semantic preconditions, but may not introduce
    # undeclared additional prerequisites relative to the abstract requirement.
    extra_requires = sorted(set(meta.requires) - set(requirement.requires))
    if extra_requires:
        reasons.append(f"additional semantic requirements: {extra_requires}")

    required_inputs = tuple(_port_contract(port) for port in requirement.input_ports)
    actual_inputs = tuple(_port_contract(port) for port in meta.input_ports)
    if actual_inputs != required_inputs:
        reasons.append("input port contract mismatch")

    required_outputs = tuple(_port_contract(port) for port in requirement.output_ports)
    actual_outputs = tuple(_port_contract(port) for port in meta.output_ports)
    if actual_outputs != required_outputs:
        reasons.append("output port contract mismatch")

    return tuple(reasons)


class CapabilityGapDetector:
    """GW-008: prove missing capability contracts without generating code.

    The detector does not guess requirements. Goal -> requirement expansion is
    supplied by the deterministic RequirementCatalog. It then asks the existing
    Registry whether at least one provider satisfies each required contract.
    """

    SCHEMA = "gestaltwandler.capability_gap.v1"

    def analyze(
        self,
        *,
        goal: GoalModel,
        situation: SituationModel,
        registry: CapabilityRegistry,
        catalog: RequirementCatalogSpec,
    ) -> CapabilityGapAnalysis:
        if len(goal.outcomes) != 1:
            raise GapContractError(
                "GW-008 freezes exactly one goal outcome per gap analysis; "
                "multi-outcome planning requires an explicit planner extension"
            )
        requirements = catalog.requirements_for(goal.primary_outcome)
        constraints = _extract_gap_constraints(goal)
        satisfied: list[SatisfiedRequirement] = []
        gaps: list[CapabilityGap] = []

        for requirement in requirements:
            # Retrieval remains semantic. Contract compatibility is a second,
            # stricter step so "provider exists" is not confused with "usable".
            candidates: dict[str, CapabilityPackage] = {}
            for provided in requirement.provides:
                for candidate in registry.providers_for(provided):
                    candidates[candidate.meta.id] = candidate

            if not candidates:
                resolution_class, genesis_eligible = _gap_disposition("no_provider")
                gaps.append(
                    CapabilityGap(
                        requirement_id=requirement.id,
                        reason="no_provider",
                        resolution_class=resolution_class,
                        genesis_eligible=genesis_eligible,
                        provides=tuple(requirement.provides),
                        requires=tuple(requirement.requires),
                        input_ports=tuple(
                            port.model_dump(mode="json") for port in requirement.input_ports
                        ),
                        output_ports=tuple(
                            port.model_dump(mode="json") for port in requirement.output_ports
                        ),
                        constraints=constraints.model_dump(mode="json", exclude_none=True),
                    )
                )
                continue

            compatible: list[str] = []
            rejected: list[CandidateRejection] = []
            hard_constraints = constraints.model_dump(mode="json", exclude_none=True)
            structurally_compatible_but_unverified = False
            for capability_id in sorted(candidates):
                reasons = list(_contract_rejections(requirement, candidates[capability_id]))
                if not reasons and hard_constraints:
                    # GW-007 CapabilityMeta does not yet carry the complete hardware /
                    # network / quality eligibility model required to prove these hard
                    # conditions. Do not silently widen the Capability Contract in GW-008
                    # and do not falsely call an unverified candidate eligible.
                    structurally_compatible_but_unverified = True
                    reasons.append(
                        "hard constraint qualification unavailable in frozen CapabilityMeta: "
                        + ", ".join(sorted(hard_constraints))
                    )
                if reasons:
                    rejected.append(CandidateRejection(capability_id, tuple(reasons)))
                else:
                    compatible.append(capability_id)

            if compatible:
                satisfied.append(
                    SatisfiedRequirement(
                        requirement_id=requirement.id,
                        compatible_capabilities=tuple(compatible),
                    )
                )
            else:
                gap_reason: GapReason = (
                    "constraints_unverified"
                    if structurally_compatible_but_unverified
                    else "contract_incompatible"
                )
                resolution_class, genesis_eligible = _gap_disposition(gap_reason)
                gaps.append(
                    CapabilityGap(
                        requirement_id=requirement.id,
                        reason=gap_reason,
                        resolution_class=resolution_class,
                        genesis_eligible=genesis_eligible,
                        provides=tuple(requirement.provides),
                        requires=tuple(requirement.requires),
                        input_ports=tuple(
                            port.model_dump(mode="json") for port in requirement.input_ports
                        ),
                        output_ports=tuple(
                            port.model_dump(mode="json") for port in requirement.output_ports
                        ),
                        constraints=constraints.model_dump(mode="json", exclude_none=True),
                        candidate_rejections=tuple(rejected),
                    )
                )

        analysis = CapabilityGapAnalysis(
            schema=self.SCHEMA,
            goal_outcome=goal.primary_outcome,
            goal_constraints=goal.constraints,
            situation=situation.model_dump(mode="json"),
            goal_sha256=_canonical_goal_sha256(goal),
            requirement_catalog_sha256=catalog.sha256,
            registry_sha256=registry_sha256(registry),
            satisfied=tuple(satisfied),
            gaps=tuple(gaps),
        )
        canonical = json.dumps(
            analysis.payload_without_fingerprint(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return replace(analysis, fingerprint=hashlib.sha256(canonical).hexdigest())

    @staticmethod
    def write_json(analysis: CapabilityGapAnalysis, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(analysis.to_json() + "\n", encoding="utf-8")
        return target
