import sqlite3
import hashlib
from collections.abc import Mapping
from contextlib import contextmanager
from datetime import datetime, timezone
from config import DB_PATH


def init_db():
    with get_db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS client_settings (
                id TEXT PRIMARY KEY,
                theme TEXT DEFAULT 'catppuccin-mocha',
                accent TEXT DEFAULT 'green',
                language TEXT DEFAULT 'auto',
                ui_font TEXT DEFAULT 'geist',
                filename_font TEXT DEFAULT 'inter',
                view_mode TEXT DEFAULT 'list',
                sort_by TEXT DEFAULT 'name',
                sort_order TEXT DEFAULT 'asc',
                created_at TEXT,
                updated_at TEXT
            );
        """)
        conn.commit()


@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def client_fingerprint(ip: str, user_agent: str) -> str:
    raw = f"{ip}::{user_agent}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def get_settings(client_id: str) -> dict:
    with get_db() as conn:
        # INSERT OR IGNORE не даёт двум первым параллельным запросам одного
        # клиента столкнуться на PRIMARY KEY.
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """INSERT OR IGNORE INTO client_settings
               (id, created_at, updated_at) VALUES (?, ?, ?)""",
            (client_id, now, now),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM client_settings WHERE id = ?", (client_id,)
        ).fetchone()
        return dict(row)


def update_settings(client_id: str, data: dict) -> dict:
    allowed = {
        "theme", "accent", "language", "ui_font",
        "filename_font", "view_mode", "sort_by", "sort_order"
    }
    valid_values = {
        "theme": {
            "catppuccin-mocha", "catppuccin-macchiato", "catppuccin-frappe",
            "catppuccin-latte", "nord-dark", "nord-light", "dracula",
            "gruvbox-dark",
        },
        "accent": {
            "green", "mauve", "blue", "pink", "peach", "teal", "lavender",
            "sapphire", "flamingo", "yellow", "rosewater", "maroon", "frost",
            "purple", "orange", "red", "cyan", "aqua",
        },
        "language": {"auto", "ru", "en"},
        "ui_font": {"geist", "inter", "manrope"},
        "filename_font": {"geist", "inter", "manrope", "fira"},
        "view_mode": {"list", "grid"},
        "sort_by": {"name", "size", "modified", "kind"},
        "sort_order": {"asc", "desc"},
    }
    if not isinstance(data, Mapping):
        return get_settings(client_id)

    # SQLite не умеет сохранять списки и объекты. Ограничиваем значения
    # строками и поддерживаемыми вариантами, чтобы некорректный публичный
    # POST не ломал интерфейс и не давал 500.
    updates = {
        key: value for key, value in data.items()
        if key in allowed
        and isinstance(value, str)
        and value in valid_values[key]
    }
    if not updates:
        return get_settings(client_id)

    with get_db() as conn:
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """INSERT OR IGNORE INTO client_settings
               (id, created_at, updated_at) VALUES (?, ?, ?)""",
            (client_id, now, now),
        )
        set_clause = ", ".join(f"{key} = ?" for key in updates)
        values = list(updates.values()) + [now, client_id]
        conn.execute(
            f"UPDATE client_settings SET {set_clause}, updated_at = ? WHERE id = ?",
            values,
        )
        conn.commit()
    return get_settings(client_id)
