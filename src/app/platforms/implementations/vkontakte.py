from __future__ import annotations

import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from app.domain.accounts import AccountMetadata
from app.platforms.protocol import (
    AccountInputField,
    AccountPresentation,
    AccountRuntime,
    GroupPresentation,
    PlatformInterface,
)
from app.services.prompt import PromptSession


class VKontaktePlatformService(PlatformInterface):
    """VKontakte implementation using OAuth and VK REST API."""

    key = "vkontakte"

    API_VERSION = "5.199"
    AUTH_URL = "https://oauth.vk.com/authorize"
    TOKEN_URL = "https://oauth.vk.com/access_token"
    API_ENDPOINT = "https://api.vk.com/method/"
    DEFAULT_REDIRECT_URI = "https://oauth.vk.com/blank.html"
    DEFAULT_SCOPE = "wall"
    HTTP_TIMEOUT = 30.0

    def supports_groups(self) -> bool:
        return True

    def uses_session_file(self) -> bool:
        return False

    def account_input_spec(self) -> Sequence[AccountInputField]:
        return [
            AccountInputField(name="client_id", prompt="VK application client ID", cast=int),
            AccountInputField(
                name="client_secret",
                prompt="VK application client secret (optional for standalone apps, press Enter to skip)",
                secret=False,
                optional=True,
            ),
            AccountInputField(
                name="scope",
                prompt="OAuth scopes (comma separated, press Enter to request none)",
                optional=True,
            ),
        ]

    def group_input_spec(self) -> Sequence[AccountInputField]:
        return [
            AccountInputField(
                name="link",
                prompt="VK link (https://vk.com/<user_or_group>)",
                optional=False,
            ),
            AccountInputField(name="title", prompt="Display title (optional)", optional=True),
        ]

    def build_group_payload_from_inputs(self, inputs: Mapping[str, Any]) -> Dict[str, Any]:
        link_value = inputs.get("link")
        if not isinstance(link_value, str) or not link_value.strip():
            raise ValueError("VK group requires a non-empty 'link'.")
        link = link_value.strip()

        owner_id_hint = self._owner_id_hint_from_link(link)

        payload: Dict[str, Any] = {"link": link}
        if owner_id_hint is not None:
            payload["owner_id"] = owner_id_hint
        return payload

    def build_group_payload(self, *, link: str, title: Optional[str] = None) -> Dict[str, Any]:
        owner_id_hint = self._owner_id_hint_from_link(link)
        payload: Dict[str, Any] = {"link": link.strip()}
        if owner_id_hint is not None:
            payload["owner_id"] = owner_id_hint
        return payload

    def group_presentation(self, payload: Mapping[str, Any]) -> GroupPresentation:
        link = payload.get("link")
        owner_id = payload.get("owner_id") or payload.get("peer_id")
        if not link and isinstance(owner_id, int):
            link = self._owner_id_to_link(owner_id)
        return GroupPresentation(link=str(link)) if isinstance(link, str) else GroupPresentation(link=None)

    def resolve_group_peer(self, payload: Mapping[str, Any]) -> str:
        owner_id = payload.get("owner_id") or payload.get("peer_id")
        if isinstance(owner_id, int):
            return str(owner_id)
        link = payload.get("link")
        if isinstance(link, str) and link.strip():
            return link.strip()
        raise ValueError("VK group payload must contain either a link or owner identifier.")

    def create_runtime(self, inputs: Mapping[str, Any], session_path: Path) -> AccountRuntime:
        try:
            client_id_raw = inputs["client_id"]
        except KeyError as exc:
            raise ValueError("VK requires 'client_id'.") from exc

        try:
            client_id = int(client_id_raw)
        except (TypeError, ValueError) as exc:
            raise ValueError("VK 'client_id' must be an integer.") from exc

        client_secret_val = inputs.get("client_secret")
        client_secret = (
            str(client_secret_val).strip() if isinstance(client_secret_val, str) and client_secret_val.strip() else None
        )

        redirect_uri = self.DEFAULT_REDIRECT_URI
        scope_val = inputs.get("scope")
        scope: Optional[str] = None
        if isinstance(scope_val, str):
            scope_text = scope_val.strip()
            scope = self._normalise_scope(scope_text) if scope_text else None
        if not scope:
            scope = self.DEFAULT_SCOPE

        extra = {
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "scope": scope,
        }
        return AccountRuntime(session_path=None, extra=extra)

    async def authorize(self, runtime: AccountRuntime, prompt: PromptSession) -> AccountMetadata:
        client_id = runtime.extra.get("client_id")
        if client_id is None:
            raise ValueError("VK runtime is missing 'client_id'.")

        redirect_uri = runtime.extra.get("redirect_uri") or self.DEFAULT_REDIRECT_URI
        scope = runtime.extra.get("scope") or self.DEFAULT_SCOPE
        client_secret = runtime.extra.get("client_secret")
        state = secrets.token_urlsafe(12)

        use_code_flow = bool(client_secret)

        access_token: Optional[str] = None
        token_info: Dict[str, Any] = {}

        auth_params = {
            "client_id": client_id,
            "display": "page",
            "redirect_uri": redirect_uri,
            "response_type": "code" if use_code_flow else "token",
            "v": self.API_VERSION,
            "state": state,
        }
        if isinstance(scope, str) and scope:
            auth_params["scope"] = scope
        authorize_url = f"{self.AUTH_URL}?{urlencode(auth_params)}"

        redirect_prompt = (
            "Open the following URL in a browser, authorise access, and copy the final redirect URL:\n"
            f"{authorize_url}\n\n"
            "After authorisation you will land on a blank page. Copy the entire URL from the address bar\n"
            "and paste it here (it must contain '?code=...' or '#access_token=...')."
        )
        redirect_value = prompt.ask(redirect_prompt, allow_empty=False).strip()

        if use_code_flow:
            if client_secret is None:
                raise ValueError("VK client secret is required for code flow.")
            code = self._extract_authorization_code(redirect_value)
            async with httpx.AsyncClient(timeout=self.HTTP_TIMEOUT) as client:
                token_info = await self._exchange_code_for_token(
                    client,
                    client_id=client_id,
                    client_secret=client_secret,  # type: ignore[arg-type]
                    redirect_uri=redirect_uri,
                    code=code,
                )
            access_token = token_info.get("access_token")  # type: ignore[assignment]
        else:
            token_info = self._parse_token_fragment(redirect_value)
            access_token = token_info.get("access_token")

        if not isinstance(access_token, str) or not access_token:
            raise ValueError("VK did not return an access token.")

        user_id = token_info.get("user_id")
        async with httpx.AsyncClient(timeout=self.HTTP_TIMEOUT) as client:
            user_data = await self._fetch_user_profile(client, access_token, user_id)

        full_name = " ".join(filter(None, [user_data.get("first_name"), user_data.get("last_name")])) or None
        username = user_data.get("screen_name") or None
        resolved_user_id = str(user_data.get("id"))

        runtime.extra["access_token"] = access_token
        runtime.extra["user_id"] = resolved_user_id
        runtime.extra["username"] = username
        runtime.extra["token_expires_in"] = token_info.get("expires_in")
        runtime.extra["token_obtained_at"] = datetime.now(timezone.utc).isoformat()

        return AccountMetadata(
            external_id=resolved_user_id,
            username=username,
            full_name=full_name,
            phone=None,
        )

    def build_account_payload(self, runtime: AccountRuntime, metadata: AccountMetadata) -> Dict[str, Any]:
        access_token = runtime.extra.get("access_token")
        if not access_token:
            raise ValueError("VK runtime does not contain an access token.")

        payload: Dict[str, Any] = {
            "client_id": runtime.extra.get("client_id"),
            "client_secret": runtime.extra.get("client_secret"),
            "redirect_uri": runtime.extra.get("redirect_uri") or self.DEFAULT_REDIRECT_URI,
            "scope": runtime.extra.get("scope") or self.DEFAULT_SCOPE,
            "access_token": access_token,
            "user_id": metadata.external_id,
            "username": metadata.username,
            "full_name": metadata.full_name,
            "token_obtained_at": runtime.extra.get("token_obtained_at"),
            "expires_in": runtime.extra.get("token_expires_in"),
        }
        return payload

    def account_runtime(self, payload: Mapping[str, Any]) -> AccountRuntime:
        extra = {
            "client_id": payload.get("client_id"),
            "client_secret": payload.get("client_secret"),
            "redirect_uri": payload.get("redirect_uri") or self.DEFAULT_REDIRECT_URI,
            "scope": payload.get("scope") or self.DEFAULT_SCOPE,
            "access_token": payload.get("access_token"),
            "user_id": payload.get("user_id"),
            "username": payload.get("username"),
            "token_obtained_at": payload.get("token_obtained_at"),
            "token_expires_in": payload.get("expires_in"),
        }
        return AccountRuntime(session_path=None, extra=extra)

    def account_presentation(self, payload: Mapping[str, Any]) -> AccountPresentation:
        user_id = payload.get("user_id")
        username = payload.get("username")
        link: Optional[str] = None
        if isinstance(username, str) and username:
            link = f"https://vk.com/{username}"
        elif isinstance(user_id, str) and user_id:
            link = f"https://vk.com/id{user_id}"

        return AccountPresentation(
            external_id=str(user_id) if user_id is not None else None,
            link=link,
            phone=None,
            session_path=None,
        )

    async def send_message(
        self,
        runtime: AccountRuntime,
        prompt: PromptSession,  # unused, kept for interface compatibility
        peer: str,
        message: str,
        photo: Optional[Any],
    ) -> None:
        if photo is not None:
            raise ValueError("Sending photos is not supported for VK wall posts yet.")
        access_token = runtime.extra.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise ValueError("VK runtime does not contain a valid access token.")
        if not message:
            raise ValueError("Post text cannot be empty for VK.")

        async with httpx.AsyncClient(timeout=self.HTTP_TIMEOUT) as client:
            owner_id = await self._resolve_owner_id(client, access_token, peer)
            params = {
                "owner_id": owner_id,
                "message": message,
            }
            await self._call_api(client, access_token, "wall.post", params)

    # ------------------------------
    # Helpers
    # ------------------------------

    def _normalise_scope(self, scope: str) -> str:
        if not scope:
            return ""
        parts = [part.strip() for part in scope.replace(" ", "").split(",") if part.strip()]
        seen: Dict[str, None] = {}
        for part in parts:
            seen.setdefault(part, None)
        return ",".join(seen.keys()) if seen else ""

    def _parse_token_fragment(self, value: str) -> Dict[str, str]:
        if not value:
            return {}
        parsed = urlparse(value)
        fragment = parsed.fragment
        data: Dict[str, str] = {k: v[0] for k, v in parse_qs(fragment).items()} if fragment else {}

        if not data and "access_token" in value:
            data = {k: v[0] for k, v in parse_qs(value).items()}

        if not data:
            raise ValueError("Unable to extract 'access_token' from the provided URL.")
        return data

    def _extract_authorization_code(self, value: str) -> str:
        parsed = urlparse(value)
        query_params = parse_qs(parsed.query)
        code = query_params.get("code", [None])[0]
        if not code and parsed.fragment:
            fragment_params = parse_qs(parsed.fragment)
            code = fragment_params.get("code", [None])[0]
        if not code and "code=" in value:
            query_params = parse_qs(value)
            code = query_params.get("code", [None])[0]
        if not code:
            raise ValueError("Unable to extract the 'code' parameter from the provided URL.")
        return code

    async def _exchange_code_for_token(
        self,
        client: httpx.AsyncClient,
        *,
        client_id: int,
        client_secret: str,
        redirect_uri: str,
        code: str,
    ) -> Dict[str, Any]:
        params = {
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "code": code,
        }
        response = await client.get(self.TOKEN_URL, params=params)
        response.raise_for_status()
        data = response.json()
        if "error" in data:
            description = data.get("error_description") or data.get("error")
            raise ValueError(f"VK OAuth error: {description}")
        return data

    async def _fetch_user_profile(
        self,
        client: httpx.AsyncClient,
        access_token: str,
        user_id: Optional[str],
    ) -> Dict[str, Any]:
        params: Dict[str, Any] = {
            "fields": "screen_name",
        }
        if user_id:
            params["user_ids"] = user_id

        response = await self._call_api(client, access_token, "users.get", params)
        if not isinstance(response, list) or not response:
            raise ValueError("VK API returned an empty profile response.")
        return response[0]

    async def _resolve_owner_id(self, client: httpx.AsyncClient, access_token: str, peer: str) -> int:
        candidate = (peer or "").strip()
        if not candidate:
            raise ValueError("Peer identifier cannot be empty.")

        if candidate.startswith("https://") or candidate.startswith("http://"):
            parsed = urlparse(candidate)
            candidate = parsed.path.strip("/")

        candidate = candidate.lstrip("@")

        if candidate.lstrip("-").isdigit():
            return int(candidate)

        response = await self._call_api(
            client,
            access_token,
            "utils.resolveScreenName",
            {"screen_name": candidate},
        )
        if not response:
            raise ValueError(f"Unable to resolve '{candidate}' to a VK peer.")

        object_type = response.get("type")
        object_id = response.get("object_id")
        if not isinstance(object_id, int):
            raise ValueError(f"VK returned unexpected object id for '{candidate}'.")

        if object_type == "user":
            return object_id
        if object_type in {"group", "page"}:
            return -object_id
        raise ValueError(f"Unsupported VK object type '{object_type}' for wall posting.")

    async def _call_api(
        self,
        client: httpx.AsyncClient,
        access_token: str,
        method: str,
        params: Mapping[str, Any],
    ) -> Any:
        query: Dict[str, Any] = {
            **params,
            "access_token": access_token,
            "v": self.API_VERSION,
        }
        response = await client.get(f"{self.API_ENDPOINT}{method}", params=query)
        response.raise_for_status()
        data = response.json()
        if "error" in data:
            error = data["error"]
            message = error.get("error_msg", "Unknown VK API error.")
            code = error.get("error_code")
            raise ValueError(f"VK API error {code}: {message}")
        return data.get("response")

    def _link_to_owner_id(self, link: str) -> Optional[int]:
        return self._owner_id_hint_from_link(link)

    def _owner_id_to_link(self, owner_id: int) -> str:
        if owner_id < 0:
            return f"https://vk.com/club{abs(owner_id)}"
        return f"https://vk.com/id{owner_id}"

    def _owner_id_hint_from_link(self, link: str) -> Optional[int]:
        candidate = link.strip()
        parsed = urlparse(candidate)
        screen_name = parsed.path.strip("/")
        if not screen_name:
            return None

        normalized = screen_name.lower()

        def digits_after(prefix: str) -> Optional[int]:
            if normalized.startswith(prefix):
                remainder = screen_name[len(prefix):]
                if remainder.isdigit():
                    value = int(remainder)
                    if prefix in {"club", "public", "event"}:
                        return -value
                    return value
            return None

        if screen_name.lstrip("-").isdigit():
            return int(screen_name)

        for prefix in ("id", "club", "public", "event"):
            value = digits_after(prefix)
            if value is not None:
                return value

        return None

