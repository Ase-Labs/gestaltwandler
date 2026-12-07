from __future__ import annotations

from pathlib import Path

import pytest

from gestaltwandler.compact_dna import load_compact_registry
from gestaltwandler.edge import (
    EdgeBudgetCatalog,
    EdgeCapabilityBudget,
    EdgeDemonstrator,
    EdgeHardwareProfile,
    EdgeResolver,
)
from gestaltwandler.goal_model import GoalModel


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def result():
    return EdgeDemonstrator(ROOT).run()


def _evaluation(run, capability_id):
    return next(item for item in run.selection.evaluations if item.capability_id == capability_id)


def test_gw014_same_goal_input_and_dna_produce_different_edge_gestalts(result):
    assert result.high.selection.selected_capability == "edge.analysis.rich_gpu"
    assert result.low.selection.selected_capability == "edge.analysis.minimal_cpu"
    assert result.high.selection.selected_capability != result.low.selection.selected_capability
    assert result.high.receipt["sha256"] == result.input_sha256
    assert result.low.receipt["sha256"] == result.input_sha256


def test_gw014_high_profile_selects_highest_quality_feasible_local_candidate(result):
    rich = _evaluation(result.high, "edge.analysis.rich_gpu")
    assert rich.feasible is True
    assert rich.requires_gpu is True
    assert result.high.receipt["mode"] == "rich_gpu"
    assert result.high.receipt["quality"] == pytest.approx(0.97)


def test_gw014_low_profile_selects_minimal_cpu_candidate(result):
    minimal = _evaluation(result.low, "edge.analysis.minimal_cpu")
    assert minimal.feasible is True
    assert minimal.ram_peak_mb <= result.low.profile.ram_budget_mb
    assert minimal.cpu_units <= result.low.profile.cpu_budget_units
    assert minimal.resident_storage_mb <= result.low.profile.storage_budget_mb
    assert minimal.energy_j <= result.low.profile.energy_budget_j
    assert result.low.receipt["mode"] == "minimal_cpu"


def test_gw014_low_profile_rejects_rich_candidate_for_explicit_budget_and_hardware_reasons(result):
    rich = _evaluation(result.low, "edge.analysis.rich_gpu")
    assert rich.feasible is False
    assert set(rich.rejection_reasons) >= {
        "ram_budget_exceeded",
        "storage_budget_exceeded",
        "cpu_budget_exceeded",
        "energy_budget_exceeded",
        "gpu_unavailable",
    }


def test_gw014_low_profile_rejects_balanced_candidate_when_cpu_and_energy_do_not_fit(result):
    balanced = _evaluation(result.low, "edge.analysis.balanced_cpu")
    assert balanced.feasible is False
    assert "cpu_budget_exceeded" in balanced.rejection_reasons
    assert "energy_budget_exceeded" in balanced.rejection_reasons


def test_gw014_offline_policy_blocks_network_candidate_even_when_quality_is_highest(result):
    for run in (result.high, result.low):
        cloud = _evaluation(run, "edge.analysis.cloud")
        assert cloud.quality_estimate == pytest.approx(0.99)
        assert cloud.feasible is False
        assert "offline_policy_violation" in cloud.rejection_reasons
        assert "network_unavailable" in cloud.rejection_reasons


def test_gw014_candidate_resolution_and_composition_remain_metadata_only(result):
    assert result.high.materialized_before_execution == ()
    assert result.low.materialized_before_execution == ()
    assert "edge.analysis.balanced_cpu" not in result.high.materialized_after_execution
    assert "edge.analysis.minimal_cpu" not in result.high.materialized_after_execution
    assert "edge.analysis.rich_gpu" not in result.low.materialized_after_execution
    assert "edge.analysis.balanced_cpu" not in result.low.materialized_after_execution


def test_gw014_only_selected_three_stage_gestalt_materializes_per_profile(result):
    assert set(result.high.materialized_after_execution) == {
        "edge.payload.source", "edge.analysis.rich_gpu", "edge.result.sink"
    }
    assert set(result.low.materialized_after_execution) == {
        "edge.payload.source", "edge.analysis.minimal_cpu", "edge.result.sink"
    }


def test_gw014_same_semantic_result_contract_is_preserved_across_profiles(result):
    for run in (result.high, result.low):
        assert run.receipt["accepted"] is True
        assert run.receipt["byte_count"] == 133000
        assert run.receipt["sha256"] == result.input_sha256
        assert run.receipt["quality"] >= 0.80
        assert run.execution.gestalt[0] == "edge.payload.source"
        assert run.execution.gestalt[-1] == "edge.result.sink"


def test_gw014_budget_catalog_is_bound_to_exact_compiled_capability_meta():
    demo = EdgeDemonstrator(ROOT)
    artifact, _ = demo.compile_edge_dna()
    registry = load_compact_registry(artifact)
    catalog = EdgeBudgetCatalog.from_yaml(ROOT / "config" / "edge" / "capability_budgets.yaml")
    entries = list(catalog.entries)
    target = next(i for i, item in enumerate(entries) if item.capability_id == "edge.analysis.rich_gpu")
    entries[target] = entries[target].model_copy(update={"capability_meta_sha256": "0" * 64})
    drifted = catalog.model_copy(update={"entries": entries})
    high, _ = demo._profiles()
    goal = GoalModel.from_yaml(ROOT / "config" / "edge" / "goal.yaml")
    with pytest.raises(RuntimeError, match="budget/meta binding drift"):
        EdgeResolver().resolve(registry=registry, catalog=drifted, profile=high, goal=goal)


def test_gw014_no_candidate_is_selected_when_hard_budget_envelope_is_impossible():
    demo = EdgeDemonstrator(ROOT)
    artifact, _ = demo.compile_edge_dna()
    registry = load_compact_registry(artifact)
    catalog = EdgeBudgetCatalog.from_yaml(ROOT / "config" / "edge" / "capability_budgets.yaml")
    goal = GoalModel.from_yaml(ROOT / "config" / "edge" / "goal.yaml")
    impossible = EdgeHardwareProfile(
        id="edge.impossible",
        ram_budget_mb=1,
        storage_budget_mb=1,
        cpu_budget_units=0.01,
        energy_budget_j=0.01,
        gpu_available=False,
        network_available=False,
        offline_required=True,
    )
    with pytest.raises(RuntimeError, match="No Edge capability satisfies profile"):
        EdgeResolver().resolve(registry=registry, catalog=catalog, profile=impossible, goal=goal)


def test_gw014_decision_fingerprint_is_reproducible(result):
    second = EdgeDemonstrator(ROOT).run()
    assert second.decision_fingerprint == result.decision_fingerprint
    assert second.compact_dna_fingerprint == result.compact_dna_fingerprint
    assert second.high.receipt == result.high.receipt
    assert second.low.receipt == result.low.receipt


def test_gw014_rich_gpu_requirement_is_behaviorally_enforced():
    from gestaltwandler.bootstrap import load_registry

    registry = load_registry(ROOT / "config" / "edge_capabilities")
    rich = registry.get("edge.analysis.rich_gpu")
    payload = (ROOT / "data" / "input" / "sample.txt").read_bytes()
    with pytest.raises(RuntimeError, match="requires an available GPU profile"):
        rich.execute(payload, {"gpu_available": False})


def test_gw014_network_requirement_is_behaviorally_enforced():
    from gestaltwandler.bootstrap import load_registry

    registry = load_registry(ROOT / "config" / "edge_capabilities")
    cloud = registry.get("edge.analysis.cloud")
    payload = (ROOT / "data" / "input" / "sample.txt").read_bytes()
    with pytest.raises(RuntimeError, match="requires network availability"):
        cloud.execute(payload, {"network_available": False})


def test_gw014_edge_budget_is_for_complete_three_stage_gestalt(result):
    minimal = _evaluation(result.low, "edge.analysis.minimal_cpu")
    # Sidecar analysis-only values are 60 MB storage and 2.5 J. The evaluated
    # values include source + selected analysis + sink.
    assert minimal.resident_storage_mb == pytest.approx(80.0)
    assert minimal.energy_j == pytest.approx(2.9)
    assert minimal.ram_peak_mb == pytest.approx(384.0)
    assert minimal.cpu_units == pytest.approx(1.0)


def test_gw014_sidecar_quality_estimate_cannot_authorize_hard_goal_quality():
    demo = EdgeDemonstrator(ROOT)
    artifact, _ = demo.compile_edge_dna()
    registry = load_compact_registry(artifact)
    catalog = EdgeBudgetCatalog.from_yaml(ROOT / "config" / "edge" / "capability_budgets.yaml")
    entries = list(catalog.entries)
    target = next(i for i, item in enumerate(entries) if item.capability_id == "edge.analysis.minimal_cpu")
    entries[target] = entries[target].model_copy(update={"expected_quality_estimate": 0.01})
    changed = catalog.model_copy(update={"entries": entries})
    _, low = demo._profiles()
    goal = GoalModel.from_yaml(ROOT / "config" / "edge" / "goal.yaml")
    selection = EdgeResolver().resolve(registry=registry, catalog=changed, profile=low, goal=goal)
    # minimal is the only deployment-feasible local candidate in LOW and remains
    # feasible. The sidecar estimate is ranking information, not hard authority.
    minimal = next(item for item in selection.evaluations if item.capability_id == "edge.analysis.minimal_cpu")
    assert minimal.feasible is True
    assert "quality_below_goal" not in minimal.rejection_reasons


def test_gw014_hard_goal_quality_is_enforced_as_runtime_postcondition():
    from gestaltwandler.runtime_executor import ExecutionResult

    goal = GoalModel.from_yaml(ROOT / "config" / "edge" / "goal.yaml")
    fake = ExecutionResult(
        output={"accepted": True, "quality": 0.79},
        gestalt=("edge.payload.source", "edge.analysis.fake", "edge.result.sink"),
    )
    with pytest.raises(RuntimeError, match="runtime quality postcondition failed"):
        EdgeDemonstrator._validate_runtime_goal_constraints(goal, fake)


def test_gw014_goal_offline_constraint_cannot_be_weakened_by_hardware_profile():
    demo = EdgeDemonstrator(ROOT)
    artifact, _ = demo.compile_edge_dna()
    registry = load_compact_registry(artifact)
    catalog = EdgeBudgetCatalog.from_yaml(ROOT / "config" / "edge" / "capability_budgets.yaml")
    goal = GoalModel.from_yaml(ROOT / "config" / "edge" / "goal.yaml")
    permissive_network_profile = EdgeHardwareProfile(
        id="edge.network_available",
        ram_budget_mb=16384,
        storage_budget_mb=4096,
        cpu_budget_units=8.0,
        energy_budget_j=50.0,
        gpu_available=True,
        network_available=True,
        offline_required=False,
    )
    selection = EdgeResolver().resolve(
        registry=registry,
        catalog=catalog,
        profile=permissive_network_profile,
        goal=goal,
    )
    cloud = next(item for item in selection.evaluations if item.capability_id == "edge.analysis.cloud")
    assert cloud.feasible is False
    assert "offline_policy_violation" in cloud.rejection_reasons


def test_gw014_edge_resolver_does_not_apply_domain_mapping_to_unrelated_goal():
    demo = EdgeDemonstrator(ROOT)
    artifact, _ = demo.compile_edge_dna()
    registry = load_compact_registry(artifact)
    catalog = EdgeBudgetCatalog.from_yaml(ROOT / "config" / "edge" / "capability_budgets.yaml")
    high, _ = demo._profiles()
    unrelated = GoalModel.model_validate({
        "outcomes": [{"type": "data_stored"}],
        "constraints": {},
        "preferences": {},
    })
    with pytest.raises(RuntimeError, match="supports exactly the edge_analysis_completed outcome"):
        EdgeResolver().resolve(registry=registry, catalog=catalog, profile=high, goal=unrelated)
