## Architecture Overview

The codebase under `src/app/` follows a layered structure so that transport-specific concerns (CLI today, other interfaces tomorrow) sit on top of reusable domain and service logic.

### Layer Map

| Layer        | Location        | Responsibility                                                                 | Depends on                          |
| ------------ | --------------- | ----------------------------------------------------------------------------- | ----------------------------------- |
| Domain       | `domain/`       | Immutable value objects (`AccountRecord`, `CampaignDefinition`, etc.).        | none                                |
| Repositories | `repositories/` | Persistence adapters (SQLite-backed stores for accounts, groups, platforms).  | Domain                              |
| Platforms    | `platforms/`    | Integrations with external messaging providers, exposed via a common contract.| Domain, Services (prompt interface) |
| Services     | `services/`     | Application use-cases orchestrating repositories and platforms.               | Domain, Repositories, Platforms     |
| CLI          | `cli/`          | Typer-based user interface, prompt helpers, command wiring.                   | Services, Platforms                 |

`settings.py` centralises shared paths (database, sessions). `main.py` prepends `src/` to `sys.path` and jumps into the CLI entrypoint.

### Platform Abstraction

- `PlatformInterface` defines the end-to-end contract for account and group management as well as message delivery. Key methods cover interactive input specs, runtime construction, authorisation, payload serialisation, presentation helpers, and `send_message`.
- Concrete adapters live in `platforms/implementations/`. Each class advertises its `key` and may override `supports_groups`, `group_input_spec`, and `build_group_payload_from_inputs` if the provider supports group metadata. Out of the box the registry wires Telegram (Telethon) and VKontakte (OAuth + REST API).
- `PlatformRegistry` instantiates and keeps platform services keyed by their identifiers. Anything that needs provider-specific behaviour receives the registry (e.g., `AccountService`, `GroupService`).

### Accounts (`account add`)

1. The CLI prompts for an account slug, platform slug, and platform-specific fields as defined by the selected implementation.
2. `AccountService.add_account` resolves the platform record from the repository, derives a session path, calls `platform.create_runtime`, and invokes `authorize` to obtain metadata.
3. The platform adapter serialises the runtime into `platform_data`; the repository persists a new `AccountRecord`.
4. CLI prints a summary (external id, link, session file path).

### Messaging (`message send`)

1. CLI gathers the account slug, target peer or group slug, the message text (inline or from a file), and optional photo path.
2. `AccountService.send_text_message_async` fetches the stored account, reconstructs a runtime via `platform.account_runtime`, then delegates to `platform.send_message`, reusing the shared `PromptSession` for interactive challenges (codes, passwords).

### Groups (`group add`)

1. CLI prompts for a group slug, platform slug, platform-specific fields (e.g., public link), and an optional description.
2. `GroupService.add_group` verifies the platform supports groups, lets the adapter build a serialisable payload, and persists it through `GroupRepository`.
3. Listing and removal commands call back into the service; presentations rely on the platform adapter to format provider-facing URLs.

### Campaigns (`campaign run`)

1. CLI reads campaign definitions from JSON (default `data/campaigns.json`) via `CampaignLoader`, validating slugs, delay values, and message payloads (including optional photo paths).
2. `CampaignRunner` iterates events, resolves peers directly or through `GroupService`, renders spintax text via `render_spintax`, and triggers `AccountService.send_text_message_async`. Infinite campaigns respect the configured pause before each new iteration.
3. Logging delegates to injected callbacks so different front-ends can control formatting.

### Storage

- SQLite database at `data/app.db`; schema creation for each repository runs automatically on initialisation.
- Session files stored under `sessions/<platform>/<slug>.session` (ignored by Git).
- Campaign assets (photos) reside alongside `assets/` as referenced in JSON configs.

### Extension Points

- **New platforms**: implement `PlatformInterface`, expose it in the registry, and add the platform record to the database. CLI flows automatically pick up the new platform through the registry-driven prompts.
- **Additional transports**: reuse services and prompt abstraction; swap in another `PromptSession` (e.g., non-interactive for automation).
- **New domains**: add domain dataclasses and repositories, then orchestrate them inside dedicated services.

### Rationale

The architecture isolates third-party SDKs behind a stable interface, keeps persistence logic out of business code, and enables interactive and automated interfaces to coexist. Repositories, services, and platform adapters remain reusable across different delivery mechanisms, minimising duplication when additional channels or user experiences are introduced.
