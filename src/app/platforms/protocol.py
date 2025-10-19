from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence, TYPE_CHECKING

from app.domain.accounts import AccountMetadata

if TYPE_CHECKING:  # pragma: no cover
    from app.services.prompt import PromptSession


@dataclass(frozen=True)
class AccountCredentials:
    api_id: int
    api_hash: str


@dataclass(frozen=True)
class AccountRuntime:
    session_path: Optional[Path]
    credentials: Optional[AccountCredentials] = None
    phone: Optional[str] = None
    extra: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AccountPresentation:
    external_id: Optional[str]
    link: Optional[str]
    phone: Optional[str]
    session_path: Optional[Path]


@dataclass(frozen=True)
class GroupPresentation:
    link: Optional[str]


@dataclass(frozen=True)
class AccountInputField:
    name: str
    prompt: str
    secret: bool = False
    optional: bool = False
    cast: type = str


class PlatformInterface(ABC):
    """Interface defining the platform contract."""

    key: str

    def supports_groups(self) -> bool:
        """Return True if the platform supports group operations."""
        return False

    def uses_session_file(self) -> bool:
        """Return True if the platform requires a session file on disk."""
        return True

    def account_input_spec(self) -> Sequence[AccountInputField]:
        """Return interactive input specification for new accounts."""
        return []

    @abstractmethod
    def create_runtime(self, inputs: Mapping[str, Any], session_path: Path) -> AccountRuntime:
        """Build runtime state for authorization/send operations from user-provided inputs."""

    @abstractmethod
    async def authorize(
        self,
        runtime: AccountRuntime,
        prompt: "PromptSession",
    ) -> AccountMetadata:
        """Authorize account and fetch metadata."""

    @abstractmethod
    def build_account_payload(
        self,
        runtime: AccountRuntime,
        metadata: AccountMetadata,
    ) -> Dict[str, Any]:
        """Serialize platform-specific account data for storage."""

    @abstractmethod
    def account_runtime(self, payload: Mapping[str, Any]) -> AccountRuntime:
        """Produce runtime credentials/state from stored payload."""

    @abstractmethod
    def account_presentation(self, payload: Mapping[str, Any]) -> AccountPresentation:
        """Return data suitable for displaying account info to the user."""

    def build_group_payload(self, *, link: str, title: Optional[str] = None) -> Dict[str, Any]:
        """Serialize platform-specific group data for storage."""
        raise NotImplementedError(f"Groups are not supported for platform '{self.key}'.")

    def group_presentation(self, payload: Mapping[str, Any]) -> GroupPresentation:
        """Return data suitable for displaying group info to the user."""
        raise NotImplementedError(f"Groups are not supported for platform '{self.key}'.")

    def resolve_group_peer(self, payload: Mapping[str, Any]) -> str:
        """Resolve a stored group payload to a peer identifier."""
        raise NotImplementedError(f"Groups are not supported for platform '{self.key}'.")

    def group_input_spec(self) -> Sequence[AccountInputField]:
        """Return interactive input specification for new groups."""
        raise NotImplementedError(f"Groups are not supported for platform '{self.key}'.")

    def build_group_payload_from_inputs(self, inputs: Mapping[str, Any]) -> Dict[str, Any]:
        """Serialize group data collected from interactive inputs."""
        raise NotImplementedError(f"Groups are not supported for platform '{self.key}'.")

    @abstractmethod
    async def send_message(
        self,
        runtime: AccountRuntime,
        prompt: "PromptSession",
        peer: str,
        message: str,
        photo: Optional[Path],
    ) -> None:
        """Send a message (with optional photo) to the specified peer."""
