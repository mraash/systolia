from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable, List, Optional

from app.domain.platforms import PlatformRecord

SCHEMA = """
CREATE TABLE IF NOT EXISTS platforms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL UNIQUE,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL
);
"""

DEFAULT_PLATFORMS: Iterable[tuple[str, str, str]] = (
    ("telegram", "tg", "Telegram"),
    ("vkontakte", "vk", "VKontakte"),
)


def ensure_platform_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    for key, slug, name in DEFAULT_PLATFORMS:
        conn.execute(
            """
            INSERT OR IGNORE INTO platforms (key, slug, name)
            VALUES (:key, :slug, :name)
            """,
            {"key": key, "slug": slug, "name": name},
        )


class PlatformRepository:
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
            ensure_platform_schema(conn)

    def list(self) -> List[PlatformRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, key, slug, name FROM platforms ORDER BY id ASC"
            ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def get_by_slug(self, slug: str) -> Optional[PlatformRecord]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, key, slug, name FROM platforms WHERE slug = ?",
                (slug,),
            ).fetchone()
        return self._row_to_record(row) if row else None

    def get_by_key(self, key: str) -> Optional[PlatformRecord]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, key, slug, name FROM platforms WHERE key = ?",
                (key,),
            ).fetchone()
        return self._row_to_record(row) if row else None

    def get_by_id(self, platform_id: int) -> Optional[PlatformRecord]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, key, slug, name FROM platforms WHERE id = ?",
                (platform_id,),
            ).fetchone()
        return self._row_to_record(row) if row else None

    def _row_to_record(self, row: sqlite3.Row) -> PlatformRecord:
        return PlatformRecord(
            id=int(row["id"]),
            key=str(row["key"]),
            slug=str(row["slug"]),
            name=str(row["name"]),
        )
