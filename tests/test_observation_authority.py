from __future__ import annotations

import json
from pathlib import Path
import tomllib

import pytest
from pydantic import ValidationError

from gestaltwandler import __version__
from gestaltwandler.experience import canonical_sha256
from gestaltwandler.observation_authority import (
    ObservationAuthorizedPhysicalResidencyRuntime,
    ObservationClaim,
    ObserverInput,
    SituationObservationError,
    SituationObservationPolicy,
    TrustedSituationSnapshotReceipt,
    structural_projection,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def result() -> dict:
    runtime = ObservationAuthorizedPhysicalResidencyRuntime(ROOT)
    return runtime.run(observe_processes=False)


def test_release_version_and_package_metadata_are_gw027() -> None:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["version"] == __version__
    assert data["project"]["name"].startswith("gestaltwandler-gw")


def test_policy_is_bound_to_exact_frozen_gw026_authority() -> None:
    runtime = ObservationAuthorizedPhysicalResidencyRuntime(ROOT)
    try:
        assert runtime.policy.parent_gw026_policy_fingerprint == runtime.parent.policy.fingerprint
        assert (
            runtime.policy.parent_resolution_authority_context_fingerprint
            == runtime.parent.resolution_authority_context.fingerprint
        )
        assert runtime.policy.parent_gw026_mission_plan_fingerprint == runtime.parent.plan.fingerprint
        assert runtime.policy.observation_plan_fingerprint == runtime.observation_plan.fingerprint
        assert runtime.policy.authority_context_fingerprint == runtime.context.fingerprint
    finally:
        runtime.parent.engine.registry.manager.shutdown_all()


def test_observation_plan_contains_no_profile_or_snapshot_selection() -> None:
    text = (ROOT / "config" / "situation_observation" / "reference_observations.yaml").read_text(
        encoding="utf-8"
    )
    assert "profile_id" not in text
    assert "situation_snapshot" not in text
    assert "observer_id" in text


def test_field_authority_is_complete_unique_and_current_cycle_only() -> None:
    policy = SituationObservationPolicy.from_yaml(ROOT / "config" / "situation_observation" / "policy.yaml")
    owners: dict[str, str] = {}
    for observer in policy.observers:
        for field in observer.fields:
            assert field.field_name not in owners
            owners[field.field_name] = observer.observer_id
            assert field.max_age_cycles == 0
    assert tuple(sorted(owners)) == tuple(policy.required_fields)


def test_each_trusted_snapshot_has_field_level_provenance(result: dict) -> None:
    receipts = result["trusted_snapshot_receipts"]
    assert len(receipts) == 10
    for receipt in receipts:
        fields = receipt["field_provenance"]
        assert len(fields) == 8
        assert [item["field_name"] for item in fields] == sorted(item["field_name"] for item in fields)
        assert all(item["age_cycles"] == 0 for item in fields)
        assert all(item["observed_cycle"] == receipt["target_cycle"] for item in fields)
        assert all(item["target_cycle"] == receipt["target_cycle"] for item in fields)


def test_observed_snapshots_reconstruct_exact_frozen_gw026_world(result: dict) -> None:
    parent_cycles = result["gw026_runtime"]["cycles"]
    receipts = result["trusted_snapshot_receipts"]
    assert [item["snapshot"] for item in receipts] == [item["situation_snapshot"] for item in parent_cycles]
    assert [item["snapshot_fingerprint"] for item in receipts] == [
        item["situation_snapshot_fingerprint"] for item in parent_cycles
    ]


def test_authority_revalidates_before_every_gw026_use(result: dict) -> None:
    events = result["observation_boundary_events"]
    assert len(events) == 28
    assert sum(item["boundary"] == "resolution" for item in events) == 10
    assert sum(item["boundary"] == "planning" for item in events) == 8
    assert sum(item["boundary"] == "reclamation" for item in events) == 10
    assert all(item["authority_revalidation_performed"] for item in events)


def test_profile_sequence_is_derived_only_after_observation_authority(result: dict) -> None:
    assert [item["selected_profile_id"] for item in result["gw026_runtime"]["profile_resolution_decisions"]] == [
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


def test_hard_feasibility_and_selection_remain_gw025_gw026_semantics(result: dict) -> None:
    cycles = result["gw026_runtime"]["cycles"]
    assert cycles[0]["hard_feasible_candidates"] == [
        "mission.analysis.balanced_cpu",
        "mission.analysis.low_power.full",
        "mission.analysis.rich_gpu",
    ]
    assert cycles[1]["hard_feasible_candidates"] == [
        "mission.analysis.balanced_cpu",
        "mission.analysis.low_power.full",
    ]
    assert cycles[2]["hard_feasible_candidates"] == ["mission.analysis.low_power.full"]
    assert [item["selected_capability"] for item in cycles] == [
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


def test_physical_eviction_reload_and_state_continuity_are_preserved(result: dict) -> None:
    parent = result["gw026_runtime"]
    assert [(item["cycle"], item["physical_evictions"]) for item in parent["cycles"] if item["physical_evictions"]] == [
        (4, ["mission.analysis.rich_gpu"]),
        (5, ["mission.analysis.balanced_cpu"]),
    ]
    reloads = {item["capability_id"]: item for item in parent["reload_receipts"]}
    assert set(reloads) == {"mission.analysis.rich_gpu", "mission.analysis.balanced_cpu"}
    assert all(item["old_worker"]["generation"] == 1 for item in reloads.values())
    assert all(item["new_worker"]["generation"] == 2 for item in reloads.values())
    state = parent["final_canonical_state"]["state_payload"]
    assert state["cycles_completed"] == 8
    assert state["bytes_processed"] == 1_064_000


def test_main_process_boundary_remains_metadata_only(result: dict) -> None:
    main = result["gw026_runtime"]["main_process"]
    assert main["target_module_loaded_before"] is False
    assert main["target_module_loaded_after"] is False
    assert main["underlying_compact_materialized_ids"] == []


def test_unauthorized_observer_cannot_issue_claim() -> None:
    runtime = ObservationAuthorizedPhysicalResidencyRuntime(ROOT)
    try:
        runtime.authority.advance_cycle(1)
        fake = ObserverInput(observer_id="gw027.unauthorized", values={"network_available": True})
        with pytest.raises(SituationObservationError, match="not authorized"):
            runtime.authority._issue_claim(1, fake)
    finally:
        runtime.parent.engine.registry.manager.shutdown_all()


def test_authorized_observer_cannot_change_bound_source_input() -> None:
    runtime = ObservationAuthorizedPhysicalResidencyRuntime(ROOT)
    try:
        runtime.authority.advance_cycle(1)
        original = runtime.observation_plan.cycles[0].observations[0]
        changed = ObserverInput(
            observer_id=original.observer_id,
            values={"network_available": False, "offline_required": False},
        )
        with pytest.raises(SituationObservationError, match="bound source input"):
            runtime.authority._issue_claim(1, changed)
    finally:
        runtime.parent.engine.registry.manager.shutdown_all()


def test_stale_claim_is_rejected_by_cycle_freshness() -> None:
    runtime = ObservationAuthorizedPhysicalResidencyRuntime(ROOT)
    try:
        runtime.authority.advance_cycle(1)
        claims = runtime.authority.issue_cycle_claims(1)
        runtime.authority.advance_cycle(2)
        with pytest.raises(SituationObservationError, match="stale observation"):
            runtime.authority.assemble_snapshot(target_cycle=2, claims=claims)
    finally:
        runtime.parent.engine.registry.manager.shutdown_all()


def test_authority_clock_cannot_jump_or_move_backwards() -> None:
    runtime = ObservationAuthorizedPhysicalResidencyRuntime(ROOT)
    try:
        with pytest.raises(SituationObservationError, match="monotonically by one"):
            runtime.authority.advance_cycle(2)
        runtime.authority.advance_cycle(1)
        with pytest.raises(SituationObservationError, match="monotonically by one"):
            runtime.authority.advance_cycle(1)
    finally:
        runtime.parent.engine.registry.manager.shutdown_all()


def test_post_issuance_claim_mutation_fails_even_with_recomputed_hash() -> None:
    runtime = ObservationAuthorizedPhysicalResidencyRuntime(ROOT)
    try:
        runtime.authority.advance_cycle(1)
        claim = runtime.authority.issue_cycle_claims(1)[0]
        body = claim.model_dump(mode="json", by_alias=True)
        body.pop("fingerprint")
        body["values"]["network_available"] = False
        body["fingerprint"] = canonical_sha256(body)
        tampered = ObservationClaim.model_validate(body)
        with pytest.raises(SituationObservationError, match="exact issued observation receipt"):
            runtime.authority.revalidate_claim(tampered, target_cycle=1)
    finally:
        runtime.parent.engine.registry.manager.shutdown_all()


def test_snapshot_payload_mutation_fails_even_with_recomputed_outer_hash() -> None:
    runtime = ObservationAuthorizedPhysicalResidencyRuntime(ROOT)
    try:
        runtime.authority.advance_cycle(1)
        receipt = runtime.authority.assemble_snapshot(
            target_cycle=1, claims=runtime.authority.issue_cycle_claims(1)
        )
        body = receipt.model_dump(mode="json", by_alias=True)
        body.pop("fingerprint")
        body["snapshot"]["network_available"] = False
        body["snapshot_fingerprint"] = canonical_sha256(body["snapshot"])
        body["fingerprint"] = canonical_sha256(body)
        tampered = TrustedSituationSnapshotReceipt.model_validate(body)
        with pytest.raises(SituationObservationError, match="does not replay"):
            runtime.authority.revalidate_snapshot_receipt(tampered)
    finally:
        runtime.parent.engine.registry.manager.shutdown_all()


def test_missing_claim_cannot_assemble_complete_snapshot() -> None:
    runtime = ObservationAuthorizedPhysicalResidencyRuntime(ROOT)
    try:
        runtime.authority.advance_cycle(1)
        claims = runtime.authority.issue_cycle_claims(1)
        with pytest.raises(SituationObservationError, match="incomplete snapshot fields"):
            runtime.authority.assemble_snapshot(target_cycle=1, claims=claims[:-1])
    finally:
        runtime.parent.engine.registry.manager.shutdown_all()


def test_guard_blocks_untrusted_receipt_before_gw026_handoff() -> None:
    runtime = ObservationAuthorizedPhysicalResidencyRuntime(ROOT)
    try:
        snapshot = runtime._snapshot_provider(1)
        receipt = runtime._receipts[1]
        body = receipt.model_dump(mode="json", by_alias=True)
        body.pop("fingerprint")
        body["snapshot"]["network_available"] = False
        body["snapshot_fingerprint"] = canonical_sha256(body["snapshot"])
        body["fingerprint"] = canonical_sha256(body)
        runtime._receipts[1] = TrustedSituationSnapshotReceipt.model_validate(body)
        with pytest.raises(SituationObservationError, match="does not replay"):
            runtime._observation_guard(1, snapshot, "resolution")
    finally:
        runtime.parent.engine.registry.manager.shutdown_all()


def test_policy_or_plan_drift_is_revalidated_before_use() -> None:
    runtime = ObservationAuthorizedPhysicalResidencyRuntime(ROOT)
    try:
        runtime.policy = runtime.policy.model_copy(update={"observation_plan_fingerprint": "0" * 64})
        runtime.authority.policy = runtime.policy
        with pytest.raises(RuntimeError, match="observation plan identity mismatch"):
            runtime._validate_bindings()
    finally:
        runtime.parent.engine.registry.manager.shutdown_all()


def test_receipts_remain_replayable_against_same_authority_after_mission(result: dict) -> None:
    runtime = ObservationAuthorizedPhysicalResidencyRuntime(ROOT)
    try:
        # Re-issue the same bound observation history into this authority session.
        for cycle in range(1, 11):
            runtime.authority.advance_cycle(cycle)
            runtime.authority.issue_cycle_claims(cycle)
        for raw in result["trusted_snapshot_receipts"]:
            receipt = TrustedSituationSnapshotReceipt.model_validate(raw)
            assert runtime.authority.revalidate_snapshot_receipt(receipt).fingerprint == raw["fingerprint"]
    finally:
        runtime.parent.engine.registry.manager.shutdown_all()


def test_boundaries_are_explicitly_non_attesting(result: dict) -> None:
    b = result["boundaries"]
    assert b["observation_authority"] == "authorized_observation_provenance_freshness_only"
    assert b["freshness_semantics"] == "mission_cycle_max_age_v1"
    assert b["authority_clock"] == "mission_cycle_boundary_monotonic_v1"
    assert b["wall_clock_freshness_claimed"] is False
    assert b["cryptographic_source_authentication_claimed"] is False
    assert b["hardware_attestation_claimed"] is False
    assert b["observation_authority_may_select_profile"] is False
    assert b["observation_authority_may_change_hard_feasibility_directly"] is False
    assert b["memory_reclaimed_bytes"] is None
    assert b["physical_memory_reclamation_verified"] is False


def test_structural_and_reference_fingerprints_replay(result: dict) -> None:
    assert canonical_sha256(structural_projection(result)) == result["structural_fingerprint"]
    replay = dict(result)
    claimed = replay.pop("reference_fingerprint")
    assert canonical_sha256(replay) == claimed


def test_reference_file_matches_live_structural_semantics(result: dict) -> None:
    path = ROOT / "data" / "situation_observation" / "real_observation_authority_mission.json"
    if not path.exists():
        pytest.skip("reference artifact is generated after implementation tests")
    frozen = json.loads(path.read_text(encoding="utf-8"))
    assert frozen["structural_fingerprint"] == result["structural_fingerprint"]
    assert [item["fingerprint"] for item in frozen["trusted_snapshot_receipts"]] == [
        item["fingerprint"] for item in result["trusted_snapshot_receipts"]
    ]
    assert [item["selected_profile_id"] for item in frozen["gw026_runtime"]["profile_resolution_decisions"]] == [
        item["selected_profile_id"] for item in result["gw026_runtime"]["profile_resolution_decisions"]
    ]


# ---------------------------------------------------------------------------
# Chef-Planer v0.27.1 freeze tests
# ---------------------------------------------------------------------------

def test_preuse_revalidation_rejects_same_payload_receipt_from_wrong_cycle() -> None:
    runtime = ObservationAuthorizedPhysicalResidencyRuntime(ROOT)
    try:
        runtime.authority.advance_cycle(1)
        runtime.authority.issue_cycle_claims(1)
        runtime.authority.advance_cycle(2)
        runtime.authority.issue_cycle_claims(2)
        runtime.authority.advance_cycle(3)
        runtime.authority.issue_cycle_claims(3)
        runtime.authority.advance_cycle(4)
        runtime.authority.issue_cycle_claims(4)
        runtime.authority.advance_cycle(5)
        runtime.authority.issue_cycle_claims(5)
        runtime.authority.advance_cycle(6)
        claims6 = runtime.authority.issue_cycle_claims(6)
        receipt6 = runtime.authority.assemble_snapshot(target_cycle=6, claims=claims6)
        runtime.authority.advance_cycle(7)
        claims7 = runtime.authority.issue_cycle_claims(7)
        receipt7 = runtime.authority.assemble_snapshot(target_cycle=7, claims=claims7)
        assert receipt6.snapshot == receipt7.snapshot  # deliberately identical low-energy world
        with pytest.raises(SituationObservationError, match="target cycle does not match"):
            runtime.authority.revalidate_snapshot_receipt(
                receipt6, expected_target_cycle=7
            )
    finally:
        runtime.parent.engine.registry.manager.shutdown_all()


def test_observation_guard_rejects_receipt_replay_from_previous_identical_cycle() -> None:
    runtime = ObservationAuthorizedPhysicalResidencyRuntime(ROOT)
    try:
        # Build the real authority history through cycle 7.
        for cycle in range(1, 8):
            runtime.authority.advance_cycle(cycle)
            claims = runtime.authority.issue_cycle_claims(cycle)
            runtime._receipts[cycle] = runtime.authority.assemble_snapshot(
                target_cycle=cycle, claims=claims
            )
        assert runtime._receipts[6].snapshot == runtime._receipts[7].snapshot
        runtime._receipts[7] = runtime._receipts[6]
        with pytest.raises(SituationObservationError, match="target cycle does not match"):
            runtime._observation_guard(7, runtime._receipts[6].snapshot, "resolution")
    finally:
        runtime.parent.engine.registry.manager.shutdown_all()


def test_historical_receipt_replay_remains_explicitly_available_without_use_cycle() -> None:
    runtime = ObservationAuthorizedPhysicalResidencyRuntime(ROOT)
    try:
        receipts = []
        for cycle in range(1, 11):
            runtime.authority.advance_cycle(cycle)
            claims = runtime.authority.issue_cycle_claims(cycle)
            receipts.append(runtime.authority.assemble_snapshot(target_cycle=cycle, claims=claims))
        # Historical audit/replay is allowed when the caller does not claim current-cycle use authority.
        old = receipts[5]
        assert old.target_cycle == 6
        assert runtime.authority.revalidate_snapshot_receipt(old).fingerprint == old.fingerprint
        with pytest.raises(SituationObservationError, match="target cycle does not match"):
            old.validate_against(runtime.authority, expected_target_cycle=7)
    finally:
        runtime.parent.engine.registry.manager.shutdown_all()
