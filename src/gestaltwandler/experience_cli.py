from __future__ import annotations

import argparse
import json
from pathlib import Path
import zlib

from .bootstrap import load_registry
from .experience import (
    ExperienceAdaptiveComposer,
    ExperienceAwareCostModel,
    ExperienceRecorder,
    ExperienceScope,
    ExperienceStore,
    GestaltCache,
    MetaCalibrationBuilder,
    ObservedProfileBuilder,
)
from .goal_model import GoalModel
from .runtime_executor import RuntimeExecutor
from .simple_composer import SimpleComposer
from .simple_cost_model import SimpleCostModel
from .simple_resolver import SimpleResolver
from .situation_model import SituationModel


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Gestaltwandler GW-010 Experience Adaptation")
    parser.add_argument("--goal", required=True)
    parser.add_argument("--situation-a", required=True)
    parser.add_argument("--situation-b", required=True)
    parser.add_argument("--registry", required=True)
    parser.add_argument("--input", required=True)
    parser.add_argument("--work-dir", required=True)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--workload-class", required=True)
    parser.add_argument("--environment-class")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.runs < 1:
        raise SystemExit("--runs must be >= 1")

    work_dir = Path(args.work_dir)
    output_dir = work_dir / "outputs"
    experience_dir = work_dir / "store"
    cache_dir = work_dir / "cache"
    output_dir.mkdir(parents=True, exist_ok=True)

    registry = load_registry(args.registry)
    goal = GoalModel.from_yaml(args.goal)
    situation_a = SituationModel.from_yaml(args.situation_a)
    situation_b = SituationModel.from_yaml(args.situation_b)
    resolved = SimpleResolver().resolve(goal, registry)
    declared_composer = SimpleComposer(SimpleCostModel())
    executor = RuntimeExecutor()
    recorder = ExperienceRecorder()
    scope = ExperienceScope(
        workload_class=args.workload_class,
        environment_class=args.environment_class,
    )
    store = ExperienceStore(experience_dir)
    original = Path(args.input).read_bytes()

    runs: list[dict] = []
    for label, situation in (("A", situation_a), ("B", situation_b)):
        gestalt = declared_composer.compose(resolved, situation)
        for index in range(1, args.runs + 1):
            output_path = output_dir / f"{label.lower()}_{index}.zlib"
            execution = executor.run(
                gestalt,
                {"input_file": str(args.input), "output_file": str(output_path)},
            )
            try:
                lossless = zlib.decompress(output_path.read_bytes()) == original
            except zlib.error:
                lossless = False
            quality = 1.0 if lossless else 0.0
            record = recorder.record(
                run_id=f"gw010-{label.lower()}-{index}",
                goal=goal,
                situation=situation,
                registry=registry,
                scope=scope,
                gestalt=gestalt,
                execution=execution,
                quality_by_capability={gestalt.transform.meta.id: quality},
                success=lossless,
                outcome={"lossless": lossless},
            )
            store.append(record)
            transform_obs = next(
                item for item in record.observations if item.capability_id == gestalt.transform.meta.id
            )
            runs.append(
                {
                    "run_id": record.run_id,
                    "situation": label,
                    "selected": gestalt.transform.meta.id,
                    "input_bytes": transform_obs.input_bytes,
                    "output_bytes": transform_obs.output_bytes,
                    "storage_factor": transform_obs.storage_factor,
                    "quality": transform_obs.quality,
                    "experience_fingerprint": record.fingerprint,
                }
            )

    profiles = ObservedProfileBuilder().build(store.records())
    calibration = MetaCalibrationBuilder().build(
        profiles, scope=scope, minimum_samples=args.runs
    )
    (work_dir / "observed_profiles.json").write_text(
        json.dumps([item.model_dump(mode="json") for item in profiles], indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (work_dir / "calibration.json").write_text(
        json.dumps(calibration.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    declared_b = declared_composer.compose(resolved, situation_b)
    cache = GestaltCache(cache_dir)
    adaptive_composer = ExperienceAdaptiveComposer(
        cost_model=ExperienceAwareCostModel(calibration, scope),
        cache=cache,
    )
    adaptive_first = adaptive_composer.compose(
        resolved=resolved,
        situation=situation_b,
        goal=goal,
        registry=registry,
    )
    adaptive_second = adaptive_composer.compose(
        resolved=resolved,
        situation=situation_b,
        goal=goal,
        registry=registry,
    )

    records_before_cache_clear = len(store.records())
    cache.clear()
    records_after_cache_clear = len(store.records())
    cache_empty_after_clear = not any(cache_dir.glob("*.json"))

    report = {
        "schema": "gestaltwandler.gw010_real_adaptation.v1",
        "experience_records": records_after_cache_clear,
        "experience_scope": scope.model_dump(mode="json"),
        "experience_scope_sha256": scope.fingerprint,
        "runs": runs,
        "calibration_fingerprint": calibration.fingerprint,
        "calibration_decision_fingerprint": calibration.decision_fingerprint,
        "situation_b_before_experience": {
            "selected": declared_b.transform.meta.id,
            "total_cost": declared_b.score.total_cost,
            "profile_source": declared_b.score.profile_source,
            "effective_storage_factor": declared_b.score.effective_storage_factor,
        },
        "situation_b_after_experience": {
            "selected": adaptive_first.gestalt.transform.meta.id,
            "total_cost": adaptive_first.gestalt.score.total_cost,
            "profile_source": adaptive_first.gestalt.score.profile_source,
            "effective_storage_factor": adaptive_first.gestalt.score.effective_storage_factor,
            "cache_first_call": adaptive_first.cache_hit,
            "cache_second_call": adaptive_second.cache_hit,
        },
        "experience_store_survives_cache_clear": (
            records_before_cache_clear == records_after_cache_clear and cache_empty_after_clear
        ),
        "cache_empty_after_clear": cache_empty_after_clear,
        "resolver_authority_changed": False,
        "qualification_authority_changed": False,
    }
    (work_dir / "real_adaptation.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    print("GESTALTWANDLER GW-010 – EXPERIENCE ADAPTATION")
    print()
    print(f"Experience records: {report['experience_records']}")
    print(f"Calibration: {calibration.fingerprint}")
    print(f"Decision calibration: {calibration.decision_fingerprint}")
    print()
    print("Situation B before experience:")
    print(f"  Selected: {declared_b.transform.meta.id}")
    print(f"  Storage factor source: {declared_b.score.profile_source}")
    print()
    print("Situation B after experience:")
    print(f"  Selected: {adaptive_first.gestalt.transform.meta.id}")
    print(f"  Storage factor source: {adaptive_first.gestalt.score.profile_source}")
    print(f"  Cache first/second: {adaptive_first.cache_hit}/{adaptive_second.cache_hit}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
