from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable

from .capability_package import CapabilityPackage
from .capability_registry import CapabilityRegistry
from .meta_schema import DegradationLevel, DegradationTrigger, ResourceDimension
from .runtime_executor import ExecutionResult, RuntimeExecutor
from .state_migration import StateMigrationEvent, StateMigrationManager
from .state_types import StateMigrationError
from .typed_composition import TypedPipeline


class DegradationError(RuntimeError):
    """Base error for GW-006 controlled degradation."""


class DegradationPolicyError(DegradationError):
    """MetaLayer degradation policy is incomplete, inconsistent, or drifted."""


class DegradationTriggerError(DegradationError):
    """A requested degradation reason is not permitted by current MetaLayer policy."""


class DegradationFloorReached(DegradationError):
    """The ladder is already at SAFE_STATE and cannot degrade further."""


@dataclass(frozen=True, slots=True)
class DegradationRequest:
    """Explicit request to descend one degradation step.

    A generic ``resource_limit`` request is insufficient on its own because a
    lower tier may relieve one resource while worsening another. The pressured
    resource must therefore be named and must be declared by the current
    Capability MetaLayer as a resource this step is designed to relieve.
    """

    trigger: DegradationTrigger
    resource: ResourceDimension | None = None

    def __post_init__(self) -> None:
        if self.trigger == "resource_limit" and self.resource is None:
            raise DegradationTriggerError(
                "resource_limit degradation requires an explicit resource dimension"
            )
        if self.trigger != "resource_limit" and self.resource is not None:
            raise DegradationTriggerError(
                f"resource dimension is only valid with resource_limit, got {self.trigger}"
            )


LEVEL_ORDER: tuple[DegradationLevel, ...] = (
    "full",
    "degraded",
    "fallback",
    "minimal",
    "safe_state",
)


@dataclass(frozen=True, slots=True)
class DegradationStep:
    source: CapabilityPackage
    target: CapabilityPackage
    source_level: DegradationLevel
    target_level: DegradationLevel
    trigger: DegradationTrigger
    resource: ResourceDimension | None


@dataclass(frozen=True, slots=True)
class DegradationEvent:
    cycle: int
    trigger: DegradationTrigger
    resource: ResourceDimension | None
    source_capability: str
    target_capability: str
    source_level: DegradationLevel
    target_level: DegradationLevel


@dataclass(frozen=True, slots=True)
class DegradationGestalt:
    source: CapabilityPackage
    transform: CapabilityPackage
    sink: CapabilityPackage
    level: DegradationLevel
    pipeline: TypedPipeline

    @classmethod
    def compose(
        cls,
        *,
        source: CapabilityPackage,
        transform: CapabilityPackage,
        sink: CapabilityPackage,
    ) -> "DegradationGestalt":
        spec = transform.meta.degradation
        if spec is None:
            raise DegradationPolicyError(
                f"Capability {transform.meta.id} declares no degradation policy"
            )
        return cls(
            source=source,
            transform=transform,
            sink=sink,
            level=spec.level,
            pipeline=source >> transform >> sink,
        )

    @property
    def capability_ids(self) -> tuple[str, str, str]:
        return (self.source.meta.id, self.transform.meta.id, self.sink.meta.id)


class DegradationLadder:
    """A fully validated MetaLayer-authoritative degradation chain.

    GW-006 intentionally permits only the frozen order:
    FULL -> DEGRADED -> FALLBACK -> MINIMAL -> SAFE_STATE.
    The graph/runtime never supplies an arbitrary replacement target; the next
    target is read from the current Capability MetaLayer declaration.
    """

    def __init__(self, levels: tuple[CapabilityPackage, ...]) -> None:
        if len(levels) != len(LEVEL_ORDER):
            raise DegradationPolicyError(
                f"GW-006 requires exactly {len(LEVEL_ORDER)} ladder levels"
            )
        self._levels = levels
        self._by_id = {cap.meta.id: cap for cap in levels}

    @classmethod
    def from_registry(
        cls,
        registry: CapabilityRegistry,
        *,
        start_capability: str,
    ) -> "DegradationLadder":
        start = registry.get(start_capability)
        start_spec = start.meta.degradation
        if start_spec is None or start_spec.level != "full":
            raise DegradationPolicyError(
                f"Degradation ladder must start at a MetaLayer FULL capability: {start_capability}"
            )

        chain: list[CapabilityPackage] = []
        current = start
        seen: set[str] = set()
        for expected_level in LEVEL_ORDER:
            if current.meta.id in seen:
                raise DegradationPolicyError("Degradation ladder contains a cycle")
            seen.add(current.meta.id)
            spec = current.meta.degradation
            if spec is None:
                raise DegradationPolicyError(
                    f"Capability {current.meta.id} breaks declared degradation ladder"
                )
            if spec.level != expected_level:
                raise DegradationPolicyError(
                    f"Expected degradation level {expected_level}, got {spec.level} "
                    f"at {current.meta.id}"
                )
            chain.append(current)

            if expected_level == "safe_state":
                if spec.next_capability is not None or spec.when:
                    raise DegradationPolicyError(
                        f"SAFE_STATE {current.meta.id} must be terminal"
                    )
                break

            if spec.next_capability is None:
                raise DegradationPolicyError(
                    f"Capability {current.meta.id} has no declared next degradation capability"
                )
            target = registry.get(spec.next_capability)
            _validate_transparent_degradation(current, target)
            current = target

        if chain[-1].meta.degradation is None or chain[-1].meta.degradation.level != "safe_state":
            raise DegradationPolicyError("Degradation ladder does not terminate in SAFE_STATE")
        return cls(tuple(chain))

    @property
    def levels(self) -> tuple[CapabilityPackage, ...]:
        return self._levels

    @property
    def capability_ids(self) -> tuple[str, ...]:
        return tuple(cap.meta.id for cap in self._levels)

    def get(self, capability_id: str) -> CapabilityPackage:
        try:
            return self._by_id[capability_id]
        except KeyError as exc:
            raise DegradationPolicyError(
                f"Capability {capability_id} is not part of this degradation ladder"
            ) from exc

    def step(
        self,
        current: CapabilityPackage,
        *,
        request: DegradationRequest,
    ) -> DegradationStep:
        declared = self.get(current.meta.id)
        if declared is not current and declared.meta != current.meta:
            raise DegradationPolicyError(
                f"Capability {current.meta.id} does not match validated ladder MetaLayer"
            )
        spec = current.meta.degradation
        if spec is None:
            raise DegradationPolicyError(
                f"Capability {current.meta.id} declares no degradation policy"
            )
        if spec.level == "safe_state":
            raise DegradationFloorReached(
                f"Degradation floor already reached at {current.meta.id}"
            )
        trigger = request.trigger
        if trigger not in spec.when:
            raise DegradationTriggerError(
                f"Trigger {trigger} is not declared for degradation from {current.meta.id}; "
                f"allowed={spec.when}"
            )
        if trigger == "resource_limit":
            if request.resource not in spec.resource_relief:
                raise DegradationTriggerError(
                    f"Resource {request.resource} is not declared as relieved by "
                    f"{current.meta.id}; declared={spec.resource_relief}"
                )
        if spec.next_capability is None:
            raise DegradationPolicyError(
                f"Capability {current.meta.id} has no next degradation target"
            )
        target = self.get(spec.next_capability)
        source_index = LEVEL_ORDER.index(spec.level)
        target_spec = target.meta.degradation
        if target_spec is None or target_spec.level != LEVEL_ORDER[source_index + 1]:
            raise DegradationPolicyError(
                f"MetaLayer attempts to skip/reorder degradation from {current.meta.id}"
            )
        return DegradationStep(
            source=current,
            target=target,
            source_level=spec.level,
            target_level=target_spec.level,
            trigger=trigger,
            resource=request.resource,
        )


def _validate_transparent_degradation(
    source: CapabilityPackage,
    target: CapabilityPackage,
) -> None:
    """Require same external semantic/typed stage contract across ladder levels."""
    if source.meta.kind != target.meta.kind:
        raise DegradationPolicyError(
            f"Degradation {source.meta.id} -> {target.meta.id} changes capability kind"
        )
    if set(source.meta.provides) != set(target.meta.provides):
        raise DegradationPolicyError(
            f"Degradation {source.meta.id} -> {target.meta.id} changes provides contract"
        )
    if set(source.meta.requires) != set(target.meta.requires):
        raise DegradationPolicyError(
            f"Degradation {source.meta.id} -> {target.meta.id} changes requires contract"
        )
    if source.meta.input_ports != target.meta.input_ports:
        raise DegradationPolicyError(
            f"Degradation {source.meta.id} -> {target.meta.id} changes input port contract"
        )
    if source.meta.output_ports != target.meta.output_ports:
        raise DegradationPolicyError(
            f"Degradation {source.meta.id} -> {target.meta.id} changes output port contract"
        )
    if source.meta.context_inputs != target.meta.context_inputs:
        raise DegradationPolicyError(
            f"Degradation {source.meta.id} -> {target.meta.id} changes runtime context contract"
        )
    missing_invariants = sorted(set(source.meta.invariants) - set(target.meta.invariants))
    if missing_invariants:
        raise DegradationPolicyError(
            f"Degradation {source.meta.id} -> {target.meta.id} weakens hard invariants: "
            f"{missing_invariants}"
        )

    spec = source.meta.degradation
    if spec is not None:
        for resource in spec.resource_relief:
            if resource == "cpu":
                if target.meta.resources.cpu_cost >= source.meta.resources.cpu_cost:
                    raise DegradationPolicyError(
                        f"Degradation {source.meta.id} -> {target.meta.id} declares CPU relief "
                        "but does not reduce cpu_cost"
                    )
            elif resource == "storage":
                if target.meta.resources.storage_factor >= source.meta.resources.storage_factor:
                    raise DegradationPolicyError(
                        f"Degradation {source.meta.id} -> {target.meta.id} declares storage relief "
                        "but does not reduce storage_factor"
                    )


@dataclass(frozen=True, slots=True)
class DegradationCycle:
    cycle: int
    level: DegradationLevel
    gestalt: DegradationGestalt
    execution: ExecutionResult
    degradation_event: DegradationEvent | None
    state_migration_event: StateMigrationEvent | None


@dataclass(frozen=True, slots=True)
class DegradationRunResult:
    cycles: tuple[DegradationCycle, ...]

    @property
    def degradation_events(self) -> tuple[DegradationEvent, ...]:
        return tuple(
            cycle.degradation_event
            for cycle in self.cycles
            if cycle.degradation_event is not None
        )

    @property
    def state_migration_events(self) -> tuple[StateMigrationEvent, ...]:
        return tuple(
            cycle.state_migration_event
            for cycle in self.cycles
            if cycle.state_migration_event is not None
        )


DegradationContextFactory = Callable[[int, DegradationGestalt], dict]


class DegradationController:
    """Execute a real GW-006 ladder, one declared step per cycle boundary.

    `requests` describes degradation requests for cycles 2..N. `None` keeps the current tier.
    A trigger never names the target: MetaLayer chooses the only legal next tier.
    If the current Capability is stateful, the already-frozen GW-005 migration
    mechanism is required before the target executes.
    """

    def __init__(
        self,
        *,
        executor: RuntimeExecutor,
        state_migration: StateMigrationManager | None = None,
    ) -> None:
        self._executor = executor
        self._state_migration = state_migration

    def run(
        self,
        *,
        source: CapabilityPackage,
        sink: CapabilityPackage,
        ladder: DegradationLadder,
        requests: Iterable[DegradationRequest | DegradationTrigger | None],
        context_factory: DegradationContextFactory,
    ) -> DegradationRunResult:
        current = ladder.levels[0]
        cycles: list[DegradationCycle] = []

        first_gestalt = DegradationGestalt.compose(
            source=source, transform=current, sink=sink
        )
        first_execution = self._executor.run(first_gestalt, context_factory(1, first_gestalt))
        cycles.append(
            DegradationCycle(
                cycle=1,
                level=first_gestalt.level,
                gestalt=first_gestalt,
                execution=first_execution,
                degradation_event=None,
                state_migration_event=None,
            )
        )

        for cycle_number, raw_request in enumerate(requests, start=2):
            degradation_event: DegradationEvent | None = None
            state_event: StateMigrationEvent | None = None
            if raw_request is not None:
                request = (
                    raw_request
                    if isinstance(raw_request, DegradationRequest)
                    else DegradationRequest(trigger=raw_request)
                )
                step = ladder.step(current, request=request)
                if self._state_migration is not None:
                    state_event = self._state_migration.migrate(
                        cycle=cycle_number,
                        source=current,
                        target=step.target,
                    )
                elif current.is_stateful:
                    raise StateMigrationError(
                        f"Stateful degradation {current.meta.id} -> {step.target.meta.id} "
                        "requires StateMigrationManager"
                    )
                degradation_event = DegradationEvent(
                    cycle=cycle_number,
                    trigger=step.trigger,
                    resource=step.resource,
                    source_capability=current.meta.id,
                    target_capability=step.target.meta.id,
                    source_level=step.source_level,
                    target_level=step.target_level,
                )
                current = step.target

            gestalt = DegradationGestalt.compose(
                source=source, transform=current, sink=sink
            )
            execution = self._executor.run(gestalt, context_factory(cycle_number, gestalt))
            cycles.append(
                DegradationCycle(
                    cycle=cycle_number,
                    level=gestalt.level,
                    gestalt=gestalt,
                    execution=execution,
                    degradation_event=degradation_event,
                    state_migration_event=state_event,
                )
            )

        return DegradationRunResult(cycles=tuple(cycles))
