from __future__ import annotations

import base64
import copy
import hashlib
import json
from pathlib import Path
import tomllib

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import ValidationError

from gestaltwandler import __version__
from gestaltwandler.experience import canonical_sha256
from gestaltwandler.signer_provisioning import SigningOperationReceipt
from gestaltwandler.windows_cng_provider import (
    CngAuthorizationReceipt,
    CngAuthorizedSourceRuntime,
    CngProvisionedBinding,
    CngProviderSessionReceipt,
    WindowsCngProvisioningPolicy,
    build_cng_authorization_body,
    structural_projection,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def result() -> dict:
    runtime = CngAuthorizedSourceRuntime(ROOT, mode="reference_emulator")
    try:
        return runtime.run(observe_processes=False)
    finally:
        runtime.close()


def test_release_version_and_package_metadata_are_gw030() -> None:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["version"] == __version__ == "0.30.0"
    assert data["project"]["name"] == "gestaltwandler-gw030"
    assert "gestaltwandler-windows-cng" in data["project"]["scripts"]


def test_gw030_policy_binds_exact_frozen_gw029_and_gw028_root() -> None:
    runtime = CngAuthorizedSourceRuntime(ROOT, mode="reference_emulator")
    try:
        p = runtime.cng_policy
        assert p.parent_gw029_policy_fingerprint == runtime.provisioning_policy.fingerprint
        assert p.parent_gw029_authority_context_fingerprint == runtime.provisioning_context.fingerprint
        assert p.parent_gw029_provider_registry_fingerprint == runtime.provider_registry.fingerprint
        assert p.parent_gw028_trust_anchor_registry_fingerprint == runtime.trust_anchors.fingerprint
        assert p.cng_directly_replaces_gw028_ed25519 is False
        assert p.gw029_ed25519_signature_remains_required is True
        assert p.microsoft_software_ksp_is_tpm is False
    finally:
        runtime.close()


def test_reference_emulator_is_explicitly_not_windows_cng_evidence(result: dict) -> None:
    assert result["mode"] == "reference_emulator"
    assert result["cng_binding"]["provider_kind"] == "reference_emulator"
    assert result["boundaries"]["reference_emulator_is_cng_evidence"] is False
    assert result["boundaries"]["os_protected_private_key_verified"] is False
    assert result["boundaries"]["non_exportable_policy_observed"] is False
    assert result["boundaries"]["private_export_attempt_succeeded"] is True
    assert result["boundaries"]["tpm_backing_claimed"] is False


def test_reference_has_30_cng_authorizations_and_30_frozen_gw029_signatures(result: dict) -> None:
    assert len(result["cng_authorization_receipts"]) == 30
    assert len(result["gw029_runtime"]["signing_operation_receipts"]) == 30
    assert len([
        receipt
        for cycle in result["gw029_runtime"]["gw028_runtime"]["source_receipts"]
        for receipt in cycle["receipts"]
    ]) == 30


def test_every_cng_receipt_replays_against_exact_gw029_operation(result: dict) -> None:
    policy = WindowsCngProvisioningPolicy.from_yaml(ROOT / "config" / "windows_cng" / "policy.yaml")
    binding = CngProvisionedBinding.model_validate(result["cng_binding"])
    session = CngProviderSessionReceipt.model_validate(result["cng_provider_session"])
    operations = [SigningOperationReceipt.model_validate(x) for x in result["gw029_runtime"]["signing_operation_receipts"]]
    attestations = [
        receipt["attestation"]
        for cycle in result["gw029_runtime"]["gw028_runtime"]["source_receipts"]
        for receipt in cycle["receipts"]
    ]
    receipts = [CngAuthorizationReceipt.model_validate(x) for x in result["cng_authorization_receipts"]]
    for op, att, receipt in zip(operations, attestations, receipts, strict=True):
        sig = base64.b64decode(att["signature_b64"], validate=True)
        receipt.validate_against(
            policy=policy,
            binding=binding,
            session=session,
            gw029_receipt=op,
            ed25519_signature=sig,
            require_windows=False,
        )


def test_cng_receipt_binds_parent_gw029_signing_receipt(result: dict) -> None:
    policy = WindowsCngProvisioningPolicy.from_yaml(ROOT / "config" / "windows_cng" / "policy.yaml")
    binding = CngProvisionedBinding.model_validate(result["cng_binding"])
    session = CngProviderSessionReceipt.model_validate(result["cng_provider_session"])
    op = SigningOperationReceipt.model_validate(result["gw029_runtime"]["signing_operation_receipts"][0])
    other = SigningOperationReceipt.model_validate(result["gw029_runtime"]["signing_operation_receipts"][1])
    att = result["gw029_runtime"]["gw028_runtime"]["source_receipts"][0]["receipts"][0]["attestation"]
    sig = base64.b64decode(att["signature_b64"], validate=True)
    receipt = CngAuthorizationReceipt.model_validate(result["cng_authorization_receipts"][0])
    with pytest.raises(RuntimeError, match="parent signing receipt drift|session drift"):
        receipt.validate_against(
            policy=policy,
            binding=binding,
            session=session,
            gw029_receipt=other,
            ed25519_signature=sig,
            require_windows=False,
        )
    assert receipt.parent_gw029_signing_receipt_fingerprint == op.fingerprint


def test_recomputed_outer_fingerprint_cannot_hide_signature_tamper(result: dict) -> None:
    data = copy.deepcopy(result["cng_authorization_receipts"][0])
    raw = bytearray(base64.b64decode(data["signature_b64"]))
    raw[0] ^= 1
    data["signature_b64"] = base64.b64encode(raw).decode("ascii")
    data["signature_sha256"] = hashlib.sha256(raw).hexdigest()
    body = dict(data); body.pop("fingerprint")
    data["fingerprint"] = canonical_sha256(body)
    forged = CngAuthorizationReceipt.model_validate(data)
    policy = WindowsCngProvisioningPolicy.from_yaml(ROOT / "config" / "windows_cng" / "policy.yaml")
    binding = CngProvisionedBinding.model_validate(result["cng_binding"])
    session = CngProviderSessionReceipt.model_validate(result["cng_provider_session"])
    op = SigningOperationReceipt.model_validate(result["gw029_runtime"]["signing_operation_receipts"][0])
    att = result["gw029_runtime"]["gw028_runtime"]["source_receipts"][0]["receipts"][0]["attestation"]
    with pytest.raises(RuntimeError, match="does not verify"):
        forged.validate_against(
            policy=policy,
            binding=binding,
            session=session,
            gw029_receipt=op,
            ed25519_signature=base64.b64decode(att["signature_b64"]),
            require_windows=False,
        )


def test_reference_emulator_binding_cannot_be_promoted_to_windows_cng(result: dict) -> None:
    policy = WindowsCngProvisioningPolicy.from_yaml(ROOT / "config" / "windows_cng" / "policy.yaml")
    binding = CngProvisionedBinding.model_validate(result["cng_binding"])
    with pytest.raises(RuntimeError, match="requires windows_cng"):
        binding.validate_against_policy(policy, require_windows=True)


def test_windows_binding_must_be_non_exportable_and_microsoft_software_ksp(result: dict) -> None:
    policy = WindowsCngProvisioningPolicy.from_yaml(ROOT / "config" / "windows_cng" / "policy.yaml")
    emulator = dict(result["cng_binding"])
    emulator.update({
        "provider_kind": "windows_cng",
        "provider_id": policy.windows_provider_id,
        "platform": "Windows",
        "ksp_name": policy.required_ksp_name,
        "certificate_store": policy.required_certificate_store,
        "export_policy_value": 1,
        "non_exportable_policy_observed": False,
        "private_export_attempt_succeeded": True,
    })
    candidate = CngProvisionedBinding.model_validate(emulator)
    with pytest.raises(RuntimeError, match="not proven non-exportable"):
        candidate.validate_against_policy(policy, require_windows=True)


def test_windows_binding_rejects_tpm_hardware_provider_semantics(result: dict) -> None:
    policy = WindowsCngProvisioningPolicy.from_yaml(ROOT / "config" / "windows_cng" / "policy.yaml")
    emulator = dict(result["cng_binding"])
    emulator.update({
        "provider_kind": "windows_cng",
        "provider_id": policy.windows_provider_id,
        "platform": "Windows",
        "ksp_name": policy.required_ksp_name,
        "certificate_store": policy.required_certificate_store,
        "export_policy_value": 0,
        "non_exportable_policy_observed": True,
        "private_export_attempt_succeeded": False,
        "provider_impl_type_value": 1,
    })
    candidate = CngProvisionedBinding.model_validate(emulator)
    with pytest.raises(RuntimeError, match="hardware provider"):
        candidate.validate_against_policy(policy, require_windows=True)


def test_cng_authorization_body_binds_ed25519_signature_and_gw029_nonce(result: dict) -> None:
    policy = WindowsCngProvisioningPolicy.from_yaml(ROOT / "config" / "windows_cng" / "policy.yaml")
    binding = CngProvisionedBinding.model_validate(result["cng_binding"])
    session = CngProviderSessionReceipt.model_validate(result["cng_provider_session"])
    op = SigningOperationReceipt.model_validate(result["gw029_runtime"]["signing_operation_receipts"][0])
    att = result["gw029_runtime"]["gw028_runtime"]["source_receipts"][0]["receipts"][0]["attestation"]
    sig = base64.b64decode(att["signature_b64"])
    body = build_cng_authorization_body(policy=policy, binding=binding, session=session, gw029_receipt=op, ed25519_signature=sig)
    assert body["gw028_ed25519_signature_sha256"] == hashlib.sha256(sig).hexdigest()
    assert body["gw029_request_nonce"] == op.request_nonce
    assert body["parent_gw029_signing_receipt_fingerprint"] == op.fingerprint


def test_downstream_profile_capability_and_state_semantics_are_unchanged(result: dict) -> None:
    gw026 = result["gw029_runtime"]["gw028_runtime"]["gw027_runtime"]["gw026_runtime"]
    assert [x["selected_profile_id"] for x in gw026["profile_resolution_decisions"]] == [
        "mission.nominal_gpu", "mission.gpu_lost", "mission.low_energy", "mission.nominal_gpu", "mission.gpu_lost",
        "mission.low_energy", "mission.low_energy", "mission.nominal_gpu", "mission.gpu_lost", "mission.low_energy",
    ]
    assert [x["selected_capability"] for x in gw026["cycles"]] == [
        "mission.analysis.rich_gpu", "mission.analysis.balanced_cpu", "mission.analysis.low_power.full", None, None,
        "mission.analysis.low_power.full", "mission.analysis.low_power.full", "mission.analysis.rich_gpu",
        "mission.analysis.balanced_cpu", "mission.analysis.low_power.full",
    ]
    assert gw026["final_canonical_state"]["state_payload"]["cycles_completed"] == 8
    assert gw026["final_canonical_state"]["state_payload"]["bytes_processed"] == 1_064_000


def test_structural_projection_is_replayable(result: dict) -> None:
    assert result["structural_fingerprint"] == canonical_sha256(structural_projection(result))


def test_policy_rejects_nonfinite_or_unknown_fields() -> None:
    data = yaml_load(ROOT / "config" / "windows_cng" / "policy.yaml")
    data["unexpected"] = True
    with pytest.raises(ValidationError):
        WindowsCngProvisioningPolicy.model_validate(data)


def yaml_load(path: Path) -> dict:
    import yaml
    return yaml.safe_load(path.read_text(encoding="utf-8"))
