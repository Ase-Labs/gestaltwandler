# GW-019 – Chef-Planer Freeze Decision v0.19.2

## Entscheidung

**GW-019 – Windows / GPU Hardware Evidence Scope ist freigegeben und in v0.19.2 eingefroren.**

Parent: **GW-018 Chef-Planer v0.18.1**.

## Real Hardware Gate

The second target-workstation gate completed successfully after the v0.19.1 Win64 Working-Set fix. The returned evidence passes the shipped validator and is bundled under `data/windows_gpu/`.

Frozen identities:

- Hardware Identity SHA-256: `3af60baabe8c3237bef351a29ec5e127dddae9f354372fb3f01ab2ccd08b5a88`
- Measurement Profile SHA-256: `1fd3c8ecbba866c67810bf688fddf1e02ef9cb072642363c077a1446010ec55e`
- Scope SHA-256: `16e06445ce6e2b188cafb7c2c9f67ae2108b99b691a7a504114c12b82de46154`
- Structural Fingerprint: `02c4b47f12a5eb4e0dec986d31a1cdf2b8aad820dbc366ca59aa0316d1a8dba0`
- Evidence Fingerprint: `367d6cac02b5d23c41f7add82e0ab9f39c23ad8b4fcb18dd3475251659c629a6`
- Base GW-016 Decision: `d29a0005d9458578121ab55ca0eb5452a66af72dbf4c195a05db3bf61b536b7a`

## Frozen Workstation Scope

- Windows 11 / `10.0.26200`, AMD64
- CPU: 2× Intel Xeon Gold 6134 @ 3.20 GHz
- 32 logical CPUs
- physical RAM reported by Windows: `274566696960` bytes
- NVIDIA driver `581.42`
- CUDA version reported by nvidia-smi: `13.0`
- GPU0: Quadro RTX 6000, UUID `GPU-f34f4099-c1ea-5b4f-fa99-cef47ea852c1`, PCI `00000000:2D:00.0`, 24576 MiB
- GPU1: Quadro RTX 6000, UUID `GPU-cc58fd10-fb00-fe5f-044c-e51d278a9933`, PCI `00000000:99:00.0`, 24576 MiB

Five distinct full 19-cycle runs are bound to this scope.

## Real Windows Working-Set Evidence

The v0.19.0 defect is closed. Every cycle and transition contains non-null `rss_before_bytes`, `rss_after_bytes` and `sampled_peak_rss_bytes` under `win32_process_working_set_sampled_v1`.

Across the five returned runs, the observed whole-Python-process Working-Set peak is `48574464` bytes (~46.32 MiB). This remains whole-process observational evidence and is **not** converted into Capability `ram_peak_mb` authority.

## GPU Evidence

GPU0 device memory observations: 912–1024 MiB used in the sampled windows; GPU1: 0 MiB. Per-process VRAM attribution is unavailable under the active Windows/WDDM telemetry path and remains `null`, not zero.

This evidence does **not** prove CUDA-kernel execution by Gestaltwandler and does not assign device VRAM to individual Capabilities.

## Authority Boundary

GW-019 remains `hardware_observational_non_authoritative`:

- may not replace `ram_peak_mb`, `cpu_units`, or `energy_j`,
- may not satisfy hard constraints,
- may not claim per-Capability VRAM,
- may not claim GPU kernel execution,
- may not override CapabilityMeta.

## Freeze Test State

`269/269 passed` = 253 frozen GW-018 lineage tests + 15 GW-019 contract/gate tests + 1 real-hardware freeze test.

No further workstation run is required for GW-019.
