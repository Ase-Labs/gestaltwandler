from __future__ import annotations

import argparse
from pathlib import Path

from .bootstrap import load_registry
from .capability_gap import CapabilityGapDetector, RequirementCatalogSpec
from .goal_model import GoalModel
from .situation_model import SituationModel


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Gestaltwandler GW-008 Capability Gap")
    parser.add_argument("--goal", required=True, type=Path)
    parser.add_argument("--situation", required=True, type=Path)
    parser.add_argument("--registry", required=True, type=Path, action="append")
    parser.add_argument("--requirements", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    goal = GoalModel.from_yaml(args.goal)
    situation = SituationModel.from_yaml(args.situation)
    registry = load_registry(*args.registry)
    catalog = RequirementCatalogSpec.from_yaml(args.requirements)
    analysis = CapabilityGapDetector().analyze(
        goal=goal,
        situation=situation,
        registry=registry,
        catalog=catalog,
    )

    print("GESTALTWANDLER GW-008 – CAPABILITY GAP")
    print(f"Goal: {analysis.goal_outcome}")
    print(f"Status: {analysis.status.upper()}")
    print(f"Registry SHA-256: {analysis.registry_sha256}")
    print(f"Requirement knowledge SHA-256: {analysis.requirement_catalog_sha256}")
    for gap in analysis.gaps:
        print(f"\nMissing capability: {gap.requirement_id}")
        print(f"Reason: {gap.reason}")
        print(f"Resolution class: {gap.resolution_class}")
        print(f"Genesis eligible: {gap.genesis_eligible}")
        print(f"Provides: {', '.join(gap.provides)}")
        if gap.constraints:
            rendered = ", ".join(f"{key}={value}" for key, value in sorted(gap.constraints.items()))
            print(f"Constraints: {rendered}")
        for rejection in gap.candidate_rejections:
            print(f"Rejected {rejection.capability_id}: {'; '.join(rejection.reasons)}")
    print(f"\nFingerprint: {analysis.fingerprint}")

    if args.output is not None:
        CapabilityGapDetector.write_json(analysis, args.output)
        print(f"Written: {args.output}")
    return 2 if analysis.gaps else 0


if __name__ == "__main__":
    raise SystemExit(main())
