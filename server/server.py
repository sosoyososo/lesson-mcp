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


def suggest_metadata(
    conn: sqlite3.Connection,
    title: str,
    body: str,
) -> dict:
    """Return landscape + suggested category/tag for a new lesson.

    Algorithm:
    1. FTS5 search title+body, top 3 matches
    2. If matches -> pick most common category + tags among matches
    3. If no match -> pick default category with fewest lessons
    """

    # Step 1: FTS5 on title + body for similarity (OR terms for broad matching)
    terms = re.findall(r"\w+", f"{title} {body}")
    if terms:
        fts_query = " OR ".join(terms)
        matches = conn.execute(
            "SELECT l.category, l.tags, l.title FROM lessons l "
            "JOIN lessons_fts ON l.id = lessons_fts.rowid "
            "WHERE l.id != 1 AND lessons_fts MATCH ? "
            "ORDER BY rank LIMIT 3",
            (fts_query,),
        ).fetchall()
    else:
        matches = []

    existing_categories = list_categories(conn)
    tags_by_category: dict[str, list[dict]] = {}
    for cat_info in existing_categories:
        tags_by_category[cat_info["name"]] = list_tags(conn, cat_info["name"])

    if matches:
        cat_counts: dict[str, int] = {}
        tag_counts: dict[str, int] = {}
        for m in matches:
            cat_counts[m["category"]] = cat_counts.get(m["category"], 0) + 1
            for t in m["tags"].split(","):
                t = t.strip()
                if t and t != "bootstrap":
                    tag_counts[t] = tag_counts.get(t, 0) + 1

        suggested_cat = max(cat_counts, key=cat_counts.get)
        suggested_tags = sorted(tag_counts, key=tag_counts.get, reverse=True)[:3]
    else:
        cat_with_counts = {c["name"]: c["count"] for c in existing_categories}
        available = [c for c in DEFAULT_CATEGORIES if c in cat_with_counts]
        suggested_cat = min(available, key=lambda c: cat_with_counts[c]) if available else DEFAULT_CATEGORIES[0]
        suggested_tags = []

    return {
        "existing_categories": existing_categories,
        "tags_by_category": tags_by_category,
        "suggested": {
            "category": suggested_cat,
            "tags": suggested_tags,
        },
    }


def search_lessons(
    conn: sqlite3.Connection,
    query: str,
    category: str | None = None,
    tags: list[str] | None = None,
    limit: int = 20,
) -> dict:
    """Search lessons with FTS5 primary + Chinese LIKE fallback."""
    results: list[dict] = []
    seen_ids: set[int] = set()

    # Phase 1: FTS5 on title + body + tags + category
    fts_parts = []
    fts_params = []

    if query:
        safe = re.sub(r'[^\w\s]', '', query).strip()
        if safe:
            fts_parts.append("lessons_fts MATCH ?")
            terms = " OR ".join(f'"{t}"*' for t in safe.split())
            fts_params.append(terms)

    if category:
        fts_parts.append("l.category = ?")
        fts_params.append(category)

    if tags:
        for tag in tags:
            fts_parts.append("lessons_fts.tags MATCH ?")
            fts_params.append(f'"{tag}"')

    if fts_parts:
        sql = (
            "SELECT l.id, l.category, l.title, l.body, l.tags "
            "FROM lessons l JOIN lessons_fts ON l.id = lessons_fts.rowid "
            f"WHERE {' AND '.join(fts_parts)} "
            "ORDER BY l.created_at DESC LIMIT ?"
        )
        fts_params.append(limit)
        for row in conn.execute(sql, fts_params).fetchall():
            results.append({
                "id": row["id"],
                "category": row["category"],
                "title": row["title"],
                "body": row["body"],
                "tags": row["tags"].split(",") if row["tags"] else [],
            })
            seen_ids.add(row["id"])

    # Phase 2: Chinese LIKE fallback on body
    if query and _has_chinese(query):
        like_parts = ["body LIKE ?"]
        like_params = [f"%{query}%"]

        if category:
            like_parts.append("category = ?")
            like_params.append(category)

        for row in conn.execute(
            f"SELECT id, category, title, body, tags FROM lessons "
            f"WHERE {' AND '.join(like_parts)} ORDER BY created_at DESC LIMIT ?",
            like_params + [limit],
        ).fetchall():
            if row["id"] not in seen_ids:
                results.append({
                    "id": row["id"],
                    "category": row["category"],
                    "title": row["title"],
                    "body": row["body"],
                    "tags": row["tags"].split(",") if row["tags"] else [],
                })
                seen_ids.add(row["id"])

    # Build suggestion if no results
    suggestion = None
    if not results:
        suggestion_parts = []
        if category:
            avail_tags = list_tags(conn, category)
            if avail_tags:
                tag_list = ", ".join(f"{t['tag']}({t['count']})" for t in avail_tags[:5])
                suggestion_parts.append(
                    f"Available tags in {category}: {tag_list}"
                )
        if not suggestion_parts:
            cats = list_categories(conn)
            if cats:
                cat_list = ", ".join(
                    f"{c['name']}({c['count']})" for c in cats[:5]
                )
                suggestion_parts.append(f"Available categories: {cat_list}")
        suggestion = "No results. " + "; ".join(suggestion_parts) if suggestion_parts else None

    return {"results": results[:limit], "suggestion": suggestion}


# ---------------------------------------------------------------------------
# MCP Server — stdio transport
# Imports are here (not at the top of the file) to avoid circular-import
# issues when the module is imported by tests.
# ---------------------------------------------------------------------------
import mcp.server.stdio
import mcp.types as types
from mcp.server import Server
from mcp.server.models import InitializationOptions

app = Server("lessons-mcp")


@app.list_tools()
async def handle_list_tools() -> list[types.Tool]:
    return [
        types.Tool(
            name="suggest_metadata",
            description=(
                "Preview available categories and tags before writing a new lesson. "
                "Returns existing categories with counts, tags per category, and a "
                "suggested category/tag pair based on similar past lessons. "
                "Call this FIRST, then record_lesson in the same response."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Lesson title"},
                    "body": {"type": "string", "description": "Lesson body text"},
                },
                "required": ["title", "body"],
            },
        ),
        types.Tool(
            name="record_lesson",
            description=(
                "Record a new lesson learned. Checks for duplicates by comparing "
                "title similarity. Returns feedback on whether tags are new or established. "
                "Call suggest_metadata first to preview existing categories/tags."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "category": {"type": "string", "description": "Domain/discipline"},
                    "title": {"type": "string", "description": "Short lesson title"},
                    "body": {"type": "string", "description": "Detailed lesson body"},
                    "tags": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            "Kebab-case identifiers, each a single concept. "
                            "Reuse existing tags from suggest_metadata when possible."
                        ),
                    },
                },
                "required": ["category", "title", "body", "tags"],
            },
        ),
        types.Tool(
            name="search_lessons",
            description=(
                "Search past lessons. Recommended before starting tasks, fixing bugs, "
                "or making design decisions to avoid repeating past mistakes. "
                "Supports full-text search, category filter, and tag filter. "
                "When no results are found, suggests available categories/tags."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search keywords"},
                    "category": {"type": "string", "description": "Filter by category"},
                    "tags": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Filter by tags",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Max results (default 20)",
                        "default": 20,
                    },
                },
                "required": ["query"],
            },
        ),
        types.Tool(
            name="list_categories",
            description=(
                "List all categories with lesson count and recent tags. "
                "Use as a starting point when you don't know what categories exist."
            ),
            inputSchema={
                "type": "object",
                "properties": {},
            },
        ),
        types.Tool(
            name="list_tags",
            description="List tags with usage count within a category.",
            inputSchema={
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "description": "Category to list tags for",
                    },
                },
                "required": ["category"],
            },
        ),
    ]


@app.call_tool()
async def handle_call_tool(
    name: str, arguments: dict
) -> list[types.TextContent]:
    conn = get_db()
    try:
        if name == "suggest_metadata":
            result = suggest_metadata(conn, arguments["title"], arguments["body"])
        elif name == "record_lesson":
            result = record_lesson(
                conn,
                arguments["category"],
                arguments["title"],
                arguments["body"],
                arguments["tags"],
            )
        elif name == "search_lessons":
            result = search_lessons(
                conn,
                arguments["query"],
                category=arguments.get("category"),
                tags=arguments.get("tags"),
                limit=arguments.get("limit", 20),
            )
        elif name == "list_categories":
            result = list_categories(conn)
        elif name == "list_tags":
            result = list_tags(conn, arguments["category"])
        else:
            raise ValueError(f"Unknown tool: {name}")

        return [types.TextContent(type="text", text=str(result))]
    finally:
        conn.close()


async def main():
    # Startup health check
    conn = get_db()
    count = conn.execute("SELECT COUNT(*) FROM lessons").fetchone()[0]
    conn.close()
    print(f"lessons-mcp v{VERSION} | {DB_PATH} | {count} lessons", file=sys.stderr)

    async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
        await app.run(
            read_stream,
            write_stream,
            InitializationOptions(
                server_name="lessons-mcp",
                server_version=VERSION,
                capabilities=types.ServerCapabilities(
                    tools=types.ToolsCapability(listChanged=False),
                ),
            ),
        )

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
