from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional


@dataclass(frozen=True)
class CampaignMessage:
    text: str
    photo: Optional[Path]


@dataclass(frozen=True)
class CampaignEvent:
    account: str
    peer: Optional[str]
    group: Optional[str]
    message: CampaignMessage
    delay_seconds: float


@dataclass(frozen=True)
class CampaignDefinition:
    slug: str
    title: str
    is_infinite: bool
    pause_seconds: float
    events: List[CampaignEvent]
