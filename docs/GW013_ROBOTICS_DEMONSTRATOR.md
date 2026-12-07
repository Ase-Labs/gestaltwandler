# GW-013 – Robotics Demonstrator v0.13.1

Parent: **GW-012 Chef-Planer v0.12.1**

Status: **FROZEN / CHEF-PLANER APPROVED**

## Mission

GW-013 is the first integrated Gestaltwandler system demonstrator. It does not add a new core architecture. Instead it composes the frozen mechanisms from GW-003 through GW-012 inside one deterministic, closed-world robot simulation.

```text
Terrain preflight
  Capability Gap
      ↓
  Capability Genesis
      ↓
  Qualification Authority
      ↓
  terrain requirement SATISFIED

Robot runtime
  Compact DNA
      ↓
  metadata-only Resolver
      ↓
  Sensor Snapshot
      ↓
  (LiDAR ?? Stereo)
      ↓
  Navigation Gestalt
      ↓
  Motor
```

During the mission:

```text
LiDAR hardware loss
→ local GW-003 fallback only

Battery < 20 %
→ external-situation decision
→ whole navigation Gestalt changes
→ GW-005 state migration at cycle boundary

CPU critical
→ GW-006 resource-scoped degradation
→ FULL → DEGRADED → FALLBACK → MINIMAL → SAFE_STATE

successful cycles
→ scoped GW-010 Experience records
```

## Robot Capability DNA

Ten robot-domain Capabilities are compiled into one `.gwdna` registry:

- `robot.sensor.snapshot`
- `robot.perception.lidar`
- `robot.perception.stereo`
- `robot.navigation.full`
- `robot.navigation.low_power.full`
- `robot.navigation.low_power.degraded`
- `robot.navigation.low_power.fallback`
- `robot.navigation.low_power.minimal`
- `robot.navigation.safe_state`
- `robot.motor.apply`

Serialized footprint of the reference set:

```text
11617 bytes YAML
   ↓
2620 bytes .gwdna

22.55 % of the YAML source size
```

This is a serialized-footprint result only. The GW-012.1 freeze remains unchanged: no reduced resident MetaLayer RAM footprint is claimed.

## Deferred executable loading

Full candidate resolution remains metadata-only.

```text
Registry opened:         0 / 10 implementations loaded
RoboticsResolver:        0 / 10

Cycle 1 NORMAL executes:
  robot.sensor.snapshot
  robot.perception.lidar
  robot.navigation.full
  robot.motor.apply

After cycle 1:           4 / 10 loaded
```

The losing Stereo replacement and all low-power/degradation navigation implementations remain unloaded until actually required.

## Reference mission

### Cycle 1 – Normal

```text
Battery 70 %
LiDAR available
Light normal
Communication available

→ robot.navigation.full
→ LiDAR perception
→ 1.00 m/s
```

### Cycle 2 – LiDAR failure

```text
LiDAR unavailable

robot.perception.lidar
        ?? hardware_loss
robot.perception.stereo

→ local fallback
→ navigation Gestalt remains robot.navigation.full
```

This is deliberately not a whole-system morph.

### Cycle 3 – Low battery

```text
Battery 15 %
        ↓
RoboticsResolver + RoboticsComposer
        ↓
robot.navigation.full
        →
robot.navigation.low_power.full
        ↓
Canonical robot.navigation_state.v1 migration
```

The navigation cycle counter continues from 2 to 3 rather than resetting.

### Cycle 4 – Low light

LiDAR remains unavailable, so Stereo remains active. The closed-world reference perception lowers confidence and the selected low-power navigator reduces speed to `0.32 m/s`.

No claim is made that this synthetic Stereo model represents real computer-vision accuracy.

### Cycle 5 – Communication failure

Communication becomes unavailable. The already-selected local navigation Gestalt remains valid and reports `local_autonomy`; no unnecessary morph is invented.

### Cycles 6–9 – CPU degradation

Each critical-CPU event requests exactly one `resource_limit / cpu` step. The existing GW-006 MetaLayer rules choose the target:

```text
robot.navigation.low_power.full
    ↓ CPU relief
robot.navigation.low_power.degraded
    ↓ CPU relief
robot.navigation.low_power.fallback
    ↓ CPU relief
robot.navigation.low_power.minimal
    ↓ CPU relief
robot.navigation.safe_state
```

State is migrated before each target executes. The final robot-domain SAFE_STATE commands `stop` at `0.00 m/s` while preserving the accumulated navigation state.

`fallback` in this ladder is still an operational degradation level, not the GW-003 `A ?? B` operator.

## Gap → Genesis → Qualification Authority in the same demonstrator

Before the robot mission, the frozen terrain requirement is evaluated against the base Registry:

```text
terrain_classification
→ no_provider
→ capability_missing
→ genesis_eligible = true
```

The existing GW-009 reference Genesis path then materializes and qualifies the exact capability. Assimilation closes the `no_provider` gap, after which the frozen GW-011.1 trust chain authorizes the hard suitability claims inside the exact trusted qualification scope.

Reference result:

```text
Gap:        no_provider
Genesis:    executed
Authority:  SATISFIED
Terrain:    vegetation
Confidence: 0.99
```

The Authority uses the frozen deterministic build-evidence clock and exact trusted qualification tuple from GW-011.1. This is not a new trust model.

## Experience

Every successful robot cycle produces a GW-010 Experience record under:

```text
workload_class:
robotics.reference_mission.v1

environment_class:
closed_world.robot_sim.v1
```

Nine cycles produce nine append-only Experience records. They are evidence only in GW-013; the robot selection policy is not silently trained or generalized from them.

## State continuity proof

The motor receipt exposes the stateful navigation cycle after execution:

```text
Cycle 1 → state cycle 1
Cycle 2 → state cycle 2
Cycle 3 morph → state cycle 3
...
Cycle 9 SAFE_STATE → state cycle 9
```

Distance also survives all morphs. SAFE_STATE stops motion without resetting the accumulated state.

## Scope boundary

GW-013 is a **deterministic closed-world software simulation**. It does not claim:

- control of a physical robot,
- real LiDAR or camera drivers,
- real battery telemetry,
- real motor safety certification,
- physically validated obstacle avoidance,
- real Stereo depth accuracy,
- global Safety Engine semantics,
- mid-stage hot-swap,
- reduced resident RAM for the full Compact MetaLayer,
- autonomous unrestricted code generation.

The demonstrator proves integration of the frozen software mechanisms, not physical-world robotics safety.

## Source ↔ Wheel reproduction

A separately installed GW-013 wheel runs the full 173-test lineage and the robotics CLI without importing source code. It reproduces:

- decision fingerprint `2ce1338c935116a0a97fb3802f4bcac29ae79a3003afe240f15e61832abbb422`,
- Compact-DNA fingerprint `8d2ce938a65c4c7c74d8c1bdebe34a4e89a919e393505d10ee6d5264015d5f08`,
- byte-identical robot `.gwdna` SHA-256 `9232b85a4676e9596949b6a944015a1db145e226fc710d9be2afcf4e7ea459a6`,
- identical navigation/fallback sequence and motor receipts.

Experience-record fingerprints are expected to differ when real runtime durations differ.


## v0.13.1 Chef-Planer freeze corrections

- every real Situation change re-runs the robotics Resolver before recomposition
- `DEGRADED`, `FALLBACK` and `MINIMAL` navigation now behaviorally enforce their declared `obstacle_aware_motion` invariant
- affected Capability code hashes/versions and Compact DNA were regenerated
