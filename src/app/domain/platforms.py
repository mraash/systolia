from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PlatformRecord:
    id: int
    key: str
    slug: str
    name: str
