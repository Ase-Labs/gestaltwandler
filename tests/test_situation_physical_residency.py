from __future__ import annotations

import json
from pathlib import Path
import tomllib

import pytest

from gestaltwandler import __version__
from gestaltwandler.experience import canonical_sha256
from gestaltwandler.situation_residency import (
    SituationAwarePhysicalResidencyRuntime,
    SituationPhysicalResidencyPolicy,
    structural_projection,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def result() -> dict:
    runtime = SituationAwarePhysicalResidencyRuntime(ROOT)
    return runtime.run(observe_processes=False)


def test_package_version_tracks_current_release() -> None:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["version"] == __version__


def test_exact_three_profile_scope_is_frozen() -> None:
    runtime = SituationAwarePhysicalResidencyRuntime(ROOT)
    try:
        assert tuple(runtime.parent.contract.application.profile_ids) == (
            "mission.nominal_gpu",
            "mission.gpu_lost",
            "mission.low_energy",
        )
        assert set(runtime.policy.profile_map) == set(runtime.parent.contract.application.profile_ids)
        assert runtime.parent.contract.authority == "ranking_only"
        assert runtime.residency_policy.authority == "ranking_only"
    finally:
        runtime.registry.manager.shutdown_all()


def test_same_profile_id_with_changed_budget_is_rejected() -> None:
    runtime = SituationAwarePhysicalResidencyRuntime(ROOT)
    try:
        nominal = runtime.profiles["mission.nominal_gpu"].model_copy(update={"ram_budget_mb": 12345.0})
        with pytest.raises(RuntimeError, match="exact profile drift"):
            runtime._assert_profile_authorized(nominal)
    finally:
        runtime.registry.manager.shutdown_all()


def test_unknown_profile_is_rejected() -> None:
    runtime = SituationAwarePhysicalResidencyRuntime(ROOT)
    try:
        unknown = runtime.profiles["mission.nominal_gpu"].model_copy(update={"id": "mission.untrusted"})
        with pytest.raises(RuntimeError, match="outside authorized multi-profile scope"):
            runtime._assert_profile_authorized(unknown)
    finally:
        runtime.registry.manager.shutdown_all()


def test_profile_changes_re_resolve_every_cycle(result: dict) -> None:
    events = result["profile_resolution_events"]
    assert len(events) == 10
    assert all(item["re_resolve_performed"] for item in events)
    assert [item["current_profile_id"] for item in events] == [
        "mission.nominal_gpu",
        "mission.gpu_lost",
        "mission.low_energy",
        "mission.nominal_gpu",
        "mission.gpu_lost",
        "mission.low_energy",
        "mission.low_energy",
        "mission.nominal_gpu",
        "mission.gpu_lost",
        "mission.low_energy",
    ]


def test_hard_feasible_cohort_changes_with_exact_situation(result: dict) -> None:
    by_cycle = {item["cycle"]: item for item in result["cycles"]}
    assert by_cycle[1]["hard_feasible_candidates"] == [
        "mission.analysis.balanced_cpu",
        "mission.analysis.low_power.full",
        "mission.analysis.rich_gpu",
    ]
    assert by_cycle[2]["hard_feasible_candidates"] == [
        "mission.analysis.balanced_cpu",
        "mission.analysis.low_power.full",
    ]
    assert by_cycle[3]["hard_feasible_candidates"] == ["mission.analysis.low_power.full"]
    assert result["boundaries"]["situation_profile_changes_hard_feasible_cohort"] is True
    assert result["boundaries"]["planning_bridge_may_change_hard_feasibility"] is False


def test_real_selection_sequence_follows_situation(result: dict) -> None:
    assert [item["selected_capability"] for item in result["cycles"]] == [
        "mission.analysis.rich_gpu",
        "mission.analysis.balanced_cpu",
        "mission.analysis.low_power.full",
        None,
        None,
        "mission.analysis.low_power.full",
        "mission.analysis.low_power.full",
        "mission.analysis.rich_gpu",
        "mission.analysis.balanced_cpu",
        "mission.analysis.low_power.full",
    ]


def test_two_workers_are_physically_evicted_after_warm_horizon(result: dict) -> None:
    assert [(c["cycle"], c["physical_evictions"]) for c in result["cycles"] if c["physical_evictions"]] == [
        (4, ["mission.analysis.rich_gpu"]),
        (5, ["mission.analysis.balanced_cpu"]),
    ]
    assert len(result["physical_eviction_receipts"]) == 2
    assert all(item["process_terminated"] for item in result["physical_eviction_receipts"])
    assert all(item["execution_body_evicted"] for item in result["physical_eviction_receipts"])
    assert all(item["forced_termination"] is False for item in result["physical_eviction_receipts"])


def test_profile_specific_organs_return_as_generation_two(result: dict) -> None:
    reloads = {item["capability_id"]: item for item in result["reload_receipts"]}
    assert set(reloads) == {"mission.analysis.rich_gpu", "mission.analysis.balanced_cpu"}
    for item in reloads.values():
        assert item["old_worker"]["generation"] == 1
        assert item["new_worker"]["generation"] == 2
        assert item["old_worker"]["worker_nonce"] != item["new_worker"]["worker_nonce"]
        assert item["state_restored"] is True
        assert item["exact_artifact_identity_preserved"] is True


def test_reactivation_uses_newer_mission_state_not_stale_checkpoint(result: dict) -> None:
    checks = {item["capability_id"]: item for item in result["reactivation_freshness_checks"]}
    rich = checks["mission.analysis.rich_gpu"]
    balanced = checks["mission.analysis.balanced_cpu"]
    assert (rich["checkpoint_cycles_completed"], rich["canonical_cycles_completed"], rich["relation"]) == (3, 5, "canonical_newer")
    assert (balanced["checkpoint_cycles_completed"], balanced["canonical_cycles_completed"], balanced["relation"]) == (3, 6, "canonical_newer")


def test_final_state_continues_across_all_profile_changes(result: dict) -> None:
    state = result["final_canonical_state"]["state_payload"]
    assert state["cycles_completed"] == 8
    assert state["bytes_processed"] == 1_064_000
    assert state["last_mode"] == "low_power_full"


def test_main_process_stays_metadata_only(result: dict) -> None:
    main = result["main_process"]
    assert main["target_module_loaded_before"] is False
    assert main["target_module_loaded_after"] is False
    assert main["underlying_compact_materialized_ids"] == []


def test_authority_boundaries_remain_narrow(result: dict) -> None:
    boundaries = result["boundaries"]
    assert boundaries["planning_authority"] == "ranking_only"
    assert boundaries["forecast_authority"] == "ranking_hint"
    assert boundaries["memory_reclaimed_bytes"] is None
    assert boundaries["physical_memory_reclamation_verified"] is False
    assert boundaries["safety_changed"] is False
    assert boundaries["qualification_authority_changed"] is False
    assert boundaries["profile_ids_alone_are_authoritative"] is False


def test_structural_and_reference_fingerprints_replay(result: dict) -> None:
    assert canonical_sha256(structural_projection(result)) == result["structural_fingerprint"]
    replay = dict(result)
    claimed = replay.pop("reference_fingerprint")
    assert canonical_sha256(replay) == claimed


def test_reference_file_matches_live_semantics(result: dict) -> None:
    frozen = json.loads((ROOT / "data" / "situation_residency" / "real_situation_physical_residency.json").read_text())
    assert frozen["structural_fingerprint"] == result["structural_fingerprint"]
    assert [c["selected_capability"] for c in frozen["cycles"]] == [c["selected_capability"] for c in result["cycles"]]


def test_parent_gw024_policy_is_real_not_decorative() -> None:
    runtime = SituationAwarePhysicalResidencyRuntime(ROOT)
    try:
        assert runtime.policy.parent_gw024_policy_fingerprint == runtime.parent_gw024_policy.fingerprint
        runtime.policy = runtime.policy.model_copy(update={"parent_gw024_policy_fingerprint": "0" * 64})
        with pytest.raises(RuntimeError, match="frozen GW-024 parent policy mismatch"):
            runtime._validate_bindings()
    finally:
        runtime.registry.manager.shutdown_all()


def test_scope_chain_is_revalidated_before_cycle_use() -> None:
    runtime = SituationAwarePhysicalResidencyRuntime(ROOT)
    try:
        runtime.policy = runtime.policy.model_copy(update={"goal_sha256": "0" * 64})
        with pytest.raises(RuntimeError, match="Goal identity mismatch"):
            runtime.run(observe_processes=False)
        assert runtime.registry.materialized_ids == ()
    finally:
        runtime.registry.manager.shutdown_all()


def test_expanded_child_policy_chain_is_exact() -> None:
    runtime = SituationAwarePhysicalResidencyRuntime(ROOT)
    try:
        assert runtime.residency_policy.parent_planning_contract_fingerprint == runtime.parent.contract.fingerprint
        assert runtime.eviction_policy.parent_residency_policy_fingerprint == runtime.residency_policy.fingerprint
        assert tuple(item.profile_id for item in runtime.policy.authorized_profiles) == tuple(runtime.parent.contract.application.profile_ids)
    finally:
        runtime.registry.manager.shutdown_all()


def test_authority_semantics_distinguish_situation_from_ranking(result: dict) -> None:
    b = result["boundaries"]
    assert b["situation_profile_changes_hard_feasible_cohort"] is True
    assert b["planning_bridge_may_change_hard_feasibility"] is False
    assert b["planning_authority"] == "ranking_only"
