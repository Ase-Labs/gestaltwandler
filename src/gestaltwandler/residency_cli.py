from __future__ import annotations

import argparse
import json
from pathlib import Path

from .compact_dna import load_compact_registry
from .edge import EdgeBudgetCatalog
from .experience import canonical_sha256
from .goal_model import GoalModel
from .mission import MissionReference
from .resource_planning import IsolationPlanningEvidence, PlanningApplicationContext, ResourceAwareMissionResolver
from .residency import LifecycleAwareMissionResolver, ResidencyPolicyContract, ResidencyState, ReuseForecast, REFERENCE_SCHEMA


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


def run_reference(project_root: str | Path) -> dict:
    root = Path(project_root).resolve()
    registry = load_compact_registry(root / "data" / "mission" / "mission_registry.gwdna")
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
    policy = ResidencyPolicyContract.from_yaml(root / "config" / "residency" / "residency_policy.yaml")
    state = ResidencyState()
    resolver = LifecycleAwareMissionResolver(parent, policy, state)

    parent_cold = parent.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application)
    ids = {item.base.capability_id for item in parent_cold.evaluations if item.base.feasible}
    one_shot = _forecast(cycle=1, parent=parent_cold, application=application, uses={cid: 0 for cid in ids})
    cold_one_shot = resolver.resolve(
        registry=registry, catalog=catalog, profile=profile, goal=goal,
        application_context=application, forecast=one_shot,
    )

    sustained_uses = {cid: 0 for cid in ids}
    sustained_uses["mission.analysis.low_power.full"] = 5
    sustained = _forecast(cycle=1, parent=parent_cold, application=application, uses=sustained_uses, horizon=6)
    cold_sustained = resolver.resolve(
        registry=registry, catalog=catalog, profile=profile, goal=goal,
        application_context=application, forecast=sustained,
    )

    selected = cold_sustained.selected_capability
    if selected != "mission.analysis.low_power.full":
        raise RuntimeError("GW-022 reference reuse horizon did not select expected capability")
    registry.get(selected).export_state()  # real deferred materialization
    state.observe_use(registry=registry, capability_id=selected, cycle=1)

    parent_after_materialize = parent.resolve(
        registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application
    )
    warm_uses = {cid: 0 for cid in ids}
    warm_uses[selected] = 2
    warm_forecast = _forecast(cycle=2, parent=parent_after_materialize, application=application, uses=warm_uses)
    warm_decision = resolver.resolve(
        registry=registry, catalog=catalog, profile=profile, goal=goal,
        application_context=application, forecast=warm_forecast,
    )
    after_materialization_state = state.snapshot(registry)

    no_reuse = _forecast(cycle=4, parent=parent_after_materialize, application=application, uses={cid: 0 for cid in ids})
    receipts = state.evaluate_reclamation(
        registry=registry, policy=policy, parent_decision=parent_after_materialize, forecast=no_reuse
    )
    after_reclamation = state.snapshot(registry)

    result = {
        "schema": REFERENCE_SCHEMA,
        "authority": "ranking_only",
        "policy_fingerprint": policy.fingerprint,
        "parent_planning_contract_fingerprint": parent.contract.fingerprint,
        "application_scope_fingerprint": parent.contract.application.fingerprint,
        "cold_one_shot": cold_one_shot.to_dict(),
        "cold_sustained_reuse": cold_sustained.to_dict(),
        "after_real_materialization": {
            "materialized_ids": list(registry.materialized_ids),
            "residency": after_materialization_state,
            "decision": warm_decision.to_dict(),
        },
        "reclamation": {
            "cycle": 4,
            "receipts": [receipt.to_dict() for receipt in receipts],
            "state_after": after_reclamation,
        },
        "boundaries": {
            "hard_feasibility_changed": False,
            "physical_unload_performed": False,
            "memory_reclaimed_bytes_known": False,
            "logical_reclamation_is_physical_memory_reclamation": False,
            "materialization_evidence_authority": "ranking_only",
            "reuse_forecast_authority": "ranking_hint",
        },
    }
    result["reference_fingerprint"] = canonical_sha256(result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="GW-022 Materialization Lifecycle / Residency Policy")
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--output")
    args = parser.parse_args()
    result = run_reference(args.project_root)
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()
