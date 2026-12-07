from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from numbers import Number

from .meta_schema import ContextSpec, PortSpec


class RuntimeContractError(RuntimeError):
    """Raised when an implementation violates its declared runtime port shape."""


@dataclass(frozen=True, slots=True)
class TypedValue:
    type: str
    value: object
    runtime: str


def validate_runtime_value(value: object, port: PortSpec, capability_id: str) -> None:
    runtime = port.runtime
    valid = {
        "any": lambda v: True,
        "bytes": lambda v: isinstance(v, (bytes, bytearray)),
        "mapping": lambda v: isinstance(v, Mapping),
        "text": lambda v: isinstance(v, str),
        "number": lambda v: isinstance(v, Number) and not isinstance(v, bool),
        "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
        "boolean": lambda v: isinstance(v, bool),
    }[runtime](value)
    if not valid:
        raise RuntimeContractError(
            f"Capability {capability_id} violated port {port.name}: "
            f"declared runtime={runtime}, actual={type(value).__name__}"
        )


def validate_context_value(value: object, spec: ContextSpec, capability_id: str) -> None:
    """Validate a declared non-payload execution-context value."""
    runtime = spec.runtime
    valid = {
        "any": lambda v: True,
        "bytes": lambda v: isinstance(v, (bytes, bytearray)),
        "mapping": lambda v: isinstance(v, Mapping),
        "text": lambda v: isinstance(v, str),
        "number": lambda v: isinstance(v, Number) and not isinstance(v, bool),
        "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
        "boolean": lambda v: isinstance(v, bool),
    }[runtime](value)
    if not valid:
        raise RuntimeContractError(
            f"Capability {capability_id} violated context input {spec.name}: "
            f"declared runtime={runtime}, actual={type(value).__name__}"
        )
