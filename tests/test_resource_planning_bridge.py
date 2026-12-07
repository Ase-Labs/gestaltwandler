from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from gestaltwandler.capability_package import CapabilityPackage
from gestaltwandler.compact_dna import load_compact_registry
from gestaltwandler.edge import EdgeBudgetCatalog
from gestaltwandler.experience import canonical_sha256
from gestaltwandler.goal_model import GoalModel
from gestaltwandler.mission import MissionReference
from gestaltwandler.resource_planning import (
    IsolationPlanningEvidence,
    PlanningApplicationContext,
    ResourceAwareMissionResolver,
    ResourcePlanningContract,
    TransformerIdentityCatalog,
)
from gestaltwandler.resource_planning_cli import run_reference


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "data" / "isolation" / "windows" / "windows_capability_isolation_evidence.json"
CONTRACT = ROOT / "config" / "resource_planning" / "planning_bridge_contract.yaml"
APPLICATION = ROOT / "config" / "resource_planning" / "reference_application.yaml"
ARTIFACT = ROOT / "data" / "mission" / "mission_registry.gwdna"
EXPECTED_HW = "3af60baabe8c3237bef351a29ec5e127dddae9f354372fb3f01ab2ccd08b5a88"
EXPECTED_SCOPE = "99f65ba4013248e9eb7dd1a3df0ffd4ab3c6246212fa67ee730df66364db9bf6"
EXPECTED_EVIDENCE = "b2cee3c21909d0cf34b3ebfa72e380590cd17d63946d9457a4caf1cb9e0ef6aa"


def _inputs():
    registry = load_compact_registry(ARTIFACT)
    catalog = EdgeBudgetCatalog.from_yaml(ROOT / "config" / "mission" / "capability_budgets.yaml")
    goal = GoalModel.from_yaml(ROOT / "config" / "mission" / "goal.yaml")
    mission = MissionReference.from_yaml(ROOT / "config" / "mission" / "reference_mission.yaml")
    profile = mission.snapshots[1].profile
    planning = IsolationPlanningEvidence.from_files(EVIDENCE, CONTRACT)
    resolver = ResourceAwareMissionResolver(planning)
    application = PlanningApplicationContext.from_yaml(APPLICATION)
    return registry, catalog, goal, profile, planning, resolver, application


def test_contract_is_ranking_only_and_bound_to_frozen_gw020() -> None:
    contract = ResourcePlanningContract.from_yaml(CONTRACT)
    assert contract.authority == "ranking_only"
    assert contract.source.hardware_identity_sha256 == EXPECTED_HW
    assert contract.source.scope_sha256 == EXPECTED_SCOPE
    assert contract.source.evidence_fingerprint == EXPECTED_EVIDENCE
    assert contract.source.workload_class == "mission.analysis.reference_payload.v1"
    assert contract.source.environment_class == "fresh_python_process.capability_isolation.v1"
    assert contract.application.target_hardware_identity_sha256 == EXPECTED_HW
    assert contract.application.profile_ids == ("mission.gpu_lost",)
    assert contract.may_change_hard_feasibility is False
    assert contract.may_replace_ram_peak_mb is False
    assert contract.may_replace_cpu_units is False
    assert contract.may_replace_transition_cost_units is False
    assert all(rule.target_dimension.startswith("observed.") for rule in contract.capability_rules + contract.transition_rules)


def test_contract_rejects_planning_dimension_authority(tmp_path: Path) -> None:
    raw = CONTRACT.read_text(encoding="utf-8").replace(
        "observed.materialization.incremental_working_set",
        "ram_peak_mb",
    )
    path = tmp_path / "bad.yaml"
    path.write_text(raw, encoding="utf-8")
    with pytest.raises(ValueError, match="observed"):
        ResourcePlanningContract.from_yaml(path)


def test_contract_rejects_non_finite_weight(tmp_path: Path) -> None:
    raw = CONTRACT.read_text(encoding="utf-8").replace("weight: 4.0", "weight: .inf", 1)
    path = tmp_path / "bad_weight.yaml"
    path.write_text(raw, encoding="utf-8")
    with pytest.raises(ValueError):
        ResourcePlanningContract.from_yaml(path)


def test_source_evidence_revalidated_before_use(tmp_path: Path) -> None:
    evidence = json.loads(EVIDENCE.read_text(encoding="utf-8"))
    evidence["profiles"]["capability_profiles"][0]["execution_wall_time_ns"]["p95"] += 1
    path = tmp_path / "tampered.json"
    path.write_text(json.dumps(evidence), encoding="utf-8")
    with pytest.raises(ValueError):
        IsolationPlanningEvidence.from_files(path, CONTRACT)


def test_ranking_is_metadata_only_and_does_not_materialize_code() -> None:
    registry, catalog, goal, profile, _planning, resolver, application = _inputs()
    assert registry.materialized_count == 0
    decision = resolver.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application)
    assert decision.selected_capability == "mission.analysis.balanced_cpu"
    assert registry.materialized_count == 0


def test_hard_infeasible_candidate_cannot_be_rescued_by_evidence() -> None:
    registry, catalog, goal, profile, _planning, resolver, application = _inputs()
    decision = resolver.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application)
    rich = next(item for item in decision.evaluations if item.base.capability_id == "mission.analysis.rich_gpu")
    assert rich.base.feasible is False
    assert "gpu_unavailable" in rich.base.rejection_reasons
    assert rich.calibrated_score is None


def test_missing_profile_disables_capability_evidence_for_entire_cohort() -> None:
    registry, catalog, goal, profile, planning, _resolver, application = _inputs()

    class MissingProfileView:
        contract = planning.contract

        @staticmethod
        def preflight_integrity() -> None:
            planning.preflight_integrity()

        @staticmethod
        def capability_profile(package):
            if package.meta.id == "mission.analysis.low_power.full":
                return None
            return planning.capability_profile(package)

        @staticmethod
        def transition_profile(source_package, target_package, *, transformer_catalog=None):
            return planning.transition_profile(
                source_package, target_package, transformer_catalog=transformer_catalog
            )

    resolver = ResourceAwareMissionResolver(MissingProfileView())
    decision = resolver.resolve(
        registry=registry, catalog=catalog, profile=profile, goal=goal,
        application_context=application,
    )
    assert decision.capability_dimensions_enabled is False
    assert decision.selected_capability == decision.base_selected == "mission.analysis.balanced_cpu"
    for item in decision.evaluations:
        if item.base.feasible:
            assert item.capability_signal.penalty == 0.0
            assert item.calibrated_score == item.base.score


def test_in_memory_profile_removal_after_validation_is_blocked() -> None:
    registry, catalog, goal, profile, planning, resolver, application = _inputs()
    planning.capabilities.pop("mission.analysis.low_power.full")
    with pytest.raises(RuntimeError, match="index drift"):
        resolver.resolve(
            registry=registry, catalog=catalog, profile=profile, goal=goal,
            application_context=application,
        )


def test_numeric_evidence_mutation_after_validation_is_blocked() -> None:
    registry, catalog, goal, profile, planning, resolver, application = _inputs()
    before = resolver.resolve(
        registry=registry, catalog=catalog, profile=profile, goal=goal,
        application_context=application,
    )
    planning.capabilities["mission.analysis.balanced_cpu"]["materialization_incremental_peak_rss_bytes"]["p95"] = 10**15
    with pytest.raises(RuntimeError, match="pre-use revalidation"):
        resolver.resolve(
            registry=registry, catalog=catalog, profile=profile, goal=goal,
            application_context=application,
        )
    assert before.source_evidence_fingerprint == EXPECTED_EVIDENCE


def test_contract_mutation_after_validation_is_blocked() -> None:
    registry, catalog, goal, profile, planning, resolver, application = _inputs()
    planning.contract.capability_rules[0].weight = 99.0
    with pytest.raises(RuntimeError, match="contract drift"):
        resolver.resolve(
            registry=registry, catalog=catalog, profile=profile, goal=goal,
            application_context=application,
        )


def test_application_scope_mismatch_is_blocked() -> None:
    registry, catalog, goal, profile, _planning, resolver, application = _inputs()
    wrong = application.model_copy(update={"workload_class": "unrelated.workload.v1"})
    with pytest.raises(RuntimeError, match="application scope mismatch"):
        resolver.resolve(
            registry=registry, catalog=catalog, profile=profile, goal=goal,
            application_context=wrong,
        )


def test_goal_drift_is_blocked_by_application_binding() -> None:
    registry, catalog, goal, profile, _planning, resolver, application = _inputs()
    wrong_goal = goal.model_copy(update={
        "constraints": {**goal.constraints, "quality": {"minimum": 0.81}}
    })
    with pytest.raises(RuntimeError, match="application goal drift"):
        resolver.resolve(
            registry=registry, catalog=catalog, profile=profile, goal=wrong_goal,
            application_context=application,
        )


def test_registry_drift_is_blocked_by_application_binding() -> None:
    _registry, catalog, goal, profile, _planning, resolver, application = _inputs()
    wrong_registry = load_compact_registry(ROOT / "data" / "compact_dna" / "stateful_registry.gwdna")
    with pytest.raises(RuntimeError, match="application registry drift"):
        resolver.resolve(
            registry=wrong_registry, catalog=catalog, profile=profile, goal=goal,
            application_context=application,
        )


def test_profile_outside_frozen_application_scope_is_blocked() -> None:
    registry, catalog, goal, _profile, _planning, resolver, application = _inputs()
    mission = MissionReference.from_yaml(ROOT / "config" / "mission" / "reference_mission.yaml")
    other_profile = mission.snapshots[2].profile
    with pytest.raises(RuntimeError, match="outside frozen application scope"):
        resolver.resolve(
            registry=registry, catalog=catalog, profile=other_profile, goal=goal,
            application_context=application,
        )


def test_exact_artifact_drift_blocks_profile_use() -> None:
    registry, _catalog, _goal, _profile, planning, _resolver, _application = _inputs()
    package = registry.get("mission.analysis.balanced_cpu")
    bad_meta = package.meta.model_copy(update={"code_sha256": "0" * 64})
    bad_package = CapabilityPackage(meta=bad_meta, execute=package.execute)
    with pytest.raises(RuntimeError, match="artifact drift"):
        planning.capability_profile(bad_package)



def test_real_materialization_state_can_change_ranking_but_not_feasibility() -> None:
    registry, catalog, goal, profile, _planning, resolver, application = _inputs()
    cold = resolver.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application)
    assert cold.base_selected == cold.selected_capability == "mission.analysis.balanced_cpu"

    registry.get("mission.analysis.low_power.full").export_state()
    warm = resolver.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application)
    assert warm.base_selected == "mission.analysis.balanced_cpu"
    assert warm.selected_capability == "mission.analysis.low_power.full"
    assert {item.base.capability_id for item in warm.evaluations if item.base.feasible} == {
        item.base.capability_id for item in cold.evaluations if item.base.feasible
    }


def test_once_both_candidates_are_materialized_base_preference_returns() -> None:
    registry, catalog, goal, profile, _planning, resolver, application = _inputs()
    registry.get("mission.analysis.low_power.full").export_state()
    warm_low = resolver.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application)
    assert warm_low.selected_capability == "mission.analysis.low_power.full"
    registry.get("mission.analysis.balanced_cpu").export_state()
    both = resolver.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application)
    assert both.selected_capability == "mission.analysis.balanced_cpu"
    assert both.materialized_ids == (
        "mission.analysis.balanced_cpu",
        "mission.analysis.low_power.full",
    )


def test_transition_dimension_is_disabled_when_exact_pair_coverage_is_incomplete() -> None:
    registry, catalog, goal, profile, _planning, resolver, application = _inputs()
    registry.get("mission.analysis.low_power.full").export_state()
    decision = resolver.resolve(
        registry=registry,
        catalog=catalog,
        profile=profile,
        goal=goal,
        application_context=application,
        current_analysis="mission.analysis.low_power.full",
    )
    assert decision.transition_dimensions_enabled is False
    balanced = next(item for item in decision.evaluations if item.base.capability_id == "mission.analysis.balanced_cpu")
    assert balanced.transition_signal is not None
    assert balanced.transition_signal.exact_profile_available is False
    assert balanced.transition_signal.penalty == 0.0


def test_unmaterialized_current_analysis_is_rejected_as_inconsistent_runtime_state() -> None:
    registry, catalog, goal, profile, _planning, resolver, application = _inputs()
    with pytest.raises(RuntimeError, match="current analysis must be materialized"):
        resolver.resolve(
            registry=registry, catalog=catalog, profile=profile, goal=goal,
            application_context=application,
            current_analysis="mission.analysis.low_power.full",
        )


def test_known_exact_transition_evidence_is_available_without_new_authority() -> None:
    registry, _catalog, _goal, _profile, _planning, resolver, _application = _inputs()
    signal = resolver.known_transition_signal(
        registry=registry,
        source_id="mission.analysis.low_power.full",
        target_id="mission.analysis.low_power.degraded",
    )
    assert signal["available"] is True
    assert signal["authority"] == "ranking_only_when_cohort_coverage_complete"
    assert signal["transition_wall_time_ns_p95"] == 1_215_700
    assert signal["transition_incremental_peak_rss_bytes_p95"] == 36_864
    assert registry.materialized_count == 0


def test_transformer_bound_transition_requires_exact_transformer_identity() -> None:
    _registry, _catalog, _goal, _profile, _planning, resolver, _application = _inputs()
    stateful = load_compact_registry(ROOT / "data" / "compact_dna" / "stateful_registry.gwdna")

    unavailable = resolver.known_transition_signal(
        registry=stateful,
        source_id="compress.fast.stateful",
        target_id="compress.strong.stateful",
    )
    assert unavailable["available"] is False

    transformers = TransformerIdentityCatalog.from_manifest_dir(ROOT / "config" / "state_transformers")
    signal = resolver.known_transition_signal(
        registry=stateful,
        source_id="compress.fast.stateful",
        target_id="compress.strong.stateful",
        transformer_catalog=transformers,
    )
    assert signal["available"] is True
    assert stateful.materialized_count == 0

    transformers._identities["state.compression_progress.v1_to_v2"]["code_sha256"] = "0" * 64
    with pytest.raises(RuntimeError, match="transformer evidence artifact drift"):
        resolver.known_transition_signal(
            registry=stateful,
            source_id="compress.fast.stateful",
            target_id="compress.strong.stateful",
            transformer_catalog=transformers,
        )



def test_decision_fingerprint_is_deterministic_for_same_materialization_state() -> None:
    registry, catalog, goal, profile, _planning, resolver, application = _inputs()
    first = resolver.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application)
    second = resolver.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application)
    assert first.fingerprint == second.fingerprint
    registry.get("mission.analysis.low_power.full").export_state()
    third = resolver.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application)
    assert third.fingerprint != first.fingerprint


def test_decision_fingerprint_is_recomputable_from_serialized_decision() -> None:
    registry, catalog, goal, profile, _planning, resolver, application = _inputs()
    decision = resolver.resolve(
        registry=registry, catalog=catalog, profile=profile, goal=goal,
        application_context=application,
    )
    serialized = decision.to_dict()
    claimed = serialized.pop("fingerprint")
    assert canonical_sha256(serialized) == claimed


def test_reference_demonstrator_proves_cold_warm_and_both_warm_behavior() -> None:
    result = run_reference(ROOT)
    assert result["authority"] == "ranking_only"
    assert result["hard_feasibility_changed"] is False
    assert result["cold"]["selected_capability"] == "mission.analysis.balanced_cpu"
    assert result["low_power_only_materialized"]["decision"]["selected_capability"] == "mission.analysis.low_power.full"
    assert result["balanced_and_low_power_materialized"]["decision"]["selected_capability"] == "mission.analysis.balanced_cpu"
    assert result["boundaries"]["observed_values_may_replace_ram_peak_mb"] is False
