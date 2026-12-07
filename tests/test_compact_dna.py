from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import zlib

import pytest

from gestaltwandler.bootstrap import load_registry
from gestaltwandler.capability_gap import registry_sha256
from gestaltwandler.compact_dna import (
    MAGIC,
    _HEADER,
    CompactDNACompiler,
    CompactDNAIntegrityError,
    CompactDNAMaterializationError,
    canonical_json_bytes,
    load_compact_registry,
)
from gestaltwandler.goal_model import GoalModel
from gestaltwandler.runtime_executor import RuntimeExecutor
from gestaltwandler.simple_composer import SimpleComposer
from gestaltwandler.simple_cost_model import SimpleCostModel
from gestaltwandler.simple_resolver import SimpleResolver
from gestaltwandler.situation_model import SituationModel

ROOT = Path(__file__).resolve().parents[1]
CAPS = ROOT / "config" / "capabilities"


def _compile(tmp_path: Path, name: str = "registry.gwdna") -> Path:
    path = tmp_path / name
    CompactDNACompiler().compile([CAPS], path, source_root=ROOT)
    return path


def _select(registry, situation_name: str):
    goal = GoalModel.from_yaml(ROOT / "config" / "goals" / "data_stored.yaml")
    situation = SituationModel.from_yaml(ROOT / "config" / "situations" / situation_name)
    resolved = SimpleResolver().resolve(goal, registry)
    return SimpleComposer(SimpleCostModel()).compose(resolved, situation)


def test_compiler_is_byte_deterministic(tmp_path):
    first = _compile(tmp_path, "a.gwdna")
    second = _compile(tmp_path, "b.gwdna")
    assert first.read_bytes() == second.read_bytes()


def test_compact_artifact_is_smaller_than_source_yaml_for_reference_registry(tmp_path):
    output = tmp_path / "registry.gwdna"
    result = CompactDNACompiler().compile([CAPS], output, source_root=ROOT)
    assert result.capability_count == 4
    assert result.compiled_bytes < result.source_yaml_bytes
    assert result.compression_ratio < 0.6


def test_compact_registry_opens_without_materializing_implementations(tmp_path):
    artifact = _compile(tmp_path)
    registry = load_compact_registry(artifact)
    assert registry.capability_count == 4
    assert registry.materialized_count == 0
    assert registry.materialized_ids == ()
    assert registry.meta_for("compress.fast").resources.storage_factor == 0.72
    assert registry.materialized_count == 0


def test_provider_lookup_is_metadata_only_until_execution(tmp_path):
    registry = load_compact_registry(_compile(tmp_path))
    providers = registry.providers_for("raw_data")
    assert [item.meta.id for item in providers] == ["data.source"]
    assert registry.materialized_ids == ()

    payload = providers[0].execute(
        None,
        {"input_file": str(ROOT / "data" / "input" / "sample.txt")},
    )
    assert isinstance(payload, bytes)
    assert registry.materialized_ids == ("data.source",)


def test_compact_runtime_preserves_first_morph_decisions_and_execution(tmp_path):
    compact = load_compact_registry(_compile(tmp_path))
    normal = load_registry(CAPS)
    for situation_name, expected in (
        ("situation_a.yaml", "compress.fast"),
        ("situation_b.yaml", "compress.strong"),
    ):
        compact_gestalt = _select(compact, situation_name)
        normal_gestalt = _select(normal, situation_name)
        assert compact_gestalt.transform.meta.id == expected
        assert compact_gestalt.capability_ids == normal_gestalt.capability_ids
        # Planning/ranking is metadata-only: candidate implementations remain unloaded.
        assert compact.materialized_count == 0

    source = (ROOT / "data" / "input" / "sample.txt").read_bytes()
    gestalt = _select(compact, "situation_b.yaml")
    output = tmp_path / "out.zlib"
    RuntimeExecutor().run(
        gestalt,
        {
            "input_file": str(ROOT / "data" / "input" / "sample.txt"),
            "output_file": str(output),
        },
    )
    assert zlib.decompress(output.read_bytes()) == source
    assert compact.materialized_ids == ("compress.strong", "data.source", "store.data")
    assert "compress.fast" not in compact.materialized_ids


def test_compiled_registry_identity_matches_frozen_registry_identity(tmp_path):
    compact = load_compact_registry(_compile(tmp_path))
    normal = load_registry(CAPS)
    assert compact.source_registry_sha256 == registry_sha256(normal)


def test_full_validated_meta_including_workdna_survives_compilation(tmp_path):
    compact = load_compact_registry(_compile(tmp_path))
    normal = load_registry(CAPS)
    for package in normal.all():
        assert compact.meta_for(package.meta.id) == package.meta


def test_corrupt_artifact_is_rejected_before_runtime_use(tmp_path):
    artifact = _compile(tmp_path)
    raw = bytearray(artifact.read_bytes())
    raw[-8] ^= 0xFF
    artifact.write_bytes(bytes(raw))
    with pytest.raises(CompactDNAIntegrityError):
        load_compact_registry(artifact)


def test_semantically_drifted_provides_index_is_rejected_even_with_recomputed_outer_fingerprint(tmp_path):
    artifact = _compile(tmp_path)
    blob = artifact.read_bytes()
    raw = zlib.decompress(blob[len(MAGIC) + _HEADER.size :])
    payload = json.loads(raw)
    payload["provides_index"]["compressed_data"] = ["data.source"]
    unsigned = dict(payload)
    unsigned.pop("fingerprint")
    payload["fingerprint"] = hashlib.sha256(canonical_json_bytes(unsigned)).hexdigest()
    encoded = canonical_json_bytes(payload)
    artifact.write_bytes(MAGIC + _HEADER.pack(len(encoded)) + zlib.compress(encoded, 9))
    with pytest.raises(CompactDNAIntegrityError, match="provides index drift"):
        load_compact_registry(artifact)


def test_wrong_declared_code_hash_is_caught_at_lazy_materialization(tmp_path):
    caps = tmp_path / "caps"
    shutil.copytree(CAPS, caps)
    target = caps / "compress_fast.yaml"
    text = target.read_text(encoding="utf-8")
    lines = []
    for line in text.splitlines():
        if line.startswith("  code_sha256:"):
            line = "  code_sha256: " + ("f" * 64)
        lines.append(line)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")

    artifact = tmp_path / "bad.gwdna"
    CompactDNACompiler().compile([caps], artifact, source_root=tmp_path)
    registry = load_compact_registry(artifact)
    assert registry.materialized_count == 0
    package = registry.get("compress.fast")
    assert registry.materialized_count == 0
    with pytest.raises(CompactDNAMaterializationError, match="Code/Compact-DNA hash mismatch"):
        package.execute(b"payload", {})
    assert registry.materialized_count == 0


def test_runtime_artifact_does_not_require_yaml_after_compilation(tmp_path):
    caps = tmp_path / "caps"
    shutil.copytree(CAPS, caps)
    artifact = tmp_path / "registry.gwdna"
    CompactDNACompiler().compile([caps], artifact, source_root=tmp_path)
    shutil.rmtree(caps)

    registry = load_compact_registry(artifact)
    gestalt = _select(registry, "situation_a.yaml")
    assert gestalt.transform.meta.id == "compress.fast"
    assert registry.materialized_count == 0
    assert not caps.exists()

    output = tmp_path / "no_yaml_out.zlib"
    RuntimeExecutor().run(
        gestalt,
        {
            "input_file": str(ROOT / "data" / "input" / "sample.txt"),
            "output_file": str(output),
        },
    )
    assert zlib.decompress(output.read_bytes()) == (ROOT / "data" / "input" / "sample.txt").read_bytes()


def test_multi_provider_resolution_does_not_materialize_losing_candidates(tmp_path):
    registry = load_compact_registry(_compile(tmp_path))
    providers = registry.providers_for("compressed_data")
    assert [p.meta.id for p in providers] == ["compress.fast", "compress.strong"]
    assert registry.materialized_count == 0

    gestalt = _select(registry, "situation_b.yaml")
    assert gestalt.transform.meta.id == "compress.strong"
    assert registry.materialized_count == 0

    output = tmp_path / "selected_only.zlib"
    RuntimeExecutor().run(
        gestalt,
        {
            "input_file": str(ROOT / "data" / "input" / "sample.txt"),
            "output_file": str(output),
        },
    )
    assert registry.materialized_ids == ("compress.strong", "data.source", "store.data")
    assert "compress.fast" not in registry.materialized_ids
