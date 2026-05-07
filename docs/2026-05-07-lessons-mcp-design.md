# lessons-mcp Design Spec

## Overview

An MCP (Model Context Protocol) server for Claude Code that stores and searches
lessons learned during development. Prevents repeated mistakes by making past
experience searchable during task execution.

## Architecture

```
Claude Code ── MCP stdio ── lessons/server.py ── SQLite (lessons.db)
                              │
                              ├── FTS5 (tags/category/title)
                              └── LIKE  (body, Chinese fallback)
```

Single Python process. No network layer. No external services.

## Storage

### Database location

`~/.claude/lessons.db` — fixed global path, same from any project directory.
Created automatically on first server start.

### Schema

```sql
CREATE TABLE lessons (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now')),
    category    TEXT NOT NULL,
    title       TEXT NOT NULL,
    body        TEXT NOT NULL,
    tags        TEXT NOT NULL DEFAULT ''  -- comma-separated, kebab-case
);

CREATE VIRTUAL TABLE lessons_fts USING fts5(
    title, body, tags, category,
    content='lessons',
    tokenize='unicode61'
);
```

### Default categories

Seeded on first run:

`python`, `javascript`, `typescript`, `git`, `docker`, `ci-cd`,
`architecture`, `api-design`, `database`, `testing`, `debugging`,
`async`, `performance`, `llm`, `prompt-engineering`, `process`

### Category vs Tags

| Field | Purpose | Cardinality | Example |
|---|---|---|---|
| category | Domain/discipline | One per lesson | `python` |
| tags | Specific topics | Multiple per lesson | `mutable-defaults`, `groupby` |

## Tools

### suggest_metadata(title: str, body: str)

Returns existing categories with counts, tags grouped by category, and a
suggested category/tag pair.

Algorithm:
1. FTS5 search title+body, return top 3 matching lessons
2. If matches found → pick the most common category + tags among matches
3. If no matches → pick the default category with fewest existing lessons
   (to balance distribution)
4. Return full landscape + suggestion for LLM to judge

Purpose: let LLM see the full landscape before deciding whether to reuse or
create new categories/tags.

### record_lesson(category: str, title: str, body: str, tags: list[str])

Inserts a lesson. Returns the new ID plus a note on tag consistency (new tags
created, similar existing tags).

Duplicate avoidance: before inserting, FTS5 search for title similarity.
If an existing lesson has a title with > 80% similarity, return it as a
suggestion rather than creating a duplicate. LLM decides whether it's
truly a duplicate or a separate lesson.

### search_lessons(query: str, category?: str, tags?: list[str], limit: int = 20)

Two-phase search:
1. FTS5 on tags/category/title (exact)
2. If query contains Chinese characters: LIKE `%query%` on body (fallback)
3. Dedup and merge results

Returns up to `limit` results plus an optional suggestion when no results found.

### list_categories()

Returns categories with lesson count and recent tags.

### list_tags(category: str)

Returns tags with usage count within a category.

## Claude Code Integration

### mcp.json

```json
{
  "mcpServers": {
    "lessons": {
      "command": "python3",
      "args": ["/path/to/server/server.py"]
    }
  }
}
```

### MEMORY.md pointer

```
## Lessons System
Lessons MCP available. Tools: search_lessons, suggest_metadata, record_lesson,
list_categories, list_tags
```

## Write Flow

```
LLM learns a lesson ──► suggest_metadata(t, b)
                        └─► LLM sees landscape
                            └─► record_lesson(cat, title, body, tags)
                                  └─► feedback note

Both calls in one Claude response. User sees "Recorded ✓".
```

## Search Flow

```
LLM starts task / hits error
  └─► search_lessons(q, cat?, tags?)
        ├─ has results ──► LLM reads, applies
        └─ no results ──► suggestion shown
                          └─► list_tags / re-search
```

## Seed Lesson

On first initialization (database created), insert one seed lesson:

```
category: process
title: Lessons system initialized
body:  This database stores lessons learned. Tags help with filtering.
       Use suggest_metadata to preview existing categories before writing.
tags:  bootstrap
```

Gives the model something to see on first search and confirms the system is alive.

## Search Enhancement: Chinese Fallback

FTS5 `unicode61` tokenizer splits Chinese into single characters, producing
poor precision. Solution:

- FTS5 remains primary for tags/category/title (English-dominant metadata)
- When query contains Chinese characters, supplement with `LIKE '%keyword%'`
  on body
- SQLite LIKE on < 10k rows is < 10ms — negligible overhead

Future upgrade path: `sqlite-vec` embedding search when lessons exceed 5000.

## Server Startup

On launch, server prints a one-line status to stderr (visible in Claude Code
startup log):

```
lessons-mcp v1.0.0 | ~/.claude/lessons.db | 0 lessons
```

Serves as a quick health check: if this line doesn't appear, MCP config is wrong.

## Design Decisions

| Decision | Rationale |
|---|---|
| SQLite + FTS5 | Zero deps, fast, single-file |
| LLM judges tag reuse | LLM sees semantic meaning, algorithm can't |
| Double feedback loop | Record warns about new tags; search guides when empty |
| No CLAUDE.md dependency | Tool list + MEMORY.md survive any reset |
| Initial category seed | Prevents immediate divergence in naming |

## Future Considerations

- `sqlite-vec` for semantic search at > 5000 lessons
- More granular tokenizer for Chinese (jieba or ICU)
- `delete_lesson`, `update_lesson` tools
- Import/export for cross-instance sync
- GitHub template with CI for easy forking
