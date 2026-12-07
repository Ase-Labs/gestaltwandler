from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import csv
import io
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import threading
from time import perf_counter_ns, sleep
from typing import Callable, Protocol, Sequence

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .evidence_profiles import Distribution
from .experience import canonical_sha256
from .resource_evidence import ResourceTransitionEvidenceResult, ResourceTransitionEvidenceRuntime


HARDWARE_IDENTITY_SCHEMA = "gestaltwandler.windows_gpu_hardware_identity.v1"
MEASUREMENT_PROFILE_SCHEMA = "gestaltwandler.windows_gpu_measurement_profile.v1"
HARDWARE_SCOPE_SCHEMA = "gestaltwandler.windows_gpu_hardware_evidence_scope.v1"
GPU_PROFILE_SCHEMA = "gestaltwandler.windows_gpu_observed_profile.v1"
RUN_SCHEMA = "gestaltwandler.windows_gpu_hardware_evidence_run.v1"
BUNDLE_SCHEMA = "gestaltwandler.windows_gpu_hardware_evidence_bundle.v1"
VALIDATION_SCHEMA = "gestaltwandler.windows_gpu_evidence_validation.v1"


def _nearest_rank(values: Sequence[int], percentile: float) -> int:
    if not values:
        raise ValueError("Cannot calculate percentile of empty hardware evidence")
    ordered = sorted(int(v) for v in values)
    index = max(0, min(len(ordered) - 1, ((len(ordered) * int(percentile * 100) + 99) // 100) - 1))
    return ordered[index]


def _distribution(values: Sequence[int | None]) -> Distribution | None:
    clean = [int(v) for v in values if v is not None]
    if not clean:
        return None
    return Distribution(
        count=len(clean),
        minimum=min(clean),
        p50=_nearest_rank(clean, 0.50),
        p95=_nearest_rank(clean, 0.95),
        maximum=max(clean),
    )


def _run(command: Sequence[str], *, timeout: int = 20) -> str:
    result = subprocess.run(
        list(command),
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    return result.stdout.strip()


def _parse_csv_rows(text: str, expected_columns: int) -> list[list[str]]:
    rows: list[list[str]] = []
    for raw in csv.reader(io.StringIO(text)):
        if not raw:
            continue
        row = [item.strip() for item in raw]
        if len(row) != expected_columns:
            raise ValueError(f"Unexpected nvidia-smi CSV width: expected {expected_columns}, got {len(row)}")
        rows.append(row)
    return rows


def _parse_mib(value: str) -> int | None:
    cleaned = value.strip()
    if not cleaned or cleaned.upper() in {"N/A", "[N/A]", "NOT SUPPORTED"}:
        return None
    cleaned = re.sub(r"\s*MiB$", "", cleaned, flags=re.IGNORECASE)
    try:
        return int(float(cleaned))
    except ValueError:
        return None


def _assert_windows_working_set_evidence(raw_evidence: dict) -> None:
    """Reject a Windows evidence run that claims Working-Set measurement but contains gaps.

    GW-019 v0.19.0 exposed this failure on the real workstation: the measurement
    profile correctly named the Win32 Working Set metric while every RSS field was
    null.  A hardware gate must fail closed rather than certify missing mandatory
    process-memory evidence.
    """
    profile = raw_evidence.get("measurement_profile", {})
    if str(profile.get("platform_system", "")).lower() != "windows":
        return
    if profile.get("ram_metric") != "process_working_set_sampled_win32_v1":
        raise RuntimeError("GW-019 Windows process evidence does not declare the required Working Set metric")

    missing: list[str] = []
    operations = [
        *(('cycle', item) for item in raw_evidence.get("cycles", [])),
        *(('transition', item) for item in raw_evidence.get("transitions", [])),
    ]
    if not operations:
        raise RuntimeError("GW-019 Windows process evidence contains no measured operations")

    required_fields = ("rss_before_bytes", "rss_after_bytes", "sampled_peak_rss_bytes")
    for kind, item in operations:
        measurement = item.get("measurement", {})
        identity = item.get("cycle", item.get("transition_index", "?"))
        for field in required_fields:
            value = measurement.get(field)
            if value is None:
                missing.append(f"{kind}:{identity}:{field}")
            elif not isinstance(value, int) or value < 0:
                raise RuntimeError(f"GW-019 invalid Windows Working Set value at {kind}:{identity}:{field}")

    if missing:
        preview = ", ".join(missing[:6])
        suffix = " ..." if len(missing) > 6 else ""
        raise RuntimeError(
            f"GW-019 Windows Working Set evidence is incomplete ({len(missing)} missing fields): {preview}{suffix}"
        )


class GpuHardwareIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int = Field(ge=0)
    uuid: str = Field(min_length=1)
    name: str = Field(min_length=1)
    pci_bus_id: str = Field(min_length=1)
    total_vram_mib: int = Field(gt=0)


class WindowsGpuHardwareIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    schema_id: str = Field(default=HARDWARE_IDENTITY_SCHEMA, alias="schema")
    os_system: str
    os_release: str
    os_version: str
    windows_build: str
    machine_architecture: str
    cpu_model: str
    logical_cpu_count: int = Field(gt=0)
    total_physical_ram_bytes: int = Field(gt=0)
    nvidia_driver_version: str
    nvidia_cuda_version_reported: str | None
    gpus: tuple[GpuHardwareIdentity, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_gpu_identity(self) -> "WindowsGpuHardwareIdentity":
        indices = [gpu.index for gpu in self.gpus]
        uuids = [gpu.uuid for gpu in self.gpus]
        if len(indices) != len(set(indices)) or len(uuids) != len(set(uuids)):
            raise ValueError("GPU indices and UUIDs must be unique")
        return self

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json"))


class WindowsGpuMeasurementProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    schema_id: str = Field(default=MEASUREMENT_PROFILE_SCHEMA, alias="schema")
    collector: str = "gestaltwandler.gw019.windows_gpu_observer.v1"
    process_cpu_metric: str = "time.process_time_ns"
    process_memory_metric: str = "win32_process_working_set_sampled_v1"
    process_memory_scope: str = "whole_python_process_not_capability_owned_memory"
    gpu_inventory_metric: str = "nvidia_smi_gpu_inventory_v1"
    gpu_memory_metric: str = "nvidia_smi_device_memory_sampled_v1"
    gpu_process_memory_metric: str = "nvidia_smi_compute_apps_used_memory_when_available_v1"
    gpu_process_attribution_semantics: str = (
        "best_effort_process_vram_from_nvidia_smi_compute_apps; Windows/WDDM may report unavailable"
    )
    gpu_sampling_interval_ms: int = Field(ge=20)
    runtime_scope: str = "frozen_gw016_recovery_mission_with_gw017_process_observer"
    observer_overhead_included: bool = True
    authority: str = "observational_non_authoritative"

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json"))


class WindowsGpuHardwareEvidenceScope(BaseModel):
    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    schema_id: str = Field(default=HARDWARE_SCOPE_SCHEMA, alias="schema")
    workload_class: str = "recovery.reference_mission.v1"
    environment_class: str = "windows11.nvidia.workstation.v1"
    source_mission_id: str
    hardware_identity_sha256: str = Field(min_length=64, max_length=64)
    measurement_profile_sha256: str = Field(min_length=64, max_length=64)

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json"))


class GpuTelemetrySample(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sample_index: int = Field(ge=0)
    monotonic_ns: int = Field(ge=0)
    gpu_index: int = Field(ge=0)
    gpu_uuid: str
    total_vram_mib: int = Field(gt=0)
    device_used_vram_mib: int = Field(ge=0)
    device_free_vram_mib: int = Field(ge=0)
    process_used_vram_mib: int | None = Field(default=None, ge=0)


class GpuObservedProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    schema_id: str = Field(default=GPU_PROFILE_SCHEMA, alias="schema")
    gpu: GpuHardwareIdentity
    distinct_runs: int = Field(ge=1)
    observations: int = Field(ge=1)
    percentile_method: str = "nearest_rank_v1"
    device_used_vram_mib: Distribution
    device_free_vram_mib: Distribution
    process_used_vram_mib: Distribution | None
    process_attribution_available: bool
    run_evidence_fingerprints: tuple[str, ...]
    profile_structure_fingerprint: str
    profile_evidence_fingerprint: str


class WindowsGpuEvidenceRun(BaseModel):
    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    schema_id: str = Field(default=RUN_SCHEMA, alias="schema")
    raw_resource_evidence: dict
    raw_resource_evidence_fingerprint: str = Field(min_length=64, max_length=64)
    raw_structural_fingerprint: str = Field(min_length=64, max_length=64)
    gpu_samples: tuple[GpuTelemetrySample, ...]
    gpu_sampling_errors: tuple[str, ...] = ()
    run_evidence_fingerprint: str = Field(min_length=64, max_length=64)


class WindowsGpuEvidenceBundle(BaseModel):
    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    schema_id: str = Field(default=BUNDLE_SCHEMA, alias="schema")
    status: str
    hardware_identity: WindowsGpuHardwareIdentity
    hardware_identity_sha256: str = Field(min_length=64, max_length=64)
    measurement_profile: WindowsGpuMeasurementProfile
    measurement_profile_sha256: str = Field(min_length=64, max_length=64)
    scope: WindowsGpuHardwareEvidenceScope
    scope_sha256: str = Field(min_length=64, max_length=64)
    base_decision_fingerprint: str = Field(min_length=64, max_length=64)
    runs_requested: int = Field(ge=1)
    distinct_runs: int = Field(ge=1)
    runs: tuple[WindowsGpuEvidenceRun, ...]
    gpu_profiles: tuple[GpuObservedProfile, ...]
    authority: dict
    structural_fingerprint: str = Field(min_length=64, max_length=64)
    evidence_fingerprint: str = Field(min_length=64, max_length=64)

    @model_validator(mode="after")
    def integrity(self) -> "WindowsGpuEvidenceBundle":
        if self.hardware_identity.fingerprint != self.hardware_identity_sha256:
            raise ValueError("GW-019 hardware identity fingerprint mismatch")
        if self.measurement_profile.fingerprint != self.measurement_profile_sha256:
            raise ValueError("GW-019 measurement profile fingerprint mismatch")
        if self.scope.fingerprint != self.scope_sha256:
            raise ValueError("GW-019 evidence scope fingerprint mismatch")
        if self.scope.hardware_identity_sha256 != self.hardware_identity_sha256:
            raise ValueError("GW-019 scope is not bound to the hardware identity")
        if self.scope.measurement_profile_sha256 != self.measurement_profile_sha256:
            raise ValueError("GW-019 scope is not bound to the measurement profile")
        return self


@dataclass(frozen=True, slots=True)
class GpuSnapshot:
    gpu_index: int
    gpu_uuid: str
    total_vram_mib: int
    device_used_vram_mib: int
    device_free_vram_mib: int
    process_used_vram_mib: int | None


class HardwareProbe(Protocol):
    def collect_identity(self) -> WindowsGpuHardwareIdentity: ...
    def sample_gpu_memory(self, pid: int) -> tuple[GpuSnapshot, ...]: ...


class NvidiaSmiWindowsProbe:
    """Windows/NVIDIA reference probe. It intentionally does not claim GPU-kernel use by Gestaltwandler."""

    def __init__(self, nvidia_smi: str = "nvidia-smi") -> None:
        self.nvidia_smi = nvidia_smi

    @staticmethod
    def ensure_windows() -> None:
        if sys.platform != "win32":
            raise RuntimeError("GW-019 real hardware collection must run on Windows (win32)")

    def _gpu_rows(self) -> list[list[str]]:
        text = _run([
            self.nvidia_smi,
            "--query-gpu=index,uuid,name,pci.bus_id,memory.total,driver_version",
            "--format=csv,noheader,nounits",
        ])
        return _parse_csv_rows(text, 6)

    def _cuda_version(self) -> str | None:
        try:
            text = _run([self.nvidia_smi])
        except Exception:
            return None
        match = re.search(r"CUDA Version:\s*([^|\s]+)", text)
        return match.group(1) if match else None

    def _cpu_model(self) -> str:
        try:
            value = _run([
                "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                "$n=(Get-CimInstance Win32_Processor | ForEach-Object {$_.Name.Trim()}); $n -join ' + '",
            ])
            if value:
                return value
        except Exception:
            pass
        return platform.processor() or "unknown"

    def _windows_build(self) -> str:
        try:
            value = _run([
                "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                "$o=Get-CimInstance Win32_OperatingSystem; \"$($o.Version) build $($o.BuildNumber)\"",
            ])
            if value:
                return value
        except Exception:
            pass
        return platform.version()

    @staticmethod
    def _total_ram() -> int:
        import ctypes

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = MEMORYSTATUSEX()
        status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            raise OSError("GlobalMemoryStatusEx failed")
        return int(status.ullTotalPhys)

    def collect_identity(self) -> WindowsGpuHardwareIdentity:
        self.ensure_windows()
        rows = self._gpu_rows()
        if not rows:
            raise RuntimeError("GW-019 requires at least one NVIDIA GPU visible to nvidia-smi")
        driver_versions = {row[5] for row in rows}
        if len(driver_versions) != 1:
            raise RuntimeError("GW-019 refuses inconsistent NVIDIA driver versions across GPUs")
        gpus = tuple(
            GpuHardwareIdentity(
                index=int(row[0]),
                uuid=row[1],
                name=row[2],
                pci_bus_id=row[3],
                total_vram_mib=int(float(row[4])),
            )
            for row in rows
        )
        return WindowsGpuHardwareIdentity(
            os_system=platform.system(),
            os_release=platform.release(),
            os_version=platform.version(),
            windows_build=self._windows_build(),
            machine_architecture=platform.machine(),
            cpu_model=self._cpu_model(),
            logical_cpu_count=os.cpu_count() or 1,
            total_physical_ram_bytes=self._total_ram(),
            nvidia_driver_version=next(iter(driver_versions)),
            nvidia_cuda_version_reported=self._cuda_version(),
            gpus=gpus,
        )

    def sample_gpu_memory(self, pid: int) -> tuple[GpuSnapshot, ...]:
        self.ensure_windows()
        gpu_text = _run([
            self.nvidia_smi,
            "--query-gpu=index,uuid,memory.total,memory.used,memory.free",
            "--format=csv,noheader,nounits",
        ])
        gpu_rows = _parse_csv_rows(gpu_text, 5)
        process_by_uuid: dict[str, int] = {}
        try:
            process_text = _run([
                self.nvidia_smi,
                "--query-compute-apps=pid,gpu_uuid,used_memory",
                "--format=csv,noheader,nounits",
            ])
            for row in _parse_csv_rows(process_text, 3):
                try:
                    row_pid = int(row[0])
                except ValueError:
                    continue
                if row_pid != pid:
                    continue
                used = _parse_mib(row[2])
                if used is not None:
                    process_by_uuid[row[1]] = process_by_uuid.get(row[1], 0) + used
        except Exception:
            # WDDM / driver combinations may not expose per-process memory.
            process_by_uuid = {}

        snapshots: list[GpuSnapshot] = []
        for row in gpu_rows:
            total = _parse_mib(row[2])
            used = _parse_mib(row[3])
            free = _parse_mib(row[4])
            if total is None or used is None or free is None:
                raise RuntimeError("GW-019 nvidia-smi returned unavailable device-level VRAM telemetry")
            snapshots.append(
                GpuSnapshot(
                    gpu_index=int(row[0]),
                    gpu_uuid=row[1],
                    total_vram_mib=total,
                    device_used_vram_mib=used,
                    device_free_vram_mib=free,
                    process_used_vram_mib=process_by_uuid.get(row[1]),
                )
            )
        return tuple(snapshots)


class _GpuSampler:
    def __init__(self, probe: HardwareProbe, *, interval_ms: int, pid: int) -> None:
        self.probe = probe
        self.interval_ms = interval_ms
        self.pid = pid
        self.samples: list[GpuTelemetrySample] = []
        self.errors: list[str] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._sample_index = 0

    def _sample_once(self) -> None:
        snapshots = self.probe.sample_gpu_memory(self.pid)
        moment = perf_counter_ns()
        for snap in snapshots:
            self.samples.append(
                GpuTelemetrySample(
                    sample_index=self._sample_index,
                    monotonic_ns=moment,
                    gpu_index=snap.gpu_index,
                    gpu_uuid=snap.gpu_uuid,
                    total_vram_mib=snap.total_vram_mib,
                    device_used_vram_mib=snap.device_used_vram_mib,
                    device_free_vram_mib=snap.device_free_vram_mib,
                    process_used_vram_mib=snap.process_used_vram_mib,
                )
            )
        self._sample_index += 1

    def start(self) -> None:
        try:
            self._sample_once()
        except Exception as exc:
            self.errors.append(f"initial sample: {type(exc).__name__}: {exc}")

        def loop() -> None:
            while not self._stop.wait(self.interval_ms / 1000.0):
                try:
                    self._sample_once()
                except Exception as exc:
                    self.errors.append(f"sample: {type(exc).__name__}: {exc}")

        self._thread = threading.Thread(target=loop, name="gw019-gpu-sampler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=max(1.0, self.interval_ms / 1000.0 * 5))
        try:
            self._sample_once()
        except Exception as exc:
            self.errors.append(f"final sample: {type(exc).__name__}: {exc}")


class WindowsGpuEvidenceHarness:
    def __init__(
        self,
        project_root: str | Path,
        *,
        runs: int = 5,
        process_sampling_interval_us: int = 500,
        gpu_sampling_interval_ms: int = 50,
        minimum_gpu_count: int = 2,
        probe: HardwareProbe | None = None,
        evidence_factory: Callable[[], ResourceTransitionEvidenceResult] | None = None,
    ) -> None:
        if runs < 3:
            raise ValueError("GW-019 hardware gate requires at least three runs")
        if gpu_sampling_interval_ms < 20:
            raise ValueError("GW-019 GPU sampling interval must be >= 20 ms")
        self.root = Path(project_root).resolve()
        self.runs = runs
        self.process_sampling_interval_us = process_sampling_interval_us
        if minimum_gpu_count < 1:
            raise ValueError("GW-019 minimum GPU count must be positive")
        self.gpu_sampling_interval_ms = gpu_sampling_interval_ms
        self.minimum_gpu_count = minimum_gpu_count
        self.probe = probe or NvidiaSmiWindowsProbe()
        self.evidence_factory = evidence_factory

    def _evidence(self) -> ResourceTransitionEvidenceResult:
        if self.evidence_factory is not None:
            return self.evidence_factory()
        return ResourceTransitionEvidenceRuntime(
            self.root, sampling_interval_us=self.process_sampling_interval_us
        ).run()

    def run(self) -> WindowsGpuEvidenceBundle:
        identity = self.probe.collect_identity()
        if identity.os_system.lower() != "windows":
            raise RuntimeError("GW-019 hardware identity must describe Windows")
        if len(identity.gpus) < self.minimum_gpu_count:
            raise RuntimeError(
                f"GW-019 requires at least {self.minimum_gpu_count} NVIDIA GPUs for this workstation gate"
            )
        profile = WindowsGpuMeasurementProfile(gpu_sampling_interval_ms=self.gpu_sampling_interval_ms)

        runs: list[WindowsGpuEvidenceRun] = []
        base_decisions: set[str] = set()
        source_missions: set[str] = set()
        raw_structures: set[str] = set()
        for _ in range(self.runs):
            sampler = _GpuSampler(self.probe, interval_ms=self.gpu_sampling_interval_ms, pid=os.getpid())
            sampler.start()
            try:
                evidence = self._evidence()
            finally:
                sampler.stop()
            if evidence.measurement_profile.platform_system.lower() != "windows":
                raise RuntimeError(
                    "GW-019 refuses non-Windows process evidence inside a Windows hardware scope"
                )
            _assert_windows_working_set_evidence(evidence.to_dict())
            base_decisions.add(evidence.base_runtime.decision_fingerprint)
            source_missions.add(evidence.base_runtime.mission_id)
            raw_structures.add(evidence.structural_fingerprint)
            run_payload = {
                "raw_resource_evidence_fingerprint": evidence.evidence_fingerprint,
                "raw_structural_fingerprint": evidence.structural_fingerprint,
                "gpu_samples": [sample.model_dump(mode="json") for sample in sampler.samples],
                "gpu_sampling_errors": list(sampler.errors),
            }
            runs.append(
                WindowsGpuEvidenceRun(
                    raw_resource_evidence=evidence.to_dict(),
                    raw_resource_evidence_fingerprint=evidence.evidence_fingerprint,
                    raw_structural_fingerprint=evidence.structural_fingerprint,
                    gpu_samples=tuple(sampler.samples),
                    gpu_sampling_errors=tuple(sampler.errors),
                    run_evidence_fingerprint=canonical_sha256(run_payload),
                )
            )

        if len(base_decisions) != 1 or len(source_missions) != 1 or len(raw_structures) != 1:
            raise RuntimeError("GW-019 refuses mixed mission/decision/evidence structures")
        source_mission = next(iter(source_missions))
        scope = WindowsGpuHardwareEvidenceScope(
            source_mission_id=source_mission,
            hardware_identity_sha256=identity.fingerprint,
            measurement_profile_sha256=profile.fingerprint,
        )
        distinct = tuple(sorted({run.run_evidence_fingerprint for run in runs}))
        gpu_profiles = self._gpu_profiles(identity, runs)

        structural_payload = {
            "schema": BUNDLE_SCHEMA,
            "hardware_identity_sha256": identity.fingerprint,
            "measurement_profile_sha256": profile.fingerprint,
            "scope_sha256": scope.fingerprint,
            "base_decision_fingerprint": next(iter(base_decisions)),
            "raw_structural_fingerprint": next(iter(raw_structures)),
            "gpu_profile_structures": [profile_.profile_structure_fingerprint for profile_ in gpu_profiles],
            "runs_requested": self.runs,
        }
        structural = canonical_sha256(structural_payload)
        evidence_payload = {
            **structural_payload,
            "run_evidence_fingerprints": [run.run_evidence_fingerprint for run in runs],
            "gpu_profile_evidence": [profile_.profile_evidence_fingerprint for profile_ in gpu_profiles],
        }
        return WindowsGpuEvidenceBundle(
            status="REAL_WINDOWS_GPU_HARDWARE_EVIDENCE",
            hardware_identity=identity,
            hardware_identity_sha256=identity.fingerprint,
            measurement_profile=profile,
            measurement_profile_sha256=profile.fingerprint,
            scope=scope,
            scope_sha256=scope.fingerprint,
            base_decision_fingerprint=next(iter(base_decisions)),
            runs_requested=self.runs,
            distinct_runs=len(distinct),
            runs=tuple(runs),
            gpu_profiles=gpu_profiles,
            authority={
                "class": "hardware_observational_non_authoritative",
                "may_override_capability_meta": False,
                "may_satisfy_hard_constraints": False,
                "may_replace_ram_peak_mb": False,
                "may_replace_cpu_units": False,
                "may_replace_energy_j": False,
                "may_claim_gpu_kernel_execution": False,
                "may_claim_per_capability_vram": False,
            },
            structural_fingerprint=structural,
            evidence_fingerprint=canonical_sha256(evidence_payload),
        )

    def _gpu_profiles(
        self,
        identity: WindowsGpuHardwareIdentity,
        runs: Sequence[WindowsGpuEvidenceRun],
    ) -> tuple[GpuObservedProfile, ...]:
        by_uuid: dict[str, list[tuple[str, GpuTelemetrySample]]] = {gpu.uuid: [] for gpu in identity.gpus}
        for run in runs:
            for sample in run.gpu_samples:
                if sample.gpu_uuid not in by_uuid:
                    raise RuntimeError("GW-019 sampled a GPU not present in the frozen hardware identity")
                by_uuid[sample.gpu_uuid].append((run.run_evidence_fingerprint, sample))

        profiles: list[GpuObservedProfile] = []
        for gpu in identity.gpus:
            grouped = by_uuid[gpu.uuid]
            if not grouped:
                raise RuntimeError(f"GW-019 has no GPU telemetry for {gpu.uuid}")
            run_ids = tuple(sorted({item[0] for item in grouped}))
            samples = [item[1] for item in grouped]
            used = _distribution([s.device_used_vram_mib for s in samples])
            free = _distribution([s.device_free_vram_mib for s in samples])
            process = _distribution([s.process_used_vram_mib for s in samples])
            assert used is not None and free is not None
            structure_payload = {
                "schema": GPU_PROFILE_SCHEMA,
                "gpu": gpu.model_dump(mode="json"),
                "distinct_runs": len(run_ids),
                "observations": len(samples),
                "percentile_method": "nearest_rank_v1",
                "process_attribution_available": process is not None,
            }
            structure = canonical_sha256(structure_payload)
            evidence_payload = {
                **structure_payload,
                "device_used_vram_mib": used.model_dump(),
                "device_free_vram_mib": free.model_dump(),
                "process_used_vram_mib": None if process is None else process.model_dump(),
                "run_evidence_fingerprints": list(run_ids),
            }
            profiles.append(
                GpuObservedProfile(
                    gpu=gpu,
                    distinct_runs=len(run_ids),
                    observations=len(samples),
                    device_used_vram_mib=used,
                    device_free_vram_mib=free,
                    process_used_vram_mib=process,
                    process_attribution_available=process is not None,
                    run_evidence_fingerprints=run_ids,
                    profile_structure_fingerprint=structure,
                    profile_evidence_fingerprint=canonical_sha256(evidence_payload),
                )
            )
        return tuple(profiles)


def write_windows_gpu_evidence(bundle: WindowsGpuEvidenceBundle, path: str | Path) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(bundle.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def validate_windows_gpu_evidence(path: str | Path) -> dict:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    bundle = WindowsGpuEvidenceBundle.model_validate(raw)

    # Re-validate every embedded GW-017 run, not just its copied fingerprint fields.
    for run in bundle.runs:
        raw_evidence = dict(run.raw_resource_evidence)
        _assert_windows_working_set_evidence(raw_evidence)
        if raw_evidence.get("evidence_fingerprint") != run.raw_resource_evidence_fingerprint:
            raise ValueError("GW-019 embedded raw evidence fingerprint field mismatch")
        if raw_evidence.get("structural_fingerprint") != run.raw_structural_fingerprint:
            raise ValueError("GW-019 embedded raw structural fingerprint field mismatch")
        payload = dict(raw_evidence)
        payload.pop("structural_fingerprint", None)
        payload.pop("evidence_fingerprint", None)
        if canonical_sha256(payload) != run.raw_resource_evidence_fingerprint:
            raise ValueError("GW-019 embedded raw resource evidence integrity mismatch")
        run_payload = {
            "raw_resource_evidence_fingerprint": run.raw_resource_evidence_fingerprint,
            "raw_structural_fingerprint": run.raw_structural_fingerprint,
            "gpu_samples": [sample.model_dump(mode="json") for sample in run.gpu_samples],
            "gpu_sampling_errors": list(run.gpu_sampling_errors),
        }
        if canonical_sha256(run_payload) != run.run_evidence_fingerprint:
            raise ValueError("GW-019 run evidence fingerprint mismatch")

    run_ids = [run.run_evidence_fingerprint for run in bundle.runs]
    if bundle.distinct_runs != len(set(run_ids)):
        raise ValueError("GW-019 distinct run count does not match run evidence identities")
    if bundle.runs_requested != len(bundle.runs):
        raise ValueError("GW-019 run count mismatch")
    if bundle.distinct_runs < 3:
        raise ValueError("GW-019 real hardware evidence requires at least three distinct runs")
    gpu_uuids = {gpu.uuid for gpu in bundle.hardware_identity.gpus}
    profile_uuids = {profile.gpu.uuid for profile in bundle.gpu_profiles}
    if gpu_uuids != profile_uuids:
        raise ValueError("GW-019 GPU profile set does not match hardware identity")

    for profile in bundle.gpu_profiles:
        structure_payload = {
            "schema": GPU_PROFILE_SCHEMA,
            "gpu": profile.gpu.model_dump(mode="json"),
            "distinct_runs": profile.distinct_runs,
            "observations": profile.observations,
            "percentile_method": profile.percentile_method,
            "process_attribution_available": profile.process_attribution_available,
        }
        if canonical_sha256(structure_payload) != profile.profile_structure_fingerprint:
            raise ValueError("GW-019 GPU profile structure fingerprint mismatch")
        evidence_payload_profile = {
            **structure_payload,
            "device_used_vram_mib": profile.device_used_vram_mib.model_dump(),
            "device_free_vram_mib": profile.device_free_vram_mib.model_dump(),
            "process_used_vram_mib": None if profile.process_used_vram_mib is None else profile.process_used_vram_mib.model_dump(),
            "run_evidence_fingerprints": list(profile.run_evidence_fingerprints),
        }
        if canonical_sha256(evidence_payload_profile) != profile.profile_evidence_fingerprint:
            raise ValueError("GW-019 GPU profile evidence fingerprint mismatch")

    structural_payload = {
        "schema": BUNDLE_SCHEMA,
        "hardware_identity_sha256": bundle.hardware_identity_sha256,
        "measurement_profile_sha256": bundle.measurement_profile_sha256,
        "scope_sha256": bundle.scope_sha256,
        "base_decision_fingerprint": bundle.base_decision_fingerprint,
        "raw_structural_fingerprint": bundle.runs[0].raw_structural_fingerprint,
        "gpu_profile_structures": [p.profile_structure_fingerprint for p in bundle.gpu_profiles],
        "runs_requested": bundle.runs_requested,
    }
    if canonical_sha256(structural_payload) != bundle.structural_fingerprint:
        raise ValueError("GW-019 structural fingerprint mismatch")
    evidence_payload = {
        **structural_payload,
        "run_evidence_fingerprints": run_ids,
        "gpu_profile_evidence": [p.profile_evidence_fingerprint for p in bundle.gpu_profiles],
    }
    if canonical_sha256(evidence_payload) != bundle.evidence_fingerprint:
        raise ValueError("GW-019 evidence fingerprint mismatch")
    return {
        "schema": VALIDATION_SCHEMA,
        "valid": True,
        "hardware_identity_sha256": bundle.hardware_identity_sha256,
        "measurement_profile_sha256": bundle.measurement_profile_sha256,
        "scope_sha256": bundle.scope_sha256,
        "structural_fingerprint": bundle.structural_fingerprint,
        "evidence_fingerprint": bundle.evidence_fingerprint,
        "distinct_runs": bundle.distinct_runs,
        "gpu_count": len(bundle.hardware_identity.gpus),
        "base_decision_fingerprint": bundle.base_decision_fingerprint,
    }
