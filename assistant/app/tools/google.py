"""Gmail and Google Calendar tools.

These tools only appear to the agent after the user has connected a Google
account from the web page (see /auth/google in main.py).
"""

import base64
import os
from datetime import datetime, timedelta
from email.mime.text import MIMEText

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build

from ..config import GOOGLE_CLIENT_SECRET_PATH, GOOGLE_TOKEN_PATH, PUBLIC_URL, TIMEZONE
from .registry import tool

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/calendar.events",
]
REDIRECT_URI = f"{PUBLIC_URL}/auth/google/callback"

if PUBLIC_URL.startswith("http://localhost") or PUBLIC_URL.startswith("http://127.0.0.1"):
    # Google allows plain http only for localhost; oauthlib needs to be told.
    os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")

_pending_flows: dict[str, Flow] = {}


# ---------- Account connection ----------

def is_configured() -> bool:
    return GOOGLE_CLIENT_SECRET_PATH.exists()


def is_connected() -> bool:
    return GOOGLE_TOKEN_PATH.exists()


def start_auth() -> str:
    flow = Flow.from_client_secrets_file(
        str(GOOGLE_CLIENT_SECRET_PATH), scopes=SCOPES, redirect_uri=REDIRECT_URI
    )
    url, state = flow.authorization_url(access_type="offline", prompt="consent")
    _pending_flows[state] = flow
    return url


def finish_auth(state: str, authorization_response: str):
    flow = _pending_flows.pop(state, None)
    if flow is None:
        raise ValueError("Login session expired. Please try connecting again.")
    flow.fetch_token(authorization_response=authorization_response)
    GOOGLE_TOKEN_PATH.write_text(flow.credentials.to_json())


def disconnect():
    GOOGLE_TOKEN_PATH.unlink(missing_ok=True)


def _creds() -> Credentials:
    creds = Credentials.from_authorized_user_file(str(GOOGLE_TOKEN_PATH), SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        GOOGLE_TOKEN_PATH.write_text(creds.to_json())
    return creds


def _gmail():
    return build("gmail", "v1", credentials=_creds(), cache_discovery=False)


def _calendar():
    return build("calendar", "v3", credentials=_creds(), cache_discovery=False)


# ---------- Gmail ----------

def _header(msg: dict, name: str) -> str:
    for h in msg.get("payload", {}).get("headers", []):
        if h["name"].lower() == name.lower():
            return h["value"]
    return ""


def _body_text(payload: dict) -> str:
    """Find the first text/plain part of a message."""
    if payload.get("mimeType") == "text/plain" and payload.get("body", {}).get("data"):
        return base64.urlsafe_b64decode(payload["body"]["data"]).decode("utf-8", "replace")
    for part in payload.get("parts", []) or []:
        text = _body_text(part)
        if text:
            return text
    return ""


@tool(
    "gmail_search",
    "Search the user's Gmail with Gmail search syntax (e.g. 'is:unread', "
    "'from:bob newer_than:7d'). Returns id, from, subject, date, snippet.",
    {
        "query": {"type": "string"},
        "max_results": {"type": "integer", "default": 10},
    },
    available=is_connected,
)
def gmail_search(query: str = "", max_results: int = 10):
    g = _gmail()
    res = g.users().messages().list(userId="me", q=query, maxResults=min(max_results, 25)).execute()
    out = []
    for m in res.get("messages", []):
        msg = g.users().messages().get(
            userId="me", id=m["id"], format="metadata",
            metadataHeaders=["From", "Subject", "Date"],
        ).execute()
        out.append({
            "id": m["id"],
            "from": _header(msg, "From"),
            "subject": _header(msg, "Subject"),
            "date": _header(msg, "Date"),
            "snippet": msg.get("snippet", ""),
        })
    return out


@tool(
    "gmail_read",
    "Read the full text of one email by id.",
    {"id": {"type": "string"}},
    ["id"],
    available=is_connected,
)
def gmail_read(id: str):
    msg = _gmail().users().messages().get(userId="me", id=id, format="full").execute()
    return {
        "id": id,
        "from": _header(msg, "From"),
        "to": _header(msg, "To"),
        "subject": _header(msg, "Subject"),
        "date": _header(msg, "Date"),
        "body": _body_text(msg.get("payload", {}))[:10000] or msg.get("snippet", ""),
    }


@tool(
    "gmail_create_draft",
    "Create an email draft (it is NOT sent). Show the draft to the user afterwards.",
    {
        "to": {"type": "string"},
        "subject": {"type": "string"},
        "body": {"type": "string"},
    },
    ["to", "subject", "body"],
    available=is_connected,
)
def gmail_create_draft(to: str, subject: str, body: str):
    mime = MIMEText(body, "plain", "utf-8")
    mime["to"] = to
    mime["subject"] = subject
    raw = base64.urlsafe_b64encode(mime.as_bytes()).decode()
    draft = _gmail().users().drafts().create(userId="me", body={"message": {"raw": raw}}).execute()
    return {"ok": True, "draft_id": draft["id"]}


@tool(
    "gmail_send_draft",
    "Send a draft created earlier. ONLY call this after the user has explicitly "
    "confirmed in their latest message that this exact draft should be sent.",
    {"draft_id": {"type": "string"}},
    ["draft_id"],
    available=is_connected,
)
def gmail_send_draft(draft_id: str):
    sent = _gmail().users().drafts().send(userId="me", body={"id": draft_id}).execute()
    return {"ok": True, "message_id": sent.get("id")}


# ---------- Calendar ----------

def _to_rfc3339(value: str) -> str:
    """Accept 'YYYY-MM-DD' or 'YYYY-MM-DD HH:MM' in local time."""
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TIMEZONE)
    return dt.isoformat()


@tool(
    "calendar_list_events",
    "List calendar events between two times (local time, 'YYYY-MM-DD' or 'YYYY-MM-DD HH:MM'). "
    "Defaults to the next 7 days.",
    {
        "start": {"type": "string"},
        "end": {"type": "string"},
        "query": {"type": "string", "description": "Optional text filter"},
    },
    available=is_connected,
)
def calendar_list_events(start: str | None = None, end: str | None = None, query: str | None = None):
    now = datetime.now(TIMEZONE)
    time_min = _to_rfc3339(start) if start else now.isoformat()
    time_max = _to_rfc3339(end) if end else (now + timedelta(days=7)).isoformat()
    params = dict(calendarId="primary", timeMin=time_min, timeMax=time_max,
                  singleEvents=True, orderBy="startTime", maxResults=50)
    if query:
        params["q"] = query
    items = _calendar().events().list(**params).execute().get("items", [])
    return [
        {
            "id": e["id"],
            "summary": e.get("summary", "(no title)"),
            "start": e["start"].get("dateTime", e["start"].get("date")),
            "end": e["end"].get("dateTime", e["end"].get("date")),
            "location": e.get("location"),
        }
        for e in items
    ]


@tool(
    "calendar_create_event",
    "Create a calendar event. Times are local ('YYYY-MM-DD HH:MM'); "
    "for all-day events give only 'YYYY-MM-DD'. End defaults to 1 hour after start.",
    {
        "summary": {"type": "string"},
        "start": {"type": "string"},
        "end": {"type": "string"},
        "description": {"type": "string"},
        "location": {"type": "string"},
        "reminder_minutes": {"type": "integer", "description": "Popup reminder before start"},
    },
    ["summary", "start"],
    available=is_connected,
)
def calendar_create_event(summary: str, start: str, end: str | None = None,
                          description: str = "", location: str = "",
                          reminder_minutes: int | None = None):
    all_day = len(start) == 10
    if all_day:
        end_date = end or (datetime.fromisoformat(start) + timedelta(days=1)).date().isoformat()
        body = {"start": {"date": start}, "end": {"date": end_date}}
    else:
        end_value = end or (datetime.fromisoformat(start) + timedelta(hours=1)).isoformat()
        body = {"start": {"dateTime": _to_rfc3339(start)}, "end": {"dateTime": _to_rfc3339(end_value)}}
    body.update(summary=summary, description=description, location=location)
    if reminder_minutes is not None:
        body["reminders"] = {"useDefault": False,
                             "overrides": [{"method": "popup", "minutes": reminder_minutes}]}
    ev = _calendar().events().insert(calendarId="primary", body=body).execute()
    return {"ok": True, "id": ev["id"], "link": ev.get("htmlLink")}


@tool(
    "calendar_delete_event",
    "Delete a calendar event by id. Confirm with the user first.",
    {"id": {"type": "string"}},
    ["id"],
    available=is_connected,
)
def calendar_delete_event(id: str):
    _calendar().events().delete(calendarId="primary", eventId=id).execute()
    return {"ok": True}
