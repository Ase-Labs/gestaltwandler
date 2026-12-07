from __future__ import annotations

import argparse
from pathlib import Path
import sys

from .bootstrap import load_registry
from .capability_gap import RequirementCatalogSpec
from .genesis import (
    CapabilityAssimilator,
    GenesisError,
    GenesisPlanner,
    GenesisQualifier,
    ReferenceTerrainGenesisBackend,
    load_verified_gap,
    verify_gap_context,
    write_json,
)
from .goal_model import GoalModel
from .situation_model import SituationModel


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="GESTALTWANDLER GW-009 – Capability Genesis")
    parser.add_argument("--gap", required=True)
    parser.add_argument("--goal", required=True)
    parser.add_argument("--situation", required=True)
    parser.add_argument("--registry", action="append", required=True)
    parser.add_argument("--requirements", required=True)
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--requirement")
    parser.add_argument("--output-dir", default="data/genesis")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        gap = load_verified_gap(args.gap)
        goal = GoalModel.from_yaml(args.goal)
        situation = SituationModel.from_yaml(args.situation)
        catalog = RequirementCatalogSpec.from_yaml(args.requirements)
        registry = load_registry(*args.registry)
        verify_gap_context(gap, goal=goal, situation=situation, registry=registry, catalog=catalog)

        specification, work_order = GenesisPlanner().plan(gap, requirement_id=args.requirement)
        candidate = ReferenceTerrainGenesisBackend().materialize(
            specification,
            work_order,
            project_root=Path(args.project_root),
        )
        candidate = GenesisQualifier().qualify(candidate)
        receipt = CapabilityAssimilator().assimilate(
            candidate,
            gap=gap,
            registry=registry,
            goal=goal,
            situation=situation,
            catalog=catalog,
        )

        output_dir = Path(args.output_dir)
        write_json(specification, output_dir / "genesis_specification.json")
        write_json(work_order, output_dir / "genesis_work_order.json")
        write_json(candidate.qualification, output_dir / "qualification_evidence.json")
        write_json(receipt, output_dir / "assimilation_receipt.json")

        print("GESTALTWANDLER GW-009 – CAPABILITY GENESIS")
        print()
        print(f"Gap: {gap.fingerprint}")
        print("Genesis eligible: True")
        print(f"Requirement: {specification.requirement_id}")
        print(f"Candidate: {candidate.package.meta.id}")
        print(f"Specification: {specification.fingerprint}")
        print(f"Measured quality: {candidate.qualification.measured_quality:.3f}")
        print(f"Required quality: {candidate.qualification.required_quality}")
        print("Offline constraint (closed-world profile): PASS" if candidate.qualification.offline_constraint_verified else "Offline constraint (closed-world profile): FAIL")
        print("CPU-only constraint (closed-world profile): PASS" if candidate.qualification.cpu_only_constraint_verified else "CPU-only constraint (closed-world profile): FAIL")
        print("Isolation: PASS")
        print("Assimilation: ACCEPTED")
        print(f"Registry before: {receipt.registry_before_sha256}")
        print(f"Registry after:  {receipt.registry_after_sha256}")
        print(f"Original no_provider gap closed: {receipt.original_gap_closed}")
        if receipt.post_analysis_gap_reason:
            print(f"GW-008 post-analysis: {receipt.post_analysis_gap_reason}")
        else:
            print("GW-008 post-analysis: satisfied")
        print(f"Receipt: {receipt.fingerprint}")
        return 0
    except GenesisError as exc:
        print(f"GENESIS BLOCKED: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
