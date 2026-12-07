from __future__ import annotations

from pathlib import Path

import pytest

from gestaltwandler.robotics import RoboticsDemonstrator


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def result():
    return RoboticsDemonstrator(ROOT).run()


def test_gw013_terrain_gap_genesis_and_authority_close_the_loop(result):
    terrain = result.terrain_preflight
    assert terrain.base_gap_status == "gap"
    assert terrain.base_gap_reason == "no_provider"
    assert terrain.authority_status == "satisfied"
    assert terrain.terrain_result["label"] == "vegetation"
    assert terrain.authority_grants


def test_gw013_compact_lookup_materializes_no_code_before_execution(result):
    assert result.compact_capability_count == 10
    assert result.compact_materialized_initial == 0
    assert result.compact_materialized_after_metadata_lookup == 0


def test_gw013_normal_cycle_uses_lidar_and_leaves_losing_candidates_unloaded(result):
    cycle = result.cycles[0]
    assert cycle.situation.name == "normal"
    assert cycle.navigation_capability == "robot.navigation.full"
    assert cycle.motor_receipt["sensor"] == "lidar"
    assert cycle.fallback_trigger is None
    assert "robot.perception.stereo" not in cycle.materialized_after_cycle
    assert "robot.navigation.low_power.full" not in cycle.materialized_after_cycle


def test_gw013_lidar_loss_activates_only_declared_local_fallback(result):
    cycle = result.cycles[1]
    assert cycle.situation.name == "lidar_failure"
    assert cycle.navigation_capability == "robot.navigation.full"
    assert cycle.fallback_trigger == "hardware_loss"
    assert cycle.motor_receipt["sensor"] == "stereo"
    assert cycle.reconfiguration_event is None


def test_gw013_low_battery_causes_situation_morph_with_state_migration(result):
    cycle = result.cycles[2]
    assert cycle.situation.name == "low_battery"
    assert cycle.navigation_capability == "robot.navigation.low_power.full"
    assert cycle.reconfiguration_event is not None
    assert cycle.reconfiguration_event.previous_navigation == "robot.navigation.full"
    assert cycle.state_migration_event is not None
    assert cycle.state_migration_event.exported_type == "robot.navigation_state.v1"
    assert cycle.motor_receipt["navigation_cycle"] == 3
    assert cycle.motor_receipt["distance_total"] > 2.0


def test_gw013_low_light_remains_operational_via_stereo(result):
    cycle = result.cycles[3]
    assert cycle.situation.name == "low_light"
    assert cycle.motor_receipt["sensor"] == "stereo"
    assert cycle.motor_receipt["speed_mps"] == pytest.approx(0.32)
    assert cycle.reconfiguration_event is None


def test_gw013_communication_loss_uses_local_autonomy_without_invented_morph(result):
    cycle = result.cycles[4]
    assert cycle.situation.name == "communication_failure"
    assert cycle.motor_receipt["communication_mode"] == "local_autonomy"
    assert cycle.reconfiguration_event is None
    assert cycle.motor_receipt["navigation_cycle"] == 5


def test_gw013_cpu_pressure_descends_exact_meta_degradation_ladder(result):
    expected = [
        ("degraded", "robot.navigation.low_power.degraded"),
        ("fallback", "robot.navigation.low_power.fallback"),
        ("minimal", "robot.navigation.low_power.minimal"),
        ("safe_state", "robot.navigation.safe_state"),
    ]
    for cycle, (level, capability_id) in zip(result.cycles[5:], expected):
        assert cycle.degradation_event is not None
        assert cycle.degradation_event.resource == "cpu"
        assert cycle.degradation_event.target_level == level
        assert cycle.navigation_capability == capability_id
        assert cycle.state_migration_event is not None


def test_gw013_navigation_state_survives_every_morph_and_safe_state_stops(result):
    assert [cycle.motor_receipt["navigation_cycle"] for cycle in result.cycles] == list(range(1, 10))
    final = result.cycles[-1]
    assert final.motor_receipt["mode"] == "safe_state"
    assert final.motor_receipt["action"] == "stop"
    assert final.motor_receipt["speed_mps"] == 0.0
    assert final.motor_receipt["distance_total"] == result.cycles[-2].motor_receipt["distance_total"]


def test_gw013_successful_runtime_is_recorded_as_scoped_experience(result):
    assert result.experience_records == 9
    assert result.experience_scope["workload_class"] == "robotics.reference_mission.v1"
    assert result.experience_scope["environment_class"] == "closed_world.robot_sim.v1"
    assert len(result.experience_scope_sha256) == 64


def test_gw013_decision_evidence_is_reproducible_despite_runtime_durations(result):
    second = RoboticsDemonstrator(ROOT).run()
    assert second.decision_fingerprint == result.decision_fingerprint
    assert second.compact_dna_fingerprint == result.compact_dna_fingerprint
    assert [cycle.motor_receipt for cycle in second.cycles] == [cycle.motor_receipt for cycle in result.cycles]


def test_gw013_changed_situation_re_resolves_before_recomposition():
    demo = RoboticsDemonstrator(ROOT)
    delegate = demo.resolver

    class CountingResolver:
        def __init__(self):
            self.calls = 0

        def resolve(self, registry):
            self.calls += 1
            return delegate.resolve(registry)

    counter = CountingResolver()
    demo.resolver = counter
    rerun = demo.run()
    # Initial resolution plus one re-resolution for each of the eight real
    # snapshot changes in the nine-cycle reference mission.
    assert counter.calls == 9
    assert all(cycle.replanned for cycle in rerun.cycles)


def test_gw013_degradation_invariants_are_behaviorally_obstacle_aware():
    from gestaltwandler.bootstrap import load_registry

    registry = load_registry(ROOT / "config" / "robotics_capabilities")
    payload = {
        "sensor": "stereo",
        "confidence": 0.90,
        "obstacle_distance_m": 0.50,
        "battery_percent": 10.0,
        "low_light": False,
        "communication_available": True,
        "target_distance_m": 12.0,
    }
    expected_caps = {
        "robot.navigation.low_power.degraded": 0.12,
        "robot.navigation.low_power.fallback": 0.08,
        "robot.navigation.low_power.minimal": 0.05,
    }
    for capability_id, max_speed in expected_caps.items():
        package = registry.get(capability_id)
        assert "obstacle_aware_motion" in package.meta.invariants
        command = package.execute(payload, {})
        assert command["speed_mps"] <= max_speed
