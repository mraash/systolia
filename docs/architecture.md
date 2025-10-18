## Architecture Overview

The project is organised as a layered monorepo under `src/app/` so that domain logic stays independent from delivery mechanisms (CLI today, web or background workers later).

### Layer map

| Layer        | Location        | Responsibility                                                     | Depends on                          |
| ------------ | --------------- | ------------------------------------------------------------------ | ----------------------------------- |
| Domain       | `domain/`       | Dataclasses / value objects (`AccountRecord`, etc.).               | none                                |
| Repositories | `repositories/` | Persistence adapters (SQLite for accounts).                        | Domain                              |
| Platforms    | `platforms/`    | Integrations with external services (Telegram via Telethon).       | Domain, Services (prompt interface) |
| Services     | `services/`     | Application use-cases (`AccountService`) orchestrating components. | Domain, Repositories, Platforms     |
| CLI          | `cli/`          | User-facing interface (Typer commands, prompt implementation).     | Services, Platforms                 |

`settings.py` exposes shared constants (database and session paths). `main.py` is a thin entry point that prepends `src/` to `sys.path` and hands off to the CLI.

### Execution flow (`account add`)

1. CLI запрашивает у платформы схему входных полей, собирает slug и требуемые параметры (API ID, токены и т.д.), пользуясь `TyperPrompt`.
2. `AccountService.add_account` резолвит путь до сессии, просит платформу построить runtime и инициирует авторизацию через адаптер.
3. `TelegramPlatformService.authorize` выполняет логин в Telethon, используя `PromptSession` для кодов/пароля, и возвращает профиль.
4. Платформенный адаптер собирает `platform_data` и возвращает сериализуемый payload, который кладётся в репозиторий вместе с общими полями.
5. CLI prints a summary; the Telethon session file lands in `sessions/<platform>/<slug>.session`.

### Execution flow (`message send`)

1. CLI command collects the account slug, target peer, and message text (inline, from file, or via prompt).
2. `AccountService.send_text_message` загружает запись, просит платформу восстановить runtime (credentials, session path, phone) и передаёт его адаптеру.
3. `TelegramPlatformService.send_text` reuses the shared Telethon client context, ensures the session is authorised, and sends the message to the peer.

### Execution flow (`group add`)

1. CLI command gathers a slug and link, optionally accepting display metadata and description.
2. Платформа упаковывает данные группы (ссылку, заголовок) и возвращает payload, который `GroupService` сохраняет в хранилище.
3. Listing/removal commands reuse the service to query/delete entries, outputting a tabular view in the CLI.

### Execution flow (`campaign run`)

1. CLI command reads JSON config (по умолчанию `data/campaigns.json`) и выбирает нужную кампанию (плоский список событий).
2. `CampaignRunner` проходит события последовательно: ждет `delay_seconds`, резолвит получателя (явный `peer` либо slug группы через `GroupService`) и вызывает `AccountService.send_text_message_async`.
3. Если `is_infinite = true`, после завершения всех событий раннер делает паузу `pause_seconds` и повторяет цикл; иначе кампания завершается.

Каждое событие содержит блок `message` с текстом и опциональным `photo_path`. Текст поддерживает спинтакс-выражения вида `Привет{ всем| друзьям}`; при выполнении выбирается случайный вариант.

К каждому событию привязан блок `message` (текст + опциональный `photo_path`). Текст поддерживает простые вариации в формате спинтакса, например `Привет{ всем| друзьям}`., после завершения всех событий раннер делает паузу `pause_seconds` и повторяет цикл; иначе кампания завершается.

### Storage

- SQLite database lives at `data/app.db`; schema creation runs automatically when the repositories initialise.
- Session files are placed inside `sessions/` (ignored by version control).

### Extension points

- **Platforms**: implement `PlatformInterface`, register a concrete service (e.g., `TelegramPlatformService`) in `platforms/registry.py`, and the CLI instantly supports the new provider.
- **Data domains**: add domain models + repository tables for statistics, campaigns state, etc.; reuse services to orchestrate them.
- **Interfaces**: build additional entry points (REST API, scheduler) that reuse `AccountService` and supply their own `PromptSession` implementation (maybe non-interactive).

### Rationale

The structure isolates third-party concerns (Telethon) behind a platform abstraction, keeps persistence and sessions in predictable places, and allows scaling to multiple interfaces without rewriting domain code.
