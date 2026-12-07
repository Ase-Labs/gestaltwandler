from __future__ import annotations

import argparse
import json
from pathlib import Path

from .windows_cng_provider import CngAuthorizedSourceRuntime, WindowsCngProvisioningPolicy, validate_windows_gate_result


def main() -> int:
    parser = argparse.ArgumentParser(description="Run GW-030 CNG authorization reference/hardware gate")
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--mode", choices=["reference_emulator", "windows_cng"], default="reference_emulator")
    parser.add_argument("--output", default="data/windows_cng/real_cng_contract_reference.json")
    parser.add_argument("--validation-output", default="data/windows_cng/windows_cng_gate_validation.json")
    parser.add_argument("--no-process-observation", action="store_true")
    args = parser.parse_args()
    root = Path(args.project_root).resolve()
    runtime = CngAuthorizedSourceRuntime(root, mode=args.mode)
    try:
        result = runtime.run(observe_processes=not args.no_process_observation)
    finally:
        runtime.close()
    output = Path(args.output)
    if not output.is_absolute():
        output = root / output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    validation = None
    if args.mode == "windows_cng":
        policy = WindowsCngProvisioningPolicy.from_yaml(root / "config" / "windows_cng" / "policy.yaml")
        validation = validate_windows_gate_result(result, policy=policy)
        vp = Path(args.validation_output)
        if not vp.is_absolute():
            vp = root / vp
        vp.parent.mkdir(parents=True, exist_ok=True)
        vp.write_text(json.dumps(validation, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "schema": result["schema"],
        "mode": result["mode"],
        "cng_policy_fingerprint": result["cng_policy_fingerprint"],
        "cng_binding_fingerprint": result["cng_binding_fingerprint"],
        "cng_authorization_count": len(result["cng_authorization_receipts"]),
        "structural_fingerprint": result["structural_fingerprint"],
        "reference_fingerprint": result["reference_fingerprint"],
        "windows_gate_valid": None if validation is None else validation["valid"],
        "output": str(output),
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
