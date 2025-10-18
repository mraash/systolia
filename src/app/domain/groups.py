from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict


@dataclass(frozen=True)
class GroupCreate:
    slug: str
    platform_id: int
    description: str | None
    platform_data: Dict[str, Any]


@dataclass(frozen=True)
class GroupRecord:
    id: int
    slug: str
    platform_id: int
    platform_key: str
    platform_slug: str
    platform_name: str
    description: str | None
    platform_data: Dict[str, Any]
    added_at: datetime
