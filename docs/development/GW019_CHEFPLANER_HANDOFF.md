# GW-019 – Chef-Planer Handoff

## Status

**HARDWARE GATE COMPLETED – FROZEN AS CHEF-PLANER v0.19.2**

This candidate is not self-frozen because the defining evidence scope is the user's real Windows/NVIDIA workstation and cannot be truthfully instantiated in the current Linux sandbox.

## Completed before hardware gate

- parent GW-018 v0.18.1 preserved,
- Windows process Working-Set semantics defined,
- process CPU/wall semantics preserved from GW-017,
- exact Windows/NVIDIA hardware identity contract,
- NVIDIA device VRAM telemetry contract,
- best-effort WDDM process-VRAM semantics,
- minimum two-GPU workstation gate,
- five-run collection harness,
- replay-distinct returned run fingerprints,
- embedded raw-evidence integrity validation,
- GPU-profile integrity validation,
- single PowerShell return workflow,
- Source and separately installed Wheel regression tests.

## Current test state

```text
253 frozen GW-018 tests
 15 GW-019 harness/contract tests
-------------------------------
268 PASSED
```

The same **268/268** tests pass when importing the separately installed v0.19.1 wheel.

## Required real gate

Run `tools/GW019_Run_Windows_GPU_Evidence.ps1` on the target Windows workstation and return:

```text
GW019_WINDOWS_GPU_EVIDENCE_RETURN.zip
```

Only after validating that artifact may the Chef-Planer freeze:

- exact workstation Hardware Identity,
- actual Windows process Working-Set evidence,
- actual GPU0/GPU1 inventory,
- actual device VRAM distributions,
- whether per-process VRAM attribution is available under the active Windows driver mode,
- actual Source-vs-workstation environment separation.

## Explicitly not claimed before the gate

- no real RTX 6000 measurement has been performed by the development sandbox,
- no Windows Working Set has been measured here,
- no CUDA kernel execution by Gestaltwandler has been proven,
- no GPU power/energy measurement is included,
- no per-Capability VRAM ownership is inferred,
- no Windows evidence is granted planning authority yet.


## Chef-Planer v0.19.1 gate finding

The first real target-workstation return artifact was integrity-valid for hardware/GPU identity and contained five distinct runs, but every GW-017 Windows process Working-Set field was `null`. The v0.19.0 validator did not fail this contradiction.

v0.19.1 therefore:

- uses explicit Win64 ctypes signatures for `GetCurrentProcess` and process-memory APIs,
- prefers `K32GetProcessMemoryInfo` with `psapi.GetProcessMemoryInfo` fallback,
- requires complete `rss_before_bytes`, `rss_after_bytes`, and `sampled_peak_rss_bytes` for every cycle/transition whenever the Windows Working-Set metric is declared,
- rejects incomplete Working-Set evidence during collection and during later validation.

A second target-workstation hardware gate is mandatory before freeze.


## Final disposition

Second workstation gate passed with complete Win32 Working-Set evidence. GW-019 is frozen in v0.19.2. See `CHEFPLANER_GW019_DECISION.md`.
