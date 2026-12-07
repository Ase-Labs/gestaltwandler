from __future__ import annotations

import argparse
from pathlib import Path

from .edge import EdgeDemonstrator, write_edge_result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="GESTALTWANDLER GW-014 – Edge Demonstrator")
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = args.project_root.resolve()
    result = EdgeDemonstrator(root).run()
    output = args.output or root / "data" / "edge" / "real_edge_runtime.json"
    write_edge_result(result, output)
    print("GESTALTWANDLER GW-014 – EDGE DEMONSTRATOR")
    print()
    for label, run in (("HIGH", result.high), ("LOW", result.low)):
        p = run.profile
        print(
            f"{label}: {p.ram_budget_mb:.0f} MB RAM | CPU {p.cpu_budget_units:g} | "
            f"Storage {p.storage_budget_mb:.0f} MB | Energy {p.energy_budget_j:g} J | "
            f"GPU={p.gpu_available} | offline={p.offline_required}"
        )
        print(f"  Selected: {run.selection.selected_capability}")
        print(f"  Mode: {run.receipt['mode']} | quality={run.receipt['quality']:.2f}")
        print(f"  Materialized: {len(run.materialized_after_execution)} / {result.compact_capability_count}")
    print()
    print(f"Decision fingerprint: {result.decision_fingerprint}")
    print(f"Written: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
