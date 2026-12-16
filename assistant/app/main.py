"""FastAPI web server: chat API, data API for the side panel, Google login."""

import json
import uuid
from datetime import datetime

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config
from .agent import run_agent
from .db import connect, init_db, rows_to_dicts
from .tools import finance, notes
from .tools import google as google_tools

app = FastAPI(title="Personal Assistant Agent")
init_db()

STATIC_DIR = config.BASE_DIR / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


# ---------- Conversations ----------

def _load_conversation(cid: str) -> list[dict]:
    with connect() as c:
        row = c.execute("SELECT messages FROM conversations WHERE id = ?", (cid,)).fetchone()
    return json.loads(row["messages"]) if row else []


def _save_conversation(cid: str, messages: list[dict]):
    first_user = next((m["content"] for m in messages if m["role"] == "user"), "New chat")
    title = first_user.strip().replace("\n", " ")[:60]
    now = datetime.now(config.TIMEZONE).isoformat(timespec="seconds")
    with connect() as c:
        c.execute(
            "INSERT INTO conversations (id, title, messages, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET messages = excluded.messages, updated_at = excluded.updated_at",
            (cid, title, json.dumps(messages, ensure_ascii=False), now),
        )


@app.get("/api/conversations")
def list_conversations():
    with connect() as c:
        rows = c.execute(
            "SELECT id, title, updated_at FROM conversations ORDER BY updated_at DESC LIMIT 50"
        ).fetchall()
    return rows_to_dicts(rows)


@app.get("/api/conversations/{cid}")
def get_conversation(cid: str):
    """Messages for display: user text, assistant text and the tools that were used."""
    out = []
    for m in _load_conversation(cid):
        if m["role"] == "user":
            out.append({"role": "user", "content": m["content"]})
        elif m["role"] == "assistant":
            for tc in m.get("tool_calls", []):
                out.append({"role": "tool", "name": tc["function"]["name"]})
            if m.get("content"):
                out.append({"role": "assistant", "content": m["content"]})
    return out


@app.delete("/api/conversations/{cid}")
def delete_conversation(cid: str):
    with connect() as c:
        c.execute("DELETE FROM conversations WHERE id = ?", (cid,))
    return {"ok": True}


class ChatRequest(BaseModel):
    message: str
    conversation_id: str | None = None


@app.post("/api/chat")
def chat(req: ChatRequest):
    if not config.OPENROUTER_API_KEY:
        raise HTTPException(400, "OPENROUTER_API_KEY is not set. Add it to assistant/.env")
    text = req.message.strip()
    if not text:
        raise HTTPException(400, "Empty message")

    cid = req.conversation_id or uuid.uuid4().hex
    history = _load_conversation(cid)
    history.append({"role": "user", "content": text})

    def stream():
        yield json.dumps({"type": "conversation", "id": cid}) + "\n"
        try:
            for event in run_agent(history):
                yield json.dumps(event, ensure_ascii=False) + "\n"
        except Exception as e:
            yield json.dumps({"type": "error", "message": f"{type(e).__name__}: {e}"}) + "\n"
        finally:
            _save_conversation(cid, history)

    return StreamingResponse(stream(), media_type="application/x-ndjson")


# ---------- Data for the side panel ----------

@app.get("/api/todos")
def api_todos():
    return notes.list_todos("open")


@app.post("/api/todos/{tid}/done")
def api_todo_done(tid: int):
    return notes.update_todo(tid, done=True)


@app.get("/api/notes")
def api_notes():
    return notes.search_notes("", 30)


@app.get("/api/finance")
def api_finance():
    today = datetime.now(config.TIMEZONE).date()
    month_start = today.replace(day=1).isoformat()
    return {
        "month": today.strftime("%Y-%m"),
        "summary": finance.finance_summary(month_start, today.isoformat()),
        "recent": finance.list_transactions(limit=10),
    }


# ---------- Settings / Google ----------

@app.get("/api/status")
def status():
    return {
        "model": config.MODEL,
        "api_key_set": bool(config.OPENROUTER_API_KEY),
        "google_configured": google_tools.is_configured(),
        "google_connected": google_tools.is_connected(),
    }


@app.get("/auth/google")
def auth_google():
    if not google_tools.is_configured():
        raise HTTPException(400, "google_client_secret.json not found. See README.")
    return RedirectResponse(google_tools.start_auth())


@app.get("/auth/google/callback")
def auth_google_callback(request: Request, state: str = ""):
    try:
        google_tools.finish_auth(state, str(request.url))
    except Exception as e:
        raise HTTPException(400, f"Google login failed: {e}")
    return RedirectResponse("/?google=connected")


@app.post("/auth/google/disconnect")
def auth_google_disconnect():
    google_tools.disconnect()
    return {"ok": True}
