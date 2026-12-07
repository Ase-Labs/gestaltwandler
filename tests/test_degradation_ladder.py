from pathlib import Path
import zlib

import pytest
from pydantic import ValidationError

from gestaltwandler.bootstrap import load_registry
from gestaltwandler.capability_package import CapabilityPackage
from gestaltwandler.capability_registry import CapabilityRegistry
from gestaltwandler.degradation import (
    DegradationController,
    DegradationFloorReached,
    DegradationLadder,
    DegradationPolicyError,
    DegradationRequest,
    DegradationTriggerError,
)
from gestaltwandler.meta_schema import DegradationSpec
from gestaltwandler.runtime_executor import RuntimeExecutor

ROOT = Path(__file__).resolve().parents[1]


def _registry():
    return load_registry(
        ROOT / "config" / "capabilities",
        ROOT / "config" / "degradation_capabilities",
    )


def _ladder(registry=None):
    registry = registry or _registry()
    return DegradationLadder.from_registry(registry, start_capability="compress.full")


def _context_factory(tmp_path):
    def factory(cycle, gestalt):
        return {
            "input_file": str(ROOT / "data" / "input" / "sample.txt"),
            "output_file": str(tmp_path / f"degradation_cycle_{cycle}.zlib"),
        }
    return factory


def test_meta_layer_builds_exact_frozen_five_level_ladder():
    ladder = _ladder()
    assert [cap.meta.degradation.level for cap in ladder.levels] == [
        "full", "degraded", "fallback", "minimal", "safe_state"
    ]
    assert ladder.capability_ids == (
        "compress.full",
        "compress.degraded",
        "compress.fallback_tier",
        "compress.minimal",
        "compress.safe_state",
    )


def test_full_to_safe_state_executes_one_declared_step_per_cycle_and_is_lossless(tmp_path):
    registry = _registry()
    ladder = _ladder(registry)
    result = DegradationController(executor=RuntimeExecutor()).run(
        source=registry.get("data.source"),
        sink=registry.get("store.data"),
        ladder=ladder,
        requests=tuple(DegradationRequest("resource_limit", "cpu") for _ in range(4)),
        context_factory=_context_factory(tmp_path),
    )
    assert [cycle.level for cycle in result.cycles] == [
        "full", "degraded", "fallback", "minimal", "safe_state"
    ]
    assert len(result.degradation_events) == 4
    original = (ROOT / "data" / "input" / "sample.txt").read_bytes()
    for cycle in result.cycles:
        encoded = Path(cycle.execution.output["path"]).read_bytes()
        assert zlib.decompress(encoded) == original


def test_fallback_ladder_tier_is_not_gw003_fallback_operator(tmp_path):
    registry = _registry()
    result = DegradationController(executor=RuntimeExecutor()).run(
        source=registry.get("data.source"),
        sink=registry.get("store.data"),
        ladder=_ladder(registry),
        requests=tuple(DegradationRequest("resource_limit", "cpu") for _ in range(2)),
        context_factory=_context_factory(tmp_path),
    )
    fallback_cycle = result.cycles[-1]
    assert fallback_cycle.level == "fallback"
    assert fallback_cycle.gestalt.transform.meta.id == "compress.fallback_tier"
    assert fallback_cycle.execution.fallback_events == ()
    assert "??" not in fallback_cycle.gestalt.pipeline.capability_ids[1]


def test_no_trigger_keeps_current_level_without_fake_event(tmp_path):
    registry = _registry()
    result = DegradationController(executor=RuntimeExecutor()).run(
        source=registry.get("data.source"),
        sink=registry.get("store.data"),
        ladder=_ladder(registry),
        requests=(None, DegradationRequest("resource_limit", "cpu"), None),
        context_factory=_context_factory(tmp_path),
    )
    assert [c.level for c in result.cycles] == ["full", "full", "degraded", "degraded"]
    assert len(result.degradation_events) == 1
    assert result.degradation_events[0].cycle == 3


def test_trigger_drift_is_blocked_by_current_capability_meta():
    registry = _registry()
    ladder = _ladder(registry)
    with pytest.raises(DegradationTriggerError, match="not declared"):
        ladder.step(registry.get("compress.full"), request=DegradationRequest("timeout"))


def test_safe_state_is_terminal_and_cannot_degrade_further():
    registry = _registry()
    ladder = _ladder(registry)
    with pytest.raises(DegradationFloorReached, match="floor"):
        ladder.step(registry.get("compress.safe_state"), request=DegradationRequest("resource_limit", "cpu"))


def test_schema_blocks_nonterminal_level_without_next_target():
    with pytest.raises(ValidationError, match="requires next_capability"):
        DegradationSpec(level="full", when=["resource_limit"])


def test_schema_blocks_safe_state_with_hidden_next_target():
    with pytest.raises(ValidationError, match="terminal"):
        DegradationSpec(
            level="safe_state",
            next_capability="compress.full",
            when=["resource_limit"],
        )


def test_ladder_rejects_meta_level_skip_even_when_target_exists():
    base = _registry()
    source = base.get("compress.full")
    bad_meta = source.meta.model_copy(
        update={
            "degradation": DegradationSpec(
                level="full",
                next_capability="compress.minimal",
                when=["resource_limit"],
                resource_relief=["cpu"],
            )
        }
    )
    registry = CapabilityRegistry()
    for cap in base.all():
        registry.register(CapabilityPackage(bad_meta, cap.execute) if cap.meta.id == source.meta.id else cap)
    with pytest.raises(DegradationPolicyError, match="Expected degradation level degraded"):
        DegradationLadder.from_registry(registry, start_capability="compress.full")


def test_ladder_rejects_contract_drift_in_declared_next_capability():
    base = _registry()
    target = base.get("compress.degraded")
    bad_meta = target.meta.model_copy(update={"provides": ["something_else"]})
    registry = CapabilityRegistry()
    for cap in base.all():
        registry.register(CapabilityPackage(bad_meta, cap.execute) if cap.meta.id == target.meta.id else cap)
    with pytest.raises(DegradationPolicyError, match="changes provides contract"):
        DegradationLadder.from_registry(registry, start_capability="compress.full")


def test_capability_without_meta_degradation_cannot_be_used_as_hidden_ladder_start():
    registry = _registry()
    with pytest.raises(DegradationPolicyError, match="must start"):
        DegradationLadder.from_registry(registry, start_capability="compress.fast")


def test_each_degradation_event_is_auditable_and_names_meta_declared_target(tmp_path):
    registry = _registry()
    result = DegradationController(executor=RuntimeExecutor()).run(
        source=registry.get("data.source"),
        sink=registry.get("store.data"),
        ladder=_ladder(registry),
        requests=(DegradationRequest("resource_limit", "cpu"),),
        context_factory=_context_factory(tmp_path),
    )
    event = result.degradation_events[0]
    spec = registry.get(event.source_capability).meta.degradation
    assert spec is not None
    assert event.target_capability == spec.next_capability
    assert event.source_level == "full"
    assert event.target_level == "degraded"
    assert event.trigger == "resource_limit"


def _stateful_degradation_registry():
    from gestaltwandler.meta_schema import DegradationSpec, ResourceProfile
    from gestaltwandler.stateful_implementations import StatefulFastCompressor

    base = load_registry(ROOT / "config" / "capabilities")
    stateful = load_registry(ROOT / "config" / "stateful_capabilities").get(
        "compress.fast.stateful"
    )
    registry = CapabilityRegistry()
    registry.register(base.get("data.source"))
    registry.register(base.get("store.data"))
    ids = [
        ("compress.stateful.full", "full", "compress.stateful.degraded"),
        ("compress.stateful.degraded", "degraded", "compress.stateful.fallback"),
        ("compress.stateful.fallback", "fallback", "compress.stateful.minimal"),
        ("compress.stateful.minimal", "minimal", "compress.stateful.safe"),
        ("compress.stateful.safe", "safe_state", None),
    ]
    for cid, level, nxt in ids:
        spec = DegradationSpec(
            level=level,
            next_capability=nxt,
            when=[] if nxt is None else ["resource_limit"],
            resource_relief=[] if nxt is None else ["cpu"],
        )
        cpu_by_level = {
            "full": 0.5,
            "degraded": 0.4,
            "fallback": 0.3,
            "minimal": 0.2,
            "safe_state": 0.1,
        }
        resources = ResourceProfile(
            cpu_cost=cpu_by_level[level],
            storage_factor=stateful.meta.resources.storage_factor,
        )
        meta = stateful.meta.model_copy(
            update={"id": cid, "degradation": spec, "resources": resources}
        )
        registry.register(CapabilityPackage(meta=meta, execute=StatefulFastCompressor()))
    return registry


def test_stateful_degradation_reuses_gw005_migration_without_semantic_merge(tmp_path):
    from gestaltwandler.state_migration import StateMigrationManager

    registry = _stateful_degradation_registry()
    ladder = DegradationLadder.from_registry(
        registry, start_capability="compress.stateful.full"
    )
    result = DegradationController(
        executor=RuntimeExecutor(), state_migration=StateMigrationManager()
    ).run(
        source=registry.get("data.source"),
        sink=registry.get("store.data"),
        ladder=ladder,
        requests=(DegradationRequest("resource_limit", "cpu"),),
        context_factory=_context_factory(tmp_path),
    )
    assert len(result.degradation_events) == 1
    assert len(result.state_migration_events) == 1
    assert result.state_migration_events[0].transformer_id is None
    assert registry.get("compress.stateful.degraded").export_state().payload["cycles"] == 2


def test_stateful_degradation_without_gw005_manager_cannot_silently_reset(tmp_path):
    from gestaltwandler.state_types import StateMigrationError

    registry = _stateful_degradation_registry()
    ladder = DegradationLadder.from_registry(
        registry, start_capability="compress.stateful.full"
    )
    with pytest.raises(StateMigrationError, match="requires StateMigrationManager"):
        DegradationController(executor=RuntimeExecutor()).run(
            source=registry.get("data.source"),
            sink=registry.get("store.data"),
            ladder=ladder,
            requests=(DegradationRequest("resource_limit", "cpu"),),
            context_factory=_context_factory(tmp_path),
        )


def test_degradation_cannot_drop_declared_hard_invariant():
    base = _registry()
    target = base.get("compress.degraded")
    bad_meta = target.meta.model_copy(
        update={
            "invariants": [
                invariant
                for invariant in target.meta.invariants
                if invariant != "lossless_compression"
            ]
        }
    )
    registry = CapabilityRegistry()
    for cap in base.all():
        registry.register(
            CapabilityPackage(bad_meta, cap.execute)
            if cap.meta.id == target.meta.id
            else cap
        )
    with pytest.raises(DegradationPolicyError, match="weakens hard invariants"):
        DegradationLadder.from_registry(registry, start_capability="compress.full")


def test_resource_limit_requires_explicit_resource_dimension():
    with pytest.raises(DegradationTriggerError, match="explicit resource dimension"):
        DegradationRequest("resource_limit")


def test_resource_limit_cannot_claim_undeclared_storage_relief():
    registry = _registry()
    ladder = _ladder(registry)
    with pytest.raises(DegradationTriggerError, match="not declared as relieved"):
        ladder.step(
            registry.get("compress.full"),
            request=DegradationRequest("resource_limit", "storage"),
        )


def test_declared_resource_relief_must_really_improve_resource_profile():
    base = _registry()
    target = base.get("compress.degraded")
    bad_resources = target.meta.resources.model_copy(
        update={"cpu_cost": base.get("compress.full").meta.resources.cpu_cost}
    )
    bad_meta = target.meta.model_copy(update={"resources": bad_resources})
    registry = CapabilityRegistry()
    for cap in base.all():
        registry.register(
            CapabilityPackage(bad_meta, cap.execute)
            if cap.meta.id == target.meta.id
            else cap
        )
    with pytest.raises(DegradationPolicyError, match="does not reduce cpu_cost"):
        DegradationLadder.from_registry(registry, start_capability="compress.full")


def test_degradation_event_records_resource_pressure_dimension(tmp_path):
    registry = _registry()
    result = DegradationController(executor=RuntimeExecutor()).run(
        source=registry.get("data.source"),
        sink=registry.get("store.data"),
        ladder=_ladder(registry),
        requests=(DegradationRequest("resource_limit", "cpu"),),
        context_factory=_context_factory(tmp_path),
    )
    assert result.degradation_events[0].resource == "cpu"
