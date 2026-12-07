from __future__ import annotations

from collections import defaultdict

from .capability_package import CapabilityPackage


class CapabilityRegistry:
    def __init__(self) -> None:
        self._by_id: dict[str, CapabilityPackage] = {}
        self._by_provide: dict[str, list[str]] = defaultdict(list)

    def register(self, package: CapabilityPackage) -> None:
        capability_id = package.meta.id
        if capability_id in self._by_id:
            raise ValueError(f"Capability already registered: {capability_id}")
        self._by_id[capability_id] = package
        for provided in package.meta.provides:
            self._by_provide[provided].append(capability_id)

    def get(self, capability_id: str) -> CapabilityPackage:
        return self._by_id[capability_id]

    def providers_for(self, requirement: str) -> list[CapabilityPackage]:
        return [self._by_id[cid] for cid in self._by_provide.get(requirement, [])]

    def all(self) -> list[CapabilityPackage]:
        return list(self._by_id.values())

    def clone(self) -> "CapabilityRegistry":
        """Create an independent registry snapshot containing the same packages.

        Used by GW-009 to stage assimilation and post-analysis without mutating
        the authoritative live Registry before all admission gates have passed.
        """
        cloned = CapabilityRegistry()
        for package in self.all():
            cloned.register(package)
        return cloned
