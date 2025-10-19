from __future__ import annotations

import re
import asyncio
from pathlib import Path
from typing import Any, Optional, Sequence

import typer

from app.cli.prompt import TyperPrompt
from app.domain.platforms import PlatformRecord
from app.platforms import AccountInputField, PlatformRegistry, create_default_registry
from app.repositories.accounts import AccountRepository
from app.repositories.groups import GroupRepository
from app.repositories.platforms import PlatformRepository
from app.services.accounts import AccountService
from app.services.campaigns import CampaignConfigError, CampaignContext, CampaignLoader, CampaignRunner
from app.services.groups import GroupService
from app.utils.text import render_spintax
from app.settings import DB_PATH, SESSION_DIR

CONTEXT_SETTINGS = {"help_option_names": ["-h", "--help"]}

app = typer.Typer(help="Messaging outreach toolkit", context_settings=CONTEXT_SETTINGS)
account_app = typer.Typer(help="Manage messaging accounts", context_settings=CONTEXT_SETTINGS)
message_app = typer.Typer(help="Send messages to peers", context_settings=CONTEXT_SETTINGS)
group_app = typer.Typer(help="Manage registry of public groups", context_settings=CONTEXT_SETTINGS)
platform_app = typer.Typer(help="Inspect configured messaging platforms", context_settings=CONTEXT_SETTINGS)
campaign_app = typer.Typer(help="Run and inspect campaigns", context_settings=CONTEXT_SETTINGS)
app.add_typer(account_app, name="account")
app.add_typer(message_app, name="message")
app.add_typer(group_app, name="group")
app.add_typer(platform_app, name="platform")
app.add_typer(campaign_app, name="campaign")

_PLATFORM_REGISTRY: PlatformRegistry | None = None


def _get_platform_registry() -> PlatformRegistry:
    global _PLATFORM_REGISTRY
    if _PLATFORM_REGISTRY is None:
        _PLATFORM_REGISTRY = create_default_registry()
    return _PLATFORM_REGISTRY

SLUG_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")


def _collect_inputs(prompt: TyperPrompt, fields: Sequence[AccountInputField]) -> dict[str, Any]:
    def convert_value(field: AccountInputField, raw: Optional[str]) -> Any:
        text = (raw or "").strip()
        if not text:
            if field.optional:
                return None
            raise ValueError("Value is required.")
        if field.cast is int:
            try:
                return int(text)
            except ValueError as exc:
                raise ValueError("Please provide a valid integer.") from exc
        if field.cast is str:
            return text
        return text

    result: dict[str, Any] = {}
    for field in fields:
        while True:
            raw_value = (
                prompt.ask_hidden(field.prompt, allow_empty=field.optional)
                if field.secret
                else prompt.ask(field.prompt, allow_empty=field.optional)
            )
            try:
                result[field.name] = convert_value(field, raw_value)
                break
            except ValueError as exc:
                typer.echo(str(exc))
    return result


def _select_platform_slug(
    prompt: TyperPrompt,
    records: Sequence[PlatformRecord],
    *,
    question: str = "Platform slug",
) -> str:
    if not records:
        raise ValueError("No platforms available.")
    readable = ", ".join(f"{record.slug} ({record.name})" for record in records)
    while True:
        candidate = prompt.ask(
            f"{question} ({readable})",
            allow_empty=False,
        ).strip().lower()
        for record in records:
            if record.slug == candidate:
                return candidate
        typer.echo(f"Unsupported platform '{candidate}'. Supported values: {readable or '<none>'}.")


def _build_manager(prompt: TyperPrompt) -> AccountService:
    platform_store = PlatformRepository(DB_PATH)
    repository = AccountRepository(DB_PATH)
    return AccountService(repository, platform_store, _get_platform_registry(), prompt, SESSION_DIR)


def _build_group_service() -> GroupService:
    platform_store = PlatformRepository(DB_PATH)
    repository = GroupRepository(DB_PATH)
    return GroupService(repository, platform_store, _get_platform_registry())


def _validate_slug(value: str, *, label: str) -> str:
    if not SLUG_PATTERN.fullmatch(value):
        raise typer.BadParameter(
            f"{label} must start with a letter and contain only letters, digits, '-' or '_' characters."
        )
    return value


@platform_app.command("list")
def platform_list() -> None:
    repository = PlatformRepository(DB_PATH)
    records = repository.list()
    if not records:
        typer.echo("No platforms stored yet.")
        raise typer.Exit(code=0)

    headers = ("Key", "Slug", "Name")
    widths = [len(header) for header in headers]
    rows: list[tuple[str, str, str]] = []
    for record in records:
        row = (record.key, record.slug, record.name)
        rows.append(row)
        for idx, cell in enumerate(row):
            widths[idx] = max(widths[idx], len(cell))

    def border() -> str:
        segments = ["-" * (width + 2) for width in widths]
        return f"+{'+'.join(segments)}+"

    def render(values: tuple[str, str, str]) -> str:
        cells = [f"{value:<{widths[idx]}}" for idx, value in enumerate(values)]
        return f"| {' | '.join(cells)} |"

    boundary = border()
    typer.echo(boundary)
    typer.echo(render(headers))
    typer.echo(boundary)
    for row in rows:
        typer.echo(render(row))
    typer.echo(boundary)


@account_app.command("add")
def account_add() -> None:
    prompt = TyperPrompt()
    manager = _build_manager(prompt)

    account_slug = _validate_slug(prompt.ask("Account slug", allow_empty=False).strip(), label="Account slug")

    supported_records = manager.supported_platform_records()
    if not supported_records:
        typer.echo("No messaging platforms configured. Please seed the database first.")
        raise typer.Exit(code=1)

    platform_slug = _select_platform_slug(prompt, supported_records)
    platform_record = next(record for record in supported_records if record.slug == platform_slug)
    platform_service = _get_platform_registry().get(platform_record.key)
    input_spec = manager.account_input_spec(platform_slug)
    platform_inputs = _collect_inputs(prompt, input_spec)

    session_input: str = ""
    if platform_service.uses_session_file():
        session_input = prompt.ask(
            "Custom session path (leave empty to use the default)",
            allow_empty=True,
        ).strip()
    description_input = prompt.ask(
        "Description (optional)",
        allow_empty=True,
    ).strip()

    try:
        record = manager.add_account(
            slug=account_slug,
            platform_slug=platform_slug,
            session=session_input or None,
            description=description_input or None,
            platform_inputs=platform_inputs,
        )
    except ValueError as exc:
        typer.echo(str(exc))
        raise typer.Exit(code=1) from exc

    presentation = manager.describe_account(record)
    platform_label = f"{record.platform_slug} ({record.platform_name})"
    typer.echo(f"Stored account '{record.slug}' for platform '{platform_label}'.")
    typer.echo(f"  ID: {presentation.external_id or '-'}")
    typer.echo(f"  Link: {presentation.link or '-'}")
    session_path_value = presentation.session_path or "-"
    typer.echo(f"  Session file: {session_path_value}")


@account_app.command("list")
def account_list() -> None:
    prompt = TyperPrompt()
    manager = _build_manager(prompt)

    records = manager.list_accounts()
    if not records:
        typer.echo("No accounts stored yet.")
        raise typer.Exit(code=0)

    headers = ("Slug", "Platform", "Link", "Phone", "Added", "Description")
    rows = []
    for record in records:
        presentation = manager.describe_account(record)
        rows.append(
            (
                record.slug,
                record.platform_slug,
                presentation.link or "-",
                presentation.phone or "-",
                record.added_at.strftime("%Y-%m-%d %H:%M"),
                record.description or "-",
            )
        )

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
    slug: str = typer.Argument(..., help="Account slug to remove."),
    delete_session: bool = typer.Option(
        False,
        "--delete-session",
        help="Also delete the session file from disk.",
    ),
) -> None:
    prompt = TyperPrompt()
    manager = _build_manager(prompt)

    clean_slug = _validate_slug(slug.strip(), label="Account slug")
    record = manager.remove_account(clean_slug)
    if not record:
        typer.echo(f"Account '{slug}' not found.")
        raise typer.Exit(code=1)

    if delete_session:
        runtime = manager.account_runtime(record)
        session_path = runtime.session_path
        if not session_path:
            typer.echo("Session file path is not set, nothing to delete.")
        else:
            try:
                session_path.unlink()
                typer.echo(f"Deleted session file {session_path}.")
            except FileNotFoundError:
                typer.echo(f"Session file {session_path} not found, nothing to delete.")
            except PermissionError:
                typer.echo(f"Could not delete session file {session_path} (permission denied).")

    typer.echo(f"Removed account '{record.slug}'.")


@message_app.command("send")
def message_send(
    account: str = typer.Option(..., "--account", "-a", help="Account slug used during account add."),
    peer: Optional[str] = typer.Option(None, "--peer", "-p", help="Username, @handle, or chat ID."),
    group: Optional[str] = typer.Option(None, "--group", "-g", help="Group slug stored in the registry."),
    message: Optional[str] = typer.Option(None, "--message", "-m", help="Text to send."),
    message_file: Optional[Path] = typer.Option(
        None,
        "--message-file",
        help="Optional text file containing the message body.",
    ),
    photo: Optional[Path] = typer.Option(
        None,
        "--photo",
        help="Optional path to a photo to attach.",
    ),
) -> None:
    prompt = TyperPrompt()
    manager = _build_manager(prompt)
    group_service = _build_group_service()

    account_slug = _validate_slug(account.strip(), label="Account slug")

    if bool(peer) == bool(group):
        raise typer.BadParameter("Provide either --peer or --group (exactly one).")

    if group:
        group_slug = _validate_slug(group.strip(), label="Group slug")
        try:
            peer_value = group_service.resolve_peer(group_slug)
        except ValueError as exc:
            typer.echo(str(exc))
            raise typer.Exit(code=1) from exc
    else:
        peer_value = peer.strip() if peer else ""
        if not peer_value:
            raise typer.BadParameter("Peer value is required when --peer is used.")

    payload = message
    if message_file:
        payload = message_file.read_text(encoding="utf-8").strip()
    if not payload:
        payload = prompt.ask("Message text", allow_empty=False)
    payload = render_spintax(payload)

    photo_path: Optional[Path] = None
    if photo:
        photo_path = photo.expanduser()
        if not photo_path.is_absolute():
            photo_path = photo_path.resolve()
        if not photo_path.exists():
            typer.echo(f"Photo '{photo_path}' not found.")
            raise typer.Exit(code=1)

    try:
        manager.send_text_message(account_slug, peer_value, payload, photo=photo_path)
    except ValueError as exc:
        typer.echo(str(exc))
        raise typer.Exit(code=1) from exc

    typer.echo("Message sent.")


@group_app.command("add")
def group_add() -> None:
    prompt = TyperPrompt()
    service = _build_group_service()

    clean_slug = _validate_slug(prompt.ask("Group slug", allow_empty=False).strip(), label="Group slug")

    supported_records = service.supported_platform_records()
    if not supported_records:
        typer.echo("No platforms with group support are configured. Please seed the database first.")
        raise typer.Exit(code=1)

    platform_slug = _select_platform_slug(prompt, supported_records)
    try:
        input_spec = service.group_input_spec(platform_slug)
    except ValueError as exc:
        typer.echo(str(exc))
        raise typer.Exit(code=1) from exc

    platform_inputs = _collect_inputs(prompt, input_spec)
    description_raw = prompt.ask("Description (optional, leave empty to skip)", allow_empty=True).strip()

    try:
        record = service.add_group(
            slug=clean_slug,
            platform_slug=platform_slug,
            description=description_raw or None,
            platform_inputs=platform_inputs,
        )
    except ValueError as exc:
        typer.echo(str(exc))
        raise typer.Exit(code=1) from exc

    presentation = service.describe_group(record)
    link_value = presentation.link or "-"
    typer.echo(f"Stored group '{record.slug}' with link {link_value}.")


@group_app.command("list")
def group_list() -> None:
    service = _build_group_service()
    records = service.list_groups()
    if not records:
        typer.echo("No groups stored yet.")
        raise typer.Exit(code=0)

    headers = ("Slug", "Platform", "Link", "Added", "Description")
    rows = []
    for record in records:
        presentation = service.describe_group(record)
        platform_link = presentation.link or "-"
        rows.append(
            (
                record.slug,
                record.platform_slug,
                platform_link,
                record.added_at.strftime("%Y-%m-%d %H:%M"),
                record.description or "-",
            )
        )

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


@group_app.command("remove")
def group_remove(
    slug: str = typer.Argument(..., help="Group slug to delete."),
) -> None:
    service = _build_group_service()
    clean_slug = _validate_slug(slug.strip(), label="Group slug")
    record = service.remove_group(clean_slug)
    if not record:
        typer.echo(f"Group '{slug}' not found.")
        raise typer.Exit(code=1)

    typer.echo(f"Removed group '{record.slug}'.")


@campaign_app.command("run")
def campaign_run(
    slug: str = typer.Option(..., "--slug", "-s", help="Campaign slug to run."),
    config: Path = typer.Option(Path("data/campaigns.json"), "--config", "-c", help="Path to campaigns config."),
) -> None:
    loader = CampaignLoader(config)
    try:
        campaign = loader.load(slug)
    except CampaignConfigError as exc:
        typer.echo(str(exc))
        raise typer.Exit(code=1)

    prompt = TyperPrompt()
    account_service = _build_manager(prompt)
    group_service = _build_group_service()
    context = CampaignContext(
        account_service=account_service,
        group_service=group_service,
        info_logger=lambda message: typer.secho(message, fg="bright_blue"),
        error_logger=lambda message: typer.secho(message, fg="red"),
    )
    runner = CampaignRunner(context)

    typer.echo(f"Running campaign '{campaign.slug}' ({campaign.title}). Press Ctrl+C to stop.")
    try:
        asyncio.run(runner.run(campaign))
    except KeyboardInterrupt:
        typer.echo("Campaign interrupted by user.")

def run() -> None:
    app()


if __name__ == "__main__":
    run()

