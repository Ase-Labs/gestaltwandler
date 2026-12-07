from __future__ import annotations

from pathlib import Path
import pytest

from gestaltwandler.compact_dna import load_compact_registry
from gestaltwandler.edge import EdgeBudgetCatalog
from gestaltwandler.experience import canonical_sha256
from gestaltwandler.goal_model import GoalModel
from gestaltwandler.mission import MissionReference
from gestaltwandler.resource_planning import IsolationPlanningEvidence, PlanningApplicationContext, ResourceAwareMissionResolver
from gestaltwandler.residency import (
    LifecycleAwareMissionResolver,
    ResidencyPolicyContract,
    ResidencyState,
    ReuseForecast,
)
from gestaltwandler.residency_cli import run_reference

ROOT = Path(__file__).resolve().parents[1]
BAL = "mission.analysis.balanced_cpu"
LOW = "mission.analysis.low_power.full"


def _inputs():
    registry = load_compact_registry(ROOT / "data" / "mission" / "mission_registry.gwdna")
    catalog = EdgeBudgetCatalog.from_yaml(ROOT / "config" / "mission" / "capability_budgets.yaml")
    goal = GoalModel.from_yaml(ROOT / "config" / "mission" / "goal.yaml")
    mission = MissionReference.from_yaml(ROOT / "config" / "mission" / "reference_mission.yaml")
    profile = mission.snapshots[1].profile
    evidence = IsolationPlanningEvidence.from_files(
        ROOT / "data" / "isolation" / "windows" / "windows_capability_isolation_evidence.json",
        ROOT / "config" / "resource_planning" / "planning_bridge_contract.yaml",
    )
    parent = ResourceAwareMissionResolver(evidence)
    application = PlanningApplicationContext.from_yaml(ROOT / "config" / "resource_planning" / "reference_application.yaml")
    policy = ResidencyPolicyContract.from_yaml(ROOT / "config" / "residency" / "residency_policy.yaml")
    state = ResidencyState()
    resolver = LifecycleAwareMissionResolver(parent, policy, state)
    parent_decision = parent.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application)
    feasible = {item.base.capability_id for item in parent_decision.evaluations if item.base.feasible}
    return registry, catalog, goal, profile, parent, application, policy, state, resolver, parent_decision, feasible


def _forecast(parent_decision, application, feasible, *, cycle=1, horizon=4, updates=None):
    uses = {cid: 0 for cid in feasible}
    if updates:
        uses.update(updates)
    return ReuseForecast.model_validate({
        "schema": "gestaltwandler.gw022_reuse_forecast.v1",
        "authority": "ranking_hint",
        "forecast_source": "external_explicit_v1",
        "cycle": cycle,
        "horizon_cycles": horizon,
        "profile_id": parent_decision.profile_id,
        "registry_sha256": parent_decision.registry_sha256,
        "goal_sha256": parent_decision.goal_sha256,
        "application_context_fingerprint": application.fingerprint,
        "expected_additional_uses": uses,
    })


def test_policy_preserves_authority_boundaries() -> None:
    policy = ResidencyPolicyContract.from_yaml(ROOT / "config" / "residency" / "residency_policy.yaml")
    assert policy.authority == "ranking_only"
    assert policy.physical_unload_supported is False
    assert policy.may_claim_memory_reclaimed is False
    assert policy.may_change_hard_feasibility is False
    assert policy.may_change_safety is False
    assert policy.may_change_qualification_authority is False


def test_parent_contract_and_scope_are_exactly_bound() -> None:
    *_, parent, application, policy, state, _resolver, _parent_decision, _feasible = _inputs()
    assert policy.parent_planning_contract_fingerprint == parent.contract.fingerprint
    assert policy.parent_application_scope_fingerprint == parent.contract.application.fingerprint
    bad = policy.model_copy(update={"parent_planning_contract_fingerprint": "0" * 64})
    with pytest.raises(ValueError, match="parent planning contract"):
        LifecycleAwareMissionResolver(parent, bad, state)


def test_one_shot_cold_body_keeps_parent_choice() -> None:
    registry, catalog, goal, profile, _parent, application, _policy, _state, resolver, parent_decision, feasible = _inputs()
    forecast = _forecast(parent_decision, application, feasible)
    decision = resolver.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application, forecast=forecast)
    assert parent_decision.selected_capability == BAL
    assert decision.selected_capability == BAL
    assert decision.hard_feasibility_changed is False


def test_sustained_reuse_can_amortize_cold_materialization_and_change_ranking() -> None:
    registry, catalog, goal, profile, _parent, application, _policy, _state, resolver, parent_decision, feasible = _inputs()
    forecast = _forecast(parent_decision, application, feasible, horizon=6, updates={LOW: 5})
    decision = resolver.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application, forecast=forecast)
    assert parent_decision.selected_capability == BAL
    assert decision.selected_capability == LOW
    low = next(item for item in decision.evaluations if item.capability_id == LOW)
    assert low.amortization_denominator == 6
    assert low.original_materialization_penalty == 4.0
    assert low.amortized_materialization_penalty == pytest.approx(4.0 / 6.0, abs=1e-9)


def test_lifecycle_never_changes_parent_hard_feasible_set() -> None:
    registry, catalog, goal, profile, _parent, application, _policy, _state, resolver, parent_decision, feasible = _inputs()
    forecast = _forecast(parent_decision, application, feasible, horizon=6, updates={LOW: 5})
    decision = resolver.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application, forecast=forecast)
    lifecycle_feasible = {item.capability_id for item in decision.evaluations if item.hard_feasible}
    assert lifecycle_feasible == feasible


def test_forecast_must_cover_exact_hard_feasible_cohort() -> None:
    registry, catalog, goal, profile, _parent, application, _policy, _state, resolver, parent_decision, feasible = _inputs()
    forecast = _forecast(parent_decision, application, feasible)
    bad = forecast.model_copy(update={"expected_additional_uses": {BAL: 0}})
    with pytest.raises(RuntimeError, match="cover exactly"):
        resolver.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application, forecast=bad)


def test_forecast_scope_drift_is_blocked() -> None:
    registry, catalog, goal, profile, _parent, application, _policy, _state, resolver, parent_decision, feasible = _inputs()
    forecast = _forecast(parent_decision, application, feasible)
    bad = forecast.model_copy(update={"goal_sha256": "0" * 64})
    with pytest.raises(RuntimeError, match="forecast goal mismatch"):
        resolver.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application, forecast=bad)


def test_forecast_fingerprint_is_canonical_for_mapping_order() -> None:
    *_rest, parent_decision, feasible = _inputs()
    application = _rest[5]
    first = _forecast(parent_decision, application, feasible, horizon=6, updates={LOW: 5, BAL: 0})
    second = first.model_copy(update={"expected_additional_uses": dict(reversed(list(first.expected_additional_uses.items())))})
    second = ReuseForecast.model_validate(second.model_dump(mode="json", by_alias=True))
    assert first.fingerprint == second.fingerprint


def test_decision_fingerprint_replays_from_serialized_payload() -> None:
    registry, catalog, goal, profile, _parent, application, _policy, _state, resolver, parent_decision, feasible = _inputs()
    forecast = _forecast(parent_decision, application, feasible, horizon=6, updates={LOW: 5})
    decision = resolver.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application, forecast=forecast)
    payload = decision.to_dict()
    claimed = payload.pop("fingerprint")
    assert canonical_sha256(payload) == claimed


def test_residency_observation_requires_real_materialization() -> None:
    registry, *_rest = _inputs()
    state = _rest[6]
    with pytest.raises(RuntimeError, match="before real materialization"):
        state.observe_use(registry=registry, capability_id=LOW, cycle=1)


def test_warm_horizon_blocks_early_reclamation() -> None:
    registry, _catalog, _goal, _profile, _parent, application, policy, state, _resolver, parent_decision, feasible = _inputs()
    registry.get(LOW).export_state()
    state.observe_use(registry=registry, capability_id=LOW, cycle=1)
    forecast = _forecast(parent_decision, application, feasible, cycle=3)
    assert state.evaluate_reclamation(registry=registry, policy=policy, parent_decision=parent_decision, forecast=forecast) == ()
    assert state.logical_resident_ids == (LOW,)


def test_expected_reuse_blocks_reclamation_even_after_warm_horizon() -> None:
    registry, _catalog, _goal, _profile, _parent, application, policy, state, _resolver, parent_decision, feasible = _inputs()
    registry.get(LOW).export_state()
    state.observe_use(registry=registry, capability_id=LOW, cycle=1)
    forecast = _forecast(parent_decision, application, feasible, cycle=5, updates={LOW: 1})
    assert state.evaluate_reclamation(registry=registry, policy=policy, parent_decision=parent_decision, forecast=forecast) == ()
    assert state.logical_resident_ids == (LOW,)


def test_protected_current_body_cannot_be_reclaimed() -> None:
    registry, _catalog, _goal, _profile, _parent, application, policy, state, _resolver, parent_decision, feasible = _inputs()
    registry.get(LOW).export_state()
    state.observe_use(registry=registry, capability_id=LOW, cycle=1)
    forecast = _forecast(parent_decision, application, feasible, cycle=5)
    receipts = state.evaluate_reclamation(registry=registry, policy=policy, parent_decision=parent_decision, forecast=forecast, protected_ids=(LOW,))
    assert receipts == ()
    assert state.logical_resident_ids == (LOW,)


def test_late_reclamation_is_logical_only_and_claims_no_memory() -> None:
    registry, _catalog, _goal, _profile, _parent, application, policy, state, _resolver, parent_decision, feasible = _inputs()
    registry.get(LOW).export_state()
    state.observe_use(registry=registry, capability_id=LOW, cycle=1)
    forecast = _forecast(parent_decision, application, feasible, cycle=4)
    receipts = state.evaluate_reclamation(registry=registry, policy=policy, parent_decision=parent_decision, forecast=forecast)
    assert len(receipts) == 1
    receipt = receipts[0]
    assert receipt.capability_id == LOW
    assert receipt.logical_reclamation_performed is True
    assert receipt.physical_unload_performed is False
    assert receipt.memory_reclaimed_bytes is None
    assert receipt.physically_materialized_after is True
    assert state.logical_resident_ids == ()
    assert LOW in registry.materialized_ids


def test_reclamation_receipt_fingerprint_is_replayable() -> None:
    registry, _catalog, _goal, _profile, _parent, application, policy, state, _resolver, parent_decision, feasible = _inputs()
    registry.get(LOW).export_state(); state.observe_use(registry=registry, capability_id=LOW, cycle=1)
    receipt = state.evaluate_reclamation(registry=registry, policy=policy, parent_decision=parent_decision, forecast=_forecast(parent_decision, application, feasible, cycle=4))[0]
    payload = receipt.to_dict(); claimed = payload.pop("fingerprint")
    assert canonical_sha256(payload) == claimed


def test_reference_proves_one_shot_reuse_amortization_and_logical_reclamation() -> None:
    result = run_reference(ROOT)
    assert result["cold_one_shot"]["selected_capability"] == BAL
    assert result["cold_sustained_reuse"]["selected_capability"] == LOW
    assert result["reclamation"]["receipts"][0]["physical_unload_performed"] is False
    assert result["reclamation"]["receipts"][0]["memory_reclaimed_bytes"] is None
    assert result["reclamation"]["state_after"]["logical_resident_ids"] == []
    assert LOW in result["reclamation"]["state_after"]["physically_materialized_ids"]


def test_forecast_cannot_amortize_over_unbounded_horizon() -> None:
    registry, catalog, goal, profile, _parent, application, _policy, _state, resolver, parent_decision, feasible = _inputs()
    forecast = _forecast(parent_decision, application, feasible, horizon=9, updates={LOW: 8})
    with pytest.raises(RuntimeError, match="horizon exceeds"):
        resolver.resolve(registry=registry, catalog=catalog, profile=profile, goal=goal, application_context=application, forecast=forecast)


def test_forecast_total_uses_cannot_exceed_mutually_exclusive_horizon() -> None:
    *_rest, parent_decision, feasible = _inputs()
    application = _rest[5]
    with pytest.raises(ValueError, match="mutually exclusive expected uses"):
        _forecast(parent_decision, application, feasible, horizon=6, updates={BAL: 4, LOW: 4})


def test_forecast_is_revalidated_at_use_boundary_after_mapping_mutation() -> None:
    registry, catalog, goal, profile, _parent, application, _policy, _state, resolver, parent_decision, feasible = _inputs()
    forecast = _forecast(parent_decision, application, feasible, horizon=6, updates={LOW: 5})
    # frozen=True does not recursively freeze dict values; pre-use validation must catch this.
    forecast.expected_additional_uses[BAL] = 6
    with pytest.raises(ValueError, match="mutually exclusive expected uses"):
        resolver.resolve(
            registry=registry, catalog=catalog, profile=profile, goal=goal,
            application_context=application, forecast=forecast,
        )


def test_residency_time_cannot_move_backwards() -> None:
    registry, _catalog, _goal, _profile, _parent, _application, _policy, state, _resolver, _parent_decision, _feasible = _inputs()
    registry.get(LOW).export_state()
    state.observe_use(registry=registry, capability_id=LOW, cycle=10)
    with pytest.raises(RuntimeError, match="time may not move backwards"):
        state.observe_use(registry=registry, capability_id=LOW, cycle=2)


def test_reclamation_revalidates_forecast_scope_and_parent_integrity() -> None:
    registry, _catalog, _goal, _profile, _parent, application, policy, state, _resolver, parent_decision, feasible = _inputs()
    registry.get(LOW).export_state()
    state.observe_use(registry=registry, capability_id=LOW, cycle=1)
    bad = _forecast(parent_decision, application, feasible, cycle=4).model_copy(update={"goal_sha256": "0" * 64})
    with pytest.raises(RuntimeError, match="forecast goal mismatch"):
        state.evaluate_reclamation(
            registry=registry, policy=policy, parent_decision=parent_decision, forecast=bad
        )

    good = _forecast(parent_decision, application, feasible, cycle=4)
    parent_decision.profile["id"] = "tampered.profile"
    with pytest.raises(RuntimeError, match="parent planning decision integrity mismatch"):
        state.evaluate_reclamation(
            registry=registry, policy=policy, parent_decision=parent_decision, forecast=good
        )


def test_reclamation_receipt_binds_policy_forecast_parent_registry_and_state_transition() -> None:
    registry, _catalog, _goal, _profile, _parent, application, policy, state, _resolver, parent_decision, feasible = _inputs()
    registry.get(LOW).export_state()
    state.observe_use(registry=registry, capability_id=LOW, cycle=1)
    before = state.snapshot(registry)["fingerprint"]
    forecast = _forecast(parent_decision, application, feasible, cycle=4)
    receipt = state.evaluate_reclamation(
        registry=registry, policy=policy, parent_decision=parent_decision, forecast=forecast
    )[0]
    after = state.snapshot(registry)["fingerprint"]
    assert receipt.policy_fingerprint == policy.fingerprint
    assert receipt.forecast_fingerprint == forecast.fingerprint
    assert receipt.parent_decision_fingerprint == parent_decision.fingerprint
    assert receipt.registry_sha256 == registry.source_registry_sha256
    assert receipt.residency_state_before_fingerprint == before
    assert receipt.residency_state_after_fingerprint == after
    payload = receipt.to_dict(); claimed = payload.pop("fingerprint")
    assert canonical_sha256(payload) == claimed


def test_forecast_source_is_explicit_external_ranking_hint_only() -> None:
    *_rest, policy, _state, _resolver, parent_decision, feasible = _inputs()
    application = _rest[5]
    forecast = _forecast(parent_decision, application, feasible)
    assert policy.accepted_forecast_source == "external_explicit_v1"
    assert forecast.forecast_source == "external_explicit_v1"
    assert forecast.authority == "ranking_hint"


def test_reference_preserves_temporal_residency_snapshots() -> None:
    result = run_reference(ROOT)
    before_reclamation = result["after_real_materialization"]["residency"]
    after_reclamation = result["reclamation"]["state_after"]
    assert before_reclamation["logical_resident_ids"] == [LOW]
    assert before_reclamation["entries"][0]["logical_resident"] is True
    assert before_reclamation["last_cycle_seen"] == 1
    assert after_reclamation["logical_resident_ids"] == []
    assert after_reclamation["entries"][0]["logical_resident"] is False
    assert after_reclamation["last_cycle_seen"] == 4
