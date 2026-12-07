from pathlib import Path

import pytest

from gestaltwandler.bootstrap import load_registry
from gestaltwandler.runtime_executor import RuntimeExecutor
from gestaltwandler.runtime_types import RuntimeContractError
from gestaltwandler.simple_composer import SimpleComposer
from gestaltwandler.simple_cost_model import SimpleCostModel
from gestaltwandler.simple_resolver import SimpleResolver
from gestaltwandler.goal_model import GoalModel
from gestaltwandler.situation_model import SituationModel
from gestaltwandler.typed_composition import PortCompatibilityError, TypedPipeline

ROOT = Path(__file__).resolve().parents[1]


def _registry():
    return load_registry(ROOT / "config" / "capabilities")


def test_manifests_expose_concrete_typed_ports():
    registry = _registry()
    source = registry.get("data.source")
    fast = registry.get("compress.fast")
    sink = registry.get("store.data")

    assert source.meta.output_ports[0].type == "data.bytes.raw.v1"
    assert fast.meta.input_ports[0].type == "data.bytes.raw.v1"
    assert fast.meta.output_ports[0].type == "data.bytes.zlib.v1"
    assert sink.meta.input_ports[0].type == "data.bytes.zlib.v1"
    assert sink.meta.output_ports[0].type == "storage.receipt.v1"


def test_python_rshift_operator_builds_typed_pipeline():
    registry = _registry()
    pipeline = registry.get("data.source") >> registry.get("compress.fast") >> registry.get("store.data")

    assert isinstance(pipeline, TypedPipeline)
    assert pipeline.capability_ids == ("data.source", "compress.fast", "store.data")
    assert [binding.type for binding in pipeline.bindings] == [
        "data.bytes.raw.v1",
        "data.bytes.zlib.v1",
    ]


def test_incompatible_chain_is_rejected_before_runtime():
    registry = _registry()
    source = registry.get("data.source")
    sink = registry.get("store.data")

    with pytest.raises(PortCompatibilityError, match="Cannot compose data.source >> store.data"):
        _ = source >> sink


def test_selected_gestalt_contains_valid_typed_pipeline_and_executes(tmp_path):
    registry = _registry()
    goal = GoalModel.from_yaml(ROOT / "config" / "goals" / "data_stored.yaml")
    situation = SituationModel.from_yaml(ROOT / "config" / "situations" / "situation_b.yaml")
    resolved = SimpleResolver().resolve(goal, registry)
    gestalt = SimpleComposer(SimpleCostModel()).compose(resolved, situation)

    assert gestalt.transform.meta.id == "compress.strong"
    assert gestalt.pipeline.capability_ids == gestalt.capability_ids
    assert [b.type for b in gestalt.pipeline.bindings] == [
        "data.bytes.raw.v1",
        "data.bytes.zlib.v1",
    ]

    output = tmp_path / "typed.zlib"
    result = RuntimeExecutor().run(
        gestalt,
        {
            "input_file": str(ROOT / "data" / "input" / "sample.txt"),
            "output_file": str(output),
        },
    )
    assert output.exists()
    assert result.output_type == "storage.receipt.v1"
    assert result.output["bytes"] == output.stat().st_size


def test_runtime_context_dependencies_are_declared_in_metalayer():
    registry = _registry()
    source = registry.get("data.source")
    sink = registry.get("store.data")

    assert [(item.name, item.runtime) for item in source.meta.context_inputs] == [("input_file", "text")]
    assert [(item.name, item.runtime) for item in sink.meta.context_inputs] == [("output_file", "text")]


def test_missing_runtime_context_is_rejected_before_execution(tmp_path):
    registry = _registry()
    goal = GoalModel.from_yaml(ROOT / "config" / "goals" / "data_stored.yaml")
    situation = SituationModel.from_yaml(ROOT / "config" / "situations" / "situation_a.yaml")
    resolved = SimpleResolver().resolve(goal, registry)
    gestalt = SimpleComposer(SimpleCostModel()).compose(resolved, situation)

    with pytest.raises(RuntimeContractError, match="Missing required context input output_file"):
        RuntimeExecutor().run(
            gestalt,
            {"input_file": str(ROOT / "data" / "input" / "sample.txt")},
        )
