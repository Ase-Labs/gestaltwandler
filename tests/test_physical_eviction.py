from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest

from gestaltwandler.edge import EdgeBudgetCatalog
from gestaltwandler.experience import canonical_sha256
from gestaltwandler.goal_model import GoalModel
from gestaltwandler.mission import MissionReference
from gestaltwandler.physical_eviction import (
    CHECKPOINT_SCHEMA,
    PhysicalEvictionPolicy,
    ProcessIsolatedCompactRegistry,
    observe_process_working_set_bytes,
    structural_reference_projection,
)
from gestaltwandler.physical_eviction_cli import TARGET, run_reference
from gestaltwandler.physical_eviction_validate import validate_hardware_runs
from gestaltwandler.resource_planning import IsolationPlanningEvidence, PlanningApplicationContext, ResourceAwareMissionResolver
from gestaltwandler.residency import LifecycleAwareMissionResolver, ReclamationReceipt, ReuseForecast, ResidencyPolicyContract, ResidencyState

ROOT = Path(__file__).resolve().parents[1]


def _forecast(cycle, parent, application, feasible, *, target_uses=0, horizon=4):
    uses = {cid: 0 for cid in feasible}
    uses[TARGET] = target_uses
    return ReuseForecast.model_validate({
        "schema": "gestaltwandler.gw022_reuse_forecast.v1",
        "authority": "ranking_hint",
        "forecast_source": "external_explicit_v1",
        "cycle": cycle,
        "horizon_cycles": horizon,
        "profile_id": parent.profile_id,
        "registry_sha256": parent.registry_sha256,
        "goal_sha256": parent.goal_sha256,
        "application_context_fingerprint": application.fingerprint,
        "expected_additional_uses": uses,
    })


def _setup_to_logical_reclamation():
    policy = PhysicalEvictionPolicy.from_yaml(ROOT / "config/eviction/physical_eviction_policy.yaml")
    registry = ProcessIsolatedCompactRegistry.from_file(ROOT / "data/mission/mission_registry.gwdna", policy)
    catalog = EdgeBudgetCatalog.from_yaml(ROOT / "config/mission/capability_budgets.yaml")
    goal = GoalModel.from_yaml(ROOT / "config/mission/goal.yaml")
    mission = MissionReference.from_yaml(ROOT / "config/mission/reference_mission.yaml")
    profile = mission.snapshots[1].profile
    evidence = IsolationPlanningEvidence.from_files(
        ROOT / "data/isolation/windows/windows_capability_isolation_evidence.json",
        ROOT / "config/resource_planning/planning_bridge_contract.yaml",
    )
    parent = ResourceAwareMissionResolver(evidence)
    application = PlanningApplicationContext.from_yaml(ROOT / "config/resource_planning/reference_application.yaml")
    residency_policy = ResidencyPolicyContract.from_yaml(ROOT / "config/residency/residency_policy.yaml")
    state = ResidencyState()
    lifecycle = LifecycleAwareMissionResolver(parent, residency_policy, state)
    parent_cold = parent.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application)
    feasible = {item.base.capability_id for item in parent_cold.evaluations if item.base.feasible}
    decision = lifecycle.resolve(
        registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application,
        forecast=_forecast(1, parent_cold, application, feasible, target_uses=5, horizon=6),
    )
    assert decision.selected_capability == TARGET
    payload = (ROOT / "data/input/sample.txt").read_bytes()
    first = registry.get(TARGET).execute(payload, {"gpu_available": False})
    state.observe_use(registry=registry, capability_id=TARGET, cycle=1)
    parent_warm = parent.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application)
    logical = state.evaluate_reclamation(
        registry=registry,
        policy=residency_policy,
        parent_decision=parent_warm,
        forecast=_forecast(4, parent_warm, application, feasible),
    )[0]
    return registry, state, logical, payload, first


def test_policy_is_layered_on_exact_frozen_gw022_policy() -> None:
    policy = PhysicalEvictionPolicy.from_yaml(ROOT / "config/eviction/physical_eviction_policy.yaml")
    parent = ResidencyPolicyContract.from_yaml(ROOT / "config/residency/residency_policy.yaml")
    assert policy.parent_residency_policy_fingerprint == parent.fingerprint
    assert policy.physical_eviction_definition == "worker_process_terminated_v1"
    assert policy.may_claim_memory_reclaimed_bytes is False
    assert policy.physical_memory_reclamation_verified is False


def test_metadata_lookup_does_not_start_worker_or_materialize_underlying_registry() -> None:
    policy = PhysicalEvictionPolicy.from_yaml(ROOT / "config/eviction/physical_eviction_policy.yaml")
    registry = ProcessIsolatedCompactRegistry.from_file(ROOT / "data/mission/mission_registry.gwdna", policy)
    try:
        registry.meta_for(TARGET)
        registry.providers_for("edge_analysis")
        assert registry.materialized_ids == ()
        assert registry.compact.materialized_ids == ()
    finally:
        registry.manager.shutdown_all()


def test_execution_materializes_only_isolated_worker() -> None:
    policy = PhysicalEvictionPolicy.from_yaml(ROOT / "config/eviction/physical_eviction_policy.yaml")
    registry = ProcessIsolatedCompactRegistry.from_file(ROOT / "data/mission/mission_registry.gwdna", policy)
    try:
        payload = (ROOT / "data/input/sample.txt").read_bytes()
        out = registry.get(TARGET).execute(payload, {"gpu_available": False})
        assert out["cycles_completed"] == 1
        assert registry.materialized_ids == (TARGET,)
        assert registry.compact.materialized_ids == ()
        identity = registry.manager.worker_identity(TARGET)
        assert identity is not None and identity.pid > 0 and identity.generation == 1
        meta = registry.meta_for(TARGET)
        assert identity.code_sha256 == meta.code_sha256
    finally:
        registry.manager.shutdown_all()


def test_physical_eviction_requires_prior_logical_reclamation() -> None:
    registry, state, logical, _payload, _first = _setup_to_logical_reclamation()
    try:
        state.observe_use(registry=registry, capability_id=TARGET, cycle=5)
        with pytest.raises(RuntimeError, match="logically resident"):
            registry.manager.evict_after_logical_reclamation(
                capability_id=TARGET, logical_receipt=logical, residency=state, registry_view=registry
            )
    finally:
        registry.manager.shutdown_all()


def test_physical_eviction_terminates_worker_but_claims_no_reclaimed_bytes() -> None:
    registry, state, logical, _payload, _first = _setup_to_logical_reclamation()
    try:
        old = registry.manager.worker_identity(TARGET)
        assert old is not None
        receipt = registry.manager.evict_after_logical_reclamation(
            capability_id=TARGET, logical_receipt=logical, residency=state, registry_view=registry
        )
        assert receipt.process_terminated is True
        assert receipt.execution_body_evicted is True
        assert receipt.memory_reclaimed_bytes is None
        assert receipt.physical_memory_reclamation_verified is False
        assert receipt.active_worker_after is False
        assert registry.materialized_ids == ()
        assert registry.compact.materialized_ids == ()
        assert observe_process_working_set_bytes(old.pid) is None
    finally:
        registry.manager.shutdown_all()


def test_stateful_eviction_creates_replayable_exact_artifact_checkpoint() -> None:
    registry, state, logical, _payload, first = _setup_to_logical_reclamation()
    try:
        registry.manager.evict_after_logical_reclamation(
            capability_id=TARGET, logical_receipt=logical, residency=state, registry_view=registry
        )
        checkpoint = registry.manager._checkpoints[TARGET]
        payload = checkpoint.to_dict(); claimed = payload.pop("fingerprint")
        assert canonical_sha256(payload) == claimed
        assert checkpoint.state_type == "edge.mission.analysis_state.v1"
        assert checkpoint.state_payload["cycles_completed"] == first["cycles_completed"] == 1
        assert checkpoint.code_sha256 == registry.meta_for(TARGET).code_sha256
    finally:
        registry.manager.shutdown_all()


def test_tampered_checkpoint_is_blocked_before_reload() -> None:
    registry, state, logical, _payload, _first = _setup_to_logical_reclamation()
    try:
        registry.manager.evict_after_logical_reclamation(
            capability_id=TARGET, logical_receipt=logical, residency=state, registry_view=registry
        )
        cp = registry.manager._checkpoints[TARGET]
        object.__setattr__(cp, "state_payload", {**cp.state_payload, "cycles_completed": 999})
        with pytest.raises(RuntimeError, match="checkpoint integrity mismatch"):
            registry.manager.reload(TARGET)
    finally:
        registry.manager.shutdown_all()


def test_reload_uses_new_worker_and_restores_state() -> None:
    registry, state, logical, payload, first = _setup_to_logical_reclamation()
    try:
        old = registry.manager.worker_identity(TARGET)
        eviction = registry.manager.evict_after_logical_reclamation(
            capability_id=TARGET, logical_receipt=logical, residency=state, registry_view=registry
        )
        reload = registry.manager.reload(TARGET)
        new = registry.manager.worker_identity(TARGET)
        assert old is not None and new is not None
        assert new.generation == old.generation + 1
        assert new.worker_nonce != old.worker_nonce
        assert new.pid != old.pid
        assert reload.state_restored is True
        assert reload.exact_artifact_identity_preserved is True
        assert reload.prior_eviction_fingerprint == eviction.fingerprint
        second = registry.get(TARGET).execute(payload, {"gpu_available": False})
        assert first["cycles_completed"] == 1
        assert second["cycles_completed"] == 2
        assert second["bytes_processed"] == first["bytes_processed"] * 2
    finally:
        registry.manager.shutdown_all()


def test_logical_reclamation_receipt_tampering_blocks_physical_eviction() -> None:
    registry, state, logical, _payload, _first = _setup_to_logical_reclamation()
    try:
        object.__setattr__(logical, "reason", "tampered")
        with pytest.raises(RuntimeError, match="receipt integrity mismatch"):
            registry.manager.evict_after_logical_reclamation(
                capability_id=TARGET, logical_receipt=logical, residency=state, registry_view=registry
            )
    finally:
        registry.manager.shutdown_all()


def test_worker_working_set_observer_sees_current_process() -> None:
    value = observe_process_working_set_bytes(os.getpid())
    assert value is not None and value > 0


def test_reference_proves_execution_body_eviction_and_state_continuity() -> None:
    result = run_reference(ROOT, hardware_observe=True)
    assert result["physical_eviction"]["process_terminated"] is True
    assert result["physical_eviction"]["execution_body_evicted"] is True
    assert result["physical_eviction"]["memory_reclaimed_bytes"] is None
    assert result["reload"]["state_restored"] is True
    assert result["state_continued_after_reload"] is True
    assert result["first_execution"]["cycles_completed"] == 1
    assert result["second_execution"]["cycles_completed"] == 2
    assert result["main_process"]["underlying_compact_materialized_ids_after"] == []
    assert result["hardware_observation"]["old_worker_process_absent_after_eviction"] is True


def test_structural_projection_ignores_run_specific_worker_identity_and_timing() -> None:
    a = run_reference(ROOT, hardware_observe=True)
    b = run_reference(ROOT, hardware_observe=True)
    assert a["reference_fingerprint"] != b["reference_fingerprint"]
    assert a["structural_fingerprint"] == b["structural_fingerprint"]
    assert structural_reference_projection(a) == structural_reference_projection(b)


def test_eviction_and_reload_receipts_are_replayable() -> None:
    result = run_reference(ROOT, hardware_observe=False)
    for key in ("physical_eviction", "reload"):
        payload = dict(result[key]); claimed = payload.pop("fingerprint")
        assert canonical_sha256(payload) == claimed


def test_main_process_never_materializes_target_implementation_in_reference() -> None:
    result = run_reference(ROOT, hardware_observe=False)
    assert result["main_process"]["target_module_loaded_before"] is False
    assert result["main_process"]["target_module_loaded_after"] is False
    assert result["main_process"]["underlying_compact_materialized_ids_after"] == []


def test_reference_boundary_explicitly_defers_physical_memory_reclamation_claim() -> None:
    result = run_reference(ROOT, hardware_observe=True)
    assert result["hardware_observation"]["memory_reclaimed_bytes"] is None
    assert result["hardware_observation"]["physical_memory_reclamation_verified"] is False
    assert result["boundaries"]["memory_reclaimed_bytes_claimed"] is False
    assert result["boundaries"]["python_main_process_module_unload_claimed"] is False


# --- Chef-Planer v0.23.1 freeze tests ---

def _resign_reclamation(receipt: ReclamationReceipt, **changes) -> ReclamationReceipt:
    staged = replace(receipt, **changes, fingerprint="")
    body = staged.to_dict()
    body.pop("fingerprint")
    return replace(staged, fingerprint=canonical_sha256(body))


def _write_windows_like_reference(path: Path) -> dict:
    data = run_reference(ROOT, hardware_observe=True)
    data["hardware_observation"]["observer"] = "win32_working_set_v1"
    data.pop("reference_fingerprint")
    data["reference_fingerprint"] = canonical_sha256(data)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return data


def test_physical_eviction_requires_exact_parent_residency_policy_receipt() -> None:
    registry, state, logical, _payload, _first = _setup_to_logical_reclamation()
    try:
        wrong = _resign_reclamation(logical, policy_fingerprint="0" * 64)
        with pytest.raises(RuntimeError, match="parent policy mismatch"):
            registry.manager.evict_after_logical_reclamation(
                capability_id=TARGET, logical_receipt=wrong, residency=state, registry_view=registry
            )
    finally:
        registry.manager.shutdown_all()


def test_reload_revalidates_physical_eviction_receipt_before_use() -> None:
    registry, state, logical, _payload, _first = _setup_to_logical_reclamation()
    try:
        eviction = registry.manager.evict_after_logical_reclamation(
            capability_id=TARGET, logical_receipt=logical, residency=state, registry_view=registry
        )
        object.__setattr__(eviction, "exit_code", 99)
        with pytest.raises(RuntimeError, match="physical eviction receipt integrity mismatch"):
            registry.manager.reload(TARGET)
    finally:
        registry.manager.shutdown_all()


def test_physical_eviction_policy_drift_is_fail_closed_at_worker_boundary() -> None:
    policy = PhysicalEvictionPolicy.from_yaml(ROOT / "config/eviction/physical_eviction_policy.yaml")
    registry = ProcessIsolatedCompactRegistry.from_file(ROOT / "data/mission/mission_registry.gwdna", policy)
    try:
        object.__setattr__(registry.manager.policy, "graceful_shutdown_timeout_ms", 4000)
        with pytest.raises(RuntimeError, match="policy drift"):
            registry.get(TARGET).execute(b"abc", {"gpu_available": False})
        assert registry.manager.active_worker_count == 0
    finally:
        registry.manager.shutdown_all()


def test_worker_rpc_stream_is_serialized_for_concurrent_callers() -> None:
    policy = PhysicalEvictionPolicy.from_yaml(ROOT / "config/eviction/physical_eviction_policy.yaml")
    registry = ProcessIsolatedCompactRegistry.from_file(ROOT / "data/mission/mission_registry.gwdna", policy)
    try:
        worker = registry.manager.ensure_worker(TARGET)
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _i: worker.ping(), range(32)))
        assert results == [True] * 32
        assert registry.manager.active_worker_count == 1
    finally:
        registry.manager.shutdown_all()


def test_hardware_validator_replays_nested_receipts_and_distinct_workers(tmp_path: Path) -> None:
    run_dir = tmp_path / "runs"
    run_dir.mkdir()
    _write_windows_like_reference(run_dir / "run_01.json")
    _write_windows_like_reference(run_dir / "run_02.json")
    result = validate_hardware_runs(
        ROOT, run_dir, expected_runs=2, hardware_identity="3af60baabe8c3237bef351a29ec5e127dddae9f354372fb3f01ab2ccd08b5a88"
    )
    assert result["valid"] is True
    assert result["validated_runs"] == 2
    assert result["distinct_worker_nonces"] == 4
    assert result["memory_reclaimed_bytes_claimed"] is False


def test_hardware_validator_rejects_resigned_old_process_presence(tmp_path: Path) -> None:
    run_dir = tmp_path / "runs"
    run_dir.mkdir()
    path = run_dir / "run_01.json"
    data = _write_windows_like_reference(path)
    data["hardware_observation"]["old_worker_working_set_after_eviction_bytes"] = 123456
    data["hardware_observation"]["old_worker_process_absent_after_eviction"] = False
    data.pop("reference_fingerprint")
    data["reference_fingerprint"] = canonical_sha256(data)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="old PID still has observable Working Set"):
        validate_hardware_runs(
            ROOT, run_dir, expected_runs=1, hardware_identity="3af60baabe8c3237bef351a29ec5e127dddae9f354372fb3f01ab2ccd08b5a88"
        )

# --- Chef-Planer v0.23.2 final Windows hardware freeze test ---

def test_frozen_windows_physical_eviction_evidence_revalidates_exactly() -> None:
    root = ROOT / "data" / "eviction" / "windows"
    validation = json.loads((root / "windows_physical_eviction_validation.json").read_text(encoding="utf-8-sig"))
    manifest = json.loads((root / "gate_manifest.json").read_text(encoding="utf-8-sig"))
    replay = validate_hardware_runs(
        ROOT,
        root / "runs",
        expected_runs=5,
        hardware_identity="3af60baabe8c3237bef351a29ec5e127dddae9f354372fb3f01ab2ccd08b5a88",
    )
    assert validation["valid"] is True
    assert replay == validation
    assert replay["validated_runs"] == 5
    assert replay["distinct_reference_fingerprints"] == 5
    assert replay["distinct_worker_nonces"] == 10
    assert replay["structural_fingerprint"] == "e24f818967647fcc59c19b3d056d1c3f33136cf0f3b4d7e5b95b57ab6a7e83ef"
    assert replay["policy_fingerprint"] == "34d364a7ee630fb7ec4ca2bf085a8fd1f778578ef91679001b3c4e832d5f716a"
    assert replay["parent_residency_policy_fingerprint"] == "0ac73e3549b8d188a71b2a61911ec6cc513d1fdd133d9530556955f0000de181"
    assert replay["registry_sha256"] == "9aac45734f969f65c8331402df82c7cd85b623af526f375351c70b238b92ed09"
    assert replay["memory_reclaimed_bytes_claimed"] is False
    assert replay["physical_memory_reclamation_verified"] is False
    assert manifest["all_old_workers_terminated"] is True
    assert manifest["all_old_workers_absent_after"] is True
    assert manifest["all_state_restored"] is True
    assert manifest["all_state_continued"] is True
    assert manifest["all_workers_distinct_by_nonce"] is True
    for item in replay["runs"]:
        assert item["old_worker_pid"] != item["new_worker_pid"]
        assert item["old_worker_nonce"] != item["new_worker_nonce"]
        assert item["old_worker_working_set_before_eviction_bytes"] > 0
        assert item["new_worker_working_set_after_reload_bytes"] > 0
        assert item["reload_wall_time_ns"] > 0
