from __future__ import annotations

from pathlib import Path
import yaml

from .meta_schema import CapabilityMeta


class MetaParser:
    @staticmethod
    def parse_file(path: str | Path) -> CapabilityMeta:
        with Path(path).open("r", encoding="utf-8") as handle:
            raw = yaml.safe_load(handle)
        return CapabilityMeta.model_validate(raw["capability"])
