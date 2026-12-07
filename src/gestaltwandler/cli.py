from __future__ import annotations

import argparse
from pathlib import Path

from .bootstrap import load_registry
from .fallback_composer import FallbackComposer
from .degradation import DegradationController, DegradationLadder, DegradationRequest
from .goal_model import GoalModel
from .runtime_executor import RuntimeExecutor
from .runtime_situation import RuntimeSituationController, SequenceSituationSource
from .simple_composer import SimpleComposer
from .simple_cost_model import SimpleCostModel
from .simple_resolver import SimpleResolver
from .situation_model import SituationModel
from .state_migration import StateMigrationManager, StateTransformerRegistry
from .typed_composition import FallbackStage


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="GESTALTWANDLER GW-006 – Degradation Ladder")
    parser.add_argument("--goal", required=True)
    parser.add_argument("--situation", required=True)
    parser.add_argument("--registry", required=True)
    parser.add_argument("--input", required=True, dest="input_file")
    parser.add_argument("--output", required=True, dest="output_file")
    parser.add_argument(
        "--fallback-demo",
        action="store_true",
        help="Run the frozen GW-003 A ?? B demonstrator",
    )
    parser.add_argument(
        "--fallback-registry",
        help="Directory containing GW-003 demonstrator capabilities",
    )
    parser.add_argument("--simulate-primary-failure", action="store_true")
    parser.add_argument("--simulate-primary-timeout", action="store_true")
    parser.add_argument(
        "--runtime-morph-demo",
        action="store_true",
        help="Keep the GW-004 controller alive across Situation snapshots and reconfigure when selection changes",
    )
    parser.add_argument(
        "--next-situation",
        action="append",
        default=[],
        help="Additional Situation YAML in temporal order; repeat for multiple runtime changes",
    )
    parser.add_argument(
        "--state-migration-demo",
        action="store_true",
        help="Run GW-005 cycle-boundary morphing with canonical State Migration",
    )
    parser.add_argument(
        "--stateful-registry",
        help="Directory containing the GW-005 stateful demonstrator registry",
    )
    parser.add_argument(
        "--state-transformers",
        help="Directory containing hash-bound GW-005 State Transformer manifests",
    )
    parser.add_argument(
        "--degradation-demo",
        action="store_true",
        help="Run GW-006 FULL -> DEGRADED -> FALLBACK -> MINIMAL -> SAFE_STATE",
    )
    parser.add_argument(
        "--degradation-registry",
        help="Directory containing GW-006 degradation Capability manifests",
    )
    parser.add_argument(
        "--degrade-trigger",
        action="append",
        default=[],
        choices=[
            "exception", "timeout", "quality_below", "hardware_loss",
            "resource_limit", "confidence_below", "environment_change",
            "dependency_failure",
        ],
        help="Request one MetaLayer-authorized degradation step at the next Cycle Boundary; repeat for multiple steps",
    )
    parser.add_argument(
        "--degrade-resource",
        action="append",
        default=[],
        choices=["cpu", "storage"],
        help=(
            "Resource dimension for each resource_limit degradation request, in request order. "
            "Repeat once per resource_limit trigger."
        ),
    )
    return parser


def _display_name(capability_id: str) -> str:
    return {
        "data.source": "DataSource",
        "compress.fast": "CompressFast",
        "compress.strong": "CompressStrong",
        "compress.unstable_strong": "CompressUnstableStrong",
        "compress.fast.stateful": "CompressFastStateful",
        "compress.strong.stateful": "CompressStrongStateful",
        "compress.full": "CompressFull",
        "compress.degraded": "CompressDegraded",
        "compress.fallback_tier": "CompressFallbackTier",
        "compress.minimal": "CompressMinimal",
        "compress.safe_state": "CompressSafeState",
        "store.data": "StoreData",
    }.get(capability_id, capability_id)


def _context(args: argparse.Namespace, output_file: str | None = None) -> dict:
    return {
        "input_file": str(Path(args.input_file)),
        "output_file": str(Path(output_file or args.output_file)),
        "simulate_primary_failure": bool(args.simulate_primary_failure),
        "simulate_primary_timeout": bool(args.simulate_primary_timeout),
    }


def _run_fallback_demo(args: argparse.Namespace, goal: GoalModel, situation: SituationModel) -> int:
    if not args.fallback_registry:
        raise SystemExit("--fallback-demo requires --fallback-registry")

    registry = load_registry(args.registry, args.fallback_registry)
    source = registry.get("data.source")
    primary = registry.get("compress.unstable_strong")
    sink = registry.get("store.data")
    gestalt = FallbackComposer().compose(
        source=source,
        primary=primary,
        sink=sink,
        registry=registry,
    )

    stage = gestalt.stage
    print("GESTALTWANDLER GW-006 (GW-003 compatible fallback mode)\n")
    print("Goal:")
    print(goal.primary_outcome, "\n")
    print("Situation:")
    print(f"CPU {situation.resources.cpu_available.upper()}")
    print(f"Storage {situation.resources.storage_available.upper()}\n")
    print("FALLBACK GESTALT:")
    print(_display_name(source.meta.id))
    print(f">> [{source.meta.output_ports[0].type}]")
    print(
        f"({_display_name(stage.primary.meta.id)} ?? "
        f"{_display_name(stage.fallback.meta.id)})"
    )
    print("Fallback when: " + ", ".join(stage.triggers))
    print(f">> [{stage.output_ports[0].type}]")
    print(_display_name(sink.meta.id))
    print("\nContract preflight: VALID")
    print("Materializing...")
    print("Running...")

    result = RuntimeExecutor().run(gestalt, _context(args))
    print("Done.")
    if result.fallback_events:
        event = result.fallback_events[0]
        print(f"Fallback activated: {event.primary} -> {event.fallback}")
        print(f"Trigger: {event.trigger}")
        print(f"Primary error: {event.primary_error}")
    else:
        print(f"Primary completed: {stage.primary.meta.id}")
    print(f"Output type: {result.output_type}")
    print(f"Output: {result.output['path']} ({result.output['bytes']} bytes)")
    return 0


def _run_first_morph(args: argparse.Namespace, goal: GoalModel, situation: SituationModel) -> int:
    registry = load_registry(args.registry)
    resolved = SimpleResolver().resolve(goal, registry)
    composer = SimpleComposer(SimpleCostModel())
    gestalt = composer.compose(resolved, situation)

    print("GESTALTWANDLER GW-006 (GW-001/GW-002 compatible mode)\n")
    print("Goal:")
    print(goal.primary_outcome, "\n")
    print("Situation:")
    print(f"CPU {situation.resources.cpu_available.upper()}")
    print(f"Storage {situation.resources.storage_available.upper()}\n")
    print("Candidates:")
    for candidate in resolved.transforms:
        print(candidate.meta.id.replace(".", "_"))
    print("\nSelected:")
    print(gestalt.transform.meta.id.replace(".", "_"))
    print("\nReason:")
    print(gestalt.score.reason)
    print("\nTYPED GESTALT:")
    for index, stage in enumerate(gestalt.pipeline.capabilities):
        if isinstance(stage, FallbackStage):
            print(stage.stage_id)
        else:
            print(_display_name(stage.meta.id))
        if index < len(gestalt.pipeline.bindings):
            binding = gestalt.pipeline.bindings[index]
            print(f">> [{binding.type}] {binding.upstream_port} -> {binding.downstream_port}")
    print("\nContract preflight: VALID")
    print("Materializing...")
    print("Running...")

    result = RuntimeExecutor().run(gestalt, _context(args))
    print("Done.")
    print(f"Output type: {result.output_type}")
    print(f"Output: {result.output['path']} ({result.output['bytes']} bytes)")
    return 0


def _cycle_output(base: str, cycle: int) -> str:
    path = Path(base)
    suffix = path.suffix or ".zlib"
    stem = path.stem if path.suffix else path.name
    return str(path.with_name(f"{stem}.cycle{cycle}{suffix}"))


def _run_runtime_morph_demo(args: argparse.Namespace, goal: GoalModel) -> int:
    if not args.next_situation:
        raise SystemExit("--runtime-morph-demo requires at least one --next-situation")
    if args.fallback_demo:
        raise SystemExit("--runtime-morph-demo and --fallback-demo are separate mission demos")

    registry = load_registry(args.registry)
    source = SequenceSituationSource.from_yaml([args.situation, *args.next_situation])
    controller = RuntimeSituationController(
        resolver=SimpleResolver(),
        composer=SimpleComposer(SimpleCostModel()),
        executor=RuntimeExecutor(),
    )

    def context_factory(cycle: int, situation: SituationModel, gestalt) -> dict:
        return _context(args, _cycle_output(args.output_file, cycle))

    result = controller.run(
        goal=goal,
        registry=registry,
        source=source,
        context_factory=context_factory,
    )

    print("GESTALTWANDLER GW-004 – RUNTIME SITUATION CHANGE\n")
    print(f"Goal: {goal.primary_outcome}")
    print(f"Registry capabilities: {len(registry.all())}")
    print("Runtime controller: ACTIVE\n")

    for cycle in result.cycles:
        print(f"CYCLE {cycle.cycle}")
        print(
            "Situation: "
            f"CPU {cycle.situation.resources.cpu_available.upper()} | "
            f"Storage {cycle.situation.resources.storage_available.upper()}"
        )
        if cycle.situation_event is None:
            print("Situation event: INITIAL/UNCHANGED")
        else:
            print(
                "Situation event: SITUATION_CHANGED ["
                + ", ".join(cycle.situation_event.changed_paths)
                + "]"
            )
        print(f"Replanned: {'YES' if cycle.replanned else 'NO'}")
        if cycle.reconfiguration_event is not None:
            event = cycle.reconfiguration_event
            print(
                "RECONFIGURATION: "
                f"{_display_name(event.previous_transform)} -> "
                f"{_display_name(event.new_transform)}"
            )
            print(f"Reason: {event.reason}")
        else:
            print("Reconfiguration: NONE")
        print("GESTALT:")
        for capability_id in cycle.gestalt.capability_ids:
            print(_display_name(capability_id))
            if capability_id != cycle.gestalt.capability_ids[-1]:
                print(">>")
        print(
            f"Executed: {cycle.execution.output['path']} "
            f"({cycle.execution.output['bytes']} bytes)"
        )
        print()

    print(f"Situation events: {len(result.situation_events)}")
    print(f"Gestalt changes: {len(result.reconfiguration_events)}")
    return 0



def _run_state_migration_demo(args: argparse.Namespace, goal: GoalModel) -> int:
    if not args.next_situation:
        raise SystemExit("--state-migration-demo requires at least one --next-situation")
    if not args.stateful_registry or not args.state_transformers:
        raise SystemExit(
            "--state-migration-demo requires --stateful-registry and --state-transformers"
        )
    if args.fallback_demo:
        raise SystemExit("--state-migration-demo and --fallback-demo are separate mission demos")

    registry = load_registry(args.stateful_registry)
    transformer_capabilities = load_registry(args.state_transformers)
    transformers = StateTransformerRegistry.from_capability_registry(transformer_capabilities)
    source = SequenceSituationSource.from_yaml([args.situation, *args.next_situation])
    controller = RuntimeSituationController(
        resolver=SimpleResolver(),
        composer=SimpleComposer(SimpleCostModel()),
        executor=RuntimeExecutor(),
        state_migration=StateMigrationManager(transformers),
    )

    def context_factory(cycle: int, situation: SituationModel, gestalt) -> dict:
        return _context(args, _cycle_output(args.output_file, cycle))

    result = controller.run(
        goal=goal,
        registry=registry,
        source=source,
        context_factory=context_factory,
    )

    print("GESTALTWANDLER GW-005 – STATE MIGRATION\n")
    print(f"Goal: {goal.primary_outcome}")
    print("Reconfiguration boundary: CYCLE BOUNDARY")
    print("State migration: ACTIVE\n")

    for cycle in result.cycles:
        print(f"CYCLE {cycle.cycle}")
        print(
            "Situation: "
            f"CPU {cycle.situation.resources.cpu_available.upper()} | "
            f"Storage {cycle.situation.resources.storage_available.upper()}"
        )
        if cycle.reconfiguration_event is not None:
            event = cycle.reconfiguration_event
            print(
                "RECONFIGURATION: "
                f"{_display_name(event.previous_transform)} -> "
                f"{_display_name(event.new_transform)}"
            )
        else:
            print("Reconfiguration: NONE")

        migration = cycle.state_migration_event
        if migration is not None:
            print(
                "STATE MIGRATION: "
                f"{migration.exported_type} -> {migration.imported_type}"
            )
            print(f"Transformer: {migration.transformer_id or 'DIRECT'}")
            print(f"Exported state: {dict(migration.exported_state.payload)}")
            print(f"Imported state: {dict(migration.imported_state.payload)}")
            print(f"State digest: {migration.state_digest}")
        else:
            print("State migration: NONE")

        print(f"GESTALT TRANSFORM: {_display_name(cycle.gestalt.transform.meta.id)}")
        print(
            f"Executed: {cycle.execution.output['path']} "
            f"({cycle.execution.output['bytes']} bytes)"
        )
        print()

    print(f"Situation events: {len(result.situation_events)}")
    print(f"Gestalt changes: {len(result.reconfiguration_events)}")
    print(f"State migrations: {len(result.state_migration_events)}")
    return 0


def _run_degradation_demo(args: argparse.Namespace, goal: GoalModel) -> int:
    if not args.degradation_registry:
        raise SystemExit("--degradation-demo requires --degradation-registry")
    if not args.degrade_trigger:
        raise SystemExit("--degradation-demo requires at least one --degrade-trigger")
    if args.fallback_demo or args.runtime_morph_demo or args.state_migration_demo:
        raise SystemExit("GW-006 degradation demo is a separate mission mechanism")

    registry = load_registry(args.registry, args.degradation_registry)
    ladder = DegradationLadder.from_registry(
        registry, start_capability="compress.full"
    )
    controller = DegradationController(executor=RuntimeExecutor())

    def context_factory(cycle: int, gestalt) -> dict:
        return _context(args, _cycle_output(args.output_file, cycle))

    resources = iter(args.degrade_resource)
    requests = []
    for trigger in args.degrade_trigger:
        resource = next(resources, None) if trigger == "resource_limit" else None
        requests.append(DegradationRequest(trigger=trigger, resource=resource))
    if next(resources, None) is not None:
        raise SystemExit("Too many --degrade-resource values for the resource_limit requests")

    result = controller.run(
        source=registry.get("data.source"),
        sink=registry.get("store.data"),
        ladder=ladder,
        requests=tuple(requests),
        context_factory=context_factory,
    )

    print("GESTALTWANDLER GW-006 – DEGRADATION LADDER\n")
    print(f"Goal: {goal.primary_outcome}")
    print("Boundary: CYCLE BOUNDARY")
    print("MetaLayer ladder: FULL -> DEGRADED -> FALLBACK -> MINIMAL -> SAFE_STATE")
    print("GW-003 A ?? B: NOT USED\n")

    for cycle in result.cycles:
        print(f"CYCLE {cycle.cycle}")
        print(f"Level: {cycle.level.upper()}")
        event = cycle.degradation_event
        if event is None:
            print("Degradation: NONE")
        else:
            print(
                "DEGRADATION: "
                f"{event.source_level.upper()} -> {event.target_level.upper()}"
            )
            print(f"Trigger: {event.trigger}")
            if event.resource is not None:
                print(f"Resource pressure: {event.resource.upper()}")
            print(
                "Capability: "
                f"{_display_name(event.source_capability)} -> "
                f"{_display_name(event.target_capability)}"
            )
        print(f"GESTALT TRANSFORM: {_display_name(cycle.gestalt.transform.meta.id)}")
        print(f"Fallback events: {len(cycle.execution.fallback_events)}")
        print(
            f"Executed: {cycle.execution.output['path']} "
            f"({cycle.execution.output['bytes']} bytes)"
        )
        print()

    print(f"Degradation events: {len(result.degradation_events)}")
    print(f"Final level: {result.cycles[-1].level.upper()}")
    return 0

def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.simulate_primary_failure and args.simulate_primary_timeout:
        raise SystemExit("Choose at most one primary failure simulation")

    goal = GoalModel.from_yaml(args.goal)
    situation = SituationModel.from_yaml(args.situation)
    if args.degradation_demo:
        return _run_degradation_demo(args, goal)
    if args.state_migration_demo:
        return _run_state_migration_demo(args, goal)
    if args.runtime_morph_demo:
        return _run_runtime_morph_demo(args, goal)
    if args.fallback_demo:
        return _run_fallback_demo(args, goal, situation)
    return _run_first_morph(args, goal, situation)


if __name__ == "__main__":
    raise SystemExit(main())
