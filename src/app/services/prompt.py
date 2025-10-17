from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional


class PromptSession(ABC):
    """Abstract interaction helper for requesting user input."""

    @abstractmethod
    def ask(self, message: str, *, default: Optional[str] = None, allow_empty: bool = True) -> str:
        """Ask user to provide a string response."""

    @abstractmethod
    def ask_hidden(self, message: str) -> str:
        """Ask user for sensitive input (e.g., passwords)."""
