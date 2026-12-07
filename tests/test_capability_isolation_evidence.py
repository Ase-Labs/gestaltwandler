from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from gestaltwandler.capability_isolation import (
    CapabilityIsolationHarness,
    IsolationMeasurementProfile,
    build_profiles,
    execute_capability_request,
    execute_transition_request,
)


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def reference_result():
    return CapabilityIsolationHarness(ROOT, runs=1).run_reference()


FIXTURE = {"kind": "bytes_file", "path": str(ROOT / "data" / "input" / "sample.txt")}


def cap_request(run_id: str = "cap-1") -> dict:
    return {
        "kind": "capability",
        "run_id": run_id,
        "manifest": str(ROOT / "config" / "mission_capabilities" / "mission_analysis_low_power_full.yaml"),
        "fixture": FIXTURE,
        "context": {},
        "sampling_interval_us": 500,
    }


def transition_request(run_id: str = "tr-1") -> dict:
    return {
        "kind": "transition",
        "run_id": run_id,
        "source_manifest": str(ROOT / "config" / "mission_capabilities" / "mission_analysis_low_power_full.yaml"),
        "target_manifest": str(ROOT / "config" / "mission_capabilities" / "mission_analysis_low_power_degraded.yaml"),
        "fixture": FIXTURE,
        "source_context": {},
        "cycle": 1,
        "sampling_interval_us": 500,
    }


def test_measurement_profile_is_non_authoritative():
    profile = IsolationMeasurementProfile()
    assert profile.authority == "observational_non_authoritative"
    assert "not_exclusive" in profile.ram_attribution


def test_capability_run_binds_exact_artifact_and_separates_materialization_execution():
    result = execute_capability_request(cap_request())
    assert result["artifact"]["capability_id"] == "mission.analysis.low_power.full"
    assert len(result["artifact"]["code_sha256"]) == 64
    assert len(result["artifact"]["meta_sha256"]) == 64
    assert result["materialization"]["wall_time_ns"] >= 0
    assert result["execution"]["wall_time_ns"] >= 0
    assert result["input_bytes"] == 133000
    assert result["authority"] == "observational_non_authoritative"


def test_incremental_peak_never_claims_negative_owned_memory():
    result = execute_capability_request(cap_request())
    peak = result["execution"]["incremental_peak_rss_bytes"]
    assert peak is None or peak >= 0


def test_transition_run_binds_source_target_and_state_contract():
    result = execute_transition_request(transition_request())
    assert result["source"]["capability_id"] == "mission.analysis.low_power.full"
    assert result["target"]["capability_id"] == "mission.analysis.low_power.degraded"
    assert result["transformer"] is None
    assert result["exported_type"] == "edge.mission.analysis_state.v1"
    assert result["imported_type"] == "edge.mission.analysis_state.v1"
    assert result["exported_state_bytes"] > 0
    assert result["imported_state_bytes"] > 0


def test_transition_request_rejects_fake_transformer_contract():
    request = transition_request()
    request["transformer_manifest"] = str(
        ROOT / "config" / "state_transformers" / "compression_progress_v1_to_v2.yaml"
    )
    with pytest.raises(RuntimeError, match="transformer request/execution mismatch"):
        execute_transition_request(request)


def test_profile_distinct_run_gate_is_replay_safe():
    one = execute_capability_request(cap_request("run-1"))
    profiles = build_profiles(capability_runs=[one, one, one], transition_runs=[], minimum_distinct_runs=3)
    profile = profiles["capability_profiles"][0]
    assert profile["distinct_runs"] == 1
    assert profile["eligible_for_evidence_use"] is False


def test_three_real_distinct_run_evidence_passes_profile_gate():
    runs = [execute_capability_request(cap_request(f"run-{i}")) for i in range(3)]
    profiles = build_profiles(capability_runs=runs, transition_runs=[], minimum_distinct_runs=3)
    profile = profiles["capability_profiles"][0]
    assert profile["distinct_runs"] == 3
    assert profile["eligible_for_evidence_use"] is True
    assert profile["percentile_method"] == "nearest_rank_v1"


def test_profile_aggregation_order_is_canonical():
    runs = [execute_capability_request(cap_request(f"run-{i}")) for i in range(3)]
    a = build_profiles(capability_runs=runs, transition_runs=[], minimum_distinct_runs=3)
    b = build_profiles(capability_runs=list(reversed(runs)), transition_runs=[], minimum_distinct_runs=3)
    assert a["structure_fingerprint"] == b["structure_fingerprint"]
    assert a["evidence_fingerprint"] == b["evidence_fingerprint"]


def test_tampered_artifact_evidence_is_blocked_before_profile_aggregation():
    run = execute_capability_request(cap_request("run-a"))
    drift = copy.deepcopy(run)
    drift["artifact"]["meta_sha256"] = "f" * 64
    with pytest.raises(ValueError, match="evidence fingerprint mismatch"):
        build_profiles(capability_runs=[run, drift], transition_runs=[], minimum_distinct_runs=1)


def test_harness_spawns_fresh_process_and_builds_reference_profiles(reference_result):
    result = reference_result
    assert result["status"] == "COMPLETE"
    assert result["capability_run_count"] == 4
    assert result["transition_run_count"] == 3
    assert len(result["profiles"]["capability_profiles"]) == 4
    assert len(result["profiles"]["transition_profiles"]) == 3
    assert result["profiles"]["authority"]["may_satisfy_hard_budget"] is False


def test_harness_scope_honesty_blocks_memory_ownership_claim(reference_result):
    result = reference_result
    honesty = result["scope_honesty"]
    assert "not exclusive ownership" in honesty["incremental_memory"]
    assert "no hard-budget" in honesty["authority"]


def test_result_is_json_serializable(reference_result):
    result = reference_result
    encoded = json.dumps(result, sort_keys=True)
    assert "capability_resource_attribution" in encoded


def test_validation_accepts_complete_reference_bundle(reference_result):
    from gestaltwandler.capability_isolation import validate_isolation_evidence
    validation = validate_isolation_evidence(reference_result, minimum_distinct_runs=1)
    assert validation["valid"] is True
    assert validation["authority"] == "observational_non_authoritative"


def test_validation_rejects_hard_budget_authority_drift(reference_result):
    from gestaltwandler.capability_isolation import validate_isolation_evidence
    drift = copy.deepcopy(reference_result)
    drift["profiles"]["authority"]["may_satisfy_hard_budget"] = True
    with pytest.raises(ValueError, match="hard-budget authority"):
        validate_isolation_evidence(drift, minimum_distinct_runs=1)


def test_validation_rejects_scope_hardware_mismatch(reference_result):
    from gestaltwandler.capability_isolation import validate_isolation_evidence
    with pytest.raises(ValueError, match="hardware identity mismatch"):
        validate_isolation_evidence(
            reference_result,
            minimum_distinct_runs=1,
            expected_hardware_identity_sha256="a" * 64,
        )


def test_profile_minimum_distinct_runs_matches_requested_runs():
    result = CapabilityIsolationHarness(ROOT, runs=2).run_reference()
    assert result["profiles"]["minimum_distinct_runs"] == 2
    for profile in [*result["profiles"]["capability_profiles"], *result["profiles"]["transition_profiles"]]:
        assert profile["distinct_runs"] == 2
        assert profile["eligible_for_evidence_use"] is True


def test_validation_recomputes_profiles_and_rejects_aggregate_tamper(reference_result):
    from gestaltwandler.capability_isolation import validate_isolation_evidence
    drift = copy.deepcopy(reference_result)
    drift["profiles"]["capability_profiles"][0]["execution_wall_time_ns"]["p95"] += 1
    # Re-sign only the outer bundle to prove that self-hashing cannot hide profile drift.
    from gestaltwandler.experience import canonical_sha256
    drift["evidence_fingerprint"] = canonical_sha256({k: v for k, v in drift.items() if k != "evidence_fingerprint"})
    with pytest.raises(ValueError, match="aggregated profiles do not match raw-run evidence"):
        validate_isolation_evidence(drift, minimum_distinct_runs=1)


def test_validation_can_require_unique_fresh_process_instances():
    from gestaltwandler.capability_isolation import validate_isolation_evidence
    result = CapabilityIsolationHarness(ROOT, runs=1).run_reference()
    validate_isolation_evidence(result, minimum_distinct_runs=1, require_fresh_process_proof=True)
    drift = copy.deepcopy(result)
    # Reuse one worker-instance proof on another independently fingerprinted run.
    first = drift["capability_runs"][0]["worker_instance_nonce"]
    second = drift["capability_runs"][1]
    second["worker_instance_nonce"] = first
    from gestaltwandler.experience import canonical_sha256
    second["evidence_fingerprint"] = canonical_sha256({k: v for k, v in second.items() if k != "evidence_fingerprint"})
    # Rebuild profiles/top-level fingerprints so only fresh-process uniqueness is violated.
    from gestaltwandler.capability_isolation import build_profiles
    drift["profiles"] = build_profiles(
        capability_runs=drift["capability_runs"],
        transition_runs=drift["transition_runs"],
        minimum_distinct_runs=1,
    )
    scope = drift["scope"]
    drift["structure_fingerprint"] = canonical_sha256({
        "schema": drift["schema"],
        "scope_sha256": scope["scope_sha256"],
        "profiles_structure_fingerprint": drift["profiles"]["structure_fingerprint"],
        "measurement_profile_fingerprint": drift["profiles"]["measurement_profile_fingerprint"],
        "runs_requested": drift["runs_requested"],
        "capability_structures": [r["structure_fingerprint"] for r in drift["capability_runs"]],
        "transition_structures": [r["structure_fingerprint"] for r in drift["transition_runs"]],
    })
    drift["evidence_fingerprint"] = canonical_sha256({k: v for k, v in drift.items() if k != "evidence_fingerprint"})
    with pytest.raises(ValueError, match="reused a worker instance"):
        validate_isolation_evidence(drift, minimum_distinct_runs=1, require_fresh_process_proof=True)
