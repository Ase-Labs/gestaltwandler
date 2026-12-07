from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import tomllib

import pytest
import yaml
from pydantic import ValidationError

from gestaltwandler import __version__
from gestaltwandler.experience import canonical_sha256
from gestaltwandler.signer_provisioning import (
    ExternalProcessSignerProvider,
    ReferenceFixtureSignerProvider,
    SignerProviderRegistry,
    SignerProviderSessionReceipt,
    SignerProvisioningAuthorityContext,
    SignerProvisioningError,
    SignerProvisioningPolicy,
    SigningOperationReceipt,
    TrustProvisionedSourceRuntime,
    structural_projection,
)
from gestaltwandler.source_attestation import ReferenceSignerStore, SourceTrustAnchorRegistry

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def result() -> dict:
    runtime = TrustProvisionedSourceRuntime(ROOT)
    try:
        return runtime.run(observe_processes=False)
    finally:
        runtime.close()


def test_release_version_and_package_metadata_are_gw029() -> None:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["version"] == __version__
    assert data["project"]["name"] == "gestaltwandler-gw030"
    assert "gestaltwandler-signer-provisioning" in data["project"]["scripts"]


def test_provisioning_policy_binds_exact_frozen_gw028_and_trust_root() -> None:
    runtime = TrustProvisionedSourceRuntime(ROOT)
    try:
        assert runtime.provisioning_policy.parent_gw028_policy_fingerprint == runtime.policy.fingerprint
        assert runtime.provisioning_policy.parent_gw028_authority_context_fingerprint == runtime.context.fingerprint
        assert runtime.provisioning_policy.trust_anchor_registry_fingerprint == runtime.trust_anchors.fingerprint
        assert runtime.provisioning_policy.provider_registry_fingerprint == runtime.provider_registry.fingerprint
        assert runtime.provisioning_policy.authority_context_fingerprint == runtime.provisioning_context.fingerprint
        assert runtime.provisioning_policy.external_process_pid_binding == "session_reported_pid_equals_parent_observed_spawned_pid_v1"
        assert runtime.provisioning_policy.rpc_exchange_semantics == "serialized_nonce_correlated_single_stream_v1"
        assert runtime.provisioning_policy.startup_failure_semantics == "terminate_spawned_signer_fail_closed_v1"
        assert runtime.provisioning_policy.signing_receipt_revalidation == "session_registry_trust_body_signature_bound_v1"
    finally:
        runtime.close()


def test_provider_registry_has_fixture_and_external_provider_but_reference_runtime_uses_external() -> None:
    runtime = TrustProvisionedSourceRuntime(ROOT)
    try:
        assert set(runtime.provider_registry.provider_map) == {
            "gw029.external_process_provider.v1",
            "gw029.reference_fixture_provider.v1",
        }
        assert runtime.signing_provider.provider_id == "gw029.external_process_provider.v1"
        assert runtime.signing_provider.provider_kind == "external_process_provider"
        assert runtime.provisioning_policy.implicit_fallback_to_fixture_provider_allowed is False
    finally:
        runtime.close()


def test_reference_runtime_main_process_does_not_load_reference_signer_store() -> None:
    runtime = TrustProvisionedSourceRuntime(ROOT)
    try:
        assert runtime.signers is None
        assert runtime.authority.signers is None
        assert runtime.signing_provider.private_key_material_loaded_in_main_process is False
        assert runtime.signing_provider.worker_pid != os.getpid()
        assert runtime.signing_provider.worker_pid == runtime.signing_provider.spawned_pid
    finally:
        runtime.close()


def test_main_runtime_construction_does_not_call_reference_signer_store_loader(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args, **kwargs):  # noqa: ANN002, ANN003
        raise AssertionError("main runtime attempted to load private key fixture")

    monkeypatch.setattr(ReferenceSignerStore, "from_yaml", forbidden)
    runtime = TrustProvisionedSourceRuntime(ROOT)
    try:
        assert runtime.authority.signers is None
        assert runtime.signing_provider.worker_pid != os.getpid()
    finally:
        runtime.close()


def test_external_signer_session_is_bound_to_configured_gw028_trust_roots() -> None:
    runtime = TrustProvisionedSourceRuntime(ROOT)
    try:
        session = runtime.signing_provider.session_receipt
        assert session.replay_fingerprint() == session.fingerprint
        assert session.trust_anchor_registry_fingerprint == runtime.trust_anchors.fingerprint
        assert session.provisioning_policy_fingerprint == runtime.provisioning_policy.fingerprint
        assert session.provisioning_authority_context_fingerprint == runtime.provisioning_context.fingerprint
        assert session.worker_pid == runtime.signing_provider.spawned_pid
        expected = {
            adapter_id: runtime.trust_anchors.adapter_anchor_map[adapter_id].public_key_sha256
            for adapter_id in runtime.signing_provider.adapter_ids
        }
        assert session.adapter_public_key_identities == dict(sorted(expected.items()))
    finally:
        runtime.close()


def test_reference_run_has_30_external_signing_operations(result: dict) -> None:
    assert len(result["signing_operation_receipts"]) == 30
    assert result["main_process"]["distinct_signer_process"] is True
    assert result["main_process"]["session_pid_matches_spawned_process"] is True
    assert result["main_process"]["signer_worker_pid"] == result["main_process"]["spawned_signer_pid"]
    assert result["main_process"]["gw028_reference_signer_store_loaded"] is False
    assert result["main_process"]["private_key_material_loaded_by_gw029_main_runtime"] is False
    assert result["main_process"]["implicit_fixture_fallback_allowed"] is False
    pids = {item["worker_pid"] for item in result["signing_operation_receipts"]}
    assert pids == {result["active_provider_session"]["worker_pid"]}
    assert result["active_provider_session"]["worker_pid"] != result["main_process"]["pid"]


def test_every_external_signing_receipt_replays_and_matches_parent_attestation_signature(result: dict) -> None:
    ops = [SigningOperationReceipt.model_validate(item) for item in result["signing_operation_receipts"]]
    attestations = [
        receipt["attestation"]
        for cycle in result["gw028_runtime"]["source_receipts"]
        for receipt in cycle["receipts"]
    ]
    assert len(ops) == len(attestations) == 30
    for op, att in zip(ops, attestations, strict=True):
        assert op.replay_fingerprint() == op.fingerprint
        assert op.adapter_id == att["adapter_id"]
        assert op.trust_anchor_id == att["trust_anchor_id"]
        assert op.public_key_sha256 == att["public_key_sha256"]
        signature = base64.b64decode(att["signature_b64"])
        assert op.signature_sha256 == hashlib.sha256(signature).hexdigest()


def test_external_signer_process_death_is_fail_closed_without_fixture_fallback() -> None:
    runtime = TrustProvisionedSourceRuntime(ROOT)
    try:
        runtime.authority.advance_cycle(1)
        proc = runtime.signing_provider._proc
        assert proc is not None
        proc.kill()
        proc.wait(timeout=5)
        source = runtime.source_plan.cycle_map[1].sources[0]
        with pytest.raises(SignerProvisioningError, match="not active|fallback is forbidden"):
            runtime.authority._issue_attestation(1, source)
        assert runtime.authority.signers is None
    finally:
        runtime.close()


def test_external_signer_sessions_are_distinct_across_runtime_instances() -> None:
    first = TrustProvisionedSourceRuntime(ROOT)
    second = TrustProvisionedSourceRuntime(ROOT)
    try:
        assert first.signing_provider.session_receipt.worker_instance_nonce != second.signing_provider.session_receipt.worker_instance_nonce
        assert first.signing_provider.worker_pid != second.signing_provider.worker_pid
    finally:
        first.close()
        second.close()


def test_reference_fixture_provider_is_explicitly_in_process_and_not_reference_runtime_provider() -> None:
    store = ReferenceSignerStore.from_yaml(ROOT / "config" / "source_attestation" / "reference_signers.yaml")
    provider = ReferenceFixtureSignerProvider(store)
    assert provider.provider_kind == "reference_fixture_provider"
    assert provider.private_key_material_loaded_in_main_process is True
    policy = SignerProvisioningPolicy.from_yaml(ROOT / "config" / "signer_provisioning" / "policy.yaml")
    assert provider.provider_id == policy.development_provider_id
    assert provider.provider_id != policy.main_runtime_provider_id


def test_provider_binding_key_drift_is_fail_closed(tmp_path: Path) -> None:
    data = yaml.safe_load((ROOT / "config" / "signer_provisioning" / "provider_registry.yaml").read_text(encoding="utf-8"))
    data["adapter_bindings"][0]["public_key_sha256"] = "0" * 64
    forged = SignerProviderRegistry.model_validate(data)
    policy = SignerProvisioningPolicy.from_yaml(ROOT / "config" / "signer_provisioning" / "policy.yaml")
    trust = SourceTrustAnchorRegistry.from_yaml(ROOT / "config" / "source_attestation" / "trust_anchors.yaml")
    with pytest.raises(SignerProvisioningError, match="registry drift|identity set|trust root"):
        provider = ExternalProcessSignerProvider(
            project_root=ROOT,
            provider_registry=forged,
            policy=policy,
            trust_anchors=trust,
            key_store_path=ROOT / "config" / "source_attestation" / "reference_signers.yaml",
        )
        provider.close()


def test_provider_registry_and_context_are_canonical_and_replayable() -> None:
    registry = SignerProviderRegistry.from_yaml(ROOT / "config" / "signer_provisioning" / "provider_registry.yaml")
    context = SignerProvisioningAuthorityContext.from_yaml(ROOT / "config" / "signer_provisioning" / "authority_context.yaml")
    assert registry.fingerprint == canonical_sha256(registry.model_dump(mode="json", by_alias=True))
    assert context.fingerprint == canonical_sha256(context.model_dump(mode="json"))
    assert context.provider_registry_fingerprint == registry.fingerprint


def test_provider_registry_rejects_noncanonical_or_duplicate_bindings() -> None:
    data = yaml.safe_load((ROOT / "config" / "signer_provisioning" / "provider_registry.yaml").read_text(encoding="utf-8"))
    data["adapter_bindings"] = list(reversed(data["adapter_bindings"]))
    with pytest.raises(ValidationError, match="canonical"):
        SignerProviderRegistry.model_validate(data)


def test_gw028_verification_and_downstream_mission_semantics_are_unchanged(result: dict) -> None:
    parent = result["gw028_runtime"]
    assert parent["source_trust_anchor_registry_fingerprint"] == result["source_trust_anchor_registry_fingerprint"]
    assert parent["boundaries"]["cryptographic_adapter_authentication_claimed"] is True
    gw026 = parent["gw027_runtime"]["gw026_runtime"]
    assert [item["selected_profile_id"] for item in gw026["profile_resolution_decisions"]] == [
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
    assert gw026["final_canonical_state"]["state_payload"] == {
        "cycles_completed": 8,
        "bytes_processed": 1_064_000,
        "last_mode": "low_power_full",
        "last_quality": 0.86,
    }


def test_physical_eviction_sequence_remains_unchanged(result: dict) -> None:
    cycles = result["gw028_runtime"]["gw027_runtime"]["gw026_runtime"]["cycles"]
    assert [(item["cycle"], item["physical_evictions"]) for item in cycles if item["physical_evictions"]] == [
        (4, ["mission.analysis.rich_gpu"]),
        (5, ["mission.analysis.balanced_cpu"]),
    ]


def test_gw029_does_not_claim_privilege_or_hardware_root_of_trust(result: dict) -> None:
    boundaries = result["boundaries"]
    assert boundaries["external_process_boundary_verified"] is True
    assert boundaries["privilege_separation_claimed"] is False
    assert boundaries["provider_process_is_security_sandbox"] is False
    assert boundaries["production_key_protection_claimed"] is False
    assert boundaries["same_user_can_still_read_fixture_key_file"] is True
    assert boundaries["hardware_attestation_claimed"] is False


def test_structural_and_reference_fingerprints_replay(result: dict) -> None:
    assert canonical_sha256(structural_projection(result)) == result["structural_fingerprint"]
    replay = dict(result)
    claimed = replay.pop("reference_fingerprint")
    assert canonical_sha256(replay) == claimed


def test_structural_projection_excludes_process_nonce_pid_request_nonce_and_signatures(result: dict) -> None:
    structure = structural_projection(result)
    text = json.dumps(structure, sort_keys=True)
    assert "worker_instance_nonce" not in text
    assert "request_nonce" not in text
    assert "signature_b64" not in text
    assert str(result["active_provider_session"]["worker_pid"]) not in text
    assert "external_process_provider" in text
    assert structure["signing_operation_count"] == 30


def test_reference_file_matches_live_structural_semantics(result: dict) -> None:
    path = ROOT / "data" / "signer_provisioning" / "real_external_signer_mission.json"
    if not path.exists():
        pytest.skip("GW-029 reference artifact generated after implementation tests")
    frozen = json.loads(path.read_text(encoding="utf-8"))
    assert frozen["structural_fingerprint"] == result["structural_fingerprint"]
    assert frozen["signer_provider_registry_fingerprint"] == result["signer_provider_registry_fingerprint"]
    assert len(frozen["signing_operation_receipts"]) == 30


def test_external_signer_session_pid_must_match_actual_popen_child() -> None:
    runtime = TrustProvisionedSourceRuntime(ROOT)
    try:
        provider = runtime.signing_provider
        assert provider._proc is not None
        original = provider.session_receipt.model_dump(mode="json", by_alias=True)
        body = dict(original)
        body.pop("fingerprint")
        body["worker_pid"] = provider._proc.pid + 100_000
        forged = SignerProviderSessionReceipt.model_validate(
            {**body, "fingerprint": canonical_sha256(body)}
        )
        provider._session = forged
        with pytest.raises(SignerProvisioningError, match="PID does not match launched signer process"):
            provider._validate_session()
    finally:
        runtime.signing_provider.close(force=True)
        runtime.parent.parent.engine.registry.manager.shutdown_all()


def test_external_signer_rpc_is_serialized_and_correlated_under_concurrency() -> None:
    from concurrent.futures import ThreadPoolExecutor

    runtime = TrustProvisionedSourceRuntime(ROOT)
    try:
        provider = runtime.signing_provider

        def hello(index: int) -> tuple[str, str, int]:
            nonce = f"{index:064x}"
            response = provider._send({"op": "hello", "request_nonce": nonce})
            return nonce, response["request_nonce"], response["worker_pid"]

        with ThreadPoolExecutor(max_workers=8) as pool:
            rows = list(pool.map(hello, range(32)))
        assert all(expected == returned for expected, returned, _pid in rows)
        assert {pid for _expected, _returned, pid in rows} == {provider.worker_pid}
    finally:
        runtime.close()


def test_signing_operation_receipt_semantically_revalidates_against_session_and_attestation() -> None:
    runtime = TrustProvisionedSourceRuntime(ROOT)
    try:
        result = runtime.run(observe_processes=False)
        operation = SigningOperationReceipt.model_validate(result["signing_operation_receipts"][0])
        session = SignerProviderSessionReceipt.model_validate(result["active_provider_session"])
        attestation = result["gw028_runtime"]["source_receipts"][0]["receipts"][0]["attestation"]
        signing_body = dict(attestation)
        signature = base64.b64decode(signing_body.pop("signature_b64"), validate=True)
        signing_body.pop("fingerprint")
        operation.validate_against(
            session=session,
            provider_registry=runtime.provider_registry,
            provisioning_policy=runtime.provisioning_policy,
            trust_anchors=runtime.trust_anchors,
            signing_body=signing_body,
            signature=signature,
        )
    finally:
        runtime.close()


def test_resigned_signing_receipt_worker_drift_is_blocked_by_semantic_revalidation() -> None:
    runtime = TrustProvisionedSourceRuntime(ROOT)
    try:
        result = runtime.run(observe_processes=False)
        original = result["signing_operation_receipts"][0]
        body = dict(original)
        body.pop("fingerprint")
        body["worker_pid"] = body["worker_pid"] + 100_000
        forged = SigningOperationReceipt.model_validate(
            {**body, "fingerprint": canonical_sha256(body)}
        )
        session = SignerProviderSessionReceipt.model_validate(result["active_provider_session"])
        attestation = result["gw028_runtime"]["source_receipts"][0]["receipts"][0]["attestation"]
        signing_body = dict(attestation)
        signature = base64.b64decode(signing_body.pop("signature_b64"), validate=True)
        signing_body.pop("fingerprint")
        with pytest.raises(RuntimeError, match="worker identity differs"):
            forged.validate_against(
                session=session,
                provider_registry=runtime.provider_registry,
                provisioning_policy=runtime.provisioning_policy,
                trust_anchors=runtime.trust_anchors,
                signing_body=signing_body,
                signature=signature,
            )
    finally:
        runtime.close()


def test_external_signer_failed_start_is_transactional_and_leaves_no_child(monkeypatch: pytest.MonkeyPatch) -> None:
    import gestaltwandler.signer_provisioning as module

    registry = SignerProviderRegistry.from_yaml(ROOT / "config" / "signer_provisioning" / "provider_registry.yaml")
    policy = SignerProvisioningPolicy.from_yaml(ROOT / "config" / "signer_provisioning" / "policy.yaml")
    trust = SourceTrustAnchorRegistry.from_yaml(ROOT / "config" / "source_attestation" / "trust_anchors.yaml")
    original_popen = module.subprocess.Popen
    spawned = []

    def tracking_popen(*args, **kwargs):  # noqa: ANN002, ANN003
        proc = original_popen(*args, **kwargs)
        spawned.append(proc)
        return proc

    monkeypatch.setattr(module.subprocess, "Popen", tracking_popen)
    monkeypatch.setattr(
        ExternalProcessSignerProvider,
        "_validate_session",
        lambda self: (_ for _ in ()).throw(SignerProvisioningError("forced handshake failure")),
    )
    with pytest.raises(SignerProvisioningError, match="forced handshake failure"):
        ExternalProcessSignerProvider(
            project_root=ROOT,
            provider_registry=registry,
            policy=policy,
            trust_anchors=trust,
            key_store_path=ROOT / "config" / "source_attestation" / "reference_signers.yaml",
        )
    assert len(spawned) == 1
    spawned[0].wait(timeout=5)
    assert spawned[0].poll() is not None
