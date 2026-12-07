from __future__ import annotations

import json
from pathlib import Path

import pytest

from gestaltwandler.bootstrap import load_registry
from gestaltwandler.capability_gap import (
    CapabilityGapDetector,
    CapabilityRequirementSpec,
    RequirementCatalogSpec,
    RequirementExpansionError,
    OutcomeRequirementRule,
    GapContractError,
)
from gestaltwandler.capability_package import CapabilityPackage
from gestaltwandler.capability_registry import CapabilityRegistry
from gestaltwandler.goal_model import GoalModel
from gestaltwandler.meta_schema import CapabilityMeta, PortSpec
from gestaltwandler.situation_model import SituationModel

ROOT = Path(__file__).resolve().parents[1]


def _base_registry() -> CapabilityRegistry:
    return load_registry(ROOT / "config" / "capabilities")


def _goal() -> GoalModel:
    return GoalModel.from_yaml(ROOT / "config" / "goals" / "terrain_assessed.yaml")




def _unconstrained_goal() -> GoalModel:
    return GoalModel.model_validate({"outcomes": [{"type": "terrain_assessed"}]})


def _situation() -> SituationModel:
    return SituationModel.from_yaml(ROOT / "config" / "situations" / "gap_cpu_only_offline.yaml")


def _catalog() -> RequirementCatalogSpec:
    return RequirementCatalogSpec.from_yaml(
        ROOT / "config" / "requirements" / "outcome_requirements.yaml"
    )


def _terrain_capability(*, output_type: str = "data.terrain.classification.v1") -> CapabilityPackage:
    def execute(payload: object, context: dict) -> object:
        return {"terrain": "flat"}

    meta = CapabilityMeta.model_validate(
        {
            "id": "terrain.classifier.demo",
            "version": "0.8.0",
            "kind": "transform",
            "provides": ["terrain_classification"],
            "requires": [],
            "input_ports": [
                {
                    "name": "image",
                    "type": "data.image.rgb.v1",
                    "runtime": "bytes",
                }
            ],
            "output_ports": [
                {
                    "name": "terrain",
                    "type": output_type,
                    "runtime": "mapping",
                }
            ],
            "context_inputs": [],
            "implementation": "gestaltwandler.implementations:compress_fast",
            "code_sha256": "0" * 64,
            "resources": {"cpu_cost": 0.4, "storage_factor": 1.0},
            "purpose": "Demo terrain classifier",
            "owner": "test",
            "status": "experimental",
            "architecture_reference": "MASTER_PROJECT.md#GW-008",
            "current_work": "GW-008 test",
            "invariants": ["offline_operation"],
        }
    )
    return CapabilityPackage(meta=meta, execute=execute)


def test_missing_capability_is_formalized_with_exact_contract_and_constraints():
    analysis = CapabilityGapDetector().analyze(
        goal=_goal(), situation=_situation(), registry=_base_registry(), catalog=_catalog()
    )
    assert analysis.status == "gap"
    assert len(analysis.gaps) == 1
    gap = analysis.gaps[0]
    assert gap.requirement_id == "terrain_classification"
    assert gap.reason == "no_provider"
    assert gap.provides == ("terrain_classification",)
    assert gap.input_ports[0]["type"] == "data.image.rgb.v1"
    assert gap.output_ports[0]["type"] == "data.terrain.classification.v1"
    assert gap.constraints == {"cpu_only": True, "offline": True, "quality_min": 0.8}


def test_goal_remains_outcome_not_requested_implementation():
    goal = _goal()
    assert goal.primary_outcome == "terrain_assessed"
    assert "terrain_classification" not in json.dumps(goal.model_dump(mode="json"))
    assert _catalog().requirements_for(goal.primary_outcome)[0].id == "terrain_classification"


def test_unknown_outcome_is_planner_knowledge_gap_not_falsely_a_capability_gap():
    goal = GoalModel.model_validate({"outcomes": [{"type": "unknown_outcome"}]})
    with pytest.raises(RequirementExpansionError, match="No deterministic requirement-expansion rule"):
        CapabilityGapDetector().analyze(
            goal=goal, situation=_situation(), registry=_base_registry(), catalog=_catalog()
        )


def test_semantic_provider_with_wrong_typed_contract_is_rejected():
    registry = _base_registry()
    registry.register(_terrain_capability(output_type="data.terrain.WRONG.v1"))
    analysis = CapabilityGapDetector().analyze(
        goal=_goal(), situation=_situation(), registry=registry, catalog=_catalog()
    )
    assert analysis.status == "gap"
    gap = analysis.gaps[0]
    assert gap.reason == "contract_incompatible"
    assert gap.candidate_rejections[0].capability_id == "terrain.classifier.demo"
    assert "output port contract mismatch" in gap.candidate_rejections[0].reasons


def test_compatible_provider_satisfies_unconstrained_requirement_and_removes_gap():
    registry = _base_registry()
    registry.register(_terrain_capability())
    analysis = CapabilityGapDetector().analyze(
        goal=_unconstrained_goal(), situation=_situation(), registry=registry, catalog=_catalog()
    )
    assert analysis.status == "satisfied"
    assert analysis.gaps == ()
    assert analysis.satisfied[0].requirement_id == "terrain_classification"
    assert analysis.satisfied[0].compatible_capabilities == ("terrain.classifier.demo",)


def test_structurally_compatible_provider_does_not_fake_hard_constraint_qualification():
    registry = _base_registry()
    registry.register(_terrain_capability())
    analysis = CapabilityGapDetector().analyze(
        goal=_goal(), situation=_situation(), registry=registry, catalog=_catalog()
    )
    assert analysis.status == "gap"
    assert analysis.gaps[0].reason == "constraints_unverified"
    assert "hard constraint qualification unavailable" in analysis.gaps[0].candidate_rejections[0].reasons[0]


def test_multiple_goal_outcomes_are_not_silently_partially_analyzed():
    goal = GoalModel.model_validate(
        {"outcomes": [{"type": "terrain_assessed"}, {"type": "data_stored"}]}
    )
    with pytest.raises(GapContractError, match="exactly one goal outcome"):
        CapabilityGapDetector().analyze(
            goal=goal, situation=_situation(), registry=_base_registry(), catalog=_catalog()
        )


def test_gap_fingerprint_is_deterministic():
    detector = CapabilityGapDetector()
    first = detector.analyze(
        goal=_goal(), situation=_situation(), registry=_base_registry(), catalog=_catalog()
    )
    second = detector.analyze(
        goal=_goal(), situation=_situation(), registry=_base_registry(), catalog=_catalog()
    )
    assert first.fingerprint == second.fingerprint
    assert first.registry_sha256 == second.registry_sha256
    assert first.requirement_catalog_sha256 == second.requirement_catalog_sha256


def test_gap_is_bound_to_registry_semantic_state_not_only_capability_ids():
    registry = _base_registry()
    first = CapabilityGapDetector().analyze(
        goal=_goal(), situation=_situation(), registry=registry, catalog=_catalog()
    )

    original = registry.get("compress.fast")
    payload = original.meta.model_dump()
    payload["resources"]["cpu_cost"] += 0.03125
    changed = CapabilityPackage(meta=CapabilityMeta.model_validate(payload), execute=original.execute)
    altered = CapabilityRegistry()
    for cap in registry.all():
        altered.register(changed if cap.meta.id == "compress.fast" else cap)

    second = CapabilityGapDetector().analyze(
        goal=_goal(), situation=_situation(), registry=altered, catalog=_catalog()
    )
    assert first.registry_sha256 != second.registry_sha256
    assert first.fingerprint != second.fingerprint


def test_requirement_catalog_hash_changes_when_contract_changes():
    catalog = _catalog()
    requirement = catalog.requirements_for("terrain_assessed")[0]
    changed_requirement = CapabilityRequirementSpec(
        id=requirement.id,
        provides=requirement.provides,
        requires=requirement.requires,
        input_ports=requirement.input_ports,
        output_ports=[
            PortSpec(name="terrain", type="data.terrain.classification.v2", runtime="mapping")
        ],
    )
    changed = RequirementCatalogSpec(
        rules=[OutcomeRequirementRule(outcome="terrain_assessed", requirements=[changed_requirement])]
    )
    assert catalog.sha256 != changed.sha256


def test_written_gap_json_contains_no_generated_implementation_or_agent_assignment(tmp_path):
    analysis = CapabilityGapDetector().analyze(
        goal=_goal(), situation=_situation(), registry=_base_registry(), catalog=_catalog()
    )
    path = CapabilityGapDetector.write_json(analysis, tmp_path / "gap.json")
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["status"] == "gap"
    assert payload["gaps"][0]["requirement_id"] == "terrain_classification"
    text = path.read_text(encoding="utf-8")
    assert "implementation" not in text
    assert "next_role" not in text
    assert "generated_code" not in text


def test_no_provider_is_explicitly_genesis_eligible():
    analysis = CapabilityGapDetector().analyze(
        goal=_goal(), situation=_situation(), registry=_base_registry(), catalog=_catalog()
    )
    gap = analysis.gaps[0]
    assert gap.reason == "no_provider"
    assert gap.resolution_class == "capability_missing"
    assert gap.genesis_eligible is True


def test_contract_incompatible_is_not_directly_genesis_eligible():
    registry = _base_registry()
    registry.register(_terrain_capability(output_type="data.terrain.WRONG.v1"))
    analysis = CapabilityGapDetector().analyze(
        goal=_goal(), situation=_situation(), registry=registry, catalog=_catalog()
    )
    gap = analysis.gaps[0]
    assert gap.reason == "contract_incompatible"
    assert gap.resolution_class == "capability_contract_gap"
    assert gap.genesis_eligible is False


def test_constraints_unverified_is_qualification_gap_not_genesis_input():
    registry = _base_registry()
    registry.register(_terrain_capability())
    analysis = CapabilityGapDetector().analyze(
        goal=_goal(), situation=_situation(), registry=registry, catalog=_catalog()
    )
    gap = analysis.gaps[0]
    assert gap.reason == "constraints_unverified"
    assert gap.resolution_class == "qualification_gap"
    assert gap.genesis_eligible is False


def test_gap_fingerprint_binds_complete_goal_not_only_outcome_and_constraints():
    detector = CapabilityGapDetector()
    base = detector.analyze(
        goal=_goal(), situation=_situation(), registry=_base_registry(), catalog=_catalog()
    )
    changed_goal = GoalModel.model_validate(
        {
            "outcomes": [{"type": "terrain_assessed", "region": "sector-7"}],
            "constraints": _goal().constraints,
            "preferences": {"explain_result": True},
        }
    )
    changed = detector.analyze(
        goal=changed_goal, situation=_situation(), registry=_base_registry(), catalog=_catalog()
    )
    assert base.goal_outcome == changed.goal_outcome
    assert base.goal_constraints == changed.goal_constraints
    assert base.goal_sha256 != changed.goal_sha256
    assert base.fingerprint != changed.fingerprint
