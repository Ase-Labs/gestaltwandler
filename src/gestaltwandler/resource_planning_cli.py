from __future__ import annotations

import argparse
import json
from pathlib import Path

from .compact_dna import load_compact_registry
from .edge import EdgeBudgetCatalog
from .experience import canonical_sha256
from .goal_model import GoalModel
from .mission import MissionReference
from .resource_planning import (
    IsolationPlanningEvidence,
    PlanningApplicationContext,
    ResourceAwareMissionResolver,
    TransformerIdentityCatalog,
    REFERENCE_SCHEMA,
)


def run_reference(project_root: str | Path) -> dict:
    root = Path(project_root).resolve()
    registry = load_compact_registry(root / "data" / "mission" / "mission_registry.gwdna")
    catalog = EdgeBudgetCatalog.from_yaml(root / "config" / "mission" / "capability_budgets.yaml")
    goal = GoalModel.from_yaml(root / "config" / "mission" / "goal.yaml")
    mission = MissionReference.from_yaml(root / "config" / "mission" / "reference_mission.yaml")
    profile = mission.snapshots[1].profile  # GPU lost: balanced_cpu and low_power.full are feasible.
    planning = IsolationPlanningEvidence.from_files(
        root / "data" / "isolation" / "windows" / "windows_capability_isolation_evidence.json",
        root / "config" / "resource_planning" / "planning_bridge_contract.yaml",
    )
    resolver = ResourceAwareMissionResolver(planning)
    application_context = PlanningApplicationContext.from_yaml(
        root / "config" / "resource_planning" / "reference_application.yaml"
    )

    if registry.materialized_count != 0:
        raise RuntimeError("GW-021 reference registry must start with zero executable materializations")

    cold = resolver.resolve(
        registry=registry, catalog=catalog, profile=profile, goal=goal,
        application_context=application_context,
    )

    # Materialize exactly one feasible analysis through a frozen state access path.
    # This is a real executable materialization, not a synthetic marker.
    low = registry.get("mission.analysis.low_power.full")
    low.export_state()
    low_warm_ids = registry.materialized_ids
    low_warm = resolver.resolve(
        registry=registry, catalog=catalog, profile=profile, goal=goal,
        application_context=application_context,
    )

    # Materialize the base-score winner too. Once both are resident, the one-time
    # materialization advantage disappears and the base planning preference can win again.
    balanced = registry.get("mission.analysis.balanced_cpu")
    balanced.export_state()
    both_warm_ids = registry.materialized_ids
    both_warm = resolver.resolve(
        registry=registry, catalog=catalog, profile=profile, goal=goal,
        application_context=application_context,
    )

    known_transitions = [
        resolver.known_transition_signal(
            registry=registry,
            source_id="mission.analysis.low_power.full",
            target_id="mission.analysis.low_power.degraded",
        ),
        resolver.known_transition_signal(
            registry=registry,
            source_id="mission.analysis.low_power.minimal",
            target_id="mission.analysis.safe_state",
        ),
    ]
    stateful_registry = load_compact_registry(root / "data" / "compact_dna" / "stateful_registry.gwdna")
    transformer_catalog = TransformerIdentityCatalog.from_manifest_dir(
        root / "config" / "state_transformers"
    )
    known_transitions.append(
        resolver.known_transition_signal(
            registry=stateful_registry,
            source_id="compress.fast.stateful",
            target_id="compress.strong.stateful",
            transformer_catalog=transformer_catalog,
        )
    )

    result = {
        "schema": REFERENCE_SCHEMA,
        "authority": "ranking_only",
        "hard_feasibility_changed": False,
        "source_evidence_fingerprint": planning.contract.source.evidence_fingerprint,
        "contract_fingerprint": planning.contract.fingerprint,
        "application_scope_fingerprint": planning.contract.application.fingerprint,
        "application_context_fingerprint": application_context.fingerprint,
        "profile": profile.model_dump(mode="json"),
        "cold": cold.to_dict(),
        "low_power_only_materialized": {
            "materialized_ids": list(low_warm_ids),
            "decision": low_warm.to_dict(),
        },
        "balanced_and_low_power_materialized": {
            "materialized_ids": list(both_warm_ids),
            "decision": both_warm.to_dict(),
        },
        "known_exact_transition_evidence": known_transitions,
        "boundaries": {
            "incremental_working_set_is_memory_ownership": False,
            "observed_values_may_replace_ram_peak_mb": False,
            "observed_values_may_replace_cpu_units": False,
            "observed_transition_values_may_replace_transition_cost_units": False,
            "may_change_hard_feasibility": False,
            "may_change_safety": False,
            "may_change_qualification_authority": False,
            "transition_dimensions_require_complete_exact_pair_coverage": True,
        },
    }
    result["reference_fingerprint"] = canonical_sha256(result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="GW-021 Capability Resource Planning Bridge")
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
