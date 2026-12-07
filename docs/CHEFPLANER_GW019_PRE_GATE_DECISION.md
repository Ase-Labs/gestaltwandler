# GW-019 – Chef-Planer Pre-Freeze Decision v0.19.1

Status: **AWAITING_FINAL_WINDOWS_GPU_HARDWARE_GATE**

The first real Windows/NVIDIA gate successfully bound the exact workstation (2× Quadro RTX 6000, driver 581.42, CUDA report 13.0) and produced five distinct evidence runs. It also revealed that v0.19.0 declared Win32 Working-Set measurement while every process RSS/Working-Set field was null.

Chef-Planer decision: do not freeze v0.19.0. v0.19.1 fixes the Win64 process-memory call and changes the evidence contract to fail closed when the mandatory Working-Set fields are absent. No planning or qualification authority is added.

Freeze requires one corrected hardware-gate return artifact from the same D:\-only workflow.
