from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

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

    name: str
    platform: PlatformKey
    api_id: int
    api_hash: str
    session_path: Path
    phone: Optional[str]
    external_id: Optional[str]
    username: Optional[str]
    full_name: Optional[str]
    description: Optional[str]


@dataclass(frozen=True)
class AccountRecord:
    """Stored account representation retrieved from the repository."""

    id: int
    name: str
    platform: PlatformKey
    api_id: int
    api_hash: str
    session_path: Path
    phone: Optional[str]
    external_id: Optional[str]
    username: Optional[str]
    full_name: Optional[str]
    description: Optional[str]
    added_at: datetime

    def display_label(self) -> str:
        username = f"@{self.username}" if self.username else ""
        return f"{self.name} {username}".strip()
