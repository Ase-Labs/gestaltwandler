from __future__ import annotations

from dataclasses import asdict, dataclass
import gc
import json
from math import ceil
from pathlib import Path
import subprocess
import sys
import secrets
from typing import Iterable, Literal

from .bootstrap import _callable_sha256, _load_implementation
from .capability_package import CapabilityPackage
from .compact_dna import meta_sha256
from .experience import canonical_sha256
from .meta_parser import MetaParser
from .resource_evidence import ResourceEvidenceCollector, _current_rss_bytes
from .state_migration import StateMigrationManager, StateTransformerRegistry


RUN_SCHEMA = "gestaltwandler.capability_isolation_run.v1"
TRANSITION_RUN_SCHEMA = "gestaltwandler.transition_isolation_run.v1"
PROFILE_SCHEMA = "gestaltwandler.capability_resource_attribution_profiles.v1"
MEASUREMENT_PROFILE_SCHEMA = "gestaltwandler.capability_isolation_measurement_profile.v1"
STRUCTURE_SCHEMA = "gestaltwandler.capability_resource_attribution_structure.v1"
PERCENTILE_METHOD = "nearest_rank_v1"
WORKER_INSTANCE_NONCE = secrets.token_hex(16)


def _canonical_bytes(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _load_package_from_manifest(path: str | Path) -> CapabilityPackage:
    meta = MetaParser.parse_file(path)
    implementation = _load_implementation(meta.implementation)
    actual = _callable_sha256(implementation)
    if actual != meta.code_sha256:
        raise RuntimeError(
            f"GW-020 code/meta hash mismatch for {meta.id}: declared={meta.code_sha256} actual={actual}"
        )
    return CapabilityPackage(meta=meta, execute=implementation)


def _identity(package: CapabilityPackage) -> dict:
    return {
        "capability_id": package.meta.id,
        "capability_version": package.meta.version,
        "code_sha256": package.meta.code_sha256,
        "meta_sha256": meta_sha256(package.meta),
    }


def _value_size(value: object) -> int | None:
    if value is None:
        return 0
    if isinstance(value, (bytes, bytearray, memoryview, str)):
        return len(value)
    try:
        return len(_canonical_bytes(value))
    except (TypeError, ValueError):
        return None


def _incremental_peak(before: int | None, peak: int | None) -> int | None:
    if before is None or peak is None:
        return None
    return max(0, peak - before)


def _measurement_dict(measurement) -> dict:
    return {
        **asdict(measurement),
        "rss_delta_bytes": measurement.rss_delta_bytes,
        "incremental_peak_rss_bytes": _incremental_peak(
            measurement.rss_before_bytes, measurement.sampled_peak_rss_bytes
        ),
    }



def _fixture_fingerprint(fixture: dict) -> str:
    kind = fixture.get("kind")
    if kind == "bytes_file":
        data = Path(fixture["path"]).read_bytes()
        return canonical_sha256({"kind": kind, "bytes": len(data), "sha256": __import__("hashlib").sha256(data).hexdigest()})
    return canonical_sha256(fixture)


def _validate_run_integrity(run: dict) -> None:
    claimed = run.get("evidence_fingerprint")
    payload = dict(run)
    payload.pop("evidence_fingerprint", None)
    actual = canonical_sha256(payload)
    if claimed != actual:
        raise ValueError("GW-020 isolation run evidence fingerprint mismatch")

def _load_fixture(fixture: dict) -> object:
    kind = fixture.get("kind")
    if kind == "bytes_file":
        return Path(fixture["path"]).read_bytes()
    if kind == "bytes_literal":
        text = str(fixture.get("text", ""))
        repeat = int(fixture.get("repeat", 1))
        return (text * repeat).encode("utf-8")
    if kind == "mapping":
        return dict(fixture.get("value", {}))
    if kind == "none":
        return None
    raise ValueError(f"Unsupported GW-020 fixture kind: {kind}")


@dataclass(frozen=True, slots=True)
class IsolationMeasurementProfile:
    schema: str = MEASUREMENT_PROFILE_SCHEMA
    collector: str = "gestaltwandler.gw020.fresh_process_isolation.v1"
    isolation_unit: str = "one_fresh_python_process_per_distinct_run"
    baseline_semantics: str = (
        "execute baseline is sampled after exact target artifact materialization and fixture loading; "
        "materialization baseline is sampled before target artifact import"
    )
    ram_metric: str = "process_rss_or_working_set_sampled_v1"
    ram_attribution: str = (
        "incremental_process_envelope_not_exclusive_capability_owned_memory"
    )
    cpu_metric: str = "time.process_time_ns"
    wall_metric: str = "time.perf_counter_ns"
    observer_overhead_included: bool = True
    percentile_method: str = PERCENTILE_METHOD
    authority: str = "observational_non_authoritative"

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(asdict(self))


@dataclass(frozen=True, slots=True)
class Distribution:
    count: int
    minimum: int
    p50: int
    p95: int
    maximum: int


def _distribution(values: Iterable[int]) -> Distribution:
    ordered = sorted(int(value) for value in values)
    if not ordered:
        raise ValueError("GW-020 distribution requires observations")

    def nr(percent: float) -> int:
        rank = max(1, ceil(percent * len(ordered)))
        return ordered[rank - 1]

    return Distribution(
        count=len(ordered),
        minimum=ordered[0],
        p50=nr(0.50),
        p95=nr(0.95),
        maximum=ordered[-1],
    )


def _optional_distribution(values: Iterable[int | None]) -> dict | None:
    present = [int(v) for v in values if v is not None]
    return None if not present else asdict(_distribution(present))


def execute_capability_request(request: dict) -> dict:
    collector = ResourceEvidenceCollector(sampling_interval_us=int(request.get("sampling_interval_us", 500)))
    gc.collect()
    process_baseline = _current_rss_bytes()

    package, materialization = collector.measure(
        lambda: _load_package_from_manifest(request["manifest"])
    )
    payload = _load_fixture(request["fixture"])
    context = dict(request.get("context", {}))
    gc.collect()

    output, execution = collector.measure(lambda: package.execute(payload, context))
    identity = _identity(package)
    payload_data = {
        "schema": RUN_SCHEMA,
        "kind": "capability",
        "run_id": request["run_id"],
        "worker_pid": __import__("os").getpid(),
        "worker_instance_nonce": WORKER_INSTANCE_NONCE,
        "run_nonce": secrets.token_hex(16),
        "artifact": identity,
        "fixture_fingerprint": _fixture_fingerprint(request["fixture"]),
        "context_fingerprint": canonical_sha256(context),
        "process_baseline_rss_bytes": process_baseline,
        "materialization": _measurement_dict(materialization),
        "execution": _measurement_dict(execution),
        "input_bytes": _value_size(payload),
        "output_bytes": _value_size(output),
        "measurement_profile_fingerprint": IsolationMeasurementProfile().fingerprint,
        "authority": "observational_non_authoritative",
    }
    payload_data["structure_fingerprint"] = canonical_sha256({
        "schema": RUN_SCHEMA,
        "kind": "capability",
        "artifact": identity,
        "fixture_fingerprint": payload_data["fixture_fingerprint"],
        "context_fingerprint": payload_data["context_fingerprint"],
        "measurement_profile_fingerprint": payload_data["measurement_profile_fingerprint"],
    })
    payload_data["evidence_fingerprint"] = canonical_sha256(payload_data)
    return payload_data


def execute_transition_request(request: dict) -> dict:
    collector = ResourceEvidenceCollector(sampling_interval_us=int(request.get("sampling_interval_us", 500)))
    gc.collect()
    process_baseline = _current_rss_bytes()

    def materialize_all():
        source = _load_package_from_manifest(request["source_manifest"])
        target = _load_package_from_manifest(request["target_manifest"])
        transformers = StateTransformerRegistry()
        transformer_identity = None
        transformer_manifest = request.get("transformer_manifest")
        if transformer_manifest:
            transformer_capability = _load_package_from_manifest(transformer_manifest)
            transformers.register(transformer_capability)
            transformer_identity = _identity(transformer_capability)
        return source, target, transformers, transformer_identity

    (source, target, transformers, transformer_identity), materialization = collector.measure(materialize_all)
    payload = _load_fixture(request["fixture"])
    source_context = dict(request.get("source_context", {}))
    source.execute(payload, source_context)
    gc.collect()

    manager = StateMigrationManager(transformers)
    event, transition = collector.measure(
        lambda: manager.migrate(cycle=int(request.get("cycle", 1)), source=source, target=target)
    )
    if event is None:
        raise RuntimeError("GW-020 transition isolation requires a real state migration event")
    if bool(request.get("transformer_manifest")) != bool(event.transformer_id):
        raise RuntimeError("GW-020 transformer request/execution mismatch")

    exported_bytes = len(_canonical_bytes(event.exported_state.payload))
    imported_bytes = len(_canonical_bytes(event.imported_state.payload))
    source_identity = _identity(source)
    target_identity = _identity(target)
    payload_data = {
        "schema": TRANSITION_RUN_SCHEMA,
        "kind": "transition",
        "run_id": request["run_id"],
        "worker_pid": __import__("os").getpid(),
        "worker_instance_nonce": WORKER_INSTANCE_NONCE,
        "run_nonce": secrets.token_hex(16),
        "source": source_identity,
        "target": target_identity,
        "transformer": transformer_identity,
        "exported_type": event.exported_type,
        "imported_type": event.imported_type,
        "state_digest": event.state_digest,
        "exported_state_bytes": exported_bytes,
        "imported_state_bytes": imported_bytes,
        "fixture_fingerprint": _fixture_fingerprint(request["fixture"]),
        "process_baseline_rss_bytes": process_baseline,
        "materialization": _measurement_dict(materialization),
        "transition": _measurement_dict(transition),
        "measurement_profile_fingerprint": IsolationMeasurementProfile().fingerprint,
        "authority": "observational_non_authoritative",
    }
    payload_data["structure_fingerprint"] = canonical_sha256({
        "schema": TRANSITION_RUN_SCHEMA,
        "kind": "transition",
        "source": source_identity,
        "target": target_identity,
        "transformer": transformer_identity,
        "exported_type": event.exported_type,
        "imported_type": event.imported_type,
        "fixture_fingerprint": payload_data["fixture_fingerprint"],
        "measurement_profile_fingerprint": payload_data["measurement_profile_fingerprint"],
    })
    payload_data["evidence_fingerprint"] = canonical_sha256(payload_data)
    return payload_data


def _invoke_worker(request: dict, *, python_executable: str | None = None) -> dict:
    command = [python_executable or sys.executable, "-m", "gestaltwandler.capability_isolation_worker"]
    proc = subprocess.run(
        command,
        input=json.dumps(request, sort_keys=True),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            "GW-020 isolation worker failed:\n"
            f"stdout={proc.stdout}\n"
            f"stderr={proc.stderr}"
        )
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"GW-020 worker returned invalid JSON: {proc.stdout!r}") from exc


def _dedupe_runs(runs: list[dict]) -> list[dict]:
    by_fingerprint: dict[str, dict] = {}
    for run in runs:
        _validate_run_integrity(run)
        by_fingerprint.setdefault(run["evidence_fingerprint"], run)
    return [by_fingerprint[key] for key in sorted(by_fingerprint)]


def build_profiles(*, capability_runs: list[dict], transition_runs: list[dict], minimum_distinct_runs: int = 3) -> dict:
    cap_groups: dict[str, list[dict]] = {}
    for run in capability_runs:
        cap_groups.setdefault(run["structure_fingerprint"], []).append(run)
    transition_groups: dict[str, list[dict]] = {}
    for run in transition_runs:
        transition_groups.setdefault(run["structure_fingerprint"], []).append(run)

    capability_profiles = []
    for structure in sorted(cap_groups):
        runs = _dedupe_runs(cap_groups[structure])
        sample = runs[0]
        capability_profiles.append({
            "kind": "capability",
            "artifact": sample["artifact"],
            "structure_fingerprint": structure,
            "distinct_runs": len(runs),
            "eligible_for_evidence_use": len(runs) >= minimum_distinct_runs,
            "percentile_method": PERCENTILE_METHOD,
            "execution_wall_time_ns": asdict(_distribution(r["execution"]["wall_time_ns"] for r in runs)),
            "execution_process_cpu_time_ns": asdict(_distribution(r["execution"]["process_cpu_time_ns"] for r in runs)),
            "execution_incremental_peak_rss_bytes": _optional_distribution(r["execution"]["incremental_peak_rss_bytes"] for r in runs),
            "execution_retained_rss_delta_bytes": _optional_distribution(
                max(0, r["execution"]["rss_delta_bytes"]) if r["execution"]["rss_delta_bytes"] is not None else None
                for r in runs
            ),
            "materialization_incremental_peak_rss_bytes": _optional_distribution(r["materialization"]["incremental_peak_rss_bytes"] for r in runs),
            "evidence_fingerprints": sorted(r["evidence_fingerprint"] for r in runs),
        })

    transition_profiles = []
    for structure in sorted(transition_groups):
        runs = _dedupe_runs(transition_groups[structure])
        sample = runs[0]
        transition_profiles.append({
            "kind": "transition",
            "source": sample["source"],
            "target": sample["target"],
            "transformer": sample["transformer"],
            "exported_type": sample["exported_type"],
            "imported_type": sample["imported_type"],
            "structure_fingerprint": structure,
            "distinct_runs": len(runs),
            "eligible_for_evidence_use": len(runs) >= minimum_distinct_runs,
            "percentile_method": PERCENTILE_METHOD,
            "transition_wall_time_ns": asdict(_distribution(r["transition"]["wall_time_ns"] for r in runs)),
            "transition_process_cpu_time_ns": asdict(_distribution(r["transition"]["process_cpu_time_ns"] for r in runs)),
            "transition_incremental_peak_rss_bytes": _optional_distribution(r["transition"]["incremental_peak_rss_bytes"] for r in runs),
            "transition_retained_rss_delta_bytes": _optional_distribution(
                max(0, r["transition"]["rss_delta_bytes"]) if r["transition"]["rss_delta_bytes"] is not None else None
                for r in runs
            ),
            "exported_state_bytes": asdict(_distribution(r["exported_state_bytes"] for r in runs)),
            "imported_state_bytes": asdict(_distribution(r["imported_state_bytes"] for r in runs)),
            "evidence_fingerprints": sorted(r["evidence_fingerprint"] for r in runs),
        })

    profile = IsolationMeasurementProfile()
    structure_payload = {
        "schema": STRUCTURE_SCHEMA,
        "measurement_profile_fingerprint": profile.fingerprint,
        "minimum_distinct_runs": minimum_distinct_runs,
        "percentile_method": PERCENTILE_METHOD,
        "capability_structures": [
            {k: p[k] for k in ("artifact", "structure_fingerprint", "distinct_runs", "eligible_for_evidence_use", "percentile_method")}
            for p in capability_profiles
        ],
        "transition_structures": [
            {k: p[k] for k in ("source", "target", "transformer", "exported_type", "imported_type", "structure_fingerprint", "distinct_runs", "eligible_for_evidence_use", "percentile_method")}
            for p in transition_profiles
        ],
    }
    result = {
        "schema": PROFILE_SCHEMA,
        "authority": {
            "class": "observational_non_authoritative",
            "incremental_rss_semantics": "fresh_process_incremental_envelope_not_memory_ownership",
            "may_replace_capability_ram_budget": False,
            "may_replace_cpu_units": False,
            "may_replace_transition_cost_units": False,
            "may_satisfy_hard_budget": False,
            "may_change_safety": False,
            "may_change_qualification_authority": False,
        },
        "measurement_profile": asdict(profile),
        "measurement_profile_fingerprint": profile.fingerprint,
        "minimum_distinct_runs": minimum_distinct_runs,
        "percentile_method": PERCENTILE_METHOD,
        "capability_profiles": capability_profiles,
        "transition_profiles": transition_profiles,
        "structure_fingerprint": canonical_sha256(structure_payload),
    }
    result["evidence_fingerprint"] = canonical_sha256(result)
    return result


class CapabilityIsolationHarness:
    def __init__(self, project_root: str | Path, *, runs: int = 5, sampling_interval_us: int = 500, python_executable: str | None = None, hardware_evidence_path: str | Path | None = None, require_current_hardware_match: bool = False) -> None:
        if runs < 1:
            raise ValueError("GW-020 runs must be >= 1")
        self.root = Path(project_root).resolve()
        self.runs = runs
        self.sampling_interval_us = sampling_interval_us
        self.python_executable = python_executable
        self.hardware_evidence_path = None if hardware_evidence_path is None else Path(hardware_evidence_path).resolve()
        self.require_current_hardware_match = require_current_hardware_match

    def _hardware_binding(self) -> dict:
        if self.hardware_evidence_path is None:
            return {
                "mode": "unbound_local_reference",
                "hardware_identity_sha256": None,
                "source_hardware_evidence_fingerprint": None,
            }
        frozen = json.loads(self.hardware_evidence_path.read_text(encoding="utf-8"))
        hardware_sha = frozen.get("hardware_identity_sha256")
        evidence_sha = frozen.get("evidence_fingerprint")
        if not isinstance(hardware_sha, str) or len(hardware_sha) != 64:
            raise ValueError("GW-020 frozen GW-019 evidence lacks a valid hardware identity")
        if self.require_current_hardware_match:
            if sys.platform != "win32":
                raise RuntimeError("GW-020 current hardware verification is Windows-only")
            from .windows_gpu_evidence import NvidiaSmiWindowsProbe
            current = NvidiaSmiWindowsProbe().collect_identity().fingerprint
            if current != hardware_sha:
                raise RuntimeError(
                    f"GW-020 current hardware identity does not match frozen GW-019 evidence: expected={hardware_sha} actual={current}"
                )
        return {
            "mode": "verified_current_hardware_identity" if self.require_current_hardware_match else "frozen_hardware_identity_reference",
            "hardware_identity_sha256": hardware_sha,
            "source_hardware_evidence_fingerprint": evidence_sha,
        }

    def _manifest(self, relative: str) -> str:
        path = (self.root / relative).resolve()
        if self.root not in path.parents:
            raise ValueError("GW-020 manifest escapes project root")
        if not path.is_file():
            raise FileNotFoundError(path)
        return str(path)

    def run_reference(self) -> dict:
        fixture_path = self.root / "data" / "input" / "sample.txt"
        if not fixture_path.is_file():
            raise FileNotFoundError(fixture_path)
        fixture = {"kind": "bytes_file", "path": str(fixture_path)}

        capability_specs = [
            ("config/mission_capabilities/mission_analysis_rich_gpu.yaml", {"gpu_available": True}),
            ("config/mission_capabilities/mission_analysis_balanced_cpu.yaml", {}),
            ("config/mission_capabilities/mission_analysis_low_power_full.yaml", {}),
            ("config/mission_capabilities/mission_analysis_safe_state.yaml", {}),
        ]
        transition_specs = [
            {
                "source": "config/mission_capabilities/mission_analysis_low_power_full.yaml",
                "target": "config/mission_capabilities/mission_analysis_low_power_degraded.yaml",
                "transformer": None,
            },
            {
                "source": "config/mission_capabilities/mission_analysis_low_power_minimal.yaml",
                "target": "config/mission_capabilities/mission_analysis_safe_state.yaml",
                "transformer": None,
            },
            {
                "source": "config/stateful_capabilities/compress_fast_stateful.yaml",
                "target": "config/stateful_capabilities/compress_strong_stateful.yaml",
                "transformer": "config/state_transformers/compression_progress_v1_to_v2.yaml",
            },
        ]

        capability_runs: list[dict] = []
        transition_runs: list[dict] = []
        for run_index in range(1, self.runs + 1):
            for manifest, context in capability_specs:
                capability_runs.append(_invoke_worker({
                    "kind": "capability",
                    "run_id": f"cap-{run_index}-{Path(manifest).stem}",
                    "manifest": self._manifest(manifest),
                    "fixture": fixture,
                    "context": context,
                    "sampling_interval_us": self.sampling_interval_us,
                }, python_executable=self.python_executable))
            for spec in transition_specs:
                request = {
                    "kind": "transition",
                    "run_id": f"transition-{run_index}-{Path(spec['source']).stem}-to-{Path(spec['target']).stem}",
                    "source_manifest": self._manifest(spec["source"]),
                    "target_manifest": self._manifest(spec["target"]),
                    "fixture": fixture,
                    "source_context": {},
                    "cycle": 1,
                    "sampling_interval_us": self.sampling_interval_us,
                }
                if spec["transformer"]:
                    request["transformer_manifest"] = self._manifest(spec["transformer"])
                transition_runs.append(_invoke_worker(request, python_executable=self.python_executable))

        profiles = build_profiles(
            capability_runs=capability_runs,
            transition_runs=transition_runs,
            minimum_distinct_runs=self.runs,
        )
        hardware_binding = self._hardware_binding()
        scope = {
            "schema": "gestaltwandler.capability_isolation_scope.v1",
            "workload_class": "mission.analysis.reference_payload.v1",
            "environment_class": "fresh_python_process.capability_isolation.v1",
            "fixture_sha256": _fixture_fingerprint(fixture),
            "measurement_profile_fingerprint": profiles["measurement_profile_fingerprint"],
            **hardware_binding,
        }
        scope["scope_sha256"] = canonical_sha256({k: v for k, v in scope.items() if k != "scope_sha256"})
        result = {
            "schema": "gestaltwandler.gw020_reference_isolation_evidence.v1",
            "status": "COMPLETE",
            "runs_requested": self.runs,
            "capability_run_count": len(capability_runs),
            "transition_run_count": len(transition_runs),
            "capability_runs": capability_runs,
            "transition_runs": transition_runs,
            "scope": scope,
            "profiles": profiles,
            "scope_honesty": {
                "incremental_memory": "difference inside a fresh process around a bounded operation; not exclusive ownership or allocator accounting",
                "materialization": "separate import/materialization envelope measured before fixture execution",
                "execution": "exact capability callable only; resolver/composer excluded",
                "transition": "StateMigrationManager call after source state has been seeded; not OS unload/startup downtime",
                "gpu": "reference harness does not infer CUDA execution or per-capability VRAM",
                "authority": "evidence only; no hard-budget or qualification authority",
            },
        }
        result["structure_fingerprint"] = canonical_sha256({
            "schema": result["schema"],
            "scope_sha256": scope["scope_sha256"],
            "profiles_structure_fingerprint": profiles["structure_fingerprint"],
            "measurement_profile_fingerprint": profiles["measurement_profile_fingerprint"],
            "runs_requested": self.runs,
            "capability_structures": [r["structure_fingerprint"] for r in capability_runs],
            "transition_structures": [r["structure_fingerprint"] for r in transition_runs],
        })
        result["evidence_fingerprint"] = canonical_sha256(result)
        return result


def write_isolation_evidence(result: dict, path: str | Path) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def validate_isolation_evidence(
    result: dict,
    *,
    minimum_distinct_runs: int = 3,
    expected_hardware_identity_sha256: str | None = None,
    require_windows_working_set: bool = False,
    require_fresh_process_proof: bool = False,
) -> dict:
    """Fail-closed validation for a completed GW-020 isolation bundle."""
    if result.get("schema") != "gestaltwandler.gw020_reference_isolation_evidence.v1":
        raise ValueError("GW-020 isolation evidence schema mismatch")
    if result.get("status") != "COMPLETE":
        raise ValueError("GW-020 isolation evidence is not COMPLETE")

    scope = result.get("scope", {})
    claimed_scope = scope.get("scope_sha256")
    actual_scope = canonical_sha256({k: v for k, v in scope.items() if k != "scope_sha256"})
    if claimed_scope != actual_scope:
        raise ValueError("GW-020 isolation scope fingerprint mismatch")
    if expected_hardware_identity_sha256 is not None:
        if scope.get("hardware_identity_sha256") != expected_hardware_identity_sha256:
            raise ValueError("GW-020 isolation evidence hardware identity mismatch")
        if scope.get("mode") != "verified_current_hardware_identity":
            raise ValueError("GW-020 hardware evidence was not verified against current hardware")

    profiles = result.get("profiles", {})
    if profiles.get("authority", {}).get("may_satisfy_hard_budget") is not False:
        raise ValueError("GW-020 evidence must not gain hard-budget authority")
    if profiles.get("authority", {}).get("may_replace_capability_ram_budget") is not False:
        raise ValueError("GW-020 evidence must not replace capability RAM budgets")
    if int(profiles.get("minimum_distinct_runs", -1)) != int(minimum_distinct_runs):
        raise ValueError("GW-020 profile minimum-distinct-runs contract mismatch")

    all_runs = [*result.get("capability_runs", []), *result.get("transition_runs", [])]
    worker_instances: list[str] = []
    for run in all_runs:
        _validate_run_integrity(run)
        if require_fresh_process_proof:
            instance = run.get("worker_instance_nonce")
            if not isinstance(instance, str) or len(instance) < 16:
                raise ValueError("GW-020 fresh-process worker instance proof missing")
            worker_instances.append(instance)
        if require_windows_working_set:
            measurements = [run["materialization"]]
            measurements.append(run["execution"] if run["kind"] == "capability" else run["transition"])
            for measurement in measurements:
                for field in ("rss_before_bytes", "rss_after_bytes", "sampled_peak_rss_bytes"):
                    value = measurement.get(field)
                    if not isinstance(value, int) or value < 0:
                        raise ValueError(f"GW-020 Windows Working Set field missing/invalid: {field}")

    if require_fresh_process_proof and len(set(worker_instances)) != len(worker_instances):
        raise ValueError("GW-020 fresh-process proof reused a worker instance across runs")

    recomputed_profiles = build_profiles(
        capability_runs=list(result.get("capability_runs", [])),
        transition_runs=list(result.get("transition_runs", [])),
        minimum_distinct_runs=minimum_distinct_runs,
    )
    if canonical_sha256(profiles) != canonical_sha256(recomputed_profiles):
        raise ValueError("GW-020 aggregated profiles do not match raw-run evidence")

    for profile in [*profiles.get("capability_profiles", []), *profiles.get("transition_profiles", [])]:
        if int(profile.get("distinct_runs", 0)) < minimum_distinct_runs:
            raise ValueError("GW-020 profile does not meet minimum distinct fresh-process runs")
        if profile.get("eligible_for_evidence_use") is not True:
            raise ValueError("GW-020 profile is not eligible for evidence use")
        if profile.get("percentile_method") != PERCENTILE_METHOD:
            raise ValueError("GW-020 percentile method drift")

    structural_payload = {
        "scope_sha256": scope["scope_sha256"],
        "profiles_structure_fingerprint": profiles["structure_fingerprint"],
        "measurement_profile_fingerprint": profiles["measurement_profile_fingerprint"],
        "runs_requested": result["runs_requested"],
        "capability_structures": [r["structure_fingerprint"] for r in result["capability_runs"]],
        "transition_structures": [r["structure_fingerprint"] for r in result["transition_runs"]],
    }
    expected_structure = canonical_sha256({
        "schema": result["schema"],
        **structural_payload,
    })
    if result.get("structure_fingerprint") != expected_structure:
        raise ValueError("GW-020 top-level structural fingerprint mismatch")

    claimed_evidence = result.get("evidence_fingerprint")
    payload = dict(result)
    payload.pop("evidence_fingerprint", None)
    if claimed_evidence != canonical_sha256(payload):
        raise ValueError("GW-020 top-level evidence fingerprint mismatch")

    return {
        "schema": "gestaltwandler.gw020_isolation_validation.v1",
        "valid": True,
        "minimum_distinct_runs": minimum_distinct_runs,
        "hardware_identity_sha256": scope.get("hardware_identity_sha256"),
        "scope_sha256": scope["scope_sha256"],
        "measurement_profile_fingerprint": profiles["measurement_profile_fingerprint"],
        "structure_fingerprint": result["structure_fingerprint"],
        "evidence_fingerprint": result["evidence_fingerprint"],
        "capability_profiles": len(profiles.get("capability_profiles", [])),
        "transition_profiles": len(profiles.get("transition_profiles", [])),
        "authority": "observational_non_authoritative",
    }
