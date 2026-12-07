from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
import ast
import hashlib
import importlib.util
import inspect
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Protocol

import yaml

from .capability_gap import CapabilityGapDetector, RequirementCatalogSpec, registry_sha256
from .capability_package import CapabilityPackage
from .capability_registry import CapabilityRegistry
from .goal_model import GoalModel
from .meta_schema import CapabilityMeta
from .situation_model import SituationModel


class GenesisError(RuntimeError):
    """Base error for a GW-009 Genesis contract violation."""


class GenesisEligibilityError(GenesisError):
    """The selected Gap is not explicitly eligible for Capability Genesis."""


class StaleGapError(GenesisError):
    """The Gap no longer describes the exact current Registry/Goal knowledge state."""


class GenesisBackendError(GenesisError):
    """The selected implementation backend cannot build the requested capability."""


class GenesisQualificationError(GenesisError):
    """A generated candidate failed isolation/contract/constraint qualification."""


class AssimilationError(GenesisError):
    """A candidate cannot be admitted into the current Registry."""


@dataclass(frozen=True, slots=True)
class GenesisGap:
    requirement_id: str
    reason: str
    resolution_class: str
    genesis_eligible: bool
    provides: tuple[str, ...]
    requires: tuple[str, ...]
    input_ports: tuple[dict, ...]
    output_ports: tuple[dict, ...]
    constraints: dict


@dataclass(frozen=True, slots=True)
class VerifiedGapEnvelope:
    schema: str
    fingerprint: str
    goal_outcome: str
    goal_sha256: str
    registry_sha256: str
    requirement_catalog_sha256: str
    situation: dict
    gaps: tuple[GenesisGap, ...]
    raw: dict = field(repr=False)


@dataclass(frozen=True, slots=True)
class GenesisSpecification:
    schema: str
    source_gap_fingerprint: str
    goal_outcome: str
    goal_sha256: str
    source_registry_sha256: str
    requirement_catalog_sha256: str
    requirement_id: str
    candidate_capability_id: str
    provides: tuple[str, ...]
    requires: tuple[str, ...]
    input_ports: tuple[dict, ...]
    output_ports: tuple[dict, ...]
    constraints: dict
    fingerprint: str = ""

    def payload_without_fingerprint(self) -> dict:
        payload = asdict(self)
        payload.pop("fingerprint", None)
        return payload

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class GenesisWorkOrder:
    schema: str
    role: str
    task: str
    specification_fingerprint: str
    source_gap_fingerprint: str
    hard_invariants: tuple[str, ...]
    fingerprint: str = ""

    def payload_without_fingerprint(self) -> dict:
        payload = asdict(self)
        payload.pop("fingerprint", None)
        return payload

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class QualificationEvidence:
    schema: str
    candidate_capability_id: str
    specification_fingerprint: str
    source_sha256: str
    callable_sha256: str
    manifest_sha256: str
    qualification_suite_sha256: str
    qualification_policy_sha256: str
    execution_profile: str
    process_isolation: bool
    offline_constraint_verified: bool
    cpu_only_constraint_verified: bool
    samples: int
    correct: int
    measured_quality: float
    required_quality: float | None
    output_contract_passed: bool
    fingerprint: str = ""

    def payload_without_fingerprint(self) -> dict:
        payload = asdict(self)
        payload.pop("fingerprint", None)
        return payload

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class GenesisCandidate:
    specification: GenesisSpecification
    work_order: GenesisWorkOrder
    source_path: Path
    manifest_path: Path
    source_sha256: str
    callable_sha256: str
    manifest_sha256: str
    package: CapabilityPackage
    qualification: QualificationEvidence | None = None


@dataclass(frozen=True, slots=True)
class AssimilationReceipt:
    schema: str
    source_gap_fingerprint: str
    specification_fingerprint: str
    qualification_fingerprint: str
    capability_id: str
    capability_version: str
    code_sha256: str
    meta_sha256: str
    registry_before_sha256: str
    registry_after_sha256: str
    original_gap_closed: bool
    post_analysis_status: str
    post_analysis_gap_reason: str | None
    fingerprint: str = ""

    def payload_without_fingerprint(self) -> dict:
        payload = asdict(self)
        payload.pop("fingerprint", None)
        return payload

    def to_dict(self) -> dict:
        return asdict(self)


def _canonical_sha256(payload: object) -> str:
    raw = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _full_meta_sha256(meta: CapabilityMeta) -> str:
    return _canonical_sha256(meta.model_dump(mode="json"))


def canonical_goal_sha256(goal: GoalModel) -> str:
    return _canonical_sha256(goal.model_dump(mode="json"))


def load_verified_gap(path: str | Path) -> VerifiedGapEnvelope:
    source = Path(path)
    payload = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise GenesisError("Capability Gap JSON must be an object")
    fingerprint = payload.get("fingerprint")
    if not isinstance(fingerprint, str) or len(fingerprint) != 64:
        raise GenesisError("Capability Gap is missing a valid fingerprint")
    canonical_payload = dict(payload)
    canonical_payload.pop("fingerprint", None)
    if _canonical_sha256(canonical_payload) != fingerprint:
        raise GenesisError("Capability Gap fingerprint mismatch; input was changed after GW-008")
    if payload.get("schema") != CapabilityGapDetector.SCHEMA:
        raise GenesisError(f"Unsupported Capability Gap schema: {payload.get('schema')}")

    gaps: list[GenesisGap] = []
    for item in payload.get("gaps", []):
        gaps.append(
            GenesisGap(
                requirement_id=item["requirement_id"],
                reason=item["reason"],
                resolution_class=item["resolution_class"],
                genesis_eligible=bool(item["genesis_eligible"]),
                provides=tuple(item.get("provides", [])),
                requires=tuple(item.get("requires", [])),
                input_ports=tuple(item.get("input_ports", [])),
                output_ports=tuple(item.get("output_ports", [])),
                constraints=dict(item.get("constraints", {})),
            )
        )
    return VerifiedGapEnvelope(
        schema=payload["schema"],
        fingerprint=fingerprint,
        goal_outcome=payload["goal_outcome"],
        goal_sha256=payload["goal_sha256"],
        registry_sha256=payload["registry_sha256"],
        requirement_catalog_sha256=payload["requirement_catalog_sha256"],
        situation=dict(payload["situation"]),
        gaps=tuple(gaps),
        raw=payload,
    )


def verify_gap_context(
    gap: VerifiedGapEnvelope,
    *,
    goal: GoalModel,
    situation: SituationModel,
    registry: CapabilityRegistry,
    catalog: RequirementCatalogSpec,
) -> None:
    mismatches: list[str] = []
    if canonical_goal_sha256(goal) != gap.goal_sha256:
        mismatches.append("goal_sha256")
    if situation.model_dump(mode="json") != gap.situation:
        mismatches.append("situation")
    if registry_sha256(registry) != gap.registry_sha256:
        mismatches.append("registry_sha256")
    if catalog.sha256 != gap.requirement_catalog_sha256:
        mismatches.append("requirement_catalog_sha256")
    if goal.primary_outcome != gap.goal_outcome:
        mismatches.append("goal_outcome")
    if mismatches:
        raise StaleGapError("Gap context is stale or mismatched: " + ", ".join(mismatches))


def _safe_capability_id(requirement_id: str, gap_fingerprint: str) -> str:
    stem = re.sub(r"[^a-z0-9_.-]+", "_", requirement_id.lower()).strip("._-")
    if not stem:
        raise GenesisError("Requirement id cannot be converted into a capability id")
    return f"genesis.{stem}.{gap_fingerprint[:12]}"


class GenesisPlanner:
    SCHEMA = "gestaltwandler.genesis_specification.v1"
    WORK_ORDER_SCHEMA = "gestaltwandler.genesis_work_order.v1"

    def plan(
        self,
        gap: VerifiedGapEnvelope,
        *,
        requirement_id: str | None = None,
    ) -> tuple[GenesisSpecification, GenesisWorkOrder]:
        selected = [item for item in gap.gaps if item.genesis_eligible]
        if requirement_id is not None:
            selected = [item for item in selected if item.requirement_id == requirement_id]
        if not selected:
            raise GenesisEligibilityError("No selected Gap is explicitly genesis_eligible=true")
        if len(selected) != 1:
            raise GenesisEligibilityError(
                "GW-009 requires exactly one explicitly selected Genesis-eligible Gap"
            )
        target = selected[0]
        # The v0.8.1 gate is a triple, not a trust in one boolean that could be
        # introduced by a future producer with different semantics.
        if not (
            target.genesis_eligible is True
            and target.reason == "no_provider"
            and target.resolution_class == "capability_missing"
        ):
            raise GenesisEligibilityError(
                "GW-009 accepts only no_provider → capability_missing → genesis_eligible=true"
            )

        spec = GenesisSpecification(
            schema=self.SCHEMA,
            source_gap_fingerprint=gap.fingerprint,
            goal_outcome=gap.goal_outcome,
            goal_sha256=gap.goal_sha256,
            source_registry_sha256=gap.registry_sha256,
            requirement_catalog_sha256=gap.requirement_catalog_sha256,
            requirement_id=target.requirement_id,
            candidate_capability_id=_safe_capability_id(target.requirement_id, gap.fingerprint),
            provides=target.provides,
            requires=target.requires,
            input_ports=target.input_ports,
            output_ports=target.output_ports,
            constraints=target.constraints,
        )
        spec = replace(spec, fingerprint=_canonical_sha256(spec.payload_without_fingerprint()))
        invariants = [
            "implementation_must_match_genesis_specification",
            "no_undeclared_semantic_requirements",
            "typed_ports_must_match_gap_exactly",
            "candidate_must_pass_isolated_qualification_before_assimilation",
        ]
        if target.constraints.get("offline") is True:
            invariants.append("offline_execution_required")
        if target.constraints.get("cpu_only") is True:
            invariants.append("cpu_only_execution_required")
        if target.constraints.get("quality_min") is not None:
            invariants.append("measured_quality_must_meet_gap_minimum")
        work_order = GenesisWorkOrder(
            schema=self.WORK_ORDER_SCHEMA,
            role="capability_developer",
            task=(
                f"Implement missing capability {spec.requirement_id} exactly from Genesis "
                f"Specification {spec.fingerprint}; do not widen ports, requirements, or hard constraints."
            ),
            specification_fingerprint=spec.fingerprint,
            source_gap_fingerprint=gap.fingerprint,
            hard_invariants=tuple(invariants),
        )
        work_order = replace(
            work_order,
            fingerprint=_canonical_sha256(work_order.payload_without_fingerprint()),
        )
        return spec, work_order


class GenesisBackend(Protocol):
    name: str

    def materialize(
        self,
        specification: GenesisSpecification,
        work_order: GenesisWorkOrder,
        *,
        project_root: Path,
    ) -> GenesisCandidate:
        ...


_TERRAIN_FUNCTION = '''def terrain_classification(payload: object, _: dict) -> dict:\n    if not isinstance(payload, (bytes, bytearray)):\n        raise TypeError("terrain_classification requires RGB PPM bytes")\n    raw = bytes(payload)\n    if not raw.startswith(b"P6\\n"):\n        raise ValueError("data.image.rgb.v1 demonstrator expects binary PPM/P6")\n    header_end = raw.find(b"\\n255\\n")\n    if header_end < 0:\n        raise ValueError("invalid PPM header")\n    dims = raw[3:header_end].strip().split()\n    if len(dims) != 2:\n        raise ValueError("invalid PPM dimensions")\n    width, height = int(dims[0]), int(dims[1])\n    pixels = raw[header_end + 5:]\n    if width <= 0 or height <= 0 or len(pixels) != width * height * 3:\n        raise ValueError("PPM payload length does not match dimensions")\n    count = width * height\n    r = sum(pixels[0::3]) / count\n    g = sum(pixels[1::3]) / count\n    b = sum(pixels[2::3]) / count\n    if g > r * 1.15 and g > b * 1.15:\n        label, confidence = "vegetation", min(0.99, 0.70 + (g - max(r, b)) / 255.0)\n    elif b > r * 1.10 and b > g * 1.10:\n        label, confidence = "water", min(0.99, 0.70 + (b - max(r, g)) / 255.0)\n    elif r > 175 and g > 145 and b < 145:\n        label, confidence = "sand", min(0.99, 0.72 + (r + g - 2 * b) / 1020.0)\n    elif max(r, g, b) - min(r, g, b) < 28 and (r + g + b) / 3 < 180:\n        label, confidence = "rock", 0.86\n    else:\n        label, confidence = "mixed", 0.80\n    return {\n        "label": label,\n        "confidence": round(float(confidence), 4),\n        "mean_rgb": [round(r, 2), round(g, 2), round(b, 2)],\n    }\n'''


def _callable_hash_from_function_source(function_source: str) -> str:
    return hashlib.sha256(function_source.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def _candidate_module_name(spec: GenesisSpecification) -> str:
    return re.sub(r"[^a-z0-9_]", "_", spec.requirement_id.lower()) + "_" + spec.fingerprint[:12]


def _load_generated_callable(path: Path, module_name: str):
    dynamic_name = f"_gw009_candidate_{module_name}_{hashlib.sha256(str(path).encode()).hexdigest()[:8]}"
    module_spec = importlib.util.spec_from_file_location(dynamic_name, path)
    if module_spec is None or module_spec.loader is None:
        raise GenesisQualificationError(f"Cannot import generated source: {path}")
    module = importlib.util.module_from_spec(module_spec)
    sys.modules[dynamic_name] = module
    try:
        module_spec.loader.exec_module(module)
    finally:
        sys.modules.pop(dynamic_name, None)
    implementation = getattr(module, "terrain_classification", None)
    if implementation is None or not callable(implementation):
        raise GenesisQualificationError("Generated module does not expose terrain_classification")
    return implementation


class ReferenceTerrainGenesisBackend:
    """Deterministic GW-009 reference builder for the terrain demonstrator.

    This backend proves the Genesis pipeline. It is deliberately not presented as
    a general-purpose code generator; future KI-company adapters can implement the
    same backend protocol while remaining behind the same specification and gates.
    """

    name = "reference-terrain-v1"

    def materialize(
        self,
        specification: GenesisSpecification,
        work_order: GenesisWorkOrder,
        *,
        project_root: Path,
    ) -> GenesisCandidate:
        if specification.requirement_id != "terrain_classification":
            raise GenesisBackendError(
                f"Reference backend supports terrain_classification only, got {specification.requirement_id}"
            )
        if tuple(port.get("type") for port in specification.input_ports) != (
            "data.image.rgb.v1",
        ):
            raise GenesisBackendError("Reference backend input contract does not match terrain v1")
        if tuple(port.get("type") for port in specification.output_ports) != (
            "data.terrain.classification.v1",
        ):
            raise GenesisBackendError("Reference backend output contract does not match terrain v1")

        root = Path(project_root).resolve()
        generated_dir = root / "src" / "gestaltwandler" / "genesis_generated"
        manifest_dir = root / "config" / "genesis_capabilities"
        generated_dir.mkdir(parents=True, exist_ok=True)
        manifest_dir.mkdir(parents=True, exist_ok=True)
        init_file = generated_dir / "__init__.py"
        if not init_file.exists():
            init_file.write_text(
                '"""Capabilities materialized by the GW-009 Genesis pipeline."""\n',
                encoding="utf-8",
            )

        module_name = _candidate_module_name(specification)
        source_path = generated_dir / f"{module_name}.py"
        source_text = (
            '"""GW-009 generated candidate bound to Genesis Specification '
            + specification.fingerprint
            + '."""\n\nfrom __future__ import annotations\n\n'
            + _TERRAIN_FUNCTION
        )
        if source_path.exists() and source_path.read_text(encoding="utf-8") != source_text:
            raise GenesisBackendError(f"Refusing to overwrite non-identical generated source: {source_path}")
        source_path.write_text(source_text, encoding="utf-8")
        source_sha = _file_sha256(source_path)
        callable_sha = _callable_hash_from_function_source(_TERRAIN_FUNCTION)

        meta_payload = {
            "id": specification.candidate_capability_id,
            "version": "0.9.1",
            "kind": "transform",
            "purpose": "Classify terrain from offline RGB imagery; GW-009 Genesis demonstrator",
            "provides": list(specification.provides),
            "requires": list(specification.requires),
            "input_ports": list(specification.input_ports),
            "output_ports": list(specification.output_ports),
            "context_inputs": [],
            "implementation": f"gestaltwandler.genesis_generated.{module_name}:terrain_classification",
            "resources": {"cpu_cost": 0.25, "storage_factor": 1.0},
            "code_sha256": callable_sha,
            "owner": "gestaltwandler-genesis",
            "status": "experimental",
            "architecture_reference": "MASTER_PROJECT.md#GW-009",
            "current_work": f"Generated from Capability Gap {specification.source_gap_fingerprint}",
            "invariants": [
                "genesis_specification_bound",
                "typed_contract_matches_gap",
                "no_undeclared_semantic_requirements",
            ],
        }
        meta = CapabilityMeta.model_validate(meta_payload)
        implementation = _load_generated_callable(source_path, module_name)
        actual_callable_hash = hashlib.sha256(
            inspect.getsource(implementation).replace("\r\n", "\n").encode("utf-8")
        ).hexdigest()
        if actual_callable_hash != callable_sha:
            raise GenesisBackendError("Generated callable hash does not match candidate MetaLayer")
        package = CapabilityPackage(meta=meta, execute=implementation)

        manifest_path = manifest_dir / f"{module_name}.yaml"
        manifest_text = yaml.safe_dump(
            {"capability": meta.model_dump(mode="json")},
            sort_keys=False,
            allow_unicode=True,
        )
        if manifest_path.exists() and manifest_path.read_text(encoding="utf-8") != manifest_text:
            raise GenesisBackendError(f"Refusing to overwrite non-identical manifest: {manifest_path}")
        manifest_path.write_text(manifest_text, encoding="utf-8")

        return GenesisCandidate(
            specification=specification,
            work_order=work_order,
            source_path=source_path,
            manifest_path=manifest_path,
            source_sha256=source_sha,
            callable_sha256=callable_sha,
            manifest_sha256=_file_sha256(manifest_path),
            package=package,
        )


def make_ppm(width: int, height: int, rgb: tuple[int, int, int]) -> bytes:
    if width <= 0 or height <= 0 or any(channel < 0 or channel > 255 for channel in rgb):
        raise ValueError("invalid PPM dimensions or RGB value")
    return f"P6\n{width} {height}\n255\n".encode("ascii") + bytes(rgb) * (width * height)


def _qualification_dataset() -> tuple[tuple[str, bytes], ...]:
    return (
        ("vegetation", make_ppm(8, 8, (55, 175, 65))),
        ("vegetation", make_ppm(8, 8, (70, 190, 80))),
        ("vegetation", make_ppm(8, 8, (40, 150, 50))),
        ("water", make_ppm(8, 8, (45, 90, 190))),
        ("water", make_ppm(8, 8, (60, 100, 205))),
        ("sand", make_ppm(8, 8, (215, 185, 95))),
        ("sand", make_ppm(8, 8, (200, 165, 80))),
        ("rock", make_ppm(8, 8, (110, 115, 112))),
        ("rock", make_ppm(8, 8, (145, 142, 148))),
        ("mixed", make_ppm(8, 8, (150, 95, 145))),
    )


class GenesisQualifier:
    SCHEMA = "gestaltwandler.genesis_qualification.v2"
    EXECUTION_PROFILE = "pure_python_closed_world_v1"
    # GW-009 reference qualification intentionally uses a closed-world Python
    # profile. This is stronger and more honest than claiming that ``-I`` alone
    # is an OS/network sandbox. Future backends may define other signed policies.
    _ALLOWED_IMPORT_MODULES = {"__future__"}
    _FORBIDDEN_CALLS = {
        "open", "exec", "eval", "compile", "__import__", "getattr", "setattr",
        "delattr", "globals", "locals", "vars", "breakpoint", "input",
    }
    _FORBIDDEN_NAMES = {
        "__builtins__", "__loader__", "__spec__", "__import__",
    }

    @classmethod
    def _policy_sha256(cls) -> str:
        return _canonical_sha256({
            "schema": cls.SCHEMA,
            "execution_profile": cls.EXECUTION_PROFILE,
            "allowed_import_modules": sorted(cls._ALLOWED_IMPORT_MODULES),
            "forbidden_calls": sorted(cls._FORBIDDEN_CALLS),
            "forbidden_names": sorted(cls._FORBIDDEN_NAMES),
            "runner": "python -I; env cleared; subprocess timeout=15s",
        })

    @staticmethod
    def _suite_sha256(dataset: tuple[tuple[str, bytes], ...]) -> str:
        return _canonical_sha256([
            {"expected": expected, "payload_sha256": hashlib.sha256(payload).hexdigest()}
            for expected, payload in dataset
        ])

    def qualify(self, candidate: GenesisCandidate) -> GenesisCandidate:
        spec = candidate.specification
        meta = candidate.package.meta

        if _canonical_sha256(spec.payload_without_fingerprint()) != spec.fingerprint:
            raise GenesisQualificationError("Genesis Specification fingerprint mismatch")
        if _canonical_sha256(candidate.work_order.payload_without_fingerprint()) != candidate.work_order.fingerprint:
            raise GenesisQualificationError("Genesis Work Order fingerprint mismatch")
        if candidate.work_order.specification_fingerprint != spec.fingerprint:
            raise GenesisQualificationError("Genesis Work Order is not bound to candidate specification")

        # Prevent TOCTOU drift between materialization and qualification. The exact
        # source and manifest qualified here must be the bytes later assimilated.
        if _file_sha256(candidate.source_path) != candidate.source_sha256:
            raise GenesisQualificationError("Generated source changed after materialization")
        if _file_sha256(candidate.manifest_path) != candidate.manifest_sha256:
            raise GenesisQualificationError("Generated manifest changed after materialization")
        manifest_payload = yaml.safe_load(candidate.manifest_path.read_text(encoding="utf-8"))
        try:
            manifest_meta = CapabilityMeta.model_validate(manifest_payload["capability"])
        except Exception as exc:
            raise GenesisQualificationError(f"Generated manifest is not a valid CapabilityMeta: {exc}") from exc
        if _full_meta_sha256(manifest_meta) != _full_meta_sha256(meta):
            raise GenesisQualificationError("Generated manifest MetaLayer differs from in-memory candidate MetaLayer")
        reloaded = _load_generated_callable(candidate.source_path, _candidate_module_name(spec))
        reloaded_callable_sha = hashlib.sha256(
            inspect.getsource(reloaded).replace("\r\n", "\n").encode("utf-8")
        ).hexdigest()
        if reloaded_callable_sha != candidate.callable_sha256:
            raise GenesisQualificationError("Generated callable changed after materialization")

        if tuple(meta.provides) != spec.provides or tuple(meta.requires) != spec.requires:
            raise GenesisQualificationError("Candidate semantic contract drifted from Genesis Specification")
        if tuple(port.model_dump(mode="json") for port in meta.input_ports) != spec.input_ports:
            raise GenesisQualificationError("Candidate input port contract drifted from Genesis Specification")
        if tuple(port.model_dump(mode="json") for port in meta.output_ports) != spec.output_ports:
            raise GenesisQualificationError("Candidate output port contract drifted from Genesis Specification")
        if meta.code_sha256 != candidate.callable_sha256:
            raise GenesisQualificationError("Candidate code_sha256 does not bind generated callable")

        source = candidate.source_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(candidate.source_path))
        undeclared_imports: set[str] = set()
        forbidden_calls: set[str] = set()
        forbidden_names: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name not in self._ALLOWED_IMPORT_MODULES:
                        undeclared_imports.add(alias.name)
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if module not in self._ALLOWED_IMPORT_MODULES:
                    undeclared_imports.add(module or "<relative>")
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in self._FORBIDDEN_CALLS:
                forbidden_calls.add(node.func.id)
            elif isinstance(node, ast.Name) and node.id in self._FORBIDDEN_NAMES:
                forbidden_names.add(node.id)
        if undeclared_imports or forbidden_calls or forbidden_names:
            raise GenesisQualificationError(
                "Candidate violates closed-world qualification policy; "
                f"imports={sorted(undeclared_imports)} calls={sorted(forbidden_calls)} "
                f"names={sorted(forbidden_names)}"
            )

        dataset = _qualification_dataset()
        suite_sha256 = self._suite_sha256(dataset)
        policy_sha256 = self._policy_sha256()
        request_path = candidate.source_path.parent / f".{candidate.source_path.stem}.qualification.json"
        payload = [
            {"expected": expected, "payload_hex": image.hex()}
            for expected, image in dataset
        ]
        request_path.write_text(json.dumps(payload), encoding="utf-8")
        runner = r'''
import importlib.util, json, sys
module_path, request_path = sys.argv[1], sys.argv[2]
spec = importlib.util.spec_from_file_location("gw009_isolated_candidate", module_path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
items = json.load(open(request_path, "r", encoding="utf-8"))
results = []
for item in items:
    result = module.terrain_classification(bytes.fromhex(item["payload_hex"]), {})
    if not isinstance(result, dict) or "label" not in result or "confidence" not in result:
        raise SystemExit("invalid output contract")
    results.append({"expected": item["expected"], "actual": result["label"], "result": result})
print(json.dumps(results, sort_keys=True))
'''
        try:
            completed = subprocess.run(
                [sys.executable, "-I", "-c", runner, str(candidate.source_path), str(request_path)],
                cwd=str(candidate.source_path.parent),
                env={},
                check=True,
                capture_output=True,
                text=True,
                timeout=15,
            )
        except (subprocess.SubprocessError, OSError) as exc:
            raise GenesisQualificationError(f"Isolated candidate execution failed: {exc}") from exc
        finally:
            request_path.unlink(missing_ok=True)
        results = json.loads(completed.stdout)
        correct = sum(1 for item in results if item["expected"] == item["actual"])
        quality = correct / len(results)
        required_quality = spec.constraints.get("quality_min")
        if required_quality is not None and quality < float(required_quality):
            raise GenesisQualificationError(
                f"Measured quality {quality:.3f} is below required {float(required_quality):.3f}"
            )

        offline_required = spec.constraints.get("offline") is True
        cpu_only_required = spec.constraints.get("cpu_only") is True
        # Under the frozen reference profile the candidate is closed-world: no
        # imports except __future__, no dynamic import/eval/file I/O escape calls,
        # and successful execution in Python isolated mode with an empty env.
        # Evidence names state this exact scope; they are NOT claims of an OS-level
        # network namespace or hardware sandbox.
        offline_verified = (not offline_required) or (not undeclared_imports and not forbidden_calls and not forbidden_names)
        cpu_only_verified = (not cpu_only_required) or (not undeclared_imports and not forbidden_calls and not forbidden_names)
        if offline_required and not offline_verified:
            raise GenesisQualificationError("Offline constraint was not verified under closed-world profile")
        if cpu_only_required and not cpu_only_verified:
            raise GenesisQualificationError("CPU-only constraint was not verified under closed-world profile")
        evidence = QualificationEvidence(
            schema=self.SCHEMA,
            candidate_capability_id=meta.id,
            specification_fingerprint=spec.fingerprint,
            source_sha256=candidate.source_sha256,
            callable_sha256=candidate.callable_sha256,
            manifest_sha256=candidate.manifest_sha256,
            qualification_suite_sha256=suite_sha256,
            qualification_policy_sha256=policy_sha256,
            execution_profile=self.EXECUTION_PROFILE,
            process_isolation=True,
            offline_constraint_verified=offline_verified,
            cpu_only_constraint_verified=cpu_only_verified,
            samples=len(results),
            correct=correct,
            measured_quality=quality,
            required_quality=float(required_quality) if required_quality is not None else None,
            output_contract_passed=True,
        )
        evidence = replace(
            evidence,
            fingerprint=_canonical_sha256(evidence.payload_without_fingerprint()),
        )
        return replace(candidate, qualification=evidence)


class CapabilityAssimilator:
    SCHEMA = "gestaltwandler.assimilation_receipt.v1"

    def assimilate(
        self,
        candidate: GenesisCandidate,
        *,
        gap: VerifiedGapEnvelope,
        registry: CapabilityRegistry,
        goal: GoalModel,
        situation: SituationModel,
        catalog: RequirementCatalogSpec,
    ) -> AssimilationReceipt:
        if candidate.qualification is None:
            raise AssimilationError("Candidate must be qualified before assimilation")
        if candidate.specification.source_gap_fingerprint != gap.fingerprint:
            raise AssimilationError("Candidate was built from a different Capability Gap")
        qualification = candidate.qualification
        if _canonical_sha256(qualification.payload_without_fingerprint()) != qualification.fingerprint:
            raise AssimilationError("Qualification Evidence fingerprint mismatch")
        if qualification.specification_fingerprint != candidate.specification.fingerprint:
            raise AssimilationError("Qualification Evidence belongs to another Genesis Specification")
        if qualification.candidate_capability_id != candidate.package.meta.id:
            raise AssimilationError("Qualification Evidence belongs to another capability")
        if qualification.source_sha256 != candidate.source_sha256 or qualification.manifest_sha256 != candidate.manifest_sha256:
            raise AssimilationError("Qualification Evidence does not bind current candidate artifacts")
        if _file_sha256(candidate.source_path) != candidate.source_sha256 or _file_sha256(candidate.manifest_path) != candidate.manifest_sha256:
            raise AssimilationError("Candidate artifacts changed after qualification")
        before = registry_sha256(registry)
        if before != gap.registry_sha256:
            raise StaleGapError("Registry changed after Gap proof; re-run GW-008 before Genesis")
        # Reuse-before-Generate race gate: if any provider appeared since the Gap
        # was proven, do not admit a duplicate even if the caller built a candidate.
        for provided in candidate.specification.provides:
            if registry.providers_for(provided):
                raise AssimilationError(
                    f"Provider now exists for {provided}; Genesis candidate must not duplicate reusable capability"
                )
        # Transactional admission: stage the candidate in an independent Registry,
        # run post-analysis there, and mutate the authoritative Registry only after
        # every admission gate succeeds. A failed assimilation leaves live DNA intact.
        staging = registry.clone()
        staging.register(candidate.package)
        post = CapabilityGapDetector().analyze(
            goal=goal,
            situation=situation,
            registry=staging,
            catalog=catalog,
        )
        relevant = [g for g in post.gaps if g.requirement_id == candidate.specification.requirement_id]
        post_reason = relevant[0].reason if relevant else None
        original_gap_closed = post_reason != "no_provider"
        if not original_gap_closed:
            raise AssimilationError("Assimilation did not close the original no_provider Gap")

        # Re-check immediately before commit; this is the final Reuse-before-Generate
        # race barrier in the single-process reference runtime.
        if registry_sha256(registry) != before:
            raise StaleGapError("Registry changed during staged assimilation; retry from GW-008")
        registry.register(candidate.package)
        after = registry_sha256(registry)

        meta = candidate.package.meta
        receipt = AssimilationReceipt(
            schema=self.SCHEMA,
            source_gap_fingerprint=gap.fingerprint,
            specification_fingerprint=candidate.specification.fingerprint,
            qualification_fingerprint=candidate.qualification.fingerprint,
            capability_id=meta.id,
            capability_version=meta.version,
            code_sha256=meta.code_sha256,
            meta_sha256=_full_meta_sha256(meta),
            registry_before_sha256=before,
            registry_after_sha256=after,
            original_gap_closed=True,
            post_analysis_status=post.status,
            post_analysis_gap_reason=post_reason,
        )
        return replace(receipt, fingerprint=_canonical_sha256(receipt.payload_without_fingerprint()))


def write_json(payload: object, path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if hasattr(payload, "to_dict"):
        data = payload.to_dict()
    elif hasattr(payload, "__dataclass_fields__"):
        data = asdict(payload)
    else:
        data = payload
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return target
