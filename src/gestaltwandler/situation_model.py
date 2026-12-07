from __future__ import annotations

from pathlib import Path
import yaml
from pydantic import BaseModel, ConfigDict

from .resource_model import ResourceModel


class SituationModel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resources: ResourceModel

    @classmethod
    def from_yaml(cls, path: str | Path) -> "SituationModel":
        with Path(path).open("r", encoding="utf-8") as handle:
            raw = yaml.safe_load(handle)
        return cls.model_validate(raw)
