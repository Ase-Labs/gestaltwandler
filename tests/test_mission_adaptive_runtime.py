from __future__ import annotations

from pathlib import Path

import pytest

from gestaltwandler.compact_dna import load_compact_registry
from gestaltwandler.edge import EdgeBudgetCatalog
from gestaltwandler.goal_model import GoalModel
from gestaltwandler.mission import MissionAdaptiveRuntime, MissionReference


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def result():
    return MissionAdaptiveRuntime(ROOT).run()


def test_gw015_reference_mission_uses_nine_cycle_boundaries(result):
    assert len(result.cycles) == 9
    assert [cycle.cycle for cycle in result.cycles] == list(range(1, 10))


def test_gw015_re_resolve_changes_regular_gestalt_as_hardware_and_energy_change(result):
    assert [cycle.selected_analysis for cycle in result.cycles[:3]] == [
        "mission.analysis.rich_gpu",
        "mission.analysis.balanced_cpu",
        "mission.analysis.low_power.full",
    ]
    assert result.cycles[1].reconfiguration_event.mode == "re_resolve"
    assert result.cycles[2].reconfiguration_event.mode == "re_resolve"


def test_gw015_communication_loss_and_unexpected_observation_replan_without_unnecessary_morph(result):
    assert result.cycles[3].event == "communication_lost"
    assert result.cycles[4].event == "unexpected_observation"
    assert result.cycles[3].selected_analysis == "mission.analysis.low_power.full"
    assert result.cycles[4].selected_analysis == "mission.analysis.low_power.full"
    assert result.cycles[3].reconfiguration_event is None
    assert result.cycles[4].reconfiguration_event is None
    assert result.cycles[3].resolution.fingerprint != result.cycles[2].resolution.fingerprint
    assert result.cycles[4].snapshot_fingerprint != result.cycles[3].snapshot_fingerprint


def test_gw015_state_migration_preserves_one_continuous_analysis_state(result):
    assert [cycle.receipt["cycles_completed"] for cycle in result.cycles] == list(range(1, 10))
    assert [cycle.receipt["bytes_processed"] for cycle in result.cycles] == [133000 * i for i in range(1, 10)]
    migrations = [cycle.state_migration_event for cycle in result.cycles if cycle.state_migration_event]
    assert len(migrations) == 6
    assert all(item.exported_type == "edge.mission.analysis_state.v1" for item in migrations)
    assert all(item.imported_type == "edge.mission.analysis_state.v1" for item in migrations)
    assert all(item.transformer_id is None for item in migrations)


def test_gw015_degradation_is_used_only_after_regular_resolution_has_no_valid_gestalt(result):
    assert all(cycle.resolution.selected_capability is not None for cycle in result.cycles[:5])
    assert all(cycle.resolution.selected_capability is None for cycle in result.cycles[5:])
    assert [cycle.selected_analysis for cycle in result.cycles[5:]] == [
        "mission.analysis.low_power.degraded",
        "mission.analysis.low_power.fallback",
        "mission.analysis.low_power.minimal",
        "mission.analysis.safe_state",
    ]


def test_gw015_degradation_preserves_frozen_one_step_ladder(result):
    events = [cycle.degradation_event for cycle in result.cycles if cycle.degradation_event]
    assert [(event.source_level, event.target_level) for event in events] == [
        ("full", "degraded"),
        ("degraded", "fallback"),
        ("fallback", "minimal"),
        ("minimal", "safe_state"),
    ]
    assert all(event.trigger == "resource_limit" and event.resource == "cpu" for event in events)


def test_gw015_each_degradation_target_fits_complete_current_gestalt_budget(result):
    for cycle in result.cycles[5:]:
        target = cycle.selected_budget
        assert target.feasible is True
        assert target.capability_id == cycle.selected_analysis
        assert target.ram_peak_mb <= cycle.profile.ram_budget_mb
        assert target.resident_storage_mb <= cycle.profile.storage_budget_mb
        assert target.cpu_units <= cycle.profile.cpu_budget_units
        assert target.energy_j <= cycle.profile.energy_budget_j


def test_gw015_resolver_and_budget_filter_never_materialize_new_code(result):
    for cycle in result.cycles:
        assert cycle.materialized_after_resolution == cycle.materialized_before_resolution
    assert result.cycles[0].materialized_before_resolution == ()
    assert result.cycles[0].materialized_after_resolution == ()


def test_gw015_losing_candidates_remain_unloaded_until_they_become_selected(result):
    assert set(result.cycles[0].materialized_after_execution) == {
        "mission.payload.source",
        "mission.analysis.rich_gpu",
        "mission.result.sink",
    }
    assert "mission.analysis.low_power.degraded" not in result.cycles[4].materialized_after_execution
    assert "mission.analysis.safe_state" not in result.cycles[7].materialized_after_execution
    assert "mission.analysis.safe_state" in result.cycles[8].materialized_after_execution


def test_gw015_payload_identity_and_runtime_quality_postcondition_hold_through_all_morphs(result):
    assert all(cycle.receipt["accepted"] is True for cycle in result.cycles)
    assert all(cycle.receipt["byte_count"] == 133000 for cycle in result.cycles)
    assert all(cycle.receipt["sha256"] == result.input_sha256 for cycle in result.cycles)
    assert all(cycle.receipt["quality"] >= 0.80 for cycle in result.cycles)
    assert result.cycles[-1].receipt["quality"] == pytest.approx(0.80)
    assert result.cycles[-1].receipt["safe_state"] is True


def test_gw015_degradation_only_tiers_are_not_normal_optimizer_candidates():
    runtime = MissionAdaptiveRuntime(ROOT)
    artifact, _ = runtime.compile_mission_dna()
    registry = load_compact_registry(artifact)
    mission = MissionReference.from_yaml(ROOT / "config" / "mission" / "reference_mission.yaml")
    catalog = EdgeBudgetCatalog.from_yaml(ROOT / "config" / "mission" / "capability_budgets.yaml")
    goal = GoalModel.from_yaml(ROOT / "config" / "mission" / "goal.yaml")
    resolution = runtime.resolver.resolve(
        registry=registry,
        catalog=catalog,
        profile=mission.snapshots[0].profile,
        goal=goal,
    )
    ids = {item.capability_id for item in resolution.evaluations}
    assert ids == {
        "mission.analysis.rich_gpu",
        "mission.analysis.balanced_cpu",
        "mission.analysis.low_power.full",
    }
    assert registry.materialized_count == 0


def test_gw015_decision_fingerprint_is_reproducible(result):
    second = MissionAdaptiveRuntime(ROOT).run()
    assert second.decision_fingerprint == result.decision_fingerprint
    assert second.compact_dna_fingerprint == result.compact_dna_fingerprint
    assert [c.selected_analysis for c in second.cycles] == [c.selected_analysis for c in result.cycles]
    assert [c.receipt for c in second.cycles] == [c.receipt for c in result.cycles]


def test_gw015_does_not_silently_add_upward_recovery_policy(tmp_path):
    import shutil
    import yaml

    project = tmp_path / "mission-recovery"
    shutil.copytree(ROOT / "config" / "mission_capabilities", project / "config" / "mission_capabilities")
    shutil.copytree(ROOT / "config" / "mission", project / "config" / "mission")
    (project / "data" / "input").mkdir(parents=True)
    shutil.copy2(ROOT / "data" / "input" / "sample.txt", project / "data" / "input" / "sample.txt")

    mission_path = project / "config" / "mission" / "reference_mission.yaml"
    raw = yaml.safe_load(mission_path.read_text(encoding="utf-8"))
    # Cycle 6 enters DEGRADED. Make cycle 7 resource-rich again; GW-015 must
    # not silently invent upward recovery from the frozen GW-006 ladder.
    raw["snapshots"][6]["profile"].update({
        "ram_budget_mb": 16384,
        "storage_budget_mb": 4096,
        "cpu_budget_units": 8.0,
        "energy_budget_j": 50.0,
        "gpu_available": True,
        "network_available": True,
        "offline_required": False,
    })
    raw["snapshots"][6].pop("degradation_request", None)
    mission_path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")

    with pytest.raises(RuntimeError, match="does not introduce upward recovery"):
        MissionAdaptiveRuntime(project).run()


def test_gw015_freeze_degradation_is_derived_from_situation_and_metalayer_not_scripted(result):
    import yaml

    raw = yaml.safe_load((ROOT / "config" / "mission" / "reference_mission.yaml").read_text(encoding="utf-8"))
    assert raw["schema"] == "gestaltwandler.mission_reference.v2"
    assert all("degradation_request" not in snapshot for snapshot in raw["snapshots"])
    events = [cycle.degradation_event for cycle in result.cycles if cycle.degradation_event]
    assert [event.resource for event in events] == ["cpu", "cpu", "cpu", "cpu"]
    assert [event.trigger for event in events] == ["resource_limit"] * 4


def test_gw015_freeze_precompiled_compact_dna_runs_without_capability_yaml(tmp_path):
    import shutil

    project = tmp_path / "mission-compiled-only"
    shutil.copytree(ROOT, project)
    compiler_runtime = MissionAdaptiveRuntime(project)
    artifact, _ = compiler_runtime.compile_mission_dna()
    shutil.rmtree(project / "config" / "mission_capabilities")

    result = MissionAdaptiveRuntime(project, compact_artifact=artifact).run()
    assert [cycle.selected_analysis for cycle in result.cycles] == [
        "mission.analysis.rich_gpu",
        "mission.analysis.balanced_cpu",
        "mission.analysis.low_power.full",
        "mission.analysis.low_power.full",
        "mission.analysis.low_power.full",
        "mission.analysis.low_power.degraded",
        "mission.analysis.low_power.fallback",
        "mission.analysis.low_power.minimal",
        "mission.analysis.safe_state",
    ]
    assert result.cycles[-1].receipt["safe_state"] is True


def test_gw015_freeze_abrupt_resource_collapse_can_enter_declared_degradation_from_current_full(tmp_path):
    import shutil
    import yaml

    project = tmp_path / "mission-abrupt-collapse"
    shutil.copytree(ROOT, project)
    mission_path = project / "config" / "mission" / "reference_mission.yaml"
    raw = yaml.safe_load(mission_path.read_text(encoding="utf-8"))
    raw["snapshots"][1]["event"] = "abrupt_resource_collapse"
    raw["snapshots"][1]["observation_class"] = "gpu_and_cpu_collapse"
    raw["snapshots"][1]["profile"] = dict(raw["snapshots"][5]["profile"])
    raw["snapshots"][1]["profile"]["id"] = "mission.abrupt_collapse"
    raw["snapshots"] = raw["snapshots"][:2]
    mission_path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")

    result = MissionAdaptiveRuntime(project).run()
    assert [cycle.selected_analysis for cycle in result.cycles] == [
        "mission.analysis.rich_gpu",
        "mission.analysis.low_power.degraded",
    ]
    event = result.cycles[1].degradation_event
    assert event is not None
    assert event.source_capability == "mission.analysis.rich_gpu"
    assert event.source_level == "full"
    assert event.target_level == "degraded"
    assert event.resource == "cpu"
    assert [cycle.receipt["cycles_completed"] for cycle in result.cycles] == [1, 2]


def test_gw015_freeze_mission_reference_rejects_scripted_degradation_action(tmp_path):
    import yaml
    from pydantic import ValidationError

    raw = yaml.safe_load((ROOT / "config" / "mission" / "reference_mission.yaml").read_text(encoding="utf-8"))
    raw["snapshots"][5]["degradation_request"] = {"trigger": "resource_limit", "resource": "cpu"}
    path = tmp_path / "scripted_mission.yaml"
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValidationError):
        MissionReference.from_yaml(path)
