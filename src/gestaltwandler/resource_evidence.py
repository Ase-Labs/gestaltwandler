from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import platform
import sys
import threading
from time import perf_counter_ns, process_time_ns, sleep
from typing import Callable, TypeVar

from .compact_dna import meta_sha256
from .experience import canonical_sha256
from .recovery import RecoveryMissionResult, RecoveryMissionRuntime, RecoveryPolicyCatalog
from .runtime_executor import ExecutionResult, RuntimeExecutor
from .state_migration import StateMigrationEvent, StateMigrationManager
from .typed_composition import FallbackStage


EVIDENCE_SCHEMA = "gestaltwandler.resource_transition_evidence.v1"
MEASUREMENT_PROFILE_SCHEMA = "gestaltwandler.resource_measurement_profile.v1"
STRUCTURE_SCHEMA = "gestaltwandler.resource_transition_evidence_structure.v1"

T = TypeVar("T")


def _canonical_bytes(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _current_rss_bytes() -> int | None:
    """Return current process resident set size without claiming allocation ownership.

    Linux is the reference implementation used for GW-017 evidence.  A Windows
    path is included for later workstation evidence, but GW-017 does not require
    it and makes no claim about GPU/driver memory.
    """
    if sys.platform.startswith("linux"):
        try:
            fields = Path("/proc/self/statm").read_text(encoding="ascii").split()
            return int(fields[1]) * int(os.sysconf("SC_PAGE_SIZE"))
        except (OSError, ValueError, IndexError):
            return None
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                    ("PrivateUsage", ctypes.c_size_t),
                ]

            # Explicit Win64 signatures are required here.  The v0.19.0 gate
            # used ctypes' default c_int argument coercion, which can turn the
            # pseudo HANDLE returned by GetCurrentProcess into an invalid value
            # on 64-bit Windows and silently yielded None for every sample.
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.GetCurrentProcess.argtypes = []
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            handle = kernel32.GetCurrentProcess()

            probes = []
            try:
                probes.append(kernel32.K32GetProcessMemoryInfo)
            except AttributeError:
                pass
            try:
                psapi = ctypes.WinDLL("psapi", use_last_error=True)
                probes.append(psapi.GetProcessMemoryInfo)
            except (AttributeError, OSError):
                pass

            for get_memory_info in probes:
                get_memory_info.argtypes = [
                    wintypes.HANDLE,
                    ctypes.POINTER(PROCESS_MEMORY_COUNTERS_EX),
                    wintypes.DWORD,
                ]
                get_memory_info.restype = wintypes.BOOL
                counters = PROCESS_MEMORY_COUNTERS_EX()
                counters.cb = ctypes.sizeof(counters)
                if get_memory_info(handle, ctypes.byref(counters), counters.cb):
                    return int(counters.WorkingSetSize)
            return None
        except Exception:
            return None
    return None


class _RssSampler:
    def __init__(self, interval_s: float) -> None:
        self.interval_s = interval_s
        self.before = _current_rss_bytes()
        self.after: int | None = None
        self.peak = self.before
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        def sample() -> None:
            while not self._stop.is_set():
                current = _current_rss_bytes()
                if current is not None and (self.peak is None or current > self.peak):
                    self.peak = current
                sleep(self.interval_s)

        self._thread = threading.Thread(target=sample, name="gw017-rss-sampler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=max(0.05, self.interval_s * 5))
        self.after = _current_rss_bytes()
        if self.after is not None and (self.peak is None or self.after > self.peak):
            self.peak = self.after


@dataclass(frozen=True, slots=True)
class OperationMeasurement:
    wall_time_ns: int
    process_cpu_time_ns: int
    rss_before_bytes: int | None
    rss_after_bytes: int | None
    sampled_peak_rss_bytes: int | None

    @property
    def rss_delta_bytes(self) -> int | None:
        if self.rss_before_bytes is None or self.rss_after_bytes is None:
            return None
        return self.rss_after_bytes - self.rss_before_bytes


@dataclass(frozen=True, slots=True)
class MeasurementProfile:
    schema: str
    collector: str
    wall_clock: str
    cpu_clock: str
    ram_metric: str
    ram_scope: str
    execution_scope: str
    observer_overhead_included: bool
    sampling_interval_us: int
    platform_system: str
    platform_machine: str
    python_implementation: str
    python_version: str
    authority: str

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(asdict(self))


@dataclass(frozen=True, slots=True)
class ArtifactIdentity:
    capability_id: str
    capability_version: str
    code_sha256: str
    meta_sha256: str


def _artifact_identity(package) -> ArtifactIdentity:
    return ArtifactIdentity(
        capability_id=package.meta.id,
        capability_version=package.meta.version,
        code_sha256=package.meta.code_sha256,
        meta_sha256=meta_sha256(package.meta),
    )


@dataclass(frozen=True, slots=True)
class StageEvidence:
    stage_index: int
    stage_id: str
    executed_capability_id: str
    capability_version: str
    code_sha256: str
    meta_sha256: str
    attempted_artifacts: tuple[ArtifactIdentity, ...]
    wall_time_ns: int
    input_bytes: int | None
    output_bytes: int | None


@dataclass(frozen=True, slots=True)
class RawCycleEvidence:
    cycle: int
    measurement: OperationMeasurement
    stages: tuple[StageEvidence, ...]


@dataclass(frozen=True, slots=True)
class RawTransitionEvidence:
    cycle: int
    source_capability: str
    source_version: str
    source_code_sha256: str
    source_meta_sha256: str
    target_capability: str
    target_version: str
    target_code_sha256: str
    target_meta_sha256: str
    transformer_id: str | None
    transformer_version: str | None
    transformer_code_sha256: str | None
    transformer_meta_sha256: str | None
    exported_type: str
    imported_type: str
    exported_state_bytes: int
    imported_state_bytes: int
    state_digest: str
    measurement: OperationMeasurement


class ResourceEvidenceCollector:
    def __init__(self, *, sampling_interval_us: int = 500) -> None:
        if sampling_interval_us < 100:
            raise ValueError("GW-017 sampling interval must be >= 100 us")
        self.sampling_interval_us = sampling_interval_us
        self.cycles: list[RawCycleEvidence] = []
        self.transitions: list[RawTransitionEvidence] = []

    @property
    def profile(self) -> MeasurementProfile:
        if sys.platform.startswith("linux"):
            ram_metric = "process_rss_sampled_linux_procfs_v1"
        elif sys.platform == "win32":
            ram_metric = "process_working_set_sampled_win32_v1"
        else:
            ram_metric = "process_rss_unavailable_v1"
        return MeasurementProfile(
            schema=MEASUREMENT_PROFILE_SCHEMA,
            collector="gestaltwandler.gw017.process_observer.v1",
            wall_clock="time.perf_counter_ns",
            cpu_clock="time.process_time_ns",
            ram_metric=ram_metric,
            ram_scope="whole_python_process_not_capability_owned_memory",
            execution_scope="RuntimeExecutor.run_only_resolver_composer_and_state_migration_excluded",
            observer_overhead_included=True,
            sampling_interval_us=self.sampling_interval_us,
            platform_system=platform.system(),
            platform_machine=platform.machine(),
            python_implementation=platform.python_implementation(),
            python_version=platform.python_version(),
            authority="observational_non_authoritative",
        )

    def measure(self, operation: Callable[[], T]) -> tuple[T, OperationMeasurement]:
        sampler = _RssSampler(self.sampling_interval_us / 1_000_000.0)
        wall_before = perf_counter_ns()
        cpu_before = process_time_ns()
        sampler.start()
        try:
            result = operation()
        finally:
            cpu_after = process_time_ns()
            wall_after = perf_counter_ns()
            sampler.stop()
        measurement = OperationMeasurement(
            wall_time_ns=max(0, wall_after - wall_before),
            process_cpu_time_ns=max(0, cpu_after - cpu_before),
            rss_before_bytes=sampler.before,
            rss_after_bytes=sampler.after,
            sampled_peak_rss_bytes=sampler.peak,
        )
        return result, measurement


class EvidenceRuntimeExecutor(RuntimeExecutor):
    def __init__(self, collector: ResourceEvidenceCollector) -> None:
        self.collector = collector
        self._cycle = 0

    def run(self, gestalt, context: dict) -> ExecutionResult:
        self._cycle += 1
        result, measurement = self.collector.measure(lambda: super(EvidenceRuntimeExecutor, self).run(gestalt, context))
        stages: list[StageEvidence] = []
        fallback_pairs = {(event.primary, event.fallback) for event in result.fallback_events}
        for observation, stage in zip(result.stage_observations, gestalt.pipeline.capabilities):
            if isinstance(stage, FallbackStage):
                fallback_used = (stage.primary.meta.id, stage.fallback.meta.id) in fallback_pairs
                package = stage.fallback if fallback_used else stage.primary
                attempted = (
                    (_artifact_identity(stage.primary), _artifact_identity(stage.fallback))
                    if fallback_used
                    else (_artifact_identity(stage.primary),)
                )
            else:
                package = stage
                attempted = (_artifact_identity(stage),)
            stages.append(
                StageEvidence(
                    stage_index=observation.stage_index,
                    stage_id=observation.stage_id,
                    executed_capability_id=observation.executed_capability_id,
                    capability_version=package.meta.version,
                    code_sha256=package.meta.code_sha256,
                    meta_sha256=meta_sha256(package.meta),
                    attempted_artifacts=attempted,
                    wall_time_ns=observation.duration_ns,
                    input_bytes=observation.input_bytes,
                    output_bytes=observation.output_bytes,
                )
            )
        self.collector.cycles.append(
            RawCycleEvidence(cycle=self._cycle, measurement=measurement, stages=tuple(stages))
        )
        return result


class EvidenceStateMigrationManager(StateMigrationManager):
    def __init__(self, collector: ResourceEvidenceCollector, transformers=None) -> None:
        super().__init__(transformers)
        self.collector = collector

    def migrate(self, *, cycle: int, source, target) -> StateMigrationEvent:
        event, measurement = self.collector.measure(
            lambda: super(EvidenceStateMigrationManager, self).migrate(
                cycle=cycle, source=source, target=target
            )
        )
        transformer_identity = None
        if event.transformer_id is not None:
            transformer = self._transformers.get(event.exported_type, event.imported_type)
            if transformer is None or transformer.id != event.transformer_id:
                raise RuntimeError(
                    f"GW-017 could not bind executed state transformer artifact: {event.transformer_id}"
                )
            transformer_identity = _artifact_identity(transformer.capability)

        self.collector.transitions.append(
            RawTransitionEvidence(
                cycle=cycle,
                source_capability=source.meta.id,
                source_version=source.meta.version,
                source_code_sha256=source.meta.code_sha256,
                source_meta_sha256=meta_sha256(source.meta),
                target_capability=target.meta.id,
                target_version=target.meta.version,
                target_code_sha256=target.meta.code_sha256,
                target_meta_sha256=meta_sha256(target.meta),
                transformer_id=event.transformer_id,
                transformer_version=None if transformer_identity is None else transformer_identity.capability_version,
                transformer_code_sha256=None if transformer_identity is None else transformer_identity.code_sha256,
                transformer_meta_sha256=None if transformer_identity is None else transformer_identity.meta_sha256,
                exported_type=event.exported_type,
                imported_type=event.imported_type,
                exported_state_bytes=len(_canonical_bytes(event.exported_state.payload)),
                imported_state_bytes=len(_canonical_bytes(event.imported_state.payload)),
                state_digest=event.state_digest,
                measurement=measurement,
            )
        )
        return event


@dataclass(frozen=True, slots=True)
class ResourceTransitionEvidenceResult:
    schema: str
    base_runtime: RecoveryMissionResult
    measurement_profile: MeasurementProfile
    cycles: tuple[dict, ...]
    transitions: tuple[dict, ...]
    structural_fingerprint: str
    evidence_fingerprint: str

    def structure_payload(self) -> dict:
        return {
            "schema": STRUCTURE_SCHEMA,
            "base_decision_fingerprint": self.base_runtime.decision_fingerprint,
            "measurement_profile_fingerprint": self.measurement_profile.fingerprint,
            "cycles": [
                {
                    "cycle": item["cycle"],
                    "selected_analysis": item["selected_analysis"],
                    "planning_envelope": item["planning_envelope"],
                    "stage_artifacts": [
                        {
                            key: stage[key]
                            for key in (
                                "stage_index", "stage_id", "executed_capability_id",
                                "capability_version", "code_sha256", "meta_sha256",
                                "attempted_artifacts",
                            )
                        }
                        for stage in item["stages"]
                    ],
                }
                for item in self.cycles
            ],
            "transitions": [
                {
                    key: item[key]
                    for key in (
                        "cycle", "source_capability", "source_version", "source_code_sha256",
                        "source_meta_sha256", "target_capability", "target_version",
                        "target_code_sha256", "target_meta_sha256", "transformer_id",
                        "transformer_version", "transformer_code_sha256", "transformer_meta_sha256",
                        "exported_type", "imported_type", "planned_transition_cost_units",
                    )
                }
                for item in self.transitions
            ],
        }

    def to_dict(self) -> dict:
        return {
            "schema": self.schema,
            "authority": {
                "class": "observational_non_authoritative",
                "may_override_capability_meta": False,
                "may_satisfy_hard_constraints": False,
                "may_change_safety": False,
                "may_change_qualification_authority": False,
                "may_directly_replace_planning_budgets": False,
            },
            "scope_honesty": {
                "ram": "whole Python process RSS; not per-capability owned/resident memory",
                "cpu": "process CPU time consumed during observed call; not GW-014 cpu_units",
                "wall": "local monotonic elapsed time for RuntimeExecutor.run only; resolver/composer excluded and state migration measured separately",
                "observer": "concurrent RSS sampling overhead during the observed call is included; sampler shutdown/join and final RSS read occur after the timed interval",
                "transition": "StateMigrationManager call including export/import and any deferred materialization it triggers; not full OS unload/startup/energy cost",
                "gpu": "not measured in GW-017 reference environment",
                "energy": "not measured; prior energy_j remains planning data",
            },
            "base_runtime": {
                "mission_id": self.base_runtime.mission_id,
                "decision_fingerprint": self.base_runtime.decision_fingerprint,
                "compact_dna_fingerprint": self.base_runtime.compact_dna_fingerprint,
                "compact_registry_sha256": self.base_runtime.compact_registry_sha256,
                "recovery_policy_fingerprint": self.base_runtime.recovery_policy_fingerprint,
            },
            "measurement_profile": asdict(self.measurement_profile),
            "measurement_profile_fingerprint": self.measurement_profile.fingerprint,
            "cycles": list(self.cycles),
            "transitions": list(self.transitions),
            "structural_fingerprint": self.structural_fingerprint,
            "evidence_fingerprint": self.evidence_fingerprint,
        }


class ResourceTransitionEvidenceRuntime:
    """Observe the frozen GW-016 mission without granting measurement authority."""

    def __init__(
        self,
        project_root: str | Path,
        *,
        compact_artifact: str | Path | None = None,
        sampling_interval_us: int = 500,
    ) -> None:
        self.root = Path(project_root).resolve()
        self.compact_artifact = compact_artifact
        self.sampling_interval_us = sampling_interval_us

    def run(self) -> ResourceTransitionEvidenceResult:
        collector = ResourceEvidenceCollector(sampling_interval_us=self.sampling_interval_us)
        base = RecoveryMissionRuntime(self.root, compact_artifact=self.compact_artifact)
        base.executor = EvidenceRuntimeExecutor(collector)
        base.state_migration = EvidenceStateMigrationManager(collector)
        runtime = base.run()
        if len(collector.cycles) != len(runtime.cycles):
            raise RuntimeError("GW-017 did not observe every runtime cycle")

        policy = RecoveryPolicyCatalog.from_yaml(self.root / "config" / "recovery" / "recovery_policy.yaml")
        policy_by_source = policy.by_source
        transition_by_cycle = {item.cycle: item for item in collector.transitions}

        cycles: list[dict] = []
        for cycle, raw in zip(runtime.cycles, collector.cycles):
            if raw.cycle != cycle.cycle:
                raise RuntimeError("GW-017 cycle/evidence sequence drift")
            cycles.append(
                {
                    "cycle": cycle.cycle,
                    "event": cycle.event,
                    "selected_analysis": cycle.selected_analysis,
                    "planning_envelope": {
                        "authority": "planning_only",
                        "ram_peak_mb": cycle.selected_budget.ram_peak_mb,
                        "resident_storage_mb": cycle.selected_budget.resident_storage_mb,
                        "cpu_units": cycle.selected_budget.cpu_units,
                        "energy_j": cycle.selected_budget.energy_j,
                        "requires_gpu": cycle.selected_budget.requires_gpu,
                        "requires_network": cycle.selected_budget.requires_network,
                    },
                    "measurement": {
                        **asdict(raw.measurement),
                        "rss_delta_bytes": raw.measurement.rss_delta_bytes,
                    },
                    "stages": [asdict(stage) for stage in raw.stages],
                }
            )

        transitions: list[dict] = []
        for raw in collector.transitions:
            cycle = runtime.cycles[raw.cycle - 1]
            planned_units = None
            if cycle.recovery_event is not None:
                entry = policy_by_source.get(raw.source_capability)
                if entry is None or entry.target_capability != raw.target_capability:
                    raise RuntimeError("GW-017 recovery policy/evidence transition drift")
                planned_units = entry.estimated_transition_cost_units
            transitions.append(
                {
                    **{
                        key: value
                        for key, value in asdict(raw).items()
                        if key != "measurement"
                    },
                    "measurement": {
                        **asdict(raw.measurement),
                        "rss_delta_bytes": raw.measurement.rss_delta_bytes,
                    },
                    "planned_transition_cost_units": planned_units,
                    "planning_comparison": "not_dimensionally_comparable_to_measured_ns_or_rss",
                }
            )

        provisional = ResourceTransitionEvidenceResult(
            schema=EVIDENCE_SCHEMA,
            base_runtime=runtime,
            measurement_profile=collector.profile,
            cycles=tuple(cycles),
            transitions=tuple(transitions),
            structural_fingerprint="",
            evidence_fingerprint="",
        )
        structural = canonical_sha256(provisional.structure_payload())
        payload = provisional.to_dict()
        payload.pop("structural_fingerprint", None)
        payload.pop("evidence_fingerprint", None)
        full = canonical_sha256(payload)
        return ResourceTransitionEvidenceResult(
            schema=EVIDENCE_SCHEMA,
            base_runtime=runtime,
            measurement_profile=collector.profile,
            cycles=tuple(cycles),
            transitions=tuple(transitions),
            structural_fingerprint=structural,
            evidence_fingerprint=full,
        )


def write_resource_evidence(result: ResourceTransitionEvidenceResult, path: str | Path) -> None:
    Path(path).write_text(json.dumps(result.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
