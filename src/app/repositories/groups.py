from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from app.domain.groups import GroupCreate, GroupRecord
from app.repositories.platforms import ensure_platform_schema


GROUP_TABLE_DEFINITION = """
CREATE TABLE groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    platform_id INTEGER NOT NULL REFERENCES platforms(id),
    description TEXT,
    platform_data TEXT NOT NULL,
    added_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

GROUP_SCHEMA = GROUP_TABLE_DEFINITION.replace("CREATE TABLE groups", "CREATE TABLE IF NOT EXISTS groups")

GROUP_SELECT = """
SELECT
    groups.id,
    groups.slug,
    groups.platform_id,
    groups.description,
    groups.platform_data,
    groups.added_at,
    platforms.key AS platform_key,
    platforms.slug AS platform_slug,
    platforms.name AS platform_name
FROM groups
JOIN platforms ON platforms.id = groups.platform_id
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
            ensure_platform_schema(conn)
            self._ensure_groups_table(conn)

    def _ensure_groups_table(self, conn: sqlite3.Connection) -> None:
        info = conn.execute("PRAGMA table_info(groups)").fetchall()
        if not info:
            conn.executescript(GROUP_SCHEMA)
            return

        column_names = {row["name"] for row in info}
        if "platform_id" in column_names:
            return

        conn.executescript("ALTER TABLE groups RENAME TO groups_old;")
        conn.executescript(GROUP_TABLE_DEFINITION)
        conn.executescript(
            """
            INSERT INTO groups (id, slug, platform_id, description, platform_data, added_at)
            SELECT
                old.id,
                old.slug,
                platforms.id,
                old.description,
                old.platform_data,
                old.added_at
            FROM groups_old AS old
            JOIN platforms ON platforms.key = old.platform
            """
        )
        old_count = conn.execute("SELECT COUNT(*) FROM groups_old").fetchone()[0]
        new_count = conn.execute("SELECT COUNT(*) FROM groups").fetchone()[0]
        if int(new_count) != int(old_count):
            raise RuntimeError(
                "Unable to migrate groups: missing platform mappings in 'platforms' table."
            )
        conn.executescript("DROP TABLE groups_old;")
        conn.execute(
            """
            UPDATE sqlite_sequence
            SET seq = (SELECT COALESCE(MAX(id), 0) FROM groups)
            WHERE name = 'groups'
            """
        )

    def add(self, payload: GroupCreate) -> GroupRecord:
        try:
            with self._connect() as conn:
                cursor = conn.execute(
                    """
                    INSERT INTO groups (slug, platform_id, description, platform_data)
                    VALUES (:slug, :platform_id, :description, :platform_data)
                    """,
                    {
                        "slug": payload.slug,
                        "platform_id": payload.platform_id,
                        "description": payload.description,
                        "platform_data": json.dumps(payload.platform_data, ensure_ascii=False),
                    },
                )
                group_id = cursor.lastrowid
                row = conn.execute(
                    f"{GROUP_SELECT} WHERE groups.id = ?",
                    (group_id,),
                ).fetchone()
        except sqlite3.IntegrityError as exc:
            raise ValueError("Group with the same slug already exists.") from exc

        return self._row_to_record(row)

    def list(self) -> List[GroupRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                f"{GROUP_SELECT} ORDER BY groups.added_at DESC"
            ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def remove(self, slug: str) -> Optional[GroupRecord]:
        with self._connect() as conn:
            row = conn.execute(
                f"{GROUP_SELECT} WHERE groups.slug = ?",
                (slug,),
            ).fetchone()
            if not row:
                return None
            conn.execute("DELETE FROM groups WHERE slug = ?", (slug,))
        return self._row_to_record(row)

    def get_by_slug(self, slug: str) -> Optional[GroupRecord]:
        with self._connect() as conn:
            row = conn.execute(
                f"{GROUP_SELECT} WHERE groups.slug = ?",
                (slug,),
            ).fetchone()
        return self._row_to_record(row) if row else None

    def _row_to_record(self, row: sqlite3.Row) -> GroupRecord:
        return GroupRecord(
            id=int(row["id"]),
            slug=str(row["slug"]),
            platform_id=int(row["platform_id"]),
            platform_key=str(row["platform_key"]),
            platform_slug=str(row["platform_slug"]),
            platform_name=str(row["platform_name"]),
            description=row["description"],
            platform_data=json.loads(row["platform_data"]) if row["platform_data"] else {},
            added_at=datetime.fromisoformat(row["added_at"]),
        )
