"""Tests for server database initialization."""

import sqlite3
import pytest
from server.server import init_db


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
