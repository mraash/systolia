from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, List, Mapping, Optional, Sequence

from app.domain.accounts import AccountCreate, AccountMetadata, AccountRecord
from app.domain.platforms import PlatformRecord
from app.platforms import AccountInputField, AccountPresentation, AccountRuntime, PlatformInterface, PlatformRegistry
from app.repositories.accounts import AccountRepository
from app.repositories.platforms import PlatformRepository
from app.services.prompt import PromptSession


class AccountService:
    """High-level operations for managing messaging accounts."""

    def __init__(
        self,
        repository: AccountRepository,
        platform_store: PlatformRepository,
        platforms: PlatformRegistry,
        prompt: PromptSession,
        session_dir: Path,
    ) -> None:
        self._repository = repository
        self._platform_store = platform_store
        self._platforms = platforms
        self._prompt = prompt
        self._session_dir = session_dir

    def add_account(
        self,
        *,
        slug: str,
        platform_slug: str,
        session: Optional[str],
        description: Optional[str],
        platform_inputs: Mapping[str, Any],
    ) -> AccountRecord:
        platform_record = self._require_platform_by_slug(platform_slug)
        session_path = self._resolve_session_path(platform_record.key, slug, session)
        service = self._platforms.get(platform_record.key)
        runtime = service.create_runtime(platform_inputs, session_path)
        metadata = self._authorize(service, runtime)
        platform_data = service.build_account_payload(runtime, metadata)

        payload = AccountCreate(
            slug=slug,
            platform_id=platform_record.id,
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
        return [record.slug for record in self._platform_store.list()]

    def supported_platform_records(self) -> List[PlatformRecord]:
        return self._platform_store.list()

    def account_input_spec(self, platform_slug: str) -> Sequence[AccountInputField]:
        platform = self._require_platform_by_slug(platform_slug)
        return self._platforms.get(platform.key).account_input_spec()

    def send_text_message(self, slug: str, peer: str, message: str, photo: Optional[Path] = None) -> None:
        asyncio.run(self.send_text_message_async(slug, peer, message, photo=photo))

    async def send_text_message_async(
        self, slug: str, peer: str, message: str, photo: Optional[Path] = None
    ) -> None:
        account = self._repository.get_by_slug(slug)
        if not account:
            raise ValueError(f"Account '{slug}' not found.")
        service = self._platforms.get(account.platform_key)
        runtime = service.account_runtime(account.platform_data)
        await service.send_message(
            runtime,
            self._prompt,
            peer,
            message,
            photo,
        )

    def _authorize(
        self,
        service: PlatformInterface,
        runtime: AccountRuntime,
    ) -> AccountMetadata:
        async def runner() -> AccountMetadata:
            return await service.authorize(runtime, self._prompt)

        return asyncio.run(runner())

    def describe_account(self, record: AccountRecord) -> AccountPresentation:
        service = self._platforms.get(record.platform_key)
        return service.account_presentation(record.platform_data)

    def account_runtime(self, record: AccountRecord) -> AccountRuntime:
        service = self._platforms.get(record.platform_key)
        return service.account_runtime(record.platform_data)

    def _resolve_session_path(self, platform: str, slug: str, session: Optional[str]) -> Path:
        if session:
            raw_path = Path(session)
        else:
            raw_path = self._session_dir / platform / slug
        if raw_path.suffix != ".session":
            raw_path = raw_path.with_suffix(".session")
        return raw_path

    def _require_platform_by_slug(self, slug: str) -> PlatformRecord:
        record = self._platform_store.get_by_slug(slug)
        if not record:
            available = ", ".join(sorted(self.supported_platforms())) or "<none>"
            raise ValueError(f"Unknown platform '{slug}'. Available: {available}")
        return record
