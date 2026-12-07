from __future__ import annotations

import argparse
from pathlib import Path

from .resource_evidence import ResourceTransitionEvidenceRuntime, write_resource_evidence


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Gestaltwandler GW-017 Resource & Transition Evidence")
    p.add_argument("--project-root", default=".")
    p.add_argument("--artifact", help="Precompiled GW-015/GW-016 mission .gwdna artifact")
    p.add_argument("--output", default="data/evidence/resource_transition_evidence.json")
    p.add_argument("--sampling-interval-us", type=int, default=500)
    return p


def main() -> int:
    args = build_parser().parse_args()
    root = Path(args.project_root).resolve()
    result = ResourceTransitionEvidenceRuntime(
        root,
        compact_artifact=args.artifact,
        sampling_interval_us=args.sampling_interval_us,
    ).run()
    output = Path(args.output)
    if not output.is_absolute():
        output = root / output
    output.parent.mkdir(parents=True, exist_ok=True)
    write_resource_evidence(result, output)
    print("GESTALTWANDLER GW-017 – RESOURCE & TRANSITION EVIDENCE")
    print(f"Cycles observed: {len(result.cycles)}")
    print(f"State transitions observed: {len(result.transitions)}")
    peaks = [c["measurement"]["sampled_peak_rss_bytes"] for c in result.cycles]
    peaks = [x for x in peaks if x is not None]
    if peaks:
        print(f"Observed process RSS peak: {max(peaks)} bytes")
    print(f"Structural fingerprint: {result.structural_fingerprint}")
    print(f"Evidence fingerprint: {result.evidence_fingerprint}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
