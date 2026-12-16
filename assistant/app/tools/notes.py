"""Notes and todo tools."""

from datetime import datetime

from ..config import TIMEZONE
from ..db import connect, rows_to_dicts
from .registry import tool


def _now() -> str:
    return datetime.now(TIMEZONE).isoformat(timespec="seconds")


# ---------- Notes ----------

@tool(
    "add_note",
    "Save a note for the user (ideas, information to remember, etc.).",
    {
        "title": {"type": "string", "description": "Short title"},
        "content": {"type": "string", "description": "Full note text"},
        "tags": {"type": "string", "description": "Comma-separated tags, optional"},
    },
    ["title"],
)
def add_note(title: str, content: str = "", tags: str = ""):
    with connect() as c:
        cur = c.execute(
            "INSERT INTO notes (title, content, tags, created_at) VALUES (?, ?, ?, ?)",
            (title, content, tags, _now()),
        )
        return {"ok": True, "id": cur.lastrowid}


@tool(
    "search_notes",
    "Search the user's notes by keyword (title, content or tags). Empty query lists recent notes.",
    {
        "query": {"type": "string"},
        "limit": {"type": "integer", "default": 20},
    },
)
def search_notes(query: str = "", limit: int = 20):
    like = f"%{query}%"
    with connect() as c:
        rows = c.execute(
            "SELECT * FROM notes WHERE title LIKE ? OR content LIKE ? OR tags LIKE ? "
            "ORDER BY id DESC LIMIT ?",
            (like, like, like, limit),
        ).fetchall()
    return rows_to_dicts(rows)


@tool(
    "delete_note",
    "Delete a note by id.",
    {"id": {"type": "integer"}},
    ["id"],
)
def delete_note(id: int):
    with connect() as c:
        n = c.execute("DELETE FROM notes WHERE id = ?", (id,)).rowcount
    return {"ok": n > 0}


# ---------- Todos ----------

@tool(
    "add_todo",
    "Add a task to the user's todo list.",
    {
        "text": {"type": "string"},
        "due_date": {"type": "string", "description": "YYYY-MM-DD or YYYY-MM-DD HH:MM, optional"},
        "priority": {"type": "string", "enum": ["low", "normal", "high"]},
    },
    ["text"],
)
def add_todo(text: str, due_date: str | None = None, priority: str = "normal"):
    with connect() as c:
        cur = c.execute(
            "INSERT INTO todos (text, due_date, priority, created_at) VALUES (?, ?, ?, ?)",
            (text, due_date, priority, _now()),
        )
        return {"ok": True, "id": cur.lastrowid}


@tool(
    "list_todos",
    "List todos. status: 'open' (default), 'done' or 'all'.",
    {"status": {"type": "string", "enum": ["open", "done", "all"]}},
)
def list_todos(status: str = "open"):
    where = {"open": "WHERE done = 0", "done": "WHERE done = 1", "all": ""}[status]
    with connect() as c:
        rows = c.execute(
            f"SELECT * FROM todos {where} "
            "ORDER BY done, due_date IS NULL, due_date, "
            "CASE priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, id"
        ).fetchall()
    return rows_to_dicts(rows)


@tool(
    "update_todo",
    "Update a todo: mark done/undone, or change text, due date or priority.",
    {
        "id": {"type": "integer"},
        "done": {"type": "boolean"},
        "text": {"type": "string"},
        "due_date": {"type": "string"},
        "priority": {"type": "string", "enum": ["low", "normal", "high"]},
    },
    ["id"],
)
def update_todo(id: int, **changes):
    allowed = {k: v for k, v in changes.items() if k in {"done", "text", "due_date", "priority"}}
    if not allowed:
        return {"error": "Nothing to update."}
    if "done" in allowed:
        allowed["done"] = int(bool(allowed["done"]))
    sets = ", ".join(f"{k} = ?" for k in allowed)
    with connect() as c:
        n = c.execute(f"UPDATE todos SET {sets} WHERE id = ?", (*allowed.values(), id)).rowcount
    return {"ok": n > 0}


@tool(
    "delete_todo",
    "Delete a todo by id.",
    {"id": {"type": "integer"}},
    ["id"],
)
def delete_todo(id: int):
    with connect() as c:
        n = c.execute("DELETE FROM todos WHERE id = ?", (id,)).rowcount
    return {"ok": n > 0}
