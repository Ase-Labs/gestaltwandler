from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import struct
from typing import Iterable
import zlib

from .bootstrap import _callable_sha256, _load_implementation
from .capability_package import CapabilityPackage
from .capability_registry import CapabilityRegistry
from .meta_parser import MetaParser
from .meta_schema import CapabilityMeta


MAGIC = b"GWDNA12\x00"
SCHEMA = "gestaltwandler.compact_dna.registry.v1"
COMPILER_VERSION = "0.12.1"
_HEADER = struct.Struct(">I")


class CompactDNAError(RuntimeError):
    """Base error for GW-012 compact-DNA compilation/loading."""


class CompactDNAIntegrityError(CompactDNAError):
    """Compiled DNA bytes or their semantic indexes are inconsistent."""


class CompactDNAMaterializationError(CompactDNAError):
    """A lazily materialized Capability no longer matches its compiled identity."""


def canonical_json_bytes(payload: object) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def meta_sha256(meta: CapabilityMeta) -> str:
    return hashlib.sha256(canonical_json_bytes(meta.model_dump(mode="json"))).hexdigest()


def _registry_identity(entries: list[dict]) -> list[dict]:
    return [
        {
            "id": entry["meta"]["id"],
            "version": entry["meta"]["version"],
            "code_sha256": entry["meta"]["code_sha256"],
            "meta_sha256": entry["meta_sha256"],
        }
        for entry in sorted(entries, key=lambda item: item["meta"]["id"])
    ]


def _registry_sha256(entries: list[dict]) -> str:
    return hashlib.sha256(canonical_json_bytes(_registry_identity(entries))).hexdigest()


def _build_provides_index(entries: list[dict]) -> dict[str, list[str]]:
    index: dict[str, list[str]] = {}
    for entry in sorted(entries, key=lambda item: item["meta"]["id"]):
        capability_id = entry["meta"]["id"]
        for provided in entry["meta"].get("provides", []):
            index.setdefault(provided, []).append(capability_id)
    return {key: sorted(value) for key, value in sorted(index.items())}


@dataclass(frozen=True, slots=True)
class CompactDNACompileResult:
    output_path: Path
    fingerprint: str
    source_registry_sha256: str
    capability_count: int
    source_yaml_bytes: int
    compiled_bytes: int

    @property
    def compression_ratio(self) -> float:
        if self.source_yaml_bytes == 0:
            return 0.0
        return self.compiled_bytes / self.source_yaml_bytes

    def to_dict(self) -> dict:
        return {
            "schema": "gestaltwandler.compact_dna.compile_result.v1",
            "output": str(self.output_path),
            "fingerprint": self.fingerprint,
            "source_registry_sha256": self.source_registry_sha256,
            "capability_count": self.capability_count,
            "source_yaml_bytes": self.source_yaml_bytes,
            "compiled_bytes": self.compiled_bytes,
            "compression_ratio": round(self.compression_ratio, 8),
        }


class CompactDNACompiler:
    """Compile validated human-readable CapabilityMeta into deterministic runtime DNA.

    The source YAML remains authoritative. The compiled artifact contains the exact
    validated MetaLayer payload plus its full semantic hash; it is a derivative
    runtime representation and cannot introduce fields or semantics of its own.
    """

    def compile(
        self,
        capability_dirs: Iterable[str | Path],
        output_path: str | Path,
        *,
        source_root: str | Path | None = None,
    ) -> CompactDNACompileResult:
        dirs = tuple(Path(item) for item in capability_dirs)
        if not dirs:
            raise ValueError("At least one Capability manifest directory is required")
        paths = [path for directory in dirs for path in sorted(directory.glob("*.yaml"))]
        if not paths:
            raise CompactDNAError("No Capability YAML manifests found")

        root = Path(source_root).resolve() if source_root is not None else None
        entries: list[dict] = []
        seen: set[str] = set()
        source_bytes = 0
        for path in paths:
            meta = MetaParser.parse_file(path)
            if meta.id in seen:
                raise CompactDNAError(f"Duplicate Capability id while compiling: {meta.id}")
            seen.add(meta.id)
            source_bytes += path.stat().st_size
            resolved = path.resolve()
            if root is not None:
                try:
                    origin = resolved.relative_to(root).as_posix()
                except ValueError as exc:
                    raise CompactDNAError(
                        f"Capability manifest outside declared source root: {resolved}"
                    ) from exc
            else:
                origin = path.name
            entries.append(
                {
                    "origin": origin,
                    "meta_sha256": meta_sha256(meta),
                    "meta": meta.model_dump(mode="json"),
                }
            )

        entries.sort(key=lambda item: item["meta"]["id"])
        payload = {
            "schema": SCHEMA,
            "compiler_version": COMPILER_VERSION,
            "capability_count": len(entries),
            "source_registry_sha256": _registry_sha256(entries),
            "provides_index": _build_provides_index(entries),
            "entries": entries,
        }
        fingerprint = hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
        final_payload = {**payload, "fingerprint": fingerprint}
        raw = canonical_json_bytes(final_payload)
        compressed = zlib.compress(raw, level=9)
        artifact = MAGIC + _HEADER.pack(len(raw)) + compressed

        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(artifact)
        return CompactDNACompileResult(
            output_path=output,
            fingerprint=fingerprint,
            source_registry_sha256=payload["source_registry_sha256"],
            capability_count=len(entries),
            source_yaml_bytes=source_bytes,
            compiled_bytes=len(artifact),
        )


def _decode_artifact(path: str | Path) -> dict:
    artifact = Path(path).read_bytes()
    if not artifact.startswith(MAGIC):
        raise CompactDNAIntegrityError("Invalid GW-012 Compact DNA magic header")
    if len(artifact) < len(MAGIC) + _HEADER.size:
        raise CompactDNAIntegrityError("Truncated GW-012 Compact DNA header")
    expected_size = _HEADER.unpack(
        artifact[len(MAGIC) : len(MAGIC) + _HEADER.size]
    )[0]
    try:
        raw = zlib.decompress(artifact[len(MAGIC) + _HEADER.size :])
    except zlib.error as exc:
        raise CompactDNAIntegrityError("Compact DNA compressed payload is corrupt") from exc
    if len(raw) != expected_size:
        raise CompactDNAIntegrityError(
            f"Compact DNA uncompressed-size mismatch: expected={expected_size} actual={len(raw)}"
        )
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CompactDNAIntegrityError("Compact DNA payload is not canonical JSON") from exc
    if payload.get("schema") != SCHEMA:
        raise CompactDNAIntegrityError(f"Unsupported Compact DNA schema: {payload.get('schema')}")
    fingerprint = payload.get("fingerprint")
    if not isinstance(fingerprint, str):
        raise CompactDNAIntegrityError("Compact DNA fingerprint missing")
    unsigned = dict(payload)
    unsigned.pop("fingerprint", None)
    expected_fingerprint = hashlib.sha256(canonical_json_bytes(unsigned)).hexdigest()
    if fingerprint != expected_fingerprint:
        raise CompactDNAIntegrityError("Compact DNA fingerprint mismatch")
    return payload


class _DeferredImplementation:
    """Callable implementation proxy that keeps executable code unloaded until first use.

    Resolver/composer stages may inspect CapabilityMeta and build candidate graphs without
    importing every matching implementation. The selected stage triggers materialization
    only when execution/state access actually requires executable code.
    """

    __slots__ = ("_registry", "_capability_id")

    def __init__(self, registry: "CompactCapabilityRegistry", capability_id: str) -> None:
        self._registry = registry
        self._capability_id = capability_id

    def __call__(self, payload: object, context: dict) -> object:
        implementation = self._registry._materialize_implementation(self._capability_id)
        return implementation(payload, context)

    def __getattr__(self, name: str):
        implementation = self._registry._materialize_implementation(self._capability_id)
        return getattr(implementation, name)


class CompactCapabilityRegistry:
    """Lazy registry backed by a compiled Compact DNA artifact.

    Loading the artifact validates semantic identity and lookup indexes but imports
    no implementation modules. ``get``/``providers_for`` return normal
    CapabilityPackage contracts backed by deferred callables; executable code is
    materialized only when the selected stage is actually executed or state access
    requires it. Existing resolver/composer/runtime objects therefore keep their
    frozen contracts while candidate inspection remains metadata-only.
    """

    def __init__(self, payload: dict) -> None:
        entries = payload.get("entries")
        if not isinstance(entries, list):
            raise CompactDNAIntegrityError("Compact DNA entries must be a list")
        if payload.get("capability_count") != len(entries):
            raise CompactDNAIntegrityError("Compact DNA capability count mismatch")

        self._records: dict[str, tuple[CapabilityMeta, str, str]] = {}
        for entry in entries:
            try:
                meta = CapabilityMeta.model_validate(entry["meta"])
                declared_meta_hash = entry["meta_sha256"]
                origin = entry["origin"]
            except Exception as exc:
                raise CompactDNAIntegrityError("Invalid Compact DNA capability record") from exc
            actual_meta_hash = meta_sha256(meta)
            if actual_meta_hash != declared_meta_hash:
                raise CompactDNAIntegrityError(
                    f"MetaLayer hash mismatch for compact capability {meta.id}"
                )
            if meta.id in self._records:
                raise CompactDNAIntegrityError(f"Duplicate Compact DNA capability id: {meta.id}")
            self._records[meta.id] = (meta, declared_meta_hash, origin)

        normalized_entries = [
            {
                "origin": self._records[cid][2],
                "meta_sha256": self._records[cid][1],
                "meta": self._records[cid][0].model_dump(mode="json"),
            }
            for cid in sorted(self._records)
        ]
        if payload.get("source_registry_sha256") != _registry_sha256(normalized_entries):
            raise CompactDNAIntegrityError("Compact DNA source Registry fingerprint mismatch")
        expected_index = _build_provides_index(normalized_entries)
        if payload.get("provides_index") != expected_index:
            raise CompactDNAIntegrityError("Compact DNA provides index drift detected")

        self._provides_index = expected_index
        self._packages: dict[str, CapabilityPackage] = {}
        self._materialized: dict[str, object] = {}
        self._fingerprint = payload["fingerprint"]
        self._source_registry_sha256 = payload["source_registry_sha256"]

    @classmethod
    def from_file(cls, path: str | Path) -> "CompactCapabilityRegistry":
        return cls(_decode_artifact(path))

    @property
    def fingerprint(self) -> str:
        return self._fingerprint

    @property
    def source_registry_sha256(self) -> str:
        return self._source_registry_sha256

    @property
    def capability_count(self) -> int:
        return len(self._records)

    @property
    def materialized_count(self) -> int:
        return len(self._materialized)

    @property
    def materialized_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._materialized))

    def meta_for(self, capability_id: str) -> CapabilityMeta:
        """Return validated compiled MetaLayer without importing implementation code."""
        try:
            return self._records[capability_id][0]
        except KeyError as exc:
            raise KeyError(capability_id) from exc

    def _materialize_implementation(self, capability_id: str):
        if capability_id in self._materialized:
            return self._materialized[capability_id]
        try:
            meta, compiled_meta_hash, _origin = self._records[capability_id]
        except KeyError as exc:
            raise KeyError(capability_id) from exc
        if meta_sha256(meta) != compiled_meta_hash:
            raise CompactDNAMaterializationError(
                f"Compiled MetaLayer drift detected for {capability_id}"
            )
        implementation = _load_implementation(meta.implementation)
        actual_code_hash = _callable_sha256(implementation)
        if actual_code_hash != meta.code_sha256:
            raise CompactDNAMaterializationError(
                f"Code/Compact-DNA hash mismatch for {capability_id}: "
                f"declared={meta.code_sha256} actual={actual_code_hash}"
            )
        self._materialized[capability_id] = implementation
        return implementation

    def get(self, capability_id: str) -> CapabilityPackage:
        if capability_id in self._packages:
            return self._packages[capability_id]
        try:
            meta, compiled_meta_hash, _origin = self._records[capability_id]
        except KeyError as exc:
            raise KeyError(capability_id) from exc
        if meta_sha256(meta) != compiled_meta_hash:
            raise CompactDNAMaterializationError(
                f"Compiled MetaLayer drift detected for {capability_id}"
            )
        package = CapabilityPackage(
            meta=meta,
            execute=_DeferredImplementation(self, capability_id),
        )
        self._packages[capability_id] = package
        return package

    def providers_for(self, requirement: str) -> list[CapabilityPackage]:
        # Metadata/provider resolution itself never imports executable code.
        return [self.get(capability_id) for capability_id in self._provides_index.get(requirement, [])]

    def all(self) -> list[CapabilityPackage]:
        return [self.get(capability_id) for capability_id in sorted(self._records)]

    def clone(self) -> CapabilityRegistry:
        cloned = CapabilityRegistry()
        for package in self.all():
            cloned.register(package)
        return cloned


def load_compact_registry(path: str | Path) -> CompactCapabilityRegistry:
    return CompactCapabilityRegistry.from_file(path)


def compact_artifact_info(path: str | Path) -> dict:
    payload = _decode_artifact(path)
    return {
        "schema": payload["schema"],
        "compiler_version": payload["compiler_version"],
        "fingerprint": payload["fingerprint"],
        "source_registry_sha256": payload["source_registry_sha256"],
        "capability_count": payload["capability_count"],
        "provides": sorted(payload["provides_index"]),
        "artifact_bytes": Path(path).stat().st_size,
    }
