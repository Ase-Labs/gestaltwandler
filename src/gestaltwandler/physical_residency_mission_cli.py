from __future__ import annotations

import argparse
import json
from pathlib import Path

from .physical_residency_mission import PhysicalResidencyMissionRuntime


def run_reference(project_root: str | Path, *, observe_processes: bool = True) -> dict:
    return PhysicalResidencyMissionRuntime(project_root).run(observe_processes=observe_processes)


def main() -> None:
    parser = argparse.ArgumentParser(description="GW-024 Physical Residency Mission Runtime")
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--output")
    parser.add_argument("--no-process-observe", action="store_true")
    args = parser.parse_args()
    result = run_reference(args.project_root, observe_processes=not args.no_process_observe)
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()
