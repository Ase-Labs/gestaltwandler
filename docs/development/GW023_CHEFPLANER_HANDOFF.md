# GW-023 – Chef-Planer Handoff v0.23.2

Status: **FROZEN**  
Parent: **GW-022 Chef-Planer v0.22.1**

The real Windows hardware gate passed five independent Evict→Reload runs on the exact frozen workstation. GW-023 now freezes physical eviction as `worker_process_terminated_and_absent_v1`: the dedicated Capability execution process is gracefully terminated, the old PID is absent, and a later distinct worker generation restores exact canonical state and continues execution.

Working Set remains observational only. `memory_reclaimed_bytes=null` and `physical_memory_reclamation_verified=false` remain binding. No RAM ownership, hard-budget, Safety, Qualification, security-sandbox, durable-crash-recovery or arbitrary descendant-process claim is added.

Final hardware evidence is under `data/eviction/windows/`; the test suite replays the five raw runs through the independent GW-023 validator.
