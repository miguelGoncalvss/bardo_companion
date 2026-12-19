"""Tool: web_search — DuckDuckGo results (titles, links, snippets). OFF by default.

This is the only Bardo tool that sends data off the machine (the search query). It is
disabled until the user switches it on in Tools, and it never downloads pages: it only
returns the search engine's result snippets.
"""

from __future__ import annotations

import html
import logging
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urlparse

import httpx
from pydantic import BaseModel, Field, field_validator

from core.permissions import PermissionLevel, PermissionManager
from tools.registry import BaseTool, ToolResult

logger = logging.getLogger(__name__)

SEARCH_URL = "https://html.duckduckgo.com/html/"


class WebSearchArgs(BaseModel):
    query: str = Field(..., description="Search terms.")
    max_results: int = Field(default=5, ge=1, le=8, description="How many results to return (1-8).")

    @field_validator("query")
    @classmethod
    def validate_query(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Query cannot be empty.")
        return cleaned[:200]


class _ResultParser(HTMLParser):
    """Extracts (title, url, snippet) from DuckDuckGo's HTML results page."""

    def __init__(self) -> None:
        super().__init__()
        self.results: list[dict[str, str]] = []
        self._field: str | None = None
        self._buffer: list[str] = []
        self._current: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        classes = (dict(attrs).get("class") or "").split()
        if tag == "a" and "result__a" in classes:
            self._flush_current()
            self._current = {"url": _clean_url(dict(attrs).get("href") or "")}
            self._field, self._buffer = "title", []
        elif tag in ("a", "div", "td") and "result__snippet" in classes:
            self._field, self._buffer = "snippet", []

    def handle_endtag(self, tag: str) -> None:
        if self._field and tag in ("a", "div", "td"):
            self._current[self._field] = html.unescape(" ".join("".join(self._buffer).split()))
            self._field = None

    def handle_data(self, data: str) -> None:
        if self._field:
            self._buffer.append(data)

    def _flush_current(self) -> None:
        if self._current.get("title") and self._current.get("url"):
            self.results.append(
                {
                    "title": self._current["title"],
                    "url": self._current["url"],
                    "snippet": self._current.get("snippet", ""),
                }
            )
        self._current = {}

    def close(self) -> None:
        super().close()
        self._flush_current()


def _clean_url(href: str) -> str:
    """DuckDuckGo wraps links as //duckduckgo.com/l/?uddg=<target>; unwrap them."""
    parsed = urlparse(href if "://" in href else f"https:{href}")
    if parsed.netloc.endswith("duckduckgo.com") and parsed.path.startswith("/l/"):
        target = parse_qs(parsed.query).get("uddg", [""])[0]
        return unquote(target)
    return href


def parse_results(page: str, limit: int) -> list[dict[str, str]]:
    parser = _ResultParser()
    parser.feed(page)
    parser.close()
    return [r for r in parser.results if r["url"].startswith("http")][:limit]


class WebSearchTool(BaseTool):
    name = "web_search"
    description = (
        "Searches the web (DuckDuckGo) and returns result titles, links and short snippets. "
        "Use only when the user asks about current events or facts that are not in their local "
        "knowledge base. Cite the links you used."
    )
    args_schema = WebSearchArgs
    permission_level = PermissionLevel.NETWORK
    requires_confirmation = False

    def __init__(self, http_client: httpx.Client | None = None) -> None:
        self._http = http_client

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, WebSearchArgs)
        client = self._http or httpx.Client(timeout=10.0, follow_redirects=True)
        try:
            response = client.post(
                SEARCH_URL,
                data={"q": args.query},
                headers={"User-Agent": "Mozilla/5.0 (compatible; local-assistant)"},
            )
            response.raise_for_status()
            results = parse_results(response.text, args.max_results)
        except httpx.HTTPError as exc:
            msg = f"Web search failed: {exc}"
            return ToolResult(tool_name=self.name, success=False, summary=msg, error=msg)
        finally:
            if self._http is None:
                client.close()
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=f"Found {len(results)} web result(s) for '{args.query}'.",
            data={"query": args.query, "results": results},
        )
