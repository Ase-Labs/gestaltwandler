from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import shutil

import pytest
from pydantic import ValidationError

from gestaltwandler.compact_dna import CompactDNACompiler, load_compact_registry, meta_sha256
from gestaltwandler.edge import EdgeCandidateEvaluation
from gestaltwandler.recovery import (
    RecoveryController,
    RecoveryMissionRuntime,
    RecoveryPolicyCatalog,
    RecoveryPolicyEntry,
    _validate_recovery_state_path,
)


ROOT = Path(__file__).resolve().parents[1]


def _run():
    return RecoveryMissionRuntime(ROOT).run()


def test_gw016_policy_validation_is_metadata_only():
    artifact = ROOT / "data" / "mission" / "mission_registry.gwdna"
    registry = load_compact_registry(artifact)
    policy = RecoveryPolicyCatalog.from_yaml(ROOT / "config" / "recovery" / "recovery_policy.yaml")
    assert registry.materialized_count == 0
    policy.validate_against_registry(registry)
    assert registry.materialized_count == 0


def test_gw016_real_sequence_degrades_then_recovers_one_level_at_a_time():
    result = _run()
    selected = [c.selected_analysis for c in result.cycles]
    assert selected[:9] == [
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
    assert selected[9:] == [
        "mission.analysis.safe_state",
        "mission.analysis.safe_state",
        "mission.analysis.low_power.minimal",
        "mission.analysis.low_power.minimal",
        "mission.analysis.low_power.minimal",
        "mission.analysis.low_power.fallback",
        "mission.analysis.low_power.fallback",
        "mission.analysis.low_power.degraded",
        "mission.analysis.low_power.degraded",
        "mission.analysis.low_power.full",
    ]


def test_gw016_hysteresis_blocks_feasible_but_too_close_to_boundary():
    result = _run()
    c10 = result.cycles[9].recovery_assessment
    c13 = result.cycles[12].recovery_assessment
    assert c10 is not None and c10.target_feasible
    assert c10.reason == "hysteresis_headroom_not_reached"
    assert c10.headroom_ratio < c10.required_headroom_ratio
    assert c13 is not None and c13.target_feasible
    assert c13.reason == "hysteresis_headroom_not_reached"


def test_gw016_requires_stability_window_before_each_recovery():
    result = _run()
    events = [c.recovery_event for c in result.cycles if c.recovery_event is not None]
    assert [e.cycle for e in events] == [12, 15, 17, 19]
    assert all(e.stable_cycles >= 2 for e in events)
    assert [(e.source_level, e.target_level) for e in events] == [
        ("safe_state", "minimal"),
        ("minimal", "fallback"),
        ("fallback", "degraded"),
        ("degraded", "full"),
    ]


def test_gw016_state_migration_preserves_state_across_down_and_up_transitions():
    result = _run()
    assert [c.receipt["cycles_completed"] for c in result.cycles] == list(range(1, 20))
    assert result.cycles[-1].receipt["bytes_processed"] == 19 * 133000
    recovery_cycles = [c for c in result.cycles if c.recovery_event is not None]
    assert all(c.state_migration_event is not None for c in recovery_cycles)


def test_gw016_transition_cost_must_fit_policy_at_load_time():
    with pytest.raises(ValidationError):
        RecoveryPolicyEntry(
            source_capability="a",
            source_meta_sha256="0" * 64,
            target_capability="b",
            target_meta_sha256="1" * 64,
            resource="cpu",
            exit_headroom_ratio=0.2,
            stable_cycles=2,
            cooldown_cycles=1,
            estimated_transition_cost_units=2.0,
            max_transition_cost_units=1.0,
        )


def test_gw016_policy_meta_drift_is_blocked():
    artifact = ROOT / "data" / "mission" / "mission_registry.gwdna"
    registry = load_compact_registry(artifact)
    policy = RecoveryPolicyCatalog.from_yaml(ROOT / "config" / "recovery" / "recovery_policy.yaml")
    first = policy.entries[0].model_copy(update={"source_meta_sha256": "0" * 64})
    tampered = policy.model_copy(update={"entries": [first, *policy.entries[1:]]})
    with pytest.raises(RuntimeError, match="source MetaLayer drift"):
        tampered.validate_against_registry(registry)


def test_gw016_policy_cannot_skip_an_upward_level():
    artifact = ROOT / "data" / "mission" / "mission_registry.gwdna"
    registry = load_compact_registry(artifact)
    policy = RecoveryPolicyCatalog.from_yaml(ROOT / "config" / "recovery" / "recovery_policy.yaml")
    target = registry.get("mission.analysis.low_power.degraded")
    first = policy.entries[0].model_copy(
        update={
            "target_capability": target.meta.id,
            "target_meta_sha256": meta_sha256(target.meta),
        }
    )
    tampered = policy.model_copy(update={"entries": [first, *policy.entries[1:]]})
    with pytest.raises(RuntimeError, match="one adjacent level upward"):
        tampered.validate_against_registry(registry)


def test_gw016_cooldown_is_independent_from_stability_window():
    base = RecoveryPolicyEntry(
        source_capability="safe",
        source_meta_sha256="0" * 64,
        target_capability="minimal",
        target_meta_sha256="1" * 64,
        resource="cpu",
        exit_headroom_ratio=0.2,
        stable_cycles=2,
        cooldown_cycles=2,
        estimated_transition_cost_units=0.1,
        max_transition_cost_units=0.2,
    )
    catalog = RecoveryPolicyCatalog(schema="gestaltwandler.recovery_policy_catalog.v1", entries=[base])
    controller = RecoveryController(catalog)
    controller.note_transition(10)
    target = EdgeCandidateEvaluation(
        capability_id="minimal",
        feasible=True,
        rejection_reasons=(),
        quality_estimate=0.8,
        ram_peak_mb=1,
        resident_storage_mb=1,
        cpu_units=0.5,
        energy_j=1,
        requires_gpu=False,
        requires_network=False,
        score=1,
    )
    profile = type("P", (), {"cpu_budget_units": 1.0, "storage_budget_mb": 10})()
    a11 = controller.assess(cycle=11, current_id="safe", target_eval=target, profile=profile)
    a12 = controller.assess(cycle=12, current_id="safe", target_eval=target, profile=profile)
    a13 = controller.assess(cycle=13, current_id="safe", target_eval=target, profile=profile)
    assert a11.reason == "stability_window_not_reached"
    assert a12.reason == "transition_cooldown_active"
    assert a13.recovery_allowed


def test_gw016_compact_dna_only_runtime_needs_no_capability_yaml(tmp_path: Path):
    project = tmp_path / "project"
    shutil.copytree(ROOT, project)
    artifact = project / "data" / "recovery" / "precompiled.gwdna"
    CompactDNACompiler().compile(
        (project / "config" / "mission_capabilities",), artifact, source_root=project
    )
    shutil.rmtree(project / "config" / "mission_capabilities")
    result = RecoveryMissionRuntime(project, compact_artifact=artifact).run()
    assert result.cycles[-1].selected_analysis == "mission.analysis.low_power.full"
    assert result.cycles[-1].receipt["cycles_completed"] == 19


def test_gw016_recovery_resource_must_match_inverse_degradation_meta():
    artifact = ROOT / "data" / "mission" / "mission_registry.gwdna"
    registry = load_compact_registry(artifact)
    policy = RecoveryPolicyCatalog.from_yaml(ROOT / "config" / "recovery" / "recovery_policy.yaml")
    tampered_entry = policy.entries[0].model_copy(update={"resource": "storage"})
    tampered = policy.model_copy(update={"entries": [tampered_entry, *policy.entries[1:]]})
    with pytest.raises(RuntimeError, match="not authorized by the inverse degradation MetaLayer"):
        tampered.validate_against_registry(registry)


def test_gw016_recovery_state_path_is_preflighted_before_live_transition():
    artifact = ROOT / "data" / "mission" / "mission_registry.gwdna"
    registry = load_compact_registry(artifact)
    source = registry.get("mission.analysis.low_power.degraded")
    target = registry.get("mission.analysis.low_power.full")
    state = target.meta.state
    assert state is not None
    # Preserve a formally stateful target while making its accepted state type
    # incompatible with the source and providing no transformer route.
    target_state = state.model_copy(update={
        "imports": ["edge.mission.other_state.v1"],
        "schemas": {
            **state.schemas,
            "edge.mission.other_state.v1": state.schemas["edge.mission.analysis_state.v1"],
        },
    })
    target_meta = target.meta.model_copy(update={"state": target_state})
    target_pkg = type(target)(meta=target_meta, execute=target.execute)
    with pytest.raises(RuntimeError, match="no declared canonical state path"):
        _validate_recovery_state_path(source, target_pkg, registry=registry)
    assert registry.materialized_count == 0
