from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
import hashlib
import json
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .capability_package import CapabilityPackage


ContextKind = Literal["document", "source", "config", "test"]


class WorkDNAError(RuntimeError):
    """Base error for GW-007 development-only WorkDNA operations."""


class WorkDNAHandoffError(WorkDNAError):
    """Raised when a Capability cannot produce a valid agent handoff."""


class ContextCatalogError(WorkDNAError):
    """Raised when targeted development context cannot be resolved safely."""


class ContextResourceSpec(BaseModel):
    """One semantic development-context key and its project-local resource."""

    model_config = ConfigDict(extra="forbid")

    kind: ContextKind
    path: str = Field(min_length=1)

    @field_validator("path")
    @classmethod
    def clean_path(cls, value: str) -> str:
        if value != value.strip():
            raise ValueError("context resource paths must be trimmed")
        candidate = Path(value)
        if candidate.is_absolute():
            raise ValueError("context resource paths must be project-relative")
        return value


class ContextCatalogSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contexts: dict[str, ContextResourceSpec]

    @field_validator("contexts")
    @classmethod
    def clean_keys(cls, value: dict[str, ContextResourceSpec]) -> dict[str, ContextResourceSpec]:
        if not value:
            raise ValueError("context catalog must contain at least one context")
        for key in value:
            if not key or key != key.strip():
                raise ValueError("context catalog keys must be non-empty and trimmed")
        return value


@dataclass(frozen=True, slots=True)
class LoadedContext:
    key: str
    kind: ContextKind
    path: str
    sha256: str
    content: str


@dataclass(frozen=True, slots=True)
class WorkDNAIdentity:
    capability_id: str
    capability_version: str
    code_sha256: str
    meta_sha256: str


@dataclass(frozen=True, slots=True)
class WorkDNADevelopment:
    purpose: str
    owner: str
    status: str
    architecture_reference: str
    current_work: str
    invariants: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class WorkDNAAssignment:
    next_role: str
    task: str


@dataclass(frozen=True, slots=True)
class AgentHandoffPacket:
    """Deterministic GW-007 packet delivered to one next development role.

    No timestamp is included on purpose: identical Capability MetaLayer + context
    catalog + file contents produce the same packet fingerprint.
    """

    schema: str
    identity: WorkDNAIdentity
    development: WorkDNADevelopment
    assignment: WorkDNAAssignment
    required_context: tuple[str, ...]
    irrelevant_context: tuple[str, ...]
    loaded_context: tuple[LoadedContext, ...]
    fingerprint: str = field(default="")

    def payload_without_fingerprint(self) -> dict:
        payload = asdict(self)
        payload.pop("fingerprint", None)
        return payload

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent, sort_keys=True)


class WorkDNAContextCatalog:
    """Development-only resolver for semantic context keys.

    It is deliberately separate from Capability Resolver / Runtime Situation
    logic so development context can never influence runtime Gestalt selection.
    """

    def __init__(self, *, project_root: str | Path, spec: ContextCatalogSpec) -> None:
        self.project_root = Path(project_root).resolve()
        self.spec = spec

    @classmethod
    def from_yaml(
        cls,
        path: str | Path,
        *,
        project_root: str | Path | None = None,
    ) -> "WorkDNAContextCatalog":
        catalog_path = Path(path)
        with catalog_path.open("r", encoding="utf-8") as handle:
            spec = ContextCatalogSpec.model_validate(yaml.safe_load(handle))
        root = Path(project_root) if project_root is not None else catalog_path.resolve().parents[2]
        return cls(project_root=root, spec=spec)

    def _safe_path(self, relative_path: str) -> Path:
        candidate = (self.project_root / relative_path).resolve()
        try:
            candidate.relative_to(self.project_root)
        except ValueError as exc:
            raise ContextCatalogError(
                f"context resource escapes project root: {relative_path}"
            ) from exc
        return candidate

    def _resolve_existing(self, key: str) -> tuple[ContextResourceSpec, Path]:
        resource = self.spec.contexts.get(key)
        if resource is None:
            raise ContextCatalogError(f"WorkDNA context key is missing from catalog: {key}")
        path = self._safe_path(resource.path)
        if not path.is_file():
            raise ContextCatalogError(
                f"WorkDNA context resource does not exist for {key}: {resource.path}"
            )
        return resource, path

    def validate_selection(
        self,
        *,
        required: tuple[str, ...] | list[str],
        irrelevant: tuple[str, ...] | list[str],
    ) -> None:
        """Validate semantic context selection without reading irrelevant content.

        A required and an irrelevant semantic key may not alias the same physical
        file. Required keys must also be path-unique so context minimization cannot
        silently load the same source multiple times under different names.
        """
        required_paths: dict[Path, str] = {}
        irrelevant_paths: dict[Path, str] = {}

        for key in required:
            if key not in self.spec.contexts:
                raise ContextCatalogError(f"required WorkDNA context key is missing: {key}")
            _resource, path = self._resolve_existing(key)
            prior = required_paths.get(path)
            if prior is not None and prior != key:
                raise ContextCatalogError(
                    f"required WorkDNA context aliases the same resource: {prior}, {key}"
                )
            required_paths[path] = key

        for key in irrelevant:
            # Irrelevant keys are exclusions, not load requirements. They may be
            # absent from a reduced catalog used for a specific handoff. If they
            # are present, however, they must not alias a required resource.
            if key not in self.spec.contexts:
                continue
            _resource, path = self._resolve_existing(key)
            prior_required = required_paths.get(path)
            if prior_required is not None:
                raise ContextCatalogError(
                    "WorkDNA context resource cannot be both required and irrelevant "
                    f"via aliases: {prior_required}, {key}"
                )
            irrelevant_paths[path] = key

    def load(self, keys: tuple[str, ...] | list[str]) -> tuple[LoadedContext, ...]:
        loaded: list[LoadedContext] = []
        for key in keys:
            resource, path = self._resolve_existing(key)
            raw = path.read_bytes()
            # Context is intended for LLM/agent consumption in GW-007; reject
            # binary resources instead of silently producing unusable text.
            try:
                content = raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ContextCatalogError(
                    f"WorkDNA context resource is not UTF-8 text: {resource.path}"
                ) from exc
            loaded.append(
                LoadedContext(
                    key=key,
                    kind=resource.kind,
                    path=resource.path,
                    sha256=hashlib.sha256(raw).hexdigest(),
                    content=content,
                )
            )
        return tuple(loaded)


def _canonical_capability_meta_sha256(capability: CapabilityPackage) -> str:
    """Bind a handoff to the complete validated Capability MetaLayer contract."""
    canonical = json.dumps(
        capability.meta.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


class AgentHandoffBuilder:
    """Build MetaLayer-authoritative agent handoffs from Capability WorkDNA."""

    SCHEMA = "gestaltwandler.workdna.handoff.v1"

    def build(
        self,
        capability: CapabilityPackage,
        *,
        catalog: WorkDNAContextCatalog,
    ) -> AgentHandoffPacket:
        meta = capability.meta
        if meta.handoff is None or meta.context is None:
            raise WorkDNAHandoffError(
                f"Capability {meta.id} has no machine-actionable GW-007 handoff policy"
            )

        required = tuple(meta.context.required)
        irrelevant = tuple(meta.context.irrelevant)
        catalog.validate_selection(required=required, irrelevant=irrelevant)
        loaded = catalog.load(required)

        # The caller cannot inject a different role, task, invariant set or
        # context list. Those are copied only from the authoritative MetaLayer.
        packet = AgentHandoffPacket(
            schema=self.SCHEMA,
            identity=WorkDNAIdentity(
                capability_id=meta.id,
                capability_version=meta.version,
                code_sha256=meta.code_sha256,
                meta_sha256=_canonical_capability_meta_sha256(capability),
            ),
            development=WorkDNADevelopment(
                purpose=meta.purpose,
                owner=meta.owner,
                status=meta.status,
                architecture_reference=meta.architecture_reference,
                current_work=meta.current_work,
                invariants=tuple(meta.invariants),
            ),
            assignment=WorkDNAAssignment(
                next_role=meta.handoff.next_role,
                task=meta.handoff.task,
            ),
            required_context=required,
            irrelevant_context=irrelevant,
            loaded_context=loaded,
        )
        canonical = json.dumps(
            packet.payload_without_fingerprint(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        fingerprint = hashlib.sha256(canonical).hexdigest()
        return replace(packet, fingerprint=fingerprint)

    def write_json(self, packet: AgentHandoffPacket, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(packet.to_json() + "\n", encoding="utf-8")
        return target
