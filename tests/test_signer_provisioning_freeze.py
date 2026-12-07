from __future__ import annotations

import base64
import json
from pathlib import Path

from gestaltwandler.signer_provisioning import (
    SignerProviderRegistry,
    SignerProviderSessionReceipt,
    SignerProvisioningPolicy,
    SigningOperationReceipt,
    structural_projection,
)
from gestaltwandler.source_attestation import SourceTrustAnchorRegistry

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_STRUCTURAL = "73ac95bf56c7f0344c0f26236dcb317a90bd101439649c1011c7990ffc6823ce"


def test_frozen_gw029_reference_replays_full_signer_provenance() -> None:
    reference = json.loads(
        (ROOT / "data" / "signer_provisioning" / "real_external_signer_mission.json").read_text(encoding="utf-8")
    )
    policy = SignerProvisioningPolicy.from_yaml(ROOT / "config" / "signer_provisioning" / "policy.yaml")
    registry = SignerProviderRegistry.from_yaml(ROOT / "config" / "signer_provisioning" / "provider_registry.yaml")
    trust = SourceTrustAnchorRegistry.from_yaml(ROOT / "config" / "source_attestation" / "trust_anchors.yaml")
    session = SignerProviderSessionReceipt.model_validate(reference["active_provider_session"])

    assert reference["structural_fingerprint"] == EXPECTED_STRUCTURAL
    assert structural_projection(reference)["external_process_boundary_verified"] is True
    assert reference["main_process"]["session_pid_matches_spawned_process"] is True
    assert reference["main_process"]["signer_worker_pid"] == reference["main_process"]["spawned_signer_pid"]

    session.validate_against(
        provider_registry=registry,
        provisioning_policy=policy,
        trust_anchors=trust,
        expected_provider_id=policy.main_runtime_provider_id,
    )

    attestations = [
        receipt["attestation"]
        for cycle in reference["gw028_runtime"]["source_receipts"]
        for receipt in cycle["receipts"]
    ]
    operations = [SigningOperationReceipt.model_validate(item) for item in reference["signing_operation_receipts"]]
    assert len(operations) == len(attestations) == 30

    for operation, attestation in zip(operations, attestations, strict=True):
        signing_body = dict(attestation)
        signature = base64.b64decode(signing_body.pop("signature_b64"), validate=True)
        signing_body.pop("fingerprint")
        operation.validate_against(
            session=session,
            provider_registry=registry,
            provisioning_policy=policy,
            trust_anchors=trust,
            signing_body=signing_body,
            signature=signature,
        )
