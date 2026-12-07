from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path

import pytest

from gestaltwandler.experience import canonical_sha256
from gestaltwandler.resource_evidence import ResourceTransitionEvidenceResult, ResourceTransitionEvidenceRuntime
from gestaltwandler.windows_gpu_evidence import (
    GpuHardwareIdentity,
    GpuSnapshot,
    NvidiaSmiWindowsProbe,
    WindowsGpuEvidenceBundle,
    WindowsGpuEvidenceHarness,
    WindowsGpuHardwareIdentity,
    WindowsGpuMeasurementProfile,
    _assert_windows_working_set_evidence,
    _parse_csv_rows,
    validate_windows_gpu_evidence,
    write_windows_gpu_evidence,
)


ROOT = Path(__file__).resolve().parents[1]


class FakeProbe:
    def __init__(self, *, process_gpu1: bool = False) -> None:
        self.count = 0
        self.process_gpu1 = process_gpu1
        self.identity = WindowsGpuHardwareIdentity(
            os_system="Windows",
            os_release="11",
            os_version="10.0.26200",
            windows_build="10.0.26200 build 26200",
            machine_architecture="AMD64",
            cpu_model="Intel Xeon Gold 6134 + Intel Xeon Gold 6134",
            logical_cpu_count=32,
            total_physical_ram_bytes=256 * 1024**3,
            nvidia_driver_version="581.42",
            nvidia_cuda_version_reported="13.0",
            gpus=(
                GpuHardwareIdentity(index=0, uuid="GPU-AAAA", name="Quadro RTX 6000", pci_bus_id="00000000:17:00.0", total_vram_mib=24576),
                GpuHardwareIdentity(index=1, uuid="GPU-BBBB", name="Quadro RTX 6000", pci_bus_id="00000000:65:00.0", total_vram_mib=24576),
            ),
        )

    def collect_identity(self):
        return self.identity

    def sample_gpu_memory(self, pid: int):
        self.count += 1
        return (
            GpuSnapshot(0, "GPU-AAAA", 24576, 1800 + self.count, 22776 - self.count, 64),
            GpuSnapshot(1, "GPU-BBBB", 24576, 900 + self.count, 23676 - self.count, 32 if self.process_gpu1 else None),
        )


def _windows_evidence_variants(count: int = 5):
    base = ResourceTransitionEvidenceRuntime(ROOT).run()
    results = []
    for n in range(count):
        profile = replace(
            base.measurement_profile,
            ram_metric="process_working_set_sampled_win32_v1",
            platform_system="Windows",
            platform_machine="AMD64",
            python_version="3.13.13",
        )
        cycles = [dict(item) for item in base.cycles]
        first = dict(cycles[0])
        measurement = dict(first["measurement"])
        measurement["wall_time_ns"] += n + 1
        first["measurement"] = measurement
        cycles[0] = first
        provisional = ResourceTransitionEvidenceResult(
            schema=base.schema,
            base_runtime=base.base_runtime,
            measurement_profile=profile,
            cycles=tuple(cycles),
            transitions=base.transitions,
            structural_fingerprint="",
            evidence_fingerprint="",
        )
        structural = canonical_sha256(provisional.structure_payload())
        with_structure = replace(provisional, structural_fingerprint=structural)
        payload = with_structure.to_dict()
        payload.pop("structural_fingerprint", None)
        payload.pop("evidence_fingerprint", None)
        evidence = canonical_sha256(payload)
        results.append(replace(with_structure, evidence_fingerprint=evidence))
    return results


class SequenceFactory:
    def __init__(self, values):
        self.values = list(values)
        self.index = 0

    def __call__(self):
        value = self.values[self.index % len(self.values)]
        self.index += 1
        return value


@pytest.fixture(scope="module")
def bundle():
    evidence = _windows_evidence_variants(5)
    return WindowsGpuEvidenceHarness(
        ROOT,
        runs=5,
        gpu_sampling_interval_ms=20,
        probe=FakeProbe(),
        evidence_factory=SequenceFactory(evidence),
    ).run()


def test_gw019_real_probe_refuses_non_windows():
    if __import__("sys").platform == "win32":
        pytest.skip("reference CI is not Windows")
    with pytest.raises(RuntimeError, match="must run on Windows"):
        NvidiaSmiWindowsProbe.ensure_windows()


def test_gw019_hardware_identity_binds_exact_gpu_uuid_and_driver(bundle):
    assert bundle.hardware_identity.nvidia_driver_version == "581.42"
    assert len(bundle.hardware_identity.gpus) == 2
    original = bundle.hardware_identity_sha256
    changed_gpu = bundle.hardware_identity.gpus[0].model_copy(update={"uuid": "GPU-CHANGED"})
    changed = bundle.hardware_identity.model_copy(update={"gpus": (changed_gpu, bundle.hardware_identity.gpus[1])})
    assert changed.fingerprint != original


def test_gw019_scope_binds_hardware_and_measurement_profile(bundle):
    assert bundle.scope.hardware_identity_sha256 == bundle.hardware_identity_sha256
    assert bundle.scope.measurement_profile_sha256 == bundle.measurement_profile_sha256
    assert bundle.scope.source_mission_id == "edge.recovery.reference.v1"
    assert bundle.authority["class"] == "hardware_observational_non_authoritative"
    assert not bundle.authority["may_replace_ram_peak_mb"]
    assert not bundle.authority["may_claim_gpu_kernel_execution"]


def test_gw019_process_evidence_is_windows_scoped(bundle):
    assert bundle.distinct_runs == 5
    assert all(run.raw_resource_evidence["measurement_profile"]["platform_system"] == "Windows" for run in bundle.runs)
    assert all(
        run.raw_resource_evidence["measurement_profile"]["ram_metric"] == "process_working_set_sampled_win32_v1"
        for run in bundle.runs
    )


def test_gw019_gpu_profiles_keep_process_vram_unavailable_distinct_from_zero(bundle):
    gpu0, gpu1 = bundle.gpu_profiles
    assert gpu0.process_attribution_available
    assert gpu0.process_used_vram_mib is not None
    assert not gpu1.process_attribution_available
    assert gpu1.process_used_vram_mib is None


def test_gw019_gpu_profile_is_exact_device_identity_bound(bundle):
    for profile in bundle.gpu_profiles:
        assert profile.distinct_runs == 5
        assert profile.observations >= 5
        assert len(profile.profile_structure_fingerprint) == 64
        assert len(profile.profile_evidence_fingerprint) == 64
        assert profile.device_used_vram_mib.minimum <= profile.device_used_vram_mib.p95 <= profile.device_used_vram_mib.maximum


def test_gw019_bundle_roundtrip_and_integrity_validation(bundle, tmp_path):
    path = tmp_path / "evidence.json"
    write_windows_gpu_evidence(bundle, path)
    result = validate_windows_gpu_evidence(path)
    assert result["valid"]
    assert result["gpu_count"] == 2
    assert result["distinct_runs"] == 5
    assert result["base_decision_fingerprint"] == "d29a0005d9458578121ab55ca0eb5452a66af72dbf4c195a05db3bf61b536b7a"


def test_gw019_tampered_hardware_identity_is_rejected(bundle, tmp_path):
    raw = bundle.model_dump(mode="json")
    raw["hardware_identity"]["nvidia_driver_version"] = "999.99"
    path = tmp_path / "tampered.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(Exception, match="hardware identity fingerprint mismatch"):
        validate_windows_gpu_evidence(path)


def test_gw019_tampered_evidence_fingerprint_is_rejected(bundle, tmp_path):
    raw = bundle.model_dump(mode="json")
    raw["evidence_fingerprint"] = "0" * 64
    path = tmp_path / "tampered_evidence.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="evidence fingerprint mismatch"):
        validate_windows_gpu_evidence(path)


def test_gw019_measurement_profile_is_explicitly_non_authoritative():
    profile = WindowsGpuMeasurementProfile(gpu_sampling_interval_ms=50)
    assert profile.authority == "observational_non_authoritative"
    assert "whole_python_process" in profile.process_memory_scope
    assert "WDDM" in profile.gpu_process_attribution_semantics


def test_gw019_nvidia_smi_csv_parser_preserves_fields():
    rows = _parse_csv_rows(
        '0, GPU-A, Quadro RTX 6000, 00000000:17:00.0, 24576, 581.42\n'
        '1, GPU-B, Quadro RTX 6000, 00000000:65:00.0, 24576, 581.42\n',
        6,
    )
    assert rows[0][2] == "Quadro RTX 6000"
    assert rows[1][4] == "24576"


def test_gw019_rejects_non_windows_process_evidence():
    base = ResourceTransitionEvidenceRuntime(ROOT).run()
    with pytest.raises(RuntimeError, match="non-Windows process evidence"):
        WindowsGpuEvidenceHarness(
            ROOT,
            runs=3,
            probe=FakeProbe(),
            evidence_factory=lambda: base,
            gpu_sampling_interval_ms=20,
        ).run()


def test_gw019_workstation_gate_script_is_shipped():
    script = ROOT / "tools" / "GW019_Run_Windows_GPU_Evidence.ps1"
    text = script.read_text(encoding="utf-8")
    assert "GW019_HARDWARE_GATE_COMPLETE" in text
    assert "windows_gpu_evidence_cli collect" in text
    assert "windows_gpu_evidence_cli validate" in text
    assert "GW019_WINDOWS_GPU_EVIDENCE_RETURN.zip" in text


def test_gw019_windows_working_set_contract_accepts_complete_measurements():
    evidence = _windows_evidence_variants(1)[0]
    _assert_windows_working_set_evidence(evidence.to_dict())


def test_gw019_windows_working_set_contract_rejects_missing_measurements():
    evidence = _windows_evidence_variants(1)[0]
    raw = evidence.to_dict()
    raw["cycles"][0]["measurement"]["rss_before_bytes"] = None
    with pytest.raises(RuntimeError, match="Working Set evidence is incomplete"):
        _assert_windows_working_set_evidence(raw)
