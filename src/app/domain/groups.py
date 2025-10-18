from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict


@dataclass(frozen=True)
class GroupCreate:
    slug: str
    title: str
    platform: str
    description: str | None
    platform_data: Dict[str, Any]


@dataclass(frozen=True)
class GroupRecord:
    id: int
    slug: str
    title: str
    platform: str
    description: str | None
    platform_data: Dict[str, Any]
    added_at: datetime
