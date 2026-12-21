"""Check GitHub for a newer Bardo release (only when the user turned it on).

Bardo never phones home by default: this is the one optional request, and it sends
nothing but a plain GET to the public releases API.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import httpx

RELEASES_API = "https://api.github.com/repos/miguelGoncalvss/bardo_companion/releases/latest"


@dataclass(frozen=True)
class Release:
    version: str
    url: str
    notes: str = ""


def parse_version(text: str) -> tuple[int, ...]:
    """ "v0.10.2" -> (0, 10, 2); anything unreadable -> ()."""
    numbers = re.findall(r"\d+", text.split("-", 1)[0])
    return tuple(int(n) for n in numbers[:3])


def is_newer(candidate: str, current: str) -> bool:
    new, old = parse_version(candidate), parse_version(current)
    return bool(new) and new > old


def latest_release(client: httpx.Client | None = None, timeout: float = 8.0) -> Release | None:
    """The newest published release, or None (offline, no releases yet, rate-limited…)."""
    own = client is None
    http = client or httpx.Client(
        timeout=timeout, headers={"Accept": "application/vnd.github+json", "User-Agent": "Bardo"}
    )
    try:
        response = http.get(RELEASES_API)
        if response.status_code != 200:
            return None
        data = response.json()
        tag = str(data.get("tag_name") or "")
        if not tag:
            return None
        return Release(
            version=tag.lstrip("vV"), url=str(data.get("html_url") or ""), notes=str(data.get("body") or "")[:500]
        )
    except (httpx.HTTPError, ValueError):
        return None
    finally:
        if own:
            http.close()


def check_for_update(current: str, client: httpx.Client | None = None) -> Release | None:
    release = latest_release(client)
    return release if release is not None and is_newer(release.version, current) else None
