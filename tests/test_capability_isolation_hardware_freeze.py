from __future__ import annotations

import json
from pathlib import Path

from gestaltwandler.capability_isolation import validate_isolation_evidence

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EVIDENCE_PATH = PROJECT_ROOT / "data" / "isolation" / "windows" / "windows_capability_isolation_evidence.json"
VALIDATION_PATH = PROJECT_ROOT / "data" / "isolation" / "windows" / "windows_capability_isolation_validation.json"

EXPECTED_HARDWARE = "3af60baabe8c3237bef351a29ec5e127dddae9f354372fb3f01ab2ccd08b5a88"
EXPECTED_SCOPE = "99f65ba4013248e9eb7dd1a3df0ffd4ab3c6246212fa67ee730df66364db9bf6"
EXPECTED_STRUCTURE = "639e398ba2f30fc24f37529036e3fdc461b1a1fb2768a1729ee93307e8f2eaeb"
EXPECTED_EVIDENCE = "b2cee3c21909d0cf34b3ebfa72e380590cd17d63946d9457a4caf1cb9e0ef6aa"
EXPECTED_SOURCE_HW_EVIDENCE = "367d6cac02b5d23c41f7add82e0ab9f39c23ad8b4fcb18dd3475251659c629a6"


def test_gw020_real_windows_capability_isolation_is_frozen() -> None:
    evidence = json.loads(EVIDENCE_PATH.read_text(encoding="utf-8"))
    stored_validation = json.loads(VALIDATION_PATH.read_text(encoding="utf-8"))

    validation = validate_isolation_evidence(
        evidence,
        minimum_distinct_runs=5,
        expected_hardware_identity_sha256=EXPECTED_HARDWARE,
        require_windows_working_set=True,
        require_fresh_process_proof=True,
    )

    assert validation == stored_validation
    assert validation["valid"] is True
    assert validation["scope_sha256"] == EXPECTED_SCOPE
    assert validation["structure_fingerprint"] == EXPECTED_STRUCTURE
    assert validation["evidence_fingerprint"] == EXPECTED_EVIDENCE
    assert validation["capability_profiles"] == 4
    assert validation["transition_profiles"] == 3
    assert validation["authority"] == "observational_non_authoritative"

    all_runs = [*evidence["capability_runs"], *evidence["transition_runs"]]
    assert len(all_runs) == 35
    assert len({run["worker_instance_nonce"] for run in all_runs}) == 35
    assert evidence["profiles"]["minimum_distinct_runs"] == 5
    assert evidence["profiles"]["percentile_method"] == "nearest_rank_v1"
    assert evidence["profiles"]["authority"]["may_satisfy_hard_budget"] is False
    assert evidence["profiles"]["authority"]["may_replace_capability_ram_budget"] is False
    assert evidence["scope"]["source_hardware_evidence_fingerprint"] == EXPECTED_SOURCE_HW_EVIDENCE
