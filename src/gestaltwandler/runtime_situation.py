from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Callable, Iterable, Iterator, Protocol

from .capability_registry import CapabilityRegistry
from .goal_model import GoalModel
from .runtime_executor import ExecutionResult, RuntimeExecutor
from .simple_composer import Gestalt, SimpleComposer
from .simple_resolver import ResolvedCandidates, SimpleResolver
from .situation_model import SituationModel
from .state_migration import StateMigrationEvent, StateMigrationManager
from .state_types import StateMigrationError


class SituationSource(Protocol):
    """External provider of immutable Situation snapshots.

    GW-004 intentionally does not prescribe sensors, polling or OS integration.
    Those belong outside the deterministic core. A source only has to yield
    complete, already validated SituationModel snapshots in temporal order.
    """

    def snapshots(self) -> Iterator[SituationModel]: ...


@dataclass(frozen=True, slots=True)
class SequenceSituationSource:
    """Deterministic GW-004 demonstrator source backed by known snapshots."""

    items: tuple[SituationModel, ...]

    @classmethod
    def from_yaml(cls, paths: Iterable[str | Path]) -> "SequenceSituationSource":
        return cls(tuple(SituationModel.from_yaml(path) for path in paths))

    def snapshots(self) -> Iterator[SituationModel]:
        yield from self.items


@dataclass(frozen=True, slots=True)
class SituationEvent:
    """Evidence that the external Situation changed while the controller lived."""

    cycle: int
    event_type: str
    changed_paths: tuple[str, ...]
    previous_hash: str
    current_hash: str


@dataclass(frozen=True, slots=True)
class ReconfigurationEvent:
    """Evidence that a Situation change caused a different concrete Gestalt."""

    cycle: int
    trigger: str
    previous_gestalt: tuple[str, ...]
    new_gestalt: tuple[str, ...]
    previous_transform: str
    new_transform: str
    reason: str


@dataclass(frozen=True, slots=True)
class RuntimeCycle:
    cycle: int
    situation_hash: str
    situation: SituationModel
    gestalt: Gestalt
    execution: ExecutionResult
    situation_event: SituationEvent | None
    reconfiguration_event: ReconfigurationEvent | None
    state_migration_event: StateMigrationEvent | None
    replanned: bool


@dataclass(frozen=True, slots=True)
class RuntimeSituationResult:
    cycles: tuple[RuntimeCycle, ...]

    @property
    def situation_events(self) -> tuple[SituationEvent, ...]:
        return tuple(
            cycle.situation_event
            for cycle in self.cycles
            if cycle.situation_event is not None
        )

    @property
    def reconfiguration_events(self) -> tuple[ReconfigurationEvent, ...]:
        return tuple(
            cycle.reconfiguration_event
            for cycle in self.cycles
            if cycle.reconfiguration_event is not None
        )

    @property
    def state_migration_events(self) -> tuple[StateMigrationEvent, ...]:
        return tuple(
            cycle.state_migration_event
            for cycle in self.cycles
            if cycle.state_migration_event is not None
        )


ContextFactory = Callable[[int, SituationModel, Gestalt], dict]


class RuntimeSituationController:
    """GW-004 controller: Situation change -> deterministic re-evaluation -> morph.

    Scope freeze:
    - Same Goal and Registry remain authoritative for the full run.
    - The external source supplies complete Situation snapshots.
    - Identical snapshots do not trigger re-planning.
    - A changed snapshot is re-evaluated by the existing Resolver/Composer.
    - A ReconfigurationEvent exists only if the selected Gestalt actually changes.
    - Switching happens at a cycle boundary.
    - GW-005 may migrate declared Capability state at that boundary before execution.
    - No mid-stage hot-swap, hysteresis, degradation ladder, safety engine or capability generation here.
    """

    def __init__(
        self,
        *,
        resolver: SimpleResolver,
        composer: SimpleComposer,
        executor: RuntimeExecutor,
        state_migration: StateMigrationManager | None = None,
    ) -> None:
        self._resolver = resolver
        self._composer = composer
        self._executor = executor
        self._state_migration = state_migration

    def run(
        self,
        *,
        goal: GoalModel,
        registry: CapabilityRegistry,
        source: SituationSource,
        context_factory: ContextFactory,
    ) -> RuntimeSituationResult:
        snapshots = source.snapshots()
        try:
            first = next(snapshots)
        except StopIteration as exc:
            raise ValueError("GW-004 runtime requires at least one Situation snapshot") from exc

        resolved = self._resolver.resolve(goal, registry)
        current = self._composer.compose(resolved, first)
        cycles: list[RuntimeCycle] = []

        first_execution = self._executor.run(current, context_factory(1, first, current))
        previous_situation = first
        previous_hash = _situation_hash(first)
        cycles.append(
            RuntimeCycle(
                cycle=1,
                situation_hash=previous_hash,
                situation=first,
                gestalt=current,
                execution=first_execution,
                situation_event=None,
                reconfiguration_event=None,
                state_migration_event=None,
                replanned=True,
            )
        )

        for cycle_number, situation in enumerate(snapshots, start=2):
            current_hash = _situation_hash(situation)
            changed_paths = _changed_paths(previous_situation, situation)
            situation_event: SituationEvent | None = None
            reconfiguration_event: ReconfigurationEvent | None = None
            state_migration_event: StateMigrationEvent | None = None
            replanned = False

            if current_hash != previous_hash:
                # Hash inequality must correspond to a real model delta. Keeping
                # both checks makes the event evidence human-auditable.
                if not changed_paths:
                    raise RuntimeError("Situation hash changed without a model delta")
                situation_event = SituationEvent(
                    cycle=cycle_number,
                    event_type="SITUATION_CHANGED",
                    changed_paths=changed_paths,
                    previous_hash=previous_hash,
                    current_hash=current_hash,
                )
                # Re-resolve on every real Situation change. In GW-004 the
                # resolver is still Goal/Registry-only, so this is behaviorally
                # identical today. It preserves the architecture for later
                # hardware/context-aware resolution, where a Situation change
                # may change the candidate set itself.
                resolved = self._resolver.resolve(goal, registry)
                candidate = self._composer.compose(resolved, situation)
                replanned = True
                if candidate.capability_ids != current.capability_ids:
                    reconfiguration_event = ReconfigurationEvent(
                        cycle=cycle_number,
                        trigger="SITUATION_CHANGED",
                        previous_gestalt=current.capability_ids,
                        new_gestalt=candidate.capability_ids,
                        previous_transform=current.transform.meta.id,
                        new_transform=candidate.transform.meta.id,
                        reason=candidate.score.reason,
                    )
                    # GW-005: migration happens after the old cycle completed and
                    # before the newly selected Capability executes. A declared
                    # stateful source may never be silently abandoned.
                    if self._state_migration is not None:
                        state_migration_event = self._state_migration.migrate(
                            cycle=cycle_number,
                            source=current.transform,
                            target=candidate.transform,
                        )
                    elif current.transform.is_stateful:
                        raise StateMigrationError(
                            f"Stateful morph {current.transform.meta.id} -> "
                            f"{candidate.transform.meta.id} requires StateMigrationManager"
                        )
                # Even when the concrete graph stays identical, the newly
                # evaluated Gestalt carries the score/evidence for *this*
                # Situation rather than stale cost evidence from the prior one.
                current = candidate

            execution = self._executor.run(
                current,
                context_factory(cycle_number, situation, current),
            )
            cycles.append(
                RuntimeCycle(
                    cycle=cycle_number,
                    situation_hash=current_hash,
                    situation=situation,
                    gestalt=current,
                    execution=execution,
                    situation_event=situation_event,
                    reconfiguration_event=reconfiguration_event,
                    state_migration_event=state_migration_event,
                    replanned=replanned,
                )
            )
            previous_situation = situation
            previous_hash = current_hash

        return RuntimeSituationResult(cycles=tuple(cycles))


def _canonical_situation(situation: SituationModel) -> str:
    return json.dumps(
        situation.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def _situation_hash(situation: SituationModel) -> str:
    return hashlib.sha256(_canonical_situation(situation).encode("utf-8")).hexdigest()


def _changed_paths(previous: SituationModel, current: SituationModel) -> tuple[str, ...]:
    before = previous.model_dump(mode="json")
    after = current.model_dump(mode="json")
    return tuple(_diff_mapping(before, after))


def _diff_mapping(before: dict, after: dict, prefix: str = "") -> list[str]:
    changed: list[str] = []
    keys = sorted(set(before) | set(after))
    for key in keys:
        path = f"{prefix}.{key}" if prefix else str(key)
        left = before.get(key, _MISSING)
        right = after.get(key, _MISSING)
        if isinstance(left, dict) and isinstance(right, dict):
            changed.extend(_diff_mapping(left, right, path))
        elif left != right:
            changed.append(path)
    return changed


_MISSING = object()
