from pathlib import Path
import zlib

import pytest

from gestaltwandler.bootstrap import load_registry
from gestaltwandler.goal_model import GoalModel
from gestaltwandler.runtime_executor import RuntimeExecutor
from gestaltwandler.simple_composer import SimpleComposer
from gestaltwandler.simple_cost_model import SimpleCostModel
from gestaltwandler.simple_resolver import SimpleResolver
from gestaltwandler.situation_model import SituationModel

ROOT = Path(__file__).resolve().parents[1]


def _build_first_morph():
    registry = load_registry(ROOT / "config" / "capabilities")
    goal = GoalModel.from_yaml(ROOT / "config" / "goals" / "data_stored.yaml")
    resolver = SimpleResolver()
    composer = SimpleComposer(SimpleCostModel())
    resolved = resolver.resolve(goal, registry)
    return registry, goal, resolved, composer


def test_same_goal_same_registry_different_situation_changes_gestalt():
    registry, goal, resolved, composer = _build_first_morph()

    situation_a = SituationModel.from_yaml(ROOT / "config" / "situations" / "situation_a.yaml")
    situation_b = SituationModel.from_yaml(ROOT / "config" / "situations" / "situation_b.yaml")

    gestalt_a = composer.compose(resolved, situation_a)
    gestalt_b = composer.compose(resolved, situation_b)

    assert goal.primary_outcome == "data_stored"
    assert len(registry.all()) == 4
    assert gestalt_a.transform.meta.id == "compress.fast"
    assert gestalt_b.transform.meta.id == "compress.strong"
    assert gestalt_a.capability_ids != gestalt_b.capability_ids


def test_both_selected_gestalten_execute_and_preserve_data(tmp_path):
    _, _, resolved, composer = _build_first_morph()
    source = (ROOT / "data" / "input" / "sample.txt").read_bytes()

    outputs = {}
    for name in ("a", "b"):
        situation = SituationModel.from_yaml(ROOT / "config" / "situations" / f"situation_{name}.yaml")
        gestalt = composer.compose(resolved, situation)
        output = tmp_path / f"{name}.zlib"
        result = RuntimeExecutor().run(
            gestalt,
            {
                "input_file": str(ROOT / "data" / "input" / "sample.txt"),
                "output_file": str(output),
            },
        )
        assert output.exists()
        assert result.output["bytes"] > 0
        assert zlib.decompress(output.read_bytes()) == source
        outputs[name] = output.stat().st_size

    # The demo data is intentionally structured so level 9 demonstrates a
    # visible storage advantage over level 1, not only a declared MetaLayer cost.
    assert outputs["b"] < outputs["a"]


def test_code_meta_hash_binding_rejects_tampering(tmp_path):
    # Copy one manifest and alter its declared hash. Loading must fail before
    # capability registration/execution.
    original = ROOT / "config" / "capabilities" / "compress_fast.yaml"
    tampered_dir = tmp_path / "caps"
    tampered_dir.mkdir()
    text = original.read_text(encoding="utf-8")
    lines = []
    for line in text.splitlines():
        if line.startswith("  code_sha256:"):
            line = "  code_sha256: " + ("f" * 64)
        lines.append(line)
    (tampered_dir / original.name).write_text("\n".join(lines) + "\n", encoding="utf-8")

    with pytest.raises(RuntimeError, match="Code/meta hash mismatch"):
        load_registry(tampered_dir)
