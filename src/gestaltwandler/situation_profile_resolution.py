from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
import yaml

from .edge import EdgeHardwareProfile
from .experience import canonical_sha256, goal_sha256
from .physical_eviction import observe_process_working_set_bytes
from .situation_residency import SituationAwarePhysicalResidencyRuntime, SituationPhysicalResidencyPolicy

POLICY_SCHEMA = "gestaltwandler.gw026_situation_profile_resolution_policy.v1"
MISSION_SCHEMA = "gestaltwandler.gw026_situation_profile_resolution_mission.v1"
DECISION_SCHEMA = "gestaltwandler.gw026_profile_resolution_decision.v1"
REFERENCE_SCHEMA = "gestaltwandler.gw026_situation_profile_resolution_reference.v1"
STRUCTURAL_SCHEMA = "gestaltwandler.gw026_situation_profile_resolution_structure.v1"


class SituationSnapshot(BaseModel):
    """Raw GW-026 situation input.

    Deliberately contains no profile id. These values are explicit runtime inputs in
    GW-026; they are not claimed to be hardware-attested measurements. Resolution
    authority is limited to selecting one already-authorized GW-025 profile.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    ram_available_mb: float = Field(gt=0)
    storage_available_mb: float = Field(gt=0)
    cpu_available_units: float = Field(gt=0)
    energy_available_j: float = Field(gt=0)
    gpu_available: bool
    network_available: bool
    offline_required: bool
    hardware_health: str = Field(min_length=1)

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json"))


class AuthorizedSituationProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    profile_id: str = Field(min_length=1)
    profile_sha256: str
    hardware_health: str = Field(min_length=1)

    @field_validator("profile_sha256")
    @classmethod
    def valid_sha(cls, value: str) -> str:
        value = value.lower()
        if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
            raise ValueError("GW-026 profile identity must be SHA-256 hex")
        return value


class SituationProfileResolutionPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[POLICY_SCHEMA] = Field(alias="schema")
    policy_id: Literal["gw026.reference_situation_profile_resolution_policy_v1"]
    authority: Literal["authorized_profile_resolution_only"]
    resolution_semantics: Literal["exact_profile_resource_projection_plus_health_v1"]
    snapshot_source: Literal["external_explicit_observation_v1"]
    snapshot_is_hardware_attestation: Literal[False]
    profile_id_input_permitted: Literal[False]
    zero_match_semantics: Literal["fail_closed_unknown_v1"]
    multiple_match_semantics: Literal["fail_closed_ambiguous_v1"]
    unique_match_required_before_gw025: Literal[True]
    parent_gw025_policy_fingerprint: str
    registry_sha256: str
    goal_sha256: str
    budget_catalog_fingerprint: str
    application_context_fingerprint: str
    authorized_profiles: tuple[AuthorizedSituationProfile, ...] = Field(min_length=2)
    may_create_new_profile: Literal[False]
    may_rewrite_authorized_profile: Literal[False]
    planning_bridge_may_change_hard_feasibility: Literal[False]
    may_change_safety: Literal[False]
    may_change_qualification_authority: Literal[False]
    may_claim_hardware_measurement: Literal[False]

    @field_validator(
        "parent_gw025_policy_fingerprint",
        "registry_sha256",
        "goal_sha256",
        "budget_catalog_fingerprint",
        "application_context_fingerprint",
    )
    @classmethod
    def valid_sha(cls, value: str) -> str:
        value = value.lower()
        if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
            raise ValueError("GW-026 bound identity must be SHA-256 hex")
        return value

    @field_validator("authorized_profiles")
    @classmethod
    def unique_profile_ids(
        cls, value: tuple[AuthorizedSituationProfile, ...]
    ) -> tuple[AuthorizedSituationProfile, ...]:
        ids = [item.profile_id for item in value]
        if len(ids) != len(set(ids)):
            raise ValueError("GW-026 authorized profile ids must be unique")
        return value

    @classmethod
    def from_yaml(cls, path: str | Path) -> "SituationProfileResolutionPolicy":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))

    @property
    def binding_map(self) -> dict[str, AuthorizedSituationProfile]:
        return {item.profile_id: item for item in self.authorized_profiles}


class ResolutionAuthorityContext(BaseModel):
    """Exact GW-025 application identities in which profile resolution is authoritative."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    registry_sha256: str
    goal_sha256: str
    budget_catalog_fingerprint: str
    application_context_fingerprint: str

    @field_validator(
        "registry_sha256",
        "goal_sha256",
        "budget_catalog_fingerprint",
        "application_context_fingerprint",
    )
    @classmethod
    def valid_sha(cls, value: str) -> str:
        value = value.lower()
        if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
            raise ValueError("GW-026 resolution authority context identity must be SHA-256 hex")
        return value

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json"))


class ResolvedProfileIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    profile_id: str = Field(min_length=1)
    profile_sha256: str

    @field_validator("profile_sha256")
    @classmethod
    def valid_sha(cls, value: str) -> str:
        value = value.lower()
        if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
            raise ValueError("GW-026 resolved profile identity must be SHA-256 hex")
        return value


class SituationProfileResolutionDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[DECISION_SCHEMA] = Field(alias="schema")
    authority: Literal["authorized_profile_resolution_only"]
    policy_fingerprint: str
    parent_gw025_policy_fingerprint: str
    authority_context_fingerprint: str
    snapshot: SituationSnapshot
    snapshot_fingerprint: str
    matched_profiles: tuple[ResolvedProfileIdentity, ...]
    status: Literal["resolved", "unknown", "ambiguous"]
    selected_profile_id: str | None
    selected_profile_sha256: str | None
    fingerprint: str

    @field_validator(
        "policy_fingerprint",
        "parent_gw025_policy_fingerprint",
        "authority_context_fingerprint",
        "snapshot_fingerprint",
        "fingerprint",
    )
    @classmethod
    def valid_required_sha(cls, value: str) -> str:
        value = value.lower()
        if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
            raise ValueError("GW-026 resolution decision identity must be SHA-256 hex")
        return value

    @field_validator("selected_profile_sha256")
    @classmethod
    def valid_optional_sha(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.lower()
        if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
            raise ValueError("GW-026 selected profile identity must be SHA-256 hex")
        return value

    @model_validator(mode="after")
    def consistency(self) -> "SituationProfileResolutionDecision":
        count = len(self.matched_profiles)
        match_keys = [(item.profile_id, item.profile_sha256) for item in self.matched_profiles]
        if len(match_keys) != len(set(match_keys)):
            raise ValueError("GW-026 resolution decision cannot contain duplicate profile matches")
        if match_keys != sorted(match_keys):
            raise ValueError("GW-026 resolution decision matches must use canonical ordering")
        if self.status == "resolved":
            if count != 1 or self.selected_profile_id is None or self.selected_profile_sha256 is None:
                raise ValueError("GW-026 resolved decision must bind exactly one selected profile")
            selected = (self.selected_profile_id, self.selected_profile_sha256)
            if selected != match_keys[0]:
                raise ValueError("GW-026 resolved selection must equal the sole matched profile")
        elif self.status == "unknown":
            if count != 0 or self.selected_profile_id is not None or self.selected_profile_sha256 is not None:
                raise ValueError("GW-026 unknown decision cannot select a profile")
        else:
            if count <= 1 or self.selected_profile_id is not None or self.selected_profile_sha256 is not None:
                raise ValueError("GW-026 ambiguous decision must contain multiple matches and no selection")
        return self

    def replay_fingerprint(self) -> str:
        body = self.model_dump(mode="json", by_alias=True)
        claimed = body.pop("fingerprint")
        actual = canonical_sha256(body)
        if actual != claimed:
            raise RuntimeError("GW-026 profile-resolution decision fingerprint mismatch")
        if self.snapshot.fingerprint != self.snapshot_fingerprint:
            raise RuntimeError("GW-026 profile-resolution snapshot fingerprint mismatch")
        return actual

    def validate_against(
        self, resolver: "SituationProfileResolver"
    ) -> "SituationProfileResolutionDecision":
        """Replay this receipt against the currently authoritative resolver bindings.

        A SHA-256 fingerprint proves deterministic integrity, not authority. Imported
        or stored receipts therefore must be replayed against the current frozen
        policy/profile bindings before they are used for a GW-025 handoff.
        """
        self.replay_fingerprint()
        current = resolver.resolve(self.snapshot)
        if current.fingerprint != self.fingerprint:
            raise RuntimeError("GW-026 profile-resolution decision drift before use")
        if current.status != "resolved":
            raise SituationProfileResolutionError(current)
        return current


class SituationProfileResolutionError(RuntimeError):
    def __init__(self, decision: SituationProfileResolutionDecision) -> None:
        self.decision = decision
        if decision.status == "unknown":
            msg = "GW-026 UNKNOWN situation: zero authorized profile matches; fail-closed"
        elif decision.status == "ambiguous":
            ids = [item.profile_id for item in decision.matched_profiles]
            msg = f"GW-026 AMBIGUOUS situation: multiple authorized profile matches {ids}; fail-closed"
        else:
            msg = "GW-026 invalid resolution error state"
        super().__init__(msg)


class SituationProfileResolver:
    """Metadata-only authority mapping a raw snapshot to exactly one GW-025 profile."""

    def __init__(
        self,
        *,
        policy: SituationProfileResolutionPolicy,
        parent_policy: SituationPhysicalResidencyPolicy,
        profiles: dict[str, EdgeHardwareProfile],
        authority_context: ResolutionAuthorityContext,
    ) -> None:
        self.policy = policy
        self.parent_policy = parent_policy
        self.profiles = profiles
        self.authority_context = authority_context
        self.validate_bindings()

    @staticmethod
    def profile_fingerprint(profile: EdgeHardwareProfile) -> str:
        return canonical_sha256(profile.model_dump(mode="json"))

    @staticmethod
    def _resource_match(snapshot: SituationSnapshot, profile: EdgeHardwareProfile) -> bool:
        return (
            snapshot.ram_available_mb == profile.ram_budget_mb
            and snapshot.storage_available_mb == profile.storage_budget_mb
            and snapshot.cpu_available_units == profile.cpu_budget_units
            and snapshot.energy_available_j == profile.energy_budget_j
            and snapshot.gpu_available == profile.gpu_available
            and snapshot.network_available == profile.network_available
            and snapshot.offline_required == profile.offline_required
        )

    def validate_bindings(self) -> None:
        if self.policy.parent_gw025_policy_fingerprint != self.parent_policy.fingerprint:
            raise RuntimeError("GW-026 frozen GW-025 parent policy mismatch")
        context_pairs = (
            ("Compact Registry", self.policy.registry_sha256, self.authority_context.registry_sha256),
            ("Goal", self.policy.goal_sha256, self.authority_context.goal_sha256),
            (
                "budget catalog",
                self.policy.budget_catalog_fingerprint,
                self.authority_context.budget_catalog_fingerprint,
            ),
            (
                "application context",
                self.policy.application_context_fingerprint,
                self.authority_context.application_context_fingerprint,
            ),
        )
        for label, expected, actual in context_pairs:
            if expected != actual:
                raise RuntimeError(f"GW-026 {label} authority context mismatch")
        parent_order = tuple(item.profile_id for item in self.parent_policy.authorized_profiles)
        child_order = tuple(item.profile_id for item in self.policy.authorized_profiles)
        if child_order != parent_order:
            raise RuntimeError("GW-026 profile-resolution scope differs from frozen GW-025 profile scope")
        parent_map = self.parent_policy.profile_map
        for binding in self.policy.authorized_profiles:
            parent_sha = parent_map.get(binding.profile_id)
            if parent_sha != binding.profile_sha256:
                raise RuntimeError(f"GW-026 profile identity differs from GW-025 parent: {binding.profile_id}")
            profile = self.profiles.get(binding.profile_id)
            if profile is None:
                raise RuntimeError(f"GW-026 authorized profile missing from loaded profile catalog: {binding.profile_id}")
            if self.profile_fingerprint(profile) != binding.profile_sha256:
                raise RuntimeError(f"GW-026 loaded profile drift: {binding.profile_id}")

    def resolve(self, snapshot: SituationSnapshot) -> SituationProfileResolutionDecision:
        self.validate_bindings()
        matches: list[ResolvedProfileIdentity] = []
        for binding in self.policy.authorized_profiles:
            profile = self.profiles[binding.profile_id]
            if binding.hardware_health != snapshot.hardware_health:
                continue
            if self._resource_match(snapshot, profile):
                matches.append(
                    ResolvedProfileIdentity(
                        profile_id=binding.profile_id,
                        profile_sha256=binding.profile_sha256,
                    )
                )
        matches.sort(key=lambda item: (item.profile_id, item.profile_sha256))
        if not matches:
            status: Literal["resolved", "unknown", "ambiguous"] = "unknown"
            selected_id = None
            selected_sha = None
        elif len(matches) == 1:
            status = "resolved"
            selected_id = matches[0].profile_id
            selected_sha = matches[0].profile_sha256
        else:
            status = "ambiguous"
            selected_id = None
            selected_sha = None
        body = {
            "schema": DECISION_SCHEMA,
            "authority": "authorized_profile_resolution_only",
            "policy_fingerprint": self.policy.fingerprint,
            "parent_gw025_policy_fingerprint": self.parent_policy.fingerprint,
            "authority_context_fingerprint": self.authority_context.fingerprint,
            "snapshot": snapshot.model_dump(mode="json"),
            "snapshot_fingerprint": snapshot.fingerprint,
            "matched_profiles": [item.model_dump(mode="json") for item in matches],
            "status": status,
            "selected_profile_id": selected_id,
            "selected_profile_sha256": selected_sha,
        }
        return SituationProfileResolutionDecision.model_validate({**body, "fingerprint": canonical_sha256(body)})

    def require_unique(self, snapshot: SituationSnapshot) -> SituationProfileResolutionDecision:
        decision = self.resolve(snapshot)
        decision.replay_fingerprint()
        if decision.status != "resolved":
            raise SituationProfileResolutionError(decision)
        return decision

    def revalidate_decision(
        self, decision: SituationProfileResolutionDecision
    ) -> SituationProfileResolutionDecision:
        return decision.validate_against(self)

    def profile_for_decision(self, decision: SituationProfileResolutionDecision) -> EdgeHardwareProfile:
        decision = self.revalidate_decision(decision)
        assert decision.selected_profile_id is not None
        assert decision.selected_profile_sha256 is not None
        profile = self.profiles[decision.selected_profile_id]
        if self.profile_fingerprint(profile) != decision.selected_profile_sha256:
            raise RuntimeError("GW-026 selected profile identity drift before GW-025 handoff")
        return profile


class SituationProfileCycle(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    cycle: int = Field(ge=1)
    event: str = Field(min_length=1)
    observation_class: str = Field(min_length=1)
    situation_snapshot: SituationSnapshot
    analysis_required: bool
    horizon_cycles: int = Field(ge=1)
    expected_additional_uses: dict[str, int]

    @field_validator("expected_additional_uses")
    @classmethod
    def valid_forecast(cls, value: dict[str, int]) -> dict[str, int]:
        if not value:
            raise ValueError("GW-026 cycle requires explicit reuse forecast coverage")
        if any(not cid or not isinstance(count, int) or count < 0 for cid, count in value.items()):
            raise ValueError("GW-026 expected uses must be non-negative integer values")
        return dict(sorted(value.items()))


class SituationProfileMissionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[MISSION_SCHEMA] = Field(alias="schema")
    mission_id: Literal["situation_profile_resolution.reference.v1"]
    cycles: tuple[SituationProfileCycle, ...] = Field(min_length=2)

    @model_validator(mode="after")
    def monotone_cycles(self) -> "SituationProfileMissionPlan":
        actual = [item.cycle for item in self.cycles]
        if actual != list(range(1, len(actual) + 1)):
            raise ValueError("GW-026 cycles must be contiguous and strictly monotone from 1")
        return self

    @classmethod
    def from_yaml(cls, path: str | Path) -> "SituationProfileMissionPlan":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))


@dataclass(frozen=True, slots=True)
class ProfileResolutionEvent:
    cycle: int
    event: str
    observation_class: str
    snapshot_fingerprint: str
    resolution_decision_fingerprint: str
    resolution_status: str
    matched_profile_ids: tuple[str, ...]
    previous_profile_id: str | None
    current_profile_id: str
    current_profile_sha256: str
    profile_changed: bool
    re_resolve_performed: bool

    def to_dict(self) -> dict:
        body = asdict(self)
        body["matched_profile_ids"] = list(self.matched_profile_ids)
        return body


class SituationProfileResolvedPhysicalResidencyRuntime:
    """GW-026 integrated authority: raw SituationSnapshot -> exact GW-025 profile -> body lifecycle."""

    def __init__(self, project_root: str | Path) -> None:
        self.root = Path(project_root).resolve()
        self.engine = SituationAwarePhysicalResidencyRuntime(self.root)
        self.policy = SituationProfileResolutionPolicy.from_yaml(
            self.root / "config" / "situation_profile_resolution" / "policy.yaml"
        )
        self.plan = SituationProfileMissionPlan.from_yaml(
            self.root / "config" / "situation_profile_resolution" / "reference_mission.yaml"
        )
        self.resolution_authority_context = ResolutionAuthorityContext(
            registry_sha256=self.engine.registry.source_registry_sha256,
            goal_sha256=goal_sha256(self.engine.goal),
            budget_catalog_fingerprint=self.engine.catalog.fingerprint,
            application_context_fingerprint=self.engine.application.fingerprint,
        )
        self.resolver = SituationProfileResolver(
            policy=self.policy,
            parent_policy=self.engine.policy,
            profiles=self.engine.profiles,
            authority_context=self.resolution_authority_context,
        )
        self._validate_bindings()

    def _validate_bindings(self) -> None:
        # First replay every frozen GW-025 parent/child binding.
        self.engine._validate_bindings()
        self.resolver.validate_bindings()
        if self.policy.registry_sha256 != self.engine.registry.source_registry_sha256:
            raise RuntimeError("GW-026 Compact Registry identity mismatch")
        if self.policy.goal_sha256 != goal_sha256(self.engine.goal):
            raise RuntimeError("GW-026 Goal identity mismatch")
        if self.policy.budget_catalog_fingerprint != self.engine.catalog.fingerprint:
            raise RuntimeError("GW-026 budget catalog identity mismatch")
        if self.policy.application_context_fingerprint != self.engine.application.fingerprint:
            raise RuntimeError("GW-026 application context identity mismatch")

    def run(
        self,
        *,
        observe_processes: bool = True,
        snapshot_provider: Callable[[int], SituationSnapshot] | None = None,
        observation_guard: Callable[[int, SituationSnapshot, str], None] | None = None,
    ) -> dict:
        e = self.engine
        cycle_records: list[dict] = []
        resolution_decisions: list[dict] = []
        resolution_events: list[dict] = []
        logical_receipts: list[dict] = []
        physical_evictions: list[dict] = []
        reloads: list[dict] = []
        migrations: list[dict] = []
        syncs: list[dict] = []
        freshness_checks: list[dict] = []
        old_process_absence: list[dict] = []
        eviction_checkpoints: list[dict] = []
        target_module = "gestaltwandler.mission_implementations"
        import sys
        target_module_loaded_before = target_module in sys.modules
        previous_profile: EdgeHardwareProfile | None = None

        try:
            for spec in self.plan.cycles:
                self._validate_bindings()
                e._assert_cycle_boundary_body_consistency(cycle=spec.cycle)

                snapshot = spec.situation_snapshot if snapshot_provider is None else snapshot_provider(spec.cycle)
                if observation_guard is not None:
                    observation_guard(spec.cycle, snapshot, "resolution")
                resolution = self.resolver.require_unique(snapshot)
                profile = self.resolver.profile_for_decision(resolution)
                resolution_decisions.append(resolution.model_dump(mode="json", by_alias=True))
                resolution_events.append(
                    ProfileResolutionEvent(
                        cycle=spec.cycle,
                        event=spec.event,
                        observation_class=spec.observation_class,
                        snapshot_fingerprint=resolution.snapshot_fingerprint,
                        resolution_decision_fingerprint=resolution.fingerprint,
                        resolution_status=resolution.status,
                        matched_profile_ids=tuple(item.profile_id for item in resolution.matched_profiles),
                        previous_profile_id=None if previous_profile is None else previous_profile.id,
                        current_profile_id=profile.id,
                        current_profile_sha256=resolution.selected_profile_sha256 or "",
                        profile_changed=previous_profile is None or previous_profile.id != profile.id,
                        re_resolve_performed=True,
                    ).to_dict()
                )
                previous_profile = profile

                active_before = list(e.registry.materialized_ids)
                parent_for_forecast = e._parent_decision_for(
                    profile, e.current_analysis if spec.analysis_required else None
                )
                forecast = e._forecast(spec, parent_for_forecast)
                decision = None
                selected: str | None = None
                execution = None
                canonical_after = None

                if spec.analysis_required:
                    # Profile authority is independently replayed immediately before planning use.
                    self._validate_bindings()
                    if observation_guard is not None:
                        observation_guard(spec.cycle, snapshot, "planning")
                    self.resolver.revalidate_decision(resolution)
                    profile = self.resolver.profile_for_decision(resolution)
                    decision = e.lifecycle.resolve(
                        registry=e.registry,
                        catalog=e.catalog,
                        profile=profile,
                        goal=e.goal,
                        application_context=e.application,
                        forecast=forecast,
                        current_analysis=e.current_analysis,
                    )
                    selected = decision.selected_capability
                    if selected is None:
                        raise RuntimeError("GW-026 active analysis cycle produced no G*")
                    reload_receipt, migration, activation_sync, freshness = e._activate_target(
                        cycle=spec.cycle, target=selected
                    )
                    if reload_receipt is not None:
                        reloads.append(reload_receipt.to_dict())
                    if migration is not None:
                        migrations.append(
                            {
                                "cycle": migration.cycle,
                                "source_capability": migration.source_capability,
                                "target_capability": migration.target_capability,
                                "exported_type": migration.exported_type,
                                "imported_type": migration.imported_type,
                                "transformer_id": migration.transformer_id,
                                "state_digest": migration.state_digest,
                            }
                        )
                    if activation_sync is not None:
                        syncs.append(activation_sync.to_dict())
                    if freshness is not None:
                        freshness_checks.append(freshness.to_dict())
                    e.current_analysis = selected
                    execution = e.registry.manager.execute_active(
                        selected,
                        e.payload,
                        {
                            "gpu_available": profile.gpu_available,
                            "network_available": profile.network_available,
                            "offline_required": profile.offline_required,
                        },
                    )
                    e.residency.observe_use(registry=e.registry, capability_id=selected, cycle=spec.cycle)
                    canonical_after = e._commit_canonical_state(spec.cycle, selected).to_dict()
                else:
                    e.current_analysis = None

                # Reclamation is a separate authority boundary: replay profile resolution again.
                self._validate_bindings()
                if observation_guard is not None:
                    observation_guard(spec.cycle, snapshot, "reclamation")
                self.resolver.revalidate_decision(resolution)
                profile = self.resolver.profile_for_decision(resolution)
                parent_for_reclamation = e._parent_decision_for(
                    profile, e.current_analysis if e.current_analysis is not None else None
                )
                reclamation_forecast = e._forecast(spec, parent_for_reclamation)
                protected = set() if e.current_analysis is None else {e.current_analysis}
                for sync in e._pre_eviction_sync_candidates(
                    cycle=spec.cycle, forecast=reclamation_forecast, protected=protected
                ):
                    syncs.append(sync.to_dict())
                receipts = e.residency.evaluate_reclamation(
                    registry=e.registry,
                    policy=e.residency_policy,
                    parent_decision=parent_for_reclamation,
                    forecast=reclamation_forecast,
                    protected_ids=tuple(sorted(protected)),
                )
                cycle_evictions: list[str] = []
                for logical in receipts:
                    logical_receipts.append(logical.to_dict())
                    identity = e.registry.manager.worker_identity(logical.capability_id)
                    old_pid = None if identity is None else identity.pid
                    physical = e.registry.manager.evict_after_logical_reclamation(
                        capability_id=logical.capability_id,
                        logical_receipt=logical,
                        residency=e.residency,
                        registry_view=e.registry,
                    )
                    e.evicted_ids.add(logical.capability_id)
                    physical_evictions.append(physical.to_dict())
                    checkpoint = e.registry.manager._checkpoints.get(logical.capability_id)
                    if checkpoint is None:
                        raise RuntimeError("GW-026 physical eviction did not leave bound checkpoint")
                    eviction_checkpoints.append(checkpoint.to_dict())
                    cycle_evictions.append(logical.capability_id)
                    if observe_processes and old_pid is not None:
                        after = observe_process_working_set_bytes(old_pid)
                        old_process_absence.append(
                            {
                                "cycle": spec.cycle,
                                "capability_id": logical.capability_id,
                                "old_pid": old_pid,
                                "working_set_after_eviction_bytes": after,
                                "process_absent": after is None,
                            }
                        )
                        if after is not None:
                            raise RuntimeError("GW-026 physically evicted worker PID still observable")

                cycle_records.append(
                    {
                        "cycle": spec.cycle,
                        "event": spec.event,
                        "observation_class": spec.observation_class,
                        "situation_snapshot": snapshot.model_dump(mode="json"),
                        "situation_snapshot_fingerprint": snapshot.fingerprint,
                        "profile_resolution_decision_fingerprint": resolution.fingerprint,
                        "profile_id": profile.id,
                        "profile_sha256": resolution.selected_profile_sha256,
                        "profile": profile.model_dump(mode="json"),
                        "analysis_required": spec.analysis_required,
                        "base_selected": parent_for_forecast.base_selected,
                        "hard_feasible_candidates": sorted(
                            item.base.capability_id for item in parent_for_forecast.evaluations if item.base.feasible
                        ),
                        "forecast_fingerprint": reclamation_forecast.fingerprint,
                        "decision_fingerprint": None if decision is None else decision.fingerprint,
                        "selected_capability": selected,
                        "execution": execution,
                        "canonical_state_after_execution": canonical_after,
                        "active_workers_before": active_before,
                        "active_workers_after": list(e.registry.materialized_ids),
                        "logical_resident_after": list(e.residency.logical_resident_ids),
                        "physical_evictions": cycle_evictions,
                    }
                )

            if e.canonical_state is None:
                raise RuntimeError("GW-026 reference mission produced no canonical state")
            result = {
                "schema": REFERENCE_SCHEMA,
                "authority": "situation_snapshot_to_authorized_profile_then_gw025_physical_residency",
                "resolution_policy_fingerprint": self.policy.fingerprint,
                "parent_gw025_policy_fingerprint": e.policy.fingerprint,
                "resolution_authority_context_fingerprint": self.resolution_authority_context.fingerprint,
                "mission_plan_fingerprint": self.plan.fingerprint,
                "expanded_planning_contract_fingerprint": e.parent.contract.fingerprint,
                "expanded_application_scope_fingerprint": e.parent.contract.application.fingerprint,
                "expanded_residency_policy_fingerprint": e.residency_policy.fingerprint,
                "expanded_physical_eviction_policy_fingerprint": e.eviction_policy.fingerprint,
                "registry_sha256": e.registry.source_registry_sha256,
                "authorized_profiles": [item.model_dump(mode="json") for item in self.policy.authorized_profiles],
                "profile_resolution_decisions": resolution_decisions,
                "profile_resolution_events": resolution_events,
                "cycles": cycle_records,
                "state_migrations": migrations,
                "state_syncs": syncs,
                "reactivation_freshness_checks": freshness_checks,
                "logical_reclamation_receipts": logical_receipts,
                "physical_eviction_receipts": physical_evictions,
                "reload_receipts": reloads,
                "eviction_checkpoints": eviction_checkpoints,
                "old_process_absence": old_process_absence,
                "final_canonical_state": e.canonical_state.to_dict(),
                "main_process": {
                    "target_module": target_module,
                    "target_module_loaded_before": target_module_loaded_before,
                    "target_module_loaded_after": target_module in sys.modules,
                    "underlying_compact_materialized_ids": list(e.registry.compact.materialized_ids),
                    "active_worker_ids": list(e.registry.materialized_ids),
                },
                "boundaries": {
                    "snapshot_source": self.policy.snapshot_source,
                    "snapshot_is_hardware_attestation": False,
                    "profile_id_supplied_by_mission": False,
                    "profile_resolution_authority": self.policy.authority,
                    "profile_resolution_semantics": self.policy.resolution_semantics,
                    "zero_match_semantics": self.policy.zero_match_semantics,
                    "multiple_match_semantics": self.policy.multiple_match_semantics,
                    "may_create_new_profile": False,
                    "may_rewrite_authorized_profile": False,
                    "situation_profile_changes_hard_feasible_cohort": True,
                    "planning_authority": "ranking_only",
                    "planning_bridge_may_change_hard_feasibility": False,
                    "forecast_authority": "ranking_hint",
                    "physical_eviction_definition": e.policy.physical_eviction_definition,
                    "memory_reclaimed_bytes": None,
                    "physical_memory_reclamation_verified": False,
                    "safety_changed": False,
                    "qualification_authority_changed": False,
                    "hardware_measurement_claimed": False,
                },
            }
            result["structural_fingerprint"] = canonical_sha256(structural_projection(result))
            result["reference_fingerprint"] = canonical_sha256(result)
            return result
        finally:
            e.registry.manager.shutdown_all()


def structural_projection(result: dict) -> dict:
    return {
        "schema": STRUCTURAL_SCHEMA,
        "resolution_policy_fingerprint": result["resolution_policy_fingerprint"],
        "parent_gw025_policy_fingerprint": result["parent_gw025_policy_fingerprint"],
        "resolution_authority_context_fingerprint": result["resolution_authority_context_fingerprint"],
        "mission_plan_fingerprint": result["mission_plan_fingerprint"],
        "expanded_planning_contract_fingerprint": result["expanded_planning_contract_fingerprint"],
        "expanded_application_scope_fingerprint": result["expanded_application_scope_fingerprint"],
        "expanded_residency_policy_fingerprint": result["expanded_residency_policy_fingerprint"],
        "expanded_physical_eviction_policy_fingerprint": result["expanded_physical_eviction_policy_fingerprint"],
        "registry_sha256": result["registry_sha256"],
        "authorized_profiles": result["authorized_profiles"],
        "profile_resolution_decisions": [
            {
                "authority_context_fingerprint": item["authority_context_fingerprint"],
                "snapshot_fingerprint": item["snapshot_fingerprint"],
                "matched_profiles": item["matched_profiles"],
                "status": item["status"],
                "selected_profile_id": item["selected_profile_id"],
                "selected_profile_sha256": item["selected_profile_sha256"],
                "fingerprint": item["fingerprint"],
            }
            for item in result["profile_resolution_decisions"]
        ],
        "profile_resolution_events": result["profile_resolution_events"],
        "cycles": [
            {
                "cycle": item["cycle"],
                "event": item["event"],
                "observation_class": item["observation_class"],
                "situation_snapshot_fingerprint": item["situation_snapshot_fingerprint"],
                "profile_resolution_decision_fingerprint": item["profile_resolution_decision_fingerprint"],
                "profile_id": item["profile_id"],
                "profile_sha256": item["profile_sha256"],
                "analysis_required": item["analysis_required"],
                "base_selected": item["base_selected"],
                "hard_feasible_candidates": item["hard_feasible_candidates"],
                "selected_capability": item["selected_capability"],
                "execution_cycles_completed": None if item["execution"] is None else item["execution"]["cycles_completed"],
                "execution_bytes_processed": None if item["execution"] is None else item["execution"]["bytes_processed"],
                "physical_evictions": item["physical_evictions"],
                "active_worker_count_after": len(item["active_workers_after"]),
            }
            for item in result["cycles"]
        ],
        "state_migrations": result["state_migrations"],
        "state_syncs": result["state_syncs"],
        "reactivation_freshness_checks": [
            {k: v for k, v in item.items() if k not in {"schema", "fingerprint", "checkpoint_fingerprint"}}
            for item in result["reactivation_freshness_checks"]
        ],
        "evictions": [
            {
                "capability_id": item["capability_id"],
                "process_terminated": item["process_terminated"],
                "execution_body_evicted": item["execution_body_evicted"],
                "graceful_shutdown_ack": item["graceful_shutdown_ack"],
                "forced_termination": item["forced_termination"],
                "exit_code": item["exit_code"],
                "memory_reclaimed_bytes": item["memory_reclaimed_bytes"],
                "physical_memory_reclamation_verified": item["physical_memory_reclamation_verified"],
            }
            for item in result["physical_eviction_receipts"]
        ],
        "reloads": [
            {
                "capability_id": item["capability_id"],
                "old_generation": item["old_worker"]["generation"],
                "new_generation": item["new_worker"]["generation"],
                "state_restored": item["state_restored"],
                "exact_artifact_identity_preserved": item["exact_artifact_identity_preserved"],
            }
            for item in result["reload_receipts"]
        ],
        "checkpoints": [
            {
                "capability_id": item["capability_id"],
                "cycles_completed": item["state_payload"]["cycles_completed"],
                "bytes_processed": item["state_payload"]["bytes_processed"],
                "source_worker_generation": item["source_worker_generation"],
            }
            for item in result["eviction_checkpoints"]
        ],
        "final_state": {
            "state_type": result["final_canonical_state"]["state_type"],
            "state_digest": result["final_canonical_state"]["state_digest"],
            "cycles_completed": result["final_canonical_state"]["state_payload"]["cycles_completed"],
            "bytes_processed": result["final_canonical_state"]["state_payload"]["bytes_processed"],
        },
        "main_process": {
            "target_module_loaded_before": result["main_process"]["target_module_loaded_before"],
            "target_module_loaded_after": result["main_process"]["target_module_loaded_after"],
            "underlying_compact_materialized_ids": result["main_process"]["underlying_compact_materialized_ids"],
            "active_worker_count": len(result["main_process"]["active_worker_ids"]),
        },
        "boundaries": result["boundaries"],
    }
