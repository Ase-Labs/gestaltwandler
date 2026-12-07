# GW-008 – Chef-Planer Handoff

Status: **HISTORICAL v0.8.0 HANDOFF – SUPERSEDED BY CHEF-PLANER v0.8.1**

## Delivered

GW-008 implements the Master Project's Capability Gap vertical slice without entering Capability Genesis.

The implementation proves that an outcome-oriented Goal can be deterministically expanded to an abstract capability requirement and compared with the exact frozen Registry state.

## Real proof

```text
Goal: terrain_assessed
      ↓
Requirement: terrain_classification
      ↓
GW-007 Registry
      ↓
no provider
      ↓
CapabilityGapAnalysis
```

The emitted Gap contains:

- `terrain_classification`,
- typed input/output contract,
- `cpu_only=true`,
- `offline=true`,
- `quality_min=0.80`,
- Situation snapshot,
- Registry SHA-256,
- requirement-knowledge SHA-256,
- deterministic fingerprint.

## Architecture protection

1. Goal does not name the missing implementation/capability.
2. Requirement expansion is explicit deterministic planner knowledge.
3. Unknown outcomes are not guessed.
4. Existing providers must satisfy semantic + typed contracts.
5. Hard constraints are not falsely declared satisfied when the frozen CapabilityMeta lacks evidence fields.
6. No Capability Contract extension was silently introduced.
7. No code is generated.
8. Registry is not mutated.
9. No agent is executed or assigned automatically.

## Evidence

```text
80/80 frozen GW-007 tests unchanged and green
11/11 GW-008 tests green
91/91 total at v0.8.0 candidate; superseded by 95/95 at v0.8.1 freeze
```

Real `gestaltwandler-gap` execution generated:

`data/gaps/terrain_assessed_gap.json`

## Chef-Planer attention point

GW-008 deliberately exposes an existing implementation boundary: the current frozen CapabilityMeta does not yet carry the complete Hardware / Network / Quality eligibility metadata needed to prove constraints such as `cpu_only`, `offline`, and `quality_min` for an otherwise matching provider.

GW-008 therefore reports `constraints_unverified` rather than silently changing the Capability Contract. The Chef-Planer can decide in a later mission when those already-planned MetaLayer dimensions are frozen into executable validation.

## Decision requested

Decide whether this Capability Gap contract becomes the frozen GW-008 basis for **GW-009 – Capability Genesis**.
