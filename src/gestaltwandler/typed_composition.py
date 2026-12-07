from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, TypeAlias, get_args

from .capability_package import CapabilityPackage
from .meta_schema import FallbackTrigger, PortSpec


class CompositionError(RuntimeError):
    """Base error for statically invalid capability compositions."""


class PortCompatibilityError(CompositionError):
    """Raised when ``A >> B`` has no compatible output/input port pair."""


class AmbiguousPortBindingError(CompositionError):
    """Raised when implicit ``>>`` binding would have more than one answer."""


class FallbackCompatibilityError(CompositionError):
    """Raised when ``A ?? B`` would not be a transparent typed substitution."""


@dataclass(frozen=True, slots=True)
class PortBinding:
    upstream_capability: str
    upstream_port: str
    downstream_capability: str
    downstream_port: str
    type: str
    runtime: str


@dataclass(frozen=True, slots=True)
class FallbackStage:
    """A statically validated GW-003 ``A ?? B`` stage.

    Semantics:
    - A is always attempted first.
    - B may run only for a declared trigger.
    - A and B must expose the same semantic role and identical typed ports.
    - the upstream payload is retained in-memory so B receives the same input.
    - no state migration, situation re-planning, degradation ladder or retry loop.
    """

    primary: CapabilityPackage
    fallback: CapabilityPackage
    triggers: tuple[FallbackTrigger, ...]
    operator: str = "??"

    def __post_init__(self) -> None:
        if not self.triggers:
            raise FallbackCompatibilityError("Fallback stage requires at least one trigger")
        if len(self.triggers) != len(set(self.triggers)):
            raise FallbackCompatibilityError("Fallback stage triggers must be unique")
        allowed = set(get_args(FallbackTrigger))
        invalid = [trigger for trigger in self.triggers if trigger not in allowed]
        if invalid:
            raise FallbackCompatibilityError(
                f"Fallback stage contains triggers outside Master vocabulary: {invalid}"
            )
        _validate_fallback_substitution(self.primary, self.fallback, self.triggers)

    @property
    def stage_id(self) -> str:
        return f"{self.primary.meta.id} ?? {self.fallback.meta.id}"

    @property
    def input_ports(self) -> list[PortSpec]:
        return self.primary.meta.input_ports

    @property
    def output_ports(self) -> list[PortSpec]:
        return self.primary.meta.output_ports

    def __rshift__(self, other: object) -> "TypedPipeline":
        return TypedPipeline.from_capabilities((self, other))


PipelineStage: TypeAlias = CapabilityPackage | FallbackStage


@dataclass(frozen=True, slots=True)
class TypedPipeline:
    """A statically validated sequential Capability Graph.

    ``>>`` keeps the frozen GW-002 rules. GW-003 additionally permits a
    FallbackStage as a node while preserving the same edge typing contract.
    """

    capabilities: tuple[PipelineStage, ...]
    bindings: tuple[PortBinding, ...]
    operator: str = ">>"

    @classmethod
    def from_capabilities(cls, capabilities: Iterable[object]) -> "TypedPipeline":
        caps = tuple(capabilities)
        if not caps:
            raise CompositionError("A typed pipeline requires at least one capability")
        for stage in caps:
            if not isinstance(stage, (CapabilityPackage, FallbackStage)):
                raise CompositionError(f"Unsupported pipeline stage: {type(stage).__name__}")

        typed_caps: tuple[PipelineStage, ...] = caps  # type: ignore[assignment]
        bindings: list[PortBinding] = []
        for upstream, downstream in zip(typed_caps, typed_caps[1:]):
            bindings.append(_implicit_binding(upstream, downstream))
        return cls(capabilities=typed_caps, bindings=tuple(bindings))

    def __rshift__(self, other: object) -> "TypedPipeline":
        return TypedPipeline.from_capabilities((*self.capabilities, other))

    @property
    def capability_ids(self) -> tuple[str, ...]:
        return tuple(_stage_id(stage) for stage in self.capabilities)

    def input_binding_for(self, capability_index: int) -> PortBinding | None:
        if capability_index <= 0:
            return None
        return self.bindings[capability_index - 1]

    def input_port_for(self, capability_index: int) -> PortSpec | None:
        binding = self.input_binding_for(capability_index)
        if binding is None:
            return None
        return _port_by_name(
            _input_ports(self.capabilities[capability_index]),
            binding.downstream_port,
        )

    def output_port_for(self, capability_index: int) -> PortSpec | None:
        stage = self.capabilities[capability_index]
        ports = _output_ports(stage)
        if capability_index < len(self.capabilities) - 1:
            binding = self.bindings[capability_index]
            return _port_by_name(ports, binding.upstream_port)
        if len(ports) == 1:
            return ports[0]
        if not ports:
            return None
        raise AmbiguousPortBindingError(
            f"Final capability {_stage_id(stage)} exposes multiple output ports; "
            "runtime requires an explicit final output contract"
        )

    def describe(self) -> str:
        lines: list[str] = []
        for index, stage in enumerate(self.capabilities):
            lines.append(_stage_id(stage))
            if index < len(self.bindings):
                binding = self.bindings[index]
                lines.append(
                    f">> [{binding.upstream_port}:{binding.type} -> {binding.downstream_port}]"
                )
        return "\n".join(lines)


def _validate_fallback_substitution(
    primary: CapabilityPackage,
    fallback: CapabilityPackage,
    triggers: tuple[FallbackTrigger, ...],
) -> None:
    # First validate transparent substitution itself. This keeps the typed
    # Capability contract authoritative independently of policy metadata.
    if primary.meta.kind != fallback.meta.kind:
        raise FallbackCompatibilityError(
            f"Cannot compose {primary.meta.id} ?? {fallback.meta.id}: capability kinds differ"
        )
    if set(primary.meta.provides) != set(fallback.meta.provides) or set(primary.meta.requires) != set(fallback.meta.requires):
        raise FallbackCompatibilityError(
            f"Cannot compose {primary.meta.id} ?? {fallback.meta.id}: semantic contracts differ"
        )
    if primary.meta.input_ports != fallback.meta.input_ports:
        raise FallbackCompatibilityError(
            f"Cannot compose {primary.meta.id} ?? {fallback.meta.id}: input port contracts differ"
        )
    if primary.meta.output_ports != fallback.meta.output_ports:
        raise FallbackCompatibilityError(
            f"Cannot compose {primary.meta.id} ?? {fallback.meta.id}: output port contracts differ"
        )

    # Then enforce MetaLayer policy authority. The graph may narrow a declared
    # policy, but it may never invent another replacement or new trigger.
    policy = primary.meta.fallback
    if policy is None:
        raise FallbackCompatibilityError(
            f"Cannot compose {primary.meta.id} ?? {fallback.meta.id}: "
            "primary declares no fallback policy in MetaLayer"
        )
    if policy.capability != fallback.meta.id:
        raise FallbackCompatibilityError(
            f"Cannot compose {primary.meta.id} ?? {fallback.meta.id}: "
            f"MetaLayer declares replacement {policy.capability}"
        )
    undeclared = [trigger for trigger in triggers if trigger not in policy.when]
    if undeclared:
        raise FallbackCompatibilityError(
            f"Cannot compose {primary.meta.id} ?? {fallback.meta.id}: "
            f"triggers not declared by MetaLayer: {undeclared}"
        )


def _implicit_binding(upstream: PipelineStage, downstream: PipelineStage) -> PortBinding:
    compatible: list[tuple[PortSpec, PortSpec]] = []
    for out_port in _output_ports(upstream):
        for in_port in _input_ports(downstream):
            if _ports_compatible(out_port, in_port):
                compatible.append((out_port, in_port))

    if not compatible:
        out_types = [p.type for p in _output_ports(upstream)] or ["<none>"]
        in_types = [p.type for p in _input_ports(downstream)] or ["<none>"]
        raise PortCompatibilityError(
            f"Cannot compose {_stage_id(upstream)} >> {_stage_id(downstream)}: "
            f"output types {out_types} do not satisfy input types {in_types}"
        )
    if len(compatible) > 1:
        pairs = [f"{o.name}->{i.name}:{o.type}" for o, i in compatible]
        raise AmbiguousPortBindingError(
            f"Ambiguous implicit binding for {_stage_id(upstream)} >> {_stage_id(downstream)}: {pairs}"
        )

    out_port, in_port = compatible[0]
    return PortBinding(
        upstream_capability=_stage_id(upstream),
        upstream_port=out_port.name,
        downstream_capability=_stage_id(downstream),
        downstream_port=in_port.name,
        type=out_port.type,
        runtime=(in_port.runtime if out_port.runtime == "any" else out_port.runtime),
    )


def _ports_compatible(out_port: PortSpec, in_port: PortSpec) -> bool:
    if out_port.type != in_port.type:
        return False
    return (
        out_port.runtime == in_port.runtime
        or out_port.runtime == "any"
        or in_port.runtime == "any"
    )


def _stage_id(stage: PipelineStage) -> str:
    if isinstance(stage, FallbackStage):
        return stage.stage_id
    return stage.meta.id


def _input_ports(stage: PipelineStage) -> list[PortSpec]:
    if isinstance(stage, FallbackStage):
        return stage.input_ports
    return stage.meta.input_ports


def _output_ports(stage: PipelineStage) -> list[PortSpec]:
    if isinstance(stage, FallbackStage):
        return stage.output_ports
    return stage.meta.output_ports


def _port_by_name(ports: list[PortSpec], name: str) -> PortSpec:
    for port in ports:
        if port.name == name:
            return port
    raise CompositionError(f"Port disappeared from validated contract: {name}")
