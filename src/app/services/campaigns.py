from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

from app.domain.campaigns import CampaignDefinition, CampaignEvent, CampaignMessage
from app.services.accounts import AccountService
from app.services.groups import GroupService
from app.utils.text import render_spintax

Logger = Callable[[str], None]


class CampaignConfigError(ValueError):
    """Raised when campaign configuration is invalid."""


class CampaignLoader:
    """Load campaign definitions from a JSON file."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def load_all(self) -> List[CampaignDefinition]:
        if not self._path.exists():
            raise CampaignConfigError(f"Config file '{self._path}' not found.")
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise CampaignConfigError(f"Failed to parse campaigns config: {exc}") from exc

        raw_campaigns = data.get("campaigns")
        if not isinstance(raw_campaigns, list):
            raise CampaignConfigError("Config must contain a 'campaigns' array.")

        campaigns: List[CampaignDefinition] = []
        seen_slugs: set[str] = set()
        for raw in raw_campaigns:
            campaign = self._parse_campaign(raw)
            if campaign.slug in seen_slugs:
                raise CampaignConfigError(f"Duplicate campaign slug '{campaign.slug}'.")
            seen_slugs.add(campaign.slug)
            campaigns.append(campaign)
        return campaigns

    def load(self, slug: str) -> CampaignDefinition:
        for campaign in self.load_all():
            if campaign.slug == slug:
                return campaign
        raise CampaignConfigError(f"Campaign '{slug}' not found in {self._path}.")

    def _parse_campaign(self, raw: dict) -> CampaignDefinition:
        slug = self._require_str(raw, "slug")
        title = self._require_str(raw, "title")
        is_infinite = bool(raw.get("is_infinite", False))
        pause_seconds = float(raw.get("pause_seconds", 0))
        if pause_seconds < 0:
            raise CampaignConfigError(f"Campaign '{slug}': pause_seconds must be >= 0.")

        raw_events = raw.get("events")
        if not isinstance(raw_events, list) or not raw_events:
            raise CampaignConfigError(f"Campaign '{slug}' must define a non-empty 'events' list.")

        events = [self._parse_event(slug, idx, item) for idx, item in enumerate(raw_events, start=1)]

        return CampaignDefinition(
            slug=slug,
            title=title,
            is_infinite=is_infinite,
            pause_seconds=pause_seconds,
            events=events,
        )

    def _parse_event(self, campaign_slug: str, index: int, raw: dict) -> CampaignEvent:
        account = self._require_str(raw, "account", campaign_slug)
        peer = raw.get("peer")
        group = raw.get("group")
        if peer is None and group is None:
            raise CampaignConfigError(
                f"Campaign '{campaign_slug}': event #{index} must define either 'peer' or 'group'."
            )
        if peer is not None and not isinstance(peer, str):
            raise CampaignConfigError(f"Campaign '{campaign_slug}': event #{index} has invalid 'peer' value.")
        if group is not None and not isinstance(group, str):
            raise CampaignConfigError(f"Campaign '{campaign_slug}': event #{index} has invalid 'group' value.")

        message_payload = raw.get("message")
        if message_payload is None:
            # backward compatibility for legacy layouts
            message_payload = {
                "text": raw.get("text"),
                "photo_path": raw.get("photo_path"),
            }
        if not isinstance(message_payload, dict):
            raise CampaignConfigError(f"Campaign '{campaign_slug}': event #{index} has invalid 'message' block.")

        message = self._parse_message(campaign_slug, index, message_payload)

        delay_seconds = float(raw.get("delay_seconds", 0))
        if delay_seconds < 0:
            raise CampaignConfigError(
                f"Campaign '{campaign_slug}': event #{index} delay_seconds must be >= 0."
            )
        return CampaignEvent(
            account=account,
            peer=peer,
            group=group,
            message=message,
            delay_seconds=delay_seconds,
        )

    @staticmethod
    def _require_str(raw: dict, field: str, campaign_slug: Optional[str] = None) -> str:
        value = raw.get(field)
        if not isinstance(value, str) or not value.strip():
            prefix = f"Campaign '{campaign_slug}': " if campaign_slug else ""
            raise CampaignConfigError(f"{prefix}Field '{field}' must be a non-empty string.")
        return value.strip()

    def _parse_message(self, campaign_slug: str, index: int, raw: dict) -> CampaignMessage:
        text = self._require_str(raw, "text", campaign_slug)
        photo_value = raw.get("photo_path")
        photo: Optional[Path] = None
        if photo_value is not None:
            if not isinstance(photo_value, str) or not photo_value.strip():
                raise CampaignConfigError(
                    f"Campaign '{campaign_slug}': event #{index} has invalid 'photo_path' value."
                )
            candidate = Path(photo_value.strip()).expanduser()
            if not candidate.is_absolute():
                candidate = (self._path.parent / candidate).resolve()
            photo = candidate
        return CampaignMessage(text=text, photo=photo)


@dataclass
class CampaignContext:
    account_service: AccountService
    group_service: GroupService
    info_logger: Logger
    error_logger: Logger


class CampaignRunner:
    """Execute campaign events with respect to delays and repeats."""

    def __init__(self, context: CampaignContext) -> None:
        self._accounts = context.account_service
        self._groups = context.group_service
        self._log_info = context.info_logger
        self._log_error = context.error_logger

    def _log(self, message: str, *, error: bool = False) -> None:
        (self._log_error if error else self._log_info)(message)

    async def run(self, campaign: CampaignDefinition) -> None:
        iteration = 0
        try:
            while True:
                iteration += 1
                self._log(f"[{campaign.slug}] Iteration #{iteration}")
                await self._run_once(campaign)
                if not campaign.is_infinite:
                    break
                pause = max(campaign.pause_seconds, 0.0)
                if pause:
                    self._log(f"Campaign '{campaign.slug}' sleeping for {pause} seconds before next iteration.")
                    await asyncio.sleep(pause)
        except asyncio.CancelledError:
            self._log(f"Campaign '{campaign.slug}' cancelled.")
            raise

    async def _run_once(self, campaign: CampaignDefinition) -> None:
        for idx, event in enumerate(campaign.events, start=1):
            if event.delay_seconds > 0:
                await asyncio.sleep(event.delay_seconds)

            target_label = event.group or event.peer or "<unknown>"

            try:
                peer = self._resolve_peer(event)
            except Exception as exc:
                self._log_error(
                    f"[{campaign.slug}] Event #{idx}: failed to resolve peer ('{event.account}' -> '{target_label}'): {exc}"
                )
                continue

            text = render_spintax(event.message.text)
            photo_path = self._resolve_photo_path(campaign.slug, idx, event.message.photo)

            log_message = f"[{campaign.slug}] Event #{idx}: {event.account} -> {target_label}"
            if photo_path:
                log_message += f" (photo '{photo_path}')"
            self._log(log_message)

            try:
                await self._accounts.send_text_message_async(event.account, peer, text, photo=photo_path)
            except Exception as exc:
                self._log_error(
                    f"[{campaign.slug}] Event #{idx}: {event.account} -> {target_label} ({peer}) says: {exc}"
                )

    def _resolve_peer(self, event: CampaignEvent) -> str:
        if event.peer:
            return event.peer.strip()
        if event.group:
            return self._groups.resolve_peer(event.group.strip())
        raise CampaignConfigError("Event must define either peer or group.")

    def _resolve_photo_path(
        self, campaign_slug: str, index: int, photo: Optional[Path]
    ) -> Optional[Path]:
        if photo is None:
            return None
        if not photo.exists():
            self._log_error(f"[{campaign_slug}] Event #{index}: photo '{photo}' not found, skipping attachment.")
            return None
        return photo

