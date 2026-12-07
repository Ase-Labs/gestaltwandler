from __future__ import annotations

import json
from pathlib import Path

import pytest

from gestaltwandler.experience import canonical_sha256
from gestaltwandler.physical_residency_mission import (
    PhysicalResidencyMissionPlan,
    PhysicalResidencyMissionPolicy,
    PhysicalResidencyMissionRuntime,
    structural_projection,
)

ROOT = Path(__file__).resolve().parents[1]
LOW = "mission.analysis.low_power.full"
BAL = "mission.analysis.balanced_cpu"


@pytest.fixture(scope="module")
def reference() -> dict:
    return PhysicalResidencyMissionRuntime(ROOT).run(observe_processes=True)


def test_policy_binds_exact_frozen_parent_layers() -> None:
    policy = PhysicalResidencyMissionPolicy.from_yaml(ROOT / "config/physical_residency/mission_policy.yaml")
    assert policy.parent_planning_contract_fingerprint == "ef5fa773e5af7cd1a95192a4855603099789e012586c753e7de82c4d3f5c9e81"
    assert policy.parent_residency_policy_fingerprint == "0ac73e3549b8d188a71b2a61911ec6cc513d1fdd133d9530556955f0000de181"
    assert policy.parent_physical_eviction_policy_fingerprint == "34d364a7ee630fb7ec4ca2bf085a8fd1f778578ef91679001b3c4e832d5f716a"
    assert policy.physical_eviction_definition == "worker_process_terminated_and_absent_v1"
    assert policy.may_claim_memory_reclaimed_bytes is False


def test_reference_plan_is_contiguous_and_contains_real_pause_window() -> None:
    plan = PhysicalResidencyMissionPlan.from_yaml(ROOT / "config/physical_residency/reference_mission.yaml")
    assert [item.cycle for item in plan.cycles] == list(range(1, 11))
    assert [item.analysis_required for item in plan.cycles[5:8]] == [False, False, False]
    for item in plan.cycles:
        assert sum(item.expected_additional_uses.values()) <= item.horizon_cycles


def test_reference_selection_sequence_integrates_planning_and_residency(reference: dict) -> None:
    assert [item["selected_capability"] for item in reference["cycles"]] == [
        LOW, BAL, BAL, BAL, BAL, None, None, None, LOW, LOW
    ]


def test_reference_state_continues_across_morph_pause_eviction_and_rebirth(reference: dict) -> None:
    observed = [None if item["execution"] is None else item["execution"]["cycles_completed"] for item in reference["cycles"]]
    assert observed == [1, 2, 3, 4, 5, None, None, None, 6, 7]
    assert reference["final_canonical_state"]["state_payload"]["cycles_completed"] == 7
    assert reference["final_canonical_state"]["state_payload"]["bytes_processed"] == 133000 * 7


def test_low_power_stays_warm_then_is_physically_evicted(reference: dict) -> None:
    cycle2 = reference["cycles"][1]
    assert set(cycle2["active_workers_after"]) == {LOW, BAL}
    cycle4 = reference["cycles"][3]
    assert cycle4["physical_evictions"] == [LOW]
    assert LOW not in cycle4["active_workers_after"]


def test_balanced_worker_is_evicted_after_pause_warm_horizon(reference: dict) -> None:
    cycle8 = reference["cycles"][7]
    assert cycle8["physical_evictions"] == [BAL]
    assert cycle8["active_workers_after"] == []


def test_all_old_worker_processes_are_absent_after_eviction(reference: dict) -> None:
    assert len(reference["old_process_absence"]) == 2
    assert all(item["process_absent"] is True for item in reference["old_process_absence"])
    assert all(item["working_set_after_eviction_bytes"] is None for item in reference["old_process_absence"])


def test_rebirth_uses_distinct_worker_generation_and_exact_artifact(reference: dict) -> None:
    assert len(reference["reload_receipts"]) == 1
    reload = reference["reload_receipts"][0]
    assert reload["capability_id"] == LOW
    assert reload["old_worker"]["generation"] == 1
    assert reload["new_worker"]["generation"] == 2
    assert reload["old_worker"]["worker_nonce"] != reload["new_worker"]["worker_nonce"]
    assert reload["old_worker"]["pid"] != reload["new_worker"]["pid"]
    assert reload["state_restored"] is True
    assert reload["exact_artifact_identity_preserved"] is True


def test_parent_canonical_state_overrides_stale_eviction_checkpoint_before_reuse(reference: dict) -> None:
    checkpoints = {item["capability_id"]: item for item in reference["eviction_checkpoints"]}
    assert checkpoints[LOW]["state_payload"]["cycles_completed"] == 4
    # Balanced continues once after LOW was evicted, so latest mission state advances to 5.
    assert reference["cycles"][4]["execution"]["cycles_completed"] == 5
    sync = next(item for item in reference["state_syncs"] if item["cycle"] == 9 and item["target_capability"] == LOW)
    assert sync["reason"] == "post_reload_latest_canonical"
    assert reference["cycles"][8]["execution"]["cycles_completed"] == 6


def test_pre_eviction_sync_captures_latest_canonical_state(reference: dict) -> None:
    checkpoints = {item["capability_id"]: item for item in reference["eviction_checkpoints"]}
    assert checkpoints[LOW]["state_payload"]["cycles_completed"] == 4
    assert checkpoints[BAL]["state_payload"]["cycles_completed"] == 5
    reasons = {(item["cycle"], item["target_capability"], item["reason"]) for item in reference["state_syncs"]}
    assert (4, LOW, "pre_eviction_latest_canonical") in reasons
    assert (8, BAL, "pre_eviction_latest_canonical") in reasons


def test_physical_eviction_claim_remains_narrow(reference: dict) -> None:
    for receipt in reference["physical_eviction_receipts"]:
        assert receipt["process_terminated"] is True
        assert receipt["execution_body_evicted"] is True
        assert receipt["memory_reclaimed_bytes"] is None
        assert receipt["physical_memory_reclamation_verified"] is False
        assert receipt["forced_termination"] is False
    assert reference["boundaries"]["memory_reclaimed_bytes"] is None
    assert reference["boundaries"]["physical_memory_reclamation_verified"] is False


def test_main_process_never_imports_mission_implementation_and_compact_body_stays_empty(reference: dict) -> None:
    assert reference["main_process"]["target_module_loaded_before"] is False
    assert reference["main_process"]["target_module_loaded_after"] is False
    assert reference["main_process"]["underlying_compact_materialized_ids"] == []


def test_reclamation_receipts_are_replayable(reference: dict) -> None:
    for receipt in reference["logical_reclamation_receipts"]:
        payload = dict(receipt)
        claimed = payload.pop("fingerprint")
        assert canonical_sha256(payload) == claimed


def test_reference_fingerprint_is_replayable(reference: dict) -> None:
    payload = dict(reference)
    claimed = payload.pop("reference_fingerprint")
    assert canonical_sha256(payload) == claimed


def test_structural_projection_is_stable_across_real_process_runs(reference: dict) -> None:
    other = PhysicalResidencyMissionRuntime(ROOT).run(observe_processes=True)
    assert reference["reference_fingerprint"] != other["reference_fingerprint"]
    assert reference["structural_fingerprint"] == other["structural_fingerprint"]
    assert structural_projection(reference) == structural_projection(other)


def test_canonical_state_tamper_is_fail_closed() -> None:
    runtime = PhysicalResidencyMissionRuntime(ROOT)
    try:
        # Run the real mission once to establish a canonical record, then alter the detached payload.
        result = runtime.run(observe_processes=False)
        payload = dict(result["final_canonical_state"])
        payload["state_payload"] = dict(payload["state_payload"])
        payload["state_payload"]["cycles_completed"] = 99
        # Recomputing only outer JSON does not change the embedded canonical-state fingerprint.
        inner = dict(payload)
        fingerprint = inner.pop("fingerprint")
        assert canonical_sha256(inner) != fingerprint
    finally:
        runtime.registry.manager.shutdown_all()


def test_unexpected_worker_loss_is_blocked_before_implicit_rebirth() -> None:
    runtime = PhysicalResidencyMissionRuntime(ROOT)
    try:
        worker = runtime.registry.manager.ensure_worker(LOW)
        runtime.registry.manager.execute_active(LOW, runtime.payload, {"gpu_available": False})
        runtime.residency.observe_use(registry=runtime.registry, capability_id=LOW, cycle=1)
        runtime._commit_canonical_state(1, LOW)
        runtime.current_analysis = LOW
        generation = worker.identity.generation
        worker._terminate_now()

        with pytest.raises(RuntimeError, match="execution-body/residency drift"):
            runtime._assert_cycle_boundary_body_consistency(cycle=2)
        assert runtime.registry.manager._generations[LOW] == generation
        assert runtime.registry.materialized_ids == ()
    finally:
        runtime.registry.manager.shutdown_all()


def test_active_execution_api_never_auto_materializes_after_worker_death() -> None:
    runtime = PhysicalResidencyMissionRuntime(ROOT)
    try:
        worker = runtime.registry.manager.ensure_worker(LOW)
        generation = worker.identity.generation
        worker._terminate_now()
        with pytest.raises(RuntimeError, match="implicit worker rebirth is forbidden"):
            runtime.registry.manager.execute_active(LOW, runtime.payload, {"gpu_available": False})
        assert runtime.registry.manager._generations[LOW] == generation
        assert runtime.registry.materialized_ids == ()
    finally:
        runtime.registry.manager.shutdown_all()


def test_reactivation_rejects_parent_state_older_than_eviction_checkpoint() -> None:
    from gestaltwandler.state_types import CanonicalState
    from gestaltwandler.physical_residency_mission import CanonicalMissionStateRecord

    runtime = PhysicalResidencyMissionRuntime(ROOT)
    try:
        runtime.registry.manager.ensure_worker(LOW)
        checkpoint_state = CanonicalState(
            type="edge.mission.analysis_state.v1",
            payload={
                "cycles_completed": 4,
                "bytes_processed": 133000 * 4,
                "last_mode": "low_power.full",
                "last_quality": 0.82,
            },
            source_capability=LOW,
        )
        runtime.registry.manager.import_active_state(LOW, checkpoint_state)
        runtime.registry.manager.export_checkpoint(LOW)

        older = CanonicalState(
            type="edge.mission.analysis_state.v1",
            payload={
                "cycles_completed": 3,
                "bytes_processed": 133000 * 3,
                "last_mode": "balanced_cpu",
                "last_quality": 0.90,
            },
            source_capability=BAL,
        )
        runtime.canonical_state = CanonicalMissionStateRecord.from_state(3, older)
        with pytest.raises(RuntimeError, match="older than the eviction checkpoint"):
            runtime._assert_reactivation_freshness(cycle=9, capability_id=LOW)
    finally:
        runtime.registry.manager.shutdown_all()


def test_reference_reactivation_proves_canonical_state_is_newer_than_checkpoint(reference: dict) -> None:
    checks = reference["reactivation_freshness_checks"]
    assert len(checks) == 1
    check = checks[0]
    assert check["capability_id"] == LOW
    assert check["cycle"] == 9
    assert check["checkpoint_cycles_completed"] == 4
    assert check["canonical_cycles_completed"] == 5
    assert check["checkpoint_bytes_processed"] == 133000 * 4
    assert check["canonical_bytes_processed"] == 133000 * 5
    assert check["relation"] == "canonical_newer"
    payload = dict(check)
    claimed = payload.pop("fingerprint")
    assert canonical_sha256(payload) == claimed


def test_canonical_record_fingerprint_is_revalidated_before_import() -> None:
    from dataclasses import replace
    from gestaltwandler.state_types import CanonicalState
    from gestaltwandler.physical_residency_mission import CanonicalMissionStateRecord

    state = CanonicalState(
        type="edge.mission.analysis_state.v1",
        payload={
            "cycles_completed": 1,
            "bytes_processed": 133000,
            "last_mode": "low_power.full",
            "last_quality": 0.82,
        },
        source_capability=LOW,
    )
    record = CanonicalMissionStateRecord.from_state(1, state)
    tampered = replace(record, fingerprint="0" * 64)
    with pytest.raises(RuntimeError, match="fingerprint mismatch"):
        tampered.canonical_state()


def test_package_version_matches_project_metadata() -> None:
    import tomllib
    import gestaltwandler

    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert gestaltwandler.__version__ == pyproject["project"]["version"]
