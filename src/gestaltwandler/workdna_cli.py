from __future__ import annotations

import argparse
from pathlib import Path

from .bootstrap import load_registry
from .workdna import AgentHandoffBuilder, WorkDNAContextCatalog


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="GESTALTWANDLER GW-007 – WorkDNA Agent Handoff"
    )
    parser.add_argument("--registry", required=True, help="Capability manifest directory")
    parser.add_argument("--capability", required=True, help="Capability id to hand off")
    parser.add_argument("--context-catalog", required=True, help="GW-007 semantic context catalog")
    parser.add_argument("--project-root", default=".", help="Project root used to resolve context files")
    parser.add_argument("--output", required=True, help="Agent handoff JSON output path")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    registry = load_registry(args.registry)
    capability = registry.get(args.capability)
    catalog = WorkDNAContextCatalog.from_yaml(
        args.context_catalog,
        project_root=args.project_root,
    )
    packet = AgentHandoffBuilder().build(capability, catalog=catalog)
    target = AgentHandoffBuilder().write_json(packet, Path(args.output))

    print("GESTALTWANDLER GW-007 – WORKDNA AGENT HANDOFF\n")
    print(f"Capability: {packet.identity.capability_id} @ {packet.identity.capability_version}")
    print(f"Owner: {packet.development.owner}")
    print(f"Next role: {packet.assignment.next_role}")
    print(f"Task: {packet.assignment.task}")
    print("Invariants:")
    for invariant in packet.development.invariants:
        print(f"  - {invariant}")
    print("Required context:")
    for item in packet.loaded_context:
        print(f"  - {item.key} -> {item.path} [{item.sha256[:12]}]")
    print("Irrelevant context (not loaded):")
    for key in packet.irrelevant_context:
        print(f"  - {key}")
    print(f"Fingerprint: {packet.fingerprint}")
    print(f"Written: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
