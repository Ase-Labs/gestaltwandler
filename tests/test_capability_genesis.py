from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import shutil

import pytest

from gestaltwandler.bootstrap import load_registry
from gestaltwandler.capability_gap import CapabilityGapDetector, RequirementCatalogSpec, registry_sha256
from gestaltwandler.genesis import (
    AssimilationError,
    CapabilityAssimilator,
    GenesisEligibilityError,
    GenesisGap,
    GenesisPlanner,
    GenesisQualifier,
    GenesisQualificationError,
    ReferenceTerrainGenesisBackend,
    StaleGapError,
    VerifiedGapEnvelope,
    canonical_goal_sha256,
    load_verified_gap,
    make_ppm,
    verify_gap_context,
)
from gestaltwandler.goal_model import GoalModel
from gestaltwandler.situation_model import SituationModel


ROOT = Path(__file__).resolve().parents[1]
GAP_PATH = ROOT / "data" / "gaps" / "terrain_assessed_gap.json"
GOAL_PATH = ROOT / "config" / "goals" / "terrain_assessed.yaml"
SITUATION_PATH = ROOT / "config" / "situations" / "gap_cpu_only_offline.yaml"
REGISTRY_DIR = ROOT / "config" / "capabilities"
REQUIREMENTS_PATH = ROOT / "config" / "requirements" / "outcome_requirements.yaml"


def _context():
    gap = load_verified_gap(GAP_PATH)
    goal = GoalModel.from_yaml(GOAL_PATH)
    situation = SituationModel.from_yaml(SITUATION_PATH)
    registry = load_registry(REGISTRY_DIR)
    catalog = RequirementCatalogSpec.from_yaml(REQUIREMENTS_PATH)
    return gap, goal, situation, registry, catalog


def _workspace(tmp_path: Path) -> Path:
    (tmp_path / "src" / "gestaltwandler" / "genesis_generated").mkdir(parents=True)
    (tmp_path / "src" / "gestaltwandler" / "genesis_generated" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "config" / "genesis_capabilities").mkdir(parents=True)
    return tmp_path


def _candidate(tmp_path: Path):
    gap, goal, situation, registry, catalog = _context()
    verify_gap_context(gap, goal=goal, situation=situation, registry=registry, catalog=catalog)
    spec, order = GenesisPlanner().plan(gap)
    candidate = ReferenceTerrainGenesisBackend().materialize(
        spec, order, project_root=_workspace(tmp_path)
    )
    return gap, goal, situation, registry, catalog, spec, order, candidate


def test_frozen_gap_context_matches_exact_goal_registry_and_requirement_knowledge():
    gap, goal, situation, registry, catalog = _context()
    verify_gap_context(gap, goal=goal, situation=situation, registry=registry, catalog=catalog)
    assert canonical_goal_sha256(goal) == gap.goal_sha256
    assert registry_sha256(registry) == gap.registry_sha256
    assert catalog.sha256 == gap.requirement_catalog_sha256


def test_tampered_gap_json_is_rejected_before_genesis(tmp_path):
    payload = json.loads(GAP_PATH.read_text(encoding="utf-8"))
    payload["gaps"][0]["constraints"]["quality_min"] = 0.1
    path = tmp_path / "tampered.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(Exception, match="fingerprint mismatch"):
        load_verified_gap(path)


def test_planner_accepts_only_exact_v081_genesis_gate():
    gap = load_verified_gap(GAP_PATH)
    spec, order = GenesisPlanner().plan(gap)
    assert spec.requirement_id == "terrain_classification"
    assert spec.source_gap_fingerprint == gap.fingerprint
    assert order.specification_fingerprint == spec.fingerprint

    bad = VerifiedGapEnvelope(
        schema=gap.schema,
        fingerprint=gap.fingerprint,
        goal_outcome=gap.goal_outcome,
        goal_sha256=gap.goal_sha256,
        registry_sha256=gap.registry_sha256,
        requirement_catalog_sha256=gap.requirement_catalog_sha256,
        situation=gap.situation,
        gaps=(GenesisGap(
            requirement_id="terrain_classification",
            reason="constraints_unverified",
            resolution_class="qualification_gap",
            genesis_eligible=False,
            provides=("terrain_classification",),
            requires=(),
            input_ports=(),
            output_ports=(),
            constraints={},
        ),),
        raw=gap.raw,
    )
    with pytest.raises(GenesisEligibilityError):
        GenesisPlanner().plan(bad)


def test_specification_is_deterministic_and_exactly_copies_missing_contract():
    gap = load_verified_gap(GAP_PATH)
    first, _ = GenesisPlanner().plan(gap)
    second, _ = GenesisPlanner().plan(gap)
    source = gap.gaps[0]
    assert first.fingerprint == second.fingerprint
    assert first.provides == source.provides
    assert first.requires == source.requires
    assert first.input_ports == source.input_ports
    assert first.output_ports == source.output_ports
    assert first.constraints == source.constraints


def test_stale_registry_blocks_genesis_context():
    gap, goal, situation, registry, catalog = _context()
    # Add an existing registered provider of an unrelated semantic capability.
    # Any Registry drift invalidates the old Gap proof before generation starts.
    registry._by_id["synthetic.drift"] = registry.get("compress.fast")
    with pytest.raises(StaleGapError, match="registry_sha256"):
        verify_gap_context(gap, goal=goal, situation=situation, registry=registry, catalog=catalog)


def test_reference_backend_materializes_real_source_and_manifest(tmp_path):
    *_, spec, order, candidate = _candidate(tmp_path)
    assert candidate.source_path.exists()
    assert candidate.manifest_path.exists()
    assert candidate.package.meta.id == spec.candidate_capability_id
    assert candidate.package.meta.provides == list(spec.provides)
    assert candidate.package.meta.requires == list(spec.requires)
    assert candidate.package.meta.code_sha256 == candidate.callable_sha256
    assert order.fingerprint == candidate.work_order.fingerprint


def test_generated_capability_executes_real_rgb_payload(tmp_path):
    *_, candidate = _candidate(tmp_path)
    result = candidate.package.execute(make_ppm(8, 8, (50, 180, 60)), {})
    assert result["label"] == "vegetation"
    assert 0.0 <= result["confidence"] <= 1.0
    assert result["mean_rgb"] == [50.0, 180.0, 60.0]


def test_isolated_qualification_meets_gap_quality_and_offline_cpu_probes(tmp_path):
    *_, candidate = _candidate(tmp_path)
    qualified = GenesisQualifier().qualify(candidate)
    evidence = qualified.qualification
    assert evidence is not None
    assert evidence.process_isolation is True
    assert evidence.offline_constraint_verified is True
    assert evidence.cpu_only_constraint_verified is True
    assert evidence.samples == 10
    assert evidence.correct == 10
    assert evidence.measured_quality == 1.0
    assert evidence.required_quality == 0.8


def test_unqualified_candidate_cannot_be_assimilated(tmp_path):
    gap, goal, situation, registry, catalog, *_rest, candidate = _candidate(tmp_path)
    with pytest.raises(AssimilationError, match="qualified"):
        CapabilityAssimilator().assimilate(
            candidate,
            gap=gap,
            registry=registry,
            goal=goal,
            situation=situation,
            catalog=catalog,
        )


def test_assimilation_registers_provider_and_closes_original_no_provider_gap(tmp_path):
    gap, goal, situation, registry, catalog, *_rest, candidate = _candidate(tmp_path)
    qualified = GenesisQualifier().qualify(candidate)
    before = registry_sha256(registry)
    receipt = CapabilityAssimilator().assimilate(
        qualified,
        gap=gap,
        registry=registry,
        goal=goal,
        situation=situation,
        catalog=catalog,
    )
    assert receipt.registry_before_sha256 == before
    assert receipt.registry_after_sha256 != before
    assert receipt.original_gap_closed is True
    assert registry.providers_for("terrain_classification")[0].meta.id == qualified.package.meta.id
    # Frozen GW-008 cannot yet consume Genesis qualification evidence as CapabilityMeta,
    # so the hard-constrained re-analysis truthfully becomes a qualification gap.
    assert receipt.post_analysis_gap_reason == "constraints_unverified"


def test_reuse_before_generate_race_gate_blocks_duplicate_provider(tmp_path):
    gap, goal, situation, registry, catalog, *_rest, candidate = _candidate(tmp_path)
    qualified = GenesisQualifier().qualify(candidate)
    registry.register(qualified.package)
    with pytest.raises((StaleGapError, AssimilationError)):
        CapabilityAssimilator().assimilate(
            qualified,
            gap=gap,
            registry=registry,
            goal=goal,
            situation=situation,
            catalog=catalog,
        )


def test_candidate_source_is_idempotent_for_same_specification(tmp_path):
    gap = load_verified_gap(GAP_PATH)
    spec, order = GenesisPlanner().plan(gap)
    root = _workspace(tmp_path)
    backend = ReferenceTerrainGenesisBackend()
    first = backend.materialize(spec, order, project_root=root)
    first_source = first.source_path.read_bytes()
    first_manifest = first.manifest_path.read_bytes()
    second = backend.materialize(spec, order, project_root=root)
    assert second.source_path.read_bytes() == first_source
    assert second.manifest_path.read_bytes() == first_manifest
    assert first.source_sha256 == second.source_sha256
    assert first.manifest_sha256 == second.manifest_sha256


def test_genesis_output_remains_bound_to_exact_gap_and_specification(tmp_path):
    gap, goal, situation, registry, catalog, spec, _order, candidate = _candidate(tmp_path)
    qualified = GenesisQualifier().qualify(candidate)
    receipt = CapabilityAssimilator().assimilate(
        qualified,
        gap=gap,
        registry=registry,
        goal=goal,
        situation=situation,
        catalog=catalog,
    )
    assert receipt.source_gap_fingerprint == gap.fingerprint
    assert receipt.specification_fingerprint == spec.fingerprint
    assert receipt.qualification_fingerprint == qualified.qualification.fingerprint
    assert len(receipt.meta_sha256) == 64
    assert len(receipt.fingerprint) == 64


def test_qualification_binds_suite_policy_and_closed_world_profile(tmp_path):
    *_, candidate = _candidate(tmp_path)
    evidence = GenesisQualifier().qualify(candidate).qualification
    assert evidence is not None
    assert evidence.schema == "gestaltwandler.genesis_qualification.v2"
    assert evidence.execution_profile == "pure_python_closed_world_v1"
    assert len(evidence.qualification_suite_sha256) == 64
    assert len(evidence.qualification_policy_sha256) == 64
    assert evidence.offline_constraint_verified is True
    assert evidence.cpu_only_constraint_verified is True


def test_source_tamper_after_materialization_is_rejected_before_qualification(tmp_path):
    *_, candidate = _candidate(tmp_path)
    candidate.source_path.write_text(candidate.source_path.read_text(encoding="utf-8") + "\n# drift\n", encoding="utf-8")
    with pytest.raises(GenesisQualificationError, match="source changed"):
        GenesisQualifier().qualify(candidate)


def test_manifest_tamper_after_materialization_is_rejected_before_qualification(tmp_path):
    *_, candidate = _candidate(tmp_path)
    candidate.manifest_path.write_text(candidate.manifest_path.read_text(encoding="utf-8") + "\n# drift\n", encoding="utf-8")
    with pytest.raises(GenesisQualificationError, match="manifest changed"):
        GenesisQualifier().qualify(candidate)


def test_assimilation_is_atomic_when_post_analysis_fails(tmp_path, monkeypatch):
    gap, goal, situation, registry, catalog, *_rest, candidate = _candidate(tmp_path)
    qualified = GenesisQualifier().qualify(candidate)
    before = registry_sha256(registry)
    original_ids = sorted(cap.meta.id for cap in registry.all())

    def fail_analysis(*args, **kwargs):
        raise RuntimeError("synthetic post-analysis failure")

    monkeypatch.setattr(CapabilityGapDetector, "analyze", fail_analysis)
    with pytest.raises(RuntimeError, match="synthetic post-analysis failure"):
        CapabilityAssimilator().assimilate(
            qualified, gap=gap, registry=registry, goal=goal, situation=situation, catalog=catalog
        )
    assert registry_sha256(registry) == before
    assert sorted(cap.meta.id for cap in registry.all()) == original_ids


def test_candidate_artifact_tamper_after_qualification_blocks_assimilation(tmp_path):
    gap, goal, situation, registry, catalog, *_rest, candidate = _candidate(tmp_path)
    qualified = GenesisQualifier().qualify(candidate)
    qualified.source_path.write_text(qualified.source_path.read_text(encoding="utf-8") + "\n# post-qualification drift\n", encoding="utf-8")
    before = registry_sha256(registry)
    with pytest.raises(AssimilationError, match="changed after qualification"):
        CapabilityAssimilator().assimilate(
            qualified, gap=gap, registry=registry, goal=goal, situation=situation, catalog=catalog
        )
    assert registry_sha256(registry) == before
