from __future__ import annotations

import argparse
import json
from pathlib import Path

from .windows_gpu_evidence import (
    WindowsGpuEvidenceHarness,
    validate_windows_gpu_evidence,
    write_windows_gpu_evidence,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="GW-019 Windows / GPU Hardware Evidence Scope")
    sub = parser.add_subparsers(dest="command", required=True)

    collect = sub.add_parser("collect", help="Collect real Windows/NVIDIA workstation evidence")
    collect.add_argument("--project-root", default=".")
    collect.add_argument("--runs", type=int, default=5)
    collect.add_argument("--process-sampling-interval-us", type=int, default=500)
    collect.add_argument("--gpu-sampling-interval-ms", type=int, default=50)
    collect.add_argument("--output", default="data/windows_gpu/windows_gpu_evidence.json")

    validate = sub.add_parser("validate", help="Validate a returned GW-019 evidence artifact")
    validate.add_argument("--input", required=True)
    validate.add_argument("--output")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "collect":
        root = Path(args.project_root).resolve()
        output = Path(args.output)
        if not output.is_absolute():
            output = root / output
        bundle = WindowsGpuEvidenceHarness(
            root,
            runs=args.runs,
            process_sampling_interval_us=args.process_sampling_interval_us,
            gpu_sampling_interval_ms=args.gpu_sampling_interval_ms,
        ).run()
        write_windows_gpu_evidence(bundle, output)
        print("GESTALTWANDLER GW-019 – WINDOWS / GPU HARDWARE EVIDENCE")
        print(f"Hardware identity: {bundle.hardware_identity_sha256}")
        print(f"Measurement profile: {bundle.measurement_profile_sha256}")
        print(f"Scope: {bundle.scope_sha256}")
        print(f"Distinct runs: {bundle.distinct_runs}/{bundle.runs_requested}")
        print(f"GPUs: {len(bundle.hardware_identity.gpus)}")
        for gpu in bundle.gpu_profiles:
            proc = "available" if gpu.process_attribution_available else "unavailable/WDDM-dependent"
            print(
                f"GPU {gpu.gpu.index}: {gpu.gpu.name} | {gpu.gpu.total_vram_mib} MiB | "
                f"device VRAM p95={gpu.device_used_vram_mib.p95} MiB | process VRAM={proc}"
            )
        print(f"Structural fingerprint: {bundle.structural_fingerprint}")
        print(f"Evidence fingerprint: {bundle.evidence_fingerprint}")
        print(f"OUTPUT: {output}")
        return 0

    result = validate_windows_gpu_evidence(args.input)
    rendered = json.dumps(result, indent=2, sort_keys=True)
    print("GESTALTWANDLER GW-019 – EVIDENCE VALIDATION")
    print(rendered)
    if args.output:
        path = Path(args.output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(rendered + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
