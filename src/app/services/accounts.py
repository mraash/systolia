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
        slug: str,
        platform: str,
        api_id: int,
        api_hash: str,
        session: Optional[str],
        phone: Optional[str],
        description: Optional[str],
    ) -> AccountRecord:
        session_path = self._resolve_session_path(platform, slug, session)
        credentials = AccountCredentials(api_id=api_id, api_hash=api_hash)
        service = self._platforms.get(platform)
        metadata = self._authorize(service, credentials, session_path, phone)
        stored_phone = metadata.phone or phone
        link: Optional[str] = None
        if metadata.username:
            handle = str(metadata.username).strip()
            if handle.startswith("@"):
                handle = handle[1:]
            handle = handle.strip()
            if handle:
                link = f"https://t.me/{handle}"
        platform_data = {
            "api_id": api_id,
            "api_hash": api_hash,
            "session_path": str(session_path),
            "phone": stored_phone,
            "external_id": metadata.external_id,
        }
        if link:
            platform_data["link"] = link

        payload = AccountCreate(
            slug=slug,
            platform=platform,
            description=description,
            platform_data=platform_data,
        )
        return self._repository.add(payload)

    def list_accounts(self) -> List[AccountRecord]:
        return self._repository.list_accounts()

    def remove_account(self, slug: str) -> Optional[AccountRecord]:
        return self._repository.remove(slug)

    def get_account(self, slug: str) -> Optional[AccountRecord]:
        return self._repository.get_by_slug(slug)

    def supported_platforms(self) -> List[str]:
        return list(self._platforms.keys())

    def send_text_message(self, slug: str, peer: str, message: str, photo: Optional[Path] = None) -> None:
        asyncio.run(self.send_text_message_async(slug, peer, message, photo=photo))

    async def send_text_message_async(
        self, slug: str, peer: str, message: str, photo: Optional[Path] = None
    ) -> None:
        account = self._repository.get_by_slug(slug)
        if not account:
            raise ValueError(f"Account '{slug}' not found.")
        platform_data = account.platform_data
        try:
            credentials = AccountCredentials(
                api_id=int(platform_data["api_id"]),
                api_hash=str(platform_data["api_hash"]),
            )
            session_path = Path(platform_data["session_path"])
        except KeyError as exc:
            raise ValueError(f"Account '{slug}' is missing required platform data: {exc}") from exc
        service = self._platforms.get(account.platform)
        phone = platform_data.get("phone")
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

    def _resolve_session_path(self, platform: str, slug: str, session: Optional[str]) -> Path:
        if session:
            raw_path = Path(session)
        else:
            raw_path = self._session_dir / platform / slug
        if raw_path.suffix != ".session":
            raw_path = raw_path.with_suffix(".session")
        return raw_path
