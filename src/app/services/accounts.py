from __future__ import annotations

import asyncio
from pathlib import Path
from typing import List, Optional

from app.domain.accounts import AccountCreate, AccountMetadata, AccountRecord
from app.platforms import AccountCredentials, PlatformRegistry
from app.platforms.base import PlatformInterface
from app.repositories.accounts import AccountRepository
from app.services.prompt import PromptSession


class AccountService:
    """High-level operations for managing messaging accounts."""

    def __init__(
        self,
        repository: AccountRepository,
        platforms: PlatformRegistry,
        prompt: PromptSession,
        session_dir: Path,
    ) -> None:
        self._repository = repository
        self._platforms = platforms
        self._prompt = prompt
        self._session_dir = session_dir

    def add_account(
        self,
        *,
        name: str,
        platform: str,
        api_id: int,
        api_hash: str,
        session: Optional[str],
        phone: Optional[str],
        description: Optional[str],
    ) -> AccountRecord:
        session_path = self._resolve_session_path(platform, name, session)
        credentials = AccountCredentials(api_id=api_id, api_hash=api_hash)
        service = self._platforms.get(platform)
        metadata = self._authorize(service, credentials, session_path, phone)

        payload = AccountCreate(
            name=name,
            platform=platform,
            api_id=api_id,
            api_hash=api_hash,
            session_path=session_path,
            phone=metadata.phone or phone,
            external_id=metadata.external_id,
            username=metadata.username,
            full_name=metadata.full_name,
            description=description,
        )
        return self._repository.add(payload)

    def list_accounts(self) -> List[AccountRecord]:
        return self._repository.list_accounts()

    def remove_account(self, name: str) -> Optional[AccountRecord]:
        return self._repository.remove(name)

    def get_account(self, name: str) -> Optional[AccountRecord]:
        return self._repository.get_by_name(name)

    def supported_platforms(self) -> List[str]:
        return list(self._platforms.keys())

    def send_text_message(self, name: str, peer: str, message: str, photo: Optional[Path] = None) -> None:
        asyncio.run(self.send_text_message_async(name, peer, message, photo=photo))

    async def send_text_message_async(
        self, name: str, peer: str, message: str, photo: Optional[Path] = None
    ) -> None:
        account = self._repository.get_by_name(name)
        if not account:
            raise ValueError(f"Account '{name}' not found.")
        credentials = AccountCredentials(api_id=account.api_id, api_hash=account.api_hash)
        service = self._platforms.get(account.platform)
        session_path = account.session_path
        phone = account.phone
        await service.send_message(credentials, session_path, self._prompt, peer, message, photo, phone)

    def _authorize(
        self,
        service: PlatformInterface,
        credentials: AccountCredentials,
        session_path: Path,
        phone: Optional[str],
    ) -> AccountMetadata:
        async def runner() -> AccountMetadata:
            return await service.authorize(credentials, session_path, self._prompt, phone)

        return asyncio.run(runner())

    def _resolve_session_path(self, platform: str, name: str, session: Optional[str]) -> Path:
        if session:
            raw_path = Path(session)
        else:
            raw_path = self._session_dir / platform / name
        if raw_path.suffix != ".session":
            raw_path = raw_path.with_suffix(".session")
        return raw_path
