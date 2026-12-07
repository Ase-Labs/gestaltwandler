from __future__ import annotations

from pathlib import Path
import shutil

from gestaltwandler.compact_dna import CompactDNACompiler
from gestaltwandler.resource_evidence import ResourceTransitionEvidenceRuntime


ROOT = Path(__file__).resolve().parents[1]


def _run():
    return ResourceTransitionEvidenceRuntime(ROOT, sampling_interval_us=500).run()


def test_gw017_observes_all_frozen_recovery_cycles_without_changing_decision():
    result = _run()
    assert len(result.cycles) == 19
    assert result.base_runtime.decision_fingerprint == "d29a0005d9458578121ab55ca0eb5452a66af72dbf4c195a05db3bf61b536b7a"
    assert result.base_runtime.cycles[-1].selected_analysis == "mission.analysis.low_power.full"
    assert result.base_runtime.cycles[-1].receipt["cycles_completed"] == 19


def test_gw017_runtime_evidence_contains_real_wall_cpu_and_rss_observations():
    result = _run()
    assert all(c["measurement"]["wall_time_ns"] > 0 for c in result.cycles)
    assert all(c["measurement"]["process_cpu_time_ns"] >= 0 for c in result.cycles)
    assert any(c["measurement"]["sampled_peak_rss_bytes"] for c in result.cycles)
    assert result.measurement_profile.authority == "observational_non_authoritative"
    assert "whole_python_process" in result.measurement_profile.ram_scope
    assert result.measurement_profile.execution_scope.startswith("RuntimeExecutor.run_only")
    assert result.measurement_profile.observer_overhead_included


def test_gw017_stage_evidence_is_exact_artifact_bound():
    result = _run()
    for cycle in result.cycles:
        assert len(cycle["stages"]) == 3
        for stage in cycle["stages"]:
            assert len(stage["code_sha256"]) == 64
            assert len(stage["meta_sha256"]) == 64
            assert stage["wall_time_ns"] >= 0


def test_gw017_transition_evidence_covers_every_state_migration():
    result = _run()
    migration_cycles = [c.cycle for c in result.base_runtime.cycles if c.state_migration_event is not None]
    evidence_cycles = [e["cycle"] for e in result.transitions]
    assert evidence_cycles == migration_cycles
    assert len(evidence_cycles) >= 8
    assert all(e["measurement"]["wall_time_ns"] > 0 for e in result.transitions)
    assert all(e["exported_state_bytes"] > 0 for e in result.transitions)
    assert all(e["imported_state_bytes"] > 0 for e in result.transitions)


def test_gw017_recovery_planning_units_are_not_conflated_with_measurement_units():
    result = _run()
    recovery_cycles = {12, 15, 17, 19}
    for transition in result.transitions:
        if transition["cycle"] in recovery_cycles:
            assert transition["planned_transition_cost_units"] is not None
        assert transition["planning_comparison"] == "not_dimensionally_comparable_to_measured_ns_or_rss"


def test_gw017_planning_envelope_remains_separate_and_non_authoritative():
    result = _run()
    first = result.cycles[0]
    assert first["planning_envelope"]["authority"] == "planning_only"
    assert first["planning_envelope"]["cpu_units"] == 6.0
    assert "process_cpu_time_ns" in first["measurement"]
    assert "cpu_units" not in first["measurement"]


def test_gw017_full_evidence_is_non_authoritative_by_contract():
    result = _run().to_dict()
    authority = result["authority"]
    assert not authority["may_override_capability_meta"]
    assert not authority["may_satisfy_hard_constraints"]
    assert not authority["may_change_safety"]
    assert not authority["may_change_qualification_authority"]
    assert not authority["may_directly_replace_planning_budgets"]


def test_gw017_structural_fingerprint_excludes_run_specific_timings():
    a = _run()
    b = _run()
    assert a.structural_fingerprint == b.structural_fingerprint
    # Real timing/RSS may occasionally quantize identically on tiny runs; the
    # contract does not require inequality. It only requires structure stability.
    assert len(a.evidence_fingerprint) == 64
    assert len(b.evidence_fingerprint) == 64


def test_gw017_compact_dna_only_evidence_run_needs_no_capability_yaml(tmp_path: Path):
    project = tmp_path / "project"
    shutil.copytree(ROOT, project)
    artifact = project / "data" / "evidence" / "precompiled.gwdna"
    artifact.parent.mkdir(parents=True, exist_ok=True)
    CompactDNACompiler().compile(
        (project / "config" / "mission_capabilities",), artifact, source_root=project
    )
    shutil.rmtree(project / "config" / "mission_capabilities")
    result = ResourceTransitionEvidenceRuntime(project, compact_artifact=artifact).run()
    assert result.base_runtime.cycles[-1].receipt["cycles_completed"] == 19
    assert len(result.cycles) == 19


def test_gw017_scope_honesty_does_not_claim_gpu_or_energy_measurement():
    payload = _run().to_dict()["scope_honesty"]
    assert payload["gpu"].startswith("not measured")
    assert payload["energy"].startswith("not measured")
    assert "not GW-014 cpu_units" in payload["cpu"]


def test_gw017_fallback_stage_evidence_binds_primary_and_fallback_artifacts(tmp_path: Path):
    from gestaltwandler.bootstrap import load_registry
    from gestaltwandler.fallback_composer import FallbackComposer
    from gestaltwandler.resource_evidence import ResourceEvidenceCollector, EvidenceRuntimeExecutor

    registry = load_registry(ROOT / "config" / "capabilities", ROOT / "config" / "fallback_capabilities")
    gestalt = FallbackComposer().compose(
        source=registry.get("data.source"),
        primary=registry.get("compress.unstable_strong"),
        sink=registry.get("store.data"),
        registry=registry,
    )
    collector = ResourceEvidenceCollector(sampling_interval_us=500)
    EvidenceRuntimeExecutor(collector).run(
        gestalt,
        {
            "input_file": str(ROOT / "data" / "input" / "sample.txt"),
            "output_file": str(tmp_path / "fallback.zlib"),
            "simulate_primary_failure": True,
        },
    )
    stage = collector.cycles[0].stages[1]
    assert stage.executed_capability_id == "compress.fast"
    assert [item.capability_id for item in stage.attempted_artifacts] == [
        "compress.unstable_strong",
        "compress.fast",
    ]
    assert all(len(item.code_sha256) == 64 for item in stage.attempted_artifacts)
    assert all(len(item.meta_sha256) == 64 for item in stage.attempted_artifacts)


def test_gw017_transition_evidence_binds_state_transformer_artifact():
    from gestaltwandler.bootstrap import load_registry
    from gestaltwandler.resource_evidence import ResourceEvidenceCollector, EvidenceStateMigrationManager
    from gestaltwandler.state_migration import StateTransformerRegistry

    registry = load_registry(ROOT / "config" / "stateful_capabilities")
    transformer_capabilities = load_registry(ROOT / "config" / "state_transformers")
    transformer_registry = StateTransformerRegistry.from_capability_registry(transformer_capabilities)
    source = registry.get("compress.fast.stateful")
    target = registry.get("compress.strong.stateful")
    source.execute(b"abc", {})

    collector = ResourceEvidenceCollector(sampling_interval_us=500)
    event = EvidenceStateMigrationManager(collector, transformer_registry).migrate(
        cycle=2, source=source, target=target
    )
    assert event is not None
    raw = collector.transitions[0]
    transformer = transformer_capabilities.get("state.compression_progress.v1_to_v2")
    assert raw.transformer_id == transformer.meta.id
    assert raw.transformer_version == transformer.meta.version
    assert raw.transformer_code_sha256 == transformer.meta.code_sha256
    from gestaltwandler.compact_dna import meta_sha256
    assert raw.transformer_meta_sha256 == meta_sha256(transformer.meta)
