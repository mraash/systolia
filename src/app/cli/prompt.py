from __future__ import annotations

import typer

from app.services.prompt import PromptSession


class TyperPrompt(PromptSession):
    """Prompt implementation backed by Typer helpers."""

    def ask(self, message: str, *, default: str | None = None, allow_empty: bool = True) -> str:
        while True:
            if default is not None:
                value = typer.prompt(message, default=default)
            else:
                value = typer.prompt(message)
            value = value.strip()
            if value or allow_empty:
                return value
            typer.echo("Value is required.")

    def ask_hidden(self, message: str) -> str:
        while True:
            value = typer.prompt(message, hide_input=True)
            value = value.strip()
            if value:
                return value
            typer.echo("Value is required.")

    def ask_int(self, message: str) -> int:
        while True:
            try:
                return int(typer.prompt(message))
            except ValueError:
                typer.echo("Please enter a valid integer.")
