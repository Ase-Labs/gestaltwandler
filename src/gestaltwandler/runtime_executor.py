from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter_ns
from typing import Protocol

from .capability_package import CapabilityPackage
from .runtime_types import (
    RuntimeContractError,
    TypedValue,
    validate_context_value,
    validate_runtime_value,
)
from .typed_composition import FallbackStage, PipelineStage, TypedPipeline


class ExecutableGestalt(Protocol):
    pipeline: TypedPipeline


class FallbackSignal(RuntimeError):
    """Capability-local signal for a declared Master-Project fallback trigger.

    This does not monitor the environment; it only lets an executing Capability
    report a trigger it has itself detected. Runtime Situation Change remains GW-004.
    """

    def __init__(self, trigger: str, message: str) -> None:
        super().__init__(message)
        self.trigger = trigger


class FallbackExhaustedError(RuntimeError):
    """Primary failed with an eligible trigger and the replacement failed too."""


@dataclass(frozen=True, slots=True)
class FallbackEvent:
    primary: str
    fallback: str
    trigger: str
    primary_error: str


@dataclass(frozen=True, slots=True)
class StageExecutionObservation:
    """Non-authoritative runtime measurement emitted for GW-010 experience."""

    stage_index: int
    stage_id: str
    executed_capability_id: str
    duration_ns: int
    input_bytes: int | None
    output_bytes: int | None


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    gestalt: tuple[str, ...]
    output: object
    output_type: str | None = None
    fallback_events: tuple[FallbackEvent, ...] = ()
    stage_observations: tuple[StageExecutionObservation, ...] = ()


class RuntimeExecutor:
    """Materialize a typed pipeline with GW-003 stage-local fallback."""

    def run(self, gestalt: ExecutableGestalt, context: dict) -> ExecutionResult:
        pipeline = gestalt.pipeline
        self._preflight_context(pipeline, context)

        typed_payload: TypedValue | None = None
        fallback_events: list[FallbackEvent] = []
        stage_observations: list[StageExecutionObservation] = []

        for index, stage in enumerate(pipeline.capabilities):
            input_binding = pipeline.input_binding_for(index)
            if input_binding is None:
                raw_input: object = None
            else:
                if typed_payload is None:
                    raise RuntimeContractError(
                        f"Missing payload for {_stage_label(stage)}.{input_binding.downstream_port}"
                    )
                if typed_payload.type != input_binding.type:
                    raise RuntimeContractError(
                        f"Runtime type mismatch before {_stage_label(stage)}: "
                        f"expected={input_binding.type} actual={typed_payload.type}"
                    )
                input_port = pipeline.input_port_for(index)
                if input_port is None:
                    raise RuntimeContractError(
                        f"Missing input port contract for {_stage_label(stage)}"
                    )
                validate_runtime_value(typed_payload.value, input_port, _stage_label(stage))
                raw_input = typed_payload.value

            output_port = pipeline.output_port_for(index)
            started_ns = perf_counter_ns()
            if isinstance(stage, FallbackStage):
                result, event = self._run_fallback_stage(stage, raw_input, context, output_port)
                executed_capability_id = (
                    stage.primary.meta.id if event is None else stage.fallback.meta.id
                )
                if event is not None:
                    fallback_events.append(event)
            else:
                result = stage.execute(raw_input, context)
                executed_capability_id = stage.meta.id
                if output_port is not None:
                    validate_runtime_value(result, output_port, stage.meta.id)
            duration_ns = max(0, perf_counter_ns() - started_ns)
            stage_observations.append(
                StageExecutionObservation(
                    stage_index=index,
                    stage_id=_stage_label(stage),
                    executed_capability_id=executed_capability_id,
                    duration_ns=duration_ns,
                    input_bytes=_byte_size(raw_input),
                    output_bytes=_byte_size(result),
                )
            )

            if output_port is None:
                typed_payload = None
            else:
                typed_payload = TypedValue(
                    type=output_port.type,
                    value=result,
                    runtime=output_port.runtime,
                )

        return ExecutionResult(
            gestalt=pipeline.capability_ids,
            output=None if typed_payload is None else typed_payload.value,
            output_type=None if typed_payload is None else typed_payload.type,
            fallback_events=tuple(fallback_events),
            stage_observations=tuple(stage_observations),
        )

    def _preflight_context(self, pipeline: TypedPipeline, context: dict) -> None:
        # Replacement context is checked before execution as well: a fallback
        # must be executable when needed, not discovered unusable after failure.
        for stage in pipeline.capabilities:
            for capability in _stage_capabilities(stage):
                for spec in capability.meta.context_inputs:
                    if spec.name not in context:
                        if spec.required:
                            raise RuntimeContractError(
                                f"Missing required context input {spec.name} for {capability.meta.id}"
                            )
                        continue
                    validate_context_value(context[spec.name], spec, capability.meta.id)

    def _run_fallback_stage(
        self,
        stage: FallbackStage,
        raw_input: object,
        context: dict,
        output_port,
    ) -> tuple[object, FallbackEvent | None]:
        try:
            result = stage.primary.execute(raw_input, context)
            if output_port is not None:
                validate_runtime_value(result, output_port, stage.primary.meta.id)
            return result, None
        except Exception as primary_error:  # classification is explicit below
            trigger = _classify_trigger(primary_error)
            if trigger not in stage.triggers:
                raise

            try:
                result = stage.fallback.execute(raw_input, context)
                if output_port is not None:
                    validate_runtime_value(result, output_port, stage.fallback.meta.id)
            except Exception as fallback_error:
                raise FallbackExhaustedError(
                    f"Fallback exhausted for {stage.stage_id}: "
                    f"primary trigger={trigger}; fallback failed with "
                    f"{type(fallback_error).__name__}: {fallback_error}"
                ) from fallback_error

            return result, FallbackEvent(
                primary=stage.primary.meta.id,
                fallback=stage.fallback.meta.id,
                trigger=trigger,
                primary_error=f"{type(primary_error).__name__}: {primary_error}",
            )


def _classify_trigger(error: Exception) -> str:
    if isinstance(error, FallbackSignal):
        return error.trigger
    if isinstance(error, TimeoutError):
        return "timeout"
    if isinstance(error, RuntimeContractError):
        return "dependency_failure"
    return "exception"


def _stage_capabilities(stage: PipelineStage) -> tuple[CapabilityPackage, ...]:
    if isinstance(stage, FallbackStage):
        return (stage.primary, stage.fallback)
    return (stage,)


def _stage_label(stage: PipelineStage) -> str:
    if isinstance(stage, FallbackStage):
        return stage.stage_id
    return stage.meta.id


def _byte_size(value: object) -> int | None:
    if isinstance(value, (bytes, bytearray, memoryview)):
        return len(value)
    return None
