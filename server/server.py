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
    return any("一" <= c <= "鿿" for c in text)


def _title_similarity(a: str, b: str) -> float:
    """Jaccard similarity on word sets."""
    words_a = set(re.findall(r"\w+", a.lower()))
    words_b = set(re.findall(r"\w+", b.lower()))
    if not words_a or not words_b:
        return 0.0
    return len(words_a & words_b) / len(words_a | words_b)


def list_categories(conn: sqlite3.Connection) -> list[dict]:
    """Return all categories with lesson count and recent tags (up to 5)."""
    rows = conn.execute("""
        SELECT category, COUNT(*) as count
        FROM lessons
        GROUP BY category
        ORDER BY count DESC
    """).fetchall()

    result = []
    for row in rows:
        recent = conn.execute("""
            SELECT tags FROM lessons
            WHERE category = ? AND tags != ''
            ORDER BY created_at DESC
            LIMIT 10
        """, (row["category"],)).fetchall()

        tag_set: set[str] = set()
        for r in recent:
            for t in r["tags"].split(","):
                t = t.strip()
                if t:
                    tag_set.add(t)

        result.append({
            "name": row["category"],
            "count": row["count"],
            "recent_tags": sorted(list(tag_set))[:5],
        })

    return result


def list_tags(conn: sqlite3.Connection, category: str) -> list[dict]:
    """Return tags with usage count for a category."""
    rows = conn.execute("""
        SELECT tags FROM lessons
        WHERE category = ?
    """, (category,)).fetchall()

    tag_count: dict[str, int] = {}
    for row in rows:
        for t in row["tags"].split(","):
            t = t.strip()
            if t:
                tag_count[t] = tag_count.get(t, 0) + 1

    return sorted(
        [{"tag": k, "count": v} for k, v in tag_count.items()],
        key=lambda x: -x["count"],
    )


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


def record_lesson(
    conn: sqlite3.Connection,
    category: str,
    title: str,
    body: str,
    tags: list[str],
) -> dict:
    """Insert a lesson with duplicate detection and consistency feedback."""

    # Duplicate check: token-level FTS5 search + Jaccard similarity
    tokens = re.findall(r"\w+", title.lower())
    if tokens:
        fts_query = " OR ".join(tokens)
        dup_check = conn.execute(
            "SELECT rowid, title FROM lessons_fts WHERE lessons_fts MATCH ? LIMIT 5",
            (fts_query,),
        ).fetchall()

        for dup in dup_check:
            if _title_similarity(title, dup["title"]) > 0.5 and dup["rowid"] != 1:
                return {
                    "duplicate": True,
                    "similar_lesson": {"id": dup["rowid"], "title": dup["title"]},
                    "note": (
                        f"Similar lesson exists (id={dup['rowid']}: \"{dup['title']}\"). "
                        "If this is a new lesson, use a more specific title."
                    ),
                }

    tags_str = ",".join(tags)
    conn.execute(
        "INSERT INTO lessons (category, title, body, tags) VALUES (?, ?, ?, ?)",
        (category, title, body, tags_str),
    )
    conn.commit()
    lesson_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

    # Build note about tag consistency
    note_parts = []
    for tag in tags:
        existing = conn.execute(
            "SELECT COUNT(*) as cnt FROM lessons_fts WHERE lessons_fts MATCH ?",
            (f'"{tag}"',),
        ).fetchone()["cnt"]
        if existing <= 1:
            note_parts.append(f"New tag '{tag}' created")

    if note_parts:
        note = "; ".join(note_parts) + ". Consider reusing existing tags for better cross-search."
    else:
        note = "Lesson recorded. All tags are established."

    return {"id": lesson_id, "duplicate": False, "note": note}
