from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Dict, Mapping, Optional, Sequence

from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError

from app.domain.accounts import AccountMetadata
from app.platforms.protocol import (
    AccountCredentials,
    AccountInputField,
    AccountPresentation,
    AccountRuntime,
    GroupPresentation,
    PlatformInterface,
)
from app.services.prompt import PromptSession


class TelegramPlatformService(PlatformInterface):
    """Telegram implementation using Telethon."""

    key = "telegram"

    def supports_groups(self) -> bool:
        return True

    def account_input_spec(self) -> Sequence[AccountInputField]:
        return [
            AccountInputField(name="api_id", prompt="API ID", cast=int),
            AccountInputField(name="api_hash", prompt="API hash", secret=True),
            AccountInputField(name="phone", prompt="Phone number (e.g., +123...)", optional=True),
        ]

    @asynccontextmanager
    async def _client(self, credentials: AccountCredentials, session_path: Path) -> AsyncIterator[TelegramClient]:
        session_path.parent.mkdir(parents=True, exist_ok=True)
        client = TelegramClient(str(session_path), credentials.api_id, credentials.api_hash)
        await client.connect()
        try:
            yield client
        finally:
            await client.disconnect()

    def create_runtime(self, inputs: Mapping[str, Any], session_path: Path) -> AccountRuntime:
        try:
            api_id_raw = inputs["api_id"]
            api_hash_raw = inputs["api_hash"]
        except KeyError as exc:
            raise ValueError("Telegram requires 'api_id' and 'api_hash' fields.") from exc
        try:
            api_id = int(api_id_raw)
        except (TypeError, ValueError) as exc:
            raise ValueError("Telegram 'api_id' must be an integer.") from exc
        api_hash = str(api_hash_raw).strip()
        if not api_hash:
            raise ValueError("Telegram 'api_hash' must be a non-empty string.")

        phone_value = inputs.get("phone")
        phone = None
        if isinstance(phone_value, str):
            phone = phone_value.strip() or None
        elif phone_value is not None:
            phone = str(phone_value)

        credentials = AccountCredentials(api_id=api_id, api_hash=api_hash)
        return AccountRuntime(session_path=session_path, credentials=credentials, phone=phone)

    async def _ensure_authorized(
        self,
        client: TelegramClient,
        prompt: PromptSession,
        phone: Optional[str],
    ) -> Optional[str]:
        number = phone.strip() if phone else None
        if await client.is_user_authorized():
            return number

        number = number or prompt.ask("Phone number (e.g., +123...)",
                                      allow_empty=False)
        sent = await client.send_code_request(number)
        code = prompt.ask("Enter the code received in Telegram", allow_empty=False)
        try:
            await client.sign_in(number, code, phone_code_hash=sent.phone_code_hash)
        except SessionPasswordNeededError:
            password = prompt.ask_hidden("Two-factor password")
            await client.sign_in(password=password)
        return number

    async def authorize(self, runtime: AccountRuntime, prompt: PromptSession) -> AccountMetadata:
        credentials = runtime.credentials
        if credentials is None:
            raise ValueError("Telegram runtime is missing credentials.")
        if runtime.session_path is None:
            raise ValueError("Telegram runtime requires a session file path.")
        async with self._client(credentials, runtime.session_path) as client:
            number = await self._ensure_authorized(client, prompt, runtime.phone)
            me = await client.get_me()
            full_name = " ".join(filter(None, [me.first_name, me.last_name])) or None
            return AccountMetadata(
                external_id=str(me.id) if me else None,
                username=me.username if me else None,
                full_name=full_name,
                phone=number or runtime.phone,
            )

    def _build_link(self, metadata: AccountMetadata) -> Optional[str]:
        username = metadata.username.strip() if metadata.username else ""
        username = username.lstrip("@")
        if username:
            return f"https://t.me/{username}"
        return None

    def build_account_payload(self, runtime: AccountRuntime, metadata: AccountMetadata) -> Dict[str, Any]:
        credentials = runtime.credentials
        if credentials is None:
            raise ValueError("Telegram runtime is missing credentials.")
        payload: Dict[str, Any] = {
            "api_id": credentials.api_id,
            "api_hash": credentials.api_hash,
            "session_path": str(runtime.session_path),
            "phone": metadata.phone or runtime.phone,
            "external_id": metadata.external_id,
       }
        link = self._build_link(metadata)
        if link:
            payload["link"] = link
        return payload

    def account_runtime(self, payload: Mapping[str, object]) -> AccountRuntime:
        try:
            api_id = int(payload["api_id"])  # type: ignore[arg-type]
            api_hash = str(payload["api_hash"])
            session_path_raw = payload["session_path"]
        except KeyError as exc:
            raise ValueError("Telegram account payload is missing required fields.") from exc
        session_path = Path(str(session_path_raw))
        phone = payload.get("phone")
        return AccountRuntime(
            session_path=session_path,
            credentials=AccountCredentials(api_id=api_id, api_hash=api_hash),
            phone=str(phone) if isinstance(phone, str) else None,
        )

    def account_presentation(self, payload: Mapping[str, object]) -> AccountPresentation:
        session_raw = payload.get("session_path")
        session_path = Path(str(session_raw)) if isinstance(session_raw, str) else None
        phone = payload.get("phone")
        link = payload.get("link")
        external_id = payload.get("external_id")
        return AccountPresentation(
            external_id=str(external_id) if external_id is not None else None,
            link=str(link) if isinstance(link, str) else None,
            phone=str(phone) if isinstance(phone, str) else None,
            session_path=session_path,
        )

    def build_group_payload(self, *, link: str, title: Optional[str] = None) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"link": link.strip()}
        if title:
            payload["title"] = title.strip()
        return payload

    def group_presentation(self, payload: Mapping[str, object]) -> GroupPresentation:
        link = payload.get("link")
        return GroupPresentation(link=str(link).strip() if isinstance(link, str) else None)

    def resolve_group_peer(self, payload: Mapping[str, object]) -> str:
        link = payload.get("link")
        if not isinstance(link, str) or not link.strip():
            raise ValueError("Group link cannot be empty.")
        return self._link_to_peer(link)

    def group_input_spec(self) -> Sequence[AccountInputField]:
        return [AccountInputField(name="link", prompt="Group link (https://t.me/...)")]

    def build_group_payload_from_inputs(self, inputs: Mapping[str, Any]) -> Dict[str, Any]:
        try:
            link_raw = inputs["link"]
        except KeyError as exc:
            raise ValueError("Telegram group requires the 'link' field.") from exc
        link = str(link_raw).strip()
        if not link:
            raise ValueError("Telegram group link must be a non-empty string.")
        if not link.startswith("http"):
            raise ValueError("Telegram group link must be a valid URL, e.g., https://t.me/example.")

        title_raw = inputs.get("title")
        title = None
        if isinstance(title_raw, str):
            title = title_raw.strip() or None
        elif title_raw is not None:
            title = str(title_raw).strip() or None

        return self.build_group_payload(link=link, title=title)

    @staticmethod
    def _link_to_peer(link: str) -> str:
        candidate = (link or "").strip()
        candidate = candidate.split("?")[0]
        for prefix in ("https://", "http://"):
            if candidate.lower().startswith(prefix):
                candidate = candidate[len(prefix):]
                break
        candidate = candidate.lstrip("@")
        if candidate.lower().startswith("t.me/"):
            candidate = candidate[5:]
        candidate = candidate.strip().strip("/")
        if not candidate:
            raise ValueError("Group link must point to a public handle (e.g., https://t.me/example).")
        return f"@{candidate}"

    async def send_message(
        self,
        runtime: AccountRuntime,
        prompt: PromptSession,
        peer: str,
        message: str,
        photo: Optional[Path],
    ) -> None:
        credentials = runtime.credentials
        if credentials is None:
            raise ValueError("Telegram runtime is missing credentials.")
        if runtime.session_path is None:
            raise ValueError("Telegram runtime requires a session file path.")
        async with self._client(credentials, runtime.session_path) as client:
            await self._ensure_authorized(client, prompt, runtime.phone)
            if photo:
                await client.send_file(peer, file=str(photo), caption=message or None)
            else:
                await client.send_message(peer, message)
