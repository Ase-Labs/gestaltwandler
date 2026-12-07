from __future__ import annotations

import inspect
from pathlib import Path

import pytest
from pydantic import ValidationError

from gestaltwandler.bootstrap import load_registry
from gestaltwandler.meta_schema import CapabilityMeta, WorkDNAContextSpec
from gestaltwandler.workdna import (
    AgentHandoffBuilder,
    ContextCatalogError,
    ContextCatalogSpec,
    ContextResourceSpec,
    WorkDNAContextCatalog,
    WorkDNAHandoffError,
)

ROOT = Path(__file__).resolve().parents[1]


def _registry():
    return load_registry(
        ROOT / "config" / "capabilities",
        ROOT / "config" / "degradation_capabilities",
    )


def _catalog():
    return WorkDNAContextCatalog.from_yaml(
        ROOT / "config" / "workdna" / "context_catalog.yaml",
        project_root=ROOT,
    )


def test_gw007_handoff_is_bound_to_existing_capability_workdna():
    cap = _registry().get("compress.full")
    assert cap.meta.owner == "gestaltwandler-core"
    assert cap.meta.purpose == "Full lossless compression service tier"
    assert cap.meta.handoff is not None
    assert cap.meta.handoff.next_role == "optimization_developer"
    assert cap.meta.context is not None
    assert "project.master" in cap.meta.context.required
    assert "lossless_compression" in cap.meta.invariants


def test_handoff_and_context_must_be_declared_together():
    cap = _registry().get("compress.full")
    payload = cap.meta.model_dump()
    payload["context"] = None
    with pytest.raises(ValidationError, match="handoff and context must be declared together"):
        CapabilityMeta.model_validate(payload)


def test_context_cannot_be_both_required_and_irrelevant():
    with pytest.raises(ValidationError, match="required and irrelevant"):
        WorkDNAContextSpec(required=["same.key"], irrelevant=["same.key"])


def test_machine_actionable_handoff_requires_hard_invariant():
    cap = _registry().get("compress.full")
    payload = cap.meta.model_dump()
    payload["invariants"] = []
    with pytest.raises(ValidationError, match="at least one hard invariant"):
        CapabilityMeta.model_validate(payload)


def test_builder_loads_only_meta_declared_required_context():
    cap = _registry().get("compress.full")
    packet = AgentHandoffBuilder().build(cap, catalog=_catalog())
    loaded_keys = tuple(item.key for item in packet.loaded_context)
    assert loaded_keys == tuple(cap.meta.context.required)
    assert not set(loaded_keys) & set(cap.meta.context.irrelevant)
    assert packet.required_context == tuple(cap.meta.context.required)
    assert packet.irrelevant_context == tuple(cap.meta.context.irrelevant)


def test_builder_copies_role_task_and_invariants_from_authoritative_meta_only():
    cap = _registry().get("compress.full")
    packet = AgentHandoffBuilder().build(cap, catalog=_catalog())
    assert packet.assignment.next_role == cap.meta.handoff.next_role
    assert packet.assignment.task == cap.meta.handoff.task
    assert packet.development.invariants == tuple(cap.meta.invariants)
    # Public builder has no role/task override knobs: graph/agent code cannot
    # silently invent a different handoff than WorkDNA declares.
    params = inspect.signature(AgentHandoffBuilder.build).parameters
    assert "next_role" not in params
    assert "task" not in params


def test_capability_without_meta_handoff_cannot_receive_hidden_agent_handoff():
    cap = _registry().get("compress.fast")
    assert cap.meta.handoff is None
    with pytest.raises(WorkDNAHandoffError, match="no machine-actionable"):
        AgentHandoffBuilder().build(cap, catalog=_catalog())


def test_missing_required_context_key_is_blocked():
    cap = _registry().get("compress.full")
    incomplete = ContextCatalogSpec(
        contexts={
            "project.master": ContextResourceSpec(kind="document", path="MASTER_PROJECT.md")
        }
    )
    catalog = WorkDNAContextCatalog(project_root=ROOT, spec=incomplete)
    with pytest.raises(ContextCatalogError, match="required WorkDNA context key is missing"):
        AgentHandoffBuilder().build(cap, catalog=catalog)


def test_context_catalog_cannot_escape_project_root(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    spec = ContextCatalogSpec(
        contexts={
            "escape": ContextResourceSpec(kind="document", path="../outside.txt")
        }
    )
    catalog = WorkDNAContextCatalog(project_root=root, spec=spec)
    with pytest.raises(ContextCatalogError, match="escapes project root"):
        catalog.load(["escape"])


def test_handoff_packet_is_deterministic_and_context_hash_bound(tmp_path):
    cap = _registry().get("compress.full")
    builder = AgentHandoffBuilder()
    first = builder.build(cap, catalog=_catalog())
    second = builder.build(cap, catalog=_catalog())
    assert first.fingerprint == second.fingerprint

    project = tmp_path / "project"
    project.mkdir()
    for name in ("master.txt", "decision.txt", "source.txt", "manifest.txt"):
        (project / name).write_text(name, encoding="utf-8")
    spec = ContextCatalogSpec(
        contexts={
            key: ContextResourceSpec(kind="document", path=path)
            for key, path in zip(
                cap.meta.context.required,
                ("master.txt", "decision.txt", "source.txt", "manifest.txt"),
                strict=True,
            )
        }
    )
    catalog = WorkDNAContextCatalog(project_root=project, spec=spec)
    before = builder.build(cap, catalog=catalog)
    (project / "source.txt").write_text("changed source", encoding="utf-8")
    after = builder.build(cap, catalog=catalog)
    assert before.fingerprint != after.fingerprint


def test_handoff_json_contains_project_meta_workdna_context_and_current_task(tmp_path):
    cap = _registry().get("compress.full")
    builder = AgentHandoffBuilder()
    packet = builder.build(cap, catalog=_catalog())
    target = builder.write_json(packet, tmp_path / "handoff.json")
    text = target.read_text(encoding="utf-8")
    assert '"capability_id": "compress.full"' in text
    assert '"next_role": "optimization_developer"' in text
    assert '"current_work": "GW-007 WorkDNA Agent Handoff demonstrator"' in text
    assert '"lossless_compression"' in text
    assert '"project.master"' in text
    assert packet.fingerprint in text



def test_handoff_identity_is_bound_to_complete_capability_meta_not_only_code():
    cap = _registry().get("compress.full")
    builder = AgentHandoffBuilder()
    first = builder.build(cap, catalog=_catalog())

    payload = cap.meta.model_dump()
    payload["resources"]["cpu_cost"] = payload["resources"]["cpu_cost"] + 0.125
    altered_meta = CapabilityMeta.model_validate(payload)
    altered = type(cap)(meta=altered_meta, execute=cap.execute)
    second = builder.build(altered, catalog=_catalog())

    assert first.identity.code_sha256 == second.identity.code_sha256
    assert first.identity.meta_sha256 != second.identity.meta_sha256
    assert first.fingerprint != second.fingerprint


def test_required_and_irrelevant_context_cannot_alias_same_file(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    shared = root / "shared.txt"
    shared.write_text("same physical context", encoding="utf-8")
    catalog = WorkDNAContextCatalog(
        project_root=root,
        spec=ContextCatalogSpec(
            contexts={
                "required.key": ContextResourceSpec(kind="document", path="shared.txt"),
                "irrelevant.key": ContextResourceSpec(kind="source", path="shared.txt"),
            }
        ),
    )
    with pytest.raises(ContextCatalogError, match="both required and irrelevant"):
        catalog.validate_selection(required=["required.key"], irrelevant=["irrelevant.key"])


def test_required_context_aliases_are_rejected_to_preserve_context_minimization(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    shared = root / "shared.txt"
    shared.write_text("same physical context", encoding="utf-8")
    catalog = WorkDNAContextCatalog(
        project_root=root,
        spec=ContextCatalogSpec(
            contexts={
                "first.key": ContextResourceSpec(kind="document", path="shared.txt"),
                "second.key": ContextResourceSpec(kind="document", path="shared.txt"),
            }
        ),
    )
    with pytest.raises(ContextCatalogError, match="aliases the same resource"):
        catalog.validate_selection(required=["first.key", "second.key"], irrelevant=[])
