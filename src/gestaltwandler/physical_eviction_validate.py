from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .compact_dna import load_compact_registry, meta_sha256
from .experience import canonical_sha256
from .physical_eviction import (
    CHECKPOINT_SCHEMA,
    EVICTION_SCHEMA,
    REFERENCE_SCHEMA,
    RELOAD_SCHEMA,
    PhysicalEvictionPolicy,
    structural_reference_projection,
)
from .residency import RECLAMATION_SCHEMA, ResidencyPolicyContract
from .state_types import CanonicalState, validate_state_payload

VALIDATION_SCHEMA = "gestaltwandler.gw023_windows_physical_eviction_validation.v1"
FROZEN_GW022_RECLAMATION_RECEIPT = "876cb5512615592733ec932326031d559a7e712aeed607979032fbb676cd813b"
TARGET = "mission.analysis.low_power.full"


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _verify_fingerprinted(payload: dict[str, Any], *, label: str) -> str:
    work = dict(payload)
    claimed = str(work.pop("fingerprint"))
    _require(canonical_sha256(work) == claimed, f"GW-023 {label} fingerprint mismatch")
    return claimed


def _assert_artifact(worker: dict[str, Any], *, meta, expected_meta_sha: str, label: str) -> None:
    expected = {
        "capability_id": meta.id,
        "version": meta.version,
        "code_sha256": meta.code_sha256,
        "meta_sha256": expected_meta_sha,
    }
    for key, value in expected.items():
        _require(worker.get(key) == value, f"GW-023 {label} {key} mismatch")


def validate_hardware_runs(
    project_root: str | Path,
    run_dir: str | Path,
    *,
    expected_runs: int,
    hardware_identity: str,
) -> dict[str, Any]:
    root = Path(project_root).resolve()
    run_root = Path(run_dir).resolve()
    _require(expected_runs >= 1, "GW-023 expected_runs must be positive")
    files = sorted(run_root.glob("run_*.json"))
    _require(len(files) == expected_runs, f"GW-023 expected exactly {expected_runs} run files, got {len(files)}")

    policy = PhysicalEvictionPolicy.from_yaml(root / "config" / "eviction" / "physical_eviction_policy.yaml")
    residency_policy = ResidencyPolicyContract.from_yaml(root / "config" / "residency" / "residency_policy.yaml")
    _require(
        policy.parent_residency_policy_fingerprint == residency_policy.fingerprint,
        "GW-023 parent Residency Policy mismatch",
    )
    compact = load_compact_registry(root / "data" / "mission" / "mission_registry.gwdna")
    meta = compact.meta_for(TARGET)
    expected_meta_sha = meta_sha256(meta)

    structural: set[str] = set()
    reference_fingerprints: set[str] = set()
    worker_nonces: set[str] = set()
    summaries: list[dict[str, Any]] = []

    for index, path in enumerate(files, 1):
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        _require(data.get("schema") == REFERENCE_SCHEMA, f"Run {index}: reference schema mismatch")
        _require(data.get("authority") == "execution_body_lifecycle", f"Run {index}: authority mismatch")
        _require(data.get("policy_fingerprint") == policy.fingerprint, f"Run {index}: policy mismatch")
        _require(
            data.get("parent_residency_policy_fingerprint") == residency_policy.fingerprint,
            f"Run {index}: parent policy mismatch",
        )
        _require(data.get("registry_sha256") == compact.source_registry_sha256, f"Run {index}: Registry mismatch")
        _require(data.get("selected_capability") == TARGET, f"Run {index}: selected Capability mismatch")

        reference = dict(data)
        reference_claimed = str(reference.pop("reference_fingerprint"))
        _require(canonical_sha256(reference) == reference_claimed, f"Run {index}: reference fingerprint mismatch")
        _require(reference_claimed not in reference_fingerprints, f"Run {index}: replayed reference fingerprint")
        reference_fingerprints.add(reference_claimed)

        structural_claimed = str(data["structural_fingerprint"])
        _require(
            canonical_sha256(structural_reference_projection(data)) == structural_claimed,
            f"Run {index}: structural fingerprint mismatch",
        )
        structural.add(structural_claimed)

        logical = data["logical_reclamation"]
        _require(logical.get("schema") == RECLAMATION_SCHEMA, f"Run {index}: logical receipt schema mismatch")
        logical_fp = _verify_fingerprinted(logical, label=f"run {index} logical reclamation receipt")
        _require(
            logical_fp == FROZEN_GW022_RECLAMATION_RECEIPT,
            f"Run {index}: frozen GW-022 reclamation receipt drift",
        )
        _require(logical.get("policy_fingerprint") == residency_policy.fingerprint, f"Run {index}: logical parent policy mismatch")
        _require(logical.get("registry_sha256") == compact.source_registry_sha256, f"Run {index}: logical Registry mismatch")
        _require(logical.get("logical_reclamation_performed") is True, f"Run {index}: logical reclamation not performed")
        _require(logical.get("physical_unload_performed") is False, f"Run {index}: GW-022 unexpectedly claims physical unload")
        _require(logical.get("memory_reclaimed_bytes") is None, f"Run {index}: GW-022 unexpectedly claims reclaimed bytes")

        checkpoint = data["checkpoint"]
        _require(checkpoint.get("schema") == CHECKPOINT_SCHEMA, f"Run {index}: checkpoint schema mismatch")
        checkpoint_fp = _verify_fingerprinted(checkpoint, label=f"run {index} checkpoint")
        _require(checkpoint.get("capability_id") == TARGET, f"Run {index}: checkpoint capability mismatch")
        _require(checkpoint.get("version") == meta.version, f"Run {index}: checkpoint version mismatch")
        _require(checkpoint.get("code_sha256") == meta.code_sha256, f"Run {index}: checkpoint code mismatch")
        _require(checkpoint.get("meta_sha256") == expected_meta_sha, f"Run {index}: checkpoint MetaLayer mismatch")
        state_type = str(checkpoint["state_type"])
        _require(meta.state is not None and state_type in meta.state.schemas, f"Run {index}: checkpoint state contract mismatch")
        validate_state_payload(
            state_type=state_type,
            payload=checkpoint["state_payload"],
            schema=meta.state.schemas[state_type],
            capability_id=TARGET,
        )
        canonical = CanonicalState(type=state_type, payload=checkpoint["state_payload"], source_capability=TARGET)
        _require(canonical.digest() == checkpoint.get("state_digest"), f"Run {index}: checkpoint state digest mismatch")

        eviction = data["physical_eviction"]
        _require(eviction.get("schema") == EVICTION_SCHEMA, f"Run {index}: eviction receipt schema mismatch")
        eviction_fp = _verify_fingerprinted(eviction, label=f"run {index} physical eviction receipt")
        _require(eviction.get("capability_id") == TARGET, f"Run {index}: eviction capability mismatch")
        _require(eviction.get("policy_fingerprint") == policy.fingerprint, f"Run {index}: eviction policy mismatch")
        _require(eviction.get("logical_reclamation_receipt_fingerprint") == logical_fp, f"Run {index}: eviction/logical binding mismatch")
        _require(eviction.get("registry_sha256") == compact.source_registry_sha256, f"Run {index}: eviction Registry mismatch")
        _require(eviction.get("checkpoint_fingerprint") == checkpoint_fp, f"Run {index}: eviction/checkpoint binding mismatch")
        old_worker = eviction["worker_before"]
        _assert_artifact(old_worker, meta=meta, expected_meta_sha=expected_meta_sha, label=f"run {index} old worker")
        _require(checkpoint.get("source_worker_generation") == old_worker.get("generation"), f"Run {index}: checkpoint generation mismatch")
        _require(checkpoint.get("source_worker_nonce") == old_worker.get("worker_nonce"), f"Run {index}: checkpoint worker nonce mismatch")
        _require(eviction.get("graceful_shutdown_ack") is True, f"Run {index}: graceful shutdown was not acknowledged")
        _require(eviction.get("forced_termination") is False, f"Run {index}: forced termination was required")
        _require(eviction.get("exit_code") == 0, f"Run {index}: worker exit code mismatch")
        _require(eviction.get("process_terminated") is True, f"Run {index}: old worker not terminated")
        _require(eviction.get("execution_body_evicted") is True, f"Run {index}: execution body not evicted")
        _require(eviction.get("memory_reclaimed_bytes") is None, f"Run {index}: exact reclaimed bytes unexpectedly claimed")
        _require(eviction.get("physical_memory_reclamation_verified") is False, f"Run {index}: physical memory reclamation unexpectedly promoted")
        _require(eviction.get("active_worker_after") is False, f"Run {index}: old worker remained active")
        _require(eviction.get("underlying_compact_registry_materialized_after") is False, f"Run {index}: main Compact Registry was materialized")

        reload = data["reload"]
        _require(reload.get("schema") == RELOAD_SCHEMA, f"Run {index}: reload receipt schema mismatch")
        _verify_fingerprinted(reload, label=f"run {index} reload receipt")
        _require(reload.get("capability_id") == TARGET, f"Run {index}: reload capability mismatch")
        _require(reload.get("policy_fingerprint") == policy.fingerprint, f"Run {index}: reload policy mismatch")
        _require(reload.get("prior_eviction_fingerprint") == eviction_fp, f"Run {index}: reload/eviction binding mismatch")
        _require(reload.get("registry_sha256") == compact.source_registry_sha256, f"Run {index}: reload Registry mismatch")
        _require(reload.get("checkpoint_fingerprint") == checkpoint_fp, f"Run {index}: reload/checkpoint binding mismatch")
        _require(reload.get("old_worker") == old_worker, f"Run {index}: reload old-worker mismatch")
        new_worker = reload["new_worker"]
        _assert_artifact(new_worker, meta=meta, expected_meta_sha=expected_meta_sha, label=f"run {index} new worker")
        _require(reload.get("state_restored") is True, f"Run {index}: checkpoint was not restored")
        _require(reload.get("exact_artifact_identity_preserved") is True, f"Run {index}: artifact identity drifted")
        _require(int(new_worker["generation"]) == int(old_worker["generation"]) + 1, f"Run {index}: worker generation did not advance exactly once")
        _require(int(new_worker["pid"]) != int(old_worker["pid"]), f"Run {index}: old/new worker PID identical")
        _require(str(new_worker["worker_nonce"]) != str(old_worker["worker_nonce"]), f"Run {index}: old/new worker nonce identical")
        for nonce in (str(old_worker["worker_nonce"]), str(new_worker["worker_nonce"])):
            _require(nonce not in worker_nonces, f"Run {index}: worker nonce replay across hardware runs")
            worker_nonces.add(nonce)

        _require(data.get("state_continued_after_reload") is True, f"Run {index}: state continuity failed")
        _require(int(data["first_execution"]["cycles_completed"]) == 1, f"Run {index}: first state cycle mismatch")
        _require(int(data["second_execution"]["cycles_completed"]) == 2, f"Run {index}: second state cycle mismatch")
        _require(
            int(data["second_execution"]["bytes_processed"]) == int(data["first_execution"]["bytes_processed"]) * 2,
            f"Run {index}: state byte continuity mismatch",
        )

        main = data["main_process"]
        _require(main.get("target_module_loaded_before") is False, f"Run {index}: target module loaded in main process before")
        _require(main.get("target_module_loaded_after") is False, f"Run {index}: target module loaded in main process after")
        _require(main.get("underlying_compact_materialized_ids_after") == [], f"Run {index}: underlying Compact Registry materialized code")

        hw = data["hardware_observation"]
        _require(hw.get("enabled") is True, f"Run {index}: hardware observation disabled")
        _require(hw.get("observer") == "win32_working_set_v1", f"Run {index}: non-Windows Working Set observer")
        _require(int(hw.get("old_worker_pid")) == int(old_worker["pid"]), f"Run {index}: observed old PID mismatch")
        _require(int(hw.get("new_worker_pid")) == int(new_worker["pid"]), f"Run {index}: observed new PID mismatch")
        _require(hw.get("old_worker_working_set_before_eviction_bytes") is not None and int(hw["old_worker_working_set_before_eviction_bytes"]) > 0, f"Run {index}: missing pre-eviction Working Set")
        _require(hw.get("old_worker_working_set_after_eviction_bytes") is None, f"Run {index}: old PID still has observable Working Set")
        _require(hw.get("old_worker_process_absent_after_eviction") is True, f"Run {index}: old process absence not verified")
        _require(hw.get("new_worker_working_set_after_reload_bytes") is not None and int(hw["new_worker_working_set_after_reload_bytes"]) > 0, f"Run {index}: missing reloaded-worker Working Set")
        _require(hw.get("reload_wall_time_ns") is not None and int(hw["reload_wall_time_ns"]) > 0, f"Run {index}: missing reload wall time")
        _require(hw.get("memory_reclaimed_bytes") is None, f"Run {index}: hardware path unexpectedly claims exact reclaimed bytes")
        _require(hw.get("physical_memory_reclamation_verified") is False, f"Run {index}: hardware path unexpectedly promotes memory reclamation")

        boundaries = data["boundaries"]
        _require(boundaries.get("execution_body_process_termination_verified") is True, f"Run {index}: termination boundary false")
        _require(boundaries.get("python_main_process_module_unload_claimed") is False, f"Run {index}: main-process Python unload claim drift")
        _require(boundaries.get("memory_reclaimed_bytes_claimed") is False, f"Run {index}: reclaimed-byte claim drift")
        _require(boundaries.get("hard_feasibility_changed") is False, f"Run {index}: hard feasibility authority drift")
        _require(boundaries.get("safety_changed") is False, f"Run {index}: Safety authority drift")
        _require(boundaries.get("qualification_authority_changed") is False, f"Run {index}: Qualification authority drift")

        summaries.append({
            "run": index,
            "reference_fingerprint": reference_claimed,
            "old_worker_pid": int(old_worker["pid"]),
            "new_worker_pid": int(new_worker["pid"]),
            "old_worker_nonce": str(old_worker["worker_nonce"]),
            "new_worker_nonce": str(new_worker["worker_nonce"]),
            "old_worker_working_set_before_eviction_bytes": int(hw["old_worker_working_set_before_eviction_bytes"]),
            "new_worker_working_set_after_reload_bytes": int(hw["new_worker_working_set_after_reload_bytes"]),
            "reload_wall_time_ns": int(hw["reload_wall_time_ns"]),
        })

    _require(len(structural) == 1, "GW-023 structural fingerprint drift across hardware runs")
    _require(len(worker_nonces) == expected_runs * 2, "GW-023 hardware runs did not produce distinct worker instances")
    body = {
        "schema": VALIDATION_SCHEMA,
        "valid": True,
        "hardware_identity": hardware_identity,
        "expected_runs": expected_runs,
        "validated_runs": len(files),
        "policy_fingerprint": policy.fingerprint,
        "parent_residency_policy_fingerprint": residency_policy.fingerprint,
        "registry_sha256": compact.source_registry_sha256,
        "structural_fingerprint": next(iter(structural)),
        "distinct_reference_fingerprints": len(reference_fingerprints),
        "distinct_worker_nonces": len(worker_nonces),
        "memory_reclaimed_bytes_claimed": False,
        "physical_memory_reclamation_verified": False,
        "runs": summaries,
    }
    return {**body, "fingerprint": canonical_sha256(body)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate GW-023 Windows Physical Eviction hardware runs")
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--runs", type=int, required=True)
    parser.add_argument("--hardware-identity", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    result = validate_hardware_runs(
        args.project_root,
        args.run_dir,
        expected_runs=args.runs,
        hardware_identity=args.hardware_identity,
    )
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
