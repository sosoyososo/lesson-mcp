# lessons-mcp v1.0.0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An MCP server that lets Claude Code store and search lessons via 5 tools.

**Architecture:** Single-file Python MCP server using `mcp` SDK with stdio transport. SQLite with FTS5 for storage. All logic in one file (~300 lines) with clear internal separation (db init, tool logic, server setup).

**Tech Stack:** Python 3.10+, `mcp` SDK, SQLite3 (stdlib), pytest

---

### Task 1: Project scaffold

**Files:**
- Create: `/Users/karsa/proj/lessons-mcp/pyproject.toml`
- Create: `/Users/karsa/proj/lessons-mcp/server/__init__.py`

- [ ] **Step 1: Create pyproject.toml**

```toml
[project]
name = "lessons-mcp"
version = "1.0.0"
description = "MCP server for storing and searching lessons learned"
requires-python = ">=3.10"
dependencies = ["mcp>=1.0.0"]

[project.optional-dependencies]
test = ["pytest>=8.0"]
```

- [ ] **Step 2: Create server/** `__init__.py` **(empty)**

- [ ] **Step 3: Install dependencies**

Run: `cd /Users/karsa/proj/lessons-mcp && pip install mcp pytest`

- [ ] **Step 4: Init git repo and first commit**

```bash
cd /Users/karsa/proj/lessons-mcp
git init
echo "lessons.db" > .gitignore
echo "__pycache__/" >> .gitignore
echo "*.pyc" >> .gitignore
echo ".pytest_cache/" >> .gitignore
git add .
git commit -m "chore: initial scaffold"
```

---

### Task 2: Database initialization layer

**Files:**
- Create: `/Users/karsa/proj/lessons-mcp/server/server.py` (insert the DB init functions)
- Create: `/Users/karsa/proj/lessons-mcp/tests/test_server.py`

- [ ] **Step 1: Write test for DB initialization**

```python
import sqlite3
import pytest
from server.server import init_db, DB_DEFAULTS

def test_init_db_creates_tables(tmp_path):
    db_path = tmp_path / "test.db"
    conn = sqlite3.connect(str(db_path))
    init_db(conn)

    # Verify lessons table exists
    tables = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='lessons'"
    ).fetchall()
    assert len(tables) == 1

    # Verify FTS virtual table exists
    fts_tables = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='lessons_fts'"
    ).fetchall()
    assert len(fts_tables) == 1

def test_init_db_creates_seed_lesson(tmp_path):
    db_path = tmp_path / "test.db"
    conn = sqlite3.connect(str(db_path))
    init_db(conn)

    count = conn.execute("SELECT COUNT(*) FROM lessons").fetchone()[0]
    # seed lesson + 0 default categories as lessons
    assert count == 1

    seed = conn.execute("SELECT title, category FROM lessons WHERE id=1").fetchone()
    assert seed[0] == "Lessons system initialized"
    assert seed[1] == "process"

def test_init_db_idempotent(tmp_path):
    db_path = tmp_path / "test.db"
    conn = sqlite3.connect(str(db_path))
    init_db(conn)
    init_db(conn)  # second call
    count = conn.execute("SELECT COUNT(*) FROM lessons").fetchone()[0]
    assert count == 1  # no duplicate seed
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /Users/karsa/proj/lessons-mcp && python3 -m pytest tests/test_server.py::test_init_db_creates_tables -v`
Expected: ModuleNotFoundError or ImportError

- [ ] **Step 3: Write DB init implementation**

Insert at top of `server/server.py`:

```python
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
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /Users/karsa/proj/lessons-mcp && python3 -m pytest tests/test_server.py::test_init_db_creates_tables tests/test_server.py::test_init_db_creates_seed_lesson tests/test_server.py::test_init_db_idempotent -v`
Expected: 3 PASS

- [ ] **Step 5: Commit**

```bash
cd /Users/karsa/proj/lessons-mcp && git add . && git commit -m "feat: database init with FTS5 and seed lesson"
```

---

### Task 3: Tool — list_categories and list_tags

- [ ] **Step 1: Write tests**

Add to `tests/test_server.py`:

```python
from server.server import list_categories, list_tags, init_db

def test_list_categories_empty_db_returns_defaults(tmp_path):
    conn = sqlite3.connect(":memory:")
    init_db(conn)
    cats = list_categories(conn)
    names = [c["name"] for c in cats]
    assert "process" in names
    assert "python" in names
    for c in cats:
        assert "count" in c
        assert "recent_tags" in c

def test_list_tags_returns_usage_count(tmp_path):
    conn = sqlite3.connect(":memory:")
    init_db(conn)
    # add two lessons in python with different tags
    conn.execute(
        "INSERT INTO lessons (category, title, body, tags) VALUES (?, ?, ?, ?)",
        ("python", "Test 1", "Body 1", "mutable-defaults,groupby"),
    )
    conn.commit()
    conn.execute(
        "INSERT INTO lessons (category, title, body, tags) VALUES (?, ?, ?, ?)",
        ("python", "Test 2", "Body 2", "groupby"),
    )
    conn.commit()
    tags = list_tags(conn, "python")
    tag_map = {t["tag"]: t["count"] for t in tags}
    assert tag_map["groupby"] == 2
    assert tag_map["mutable-defaults"] == 1

def test_list_tags_empty_for_unknown_category(tmp_path):
    conn = sqlite3.connect(":memory:")
    init_db(conn)
    assert list_tags(conn, "nonexistent") == []
```

- [ ] **Step 2: Run test — should fail**

Run: `cd /Users/karsa/proj/lessons-mcp && python3 -m pytest tests/test_server.py::test_list_categories_empty_db_returns_defaults -v`
Expected: ImportError for list_categories

- [ ] **Step 3: Implement list_categories and list_tags**

Add to `server/server.py`:

```python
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
        # Get up to 5 most recent tags for this category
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
```

- [ ] **Step 4: Update test imports if needed and run**

Run: `cd /Users/karsa/proj/lessons-mcp && python3 -m pytest tests/test_server.py::test_list_categories_empty_db_returns_defaults tests/test_server.py::test_list_tags_returns_usage_count tests/test_server.py::test_list_tags_empty_for_unknown_category -v`
Expected: 3 PASS

- [ ] **Step 5: Commit**

```bash
cd /Users/karsa/proj/lessons-mcp && git add . && git commit -m "feat: list_categories and list_tags tools"
```

---

### Task 4: Tool — record_lesson with duplicate detection

- [ ] **Step 1: Write tests**

Add to `tests/test_server.py`:

```python
from server.server import record_lesson

def test_record_lesson_basic(tmp_path):
    conn = sqlite3.connect(":memory:")
    init_db(conn)
    result = record_lesson(conn, "python", "Test lesson", "Body text", ["test"])
    assert result["id"] == 2  # id=1 is seed
    assert "note" in result

def test_record_lesson_duplicate_detected(tmp_path):
    conn = sqlite3.connect(":memory:")
    init_db(conn)
    # Insert first lesson
    record_lesson(conn, "python", "Avoid mutable default args", "Body", ["mutable-defaults"])
    # Try duplicate with very similar title
    result = record_lesson(conn, "python", "Avoid mutable default arguments", "Body", ["mutable-defaults"])
    assert "duplicate" in result
    assert "similar_lesson" in result
    assert result["duplicate"] is True

def test_record_lesson_no_duplicate_for_different_title(tmp_path):
    conn = sqlite3.connect(":memory:")
    init_db(conn)
    record_lesson(conn, "python", "Avoid mutable default args", "Body", ["mutable-defaults"])
    result = record_lesson(conn, "python", "Use context managers for files", "Body", ["context-manager"])
    assert result.get("duplicate") is False

def test_record_lesson_new_tag_warning(tmp_path):
    conn = sqlite3.connect(":memory:")
    init_db(conn)
    result = record_lesson(conn, "python", "Test", "Body", ["brand-new-tag"])
    assert "new_tag" in result.get("note", "").lower() or "new" in result.get("note", "").lower()
```

- [ ] **Step 2: Run — should fail**

Run: `cd /Users/karsa/proj/lessons-mcp && python3 -m pytest tests/test_server.py::test_record_lesson_basic -v`
Expected: ImportError for record_lesson

- [ ] **Step 3: Implement record_lesson**

Add to `server/server.py`:

```python
def record_lesson(
    conn: sqlite3.Connection,
    category: str,
    title: str,
    body: str,
    tags: list[str],
) -> dict:
    """Insert a lesson with duplicate detection and consistency feedback."""

    # Duplicate check: FTS5 title similarity
    # Wrap in quotes so FTS5 treats it as a phrase, not query syntax
    dup_check = conn.execute(
        "SELECT id, title FROM lessons_fts WHERE lessons_fts MATCH ? LIMIT 5",
        (f'"{title}"',),
    ).fetchall()

    for dup in dup_check:
        if _title_similarity(title, dup["title"]) > 0.8 and dup["id"] != 1:
            return {
                "duplicate": True,
                "similar_lesson": {"id": dup["id"], "title": dup["title"]},
                "note": (
                    f"Similar lesson exists (id={dup['id']}: \"{dup['title']}\"). "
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
```

- [ ] **Step 4: Run tests**

Run: `cd /Users/karsa/proj/lessons-mcp && python3 -m pytest tests/test_server.py::test_record_lesson_basic tests/test_server.py::test_record_lesson_duplicate_detected tests/test_server.py::test_record_lesson_no_duplicate_for_different_title tests/test_server.py::test_record_lesson_new_tag_warning -v`
Expected: 4 PASS

- [ ] **Step 5: Commit**

```bash
cd /Users/karsa/proj/lessons-mcp && git add . && git commit -m "feat: record_lesson tool with duplicate detection"
```

---

### Task 5: Tool — search_lessons with Chinese LIKE fallback

- [ ] **Step 1: Write tests**

Add to `tests/test_server.py`:

```python
from server.server import search_lessons

@pytest.fixture
def populated_db():
    conn = sqlite3.connect(":memory:")
    init_db(conn)
    lessons = [
        ("python", "Avoid mutable default args", "Using [] or {} as defaults causes shared state", "mutable-defaults,gotcha"),
        ("python", "Use .copy() before mutating", "Always copy before in-place operations", "copy,mutation"),
        ("git", "Always pull before pushing", "Pull rebase to avoid merge conflicts", "git,pull,rebase"),
    ]
    for cat, title, body, tags in lessons:
        conn.execute(
            "INSERT INTO lessons (category, title, body, tags) VALUES (?, ?, ?, ?)",
            (cat, title, body, tags),
        )
    conn.commit()
    return conn

def test_search_lessons_by_keyword(populated_db):
    result = search_lessons(populated_db, "mutable")
    assert len(result["results"]) >= 1
    assert "mutable default" in result["results"][0]["title"].lower()

def test_search_lessons_by_category(populated_db):
    result = search_lessons(populated_db, "", category="git")
    assert len(result["results"]) == 1
    assert result["results"][0]["category"] == "git"

def test_search_lessons_by_tag(populated_db):
    result = search_lessons(populated_db, "", tags=["pull"])
    assert len(result["results"]) >= 1

def test_search_lessons_no_results_shows_suggestion(populated_db):
    result = search_lessons(populated_db, "zzz_nonexistent_zzz")
    assert len(result["results"]) == 0
    assert "suggestion" in result
    assert result["suggestion"] is not None

def test_search_lessons_chinese_fallback(populated_db):
    """Chinese query should trigger LIKE fallback on body."""
    conn = populated_db
    conn.execute(
        "INSERT INTO lessons (category, title, body, tags) VALUES (?, ?, ?, ?)",
        ("python", "Chinese test", "避免使用可变默认参数", "chinese"),
    )
    conn.commit()
    result = search_lessons(conn, "可变默认参数")
    assert len(result["results"]) >= 1
```

- [ ] **Step 2: Run — should fail**

Run: `cd /Users/karsa/proj/lessons-mcp && python3 -m pytest tests/test_server.py::test_search_lessons_by_keyword -v`
Expected: ImportError for search_lessons

- [ ] **Step 3: Implement search_lessons**

Add to `server/server.py`:

```python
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
        # Escape FTS5 special chars and wrap each word as a prefix query
        safe = re.sub(r'[^\w\s]', '', query).strip()
        if safe:
            fts_parts.append("lessons_fts MATCH ?")
            # Use simple prefix matching
            terms = " OR ".join(f'"{t}"*' for t in safe.split())
            fts_params.append(terms)

    if category:
        fts_parts.append("category = ?")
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
```

- [ ] **Step 4: Run tests**

Run: `cd /Users/karsa/proj/lessons-mcp && python3 -m pytest tests/test_server.py::test_search_lessons_by_keyword tests/test_server.py::test_search_lessons_by_category tests/test_server.py::test_search_lessons_by_tag tests/test_server.py::test_search_lessons_no_results_shows_suggestion tests/test_server.py::test_search_lessons_chinese_fallback -v`
Expected: 5 PASS

- [ ] **Step 5: Commit**

```bash
cd /Users/karsa/proj/lessons-mcp && git add . && git commit -m "feat: search_lessons with FTS5 and Chinese LIKE fallback"
```

---

### Task 6: Tool — suggest_metadata

- [ ] **Step 1: Write tests**

Add to `tests/test_server.py`:

```python
from server.server import suggest_metadata

@pytest.fixture
def db_with_lessons():
    conn = sqlite3.connect(":memory:")
    init_db(conn)
    data = [
        ("python", "Mutable defaults", "Beware of mutable default args", "mutable-defaults,gotcha"),
        ("python", "Copy before mutate", "Always copy before in-place ops", "copy,mutation"),
        ("git", "Pull rebase", "Pull with rebase to avoid conflicts", "git,rebase"),
    ]
    for cat, title, body, tags in data:
        conn.execute(
            "INSERT INTO lessons (category, title, body, tags) VALUES (?, ?, ?, ?)",
            (cat, title, body, tags),
        )
    conn.commit()
    return conn

def test_suggest_metadata_matches_existing(db_with_lessons):
    result = suggest_metadata(db_with_lessons, "mutable default arguments", "about default args in python")
    assert result["suggested"]["category"] == "python"
    assert "mutable-defaults" in result["suggested"]["tags"]

def test_suggest_metadata_no_match_picks_least_used(db_with_lessons):
    # python has 2, git has 1, process has 1 (seed)
    # With no match, should pick the least-used default category
    result = suggest_metadata(db_with_lessons, "xyz completely unrelated", "nothing here")
    assert "suggested" in result
    assert result["suggested"]["category"] is not None

def test_suggest_metadata_includes_landscape(db_with_lessons):
    result = suggest_metadata(db_with_lessons, "test", "test")
    assert "existing_categories" in result
    assert len(result["existing_categories"]) >= 3
    assert "tags_by_category" in result
```

- [ ] **Step 2: Run — should fail**

Run: `cd /Users/karsa/proj/lessons-mcp && python3 -m pytest tests/test_server.py::test_suggest_metadata_matches_existing -v`
Expected: ImportError for suggest_metadata

- [ ] **Step 3: Implement suggest_metadata**

Add to `server/server.py`:

```python
def suggest_metadata(
    conn: sqlite3.Connection,
    title: str,
    body: str,
) -> dict:
    """Return landscape + suggested category/tag for a new lesson.
    
    Algorithm:
    1. FTS5 search title+body, top 3 matches
    2. If matches → pick most common category + tags among matches
    3. If no match → pick default category with fewest lessons
    """

    # Step 1: FTS5 on title + body for similarity
    matches = conn.execute(
        "SELECT l.category, l.tags, l.title FROM lessons l "
        "JOIN lessons_fts ON l.id = lessons_fts.rowid "
        "WHERE lessons_fts MATCH ? "
        "ORDER BY rank LIMIT 3",
        (title,),
    ).fetchall()

    existing_categories = list_categories(conn)
    tags_by_category: dict[str, list[dict]] = {}
    for cat_info in existing_categories:
        tags_by_category[cat_info["name"]] = list_tags(conn, cat_info["name"])

    if matches:
        # Count category frequency among matches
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
        # Pick the default category with fewest lessons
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
```

- [ ] **Step 4: Run tests**

Run: `cd /Users/karsa/proj/lessons-mcp && python3 -m pytest tests/test_server.py::test_suggest_metadata_matches_existing tests/test_server.py::test_suggest_metadata_no_match_picks_least_used tests/test_server.py::test_suggest_metadata_includes_landscape -v`
Expected: 3 PASS

- [ ] **Step 5: Commit**

```bash
cd /Users/karsa/proj/lessons-mcp && git add . && git commit -m "feat: suggest_metadata tool"
```

---

### Task 7: MCP server assembly and startup health check

- [ ] **Step 1: Write integration test**

Add to `tests/test_server.py`:

```python
from server.server import app, VERSION, DB_PATH

def test_server_version():
    assert VERSION == "1.0.0"

def test_server_startup_log(capsys):
    # Simulate startup print
    print(f"lessons-mcp v{VERSION} | {DB_PATH} | starting", file=sys.stderr)
    captured = capsys.readouterr()
    # stderr goes to capsys sys.err output
    pass  # visual check: should print startup line

def test_mcp_tools_registered():
    # The MCP server should have tools registered
    assert hasattr(app, "list_tools") or hasattr(app, "request_handlers")
```

- [ ] **Step 2: Implement MCP server**

Add to the bottom of `server/server.py`:

```python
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
            ),
        )

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
```

- [ ] **Step 3: Run existing tests to verify nothing broke**

Run: `cd /Users/karsa/proj/lessons-mcp && python3 -m pytest -v`
Expected: All previous tests PASS

- [ ] **Step 4: Manual smoke test — start the server**

Run: `cd /Users/karsa/proj/lessons-mcp && echo '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | python3 server/server.py`
Expected: Prints startup line to stderr, then responds with JSON containing 5 tools (visible in stdout, or server waits for stdio input)

- [ ] **Step 5: Commit**

```bash
cd /Users/karsa/proj/lessons-mcp && git add . && git commit -m "feat: MCP server with all 5 tools and startup health check"
```

---

### Task 8: Claude Code integration and final setup

- [ ] **Step 1: Update README.md with full integration guide**

Update `/Users/karsa/proj/lessons-mcp/README.md` to include:

```markdown
# lessons-mcp

...existing content...

## Integration with Claude Code

### 1. Add to MCP config

Add to `~/.claude/mcp.json`:

```json
{
  "mcpServers": {
    "lessons": {
      "command": "python3",
      "args": ["/ABSOLUTE/PATH/TO/server/server.py"]
    }
  }
}
```

### 2. Add pointer to MEMORY.md

Add to `~/.claude/memory/MEMORY.md`:

```
## Lessons System
Lessons MCP available. Tools: search_lessons, suggest_metadata, record_lesson,
list_categories, list_tags
```

### 3. Restart Claude Code

The server starts automatically when Claude Code launches.
You should see in logs: `lessons-mcp v1.0.0 | ~/.claude/lessons.db | 1 lessons`
```

- [ ] **Step 2: Create GitHub repo and push**

```bash
cd /Users/karsa/proj/lessons-mcp
gh repo create lessons-mcp --public --source=. --push
```

- [ ] **Step 3: Final test — full integration walkthrough**

Run the full test suite one last time:

```bash
cd /Users/karsa/proj/lessons-mcp && python3 -m pytest -v
```

Expected: All tests PASS
