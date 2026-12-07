from __future__ import annotations

from dataclasses import dataclass

from .capability_package import CapabilityPackage
from .capability_registry import CapabilityRegistry
from .typed_composition import FallbackStage, TypedPipeline


@dataclass(frozen=True, slots=True)
class FallbackGestalt:
    source: CapabilityPackage
    stage: FallbackStage
    sink: CapabilityPackage
    pipeline: TypedPipeline

    @property
    def capability_ids(self) -> tuple[str, ...]:
        return self.pipeline.capability_ids


class FallbackComposer:
    """Build the first real ``A ?? B`` morph from declared MetaLayer policy."""

    def compose(
        self,
        *,
        source: CapabilityPackage,
        primary: CapabilityPackage,
        sink: CapabilityPackage,
        registry: CapabilityRegistry,
    ) -> FallbackGestalt:
        spec = primary.meta.fallback
        if spec is None:
            raise RuntimeError(f"Capability {primary.meta.id} declares no fallback policy")
        replacement = registry.get(spec.capability)
        stage = primary.fallback_to(replacement, when=spec.when)
        pipeline = source >> stage >> sink
        return FallbackGestalt(source=source, stage=stage, sink=sink, pipeline=pipeline)
