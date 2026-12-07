from __future__ import annotations

from dataclasses import dataclass

from .capability_package import CapabilityPackage
from .simple_cost_model import CandidateScore, SimpleCostModel
from .simple_resolver import ResolvedCandidates
from .situation_model import SituationModel
from .typed_composition import TypedPipeline


@dataclass(frozen=True, slots=True)
class Gestalt:
    source: CapabilityPackage
    transform: CapabilityPackage
    sink: CapabilityPackage
    score: CandidateScore
    pipeline: TypedPipeline

    @property
    def capability_ids(self) -> tuple[str, str, str]:
        # Kept compatible with GW-001 callers/tests.
        return (self.source.meta.id, self.transform.meta.id, self.sink.meta.id)


class SimpleComposer:
    def __init__(self, cost_model: SimpleCostModel) -> None:
        self.cost_model = cost_model

    def compose(self, resolved: ResolvedCandidates, situation: SituationModel) -> Gestalt:
        scored = [(self.cost_model.score(cap, situation), cap) for cap in resolved.transforms]
        # Deterministic tie-break on capability id.
        score, selected = min(scored, key=lambda pair: (pair[0].total_cost, pair[0].capability_id))

        # GW-002: composition is no longer assumed from source/transform/sink roles.
        # The selected chain must satisfy typed port contracts before it becomes a Gestalt.
        pipeline = resolved.source >> selected >> resolved.sink
        return Gestalt(resolved.source, selected, resolved.sink, score, pipeline)
