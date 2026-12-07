from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict

AvailabilityLevel = Literal["low", "medium", "high", "critical"]


class ResourceModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cpu_available: AvailabilityLevel
    storage_available: AvailabilityLevel

    @staticmethod
    def availability_pressure(level: AvailabilityLevel) -> float:
        """Convert declared availability to scarcity pressure.

        GW-001 uses the master-file vocabulary literally: HIGH means plentiful,
        LOW means scarce, and CRITICAL means an acute shortage.
        """
        return {
            "high": 1.0,
            "medium": 4.0,
            "low": 8.0,
            "critical": 12.0,
        }[level]
