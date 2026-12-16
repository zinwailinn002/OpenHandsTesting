"""A tiny registry so each tool is declared once, next to its code."""

import json
from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    func: Callable[..., Any]
    # Optional check that says whether the tool can be used right now
    # (e.g. Google tools need a connected account).
    available: Callable[[], bool] = lambda: True

    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


TOOLS: dict[str, Tool] = {}


def tool(name: str, description: str, properties: dict | None = None,
         required: list[str] | None = None, available: Callable[[], bool] | None = None):
    """Decorator that registers a function as an agent tool."""

    def wrap(func):
        TOOLS[name] = Tool(
            name=name,
            description=description,
            parameters={
                "type": "object",
                "properties": properties or {},
                "required": required or [],
            },
            func=func,
            available=available or (lambda: True),
        )
        return func

    return wrap


def available_schemas() -> list[dict]:
    return [t.schema() for t in TOOLS.values() if t.available()]


def run_tool(name: str, raw_args: str) -> str:
    """Run a tool and always return a JSON string (errors included)."""
    t = TOOLS.get(name)
    if t is None or not t.available():
        return json.dumps({"error": f"Tool '{name}' is not available."})
    try:
        args = json.loads(raw_args or "{}")
    except json.JSONDecodeError as e:
        return json.dumps({"error": f"Invalid JSON arguments: {e}"})
    try:
        result = t.func(**args)
    except TypeError as e:
        return json.dumps({"error": f"Bad arguments: {e}"})
    except Exception as e:  # tool failures are reported to the model, not raised
        return json.dumps({"error": f"{type(e).__name__}: {e}"})
    return json.dumps(result, ensure_ascii=False, default=str)
