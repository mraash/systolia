from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from app.domain.accounts import AccountCreate, AccountRecord
from app.repositories.platforms import ensure_platform_schema


ACCOUNT_TABLE_DEFINITION = """
CREATE TABLE accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    platform_id INTEGER NOT NULL REFERENCES platforms(id),
    description TEXT,
    platform_data TEXT NOT NULL,
    added_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

ACCOUNT_SCHEMA = ACCOUNT_TABLE_DEFINITION.replace("CREATE TABLE accounts", "CREATE TABLE IF NOT EXISTS accounts")

ACCOUNT_SELECT = """
SELECT
    accounts.id,
    accounts.slug,
    accounts.platform_id,
    accounts.description,
    accounts.platform_data,
    accounts.added_at,
    platforms.key AS platform_key,
    platforms.slug AS platform_slug,
    platforms.name AS platform_name
FROM accounts
JOIN platforms ON platforms.id = accounts.platform_id
"""


class AccountRepository:
    """Persistence layer for account records."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _ensure_schema(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            ensure_platform_schema(conn)
            self._ensure_accounts_table(conn)

    def _ensure_accounts_table(self, conn: sqlite3.Connection) -> None:
        info = conn.execute("PRAGMA table_info(accounts)").fetchall()
        if not info:
            conn.executescript(ACCOUNT_SCHEMA)
            return

        column_names = {row["name"] for row in info}
        if "platform_id" in column_names:
            return

        conn.executescript("ALTER TABLE accounts RENAME TO accounts_old;")
        conn.executescript(ACCOUNT_TABLE_DEFINITION)
        conn.executescript(
            """
            INSERT INTO accounts (id, slug, platform_id, description, platform_data, added_at)
            SELECT
                old.id,
                old.slug,
                platforms.id,
                old.description,
                old.platform_data,
                old.added_at
            FROM accounts_old AS old
            JOIN platforms ON platforms.key = old.platform
            """
        )
        old_count = conn.execute("SELECT COUNT(*) FROM accounts_old").fetchone()[0]
        new_count = conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
        if int(new_count) != int(old_count):
            raise RuntimeError(
                "Unable to migrate accounts: missing platform mappings in 'platforms' table."
            )
        conn.executescript("DROP TABLE accounts_old;")
        conn.execute(
            """
            UPDATE sqlite_sequence
            SET seq = (SELECT COALESCE(MAX(id), 0) FROM accounts)
            WHERE name = 'accounts'
            """
        )

    def add(self, payload: AccountCreate) -> AccountRecord:
        try:
            with self._connect() as conn:
                cursor = conn.execute(
                    """
                    INSERT INTO accounts (
                        slug, platform_id, description, platform_data
                    )
                    VALUES (:slug, :platform_id, :description, :platform_data)
                    """,
                    {
                        "slug": payload.slug,
                        "platform_id": payload.platform_id,
                        "description": payload.description,
                        "platform_data": json.dumps(payload.platform_data, ensure_ascii=False),
                    },
                )
                account_id = cursor.lastrowid
                row = conn.execute(
                    f"{ACCOUNT_SELECT} WHERE accounts.id = ?",
                    (account_id,),
                ).fetchone()
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"Account '{payload.slug}' already exists.") from exc

        return self._row_to_record(row)

    def get_by_slug(self, slug: str) -> Optional[AccountRecord]:
        with self._connect() as conn:
            row = conn.execute(
                f"{ACCOUNT_SELECT} WHERE accounts.slug = ?",
                (slug,),
            ).fetchone()
        return self._row_to_record(row) if row else None

    def list_accounts(self) -> List[AccountRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                f"{ACCOUNT_SELECT} ORDER BY accounts.added_at DESC"
            ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def remove(self, slug: str) -> Optional[AccountRecord]:
        with self._connect() as conn:
            row = conn.execute(
                f"{ACCOUNT_SELECT} WHERE accounts.slug = ?",
                (slug,),
            ).fetchone()
            if not row:
                return None
            conn.execute("DELETE FROM accounts WHERE slug = ?", (slug,))
        return self._row_to_record(row)

    def _row_to_record(self, row: sqlite3.Row) -> AccountRecord:
        added_at = datetime.fromisoformat(row["added_at"])
        platform_data = json.loads(row["platform_data"]) if row["platform_data"] else {}
        return AccountRecord(
            id=int(row["id"]),
            slug=str(row["slug"]),
            platform_id=int(row["platform_id"]),
            platform_key=str(row["platform_key"]),
            platform_slug=str(row["platform_slug"]),
            platform_name=str(row["platform_name"]),
            description=row["description"],
            platform_data=platform_data,
            added_at=added_at,
        )
