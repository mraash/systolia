from __future__ import annotations

from typing import List, Optional

from app.domain.groups import GroupCreate, GroupRecord
from app.platforms import PlatformRegistry
from app.platforms.base import GroupPresentation
from app.repositories.groups import GroupRepository


class GroupService:
    def __init__(self, repository: GroupRepository, platforms: PlatformRegistry) -> None:
        self._repository = repository
        self._platforms = platforms

    def add_group(self, *, slug: str, title: Optional[str], link: str, description: Optional[str]) -> GroupRecord:
        platform = "telegram"
        service = self._platforms.get(platform)
        platform_data = service.build_group_payload(link=link.strip(), title=title.strip() if title else None)
        payload = GroupCreate(
            slug=slug,
            platform=platform,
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
        service = self._platforms.get(record.platform)
        return service.resolve_group_peer(record.platform_data)

    def describe_group(self, record: GroupRecord) -> GroupPresentation:
        service = self._platforms.get(record.platform)
        return service.group_presentation(record.platform_data)
