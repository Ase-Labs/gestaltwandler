from __future__ import annotations

from dataclasses import replace
import inspect
import hashlib
import json
from pathlib import Path

import pytest

from gestaltwandler.bootstrap import load_registry
from gestaltwandler.capability_gap import CapabilityGapDetector, RequirementCatalogSpec
from gestaltwandler.capability_package import CapabilityPackage
from gestaltwandler.capability_registry import CapabilityRegistry
from gestaltwandler.goal_model import GoalModel
from gestaltwandler.qualification_authority import (
    AssimilationReceiptEnvelope,
    QualificationAuthorityIssuer,
    QualificationAuthorityPolicy,
    QualificationAuthorityResolver,
    QualificationAuthorityStore,
    QualificationEvaluationContext,
    QualificationScope,
    FixedAuthorityClock,
    QualificationEvidenceEnvelope,
    QualificationRevocationRegistry,
    QualificationRunObservation,
    QualificationTrustError,
)
from gestaltwandler.situation_model import SituationModel


ROOT = Path(__file__).resolve().parents[1]
GOAL = ROOT / "config" / "goals" / "terrain_assessed.yaml"
SITUATION = ROOT / "config" / "situations" / "gap_cpu_only_offline.yaml"
CAPS = ROOT / "config" / "capabilities"
GENESIS_CAPS = ROOT / "config" / "genesis_capabilities"
REQS = ROOT / "config" / "requirements" / "outcome_requirements.yaml"
POLICY = ROOT / "config" / "qualification" / "authority_policy.yaml"
GRANTS = ROOT / "config" / "qualification" / "authority_grants.json"
REVOCATIONS = ROOT / "config" / "qualification" / "revocations.json"
EVIDENCE = ROOT / "data" / "genesis" / "qualification_evidence.json"
RECEIPT = ROOT / "data" / "genesis" / "assimilation_receipt.json"
SOURCE = ROOT / "src" / "gestaltwandler" / "genesis_generated" / "terrain_classification_083a03c22847.py"
MANIFEST = ROOT / "config" / "genesis_capabilities" / "terrain_classification_083a03c22847.yaml"
OBSERVATION = ROOT / "data" / "qualification" / "qualification_observation.json"
CAP_ID = "genesis.terrain_classification.5b19b2b1722e"


def _context(
    *,
    execution_profile="pure_python_closed_world_v1",
    workload_class="terrain.rgb.synthetic_reference.v1",
    environment_class="local.closed_world_python.v1",
):
    return QualificationEvaluationContext(
        execution_profile=execution_profile,
        qualification_scope=QualificationScope(
            workload_class=workload_class,
            environment_class=environment_class,
        ),
    )


def _loaded():
    goal = GoalModel.from_yaml(GOAL)
    situation = SituationModel.from_yaml(SITUATION)
    registry = load_registry(CAPS, GENESIS_CAPS)
    catalog = RequirementCatalogSpec.from_yaml(REQS)
    policy = QualificationAuthorityPolicy.from_yaml(POLICY)
    store = QualificationAuthorityStore.from_json(GRANTS)
    revocations = QualificationRevocationRegistry.from_json(REVOCATIONS)
    return goal, situation, registry, catalog, policy, store, revocations


def _resolve(
    *,
    registry=None,
    policy=None,
    store=None,
    revocations=None,
    context=None,
    catalog=None,
    goal=None,
    as_of="2026-08-13T05:46:00Z",
):
    d_goal, situation, d_registry, d_catalog, d_policy, d_store, d_revocations = _loaded()
    return QualificationAuthorityResolver(clock=FixedAuthorityClock(as_of)).resolve(
        goal=goal or d_goal,
        situation=situation,
        registry=registry or d_registry,
        catalog=catalog or d_catalog,
        policy=policy or d_policy,
        store=store or d_store,
        revocations=revocations or d_revocations,
        context=context or _context(),
    )


def _rehash_grant(grant):
    payload = grant.model_dump(mode="json")
    payload.pop("fingerprint", None)
    fingerprint = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return grant.model_copy(update={"fingerprint": fingerprint})


def test_frozen_gw008_remains_constraints_unverified_without_authority():
    goal, situation, registry, catalog, *_ = _loaded()
    base = CapabilityGapDetector().analyze(
        goal=goal, situation=situation, registry=registry, catalog=catalog
    )
    assert base.status == "gap"
    assert base.gaps[0].reason == "constraints_unverified"


def test_valid_authority_closes_qualification_gap_to_satisfied():
    result = _resolve()
    assert result.status == "satisfied"
    assert result.satisfied[0].requirement_id == "terrain_classification"
    assert result.satisfied[0].compatible_capabilities == (CAP_ID,)
    assert result.satisfied[0].grant_fingerprints


def test_authority_resolution_is_deterministic_for_exact_inputs():
    first = _resolve()
    second = _resolve()
    assert first.fingerprint == second.fingerprint
    assert first.to_dict() == second.to_dict()


def test_execution_profile_scope_mismatch_blocks_authority():
    result = _resolve(context=_context(execution_profile="os_network_namespace_v1"))
    assert result.status == "gap"
    reasons = result.unresolved_gaps[0].candidate_decisions[0].reasons
    assert any("execution profile" in reason for reason in reasons)


def test_expired_grant_requires_requalification():
    result = _resolve(as_of="2026-09-12T05:46:00Z")
    assert result.status == "gap"
    decision = result.unresolved_gaps[0].candidate_decisions[0]
    assert decision.requalification_required is True
    assert any("expired" in reason for reason in decision.reasons)


def test_revocation_dominates_otherwise_valid_grant():
    _, _, _, _, _, store, _ = _loaded()
    grant = store.grants[0]
    revoked = QualificationRevocationRegistry(
        schema="gestaltwandler.qualification_revocations.v1",
        revoked_grant_fingerprints=[grant.fingerprint],
        revoked_revocation_ids=[],
    )
    result = _resolve(revocations=revoked)
    assert result.status == "gap"
    assert any("revoked" in reason for reason in result.unresolved_gaps[0].candidate_decisions[0].reasons)


def test_capability_meta_drift_invalidates_old_authority_grant():
    _, _, registry, *_ = _loaded()
    original = registry.get(CAP_ID)
    drifted_meta = original.meta.model_copy(update={"purpose": original.meta.purpose + " drift"})
    drifted = CapabilityPackage(meta=drifted_meta, execute=original.execute)
    changed = CapabilityRegistry()
    for package in registry.all():
        changed.register(drifted if package.meta.id == CAP_ID else package)
    result = _resolve(registry=changed)
    assert result.status == "gap"
    assert any("meta_sha256" in reason for reason in result.unresolved_gaps[0].candidate_decisions[0].reasons)


def test_authority_cannot_override_contract_incompatibility(tmp_path):
    raw = json.loads(REQS.read_text(encoding="utf-8")) if REQS.suffix == ".json" else None
    # Requirement catalog is YAML; change only the expected output type.
    import yaml
    payload = yaml.safe_load(REQS.read_text(encoding="utf-8"))
    payload["rules"][0]["requirements"][0]["output_ports"][0]["type"] = "data.terrain.classification.v2"
    path = tmp_path / "requirements.yaml"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    catalog = RequirementCatalogSpec.from_yaml(path)
    result = _resolve(catalog=catalog)
    assert result.status == "gap"
    assert result.unresolved_gaps[0].base_reason == "contract_incompatible"


def test_no_authority_grant_does_not_magically_qualify_candidate():
    empty = QualificationAuthorityStore(
        schema="gestaltwandler.qualification_authority_store.v1", grants=[]
    )
    result = _resolve(store=empty)
    assert result.status == "gap"
    assert "no trusted Qualification Authority Grant" in result.unresolved_gaps[0].candidate_decisions[0].reasons[0]


def test_insufficient_quality_claim_is_rejected_even_in_trusted_store():
    _, _, _, _, _, store, _ = _loaded()
    grant = store.grants[0]
    claims = grant.claims.model_copy(update={"measured_quality": 0.7})
    weakened = _rehash_grant(grant.model_copy(update={"claims": claims, "fingerprint": ""}))
    weakened_store = QualificationAuthorityStore(
        schema="gestaltwandler.qualification_authority_store.v1", grants=[weakened]
    )
    result = _resolve(store=weakened_store)
    assert result.status == "gap"
    assert any("below required" in reason for reason in result.unresolved_gaps[0].candidate_decisions[0].reasons)


def test_policy_change_invalidates_grant_without_reissuing_authority():
    _, _, _, _, policy, _, _ = _loaded()
    changed = policy.model_copy(update={"min_samples": policy.min_samples + 1})
    result = _resolve(policy=changed)
    assert result.status == "gap"
    assert any("different authority policy" in reason for reason in result.unresolved_gaps[0].candidate_decisions[0].reasons)


def _issue(
    *,
    policy=None,
    receipt=None,
    package=None,
    source_path=SOURCE,
    manifest_path=MANIFEST,
    validity_days=30,
    clock_at="2026-08-13T05:46:00Z",
):
    _, _, registry, _, d_policy, _, _ = _loaded()
    return QualificationAuthorityIssuer(clock=FixedAuthorityClock(clock_at)).issue(
        policy=policy or d_policy,
        receipt=receipt or AssimilationReceiptEnvelope.from_json(RECEIPT),
        package=package or registry.get(CAP_ID),
        specification_path=ROOT / "data" / "genesis" / "genesis_specification.json",
        work_order_path=ROOT / "data" / "genesis" / "genesis_work_order.json",
        source_path=source_path,
        manifest_path=manifest_path,
        validity_days=validity_days,
        revocation_id="test",
        run_id="test-authority-run",
    )


def test_issuer_rechecks_exact_materialized_source_and_manifest(tmp_path):
    source = tmp_path / "candidate.py"
    manifest = tmp_path / "candidate.yaml"
    source.write_bytes(SOURCE.read_bytes())
    manifest.write_bytes(MANIFEST.read_bytes())
    source.write_text(source.read_text(encoding="utf-8") + "\n# tamper\n", encoding="utf-8")
    with pytest.raises(Exception):
        _issue(source_path=source, manifest_path=manifest)


def test_issuer_enforces_policy_max_validity():
    _, _, _, _, policy, _, _ = _loaded()
    with pytest.raises(QualificationTrustError, match="validity exceeds"):
        _issue(policy=policy, validity_days=policy.max_validity_days + 1)


def test_issuer_controls_freshness_and_issuance_time_itself():
    signature = inspect.signature(QualificationAuthorityIssuer.issue)
    for forbidden in ("evidence", "observation", "performed_at", "issued_at", "not_before", "not_after"):
        assert forbidden not in signature.parameters
    grant = _issue(clock_at="2026-08-13T05:46:00Z")
    assert grant.qualification_observed_at == "2026-08-13T05:46:00Z"
    assert grant.issued_at == "2026-08-13T05:46:00Z"


def test_issuer_requires_assimilation_receipt_to_end_at_qualification_gap():
    receipt = AssimilationReceiptEnvelope.from_json(RECEIPT)
    payload = receipt.model_dump(mode="json")
    payload["original_gap_closed"] = False
    payload.pop("fingerprint")
    payload["fingerprint"] = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    bad = AssimilationReceiptEnvelope.model_validate(payload)
    with pytest.raises(QualificationTrustError, match="original no_provider gap"):
        _issue(receipt=bad)


def test_authority_context_cannot_supply_its_own_clock():
    with pytest.raises(Exception):
        QualificationEvaluationContext(
            execution_profile="pure_python_closed_world_v1",
            qualification_scope=QualificationScope(
                workload_class="terrain.rgb.synthetic_reference.v1",
                environment_class="local.closed_world_python.v1",
            ),
            as_of="2000-01-01T00:00:00Z",
        )


def test_qualification_scope_mismatch_blocks_authority():
    result = _resolve(context=_context(workload_class="terrain.rgb.unseen_distribution.v1"))
    assert result.status == "gap"
    reasons = result.unresolved_gaps[0].candidate_decisions[0].reasons
    assert any("qualification scope" in reason for reason in reasons)

def test_malformed_grant_fingerprint_is_rejected_at_store_boundary():
    payload = json.loads(GRANTS.read_text(encoding="utf-8"))
    payload["grants"][0]["fingerprint"] = "0" * 64
    with pytest.raises(Exception, match="fingerprint mismatch"):
        QualificationAuthorityStore.model_validate(payload)


def test_authority_does_not_mutate_capability_meta_or_experience_rules():
    _, _, registry, _, _, _, _ = _loaded()
    before = registry.get(CAP_ID).meta.model_dump(mode="json")
    result = _resolve(registry=registry)
    after = registry.get(CAP_ID).meta.model_dump(mode="json")
    assert result.status == "satisfied"
    assert before == after
    assert "qualification" not in after


def test_policy_trusts_exact_suite_policy_profile_tuple_not_cartesian_product():
    _, _, _, _, policy, store, _ = _loaded()
    grant = store.grants[0]
    binding = policy.trusted_evidence_bindings[0]
    # Each component is individually plausible, but changing one member of the tuple
    # means there is no exact trusted binding.
    altered = binding.model_copy(update={"execution_profile": "pure_python_closed_world_v2"})
    changed_policy = policy.model_copy(update={"trusted_evidence_bindings": [altered]})
    result = _resolve(policy=changed_policy)
    assert result.status == "gap"
    reasons = result.unresolved_gaps[0].candidate_decisions[0].reasons
    assert any("different authority policy" in reason or "tuple" in reason for reason in reasons)
