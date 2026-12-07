from __future__ import annotations

from pathlib import Path
import yaml
from pydantic import BaseModel, ConfigDict, Field


class Outcome(BaseModel):
    model_config = ConfigDict(extra="allow")
    type: str


class GoalModel(BaseModel):
    model_config = ConfigDict(extra="allow")
    outcomes: list[Outcome]
    constraints: dict = Field(default_factory=dict)
    preferences: dict = Field(default_factory=dict)

    @classmethod
    def from_yaml(cls, path: str | Path) -> "GoalModel":
        with Path(path).open("r", encoding="utf-8") as handle:
            raw = yaml.safe_load(handle)
        return cls.model_validate(raw["goal"])

    @property
    def primary_outcome(self) -> str:
        return self.outcomes[0].type
