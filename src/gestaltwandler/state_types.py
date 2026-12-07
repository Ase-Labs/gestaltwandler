from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
import json
from numbers import Number

from .meta_schema import StatePayloadSchema


class StateContractError(RuntimeError):
    """Raised when executable state behavior violates the MetaLayer state contract."""


class StateMigrationError(RuntimeError):
    """Raised when state cannot be transferred without violating declared contracts."""


@dataclass(frozen=True, slots=True)
class CanonicalState:
    """Portable state envelope exchanged between Capability implementations."""

    type: str
    payload: Mapping[str, object]
    source_capability: str

    def digest(self) -> str:
        """Digest the full canonical envelope, not only its payload."""
        canonical = json.dumps(
            {
                "type": self.type,
                "payload": dict(self.payload),
                "source_capability": self.source_capability,
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()


def validate_state_payload(
    *,
    state_type: str,
    payload: Mapping[str, object],
    schema: StatePayloadSchema,
    capability_id: str,
) -> None:
    """Validate one canonical state payload against its MetaLayer schema."""
    fields = schema.fields
    missing = sorted(
        name for name, spec in fields.items()
        if spec.required and name not in payload
    )
    if missing:
        raise StateContractError(
            f"Capability {capability_id} state {state_type} is missing required fields: {missing}"
        )

    if not schema.allow_extra:
        extra = sorted(set(payload) - set(fields))
        if extra:
            raise StateContractError(
                f"Capability {capability_id} state {state_type} has undeclared fields: {extra}"
            )

    def matches(value: object, runtime: str) -> bool:
        return {
            "any": lambda v: True,
            "bytes": lambda v: isinstance(v, (bytes, bytearray)),
            "mapping": lambda v: isinstance(v, Mapping),
            "text": lambda v: isinstance(v, str),
            "number": lambda v: isinstance(v, Number) and not isinstance(v, bool),
            "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
            "boolean": lambda v: isinstance(v, bool),
        }[runtime](value)

    for name, spec in fields.items():
        if name not in payload:
            continue
        if not matches(payload[name], spec.runtime):
            raise StateContractError(
                f"Capability {capability_id} state {state_type} field {name} "
                f"declares runtime={spec.runtime}, actual={type(payload[name]).__name__}"
            )
