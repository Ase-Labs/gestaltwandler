from __future__ import annotations

import argparse
from pathlib import Path

from .robotics import RoboticsDemonstrator, write_robotics_result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="GESTALTWANDLER GW-013 – Robotics Demonstrator"
    )
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = args.project_root.resolve()
    result = RoboticsDemonstrator(root).run()
    output = args.output or root / "data" / "robotics" / "real_robotics_runtime.json"
    write_robotics_result(result, output)

    print("GESTALTWANDLER GW-013 – ROBOTICS DEMONSTRATOR")
    print()
    print(f"Terrain preflight: {result.terrain_preflight.base_gap_reason} -> Genesis -> {result.terrain_preflight.authority_status.upper()}")
    print(f"Compact DNA: {result.compact_capability_count} capabilities")
    print(f"Materialized before metadata search: {result.compact_materialized_initial}")
    print(f"Materialized after metadata search: {result.compact_materialized_after_metadata_lookup}")
    for cycle in result.cycles:
        receipt = cycle.motor_receipt
        suffix = []
        if cycle.fallback_trigger:
            suffix.append(f"fallback={cycle.fallback_trigger}")
        if cycle.reconfiguration_event:
            suffix.append("situation_morph")
        if cycle.state_migration_event:
            suffix.append("state_migrated")
        if cycle.degradation_event:
            suffix.append(f"degrade={cycle.degradation_event.target_level}")
        detail = " | " + ", ".join(suffix) if suffix else ""
        print(
            f"Cycle {cycle.cycle}: {cycle.situation.name} -> {cycle.navigation_capability} -> "
            f"{receipt['action']} {receipt['speed_mps']:.2f} m/s via {receipt['sensor']}{detail}"
        )
    print(f"Experience records: {result.experience_records}")
    print(f"Final materialized: {len(result.materialized_final)} / {result.compact_capability_count}")
    print(f"Decision fingerprint: {result.decision_fingerprint}")
    print(f"Written: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
