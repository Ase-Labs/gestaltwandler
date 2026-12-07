# GW-007 – WorkDNA Agent Handoff

## Mission

Prove that development knowledge already bound to a Capability can drive a deterministic, minimal, auditable handoff to the next AI/software-development role.

## Contract

The existing WorkDNA v0 fields stay where they are. GW-007 adds two development-only structures:

```text
handoff
├── next_role
└── task

context
├── required[]
└── irrelevant[]
```

No duplicate WorkDNA root is introduced.

## Authority

The Capability MetaLayer is the only source for:

- next role,
- task,
- invariants,
- required context,
- irrelevant context.

The handoff builder has no override parameters for these fields.

## Context loading

Semantic keys are resolved through a separate project-local context catalog. This catalog is a development facility and is never passed into the runtime Resolver or Composer.

Each loaded resource is bound by path + SHA-256 + exact UTF-8 content in the packet.

## Determinism

The packet intentionally omits wall-clock time. Its fingerprint is SHA-256 over canonical JSON excluding the fingerprint field itself.

Therefore the same Capability MetaLayer and same context bytes produce the same handoff fingerprint.

## Demonstrator

`compress.full` hands off to `optimization_developer` with four required context resources and two irrelevant keys. The real JSON packet is generated under `data/handoff/`.

## Out of scope

Agent execution, autonomous code editing, history, change reasons, architecture-decision graph, Gap detection and Genesis remain future missions.
