from __future__ import annotations

import base64
import json
from pathlib import Path
import tomllib

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import ValidationError

from gestaltwandler import __version__
from gestaltwandler.experience import canonical_sha256
from gestaltwandler.observation_authority import ObserverInput
from gestaltwandler.source_attestation import (
    SourceAdapterAttestation,
    SourceAdapterInput,
    SourceAttestedObservationRuntime,
    ReferenceSignerStore,
    SourceAuthenticityAuthority,
    SourceAuthenticityError,
    SourceAuthenticityPolicy,
    ValidatedSourceAdapterReceipt,
    _canonical_bytes,
    structural_projection,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def result() -> dict:
    runtime = SourceAttestedObservationRuntime(ROOT)
    try:
        return runtime.run(observe_processes=False)
    finally:
        runtime.parent.parent.engine.registry.manager.shutdown_all()


def test_release_version_and_package_metadata_are_gw028() -> None:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["version"] == __version__
    assert data["project"]["name"] == "gestaltwandler-gw030"
    assert any(item.startswith("cryptography") for item in data["project"]["dependencies"])


def test_policy_binds_exact_frozen_gw027_authority() -> None:
    runtime = SourceAttestedObservationRuntime(ROOT)
    try:
        assert runtime.policy.parent_gw027_policy_fingerprint == runtime.parent.policy.fingerprint
        assert (
            runtime.policy.parent_gw027_authority_context_fingerprint
            == runtime.parent.context.fingerprint
        )
        assert (
            runtime.policy.parent_gw027_observation_plan_fingerprint
            == runtime.parent.observation_plan.fingerprint
        )
        assert runtime.policy.source_plan_fingerprint == runtime.source_plan.fingerprint
        assert runtime.policy.authority_context_fingerprint == runtime.context.fingerprint
    finally:
        runtime.parent.parent.engine.registry.manager.shutdown_all()


def test_every_gw027_observer_has_exactly_one_source_adapter() -> None:
    runtime = SourceAttestedObservationRuntime(ROOT)
    try:
        assert set(runtime.policy.observer_adapter_map) == set(runtime.parent.policy.observer_map)
        for observer_id, adapter in runtime.policy.observer_adapter_map.items():
            observer = runtime.parent.policy.observer_map[observer_id]
            assert adapter.observer_version == observer.observer_version
            assert adapter.fields == tuple(item.field_name for item in observer.fields)
    finally:
        runtime.parent.parent.engine.registry.manager.shutdown_all()


def test_reference_sources_are_semantically_named_controllers_not_raw_hardware() -> None:
    policy = SourceAuthenticityPolicy.from_yaml(ROOT / "config" / "source_attestation" / "policy.yaml")
    assert {item.source_class for item in policy.adapters} == {
        "mission_connectivity_policy_controller_reference_v1",
        "mission_platform_availability_controller_reference_v1",
        "mission_resource_budget_controller_reference_v1",
    }
    assert all(item.underlying_os_hardware_source_attested is False for item in policy.adapters)


def test_policy_claims_adapter_crypto_but_not_hardware_attestation_or_prod_key_protection() -> None:
    policy = SourceAuthenticityPolicy.from_yaml(ROOT / "config" / "source_attestation" / "policy.yaml")
    assert policy.cryptographic_adapter_authentication_claimed is True
    assert policy.underlying_os_hardware_source_authentication_claimed is False
    assert policy.hardware_attestation_claimed is False
    assert policy.production_key_protection_claimed is False
    assert policy.reference_private_keys_are_test_fixtures is True
    assert policy.wall_clock_freshness_claimed is False


def test_reference_run_has_30_signed_source_receipts_and_84_preuse_revalidations(result: dict) -> None:
    assert len(result["source_receipts"]) == 10
    assert sum(len(item["receipts"]) for item in result["source_receipts"]) == 30
    assert len(result["source_boundary_events"]) == 28
    assert sum(len(item["adapters"]) for item in result["source_boundary_events"]) == 84
    assert all(item["attestation_revalidation_performed"] for item in result["source_boundary_events"])
    assert all(item["parent_gw027_revalidation_performed"] for item in result["source_boundary_events"])


def test_all_reference_attestations_are_ed25519_and_bound_to_exact_paths(result: dict) -> None:
    contracts = {item["adapter_id"]: item for item in result["source_adapter_contracts"]}
    for cycle in result["source_receipts"]:
        for receipt in cycle["receipts"]:
            contract = contracts[receipt["adapter_id"]]
            assert receipt["attestation"]["signature_algorithm"] == "ed25519_v1"
            assert receipt["attestation"]["attestation_kind"] == "ed25519_adapter_statement_v1"
            assert receipt["source_class"] == contract["source_class"]
            assert receipt["measurement_path_id"] == contract["measurement_path_id"]
            assert receipt["public_key_sha256"] == contract["public_key_sha256"]
            assert receipt["attestation"]["challenge_nonce"]


def test_attested_sources_feed_exact_frozen_gw027_observer_inputs(result: dict) -> None:
    by_cycle = {item["cycle"]: item for item in result["source_receipts"]}
    parent_receipts = result["gw027_runtime"]["trusted_snapshot_receipts"]
    for parent in parent_receipts:
        source = by_cycle[parent["target_cycle"]]
        source_by_observer = {item["observer_id"]: item for item in source["receipts"]}
        for claim in parent["claims"]:
            assert (
                claim["source_input_fingerprint"]
                == source_by_observer[claim["observer_id"]]["observer_input_fingerprint"]
            )


def test_profile_and_capability_sequences_remain_frozen_downstream_semantics(result: dict) -> None:
    parent = result["gw027_runtime"]["gw026_runtime"]
    assert [item["selected_profile_id"] for item in parent["profile_resolution_decisions"]] == [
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
    assert [item["selected_capability"] for item in parent["cycles"]] == [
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


def test_physical_eviction_and_final_state_are_preserved(result: dict) -> None:
    parent = result["gw027_runtime"]["gw026_runtime"]
    assert [(item["cycle"], item["physical_evictions"]) for item in parent["cycles"] if item["physical_evictions"]] == [
        (4, ["mission.analysis.rich_gpu"]),
        (5, ["mission.analysis.balanced_cpu"]),
    ]
    state = parent["final_canonical_state"]["state_payload"]
    assert state["cycles_completed"] == 8
    assert state["bytes_processed"] == 1_064_000


def test_main_process_boundary_is_unchanged(result: dict) -> None:
    main = result["gw027_runtime"]["gw026_runtime"]["main_process"]
    assert main["target_module_loaded_before"] is False
    assert main["target_module_loaded_after"] is False
    assert main["underlying_compact_materialized_ids"] == []


def test_unauthorized_source_adapter_cannot_issue() -> None:
    runtime = SourceAttestedObservationRuntime(ROOT)
    try:
        runtime.authority.advance_cycle(1)
        fake = SourceAdapterInput(adapter_id="gw028.unauthorized", values={"network_available": True})
        with pytest.raises(SourceAuthenticityError, match="not authorized"):
            runtime.authority._issue_attestation(1, fake)
    finally:
        runtime.parent.parent.engine.registry.manager.shutdown_all()


def test_authorized_adapter_cannot_change_bound_source_values() -> None:
    runtime = SourceAttestedObservationRuntime(ROOT)
    try:
        runtime.authority.advance_cycle(1)
        original = runtime.source_plan.cycles[0].sources[0]
        changed = SourceAdapterInput(
            adapter_id=original.adapter_id,
            values={"network_available": False, "offline_required": False},
        )
        with pytest.raises(SourceAuthenticityError, match="bound to current authority"):
            runtime.authority._issue_attestation(1, changed)
    finally:
        runtime.parent.parent.engine.registry.manager.shutdown_all()


def test_attestation_value_mutation_with_recomputed_outer_hash_is_fail_closed() -> None:
    runtime = SourceAttestedObservationRuntime(ROOT)
    try:
        runtime.authority.advance_cycle(1)
        att = runtime.authority.issue_cycle_attestations(1)[0]
        body = att.model_dump(mode="json", by_alias=True)
        body["values"]["network_available"] = False
        body["fingerprint"] = canonical_sha256({k: v for k, v in body.items() if k != "fingerprint"})
        forged = SourceAdapterAttestation.model_validate(body)
        with pytest.raises(SourceAuthenticityError, match="not an exact authority-issued statement|values drift"):
            runtime.authority.validate_attestation(forged, expected_target_cycle=1)
    finally:
        runtime.parent.parent.engine.registry.manager.shutdown_all()


def test_signature_from_wrong_adapter_key_cannot_authenticate_claim() -> None:
    runtime = SourceAttestedObservationRuntime(ROOT)
    try:
        runtime.authority.advance_cycle(1)
        att = runtime.authority.issue_cycle_attestations(1)[0]
        body = att.model_dump(mode="json", by_alias=True)
        signing_body = dict(body)
        signing_body.pop("signature_b64")
        signing_body.pop("fingerprint")
        wrong = runtime.signers.signers[1]
        private = Ed25519PrivateKey.from_private_bytes(base64.b64decode(wrong.private_key_b64))
        body["signature_b64"] = base64.b64encode(private.sign(_canonical_bytes(signing_body))).decode("ascii")
        body["fingerprint"] = canonical_sha256({k: v for k, v in body.items() if k != "fingerprint"})
        forged = SourceAdapterAttestation.model_validate(body)
        # Even a syntactically valid Ed25519 statement is not authority-issued for this ledger entry.
        with pytest.raises(SourceAuthenticityError, match="not an exact authority-issued statement|signature invalid"):
            runtime.authority.validate_attestation(forged, expected_target_cycle=1)
    finally:
        runtime.parent.parent.engine.registry.manager.shutdown_all()


def test_challenge_nonce_cannot_be_substituted_even_if_outer_hash_is_recomputed() -> None:
    runtime = SourceAttestedObservationRuntime(ROOT)
    try:
        runtime.authority.advance_cycle(1)
        atts = runtime.authority.issue_cycle_attestations(1)
        body = atts[0].model_dump(mode="json", by_alias=True)
        body["challenge_nonce"] = atts[1].challenge_nonce
        body["fingerprint"] = canonical_sha256({k: v for k, v in body.items() if k != "fingerprint"})
        forged = SourceAdapterAttestation.model_validate(body)
        with pytest.raises(SourceAuthenticityError, match="challenge nonce|not an exact authority-issued statement"):
            runtime.authority.validate_attestation(forged, expected_target_cycle=1)
    finally:
        runtime.parent.parent.engine.registry.manager.shutdown_all()


def test_same_payload_attestation_from_cycle6_cannot_be_current_authority_for_cycle7() -> None:
    runtime = SourceAttestedObservationRuntime(ROOT)
    try:
        for cycle in range(1, 7):
            runtime.authority.advance_cycle(cycle)
            atts = runtime.authority.issue_cycle_attestations(cycle)
            receipts = [runtime.authority.validate_attestation(item, expected_target_cycle=cycle) for item in atts]
        old = receipts[2]  # resource budget; cycle 6 and 7 values are identical in reference plan
        runtime.authority.advance_cycle(7)
        runtime.authority.issue_cycle_attestations(7)
        with pytest.raises(SourceAuthenticityError, match="target cycle|cycle does not match"):
            old.validate_against(runtime.authority, expected_target_cycle=7)
    finally:
        runtime.parent.parent.engine.registry.manager.shutdown_all()


def test_historical_source_receipt_can_still_be_audited_after_later_cycle() -> None:
    runtime = SourceAttestedObservationRuntime(ROOT)
    try:
        runtime.authority.advance_cycle(1)
        att = runtime.authority.issue_cycle_attestations(1)[0]
        receipt = runtime.authority.validate_attestation(att, expected_target_cycle=1)
        runtime.authority.advance_cycle(2)
        runtime.authority.issue_cycle_attestations(2)
        assert receipt.validate_against(runtime.authority).fingerprint == receipt.fingerprint
    finally:
        runtime.parent.parent.engine.registry.manager.shutdown_all()


def test_receipt_semantic_closure_rejects_observer_input_fingerprint_drift() -> None:
    runtime = SourceAttestedObservationRuntime(ROOT)
    try:
        runtime.authority.advance_cycle(1)
        att = runtime.authority.issue_cycle_attestations(1)[0]
        receipt = runtime.authority.validate_attestation(att, expected_target_cycle=1)
        body = receipt.model_dump(mode="json", by_alias=True)
        body["observer_input_fingerprint"] = "0" * 64
        raw = {k: v for k, v in body.items() if k != "fingerprint"}
        body["fingerprint"] = canonical_sha256(raw)
        with pytest.raises(ValidationError, match="observer-input fingerprint"):
            ValidatedSourceAdapterReceipt.model_validate(body)
    finally:
        runtime.parent.parent.engine.registry.manager.shutdown_all()


def test_source_plan_drift_is_rejected_before_runtime_use(tmp_path: Path) -> None:
    text = (ROOT / "config" / "source_attestation" / "reference_sources.yaml").read_text(encoding="utf-8")
    drift = text.replace("energy_available_j: 50.0", "energy_available_j: 49.0", 1)
    path = tmp_path / "reference_sources.yaml"
    path.write_text(drift, encoding="utf-8")
    from gestaltwandler.source_attestation import SourceAttestationMissionPlan, SourceAuthenticityAuthority

    runtime = SourceAttestedObservationRuntime(ROOT)
    try:
        plan = SourceAttestationMissionPlan.from_yaml(path)
        with pytest.raises(RuntimeError, match="source plan identity mismatch|context source plan mismatch"):
            SourceAuthenticityAuthority(
                policy=runtime.policy,
                context=runtime.context,
                plan=plan,
                signers=runtime.signers,
                trust_anchors=runtime.trust_anchors,
                parent=runtime.parent,
            )
    finally:
        runtime.parent.parent.engine.registry.manager.shutdown_all()


def test_structural_and_reference_fingerprints_replay(result: dict) -> None:
    assert canonical_sha256(structural_projection(result)) == result["structural_fingerprint"]
    replay = dict(result)
    claimed = replay.pop("reference_fingerprint")
    assert canonical_sha256(replay) == claimed


def test_structural_projection_excludes_random_nonce_and_signature_but_keeps_source_identity(result: dict) -> None:
    structure = structural_projection(result)
    text = json.dumps(structure, sort_keys=True)
    assert "challenge_nonce" not in text
    assert "signature_b64" not in text
    assert "public_key_sha256" in text
    assert "measurement_path_id" in text
    assert structure["source_preuse_attestation_revalidations"] == 84


def test_reference_file_matches_live_structural_semantics(result: dict) -> None:
    path = ROOT / "data" / "source_attestation" / "real_source_attestation_mission.json"
    if not path.exists():
        pytest.skip("reference artifact is generated after implementation tests")
    frozen = json.loads(path.read_text(encoding="utf-8"))
    assert frozen["structural_fingerprint"] == result["structural_fingerprint"]
    assert [item["adapter_id"] for item in frozen["source_adapter_contracts"]] == [
        item["adapter_id"] for item in result["source_adapter_contracts"]
    ]
    assert [item["selected_profile_id"] for item in frozen["gw027_runtime"]["gw026_runtime"]["profile_resolution_decisions"]] == [
        item["selected_profile_id"] for item in result["gw027_runtime"]["gw026_runtime"]["profile_resolution_decisions"]
    ]


def test_valid_signature_from_fixture_key_still_cannot_bypass_issuance_ledger() -> None:
    runtime = SourceAttestedObservationRuntime(ROOT)
    try:
        runtime.authority.advance_cycle(1)
        att = runtime.authority.issue_cycle_attestations(1)[0]
        body = att.model_dump(mode="json", by_alias=True)
        body["values"]["network_available"] = False
        signing_body = dict(body)
        signing_body.pop("signature_b64")
        signing_body.pop("fingerprint")
        signer = runtime.signers.signer_map[att.adapter_id]
        private = Ed25519PrivateKey.from_private_bytes(base64.b64decode(signer.private_key_b64))
        body["signature_b64"] = base64.b64encode(private.sign(_canonical_bytes(signing_body))).decode("ascii")
        body["fingerprint"] = canonical_sha256({k: v for k, v in body.items() if k != "fingerprint"})
        forged = SourceAdapterAttestation.model_validate(body)
        with pytest.raises(SourceAuthenticityError, match="not an exact authority-issued statement|values drift"):
            runtime.authority.validate_attestation(forged, expected_target_cycle=1)
    finally:
        runtime.parent.parent.engine.registry.manager.shutdown_all()


def test_trust_anchor_registry_is_independently_bound_by_policy_and_context() -> None:
    runtime = SourceAttestedObservationRuntime(ROOT)
    try:
        assert runtime.policy.trust_anchor_registry_fingerprint == runtime.trust_anchors.fingerprint
        assert runtime.context.trust_anchor_registry_fingerprint == runtime.trust_anchors.fingerprint
        assert set(runtime.trust_anchors.adapter_anchor_map) == set(runtime.policy.adapter_map)
    finally:
        runtime.parent.parent.engine.registry.manager.shutdown_all()


def test_policy_and_test_signer_key_substitution_cannot_replace_configured_trust_root() -> None:
    runtime = SourceAttestedObservationRuntime(ROOT)
    try:
        policy_body = runtime.policy.model_dump(mode="json", by_alias=True)
        signer_body = runtime.signers.model_dump(mode="json", by_alias=True)
        adapter = policy_body["adapters"][0]
        replacement = Ed25519PrivateKey.generate()
        replacement_private = replacement.private_bytes(
            serialization.Encoding.Raw,
            serialization.PrivateFormat.Raw,
            serialization.NoEncryption(),
        )
        replacement_public = replacement.public_key().public_bytes(
            serialization.Encoding.Raw,
            serialization.PublicFormat.Raw,
        )
        import hashlib
        adapter["public_key_b64"] = base64.b64encode(replacement_public).decode("ascii")
        adapter["public_key_sha256"] = hashlib.sha256(replacement_public).hexdigest()
        for signer in signer_body["signers"]:
            if signer["adapter_id"] == adapter["adapter_id"]:
                signer["private_key_b64"] = base64.b64encode(replacement_private).decode("ascii")
                break
        forged_policy = SourceAuthenticityPolicy.model_validate(policy_body)
        forged_signers = ReferenceSignerStore.model_validate(signer_body)
        with pytest.raises(RuntimeError, match="configured trust root|trust-anchor registry"):
            SourceAuthenticityAuthority(
                policy=forged_policy,
                context=runtime.context,
                plan=runtime.source_plan,
                signers=forged_signers,
                trust_anchors=runtime.trust_anchors,
                parent=runtime.parent,
            )
    finally:
        runtime.parent.parent.engine.registry.manager.shutdown_all()


def test_attestation_and_receipt_explicitly_bind_trust_anchor_registry() -> None:
    runtime = SourceAttestedObservationRuntime(ROOT)
    try:
        runtime.authority.advance_cycle(1)
        att = runtime.authority.issue_cycle_attestations(1)[0]
        receipt = runtime.authority.validate_attestation(att, expected_target_cycle=1)
        assert att.trust_anchor_registry_fingerprint == runtime.trust_anchors.fingerprint
        assert receipt.trust_anchor_registry_fingerprint == runtime.trust_anchors.fingerprint
        assert receipt.validate_against(runtime.authority, expected_target_cycle=1).fingerprint == receipt.fingerprint
    finally:
        runtime.parent.parent.engine.registry.manager.shutdown_all()


def test_nonce_semantics_are_unique_per_issuance_and_receipts_remain_replayable() -> None:
    runtime = SourceAttestedObservationRuntime(ROOT)
    try:
        assert runtime.policy.nonce_semantics == "authority_issued_unique_per_attestation_cycle_nonce_replayable_receipt_v1"
        runtime.authority.advance_cycle(1)
        first = runtime.authority.issue_cycle_attestations(1)
        second = runtime.authority.issue_cycle_attestations(1)
        assert {item.challenge_nonce for item in first}.isdisjoint({item.challenge_nonce for item in second})
        receipt = runtime.authority.validate_attestation(first[0], expected_target_cycle=1)
        assert receipt.validate_against(runtime.authority, expected_target_cycle=1).fingerprint == receipt.fingerprint
        assert receipt.validate_against(runtime.authority).fingerprint == receipt.fingerprint
    finally:
        runtime.parent.parent.engine.registry.manager.shutdown_all()
