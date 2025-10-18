from __future__ import annotations

import re
import asyncio
from pathlib import Path
from typing import Any, Optional

import typer

from app.cli.prompt import TyperPrompt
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

app = typer.Typer(help="Telegram outreach toolkit", context_settings=CONTEXT_SETTINGS)
account_app = typer.Typer(help="Manage messaging accounts", context_settings=CONTEXT_SETTINGS)
message_app = typer.Typer(help="Send messages to peers", context_settings=CONTEXT_SETTINGS)
group_app = typer.Typer(help="Manage registry of public groups", context_settings=CONTEXT_SETTINGS)
campaign_app = typer.Typer(help="Run and inspect campaigns", context_settings=CONTEXT_SETTINGS)
app.add_typer(account_app, name="account")
app.add_typer(message_app, name="message")
app.add_typer(group_app, name="group")
app.add_typer(campaign_app, name="campaign")

_PLATFORM_REGISTRY: PlatformRegistry | None = None


def _get_platform_registry() -> PlatformRegistry:
    global _PLATFORM_REGISTRY
    if _PLATFORM_REGISTRY is None:
        _PLATFORM_REGISTRY = create_default_registry()
    return _PLATFORM_REGISTRY

SLUG_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")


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


@account_app.command("add")
def account_add(
    slug: Optional[str] = typer.Option(
        None,
        "--slug",
        "-s",
        "--name",
        "-n",
        help="Unique slug for the account.",
    ),
    platform: str = typer.Option("tg", "--platform", "-p", help="Platform slug (default: tg)."),
    api_id: Optional[int] = typer.Option(None, "--api-id", help="Platform API id."),
    api_hash: Optional[str] = typer.Option(None, "--api-hash", help="Platform API hash."),
    session: Optional[str] = typer.Option(
        None,
        "--session",
        help="Custom path for session file (default: sessions/<platform>/<slug>.session).",
    ),
    phone: Optional[str] = typer.Option(None, "--phone", help="Phone number with country code (+7...)."),
    description: Optional[str] = typer.Option(None, "--description", "-d", help="Optional note about the account."),
) -> None:
    prompt = TyperPrompt()
    manager = _build_manager(prompt)

    if not slug:
        slug = prompt.ask("Account slug", allow_empty=False)
    account_slug = _validate_slug(slug.strip(), label="Account slug")

    platform_slug = platform.strip().lower()
    supported_records = manager.supported_platform_records()
    supported_slugs = [record.slug for record in supported_records]
    if platform_slug not in supported_slugs:
        readable = ", ".join(f"{record.slug} ({record.name})" for record in supported_records) or "<none>"
        raise typer.BadParameter(f"Unsupported platform '{platform_slug}'. Supported values: {readable}")

    input_spec = manager.account_input_spec(platform_slug)
    provided_inputs: dict[str, Any] = {}
    if api_id is not None:
        provided_inputs["api_id"] = api_id
    if api_hash is not None:
        provided_inputs["api_hash"] = api_hash
    if phone:
        provided_inputs["phone"] = phone.strip()

    def convert_value(field: AccountInputField, value: Any) -> Any:
        if value is None:
            return None
        target = field.cast
        if target is int:
            if isinstance(value, int):
                return value
            text = str(value).strip()
            if not text:
                if field.optional:
                    return None
                raise ValueError("Value is required.")
            return int(text)
        if target is str:
            if isinstance(value, str):
                text = value.strip()
            else:
                text = str(value).strip()
            if not text and field.optional:
                return None
            if not text and not field.optional:
                raise ValueError("Value is required.")
            return text
        return value

    def ask_for_field(field: AccountInputField) -> Any:
        while True:
            if field.cast is int and not field.optional:
                return prompt.ask_int(field.prompt)
            raw: Optional[str]
            if field.secret:
                raw = prompt.ask_hidden(field.prompt)
            else:
                raw = prompt.ask(field.prompt, allow_empty=field.optional)
            if raw is None:
                raw = ""
            raw = raw.strip()
            if not raw and field.optional:
                return None
            if not raw:
                typer.echo("Value is required.")
                continue
            try:
                return convert_value(field, raw)
            except ValueError as exc:
                typer.echo(str(exc))

    platform_inputs: dict[str, Any] = {}
    unused_inputs = set(provided_inputs.keys())
    for field in input_spec:
        value = provided_inputs.get(field.name)
        if value is None:
            value = ask_for_field(field)
        else:
            unused_inputs.discard(field.name)
            try:
                value = convert_value(field, value)
            except ValueError as exc:
                typer.echo(f"Invalid value for '{field.name}': {exc}")
                value = ask_for_field(field)
        platform_inputs[field.name] = value

    if unused_inputs:
        typer.echo(
            f"Warning: unused options for platform '{platform_slug}': "
            f"{', '.join(sorted(unused_inputs))}"
        )

    try:
        record = manager.add_account(
            slug=account_slug,
            platform_slug=platform_slug,
            session=session.strip() if session else None,
            description=description.strip() if description else None,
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
def group_add(
    slug: Optional[str] = typer.Option(None, "--slug", "-s", help="Unique slug for the group."),
    title: Optional[str] = typer.Option(None, "--title", "-t", help="Display title for the group."),
    link: Optional[str] = typer.Option(None, "--link", "-l", help="Public link (https://t.me/...)."),
    description: Optional[str] = typer.Option(None, "--description", "-d", help="Optional notes about the group."),
) -> None:
    prompt = TyperPrompt()
    service = _build_group_service()

    if not slug:
        slug = prompt.ask("Group slug", allow_empty=False)
    clean_slug = _validate_slug(slug.strip(), label="Group slug")

    group_title = title.strip() if title else None
    group_link = link.strip() if link else prompt.ask("Group link (https://t.me/...)",
                                                      allow_empty=False).strip()
    if not group_link.startswith("http"):
        raise typer.BadParameter("Group link must be a valid URL, e.g., https://t.me/example")

    try:
        record = service.add_group(
            slug=clean_slug,
            title=group_title,
            link=group_link,
            description=description.strip() if description else None,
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
