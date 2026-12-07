from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Mapping
from typing import Callable, TYPE_CHECKING

from .meta_schema import CapabilityMeta, FallbackTrigger
from .state_types import CanonicalState, StateContractError, validate_state_payload

if TYPE_CHECKING:
    from .typed_composition import FallbackStage, TypedPipeline

CapabilityCallable = Callable[[object, dict], object]


@dataclass(frozen=True, slots=True)
class CapabilityPackage:
    """Binds a stable capability contract to its executable implementation."""

    meta: CapabilityMeta
    execute: CapabilityCallable

    def __rshift__(self, other: object) -> "TypedPipeline":
        """Compose this stage with another stage using formal ``>>`` semantics."""
        from .typed_composition import TypedPipeline

        return TypedPipeline.from_capabilities((self, other))

    def fallback_to(
        self,
        other: "CapabilityPackage",
        *,
        when: tuple[FallbackTrigger, ...] | list[FallbackTrigger],
    ) -> "FallbackStage":
        """Materialize conceptual ``self ?? other`` for Python/GW-003.

        Python has no ``??`` overload token, therefore the source-level API is
        explicit while the graph operator remains machine-readable as ``??``.
        """
        from .typed_composition import FallbackStage

        return FallbackStage(primary=self, fallback=other, triggers=tuple(when))

    @property
    def is_stateful(self) -> bool:
        contract = self.meta.state
        return contract is not None and bool(contract.exports or contract.imports)

    def export_state(self) -> CanonicalState:
        """Export state only within the machine-readable MetaLayer contract."""
        contract = self.meta.state
        if contract is None or not contract.exports:
            raise StateContractError(
                f"Capability {self.meta.id} declares no exportable canonical state"
            )
        if len(contract.exports) != 1:
            raise StateContractError(
                f"Capability {self.meta.id} has an unsupported ambiguous export contract"
            )
        exporter = getattr(self.execute, "export_state", None)
        if exporter is None or not callable(exporter):
            raise StateContractError(
                f"Capability {self.meta.id} declares state export but implementation has no export_state()"
            )
        payload = exporter()
        if not isinstance(payload, Mapping):
            raise StateContractError(
                f"Capability {self.meta.id} export_state() must return a mapping"
            )
        state_type = contract.exports[0]
        detached = dict(payload)
        validate_state_payload(
            state_type=state_type,
            payload=detached,
            schema=contract.schemas[state_type],
            capability_id=self.meta.id,
        )
        return CanonicalState(
            type=state_type,
            payload=detached,
            source_capability=self.meta.id,
        )

    def import_state(self, state: CanonicalState) -> None:
        """Import only canonical state types explicitly accepted by MetaLayer."""
        contract = self.meta.state
        if contract is None or state.type not in contract.imports:
            allowed = [] if contract is None else contract.imports
            raise StateContractError(
                f"Capability {self.meta.id} does not accept state type {state.type}; allowed={allowed}"
            )
        validate_state_payload(
            state_type=state.type,
            payload=state.payload,
            schema=contract.schemas[state.type],
            capability_id=self.meta.id,
        )
        importer = getattr(self.execute, "import_state", None)
        if importer is None or not callable(importer):
            raise StateContractError(
                f"Capability {self.meta.id} declares state import but implementation has no import_state()"
            )
        importer(dict(state.payload))
