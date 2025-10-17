from __future__ import annotations

from typing import List, Optional

from app.domain.groups import GroupCreate, GroupRecord
from app.repositories.groups import GroupRepository


class GroupService:
    def __init__(self, repository: GroupRepository) -> None:
        self._repository = repository

    def add_group(self, *, slug: str, title: str, link: str, description: Optional[str]) -> GroupRecord:
        payload = GroupCreate(
            slug=slug,
            title=title.strip(),
            link=link.strip(),
            description=description.strip() if description else None,
        )
        return self._repository.add(payload)

    def list_groups(self) -> List[GroupRecord]:
        return self._repository.list()

    def remove_group(self, slug: str) -> Optional[GroupRecord]:
        return self._repository.remove(slug)

    def get_group(self, slug: str) -> Optional[GroupRecord]:
        return self._repository.get_by_slug(slug)
