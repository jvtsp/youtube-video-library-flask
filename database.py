"""
Database module for YouTube Clone LAN.
Provides SQLite persistence for video metadata and processing status.
"""

import sqlite3
import threading
from pathlib import Path
from typing import Optional
from contextlib import contextmanager
from datetime import datetime

# Database file location (same directory as app.py)
DB_PATH = Path(__file__).parent / "videos.db"

# Thread-local storage for connections
_local = threading.local()


@contextmanager
def get_connection():
    """Get a thread-safe database connection."""
    if not hasattr(_local, 'connection'):
        _local.connection = sqlite3.connect(str(DB_PATH), check_same_thread=False)
        _local.connection.row_factory = sqlite3.Row
    yield _local.connection


def init_db():
    """Initialize the database schema."""
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS videos (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                filename TEXT NOT NULL,
                path TEXT NOT NULL UNIQUE,
                size INTEGER NOT NULL,
                extension TEXT NOT NULL,
                thumbnail_status TEXT DEFAULT 'pending',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_thumbnail_status 
            ON videos(thumbnail_status)
        """)
        conn.commit()
    print("[DB] Database initialized")


def upsert_video(video: dict) -> None:
    """Insert or update a video record."""
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO videos (id, name, filename, path, size, extension, thumbnail_status)
            VALUES (?, ?, ?, ?, ?, ?, 'pending')
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                filename = excluded.filename,
                size = excluded.size,
                updated_at = CURRENT_TIMESTAMP
        """, (
            video["id"],
            video["name"],
            video["filename"],
            video["path"],
            video["size"],
            video["extension"],
        ))
        conn.commit()


def update_thumbnail_status(video_id: str, status: str) -> None:
    """Update the thumbnail processing status for a video."""
    with get_connection() as conn:
        conn.execute("""
            UPDATE videos 
            SET thumbnail_status = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (status, video_id))
        conn.commit()


def get_thumbnail_status(video_id: str) -> Optional[str]:
    """Get the thumbnail status for a video."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT thumbnail_status FROM videos WHERE id = ?", 
            (video_id,)
        ).fetchone()
        return row["thumbnail_status"] if row else None


def get_all_videos() -> list[dict]:
    """Get all videos from database."""
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT id, name, filename, path, size, extension, thumbnail_status
            FROM videos
            ORDER BY name
        """).fetchall()
        return [dict(row) for row in rows]


def get_pending_videos() -> list[dict]:
    """Get videos that need thumbnail generation."""
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT id, name, filename, path, size, extension
            FROM videos
            WHERE thumbnail_status = 'pending'
            ORDER BY name
        """).fetchall()
        return [dict(row) for row in rows]


def get_video_counts() -> tuple[int, int, int]:
    """Get total, pending, and completed video counts."""
    with get_connection() as conn:
        total = conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0]
        pending = conn.execute(
            "SELECT COUNT(*) FROM videos WHERE thumbnail_status IN ('pending', 'processing')"
        ).fetchone()[0]
        completed = conn.execute(
            "SELECT COUNT(*) FROM videos WHERE thumbnail_status = 'completed'"
        ).fetchone()[0]
        return total, pending, completed


def get_video_by_id(video_id: str) -> Optional[dict]:
    """Get a specific video by ID."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM videos WHERE id = ?",
            (video_id,)
        ).fetchone()
        return dict(row) if row else None


def remove_missing_videos(valid_ids: set[str]) -> int:
    """Remove videos from DB that no longer exist on disk."""
    with get_connection() as conn:
        cursor = conn.execute("SELECT id FROM videos")
        db_ids = {row["id"] for row in cursor.fetchall()}
        
        stale_ids = db_ids - valid_ids
        if stale_ids:
            placeholders = ",".join("?" * len(stale_ids))
            conn.execute(
                f"DELETE FROM videos WHERE id IN ({placeholders})",
                tuple(stale_ids)
            )
            conn.commit()
        
        return len(stale_ids)
