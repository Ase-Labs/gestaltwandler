from __future__ import annotations

import argparse
import json
from pathlib import Path

from .mission import MissionAdaptiveRuntime, write_mission_result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Gestaltwandler GW-015 Mission Adaptive Runtime")
    parser.add_argument("--project-root", default=".")
    parser.add_argument(
        "--artifact",
        help="Use a precompiled .gwdna deployment artifact; Capability YAML is not required at runtime",
    )
    parser.add_argument("--output", default="data/mission/real_mission_runtime.json")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    root = Path(args.project_root).resolve()
    result = MissionAdaptiveRuntime(root, compact_artifact=args.artifact).run()
    output = Path(args.output)
    if not output.is_absolute():
        output = root / output
    output.parent.mkdir(parents=True, exist_ok=True)
    write_mission_result(result, output)
    print("GESTALTWANDLER GW-015 – MISSION ADAPTIVE RUNTIME")
    print(f"Mission: {result.mission_id}")
    for cycle in result.cycles:
        transition = ""
        if cycle.reconfiguration_event is not None:
            transition = f" | morph={cycle.reconfiguration_event.previous_analysis}->{cycle.reconfiguration_event.new_analysis}"
        if cycle.degradation_event is not None:
            transition += f" | degradation={cycle.degradation_event.source_level}->{cycle.degradation_event.target_level}"
        print(
            f"Cycle {cycle.cycle}: {cycle.event} | {cycle.selected_analysis} | "
            f"quality={cycle.receipt['quality']:.2f} | state={cycle.receipt['cycles_completed']}" + transition
        )
    print(f"Decision fingerprint: {result.decision_fingerprint}")
    print(json.dumps({"output": str(output)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
