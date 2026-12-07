from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from pydantic import ValidationError

from gestaltwandler.evidence_profiles import (
    CalibrationRule,
    EvidenceProfileBuilder,
    EvidenceProfileScope,
    GW018EvidenceProfileRuntime,
    PlanningCalibrationContract,
    PlanningCalibrationGate,
)
from gestaltwandler.resource_evidence import ResourceTransitionEvidenceRuntime


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def evidence_runs():
    return tuple(ResourceTransitionEvidenceRuntime(ROOT).run() for _ in range(3))


@pytest.fixture(scope="module")
def scope():
    return EvidenceProfileScope.from_yaml(ROOT / "config/evidence_profiles/reference_scope.yaml")


@pytest.fixture(scope="module")
def contract():
    return PlanningCalibrationContract.from_yaml(
        ROOT / "config/evidence_profiles/planning_calibration_contract.yaml"
    )


@pytest.fixture(scope="module")
def profiles(evidence_runs, scope, contract):
    return EvidenceProfileBuilder(
        minimum_distinct_runs=contract.minimum_distinct_runs,
        minimum_observations=contract.minimum_observations,
    ).build(evidence_runs, scope=scope)


def test_gw018_profiles_require_repeated_distinct_runs(evidence_runs, scope):
    profile_set = EvidenceProfileBuilder(minimum_distinct_runs=3, minimum_observations=3).build(
        evidence_runs[:2], scope=scope
    )
    assert not any(profile.eligible_for_calibration for profile in profile_set.runtime_profiles)
    assert not any(profile.eligible_for_calibration for profile in profile_set.transition_profiles)


def test_gw018_profiles_bind_exact_scope_measurement_and_base_decision(profiles, scope, contract):
    assert profiles.scope_sha256 == scope.fingerprint == contract.scope_sha256
    assert profiles.measurement_profile_fingerprint == contract.measurement_profile_fingerprint
    assert len(profiles.base_decision_fingerprint) == 64
    assert profiles.authority["class"] == "profiled_observational_non_authoritative"
    assert not profiles.authority["may_directly_replace_abstract_planning_units"]


def test_gw018_runtime_profile_is_exact_gestalt_artifact_bound(profiles):
    profile = next(p for p in profiles.runtime_profiles if p.selected_analysis == "mission.analysis.low_power.full")
    assert profile.distinct_runs == 3
    assert profile.observations >= 3
    assert profile.eligible_for_calibration
    assert len(profile.gestalt_structure_sha256) == 64
    assert all(len(stage.artifact.code_sha256) == 64 for stage in profile.stages)
    assert all(len(stage.artifact.meta_sha256) == 64 for stage in profile.stages)


def test_gw018_transition_profile_binds_source_target_and_transformer(profiles):
    assert profiles.transition_profiles
    for profile in profiles.transition_profiles:
        assert len(profile.transition.source.code_sha256) == 64
        assert len(profile.transition.target.meta_sha256) == 64
        if profile.transition.transformer is not None:
            assert len(profile.transition.transformer.code_sha256) == 64
            assert len(profile.transition.transformer.meta_sha256) == 64


def test_gw018_profile_percentiles_are_monotonic(profiles):
    for profile in profiles.runtime_profiles:
        d = profile.wall_time_ns
        assert d.minimum <= d.p50 <= d.p95 <= d.maximum
        c = profile.process_cpu_time_ns
        assert c.minimum <= c.p50 <= c.p95 <= c.maximum
    for profile in profiles.transition_profiles:
        d = profile.wall_time_ns
        assert d.minimum <= d.p50 <= d.p95 <= d.maximum
        s = profile.imported_state_bytes
        assert s.minimum <= s.p50 <= s.p95 <= s.maximum


def test_gw018_refuses_mixed_measurement_profiles(evidence_runs, scope):
    changed_profile = replace(
        evidence_runs[0].measurement_profile,
        sampling_interval_us=evidence_runs[0].measurement_profile.sampling_interval_us + 100,
    )
    changed_run = replace(evidence_runs[0], measurement_profile=changed_profile)
    with pytest.raises(ValueError, match="different measurement profiles"):
        EvidenceProfileBuilder().build((changed_run, evidence_runs[1], evidence_runs[2]), scope=scope)


def test_gw018_wall_time_can_only_be_native_ranking_hint(profiles, scope, contract):
    profile = next(p for p in profiles.runtime_profiles if p.selected_analysis == "mission.analysis.low_power.full")
    decision = PlanningCalibrationGate(contract).evaluate(
        profile,
        scope=scope,
        source_metric="runtime.wall_time_ns",
        target_dimension="observed.runtime.wall_time_ns",
    )
    assert decision.authorized
    assert decision.authority == "ranking_only"
    assert decision.value == profile.wall_time_ns.p95
    assert not decision.may_satisfy_hard_budget
    assert not decision.may_modify_capability_meta


def test_gw018_process_cpu_ns_cannot_become_cpu_units(profiles, scope, contract):
    profile = next(p for p in profiles.runtime_profiles if p.selected_analysis == "mission.analysis.low_power.full")
    decision = PlanningCalibrationGate(contract).evaluate(
        profile,
        scope=scope,
        source_metric="runtime.process_cpu_time_ns",
        target_dimension="cpu_units",
    )
    assert not decision.authorized
    assert decision.authority == "prohibited"
    assert decision.value is None


def test_gw018_whole_process_rss_cannot_authorize_ram_budget(profiles, scope, contract):
    profile = next(p for p in profiles.runtime_profiles if p.sampled_peak_rss_bytes is not None)
    decision = PlanningCalibrationGate(contract).evaluate(
        profile,
        scope=scope,
        source_metric="runtime.sampled_peak_rss_bytes",
        target_dimension="ram_peak_mb",
    )
    assert not decision.authorized
    assert decision.authority == "prohibited"
    assert not decision.may_satisfy_hard_budget


def test_gw018_transition_wall_ns_cannot_become_abstract_transition_cost(profiles, scope, contract):
    profile = profiles.transition_profiles[0]
    decision = PlanningCalibrationGate(contract).evaluate(
        profile,
        scope=scope,
        source_metric="transition.wall_time_ns",
        target_dimension="transition_cost_units",
    )
    assert not decision.authorized
    assert decision.value is None


def test_gw018_transition_state_size_may_be_ranking_hint_only(profiles, scope, contract):
    profile = profiles.transition_profiles[0]
    decision = PlanningCalibrationGate(contract).evaluate(
        profile,
        scope=scope,
        source_metric="transition.imported_state_bytes",
        target_dimension="observed.transition.state_bytes",
    )
    assert decision.authorized
    assert decision.authority == "ranking_only"
    assert decision.value == profile.imported_state_bytes.p95
    assert not decision.may_satisfy_hard_budget


def test_gw018_scope_mismatch_blocks_otherwise_valid_hint(profiles, scope, contract):
    wrong = scope.model_copy(update={"workload_class": "image.rgb.unseen.v1"})
    profile = next(p for p in profiles.runtime_profiles if p.selected_analysis == "mission.analysis.low_power.full")
    decision = PlanningCalibrationGate(contract).evaluate(
        profile,
        scope=wrong,
        source_metric="runtime.wall_time_ns",
        target_dimension="observed.runtime.wall_time_ns",
    )
    assert not decision.authorized
    assert "scope" in decision.reason


def test_gw018_contract_schema_cannot_grant_abstract_planning_authority():
    with pytest.raises(ValidationError):
        CalibrationRule(
            source_metric="runtime.process_cpu_time_ns",
            target_dimension="cpu_units",
            profile_kind="gestalt_runtime",
            statistic="p95",
            authority="ranking_only",
            conversion="identity",
            reason="malicious authority drift",
        )


def test_gw018_reference_demo_keeps_frozen_gw016_decision():
    result = GW018EvidenceProfileRuntime(ROOT, runs=3).run()
    assert result.profiles.base_decision_fingerprint == "d29a0005d9458578121ab55ca0eb5452a66af72dbf4c195a05db3bf61b536b7a"
    assert len(result.decision_fingerprint) == 64
    assert sum(1 for item in result.decisions if item.authorized) == 3
    assert sum(1 for item in result.decisions if not item.authorized) == 3


def test_gw018_replayed_same_evidence_run_does_not_satisfy_distinct_run_gate(scope):
    run = ResourceTransitionEvidenceRuntime(ROOT).run()
    profile_set = EvidenceProfileBuilder(minimum_distinct_runs=3, minimum_observations=3).build(
        (run, run, run), scope=scope
    )
    assert profile_set.run_count == 3
    assert profile_set.distinct_run_count == 1
    assert not any(profile.eligible_for_calibration for profile in profile_set.runtime_profiles)
    assert not any(profile.eligible_for_calibration for profile in profile_set.transition_profiles)


def test_gw018_scope_must_match_observed_source_mission(evidence_runs, scope):
    wrong = scope.model_copy(update={"source_mission_id": "some.other.mission.v1"})
    with pytest.raises(ValueError, match="source mission"):
        EvidenceProfileBuilder(minimum_distinct_runs=3, minimum_observations=3).build(
            evidence_runs, scope=wrong
        )



def test_gw018_calibration_rejects_tampered_profile_evidence(profiles, scope, contract):
    profile = next(p for p in profiles.runtime_profiles if p.selected_analysis == "mission.analysis.low_power.full")
    tampered_distribution = profile.wall_time_ns.model_copy(update={"p95": profile.wall_time_ns.p95 + 1})
    tampered = profile.model_copy(update={"wall_time_ns": tampered_distribution})
    decision = PlanningCalibrationGate(contract).evaluate(
        tampered,
        scope=scope,
        source_metric="runtime.wall_time_ns",
        target_dimension="observed.runtime.wall_time_ns",
    )
    assert not decision.authorized
    assert "integrity" in decision.reason


def test_gw018_calibration_decision_binds_concrete_profile_evidence(profiles, scope, contract):
    profile = next(p for p in profiles.runtime_profiles if p.selected_analysis == "mission.analysis.low_power.full")
    decision = PlanningCalibrationGate(contract).evaluate(
        profile,
        scope=scope,
        source_metric="runtime.wall_time_ns",
        target_dimension="observed.runtime.wall_time_ns",
    )
    assert decision.authorized
    assert decision.profile_evidence_fingerprint == profile.profile_evidence_fingerprint
    assert decision.percentile_method == "nearest_rank_v1"


def test_gw018_same_evidence_set_is_order_independent(evidence_runs, scope, contract):
    builder = EvidenceProfileBuilder(
        minimum_distinct_runs=contract.minimum_distinct_runs,
        minimum_observations=contract.minimum_observations,
    )
    forward = builder.build(evidence_runs, scope=scope)
    reverse = builder.build(tuple(reversed(evidence_runs)), scope=scope)
    assert forward.structure_fingerprint == reverse.structure_fingerprint
    assert forward.evidence_fingerprint == reverse.evidence_fingerprint


def test_gw018_percentile_semantics_are_contract_bound(profiles, scope, contract):
    profile = next(p for p in profiles.runtime_profiles if p.selected_analysis == "mission.analysis.low_power.full")
    tampered_contract = contract.model_copy(update={"percentile_method": "other_method_v1"})
    decision = PlanningCalibrationGate(tampered_contract).evaluate(
        profile,
        scope=scope,
        source_metric="runtime.wall_time_ns",
        target_dimension="observed.runtime.wall_time_ns",
    )
    assert not decision.authorized
    assert "percentile" in decision.reason
