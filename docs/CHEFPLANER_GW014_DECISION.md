# CHEF-PLANER DECISION – GW-014 Edge Demonstrator v0.14.1

Status: **FROZEN / APPROVED**

Parent: **GW-013 Chef-Planer v0.13.1**

## Decision

GW-014 is accepted as the second integrated system demonstrator. The same validated Goal, input payload and Compact Capability DNA produce different valid software Gestalts for substantially different target Edge deployment envelopes.

Reference result:

```text
HIGH → edge.analysis.rich_gpu
LOW  → edge.analysis.minimal_cpu
```

## Freeze patches applied to candidate v0.14.0

### A. Whole-Gestalt budget authority

Candidate v0.14.0 checked deployment budgets only on the analysis stage. That could admit a transform which fits individually while `source >> transform >> sink` exceeds the target envelope.

v0.14.1 freezes explicit sequential aggregation semantics and requires Meta-bound budget entries for source, every analysis candidate and sink.

### B. No hard-quality authority from Edge sidecar

Candidate v0.14.0 used `expected_quality` from the domain budget sidecar to satisfy `goal.constraints.quality.minimum`. That would create an unauthorized hard-constraint path around GW-011 Qualification Authority.

v0.14.1 renames this information to `expected_quality_estimate` and restricts it to deterministic ranking of already deployment-feasible candidates. The hard Goal quality minimum is enforced only as a runtime postcondition for this reference mission. No resolver-authoritative Qualification Grant is created.

### C. Goal offline authority

Candidate v0.14.0 enforced offline selection only from the deployment profile. v0.14.1 computes the stricter union of Goal and profile policy. A permissive target profile cannot weaken a hard Goal constraint.

### D. Domain Goal mapping is explicit

The Edge resolver accepts exactly the `edge_analysis_completed` outcome and refuses unrelated Goals. It does not silently map arbitrary outcomes to `edge_analysis`.

## Frozen boundaries preserved

GW-014 does not change:

- generic `CapabilityMeta`
- typed composition contracts
- Compact DNA format
- GW-003 fallback semantics
- GW-004 re-resolve semantics
- GW-005 Canonical State migration
- GW-006 degradation rules
- GW-010 Experience authority limits
- GW-011 Qualification Authority semantics
- Genesis behavior

The Edge sidecar remains a domain deployment-planning artifact bound to exact Capability Meta hashes.

## Real evidence

```text
HIGH G*:
edge.payload.source
>> edge.analysis.rich_gpu
>> edge.result.sink

complete envelope:
RAM peak 4096 MB
resident storage 920 MB
CPU 6.0
energy 18.4 J
runtime reference quality 0.97
```

```text
LOW G*:
edge.payload.source
>> edge.analysis.minimal_cpu
>> edge.result.sink

complete envelope:
RAM peak 384 MB
resident storage 80 MB
CPU 1.0
energy 2.9 J
runtime reference quality 0.82
```

Both receipts preserve the same 133000-byte payload SHA-256.

## Test state

```text
173 frozen GW-013 lineage tests
 14 original GW-014 tests
  5 Chef-Planer freeze tests
─────────────────────────────
192 passed
```

The separately installed v0.14.1 wheel must reproduce the same suite, decision, selected Gestalts and Compact-DNA bytes before artifact freeze.

## Non-claims

- no OS-level RAM enforcement
- no physical joule telemetry
- no real GPU-kernel execution proof
- no hardware attestation
- no real-world quality/accuracy qualification from the Edge ranking estimates

GW-014 remains a deterministic Edge deployment-planning and software-execution demonstrator.

## Next roadmap mission

**GW-015 – Mission Scenario / Mission Adaptive Runtime** is recommended: combine changing situation and changing deployment/resource envelopes during one longer mission rather than only comparing two static target profiles.

## Frozen deterministic identities

```text
Decision fingerprint:
4d9fa1a9d04490009d68b7aeb3ea28e7ad73b91e12eac3a11425bdbe64eeb54b

Compact DNA fingerprint:
501d1e696c5ffbd0cf6a4b8e106d4944b30b7f4a265b7a56586c1ec927c01a53

Source Registry SHA-256:
91f8ba0bd56e00fc080974e634692a3211cf4fd5c68649ce8f578e1c6d433c88

Budget Catalog fingerprint:
0f772fe6cd0a207ac0ae8e092b3f37a90e5cb73cf98f6bd5460601d3aef58e69

.gwdna SHA-256:
e63bec6e70c6ec553f113f1da1ec0f02e8429e971867967b06a3d223912209ab

Wheel SHA-256:
049d71d68a910be1c385f0d3059c83d40ff7d98fab6ce349caa2909416d14114

real_edge_runtime.json SHA-256:
2f5fea089436424219d8c9f457e0687717f4442e24bdf7611d1eb0e99d681f2b

wheel_reproduction.json SHA-256:
20e184a6e3f4a81455634f38906e4abcc52b569cd3d50ebaf6966c08ba250f00
```
