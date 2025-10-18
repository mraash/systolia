from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, TYPE_CHECKING

from app.domain.accounts import AccountMetadata

if TYPE_CHECKING:  # pragma: no cover
    from app.services.prompt import PromptSession


@dataclass(frozen=True)
class AccountCredentials:
    api_id: int
    api_hash: str


class PlatformInterface(ABC):
    """Interface defining the platform contract."""

    key: str

    @abstractmethod
    async def authorize(
        self,
        credentials: AccountCredentials,
        session_path: Path,
        prompt: "PromptSession",
        phone: Optional[str] = None,
    ) -> AccountMetadata:
        """Authorize account and fetch metadata."""

    @abstractmethod
    async def send_message(
        self,
        credentials: AccountCredentials,
        session_path: Path,
        prompt: "PromptSession",
        peer: str,
        message: str,
        photo: Optional[Path],
        phone: Optional[str] = None,
    ) -> None:
        """Send a message (with optional photo) to the specified peer."""
