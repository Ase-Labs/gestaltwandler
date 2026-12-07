from __future__ import annotations

from pathlib import Path
import json
import zlib

import pytest

from gestaltwandler.bootstrap import load_registry
from gestaltwandler.capability_package import CapabilityPackage
from gestaltwandler.experience import (
    CalibrationCatalog,
    ExperienceAdaptiveComposer,
    ExperienceAwareCostModel,
    ExperienceRecorder,
    ExperienceScope,
    ExperienceStore,
    GestaltCache,
    MetaCalibrationBuilder,
    ObservedProfileBuilder,
    decision_policy_sha256,
    gestalt_cache_key,
)
from gestaltwandler.goal_model import GoalModel
from gestaltwandler.runtime_executor import RuntimeExecutor
from gestaltwandler.simple_composer import SimpleComposer
from gestaltwandler.simple_cost_model import SimpleCostModel
from gestaltwandler.simple_resolver import SimpleResolver
from gestaltwandler.situation_model import SituationModel


ROOT = Path(__file__).resolve().parents[1]
SCOPE = ExperienceScope(workload_class="demo.text.sample.v1", environment_class="local.python.v1")


def _base():
    registry = load_registry(ROOT / "config" / "capabilities")
    goal = GoalModel.from_yaml(ROOT / "config" / "goals" / "data_stored.yaml")
    situation_a = SituationModel.from_yaml(ROOT / "config" / "situations" / "situation_a.yaml")
    situation_b = SituationModel.from_yaml(ROOT / "config" / "situations" / "situation_b.yaml")
    resolver = SimpleResolver()
    resolved = resolver.resolve(goal, registry)
    return registry, goal, situation_a, situation_b, resolved


def _collect(tmp_path: Path, runs: int = 3):
    registry, goal, situation_a, situation_b, resolved = _base()
    composer = SimpleComposer(SimpleCostModel())
    executor = RuntimeExecutor()
    recorder = ExperienceRecorder()
    store = ExperienceStore(tmp_path / "experience")
    original = (ROOT / "data" / "input" / "sample.txt").read_bytes()

    for label, situation in (("a", situation_a), ("b", situation_b)):
        gestalt = composer.compose(resolved, situation)
        for index in range(1, runs + 1):
            output = tmp_path / f"{label}-{index}.zlib"
            execution = executor.run(
                gestalt,
                {"input_file": str(ROOT / "data" / "input" / "sample.txt"), "output_file": str(output)},
            )
            restored = zlib.decompress(output.read_bytes())
            quality = 1.0 if restored == original else 0.0
            record = recorder.record(
                run_id=f"gw010-{label}-{index}",
                goal=goal,
                situation=situation,
                registry=registry,
                scope=SCOPE,
                gestalt=gestalt,
                execution=execution,
                quality_by_capability={gestalt.transform.meta.id: quality},
                success=(quality == 1.0),
                outcome={"lossless": quality == 1.0},
            )
            store.append(record)
    profiles = ObservedProfileBuilder().build(store.records())
    calibration = MetaCalibrationBuilder().build(profiles, scope=SCOPE, minimum_samples=runs)
    return registry, goal, situation_a, situation_b, resolved, store, profiles, calibration


def test_runtime_emits_stage_measurements(tmp_path: Path):
    registry, goal, situation_a, _, resolved = _base()
    gestalt = SimpleComposer(SimpleCostModel()).compose(resolved, situation_a)
    result = RuntimeExecutor().run(
        gestalt,
        {
            "input_file": str(ROOT / "data" / "input" / "sample.txt"),
            "output_file": str(tmp_path / "out.zlib"),
        },
    )
    assert len(result.stage_observations) == 3
    transform = result.stage_observations[1]
    assert transform.executed_capability_id == "compress.fast"
    assert transform.input_bytes == 133000
    assert transform.output_bytes == 5514
    assert transform.duration_ns >= 0


def test_experience_store_is_append_only_and_verifies_fingerprint(tmp_path: Path):
    *_, store, _, _ = _collect(tmp_path, runs=1)
    records = store.records()
    assert len(records) == 2
    path = store.records_dir / f"{records[0].fingerprint}.json"
    payload = json.loads(path.read_text())
    payload["success"] = not payload["success"]
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="fingerprint mismatch"):
        store.records()


def test_observed_profiles_capture_real_storage_and_quality(tmp_path: Path):
    *_, profiles, _ = _collect(tmp_path, runs=3)
    by_id = {profile.capability_id: profile for profile in profiles}
    fast = by_id["compress.fast"]
    strong = by_id["compress.strong"]
    assert fast.storage_samples == 3
    assert strong.storage_samples == 3
    assert fast.storage_factor_mean == pytest.approx(5514 / 133000)
    assert strong.storage_factor_mean == pytest.approx(3374 / 133000)
    assert fast.quality_mean == 1.0
    assert strong.quality_mean == 1.0


def test_calibration_requires_minimum_samples(tmp_path: Path):
    *_, profiles, _ = _collect(tmp_path, runs=2)
    calibration = MetaCalibrationBuilder().build(profiles, scope=SCOPE, minimum_samples=3)
    by_id = {entry.capability_id: entry for entry in calibration.entries}
    assert by_id["compress.fast"].calibrated_storage_factor is None
    assert by_id["compress.strong"].calibrated_storage_factor is None


def test_calibration_is_exact_artifact_bound(tmp_path: Path):
    registry, *_, calibration = _collect(tmp_path, runs=3)
    fast = registry.get("compress.fast")
    assert calibration.for_capability(fast, SCOPE) is not None
    changed_meta = fast.meta.model_copy(update={"purpose": fast.meta.purpose + " changed"})
    changed = CapabilityPackage(meta=changed_meta, execute=fast.execute)
    assert calibration.for_capability(changed, SCOPE) is None


def test_experience_adaptation_changes_real_situation_b_choice(tmp_path: Path):
    registry, goal, _, situation_b, resolved, _, _, calibration = _collect(tmp_path, runs=3)
    declared = SimpleComposer(SimpleCostModel()).compose(resolved, situation_b)
    assert declared.transform.meta.id == "compress.strong"

    adaptive = ExperienceAdaptiveComposer(
        cost_model=ExperienceAwareCostModel(calibration, SCOPE),
        cache=None,
    ).compose(resolved=resolved, situation=situation_b, goal=goal, registry=registry)
    assert adaptive.gestalt.transform.meta.id == "compress.fast"
    assert adaptive.gestalt.score.profile_source == "experience_calibrated"
    assert adaptive.gestalt.score.effective_storage_factor == pytest.approx(5514 / 133000)


def test_quality_is_evidence_not_resolver_authority(tmp_path: Path):
    registry, goal, _, situation_b, resolved, _, _, calibration = _collect(tmp_path, runs=3)
    assert all(
        entry.observed_quality_mean in (None, 1.0)
        for entry in calibration.entries
    )
    # The resolver's candidate set remains unchanged; GW-010 calibration only
    # ranks existing candidates and does not qualify or invent providers.
    rerun = SimpleResolver().resolve(goal, registry)
    assert [cap.meta.id for cap in rerun.transforms] == [cap.meta.id for cap in resolved.transforms]
    assert {cap.meta.id for cap in rerun.transforms} == {"compress.fast", "compress.strong"}


def test_gestalt_cache_is_separate_and_disposable(tmp_path: Path):
    registry, goal, _, situation_b, resolved, store, _, calibration = _collect(tmp_path, runs=3)
    cache = GestaltCache(tmp_path / "cache")
    composer = ExperienceAdaptiveComposer(cost_model=ExperienceAwareCostModel(calibration, SCOPE), cache=cache)
    first = composer.compose(resolved=resolved, situation=situation_b, goal=goal, registry=registry)
    second = composer.compose(resolved=resolved, situation=situation_b, goal=goal, registry=registry)
    assert first.cache_hit is False
    assert second.cache_hit is True
    before = len(store.records())
    cache.clear()
    assert list((tmp_path / "cache").glob("*.json")) == []
    assert len(store.records()) == before


def test_cache_key_binds_calibration_decision_fingerprint(tmp_path: Path):
    registry, goal, _, situation_b, _, _, _, calibration = _collect(tmp_path, runs=3)
    key = gestalt_cache_key(goal=goal, situation=situation_b, registry=registry, calibration=calibration, scope=SCOPE)
    first_entry = calibration.entries[0]
    altered_entry = first_entry.model_copy(
        update={
            "calibrated_storage_factor": (
                (first_entry.calibrated_storage_factor or 0.5) + 0.01
            )
        }
    )
    changed = CalibrationCatalog(
        minimum_samples=calibration.minimum_samples,
        scope=calibration.scope,
        scope_sha256=calibration.scope_sha256,
        entries=[altered_entry, *calibration.entries[1:]],
    ).with_fingerprint()
    changed_key = gestalt_cache_key(goal=goal, situation=situation_b, registry=registry, calibration=changed, scope=SCOPE)
    assert key != changed_key
    assert decision_policy_sha256(calibration) != decision_policy_sha256(changed)


def test_decision_fingerprint_ignores_timing_only_evidence(tmp_path: Path):
    *_, profiles, calibration = _collect(tmp_path, runs=3)
    altered = []
    for profile in profiles:
        altered.append(
            profile.model_copy(
                update={
                    "duration_ns_mean": profile.duration_ns_mean + 1000,
                    "duration_ns_p95": profile.duration_ns_p95 + 1000,
                    "duration_ns_peak": profile.duration_ns_peak + 1000,
                    "fingerprint": "",
                }
            ).with_fingerprint()
        )
    second = MetaCalibrationBuilder().build(altered, scope=SCOPE, minimum_samples=3)
    assert calibration.decision_fingerprint == second.decision_fingerprint
    assert calibration.fingerprint != second.fingerprint


def test_declared_meta_is_not_rewritten_by_calibration(tmp_path: Path):
    registry, *_, calibration = _collect(tmp_path, runs=3)
    fast = registry.get("compress.fast")
    declared = fast.meta.resources.storage_factor
    assert declared == 0.72
    entry = calibration.for_capability(fast, SCOPE)
    assert entry is not None
    assert entry.calibrated_storage_factor == pytest.approx(5514 / 133000)
    assert fast.meta.resources.storage_factor == 0.72


def test_calibration_is_workload_scope_bound(tmp_path: Path):
    registry, goal, _, situation_b, resolved, _, _, calibration = _collect(tmp_path, runs=3)
    other_scope = ExperienceScope(workload_class="image.rgb.random.v1", environment_class="local.python.v1")
    fast = registry.get("compress.fast")
    assert calibration.for_capability(fast, other_scope) is None
    with pytest.raises(ValueError, match="scope does not match"):
        ExperienceAwareCostModel(calibration, other_scope)


def test_profile_builder_keeps_workload_scopes_separate(tmp_path: Path):
    registry, goal, situation_a, _, resolved = _base()
    gestalt = SimpleComposer(SimpleCostModel()).compose(resolved, situation_a)
    executor = RuntimeExecutor()
    recorder = ExperienceRecorder()
    original = (ROOT / "data" / "input" / "sample.txt").read_bytes()
    records = []
    for idx, scope in enumerate((SCOPE, ExperienceScope(workload_class="other.payload.v1")), start=1):
        output = tmp_path / f"scope-{idx}.zlib"
        execution = executor.run(
            gestalt,
            {"input_file": str(ROOT / "data" / "input" / "sample.txt"), "output_file": str(output)},
        )
        record = recorder.record(
            run_id=f"scope-{idx}",
            goal=goal,
            situation=situation_a,
            registry=registry,
            scope=scope,
            gestalt=gestalt,
            execution=execution,
            quality_by_capability={gestalt.transform.meta.id: 1.0},
            success=(zlib.decompress(output.read_bytes()) == original),
        )
        records.append(record)
    profiles = ObservedProfileBuilder().build(records)
    fast_profiles = [p for p in profiles if p.capability_id == "compress.fast"]
    assert len(fast_profiles) == 2
    assert {p.scope_sha256 for p in fast_profiles} == {SCOPE.fingerprint, ExperienceScope(workload_class="other.payload.v1").fingerprint}


def test_cache_cannot_override_deterministic_selection(tmp_path: Path):
    registry, goal, _, situation_b, resolved, _, _, calibration = _collect(tmp_path, runs=3)
    cache = GestaltCache(tmp_path / "cache-authority")
    composer = ExperienceAdaptiveComposer(
        cost_model=ExperienceAwareCostModel(calibration, SCOPE),
        cache=cache,
    )
    first = composer.compose(resolved=resolved, situation=situation_b, goal=goal, registry=registry)
    assert first.gestalt.transform.meta.id == "compress.fast"
    cache_file = next((tmp_path / "cache-authority").glob("*.json"))
    payload = json.loads(cache_file.read_text())
    payload["selected_transform"] = "compress.strong"
    cache_file.write_text(json.dumps(payload))
    second = composer.compose(resolved=resolved, situation=situation_b, goal=goal, registry=registry)
    assert second.gestalt.transform.meta.id == "compress.fast"
    assert second.cache_hit is False


def test_malformed_cache_is_ignored(tmp_path: Path):
    registry, goal, _, situation_b, resolved, _, _, calibration = _collect(tmp_path, runs=3)
    cache = GestaltCache(tmp_path / "cache-malformed")
    composer = ExperienceAdaptiveComposer(
        cost_model=ExperienceAwareCostModel(calibration, SCOPE),
        cache=cache,
    )
    first = composer.compose(resolved=resolved, situation=situation_b, goal=goal, registry=registry)
    cache_file = next((tmp_path / "cache-malformed").glob("*.json"))
    cache_file.write_text("not-json")
    second = composer.compose(resolved=resolved, situation=situation_b, goal=goal, registry=registry)
    assert first.gestalt.transform.meta.id == second.gestalt.transform.meta.id == "compress.fast"
    assert second.cache_hit is False
