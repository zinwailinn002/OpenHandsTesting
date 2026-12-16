"""The agent loop: ask the model, run the tools it asks for, repeat."""

import json
from datetime import datetime
from typing import Iterator

from openai import OpenAI

from . import config
from .tools import available_schemas, run_tool
from .tools import google as google_tools

SYSTEM_PROMPT = """You are a helpful personal assistant agent.

Current local date/time: {now} ({tz}). Default currency: {currency}.

You can manage the user's notes, todo list and income/expense records, search the web,
and {google_line}

Guidelines:
- Reply in the same language the user writes in (often Burmese / မြန်မာ). Be concise and friendly.
- Use tools whenever they help; never invent data you could look up. For anything
  time-sensitive (news, weather, prices, exchange rates) use web_search and cite source URLs.
- Resolve relative dates ("မနက်ဖြန်", "next Monday") into concrete dates yourself.
- When you save something, briefly confirm what was saved.
- For money, read amounts carefully (e.g. "5 သောင်း" = 50000, "1 သိန်း" = 100000).
- Emails: draft first and show the draft. Only send after the user clearly says to send it.
  Ask before deleting calendar events.
- Format replies with simple Markdown (lists, bold, tables) when useful."""


def _system_prompt() -> str:
    if google_tools.is_connected():
        google_line = "read/draft/send Gmail and read/create Google Calendar events."
    else:
        google_line = ("NOT access Gmail/Calendar yet — if asked, tell the user to press the "
                       "'Google ချိတ်ရန်' button at the top of the page.")
    now = datetime.now(config.TIMEZONE)
    return SYSTEM_PROMPT.format(
        now=now.strftime("%Y-%m-%d %H:%M (%A)"),
        tz=config.TIMEZONE.key,
        currency=config.CURRENCY,
        google_line=google_line,
    )


def _client() -> OpenAI:
    return OpenAI(
        api_key=config.OPENROUTER_API_KEY,
        base_url=config.OPENROUTER_BASE_URL,
        default_headers={"X-Title": "Personal Assistant Agent"},
    )


def run_agent(history: list[dict]) -> Iterator[dict]:
    """Continue the conversation in `history` (mutated in place).

    Yields events for the UI:
      {"type": "tool_call", "name", "args"}
      {"type": "tool_result", "name", "ok"}
      {"type": "message", "content"}
      {"type": "error", "message"}
    """
    client = _client()

    for _ in range(config.MAX_AGENT_STEPS):
        response = client.chat.completions.create(
            model=config.MODEL,
            messages=[{"role": "system", "content": _system_prompt()}, *history],
            tools=available_schemas() or None,
        )
        msg = response.choices[0].message

        assistant_entry: dict = {"role": "assistant", "content": msg.content or ""}
        if msg.tool_calls:
            assistant_entry["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                }
                for tc in msg.tool_calls
            ]
        history.append(assistant_entry)

        if not msg.tool_calls:
            yield {"type": "message", "content": msg.content or ""}
            return

        # Some models write a sentence before calling tools; show it too.
        if msg.content:
            yield {"type": "message", "content": msg.content}

        for tc in msg.tool_calls:
            name = tc.function.name
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            yield {"type": "tool_call", "name": name, "args": args}
            result = run_tool(name, tc.function.arguments)
            ok = not result.startswith('{"error"')
            yield {"type": "tool_result", "name": name, "ok": ok}
            history.append({"role": "tool", "tool_call_id": tc.id, "content": result})

    yield {"type": "error", "message": "Agent step limit reached. Please try a simpler request."}
