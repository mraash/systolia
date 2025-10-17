from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from app.domain.accounts import AccountCreate, AccountRecord


SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    platform TEXT NOT NULL,
    api_id INTEGER NOT NULL,
    api_hash TEXT NOT NULL,
    session_path TEXT NOT NULL,
    phone TEXT,
    external_id TEXT,
    username TEXT,
    full_name TEXT,
    description TEXT,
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
                        name, platform, api_id, api_hash,
                        session_path, phone, external_id, username,
                        full_name, description
                    )
                    VALUES (:name, :platform, :api_id, :api_hash,
                            :session_path, :phone, :external_id, :username,
                            :full_name, :description)
                    """,
                    {
                        "name": payload.name,
                        "platform": payload.platform,
                        "api_id": payload.api_id,
                        "api_hash": payload.api_hash,
                        "session_path": str(payload.session_path),
                        "phone": payload.phone,
                        "external_id": payload.external_id,
                        "username": payload.username,
                        "full_name": payload.full_name,
                        "description": payload.description,
                    },
                )
                account_id = cursor.lastrowid
                row = conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"Account '{payload.name}' already exists.") from exc

        return self._row_to_record(row)

    def get_by_name(self, name: str) -> Optional[AccountRecord]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM accounts WHERE name = ?", (name,)).fetchone()
        return self._row_to_record(row) if row else None

    def list_accounts(self) -> List[AccountRecord]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM accounts ORDER BY added_at DESC").fetchall()
        return [self._row_to_record(row) for row in rows]

    def remove(self, name: str) -> Optional[AccountRecord]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM accounts WHERE name = ?", (name,)).fetchone()
            if not row:
                return None
            conn.execute("DELETE FROM accounts WHERE name = ?", (name,))
        return self._row_to_record(row)

    def _row_to_record(self, row: sqlite3.Row) -> AccountRecord:
        added_at = datetime.fromisoformat(row["added_at"])
        return AccountRecord(
            id=int(row["id"]),
            name=str(row["name"]),
            platform=str(row["platform"]),
            api_id=int(row["api_id"]),
            api_hash=str(row["api_hash"]),
            session_path=Path(row["session_path"]),
            phone=row["phone"],
            external_id=row["external_id"],
            username=row["username"],
            full_name=row["full_name"],
            description=row["description"],
            added_at=added_at,
        )
