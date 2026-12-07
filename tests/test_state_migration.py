from pathlib import Path
import shutil
import zlib

import pytest
import yaml

from gestaltwandler.bootstrap import load_registry
from gestaltwandler.capability_package import CapabilityPackage
from gestaltwandler.goal_model import GoalModel
from gestaltwandler.meta_schema import StateContractSpec
from gestaltwandler.runtime_executor import RuntimeExecutor
from gestaltwandler.runtime_situation import RuntimeSituationController, SequenceSituationSource
from gestaltwandler.simple_composer import SimpleComposer
from gestaltwandler.simple_cost_model import SimpleCostModel
from gestaltwandler.simple_resolver import SimpleResolver
from gestaltwandler.situation_model import SituationModel
from gestaltwandler.state_migration import StateMigrationManager, StateTransformerRegistry
from gestaltwandler.state_types import CanonicalState, StateContractError, StateMigrationError
from gestaltwandler.stateful_implementations import StatefulFastCompressor

ROOT = Path(__file__).resolve().parents[1]


def _goal():
    return GoalModel.from_yaml(ROOT / "config" / "goals" / "data_stored.yaml")


def _situation(name: str):
    return SituationModel.from_yaml(ROOT / "config" / "situations" / f"scenario_{name}.yaml")


def _registry():
    return load_registry(ROOT / "config" / "stateful_capabilities")


def _manager():
    transformer_capabilities = load_registry(ROOT / "config" / "state_transformers")
    return StateMigrationManager(
        StateTransformerRegistry.from_capability_registry(transformer_capabilities)
    )


def _controller(manager=None):
    return RuntimeSituationController(
        resolver=SimpleResolver(),
        composer=SimpleComposer(SimpleCostModel()),
        executor=RuntimeExecutor(),
        state_migration=manager,
    )


def _context_factory(tmp_path):
    def factory(cycle, situation, gestalt):
        return {
            "input_file": str(ROOT / "data" / "input" / "sample.txt"),
            "output_file": str(tmp_path / f"state_cycle_{cycle}.zlib"),
        }
    return factory


def test_stateful_registry_is_meta_bound_and_loads_fresh_instances():
    first = _registry()
    second = _registry()
    fast1 = first.get("compress.fast.stateful")
    fast2 = second.get("compress.fast.stateful")
    assert fast1.meta.state.exports == ["compression.progress.v1"]
    assert fast1.meta.state.imports == ["compression.progress.v1"]
    assert fast1.execute is not fast2.execute
    assert fast1.export_state().payload == {"cycles": 0, "input_bytes_total": 0}


def test_a_to_b_migrates_state_before_target_executes(tmp_path):
    registry = _registry()
    result = _controller(_manager()).run(
        goal=_goal(),
        registry=registry,
        source=SequenceSituationSource((_situation("a"), _situation("b"))),
        context_factory=_context_factory(tmp_path),
    )

    assert [cycle.gestalt.transform.meta.id for cycle in result.cycles] == [
        "compress.fast.stateful",
        "compress.strong.stateful",
    ]
    assert len(result.state_migration_events) == 1
    event = result.state_migration_events[0]
    assert event.cycle == 2
    assert event.exported_type == "compression.progress.v1"
    assert event.imported_type == "compression.progress.v2"
    assert event.transformer_id == "state.compression_progress.v1_to_v2"
    # Export happened after cycle 1 and before cycle 2 execution.
    assert event.exported_state.payload["cycles"] == 1
    assert event.imported_state.payload["cycles_completed"] == 1
    # Cycle 2 continues from 1 rather than resetting to 0.
    assert registry.get("compress.strong.stateful").export_state().payload["cycles_completed"] == 2


def test_a_b_a_roundtrip_preserves_monotonic_state(tmp_path):
    registry = _registry()
    result = _controller(_manager()).run(
        goal=_goal(),
        registry=registry,
        source=SequenceSituationSource((_situation("a"), _situation("b"), _situation("a"))),
        context_factory=_context_factory(tmp_path),
    )

    assert len(result.state_migration_events) == 2
    assert [e.transformer_id for e in result.state_migration_events] == [
        "state.compression_progress.v1_to_v2",
        "state.compression_progress.v2_to_v1",
    ]
    reverse = result.state_migration_events[1]
    assert reverse.exported_state.payload["cycles_completed"] == 2
    assert reverse.imported_state.payload["cycles"] == 2
    final_state = registry.get("compress.fast.stateful").export_state().payload
    assert final_state["cycles"] == 3
    assert final_state["input_bytes_total"] == 3 * len((ROOT / "data" / "input" / "sample.txt").read_bytes())


def test_stateful_morph_remains_lossless(tmp_path):
    registry = _registry()
    result = _controller(_manager()).run(
        goal=_goal(),
        registry=registry,
        source=SequenceSituationSource((_situation("a"), _situation("b"))),
        context_factory=_context_factory(tmp_path),
    )
    source_bytes = (ROOT / "data" / "input" / "sample.txt").read_bytes()
    for cycle in result.cycles:
        output = Path(cycle.execution.output["path"])
        assert zlib.decompress(output.read_bytes()) == source_bytes


def test_no_morph_means_no_state_migration_event_but_state_continues(tmp_path):
    registry = _registry()
    result = _controller(_manager()).run(
        goal=_goal(),
        registry=registry,
        source=SequenceSituationSource((_situation("a"), _situation("a"))),
        context_factory=_context_factory(tmp_path),
    )
    assert result.state_migration_events == ()
    assert registry.get("compress.fast.stateful").export_state().payload["cycles"] == 2


def test_missing_transformer_blocks_morph_before_target_execution(tmp_path):
    registry = _registry()
    with pytest.raises(StateMigrationError, match="No declared state path"):
        _controller(StateMigrationManager(StateTransformerRegistry())).run(
            goal=_goal(),
            registry=registry,
            source=SequenceSituationSource((_situation("a"), _situation("b"))),
            context_factory=_context_factory(tmp_path),
        )
    assert registry.get("compress.fast.stateful").export_state().payload["cycles"] == 1
    assert registry.get("compress.strong.stateful").export_state().payload["cycles_completed"] == 0


def test_stateful_morph_without_manager_is_rejected_not_silently_reset(tmp_path):
    registry = _registry()
    with pytest.raises(StateMigrationError, match="requires StateMigrationManager"):
        _controller(None).run(
            goal=_goal(),
            registry=registry,
            source=SequenceSituationSource((_situation("a"), _situation("b"))),
            context_factory=_context_factory(tmp_path),
        )


def test_meta_layer_blocks_hidden_import_type():
    registry = _registry()
    strong = registry.get("compress.strong.stateful")
    wrong = CanonicalState(
        type="compression.progress.v1",
        payload={"cycles": 1, "input_bytes_total": 10},
        source_capability="compress.fast.stateful",
    )
    with pytest.raises(StateContractError, match="does not accept state type"):
        strong.import_state(wrong)


def test_stateless_capability_cannot_claim_hidden_export():
    base = load_registry(ROOT / "config" / "capabilities")
    with pytest.raises(StateContractError, match="declares no exportable canonical state"):
        base.get("compress.fast").export_state()


def test_direct_compatible_canonical_state_needs_no_transformer():
    registry = _registry()
    source = registry.get("compress.fast.stateful")
    source.execute(b"abc", {})
    target_meta = source.meta.model_copy(
        update={
            "id": "compress.fast.stateful.clone",
            "state": StateContractSpec(
                exports=["compression.progress.v1"],
                imports=["compression.progress.v1"],
                schemas={
                    "compression.progress.v1": {
                        "fields": {
                            "cycles": {"runtime": "integer"},
                            "input_bytes_total": {"runtime": "integer"},
                        },
                        "allow_extra": False,
                    }
                },
            ),
        }
    )
    target = CapabilityPackage(meta=target_meta, execute=StatefulFastCompressor())
    event = StateMigrationManager().migrate(cycle=2, source=source, target=target)
    assert event is not None
    assert event.transformer_id is None
    assert target.export_state().payload["cycles"] == 1


def test_state_transformer_loader_enforces_code_hash(tmp_path):
    src = ROOT / "config" / "state_transformers" / "compression_progress_v1_to_v2.yaml"
    bad = tmp_path / "bad.yaml"
    doc = yaml.safe_load(src.read_text(encoding="utf-8"))
    doc["capability"]["code_sha256"] = "0" * 64
    bad.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    with pytest.raises(RuntimeError, match="Code/meta hash mismatch"):
        load_registry(tmp_path)


def test_canonical_state_digest_binds_type_and_origin():
    payload = {"cycles": 1, "input_bytes_total": 10}
    a = CanonicalState(type="compression.progress.v1", payload=payload, source_capability="a")
    b = CanonicalState(type="compression.progress.v2", payload=payload, source_capability="a")
    c = CanonicalState(type="compression.progress.v1", payload=payload, source_capability="b")
    assert a.digest() != b.digest()
    assert a.digest() != c.digest()


def test_export_schema_blocks_malformed_canonical_state():
    registry = _registry()
    fast = registry.get("compress.fast.stateful")
    # Corrupt the implementation's internal state shape without changing MetaLayer.
    fast.execute.export_state = lambda: {"cycles": "not-an-integer", "input_bytes_total": 0}
    with pytest.raises(StateContractError, match="field cycles"):
        fast.export_state()


def test_import_schema_blocks_extra_undeclared_state_fields():
    registry = _registry()
    strong = registry.get("compress.strong.stateful")
    bad = CanonicalState(
        type="compression.progress.v2",
        payload={
            "cycles_completed": 1,
            "total_input_bytes": 10,
            "hidden_runtime_state": 999,
        },
        source_capability="compress.fast.stateful",
    )
    with pytest.raises(StateContractError, match="undeclared fields"):
        strong.import_state(bad)
