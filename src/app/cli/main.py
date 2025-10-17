from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

import typer

from app.cli.prompt import TyperPrompt
from app.platforms import create_default_registry
from app.repositories.accounts import AccountRepository
from app.services.accounts import AccountService
from app.settings import DB_PATH, SESSION_DIR

app = typer.Typer(help="Telegram outreach toolkit")
account_app = typer.Typer(help="Manage messaging accounts")
message_app = typer.Typer(help="Send messages to peers")
app.add_typer(account_app, name="account")
app.add_typer(message_app, name="message")

NAME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")


def _build_manager(prompt: TyperPrompt) -> AccountService:
    registry = create_default_registry()
    repository = AccountRepository(DB_PATH)
    return AccountService(repository, registry, prompt, SESSION_DIR)


def _validate_account_name(value: str) -> str:
    if not NAME_PATTERN.fullmatch(value):
        raise typer.BadParameter(
            "Account name must start with a letter and contain only letters, digits, '-' or '_' characters."
        )
    return value


@account_app.command("add")
def account_add(
    name: Optional[str] = typer.Option(None, "--name", "-n", help="Unique name for the account."),
    platform: str = typer.Option("telegram", "--platform", "-p", help="Platform identifier (default: telegram)."),
    api_id: Optional[int] = typer.Option(None, "--api-id", help="Platform API id."),
    api_hash: Optional[str] = typer.Option(None, "--api-hash", help="Platform API hash."),
    session: Optional[str] = typer.Option(
        None,
        "--session",
        help="Custom path for session file (default: sessions/<platform>/<name>.session).",
    ),
    phone: Optional[str] = typer.Option(None, "--phone", help="Phone number with country code (+7...)."),
    description: Optional[str] = typer.Option(None, "--description", "-d", help="Optional note about the account."),
) -> None:
    prompt = TyperPrompt()
    manager = _build_manager(prompt)

    if not name:
        name = prompt.ask("Account name", allow_empty=False)
    name = _validate_account_name(name.strip())

    platform_key = platform.strip().lower()
    supported = manager.supported_platforms()
    if platform_key not in supported:
        raise typer.BadParameter(f"Unsupported platform '{platform_key}'. Supported values: {', '.join(supported)}")

    if api_id is None:
        api_id = prompt.ask_int("API ID")
    if api_hash is None:
        api_hash = prompt.ask("API hash", allow_empty=False)

    try:
        record = manager.add_account(
            name=name,
            platform=platform_key,
            api_id=api_id,
            api_hash=api_hash,
            session=session.strip() if session else None,
            phone=phone.strip() if phone else None,
            description=description.strip() if description else None,
        )
    except ValueError as exc:
        typer.echo(str(exc))
        raise typer.Exit(code=1) from exc

    typer.echo(f"Stored account '{record.name}' for platform '{record.platform}'.")
    typer.echo(f"  ID: {record.external_id or '-'}")
    typer.echo(f"  Username: {record.username or '-'}")
    typer.echo(f"  Full name: {record.full_name or '-'}")
    typer.echo(f"  Session file: {record.session_path}")


@account_app.command("list")
def account_list() -> None:
    prompt = TyperPrompt()
    manager = _build_manager(prompt)

    records = manager.list_accounts()
    if not records:
        typer.echo("No accounts stored yet.")
        raise typer.Exit(code=0)

    headers = ("Name", "Platform", "Username", "Full name", "Phone", "Added", "Description")
    rows = [
        (
            record.name,
            record.platform,
            record.username or "-",
            record.full_name or "-",
            record.phone or "-",
            record.added_at.strftime("%Y-%m-%d %H:%M"),
            record.description or "-",
        )
        for record in records
    ]

    widths = [len(header) for header in headers]
    for row in rows:
        for idx, cell in enumerate(row):
            widths[idx] = max(widths[idx], len(str(cell)))

    def format_row(values: tuple[str, ...]) -> str:
        cells = [f"{str(value):<{widths[idx]}}" for idx, value in enumerate(values)]
        return f"| {' | '.join(cells)} |"

    def border() -> str:
        segments = ["-" * (width + 2) for width in widths]
        return f"+{'+'.join(segments)}+"

    boundary = border()

    typer.echo(boundary)
    typer.echo(format_row(headers))
    typer.echo(boundary)
    for row in rows:
        typer.echo(format_row(row))
    typer.echo(boundary)


@account_app.command("remove")
def account_remove(
    name: str = typer.Argument(..., help="Account name to remove."),
    delete_session: bool = typer.Option(
        False,
        "--delete-session",
        help="Also delete the session file from disk.",
    ),
) -> None:
    prompt = TyperPrompt()
    manager = _build_manager(prompt)

    clean_name = _validate_account_name(name.strip())
    record = manager.remove_account(clean_name)
    if not record:
        typer.echo(f"Account '{name}' not found.")
        raise typer.Exit(code=1)

    if delete_session:
        session_path = Path(record.session_path)
        try:
            session_path.unlink()
            typer.echo(f"Deleted session file {session_path}.")
        except FileNotFoundError:
            typer.echo(f"Session file {session_path} not found, nothing to delete.")
        except PermissionError:
            typer.echo(f"Could not delete session file {session_path} (permission denied).")

    typer.echo(f"Removed account '{record.name}'.")


@message_app.command("send")
def message_send(
    account: str = typer.Option(..., "--account", "-a", help="Account name (slug) used during account add."),
    peer: str = typer.Option(..., "--peer", "-p", help="Username, @handle, or chat ID."),
    message: Optional[str] = typer.Option(None, "--message", "-m", help="Text to send."),
    message_file: Optional[Path] = typer.Option(
        None,
        "--message-file",
        help="Optional text file containing the message body.",
    ),
) -> None:
    prompt = TyperPrompt()
    manager = _build_manager(prompt)

    account_name = _validate_account_name(account.strip())
    payload = message
    if message_file:
        payload = message_file.read_text(encoding="utf-8").strip()
    if not payload:
        payload = prompt.ask("Message text", allow_empty=False)

    try:
        manager.send_text_message(account_name, peer.strip(), payload)
    except ValueError as exc:
        typer.echo(str(exc))
        raise typer.Exit(code=1) from exc

    typer.echo("Message sent.")
def run() -> None:
    app()


if __name__ == "__main__":
    run()
