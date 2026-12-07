from __future__ import annotations

import hashlib
import importlib
import inspect
from pathlib import Path
from typing import Callable

from .capability_package import CapabilityPackage, CapabilityCallable
from .capability_registry import CapabilityRegistry
from .meta_parser import MetaParser


def _load_implementation(reference: str) -> CapabilityCallable:
    """Resolve a trusted local ``module:callable`` reference declared by MetaLayer.

    GW-001 intentionally limits executable bindings to the Gestaltwandler package.
    Later trust levels/signatures can replace this local allow-list.
    """
    try:
        module_name, attribute = reference.split(":", 1)
    except ValueError as exc:
        raise RuntimeError(f"Invalid implementation reference: {reference}") from exc

    if not module_name.startswith("gestaltwandler."):
        raise RuntimeError(f"Implementation outside trusted package: {reference}")

    module = importlib.import_module(module_name)
    implementation = getattr(module, attribute, None)
    if implementation is None or not callable(implementation):
        raise RuntimeError(f"Implementation is not callable: {reference}")
    # GW-005 permits no-argument callable classes so a registry load creates a
    # fresh stateful implementation instance rather than sharing module globals.
    if inspect.isclass(implementation):
        implementation = implementation()
    return implementation


def _callable_sha256(implementation: Callable) -> str:
    """Hash the concrete callable source for the first code↔meta binding proof."""
    target = type(implementation) if not inspect.isfunction(implementation) and not inspect.ismethod(implementation) else implementation
    source = inspect.getsource(target).replace("\r\n", "\n").encode("utf-8")
    return hashlib.sha256(source).hexdigest()


def load_registry(*capability_dirs: str | Path) -> CapabilityRegistry:
    """Load one or more local Capability manifest directories into one registry.

    The one-directory GW-001/GW-002 call form remains unchanged. GW-003 uses a
    second directory for its demonstrator so the frozen four-capability base
    registry is not polluted.
    """
    if not capability_dirs:
        raise ValueError("At least one capability directory is required")
    registry = CapabilityRegistry()
    paths = [path for directory in capability_dirs for path in sorted(Path(directory).glob("*.yaml"))]
    for path in paths:
        meta = MetaParser.parse_file(path)
        implementation = _load_implementation(meta.implementation)
        actual_hash = _callable_sha256(implementation)
        if actual_hash != meta.code_sha256:
            raise RuntimeError(
                f"Code/meta hash mismatch for {meta.id}: "
                f"declared={meta.code_sha256} actual={actual_hash}"
            )
        registry.register(CapabilityPackage(meta=meta, execute=implementation))
    return registry
