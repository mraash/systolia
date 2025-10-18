from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator, Optional

from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError

from app.domain.accounts import AccountMetadata
from app.platforms.base import AccountCredentials, PlatformInterface
from app.services.prompt import PromptSession


class TelegramPlatformService(PlatformInterface):
    """Telegram implementation using Telethon."""

    key = "telegram"

    @asynccontextmanager
    async def _client(self, credentials: AccountCredentials, session_path: Path) -> AsyncIterator[TelegramClient]:
        session_path.parent.mkdir(parents=True, exist_ok=True)
        client = TelegramClient(str(session_path), credentials.api_id, credentials.api_hash)
        await client.connect()
        try:
            yield client
        finally:
            await client.disconnect()

    async def _ensure_authorized(
        self,
        client: TelegramClient,
        prompt: PromptSession,
        phone: Optional[str],
    ) -> Optional[str]:
        number = phone.strip() if phone else None
        if await client.is_user_authorized():
            return number

        number = number or prompt.ask("Phone number (+7...)", allow_empty=False)
        sent = await client.send_code_request(number)
        code = prompt.ask("Enter the code received in Telegram", allow_empty=False)
        try:
            await client.sign_in(number, code, phone_code_hash=sent.phone_code_hash)
        except SessionPasswordNeededError:
            password = prompt.ask_hidden("Two-factor password")
            await client.sign_in(password=password)
        return number

    async def authorize(
        self,
        credentials: AccountCredentials,
        session_path: Path,
        prompt: PromptSession,
        phone: Optional[str] = None,
    ) -> AccountMetadata:
        async with self._client(credentials, session_path) as client:
            number = await self._ensure_authorized(client, prompt, phone)
            me = await client.get_me()
            full_name = " ".join(filter(None, [me.first_name, me.last_name])) or None
            return AccountMetadata(
                external_id=str(me.id) if me else None,
                username=me.username if me else None,
                full_name=full_name,
                phone=number or phone,
            )

    async def send_message(
        self,
        credentials: AccountCredentials,
        session_path: Path,
        prompt: PromptSession,
        peer: str,
        message: str,
        photo: Optional[Path],
        phone: Optional[str] = None,
    ) -> None:
        async with self._client(credentials, session_path) as client:
            await self._ensure_authorized(client, prompt, phone)
            if photo:
                await client.send_file(peer, file=str(photo), caption=message or None)
            else:
                await client.send_message(peer, message)

