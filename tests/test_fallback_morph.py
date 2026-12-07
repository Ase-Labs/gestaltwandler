from pathlib import Path
import zlib

import pytest

from gestaltwandler.bootstrap import load_registry
from gestaltwandler.capability_package import CapabilityPackage
from gestaltwandler.fallback_composer import FallbackComposer
from gestaltwandler.runtime_executor import RuntimeExecutor
from gestaltwandler.runtime_types import RuntimeContractError
from gestaltwandler.typed_composition import FallbackCompatibilityError, FallbackStage

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "config" / "capabilities"
EXTRA = ROOT / "config" / "fallback_capabilities"


def _registry():
    return load_registry(BASE, EXTRA)


def _gestalt():
    registry = _registry()
    return FallbackComposer().compose(
        source=registry.get("data.source"),
        primary=registry.get("compress.unstable_strong"),
        sink=registry.get("store.data"),
        registry=registry,
    )


def _context(tmp_path, **extra):
    context = {
        "input_file": str(ROOT / "data" / "input" / "sample.txt"),
        "output_file": str(tmp_path / "fallback.zlib"),
    }
    context.update(extra)
    return context


def test_fallback_policy_is_machine_readable_in_metalayer():
    primary = _registry().get("compress.unstable_strong")
    assert primary.meta.fallback is not None
    assert primary.meta.fallback.capability == "compress.fast"
    assert primary.meta.fallback.when == ["exception", "timeout"]


def test_fallback_stage_is_static_and_typed_before_runtime():
    gestalt = _gestalt()
    assert isinstance(gestalt.stage, FallbackStage)
    assert gestalt.stage.operator == "??"
    assert gestalt.stage.primary.meta.id == "compress.unstable_strong"
    assert gestalt.stage.fallback.meta.id == "compress.fast"
    assert gestalt.pipeline.capability_ids == (
        "data.source",
        "compress.unstable_strong ?? compress.fast",
        "store.data",
    )
    assert [binding.type for binding in gestalt.pipeline.bindings] == [
        "data.bytes.raw.v1",
        "data.bytes.zlib.v1",
    ]


def test_invalid_replacement_contract_is_rejected_before_runtime():
    registry = _registry()
    primary = registry.get("compress.unstable_strong")
    invalid = registry.get("store.data")
    with pytest.raises(FallbackCompatibilityError, match="capability kinds differ"):
        primary.fallback_to(invalid, when=("exception",))


def test_primary_success_does_not_activate_fallback(tmp_path):
    gestalt = _gestalt()
    result = RuntimeExecutor().run(gestalt, _context(tmp_path))
    output = Path(result.output["path"])
    source = (ROOT / "data" / "input" / "sample.txt").read_bytes()

    assert result.fallback_events == ()
    assert zlib.decompress(output.read_bytes()) == source


def test_exception_activates_declared_fallback_with_original_payload(tmp_path):
    gestalt = _gestalt()
    result = RuntimeExecutor().run(
        gestalt,
        _context(tmp_path, simulate_primary_failure=True),
    )
    output = Path(result.output["path"])
    source = (ROOT / "data" / "input" / "sample.txt").read_bytes()

    assert len(result.fallback_events) == 1
    event = result.fallback_events[0]
    assert event.primary == "compress.unstable_strong"
    assert event.fallback == "compress.fast"
    assert event.trigger == "exception"
    assert zlib.decompress(output.read_bytes()) == source


def test_timeout_activates_declared_fallback(tmp_path):
    gestalt = _gestalt()
    result = RuntimeExecutor().run(
        gestalt,
        _context(tmp_path, simulate_primary_timeout=True),
    )
    assert result.fallback_events[0].trigger == "timeout"


def test_undeclared_trigger_does_not_activate_fallback(tmp_path):
    registry = _registry()
    primary = registry.get("compress.unstable_strong")
    fallback = registry.get("compress.fast")
    stage = primary.fallback_to(fallback, when=("timeout",))
    pipeline = registry.get("data.source") >> stage >> registry.get("store.data")

    class DemoGestalt:
        def __init__(self, pipeline):
            self.pipeline = pipeline

    with pytest.raises(RuntimeError, match="simulated primary exception"):
        RuntimeExecutor().run(
            DemoGestalt(pipeline),
            _context(tmp_path, simulate_primary_failure=True),
        )


def test_optional_declared_context_is_type_checked_when_present(tmp_path):
    gestalt = _gestalt()
    with pytest.raises(RuntimeContractError, match="simulate_primary_failure"):
        RuntimeExecutor().run(
            gestalt,
            _context(tmp_path, simulate_primary_failure="yes"),
        )


def test_capability_local_signal_can_activate_declared_quality_trigger(tmp_path):
    from dataclasses import replace
    from gestaltwandler.runtime_executor import FallbackSignal
    from gestaltwandler.meta_schema import FallbackSpec

    registry = _registry()
    original = registry.get("compress.unstable_strong")
    fallback = registry.get("compress.fast")

    def low_quality(payload, context):
        raise FallbackSignal("quality_below", "measured quality below local threshold")

    quality_meta = original.meta.model_copy(
        update={
            "fallback": FallbackSpec(
                capability="compress.fast",
                when=["quality_below"],
            )
        }
    )
    signaller = CapabilityPackage(meta=quality_meta, execute=low_quality)
    stage = signaller.fallback_to(fallback, when=("quality_below",))
    pipeline = registry.get("data.source") >> stage >> registry.get("store.data")

    class DemoGestalt:
        def __init__(self, pipeline):
            self.pipeline = pipeline

    result = RuntimeExecutor().run(DemoGestalt(pipeline), _context(tmp_path))
    assert result.fallback_events[0].trigger == "quality_below"


def test_direct_api_rejects_trigger_outside_master_vocabulary():
    registry = _registry()
    primary = registry.get("compress.unstable_strong")
    fallback = registry.get("compress.fast")
    with pytest.raises(FallbackCompatibilityError, match="outside Master vocabulary"):
        primary.fallback_to(fallback, when=("invented_trigger",))  # type: ignore[arg-type]


def test_graph_cannot_expand_declared_meta_trigger_policy():
    registry = _registry()
    primary = registry.get("compress.unstable_strong")
    fallback = registry.get("compress.fast")
    with pytest.raises(FallbackCompatibilityError, match="triggers not declared by MetaLayer"):
        primary.fallback_to(fallback, when=("quality_below",))


def test_graph_cannot_replace_meta_declared_fallback_target():
    registry = _registry()
    primary = registry.get("compress.unstable_strong")
    other = registry.get("compress.strong")
    with pytest.raises(FallbackCompatibilityError, match="MetaLayer declares replacement compress.fast"):
        primary.fallback_to(other, when=("exception",))


def test_graph_may_narrow_declared_meta_trigger_policy():
    registry = _registry()
    primary = registry.get("compress.unstable_strong")
    fallback = registry.get("compress.fast")
    stage = primary.fallback_to(fallback, when=("timeout",))
    assert stage.triggers == ("timeout",)


def test_capability_without_meta_policy_cannot_gain_hidden_fallback():
    registry = _registry()
    primary = registry.get("compress.strong")
    fallback = registry.get("compress.fast")
    with pytest.raises(FallbackCompatibilityError, match="declares no fallback policy in MetaLayer"):
        primary.fallback_to(fallback, when=("exception",))
