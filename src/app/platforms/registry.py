from __future__ import annotations

from typing import Dict, Iterable

from app.platforms.protocol import PlatformInterface
from app.platforms.implementations.telegram import TelegramPlatformService
from app.platforms.implementations.vkontakte import VKontaktePlatformService


class PlatformRegistry:
    """Registry of supported communication platforms."""

    def __init__(self) -> None:
        self._services: Dict[str, PlatformInterface] = {}

    def register(self, service: PlatformInterface) -> None:
        self._services[service.key] = service

    def get(self, key: str) -> PlatformInterface:
        try:
            return self._services[key]
        except KeyError as exc:
            available = ", ".join(sorted(self._services))
            raise KeyError(f"Unknown platform '{key}'. Available: {available or '<none>'}") from exc

    def keys(self) -> Iterable[str]:
        return self._services.keys()


def create_default_registry() -> PlatformRegistry:
    registry = PlatformRegistry()
    registry.register(TelegramPlatformService())
    registry.register(VKontaktePlatformService())
    return registry
