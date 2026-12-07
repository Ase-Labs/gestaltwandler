from pathlib import Path
import zlib

import pytest

from gestaltwandler.bootstrap import load_registry
from gestaltwandler.goal_model import GoalModel
from gestaltwandler.runtime_executor import RuntimeExecutor
from gestaltwandler.runtime_situation import (
    RuntimeSituationController,
    SequenceSituationSource,
)
from gestaltwandler.simple_composer import SimpleComposer
from gestaltwandler.simple_cost_model import SimpleCostModel
from gestaltwandler.simple_resolver import SimpleResolver
from gestaltwandler.situation_model import SituationModel

ROOT = Path(__file__).resolve().parents[1]


def _controller():
    return RuntimeSituationController(
        resolver=SimpleResolver(),
        composer=SimpleComposer(SimpleCostModel()),
        executor=RuntimeExecutor(),
    )


def _goal():
    return GoalModel.from_yaml(ROOT / "config" / "goals" / "data_stored.yaml")


def _registry():
    return load_registry(ROOT / "config" / "capabilities")


def _situation(name: str):
    return SituationModel.from_yaml(ROOT / "config" / "situations" / f"scenario_{name}.yaml")


def _context_factory(tmp_path):
    def factory(cycle, situation, gestalt):
        return {
            "input_file": str(ROOT / "data" / "input" / "sample.txt"),
            "output_file": str(tmp_path / f"cycle_{cycle}_{gestalt.transform.meta.id.replace('.', '_')}.zlib"),
        }
    return factory


def test_runtime_starts_with_initial_valid_gestalt_and_no_change_event(tmp_path):
    result = _controller().run(
        goal=_goal(),
        registry=_registry(),
        source=SequenceSituationSource((_situation("a"),)),
        context_factory=_context_factory(tmp_path),
    )

    assert len(result.cycles) == 1
    assert result.cycles[0].gestalt.transform.meta.id == "compress.fast"
    assert result.cycles[0].replanned is True
    assert result.situation_events == ()
    assert result.reconfiguration_events == ()


def test_external_situation_change_reselects_and_reconfigures_running_controller(tmp_path):
    result = _controller().run(
        goal=_goal(),
        registry=_registry(),
        source=SequenceSituationSource((_situation("a"), _situation("b"))),
        context_factory=_context_factory(tmp_path),
    )

    assert [cycle.gestalt.transform.meta.id for cycle in result.cycles] == [
        "compress.fast",
        "compress.strong",
    ]
    assert len(result.situation_events) == 1
    assert len(result.reconfiguration_events) == 1
    event = result.reconfiguration_events[0]
    assert event.previous_transform == "compress.fast"
    assert event.new_transform == "compress.strong"
    assert event.trigger == "SITUATION_CHANGED"


def test_situation_event_records_exact_changed_resource_paths(tmp_path):
    result = _controller().run(
        goal=_goal(),
        registry=_registry(),
        source=SequenceSituationSource((_situation("a"), _situation("b"))),
        context_factory=_context_factory(tmp_path),
    )
    event = result.situation_events[0]
    assert event.changed_paths == (
        "resources.cpu_available",
        "resources.storage_available",
    )
    assert event.previous_hash != event.current_hash


def test_identical_snapshot_does_not_replan_or_emit_event(tmp_path):
    result = _controller().run(
        goal=_goal(),
        registry=_registry(),
        source=SequenceSituationSource((_situation("a"), _situation("a"))),
        context_factory=_context_factory(tmp_path),
    )
    assert [cycle.replanned for cycle in result.cycles] == [True, False]
    assert result.situation_events == ()
    assert result.reconfiguration_events == ()
    assert [cycle.gestalt.transform.meta.id for cycle in result.cycles] == [
        "compress.fast",
        "compress.fast",
    ]


def test_changed_situation_can_be_replanned_without_forcing_a_morph(tmp_path):
    # A -> C changes resource values, but Fast remains the deterministic optimum.
    result = _controller().run(
        goal=_goal(),
        registry=_registry(),
        source=SequenceSituationSource((_situation("a"), _situation("c"))),
        context_factory=_context_factory(tmp_path),
    )
    assert result.cycles[1].replanned is True
    assert len(result.situation_events) == 1
    assert result.reconfiguration_events == ()
    assert result.cycles[1].gestalt.transform.meta.id == "compress.fast"


def test_morph_is_reversible_when_external_situation_recovers(tmp_path):
    result = _controller().run(
        goal=_goal(),
        registry=_registry(),
        source=SequenceSituationSource((_situation("a"), _situation("b"), _situation("a"))),
        context_factory=_context_factory(tmp_path),
    )
    assert [cycle.gestalt.transform.meta.id for cycle in result.cycles] == [
        "compress.fast",
        "compress.strong",
        "compress.fast",
    ]
    assert len(result.reconfiguration_events) == 2


def test_every_runtime_cycle_executes_real_gestalt_and_preserves_payload(tmp_path):
    result = _controller().run(
        goal=_goal(),
        registry=_registry(),
        source=SequenceSituationSource((_situation("a"), _situation("b"))),
        context_factory=_context_factory(tmp_path),
    )
    source_bytes = (ROOT / "data" / "input" / "sample.txt").read_bytes()
    outputs = []
    for cycle in result.cycles:
        output = Path(cycle.execution.output["path"])
        assert output.exists()
        assert zlib.decompress(output.read_bytes()) == source_bytes
        outputs.append(output.stat().st_size)
    assert outputs[1] < outputs[0]


def test_same_goal_and_same_registry_are_used_across_all_runtime_cycles(tmp_path):
    registry = _registry()
    goal = _goal()
    before_ids = tuple(sorted(cap.meta.id for cap in registry.all()))
    result = _controller().run(
        goal=goal,
        registry=registry,
        source=SequenceSituationSource((_situation("a"), _situation("b"))),
        context_factory=_context_factory(tmp_path),
    )
    after_ids = tuple(sorted(cap.meta.id for cap in registry.all()))
    assert before_ids == after_ids
    assert len(registry.all()) == 4
    assert goal.primary_outcome == "data_stored"
    assert all(cycle.execution.output_type == "storage.receipt.v1" for cycle in result.cycles)


def test_empty_situation_source_is_rejected_before_execution(tmp_path):
    with pytest.raises(ValueError, match="at least one Situation snapshot"):
        _controller().run(
            goal=_goal(),
            registry=_registry(),
            source=SequenceSituationSource(()),
            context_factory=_context_factory(tmp_path),
        )


def test_real_situation_change_reinvokes_resolver_but_identical_snapshot_does_not(tmp_path):
    class CountingResolver(SimpleResolver):
        def __init__(self):
            self.calls = 0

        def resolve(self, goal, registry):
            self.calls += 1
            return super().resolve(goal, registry)

    resolver = CountingResolver()
    controller = RuntimeSituationController(
        resolver=resolver,
        composer=SimpleComposer(SimpleCostModel()),
        executor=RuntimeExecutor(),
    )
    controller.run(
        goal=_goal(),
        registry=_registry(),
        source=SequenceSituationSource((_situation("a"), _situation("a"), _situation("b"))),
        context_factory=_context_factory(tmp_path),
    )
    # initial resolution + one real change; the identical middle snapshot is ignored
    assert resolver.calls == 2
