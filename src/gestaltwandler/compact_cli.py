from __future__ import annotations

import argparse
import json
from pathlib import Path

from .compact_dna import CompactDNACompiler, compact_artifact_info, load_compact_registry
from .goal_model import GoalModel
from .runtime_executor import RuntimeExecutor
from .simple_composer import SimpleComposer
from .simple_cost_model import SimpleCostModel
from .simple_resolver import SimpleResolver
from .situation_model import SituationModel


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Gestaltwandler GW-012 Compact DNA / Meta Compiler")
    sub = parser.add_subparsers(dest="command", required=True)

    compile_cmd = sub.add_parser("compile", help="Compile YAML Capability Meta into Compact DNA")
    compile_cmd.add_argument("--registry", action="append", required=True, help="Capability YAML directory; repeatable")
    compile_cmd.add_argument("--output", required=True)
    compile_cmd.add_argument("--source-root")
    compile_cmd.add_argument("--report")

    inspect_cmd = sub.add_parser("inspect", help="Validate and inspect a Compact DNA artifact")
    inspect_cmd.add_argument("--artifact", required=True)

    demo_cmd = sub.add_parser("demo", help="Run the frozen First Morph via Compact DNA")
    demo_cmd.add_argument("--artifact", required=True)
    demo_cmd.add_argument("--goal", required=True)
    demo_cmd.add_argument("--situation", required=True)
    demo_cmd.add_argument("--input", required=True)
    demo_cmd.add_argument("--output", required=True)
    demo_cmd.add_argument("--report")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "compile":
        result = CompactDNACompiler().compile(
            args.registry,
            args.output,
            source_root=args.source_root,
        )
        payload = result.to_dict()
        if args.report:
            Path(args.report).write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print("GESTALTWANDLER GW-012 – COMPACT DNA")
        print(f"Capabilities: {result.capability_count}")
        print(f"Source YAML bytes: {result.source_yaml_bytes}")
        print(f"Compiled bytes: {result.compiled_bytes}")
        print(f"Compression ratio: {result.compression_ratio:.4f}")
        print(f"Fingerprint: {result.fingerprint}")
        return 0

    if args.command == "inspect":
        print(json.dumps(compact_artifact_info(args.artifact), indent=2, sort_keys=True))
        return 0

    registry = load_compact_registry(args.artifact)
    before = registry.materialized_count
    goal = GoalModel.from_yaml(args.goal)
    situation = SituationModel.from_yaml(args.situation)
    resolved = SimpleResolver().resolve(goal, registry)  # duck-typed frozen registry contract
    gestalt = SimpleComposer(SimpleCostModel()).compose(resolved, situation)
    after_resolution = registry.materialized_count
    output = Path(args.output)
    result = RuntimeExecutor().run(
        gestalt,
        {"input_file": str(Path(args.input)), "output_file": str(output)},
    )
    report = {
        "schema": "gestaltwandler.compact_dna.demo.v1",
        "compact_fingerprint": registry.fingerprint,
        "source_registry_sha256": registry.source_registry_sha256,
        "materialized_before_resolution": before,
        "materialized_after_resolution": after_resolution,
        "materialized_after_execution": registry.materialized_count,
        "materialized_ids_after_execution": list(registry.materialized_ids),
        "selected": gestalt.transform.meta.id,
        "capability_ids": list(gestalt.capability_ids),
        "output_bytes": result.output["bytes"],
    }
    if args.report:
        Path(args.report).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("GESTALTWANDLER GW-012 – COMPACT RUNTIME")
    print(f"Selected: {report['selected']}")
    print(
        "Materialized: "
        f"after resolution {report['materialized_after_resolution']}/{registry.capability_count}; "
        f"after execution {report['materialized_after_execution']}/{registry.capability_count}"
    )
    print(f"Output bytes: {report['output_bytes']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
