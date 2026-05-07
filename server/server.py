"""lessons-mcp: MCP server for storing and searching lessons learned."""

import os
import sys
import sqlite3
import re

VERSION = "1.0.0"
DB_PATH = os.path.expanduser("~/.claude/lessons.db")

SEED_LESSON = {
    "category": "process",
    "title": "Lessons system initialized",
    "body": (
        "This database stores lessons learned. Tags help with filtering. "
        "Use suggest_metadata to preview existing categories before writing."
    ),
    "tags": "bootstrap",
}

DEFAULT_CATEGORIES = [
    "python", "javascript", "typescript", "git", "docker", "ci-cd",
    "architecture", "api-design", "database", "testing", "debugging",
    "async", "performance", "llm", "prompt-engineering", "process",
]


def _has_chinese(text: str) -> bool:
    """Check if text contains Chinese characters."""
    return any("一" <= c <= "鿏" for c in text)


def _title_similarity(a: str, b: str) -> float:
    """Jaccard similarity on word sets."""
    words_a = set(re.findall(r"\w+", a.lower()))
    words_b = set(re.findall(r"\w+", b.lower()))
    if not words_a or not words_b:
        return 0.0
    return len(words_a & words_b) / len(words_a | words_b)


def get_db() -> sqlite3.Connection:
    """Get a connection to the lessons database, initializing if needed."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    init_db(conn)
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    """Create tables, FTS index, and seed if empty."""
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS lessons (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at  TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at  TEXT NOT NULL DEFAULT (datetime('now')),
            category    TEXT NOT NULL,
            title       TEXT NOT NULL,
            body        TEXT NOT NULL,
            tags        TEXT NOT NULL DEFAULT ''
        );

        CREATE VIRTUAL TABLE IF NOT EXISTS lessons_fts USING fts5(
            title, body, tags, category,
            content='lessons',
            tokenize='unicode61'
        );

        CREATE TRIGGER IF NOT EXISTS lessons_ai AFTER INSERT ON lessons
        BEGIN
            INSERT INTO lessons_fts(rowid, title, body, tags, category)
            VALUES (new.rowid, new.title, new.body, new.tags, new.category);
        END;

        CREATE TRIGGER IF NOT EXISTS lessons_ad AFTER DELETE ON lessons
        BEGIN
            INSERT INTO lessons_fts(lessons_fts, rowid, title, body, tags, category)
            VALUES ('delete', old.rowid, old.title, old.body, old.tags, old.category);
        END;

        CREATE TRIGGER IF NOT EXISTS lessons_au AFTER UPDATE ON lessons
        BEGIN
            INSERT INTO lessons_fts(lessons_fts, rowid, title, body, tags, category)
            VALUES ('delete', old.rowid, old.title, old.body, old.tags, old.category);
            INSERT INTO lessons_fts(rowid, title, body, tags, category)
            VALUES (new.rowid, new.title, new.body, new.tags, new.category);
        END;
    """)

    # Seed lesson on first run
    count = conn.execute("SELECT COUNT(*) FROM lessons").fetchone()[0]
    if count == 0:
        conn.execute(
            "INSERT INTO lessons (category, title, body, tags) VALUES (?, ?, ?, ?)",
            (SEED_LESSON["category"], SEED_LESSON["title"], SEED_LESSON["body"], SEED_LESSON["tags"]),
        )
        conn.commit()
