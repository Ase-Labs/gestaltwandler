# GW-007 – Chef-Planer Handoff

Status: **READY FOR CHEF-PLANER REVIEW – NOT SELF-FROZEN**

## Delivered

GW-007 implements the WorkDNA / Agent Handoff vertical slice requested by the Master Project.

The submitted design deliberately keeps the frozen WorkDNA v0 fields and extends them rather than replacing them:

- existing: purpose, owner, status, architecture_reference, current_work, invariants
- new: handoff.next_role, handoff.task
- new: context.required, context.irrelevant

## Architecture protection

Runtime Meta and Development Meta remain semantically separate. No runtime component consumes WorkDNA handoff/context fields.

The handoff builder cannot invent a role, task, invariant, or context list. A Capability without a MetaLayer handoff policy cannot receive a hidden Python-side handoff.

## Evidence

- 66/66 frozen GW-006 tests unchanged and green.
- 11/11 new GW-007 tests green.
- 77/77 total.
- real `compress.full` handoff JSON emitted.
- exact required context loaded; irrelevant context omitted.
- missing context blocked.
- project-root escape blocked.
- packet determinism verified.
- context changes alter the packet fingerprint.

## Decision requested

Chef-Planer review should decide whether this GW-007 vertical slice becomes the frozen WorkDNA handoff contract before proceeding to GW-008 – Capability Gap.
