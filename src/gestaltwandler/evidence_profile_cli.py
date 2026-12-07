from __future__ import annotations

import argparse
from pathlib import Path

from .evidence_profiles import GW018EvidenceProfileRuntime, write_gw018_demo


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="GW-018 Evidence Profiles / Planning Calibration Contract")
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--sampling-interval-us", type=int, default=500)
    parser.add_argument("--raw-output-dir", default="data/evidence_profiles/runs")
    parser.add_argument("--output", default="data/evidence_profiles/observed_profiles.json")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.project_root).resolve()
    output = Path(args.output)
    if not output.is_absolute():
        output = root / output
    raw = Path(args.raw_output_dir)
    if not raw.is_absolute():
        raw = root / raw
    result = GW018EvidenceProfileRuntime(
        root,
        runs=args.runs,
        sampling_interval_us=args.sampling_interval_us,
    ).run(raw_output_dir=raw)
    write_gw018_demo(result, output)
    print("GESTALTWANDLER GW-018 – EVIDENCE PROFILES / CALIBRATION CONTRACT")
    print(f"Evidence inputs: {result.profiles.run_count}")
    print(f"Distinct evidence runs: {result.profiles.distinct_run_count}")
    print(f"Runtime profiles: {len(result.profiles.runtime_profiles)}")
    print(f"Transition profiles: {len(result.profiles.transition_profiles)}")
    print(f"Scope SHA-256: {result.profiles.scope_sha256}")
    print(f"Profile structure: {result.profiles.structure_fingerprint}")
    print(f"Contract: {result.contract.fingerprint}")
    print(f"Decision: {result.decision_fingerprint}")
    for decision in result.decisions:
        status = "ALLOW" if decision.authorized else "BLOCK"
        print(f"{status}: {decision.source_metric} -> {decision.target_dimension} ({decision.authority})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
