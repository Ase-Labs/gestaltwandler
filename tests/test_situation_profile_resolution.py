from __future__ import annotations

import json
from pathlib import Path
import tomllib

import pytest
from pydantic import ValidationError
import yaml

from gestaltwandler import __version__
from gestaltwandler.experience import canonical_sha256
from gestaltwandler.situation_residency import AuthorizedProfileBinding
from gestaltwandler.situation_profile_resolution import (
    AuthorizedSituationProfile,
    ResolvedProfileIdentity,
    SituationProfileResolutionDecision,
    SituationProfileResolutionError,
    SituationProfileResolvedPhysicalResidencyRuntime,
    SituationProfileResolver,
    SituationSnapshot,
    structural_projection,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def result() -> dict:
    runtime = SituationProfileResolvedPhysicalResidencyRuntime(ROOT)
    return runtime.run(observe_processes=False)


def test_release_version_matches_pyproject() -> None:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["version"] == __version__


def test_gw026_policy_is_exactly_bound_to_frozen_gw025_parent() -> None:
    runtime = SituationProfileResolvedPhysicalResidencyRuntime(ROOT)
    try:
        assert runtime.policy.parent_gw025_policy_fingerprint == runtime.engine.policy.fingerprint
        assert tuple(item.profile_id for item in runtime.policy.authorized_profiles) == (
            "mission.nominal_gpu",
            "mission.gpu_lost",
            "mission.low_energy",
        )
        assert [item.profile_sha256 for item in runtime.policy.authorized_profiles] == [
            runtime.engine.policy.profile_map[item.profile_id] for item in runtime.policy.authorized_profiles
        ]
    finally:
        runtime.engine.registry.manager.shutdown_all()


def test_reference_mission_contains_no_profile_id_input() -> None:
    raw = yaml.safe_load((ROOT / "config" / "situation_profile_resolution" / "reference_mission.yaml").read_text())
    assert all("profile_id" not in cycle for cycle in raw["cycles"])
    assert all("profile_id" not in cycle["situation_snapshot"] for cycle in raw["cycles"])


def test_snapshot_schema_rejects_profile_id_injection() -> None:
    runtime = SituationProfileResolvedPhysicalResidencyRuntime(ROOT)
    try:
        payload = runtime.plan.cycles[0].situation_snapshot.model_dump(mode="json")
        payload["profile_id"] = "mission.nominal_gpu"
        with pytest.raises(ValidationError):
            SituationSnapshot.model_validate(payload)
    finally:
        runtime.engine.registry.manager.shutdown_all()


def test_reference_snapshots_resolve_to_exact_three_authorized_profiles(result: dict) -> None:
    assert [item["selected_profile_id"] for item in result["profile_resolution_decisions"]] == [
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
    assert all(item["status"] == "resolved" for item in result["profile_resolution_decisions"])
    assert all(len(item["matched_profiles"]) == 1 for item in result["profile_resolution_decisions"])


def test_resolution_decisions_are_replay_complete(result: dict) -> None:
    for item in result["profile_resolution_decisions"]:
        replay = dict(item)
        claimed = replay.pop("fingerprint")
        assert canonical_sha256(replay) == claimed
        assert canonical_sha256(item["snapshot"]) == item["snapshot_fingerprint"]


def test_unknown_snapshot_is_fail_closed_before_gw025() -> None:
    runtime = SituationProfileResolvedPhysicalResidencyRuntime(ROOT)
    try:
        snapshot = runtime.plan.cycles[0].situation_snapshot.model_copy(update={"energy_available_j": 49.0})
        decision = runtime.resolver.resolve(snapshot)
        assert decision.status == "unknown"
        assert decision.matched_profiles == ()
        with pytest.raises(SituationProfileResolutionError, match="UNKNOWN"):
            runtime.resolver.require_unique(snapshot)
    finally:
        runtime.engine.registry.manager.shutdown_all()


def test_unknown_first_cycle_stops_before_any_worker_exists() -> None:
    runtime = SituationProfileResolvedPhysicalResidencyRuntime(ROOT)
    try:
        first = runtime.plan.cycles[0]
        unknown = first.situation_snapshot.model_copy(update={"network_available": False})
        runtime.plan = runtime.plan.model_copy(
            update={"cycles": (first.model_copy(update={"situation_snapshot": unknown}),) + runtime.plan.cycles[1:]}
        )
        with pytest.raises(SituationProfileResolutionError, match="UNKNOWN"):
            runtime.run(observe_processes=False)
        assert runtime.engine.registry.materialized_ids == ()
        assert runtime.engine.residency.logical_resident_ids == ()
    finally:
        runtime.engine.registry.manager.shutdown_all()


def test_ambiguous_match_is_fail_closed_not_ranked() -> None:
    runtime = SituationProfileResolvedPhysicalResidencyRuntime(ROOT)
    try:
        nominal = runtime.engine.profiles["mission.nominal_gpu"]
        clone = nominal.model_copy(update={"id": "mission.nominal_gpu.clone"})
        clone_sha = canonical_sha256(clone.model_dump(mode="json"))
        parent2 = runtime.engine.policy.model_copy(
            update={
                "authorized_profiles": runtime.engine.policy.authorized_profiles
                + (AuthorizedProfileBinding(profile_id=clone.id, profile_sha256=clone_sha),)
            }
        )
        child2 = runtime.policy.model_copy(
            update={
                "parent_gw025_policy_fingerprint": parent2.fingerprint,
                "authorized_profiles": runtime.policy.authorized_profiles
                + (
                    AuthorizedSituationProfile(
                        profile_id=clone.id,
                        profile_sha256=clone_sha,
                        hardware_health="nominal",
                    ),
                ),
            }
        )
        profiles = dict(runtime.engine.profiles)
        profiles[clone.id] = clone
        resolver = SituationProfileResolver(
            policy=child2,
            parent_policy=parent2,
            profiles=profiles,
            authority_context=runtime.resolution_authority_context,
        )
        decision = resolver.resolve(runtime.plan.cycles[0].situation_snapshot)
        assert decision.status == "ambiguous"
        assert [item.profile_id for item in decision.matched_profiles] == [
            "mission.nominal_gpu",
            "mission.nominal_gpu.clone",
        ]
        with pytest.raises(SituationProfileResolutionError, match="AMBIGUOUS"):
            resolver.require_unique(runtime.plan.cycles[0].situation_snapshot)
    finally:
        runtime.engine.registry.manager.shutdown_all()


def test_hardware_health_is_part_of_resolution_not_an_annotation() -> None:
    runtime = SituationProfileResolvedPhysicalResidencyRuntime(ROOT)
    try:
        snapshot = runtime.plan.cycles[0].situation_snapshot.model_copy(update={"hardware_health": "gpu_unavailable"})
        decision = runtime.resolver.resolve(snapshot)
        assert decision.status == "unknown"
    finally:
        runtime.engine.registry.manager.shutdown_all()


def test_loaded_profile_drift_is_revalidated_before_resolution() -> None:
    runtime = SituationProfileResolvedPhysicalResidencyRuntime(ROOT)
    try:
        runtime.engine.profiles["mission.nominal_gpu"].ram_budget_mb = 16383.0
        with pytest.raises(RuntimeError, match="loaded profile drift"):
            runtime.resolver.resolve(runtime.plan.cycles[0].situation_snapshot)
    finally:
        runtime.engine.registry.manager.shutdown_all()


def test_parent_gw025_policy_drift_is_revalidated_before_cycle_use() -> None:
    runtime = SituationProfileResolvedPhysicalResidencyRuntime(ROOT)
    try:
        runtime.policy = runtime.policy.model_copy(update={"parent_gw025_policy_fingerprint": "0" * 64})
        runtime.resolver.policy = runtime.policy
        with pytest.raises(RuntimeError, match="frozen GW-025 parent policy mismatch"):
            runtime.run(observe_processes=False)
        assert runtime.engine.registry.materialized_ids == ()
    finally:
        runtime.engine.registry.manager.shutdown_all()


def test_resolution_decision_drift_is_detected_before_use() -> None:
    runtime = SituationProfileResolvedPhysicalResidencyRuntime(ROOT)
    try:
        decision = runtime.resolver.require_unique(runtime.plan.cycles[0].situation_snapshot)
        tampered = decision.model_copy(update={"selected_profile_id": "mission.gpu_lost"})
        with pytest.raises(RuntimeError, match="decision fingerprint mismatch"):
            runtime.resolver.revalidate_decision(tampered)
    finally:
        runtime.engine.registry.manager.shutdown_all()


def test_profile_resolution_happens_every_cycle(result: dict) -> None:
    events = result["profile_resolution_events"]
    assert len(events) == 10
    assert all(item["re_resolve_performed"] for item in events)
    assert all(item["resolution_status"] == "resolved" for item in events)
    assert all(len(item["matched_profile_ids"]) == 1 for item in events)


def test_hard_feasible_cohorts_are_still_created_by_resolved_situation(result: dict) -> None:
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


def test_selection_sequence_is_same_only_after_profile_authority(result: dict) -> None:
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


def test_physical_eviction_and_generation_two_reactivation_remain_intact(result: dict) -> None:
    assert [(item["cycle"], item["physical_evictions"]) for item in result["cycles"] if item["physical_evictions"]] == [
        (4, ["mission.analysis.rich_gpu"]),
        (5, ["mission.analysis.balanced_cpu"]),
    ]
    reloads = {item["capability_id"]: item for item in result["reload_receipts"]}
    assert set(reloads) == {"mission.analysis.rich_gpu", "mission.analysis.balanced_cpu"}
    assert all(item["old_worker"]["generation"] == 1 for item in reloads.values())
    assert all(item["new_worker"]["generation"] == 2 for item in reloads.values())


def test_final_canonical_state_remains_continuous(result: dict) -> None:
    state = result["final_canonical_state"]["state_payload"]
    assert state["cycles_completed"] == 8
    assert state["bytes_processed"] == 1_064_000
    assert state["last_mode"] == "low_power_full"


def test_main_process_stays_metadata_only(result: dict) -> None:
    main = result["main_process"]
    assert main["target_module_loaded_before"] is False
    assert main["target_module_loaded_after"] is False
    assert main["underlying_compact_materialized_ids"] == []


def test_authority_boundaries_are_explicit_and_narrow(result: dict) -> None:
    b = result["boundaries"]
    assert b["profile_id_supplied_by_mission"] is False
    assert b["snapshot_is_hardware_attestation"] is False
    assert b["profile_resolution_authority"] == "authorized_profile_resolution_only"
    assert b["zero_match_semantics"] == "fail_closed_unknown_v1"
    assert b["multiple_match_semantics"] == "fail_closed_ambiguous_v1"
    assert b["may_create_new_profile"] is False
    assert b["may_rewrite_authorized_profile"] is False
    assert b["planning_authority"] == "ranking_only"
    assert b["planning_bridge_may_change_hard_feasibility"] is False
    assert b["memory_reclaimed_bytes"] is None
    assert b["physical_memory_reclamation_verified"] is False
    assert b["hardware_measurement_claimed"] is False


def test_structural_and_reference_fingerprints_replay(result: dict) -> None:
    assert canonical_sha256(structural_projection(result)) == result["structural_fingerprint"]
    replay = dict(result)
    claimed = replay.pop("reference_fingerprint")
    assert canonical_sha256(replay) == claimed


def test_reference_file_matches_live_structural_semantics(result: dict) -> None:
    frozen = json.loads(
        (ROOT / "data" / "situation_profile_resolution" / "real_situation_profile_mission.json").read_text(
            encoding="utf-8"
        )
    )
    assert frozen["structural_fingerprint"] == result["structural_fingerprint"]
    assert [item["selected_profile_id"] for item in frozen["profile_resolution_decisions"]] == [
        item["selected_profile_id"] for item in result["profile_resolution_decisions"]
    ]
    assert [item["selected_capability"] for item in frozen["cycles"]] == [
        item["selected_capability"] for item in result["cycles"]
    ]


def test_resolved_receipt_rejects_selection_that_is_not_the_sole_match() -> None:
    runtime = SituationProfileResolvedPhysicalResidencyRuntime(ROOT)
    try:
        decision = runtime.resolver.require_unique(runtime.plan.cycles[0].situation_snapshot)
        body = decision.model_dump(mode="json", by_alias=True)
        body.pop("fingerprint")
        body["selected_profile_id"] = "mission.gpu_lost"
        body["selected_profile_sha256"] = runtime.engine.policy.profile_map["mission.gpu_lost"]
        body["fingerprint"] = canonical_sha256({k: v for k, v in body.items() if k != "fingerprint"})
        with pytest.raises(ValidationError, match="sole matched profile"):
            SituationProfileResolutionDecision.model_validate(body)
    finally:
        runtime.engine.registry.manager.shutdown_all()


def test_resolution_receipt_rejects_duplicate_matches_even_with_recomputed_fingerprint() -> None:
    runtime = SituationProfileResolvedPhysicalResidencyRuntime(ROOT)
    try:
        decision = runtime.resolver.require_unique(runtime.plan.cycles[0].situation_snapshot)
        match = decision.matched_profiles[0].model_dump(mode="json")
        body = decision.model_dump(mode="json", by_alias=True)
        body.pop("fingerprint")
        body["matched_profiles"] = [match, match]
        body["status"] = "ambiguous"
        body["selected_profile_id"] = None
        body["selected_profile_sha256"] = None
        body["fingerprint"] = canonical_sha256({k: v for k, v in body.items() if k != "fingerprint"})
        with pytest.raises(ValidationError, match="duplicate profile matches"):
            SituationProfileResolutionDecision.model_validate(body)
    finally:
        runtime.engine.registry.manager.shutdown_all()


def test_resolution_receipt_requires_canonical_match_order() -> None:
    runtime = SituationProfileResolvedPhysicalResidencyRuntime(ROOT)
    try:
        nominal = runtime.engine.profiles["mission.nominal_gpu"]
        clone = nominal.model_copy(update={"id": "mission.nominal_gpu.clone"})
        clone_sha = canonical_sha256(clone.model_dump(mode="json"))
        matches = [
            ResolvedProfileIdentity(profile_id=clone.id, profile_sha256=clone_sha),
            ResolvedProfileIdentity(
                profile_id="mission.nominal_gpu",
                profile_sha256=runtime.engine.policy.profile_map["mission.nominal_gpu"],
            ),
        ]
        snapshot = runtime.plan.cycles[0].situation_snapshot
        body = {
            "schema": "gestaltwandler.gw026_profile_resolution_decision.v1",
            "authority": "authorized_profile_resolution_only",
            "policy_fingerprint": runtime.policy.fingerprint,
            "parent_gw025_policy_fingerprint": runtime.engine.policy.fingerprint,
            "authority_context_fingerprint": runtime.resolution_authority_context.fingerprint,
            "snapshot": snapshot.model_dump(mode="json"),
            "snapshot_fingerprint": snapshot.fingerprint,
            "matched_profiles": [item.model_dump(mode="json") for item in matches],
            "status": "ambiguous",
            "selected_profile_id": None,
            "selected_profile_sha256": None,
        }
        body["fingerprint"] = canonical_sha256(body)
        with pytest.raises(ValidationError, match="canonical ordering"):
            SituationProfileResolutionDecision.model_validate(body)
    finally:
        runtime.engine.registry.manager.shutdown_all()


def test_imported_resolution_receipt_replays_against_authoritative_resolver() -> None:
    runtime = SituationProfileResolvedPhysicalResidencyRuntime(ROOT)
    try:
        decision = runtime.resolver.require_unique(runtime.plan.cycles[0].situation_snapshot)
        restored = SituationProfileResolutionDecision.model_validate(
            decision.model_dump(mode="json", by_alias=True)
        )
        assert restored.validate_against(runtime.resolver).fingerprint == decision.fingerprint
        runtime.resolver.policy = runtime.policy.model_copy(
            update={"parent_gw025_policy_fingerprint": "0" * 64}
        )
        with pytest.raises(RuntimeError, match="frozen GW-025 parent policy mismatch"):
            restored.validate_against(runtime.resolver)
    finally:
        runtime.engine.registry.manager.shutdown_all()


def test_resolver_authority_context_is_not_decorative() -> None:
    runtime = SituationProfileResolvedPhysicalResidencyRuntime(ROOT)
    try:
        bad_context = runtime.resolution_authority_context.model_copy(
            update={"goal_sha256": "0" * 64}
        )
        with pytest.raises(RuntimeError, match="Goal authority context mismatch"):
            SituationProfileResolver(
                policy=runtime.policy,
                parent_policy=runtime.engine.policy,
                profiles=runtime.engine.profiles,
                authority_context=bad_context,
            )
    finally:
        runtime.engine.registry.manager.shutdown_all()


def test_resolution_decision_explicitly_binds_authority_context() -> None:
    runtime = SituationProfileResolvedPhysicalResidencyRuntime(ROOT)
    try:
        decision = runtime.resolver.require_unique(runtime.plan.cycles[0].situation_snapshot)
        assert decision.authority_context_fingerprint == runtime.resolution_authority_context.fingerprint
        assert decision.validate_against(runtime.resolver).fingerprint == decision.fingerprint
    finally:
        runtime.engine.registry.manager.shutdown_all()
