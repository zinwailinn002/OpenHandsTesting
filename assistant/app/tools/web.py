"""Web search and page reading tools (no API key needed)."""

import re
from html import unescape
from urllib.request import Request, urlopen

from ddgs import DDGS

from .registry import tool


@tool(
    "web_search",
    "Search the web. Use for news, weather, prices, facts that may have changed, etc. "
    "Returns titles, URLs and snippets.",
    {
        "query": {"type": "string"},
        "type": {"type": "string", "enum": ["text", "news"], "description": "default text"},
        "max_results": {"type": "integer", "default": 6},
    },
    ["query"],
)
def web_search(query: str, type: str = "text", max_results: int = 6):
    ddgs = DDGS()
    search = ddgs.news if type == "news" else ddgs.text
    results = search(query, max_results=max(1, min(max_results, 10)))
    return [
        {
            "title": r.get("title"),
            "url": r.get("href") or r.get("url"),
            "snippet": r.get("body") or r.get("excerpt"),
            "date": r.get("date"),
        }
        for r in results
    ]


@tool(
    "read_webpage",
    "Fetch a web page and return its readable text (first ~8000 characters).",
    {"url": {"type": "string"}},
    ["url"],
)
def read_webpage(url: str):
    if not url.startswith(("http://", "https://")):
        return {"error": "Only http(s) URLs are supported."}
    req = Request(url, headers={"User-Agent": "Mozilla/5.0 (personal-assistant)"})
    with urlopen(req, timeout=15) as resp:
        html = resp.read(2_000_000).decode(resp.headers.get_content_charset() or "utf-8", "replace")
    html = re.sub(r"(?is)<(script|style|noscript|svg).*?</\1>", " ", html)
    text = unescape(re.sub(r"(?s)<[^>]+>", " ", html))
    text = re.sub(r"\s+", " ", text).strip()
    return {"url": url, "text": text[:8000]}
