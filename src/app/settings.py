from __future__ import annotations

from pathlib import Path

DATA_DIR = Path("data")
DB_PATH = DATA_DIR / "app.db"
SESSION_DIR = Path("sessions")

__all__ = ["DATA_DIR", "DB_PATH", "SESSION_DIR"]
