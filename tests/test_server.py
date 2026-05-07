"""Tests for server database initialization."""

import sqlite3
import pytest
from server.server import init_db, list_categories, list_tags, record_lesson, search_lessons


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


def test_list_categories_empty_db_returns_defaults():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    init_db(conn)
    cats = list_categories(conn)
    names = [c["name"] for c in cats]
    assert "process" in names
    for c in cats:
        assert "count" in c
        assert "recent_tags" in c


def test_list_tags_returns_usage_count():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    init_db(conn)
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


def test_list_tags_empty_for_unknown_category():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    init_db(conn)
    assert list_tags(conn, "nonexistent") == []


def test_record_lesson_basic():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    init_db(conn)
    result = record_lesson(conn, "python", "Test lesson", "Body text", ["test"])
    assert result["id"] == 2  # id=1 is seed
    assert "note" in result


def test_record_lesson_duplicate_detected():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    init_db(conn)
    record_lesson(conn, "python", "Avoid mutable default args", "Body", ["mutable-defaults"])
    result = record_lesson(conn, "python", "Avoid mutable default arguments", "Body", ["mutable-defaults"])
    assert "duplicate" in result
    assert "similar_lesson" in result
    assert result["duplicate"] is True


def test_record_lesson_no_duplicate_for_different_title():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    init_db(conn)
    record_lesson(conn, "python", "Avoid mutable default args", "Body", ["mutable-defaults"])
    result = record_lesson(conn, "python", "Use context managers for files", "Body", ["context-manager"])
    assert result.get("duplicate") is False


def test_record_lesson_new_tag_warning():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    init_db(conn)
    result = record_lesson(conn, "python", "Test", "Body", ["brand-new-tag"])
    assert "new" in result.get("note", "").lower()


@pytest.fixture
def populated_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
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


@pytest.fixture
def db_with_lessons():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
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
    from server.server import suggest_metadata
    result = suggest_metadata(db_with_lessons, "mutable default arguments", "about default args in python")
    assert result["suggested"]["category"] == "python"
    assert "mutable-defaults" in result["suggested"]["tags"]


def test_suggest_metadata_no_match_picks_least_used(db_with_lessons):
    from server.server import suggest_metadata
    result = suggest_metadata(db_with_lessons, "xyz completely unrelated", "nothing here")
    assert "suggested" in result
    assert result["suggested"]["category"] is not None


def test_suggest_metadata_includes_landscape(db_with_lessons):
    from server.server import suggest_metadata
    result = suggest_metadata(db_with_lessons, "test", "test")
    assert "existing_categories" in result
    assert len(result["existing_categories"]) >= 3
    assert "tags_by_category" in result


def test_server_version():
    from server.server import VERSION
    assert VERSION == "1.0.0"


def test_mcp_tools_registered():
    from server.server import app
    # The MCP server should have tools registered
    assert hasattr(app, "list_tools") or hasattr(app, "request_handlers")
