from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from app.domain.accounts import AccountCreate, AccountRecord


SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    platform TEXT NOT NULL,
    description TEXT,
    platform_data TEXT NOT NULL,
    added_at TEXT NOT NULL DEFAULT (datetime('now'))
);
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
            conn.executescript(SCHEMA)

    def add(self, payload: AccountCreate) -> AccountRecord:
        try:
            with self._connect() as conn:
                cursor = conn.execute(
                    """
                    INSERT INTO accounts (
                        slug, platform, description, platform_data
                    )
                    VALUES (:slug, :platform, :description, :platform_data)
                    """,
                    {
                        "slug": payload.slug,
                        "platform": payload.platform,
                        "description": payload.description,
                        "platform_data": json.dumps(payload.platform_data, ensure_ascii=False),
                    },
                )
                account_id = cursor.lastrowid
                row = conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"Account '{payload.slug}' already exists.") from exc

        return self._row_to_record(row)

    def get_by_slug(self, slug: str) -> Optional[AccountRecord]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM accounts WHERE slug = ?", (slug,)).fetchone()
        return self._row_to_record(row) if row else None

    def list_accounts(self) -> List[AccountRecord]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM accounts ORDER BY added_at DESC").fetchall()
        return [self._row_to_record(row) for row in rows]

    def remove(self, slug: str) -> Optional[AccountRecord]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM accounts WHERE slug = ?", (slug,)).fetchone()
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
            platform=str(row["platform"]),
            description=row["description"],
            platform_data=platform_data,
            added_at=added_at,
        )
