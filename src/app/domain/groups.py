from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class GroupCreate:
    slug: str
    title: str
    link: str
    description: str | None


@dataclass(frozen=True)
class GroupRecord:
    id: int
    slug: str
    title: str
    link: str
    description: str | None
    added_at: datetime
