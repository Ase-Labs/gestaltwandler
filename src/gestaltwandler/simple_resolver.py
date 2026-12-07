from __future__ import annotations

from dataclasses import dataclass

from .capability_package import CapabilityPackage
from .capability_registry import CapabilityRegistry
from .goal_model import GoalModel


@dataclass(frozen=True, slots=True)
class ResolvedCandidates:
    source: CapabilityPackage
    transforms: tuple[CapabilityPackage, ...]
    sink: CapabilityPackage


class SimpleResolver:
    """GW-001 resolver: maps data_stored to source -> compressor -> store."""

    def resolve(self, goal: GoalModel, registry: CapabilityRegistry) -> ResolvedCandidates:
        if goal.primary_outcome != "data_stored":
            raise ValueError(f"Unsupported GW-001 outcome: {goal.primary_outcome}")

        sources = registry.providers_for("raw_data")
        transforms = registry.providers_for("compressed_data")
        sinks = registry.providers_for("data_stored")

        if len(sources) != 1 or not transforms or len(sinks) != 1:
            raise RuntimeError("GW-001 registry does not satisfy the required capability chain")

        return ResolvedCandidates(
            source=sources[0],
            transforms=tuple(transforms),
            sink=sinks[0],
        )
