from __future__ import annotations

import argparse
from pathlib import Path

from .recovery import RecoveryMissionRuntime, write_recovery_result


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Gestaltwandler GW-016 Recovery / Hysteresis")
    p.add_argument("--project-root", default=".")
    p.add_argument("--artifact", help="Precompiled GW-015/GW-016 mission .gwdna artifact")
    p.add_argument("--output", default="data/recovery/real_recovery_runtime.json")
    return p


def main() -> int:
    args = build_parser().parse_args()
    root = Path(args.project_root).resolve()
    result = RecoveryMissionRuntime(root, compact_artifact=args.artifact).run()
    output = Path(args.output)
    if not output.is_absolute():
        output = root / output
    output.parent.mkdir(parents=True, exist_ok=True)
    write_recovery_result(result, output)
    print("GESTALTWANDLER GW-016 – RECOVERY / HYSTERESIS")
    for c in result.cycles:
        extra = ""
        if c.degradation_event is not None:
            extra += f" | down={c.degradation_event.source_level}->{c.degradation_event.target_level}"
        if c.recovery_event is not None:
            extra += f" | up={c.recovery_event.source_level}->{c.recovery_event.target_level}"
        elif c.recovery_assessment is not None:
            extra += f" | recovery_wait={c.recovery_assessment.reason}"
        print(f"Cycle {c.cycle}: {c.selected_analysis} | state={c.receipt['cycles_completed']}" + extra)
    print(f"Decision fingerprint: {result.decision_fingerprint}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
