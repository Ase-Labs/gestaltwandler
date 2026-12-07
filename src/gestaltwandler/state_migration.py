from __future__ import annotations

from dataclasses import dataclass

from .capability_package import CapabilityPackage
from .capability_registry import CapabilityRegistry
from .runtime_types import validate_runtime_value
from .state_types import CanonicalState, StateMigrationError


@dataclass(frozen=True, slots=True)
class StateTransformer:
    """A real CapabilityPackage indexed by its canonical state port route."""

    capability: CapabilityPackage

    @property
    def id(self) -> str:
        return self.capability.meta.id

    @property
    def source_type(self) -> str:
        return self.capability.meta.input_ports[0].type

    @property
    def target_type(self) -> str:
        return self.capability.meta.output_ports[0].type

    def apply(self, state: CanonicalState) -> CanonicalState:
        if state.type != self.source_type:
            raise StateMigrationError(
                f"Transformer {self.id} expects {self.source_type}, got {state.type}"
            )
        input_port = self.capability.meta.input_ports[0]
        output_port = self.capability.meta.output_ports[0]
        payload = dict(state.payload)
        validate_runtime_value(payload, input_port, self.id)
        transformed = self.capability.execute(payload, {})
        validate_runtime_value(transformed, output_port, self.id)
        if not isinstance(transformed, dict):
            # Runtime contract 'mapping' accepts general mappings; canonical state
            # freezes a detached dict so implementations cannot mutate it later.
            transformed = dict(transformed)
        return CanonicalState(
            type=self.target_type,
            payload=dict(transformed),
            source_capability=state.source_capability,
        )


class StateTransformerRegistry:
    """Deterministic index over real `kind: state_transformer` Capabilities."""

    def __init__(self) -> None:
        self._by_route: dict[tuple[str, str], StateTransformer] = {}

    @classmethod
    def from_capability_registry(cls, registry: CapabilityRegistry) -> "StateTransformerRegistry":
        result = cls()
        for capability in registry.all():
            result.register(capability)
        return result

    def register(self, capability: CapabilityPackage) -> None:
        meta = capability.meta
        if meta.kind != "state_transformer":
            raise ValueError(f"Not a state_transformer Capability: {meta.id}")
        if len(meta.input_ports) != 1 or len(meta.output_ports) != 1:
            raise ValueError(
                f"State Transformer {meta.id} requires exactly one input and one output port"
            )
        input_port = meta.input_ports[0]
        output_port = meta.output_ports[0]
        if input_port.runtime != "mapping" or output_port.runtime != "mapping":
            raise ValueError(f"State Transformer {meta.id} ports must use runtime=mapping")
        route = (input_port.type, output_port.type)
        if route in self._by_route:
            raise ValueError(f"State transformer route already registered: {route}")
        self._by_route[route] = StateTransformer(capability)

    def get(self, source_type: str, target_type: str) -> StateTransformer | None:
        return self._by_route.get((source_type, target_type))


@dataclass(frozen=True, slots=True)
class StateMigrationEvent:
    cycle: int
    source_capability: str
    target_capability: str
    exported_type: str
    imported_type: str
    transformer_id: str | None
    state_digest: str
    exported_state: CanonicalState
    imported_state: CanonicalState


class StateMigrationManager:
    """GW-005 capability state transfer at a reconfiguration boundary.

    MetaLayer authority rules:
    - source export type comes only from source Capability Meta,
    - target accepted import types come only from target Capability Meta,
    - the runtime cannot invent an undeclared state type,
    - incompatible versions require an explicitly registered, hash-bound
      `state_transformer` Capability,
    - import completes before the target Capability is executed.
    """

    def __init__(self, transformers: StateTransformerRegistry | None = None) -> None:
        self._transformers = transformers or StateTransformerRegistry()

    def migrate(
        self,
        *,
        cycle: int,
        source: CapabilityPackage,
        target: CapabilityPackage,
    ) -> StateMigrationEvent | None:
        if source.meta.id == target.meta.id:
            return None

        source_contract = source.meta.state
        target_contract = target.meta.state

        if source_contract is None or not source_contract.exports:
            if target_contract is None or not target_contract.imports:
                return None
            # Stateless -> stateful has no old state to preserve. The target may
            # start from its declared initial state; no migration is claimed.
            return None

        if target_contract is None or not target_contract.imports:
            raise StateMigrationError(
                f"State would be lost during {source.meta.id} -> {target.meta.id}: "
                "target declares no import contract"
            )

        exported = source.export_state()

        if exported.type in target_contract.imports:
            imported = exported
            transformer_id = None
        else:
            candidates: list[tuple[str, StateTransformer]] = []
            for target_type in sorted(target_contract.imports):
                transformer = self._transformers.get(exported.type, target_type)
                if transformer is not None:
                    candidates.append((target_type, transformer))
            if not candidates:
                raise StateMigrationError(
                    f"No declared state path for {source.meta.id} -> {target.meta.id}: "
                    f"export={exported.type}, imports={target_contract.imports}"
                )
            if len(candidates) > 1:
                raise StateMigrationError(
                    f"Ambiguous state migration path for {source.meta.id} -> {target.meta.id}"
                )
            _, transformer = candidates[0]
            imported = transformer.apply(exported)
            transformer_id = transformer.id

        target.import_state(imported)
        return StateMigrationEvent(
            cycle=cycle,
            source_capability=source.meta.id,
            target_capability=target.meta.id,
            exported_type=exported.type,
            imported_type=imported.type,
            transformer_id=transformer_id,
            state_digest=imported.digest(),
            exported_state=exported,
            imported_state=imported,
        )
