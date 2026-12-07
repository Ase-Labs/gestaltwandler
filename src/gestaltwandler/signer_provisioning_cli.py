from __future__ import annotations

import argparse
import json
from pathlib import Path

from .signer_provisioning import TrustProvisionedSourceRuntime


def main() -> int:
    parser = argparse.ArgumentParser(description="Run GW-029 external signer / trust-root provisioning reference")
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--output", default="data/signer_provisioning/real_external_signer_mission.json")
    parser.add_argument("--no-process-observation", action="store_true")
    args = parser.parse_args()
    root = Path(args.project_root).resolve()
    runtime = TrustProvisionedSourceRuntime(root)
    try:
        result = runtime.run(observe_processes=not args.no_process_observation)
    finally:
        runtime.close()
    output = Path(args.output)
    if not output.is_absolute():
        output = root / output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "schema": result["schema"],
        "structural_fingerprint": result["structural_fingerprint"],
        "reference_fingerprint": result["reference_fingerprint"],
        "provider_id": result["active_provider_session"]["provider_id"],
        "signer_worker_pid": result["active_provider_session"]["worker_pid"],
        "signing_operation_count": len(result["signing_operation_receipts"]),
        "output": str(output),
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
