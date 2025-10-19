from __future__ import annotations


from typing import Any, List, Mapping, Optional, Sequence

from app.domain.groups import GroupCreate, GroupRecord
from app.domain.platforms import PlatformRecord
from app.platforms import AccountInputField, GroupPresentation, PlatformRegistry
from app.repositories.platforms import PlatformRepository
from app.repositories.groups import GroupRepository

class GroupService:
    def __init__(
        self,
        repository: GroupRepository,
        platform_store: PlatformRepository,
        platforms: PlatformRegistry,
    ) -> None:
        self._repository = repository
        self._platform_store = platform_store
        self._platforms = platforms

    def add_group(
        self,
        *,
        slug: str,
        platform_slug: str,
        description: Optional[str],
        platform_inputs: Mapping[str, Any],
    ) -> GroupRecord:
        platform = self._require_platform_by_slug(platform_slug)
        service = self._platforms.get(platform.key)
        if not service.supports_groups():
            raise ValueError(f"Groups are not supported for platform '{platform.slug}'.")
        platform_data = service.build_group_payload_from_inputs(platform_inputs)
        payload = GroupCreate(
            slug=slug,
            platform_id=platform.id,
            description=description.strip() if description else None,
            platform_data=platform_data,
        )
        return self._repository.add(payload)

    def list_groups(self) -> List[GroupRecord]:
        return self._repository.list()

    def remove_group(self, slug: str) -> Optional[GroupRecord]:
        return self._repository.remove(slug)

    def get_group(self, slug: str) -> Optional[GroupRecord]:
        return self._repository.get_by_slug(slug)

    def resolve_peer(self, slug: str) -> str:
        record = self.get_group(slug)
        if not record:
            raise ValueError(f"Group '{slug}' not found.")
        service = self._platforms.get(record.platform_key)
        return service.resolve_group_peer(record.platform_data)

    def describe_group(self, record: GroupRecord) -> GroupPresentation:
        service = self._platforms.get(record.platform_key)
        return service.group_presentation(record.platform_data)

    def supported_platform_records(self) -> List[PlatformRecord]:
        records: List[PlatformRecord] = []
        for record in self._platform_store.list():
            service = self._platforms.get(record.key)
            if service.supports_groups():
                records.append(record)
        return records

    def group_input_spec(self, platform_slug: str) -> Sequence[AccountInputField]:
        platform = self._require_platform_by_slug(platform_slug)
        service = self._platforms.get(platform.key)
        if not service.supports_groups():
            raise ValueError(f"Groups are not supported for platform '{platform.slug}'.")
        return service.group_input_spec()

    def _require_platform_by_slug(self, slug: str) -> PlatformRecord:
        record = self._platform_store.get_by_slug(slug)
        if not record:
            available = ", ".join(sorted(p.slug for p in self._platform_store.list())) or "<none>"
            raise ValueError(f"Unknown platform '{slug}'. Available: {available}")
        return record
