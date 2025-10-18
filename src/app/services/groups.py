from __future__ import annotations

from typing import List, Optional

from app.domain.groups import GroupCreate, GroupRecord
from app.repositories.groups import GroupRepository


class GroupService:
    def __init__(self, repository: GroupRepository) -> None:
        self._repository = repository

    def add_group(self, *, slug: str, title: Optional[str], link: str, description: Optional[str]) -> GroupRecord:
        platform = "telegram"
        platform_data = {"link": link.strip()}
        if title:
            platform_data["title"] = title.strip()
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
        link = record.platform_data.get("link")
        if not link:
            raise ValueError(f"Group '{slug}' does not have a link configured.")
        return self._link_to_peer(str(link))

    @staticmethod
    def _link_to_peer(link: str) -> str:
        candidate = (link or "").strip()
        if not candidate:
            raise ValueError("Group link cannot be empty.")
        candidate = candidate.split("?")[0]
        for prefix in ("https://", "http://"):
            if candidate.lower().startswith(prefix):
                candidate = candidate[len(prefix):]
                break
        candidate = candidate.lstrip("@")
        if candidate.lower().startswith("t.me/"):
            candidate = candidate[5:]
        candidate = candidate.strip().strip("/")
        if not candidate:
            raise ValueError("Group link must point to a public handle (e.g., https://t.me/example).")
        return f"@{candidate}"
