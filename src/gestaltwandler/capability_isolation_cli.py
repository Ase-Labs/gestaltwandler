from __future__ import annotations

import argparse
from pathlib import Path

from .capability_isolation import CapabilityIsolationHarness, write_isolation_evidence


def main() -> int:
    parser = argparse.ArgumentParser(description="GW-020 capability resource attribution evidence")
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--sampling-interval-us", type=int, default=500)
    parser.add_argument("--output", required=True)
    parser.add_argument("--hardware-evidence")
    parser.add_argument("--require-current-hardware-match", action="store_true")
    args = parser.parse_args()

    result = CapabilityIsolationHarness(
        args.project_root,
        runs=args.runs,
        sampling_interval_us=args.sampling_interval_us,
        hardware_evidence_path=args.hardware_evidence,
        require_current_hardware_match=args.require_current_hardware_match,
    ).run_reference()
    write_isolation_evidence(result, args.output)

    profiles = result["profiles"]
    print("GESTALTWANDLER GW-020 – CAPABILITY RESOURCE ATTRIBUTION")
    print(f"Distinct fresh-process runs per structure: {args.runs}")
    print(f"Capability profiles: {len(profiles['capability_profiles'])}")
    print(f"Transition profiles: {len(profiles['transition_profiles'])}")
    print(f"Measurement profile: {profiles['measurement_profile_fingerprint']}")
    print(f"Scope: {result['scope']['scope_sha256']}")
    if result["scope"]["hardware_identity_sha256"]:
        print(f"Hardware identity: {result['scope']['hardware_identity_sha256']}")
    print(f"Structural fingerprint: {result['structure_fingerprint']}")
    print(f"Evidence fingerprint: {result['evidence_fingerprint']}")
    print("Authority: observational_non_authoritative")
    print(f"Output: {Path(args.output).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
