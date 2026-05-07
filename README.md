# lessons-mcp

An MCP server for Claude Code that stores and searches lessons learned, so Claude
doesn't repeat past mistakes. Think of it as a persistent experience log with
full-text search and tag-based navigation.

## Quick Start

```bash
git clone https://github.com/<your>/lessons-mcp
cd lessons-mcp
pip install mcp
```

Add to `~/.claude/mcp.json`:

```json
{
  "mcpServers": {
    "lessons": {
      "command": "python3",
      "args": ["/path/to/lessons-mcp/server/server.py"]
    }
  }
}
```

## Tools

### suggest_metadata
Preview available categories/tags before writing. Returns existing landscape + suggestion.

### record_lesson
Record a new lesson. Returns feedback on tag reuse consistency.

### search_lessons
Search past lessons. FTS5 (tags/category/title) + LIKE fallback (Chinese body).

### list_categories
Browse categories with recent tag activity.

### list_tags
Browse tags within a category with usage count.

## Storage

SQLite at `~/.claude/lessons.db` (or `$LESSONS_DB_PATH`).
One table + FTS5 index, created automatically on first run.
