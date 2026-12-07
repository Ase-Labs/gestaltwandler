# GW-009 – Capability Genesis

Status: **IMPLEMENTATION CANDIDATE v0.9.0 – READY FOR CHEF-PLANER REVIEW / NOT SELF-FROZEN**

## Mission

GW-009 consumes only an exact GW-008 Gap that passes the frozen gate:

```text
reason = no_provider
resolution_class = capability_missing
genesis_eligible = true
```

It turns that proof into a deterministic Genesis Specification, a bounded development Work Order, an implementation candidate, isolated qualification evidence, assimilation and a Registry update.

```text
CapabilityGapAnalysis
        ↓
verify fingerprint + Goal + Situation + Registry + Requirement Knowledge
        ↓
Genesis eligibility gate
        ↓
Genesis Specification
        ↓
Genesis Work Order
        ↓
Implementation Backend
        ↓
Candidate source + MetaLayer
        ↓
process-isolated qualification
        ↓
Assimilation gate
        ↓
Registry update
```

## Reuse-before-Generate race gate

The Registry hash from GW-008 is checked again immediately before Genesis and again before assimilation. If the Registry changes, the old Gap becomes stale. If a provider appears, the candidate is not admitted as a duplicate.

## Exact specification binding

The Genesis Specification carries:

- source Gap fingerprint,
- full Goal SHA-256,
- source Registry SHA-256,
- Requirement Catalog SHA-256,
- exact requirement id,
- exact semantic `provides` / `requires`,
- exact typed input/output ports,
- exact hard constraints.

The candidate capability id is deterministic from the missing requirement and source Gap fingerprint.

## Real demonstrator

The frozen GW-008 Gap requires:

```text
terrain_classification
input  : data.image.rgb.v1 / bytes
output : data.terrain.classification.v1 / mapping
cpu_only = true
offline = true
quality_min = 0.80
```

The GW-009 reference backend materializes a real CPU-only/offline terrain classifier for binary RGB PPM/P6 images. The demonstrator labels `vegetation`, `water`, `sand`, `rock` and `mixed` from RGB statistics.

This reference backend is deliberately narrow. It proves the Genesis protocol; it is not claimed to be a universal code-generation engine. A future KI-company backend must implement the same specification/qualification interface and cannot bypass the gates.

## Isolation and qualification

Before assimilation the candidate is checked for:

- semantic contract equality,
- exact typed port equality,
- code↔Meta hash binding,
- forbidden network/GPU import surface,
- process-isolated execution using `python -I`,
- output-shape validity,
- measured quality against a deterministic 10-sample RGB qualification set.

Real result:

```text
10 / 10 correct
measured_quality = 1.0
required_quality = 0.8
offline probe = PASS
cpu-only probe = PASS
process isolation = PASS
```

The quality result is evidence for this synthetic qualification suite. It is not a claim of 100% real-world terrain-classification accuracy.

## Assimilation

A candidate cannot enter the Registry without qualification evidence. Assimilation records:

- Gap fingerprint,
- Specification fingerprint,
- Qualification fingerprint,
- capability id/version,
- code SHA-256,
- full MetaLayer SHA-256,
- Registry before SHA-256,
- Registry after SHA-256,
- post-assimilation GW-008 analysis.

The generated manifest is persisted under `config/genesis_capabilities/` and the source under `src/gestaltwandler/genesis_generated/`.

## Important honesty boundary

GW-008 v0.8.1 intentionally froze `CapabilityMeta` without a complete Hardware / Network / Quality eligibility contract. GW-009 does **not** silently change that architecture.

Therefore the post-assimilation result for the original hard-constrained Goal is:

```text
before Genesis:
no_provider

post Genesis:
constraints_unverified
```

This means the original missing-code Gap is closed, but the frozen runtime MetaLayer still cannot consume the new qualification evidence as authoritative capability eligibility.

A future change that promotes qualification evidence into the capability MetaLayer / resolver is a **Chef-Planer architecture decision**, not a hidden GW-009 implementation detail.

## Mission boundary

GW-009 does not add:

- a general LLM/code-generation service,
- automatic acceptance of arbitrary external code,
- hidden CapabilityMeta quality/hardware fields,
- Experience learning,
- self-modifying Runtime behavior,
- automatic planner trust in qualification evidence,
- multi-hop Genesis,
- recursive Genesis.

