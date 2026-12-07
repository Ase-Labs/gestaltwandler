# CHEF-PLANER DECISION – GW-013 Robotics Demonstrator v0.13.1

## Decision

**APPROVED AND FROZEN.**

Binding parent: `GW-012 Chef-Planer v0.12.1`.

Binding child: `GW-013 Chef-Planer v0.13.1`.

## What GW-013 proves

GW-013 is the first closed-world integrated software demonstrator in which previously frozen mechanisms cooperate in one mission:

- GW-003 typed local fallback (`LiDAR ?? Stereo`)
- GW-004 situation-change re-resolution/recomposition at cycle boundaries
- GW-005 canonical state migration across navigation Gestalts
- GW-006 MetaLayer-authoritative degradation to robot-domain SAFE_STATE
- GW-008 Capability Gap
- GW-009 Capability Genesis + assimilation
- GW-010 scoped Experience recording
- GW-011 Qualification Authority
- GW-012 Compact DNA + deferred executable loading

## Freeze corrections from v0.13.0

### 1. GW-004 re-resolution restored

The candidate called `RoboticsResolver.resolve()` only once before the nine-cycle mission. Later situation changes selected navigation from the original candidate set. That was behaviorally sufficient for the current topology-only resolver but violated the GW-004 architectural freeze.

v0.13.1 re-runs the resolver on every actual `RoboticsSituation` fingerprint change before recomposition. In the reference mission all nine snapshots are distinct, so the initial plan plus eight changes yield nine resolver evaluations. This preserves future hardware-/situation-aware candidate filtering without changing the current result.

### 2. Hard invariant made behavioral

`robot.navigation.low_power.degraded`, `robot.navigation.low_power.fallback`, and `robot.navigation.low_power.minimal` declared `obstacle_aware_motion` but did not inspect `obstacle_distance_m`. v0.13.1 corrects the implementations and binds new code hashes/Capability versions. A regression test executes all three affected Capabilities with a close obstacle and proves reduced motion.

## Real reference result

```text
1 NORMAL               robot.navigation.full               1.00 m/s LiDAR
2 LIDAR FAILURE        robot.navigation.full               1.00 m/s Stereo / hardware_loss fallback
3 LOW BATTERY          robot.navigation.low_power.full     0.55 m/s / morph + state migration
4 LOW LIGHT            robot.navigation.low_power.full     0.32 m/s
5 COMMUNICATION LOSS   robot.navigation.low_power.full     0.32 m/s / local autonomy
6 CPU CRITICAL         ...degraded                         0.38 m/s
7 CPU CRITICAL         ...fallback                         0.26 m/s
8 CPU CRITICAL         ...minimal                          0.12 m/s
9 CPU CRITICAL         robot.navigation.safe_state        0.00 m/s / STOP
```

Navigation state is continuous `1 → ... → 9`; accumulated distance ends at `3.95`.

## Boundaries

- This remains a deterministic closed-world software simulation.
- `SAFE_STATE` is robot-domain-local, not a certified global safety architecture.
- Sensor accuracy and motor physics are simulated.
- The reproducibility path uses GW-011 `FixedAuthorityClock`; production authority must use the trusted production clock path.
- Battery `<20%` remains an explicitly demonstrator-local policy, not a new global ResourceModel rule.
- Robotics Experience is recorded but does not train/change robot decisions in GW-013.

## Verification

`173/173` source tests must pass. The separately installed wheel must also pass `173/173` and reproduce the deterministic decision fingerprint and byte-identical robotics `.gwdna`.

## Frozen deterministic identities

```text
Decision fingerprint:
2ce1338c935116a0a97fb3802f4bcac29ae79a3003afe240f15e61832abbb422

Compact DNA fingerprint:
8d2ce938a65c4c7c74d8c1bdebe34a4e89a919e393505d10ee6d5264015d5f08

Robot .gwdna SHA-256:
9232b85a4676e9596949b6a944015a1db145e226fc710d9be2afcf4e7ea459a6
```
