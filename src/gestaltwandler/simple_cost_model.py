from __future__ import annotations

from dataclasses import dataclass

from .capability_package import CapabilityPackage
from .resource_model import ResourceModel
from .situation_model import SituationModel


@dataclass(frozen=True, slots=True)
class CandidateScore:
    capability_id: str
    total_cost: float
    cpu_component: float
    storage_component: float
    reason: str
    # GW-010 additive decision evidence; frozen GW-001 callers remain valid.
    profile_source: str = "declared"
    effective_storage_factor: float | None = None
    calibration_fingerprint: str | None = None


class SimpleCostModel:
    """Minimal deterministic cost model for the First Morph proof."""

    def score(self, capability: CapabilityPackage, situation: SituationModel) -> CandidateScore:
        resources = situation.resources
        cpu_pressure = ResourceModel.availability_pressure(resources.cpu_available)
        storage_pressure = ResourceModel.availability_pressure(resources.storage_available)

        cpu_component = capability.meta.resources.cpu_cost * cpu_pressure
        storage_component = capability.meta.resources.storage_factor * storage_pressure
        total = cpu_component + storage_component

        dominant = "CPU" if cpu_pressure > storage_pressure else "Storage"
        reason = f"{dominant} pressure is dominant."
        return CandidateScore(
            capability_id=capability.meta.id,
            total_cost=round(total, 6),
            cpu_component=round(cpu_component, 6),
            storage_component=round(storage_component, 6),
            reason=reason,
            profile_source="declared",
            effective_storage_factor=capability.meta.resources.storage_factor,
            calibration_fingerprint=None,
        )
