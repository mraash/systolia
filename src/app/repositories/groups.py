from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from app.domain.groups import GroupCreate, GroupRecord


SCHEMA = """
CREATE TABLE IF NOT EXISTS groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    platform TEXT NOT NULL,
    description TEXT,
    platform_data TEXT NOT NULL,
    added_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


class GroupRepository:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _ensure_schema(self) -> None:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    def add(self, payload: GroupCreate) -> GroupRecord:
        try:
            with self._connect() as conn:
                cursor = conn.execute(
                    """
                    INSERT INTO groups (slug, title, platform, description, platform_data)
                    VALUES (:slug, :title, :platform, :description, :platform_data)
                    """,
                    {
                        "slug": payload.slug,
                        "title": payload.title,
                        "platform": payload.platform,
                        "description": payload.description,
                        "platform_data": json.dumps(payload.platform_data, ensure_ascii=False),
                    },
                )
                group_id = cursor.lastrowid
                row = conn.execute("SELECT * FROM groups WHERE id = ?", (group_id,)).fetchone()
        except sqlite3.IntegrityError as exc:
            raise ValueError("Group with the same slug already exists.") from exc

        return self._row_to_record(row)

    def list(self) -> List[GroupRecord]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM groups ORDER BY added_at DESC").fetchall()
        return [self._row_to_record(row) for row in rows]

    def remove(self, slug: str) -> Optional[GroupRecord]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM groups WHERE slug = ?", (slug,)).fetchone()
            if not row:
                return None
            conn.execute("DELETE FROM groups WHERE slug = ?", (slug,))
        return self._row_to_record(row)

    def get_by_slug(self, slug: str) -> Optional[GroupRecord]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM groups WHERE slug = ?", (slug,)).fetchone()
        return self._row_to_record(row) if row else None

    def _row_to_record(self, row: sqlite3.Row) -> GroupRecord:
        return GroupRecord(
            id=int(row["id"]),
            slug=str(row["slug"]),
            title=str(row["title"]),
            platform=str(row["platform"]),
            description=row["description"],
            platform_data=json.loads(row["platform_data"]) if row["platform_data"] else {},
            added_at=datetime.fromisoformat(row["added_at"]),
        )
