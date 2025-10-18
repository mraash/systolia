from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Optional

PlatformKey = str


@dataclass(frozen=True)
class AccountMetadata:
    """Information returned by a platform after authorization."""

    external_id: Optional[str]
    username: Optional[str]
    full_name: Optional[str]
    phone: Optional[str]


@dataclass(frozen=True)
class AccountCreate:
    """Payload required to persist a new account."""

    slug: str
    platform: PlatformKey
    description: Optional[str]
    platform_data: Dict[str, Any]


@dataclass(frozen=True)
class AccountRecord:
    """Stored account representation retrieved from the repository."""

    id: int
    slug: str
    platform: PlatformKey
    description: Optional[str]
    platform_data: Dict[str, Any]
    added_at: datetime

    def display_label(self) -> str:
        link = self.platform_data.get("link")
        candidate = ""
        if isinstance(link, str):
            handle = link.strip()
            if "t.me/" in handle:
                handle = handle.split("t.me/", 1)[1]
            handle = handle.rsplit("/", 1)[-1] if "/" in handle else handle
            handle = handle.lstrip("@").strip()
            if handle:
                candidate = f"@{handle}"
        if not candidate:
            phone = self.platform_data.get("phone")
            candidate = phone.strip() if isinstance(phone, str) else ""
        return f"{self.slug} {candidate}".strip()
