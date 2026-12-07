from __future__ import annotations

import argparse
import json
from pathlib import Path

from .source_attestation import SourceAttestedObservationRuntime


def main() -> int:
    parser = argparse.ArgumentParser(
        description="GESTALTWANDLER GW-028 Observer Source Authenticity / Attestation Authority"
    )
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--output")
    parser.add_argument("--no-process-observation", action="store_true")
    args = parser.parse_args()
    runtime = SourceAttestedObservationRuntime(Path(args.project_root))
    result = runtime.run(observe_processes=not args.no_process_observation)
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
