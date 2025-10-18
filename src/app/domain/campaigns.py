from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional


@dataclass(frozen=True)
class CampaignEvent:
    account: str
    peer: Optional[str]
    group: Optional[str]
    text: str
    delay_seconds: float


@dataclass(frozen=True)
class CampaignDefinition:
    slug: str
    title: str
    is_infinite: bool
    pause_seconds: float
    events: List[CampaignEvent]
