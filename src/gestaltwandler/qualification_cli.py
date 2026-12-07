from __future__ import annotations

import argparse
from pathlib import Path
import sys

from .bootstrap import load_registry
from .capability_gap import CapabilityGapDetector, RequirementCatalogSpec
from .goal_model import GoalModel
from .qualification_authority import (
    QualificationAuthorityError,
    QualificationAuthorityPolicy,
    QualificationAuthorityResolver,
    QualificationAuthorityStore,
    QualificationEvaluationContext,
    QualificationScope,
    QualificationRevocationRegistry,
    write_json,
)
from .situation_model import SituationModel


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="GESTALTWANDLER GW-011 – Qualification Authority / Evidence Trust"
    )
    parser.add_argument("--goal", required=True, type=Path)
    parser.add_argument("--situation", required=True, type=Path)
    parser.add_argument("--registry", required=True, type=Path, action="append")
    parser.add_argument("--requirements", required=True, type=Path)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--grants", required=True, type=Path)
    parser.add_argument("--revocations", required=True, type=Path)
    parser.add_argument("--execution-profile", required=True)
    parser.add_argument("--workload-class", required=True)
    parser.add_argument("--environment-class", required=True)
    parser.add_argument("--output", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        goal = GoalModel.from_yaml(args.goal)
        situation = SituationModel.from_yaml(args.situation)
        registry = load_registry(*args.registry)
        catalog = RequirementCatalogSpec.from_yaml(args.requirements)
        policy = QualificationAuthorityPolicy.from_yaml(args.policy)
        store = QualificationAuthorityStore.from_json(args.grants)
        revocations = QualificationRevocationRegistry.from_json(args.revocations)
        context = QualificationEvaluationContext(
            execution_profile=args.execution_profile,
            qualification_scope=QualificationScope(
                workload_class=args.workload_class,
                environment_class=args.environment_class,
            ),
        )

        base = CapabilityGapDetector().analyze(
            goal=goal,
            situation=situation,
            registry=registry,
            catalog=catalog,
        )
        result = QualificationAuthorityResolver().resolve(
            goal=goal,
            situation=situation,
            registry=registry,
            catalog=catalog,
            policy=policy,
            store=store,
            revocations=revocations,
            context=context,
        )

        print("GESTALTWANDLER GW-011 – QUALIFICATION AUTHORITY")
        print()
        print(f"Goal: {goal.primary_outcome}")
        print(f"Frozen GW-008 status: {base.status.upper()}")
        for gap in base.gaps:
            print(f"GW-008 gap: {gap.requirement_id} -> {gap.reason}")
        print(f"Authority status: {result.status.upper()}")
        print(f"Execution profile: {context.execution_profile}")
        print(f"Qualification scope: {context.qualification_scope.workload_class} / {context.qualification_scope.environment_class}")
        print(f"Authority policy SHA-256: {policy.sha256}")
        print(f"Authority store SHA-256: {store.sha256}")
        print(f"Revocation registry SHA-256: {revocations.sha256}")
        for item in result.satisfied:
            print(f"Satisfied: {item.requirement_id}")
            print(f"Capabilities: {', '.join(item.compatible_capabilities)}")
            if item.grant_fingerprints:
                print(f"Authority grants: {', '.join(item.grant_fingerprints)}")
        for gap in result.unresolved_gaps:
            print(f"Unresolved: {gap.requirement_id} ({gap.base_reason})")
            for decision in gap.candidate_decisions:
                print(f"  {decision.capability_id}: {'AUTHORIZED' if decision.authorized else 'BLOCKED'}")
                for reason in decision.reasons:
                    print(f"    - {reason}")
                if decision.requalification_required:
                    print("    - requalification_required=true")
        print(f"Fingerprint: {result.fingerprint}")

        if args.output is not None:
            write_json(result, args.output)
            print(f"Written: {args.output}")
        return 0 if result.status == "satisfied" else 2
    except (QualificationAuthorityError, ValueError, OSError) as exc:
        print(f"QUALIFICATION AUTHORITY BLOCKED: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
