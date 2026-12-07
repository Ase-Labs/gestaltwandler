from __future__ import annotations

import argparse
import json
from pathlib import Path

from .capability_isolation import validate_isolation_evidence


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate GW-020 isolation evidence")
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--minimum-distinct-runs", type=int, default=5)
    parser.add_argument("--expected-hardware-identity")
    parser.add_argument("--require-windows-working-set", action="store_true")
    parser.add_argument("--require-fresh-process-proof", action="store_true")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    evidence = json.loads(Path(args.evidence).read_text(encoding="utf-8"))
    result = validate_isolation_evidence(
        evidence,
        minimum_distinct_runs=args.minimum_distinct_runs,
        expected_hardware_identity_sha256=args.expected_hardware_identity,
        require_windows_working_set=args.require_windows_working_set,
        require_fresh_process_proof=args.require_fresh_process_proof,
    )
    Path(args.output).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("GW020_ISOLATION_EVIDENCE_VALID")
    print(f"Scope: {result['scope_sha256']}")
    print(f"Structural fingerprint: {result['structure_fingerprint']}")
    print(f"Evidence fingerprint: {result['evidence_fingerprint']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
