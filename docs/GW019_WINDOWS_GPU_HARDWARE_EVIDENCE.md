# GW-019 – Windows / GPU Hardware Evidence Scope v0.19.2

Parent: **GW-018 Chef-Planer v0.18.1**.

## Mission

GW-019 creates a new measurement scope for a real Windows/NVIDIA workstation. It does **not** reinterpret the Linux evidence from GW-017/GW-018. The Windows/GPU scope has its own hardware identity, measurement profile, scope fingerprint, raw-run evidence identities and GPU profiles.

```text
Windows Workstation
      │
      ├── OS / Build
      ├── CPU model / logical CPUs
      ├── physical RAM
      ├── NVIDIA driver
      ├── reported CUDA version
      ├── GPU index / UUID / PCI bus / model
      └── total VRAM
              ↓
      Hardware Identity SHA-256
              │
              +
      Windows Process Observer
      + NVIDIA telemetry
              ↓
      Windows/GPU Evidence Scope
```

## Measured process evidence

The frozen 19-cycle GW-016 recovery mission is observed through the existing GW-017 process collector. On Windows this means:

- `time.perf_counter_ns` wall time,
- `time.process_time_ns` process CPU time,
- sampled Win32 process Working Set,
- the unchanged GW-016 mission decision and transition sequence.

The Working Set remains **whole-Python-process evidence**, not Capability-owned RAM.

## NVIDIA evidence

`nvidia-smi` supplies:

- exact visible GPU inventory,
- GPU UUIDs,
- PCI bus IDs,
- total VRAM,
- device-level used/free VRAM samples,
- NVIDIA driver version,
- reported CUDA compatibility version,
- best-effort per-process VRAM through `--query-compute-apps` when the Windows driver mode exposes it.

If WDDM does not expose process VRAM, the result remains `null`/unavailable. GW-019 never converts missing attribution to `0`.

## Authority boundary

GW-019 evidence is:

```text
hardware_observational_non_authoritative
```

It may not:

- overwrite CapabilityMeta,
- satisfy hard Goal constraints,
- replace `ram_peak_mb`, `cpu_units` or `energy_j`,
- claim per-Capability VRAM ownership,
- claim that a Gestaltwandler Capability executed a CUDA kernel merely because NVIDIA hardware exists,
- inherit Linux calibration authority.

## Integrity

The returned evidence is bound at several levels:

1. full hardware identity SHA-256,
2. Windows/GPU measurement profile SHA-256,
3. scope SHA-256,
4. embedded GW-017 raw evidence fingerprints,
5. per-run GPU telemetry fingerprint,
6. per-GPU structure/evidence fingerprints,
7. complete bundle structural/evidence fingerprints.

The validator re-computes the embedded raw evidence and profile fingerprints rather than trusting copied top-level hashes.

## Hardware gate

The real hardware claim cannot be completed in the Linux development environment. The package therefore ships:

```text
tools/GW019_Run_Windows_GPU_Evidence.ps1
```

The script runs five real evidence passes, validates the result locally and produces exactly one return artifact:

```text
GW019_WINDOWS_GPU_EVIDENCE_RETURN.zip
```

Status before that artifact is returned:

```text
CHEF-PLANER FROZEN
```


## Final target-workstation gate

The second gate succeeded. The validated five-run evidence is bundled in `data/windows_gpu/`; complete Windows Working-Set values are present for every cycle/transition. Binding freeze decision: `docs/CHEFPLANER_GW019_DECISION.md`.
