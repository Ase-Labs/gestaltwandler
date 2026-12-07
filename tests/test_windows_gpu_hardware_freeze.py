from __future__ import annotations

import json
from pathlib import Path

from gestaltwandler.windows_gpu_evidence import validate_windows_gpu_evidence

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "data" / "windows_gpu" / "windows_gpu_evidence.json"
VALIDATION = ROOT / "data" / "windows_gpu" / "windows_gpu_validation.json"


def test_gw019_frozen_real_windows_gpu_evidence_is_valid_and_complete():
    result = validate_windows_gpu_evidence(EVIDENCE)
    assert result["valid"] is True
    assert result["distinct_runs"] == 5
    assert result["gpu_count"] == 2
    assert result["base_decision_fingerprint"] == "d29a0005d9458578121ab55ca0eb5452a66af72dbf4c195a05db3bf61b536b7a"

    raw = json.loads(EVIDENCE.read_text(encoding="utf-8"))
    assert raw["status"] == "REAL_WINDOWS_GPU_HARDWARE_EVIDENCE"
    assert raw["hardware_identity"]["os_system"] == "Windows"
    assert raw["hardware_identity"]["nvidia_driver_version"] == "581.42"
    assert raw["hardware_identity"]["nvidia_cuda_version_reported"] == "13.0"
    assert len(raw["hardware_identity"]["gpus"]) == 2
    assert all(gpu["name"] == "Quadro RTX 6000" for gpu in raw["hardware_identity"]["gpus"])
    assert all(gpu["total_vram_mib"] == 24576 for gpu in raw["hardware_identity"]["gpus"])

    # v0.19.0's real-gate defect must be impossible in the frozen evidence.
    for run in raw["runs"]:
        evidence = run["raw_resource_evidence"]
        for item in [*evidence["cycles"], *evidence["transitions"]]:
            measurement = item["measurement"]
            assert measurement["rss_before_bytes"] is not None
            assert measurement["rss_after_bytes"] is not None
            assert measurement["sampled_peak_rss_bytes"] is not None

    # WDDM process VRAM remains unavailable rather than being fabricated as zero.
    assert all(profile["process_attribution_available"] is False for profile in raw["gpu_profiles"])
    assert all(profile["process_used_vram_mib"] is None for profile in raw["gpu_profiles"])

    local_validation = json.loads(VALIDATION.read_text(encoding="utf-8"))
    assert local_validation["valid"] is True
    assert local_validation["evidence_fingerprint"] == raw["evidence_fingerprint"]
