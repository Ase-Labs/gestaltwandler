from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

from .edge import EdgeBudgetCatalog
from .experience import canonical_sha256
from .goal_model import GoalModel
from .mission import MissionReference
from .physical_eviction import (
    PhysicalEvictionPolicy,
    ProcessIsolatedCompactRegistry,
    REFERENCE_SCHEMA,
    observe_process_working_set_bytes,
    structural_reference_projection,
)
from .resource_planning import IsolationPlanningEvidence, PlanningApplicationContext, ResourceAwareMissionResolver
from .residency import LifecycleAwareMissionResolver, ResidencyPolicyContract, ResidencyState, ReuseForecast

TARGET = "mission.analysis.low_power.full"
TARGET_MODULE = "gestaltwandler.mission_implementations"


def _forecast(*, cycle: int, parent, application, uses: dict[str, int], horizon: int = 4) -> ReuseForecast:
    return ReuseForecast.model_validate({
        "schema": "gestaltwandler.gw022_reuse_forecast.v1",
        "authority": "ranking_hint",
        "forecast_source": "external_explicit_v1",
        "cycle": cycle,
        "horizon_cycles": horizon,
        "profile_id": parent.profile_id,
        "registry_sha256": parent.registry_sha256,
        "goal_sha256": parent.goal_sha256,
        "application_context_fingerprint": application.fingerprint,
        "expected_additional_uses": uses,
    })


def run_reference(project_root: str | Path, *, hardware_observe: bool = False) -> dict:
    root = Path(project_root).resolve()
    policy = PhysicalEvictionPolicy.from_yaml(root / "config" / "eviction" / "physical_eviction_policy.yaml")
    registry = ProcessIsolatedCompactRegistry.from_file(root / "data" / "mission" / "mission_registry.gwdna", policy)
    manager = registry.manager
    catalog = EdgeBudgetCatalog.from_yaml(root / "config" / "mission" / "capability_budgets.yaml")
    goal = GoalModel.from_yaml(root / "config" / "mission" / "goal.yaml")
    mission = MissionReference.from_yaml(root / "config" / "mission" / "reference_mission.yaml")
    profile = mission.snapshots[1].profile
    evidence = IsolationPlanningEvidence.from_files(
        root / "data" / "isolation" / "windows" / "windows_capability_isolation_evidence.json",
        root / "config" / "resource_planning" / "planning_bridge_contract.yaml",
    )
    parent = ResourceAwareMissionResolver(evidence)
    application = PlanningApplicationContext.from_yaml(root / "config" / "resource_planning" / "reference_application.yaml")
    residency_policy = ResidencyPolicyContract.from_yaml(root / "config" / "residency" / "residency_policy.yaml")
    if policy.parent_residency_policy_fingerprint != residency_policy.fingerprint:
        raise RuntimeError("GW-023 parent Residency Policy fingerprint mismatch")
    state = ResidencyState()
    lifecycle = LifecycleAwareMissionResolver(parent, residency_policy, state)
    target_module_loaded_before = TARGET_MODULE in sys.modules

    try:
        parent_cold = parent.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application)
        feasible = {item.base.capability_id for item in parent_cold.evaluations if item.base.feasible}
        uses = {cid: 0 for cid in feasible}
        uses[TARGET] = 5
        forecast = _forecast(cycle=1, parent=parent_cold, application=application, uses=uses, horizon=6)
        decision = lifecycle.resolve(
            registry=registry, catalog=catalog, profile=profile, goal=goal,
            application_context=application, forecast=forecast,
        )
        if decision.selected_capability != TARGET:
            raise RuntimeError("GW-023 reference did not select expected lifecycle capability")

        payload = (root / "data" / "input" / "sample.txt").read_bytes()
        first = registry.get(TARGET).execute(payload, {"gpu_available": False})
        if TARGET not in registry.materialized_ids:
            raise RuntimeError("GW-023 worker body was not materialized after execution")
        if TARGET in registry.compact.materialized_ids:
            raise RuntimeError("GW-023 implementation leaked into main Compact Registry")
        state.observe_use(registry=registry, capability_id=TARGET, cycle=1)
        worker_before = manager.worker_identity(TARGET)
        if worker_before is None or not worker_before.pid:
            raise RuntimeError("GW-023 missing worker identity")
        ws_before = observe_process_working_set_bytes(worker_before.pid) if hardware_observe else None

        parent_warm = parent.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application)
        no_reuse = _forecast(cycle=4, parent=parent_warm, application=application, uses={cid: 0 for cid in feasible})
        logical_receipts = state.evaluate_reclamation(
            registry=registry, policy=residency_policy, parent_decision=parent_warm, forecast=no_reuse
        )
        logical = next((r for r in logical_receipts if r.capability_id == TARGET), None)
        if logical is None:
            raise RuntimeError("GW-023 reference did not produce GW-022 logical reclamation receipt")

        physical = manager.evict_after_logical_reclamation(
            capability_id=TARGET, logical_receipt=logical, residency=state, registry_view=registry
        )
        checkpoint = manager._checkpoints[TARGET]
        ws_after_old = observe_process_working_set_bytes(worker_before.pid) if hardware_observe else None

        reload_start = time.perf_counter_ns()
        reload_receipt = manager.reload(TARGET)
        reload_wall_ns = time.perf_counter_ns() - reload_start
        worker_after = manager.worker_identity(TARGET)
        if worker_after is None:
            raise RuntimeError("GW-023 reload did not leave active worker")
        ws_after_reload = observe_process_working_set_bytes(worker_after.pid) if hardware_observe else None
        second = registry.get(TARGET).execute(payload, {"gpu_available": False})
        state.observe_use(registry=registry, capability_id=TARGET, cycle=5)
        state_continued = (
            int(first["cycles_completed"]) == 1
            and int(second["cycles_completed"]) == 2
            and int(second["bytes_processed"]) == int(first["bytes_processed"]) * 2
        )
        if not state_continued:
            raise RuntimeError("GW-023 checkpoint restore did not preserve mission state")

        result = {
            "schema": REFERENCE_SCHEMA,
            "authority": "execution_body_lifecycle",
            "policy_fingerprint": policy.fingerprint,
            "parent_residency_policy_fingerprint": residency_policy.fingerprint,
            "registry_sha256": registry.source_registry_sha256,
            "selected_capability": TARGET,
            "first_execution": first,
            "logical_reclamation": logical.to_dict(),
            "checkpoint": checkpoint.to_dict(),
            "physical_eviction": physical.to_dict(),
            "reload": reload_receipt.to_dict(),
            "second_execution": second,
            "state_continued_after_reload": state_continued,
            "main_process": {
                "target_module": TARGET_MODULE,
                "target_module_loaded_before": target_module_loaded_before,
                "target_module_loaded_after": TARGET_MODULE in sys.modules,
                "underlying_compact_materialized_ids_after": list(registry.compact.materialized_ids),
                "active_worker_ids_after_reload": list(registry.materialized_ids),
            },
            "hardware_observation": {
                "enabled": hardware_observe,
                "observer": "win32_working_set_v1" if sys.platform == "win32" else "procfs_rss_v1",
                "old_worker_pid": worker_before.pid,
                "old_worker_working_set_before_eviction_bytes": ws_before,
                "old_worker_working_set_after_eviction_bytes": ws_after_old,
                "old_worker_process_absent_after_eviction": ws_after_old is None if hardware_observe else None,
                "new_worker_pid": worker_after.pid,
                "new_worker_working_set_after_reload_bytes": ws_after_reload,
                "reload_wall_time_ns": reload_wall_ns if hardware_observe else None,
                "memory_reclaimed_bytes": None,
                "physical_memory_reclamation_verified": False,
            },
            "boundaries": {
                "execution_body_process_termination_verified": physical.process_terminated,
                "python_main_process_module_unload_claimed": False,
                "memory_reclaimed_bytes_claimed": False,
                "hard_feasibility_changed": False,
                "safety_changed": False,
                "qualification_authority_changed": False,
            },
        }
        structural = structural_reference_projection(result)
        result["structural_fingerprint"] = canonical_sha256(structural)
        result["reference_fingerprint"] = canonical_sha256(result)
        return result
    finally:
        manager.shutdown_all()


def main() -> None:
    parser = argparse.ArgumentParser(description="GW-023 Physical Eviction / Reclamation Architecture")
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--output")
    parser.add_argument("--hardware-observe", action="store_true")
    args = parser.parse_args()
    result = run_reference(args.project_root, hardware_observe=args.hardware_observe)
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()
