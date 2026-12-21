"""``@arquivo.py`` in a message: read that file of your project along with the question.

Files are looked up only in folders you allowed: the project folder (Configurações ›
Avançado), the folders authorized for tools and the knowledge-base folders.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from knowledge.documents import SKIPPED_DIRECTORIES, SUPPORTED_EXTENSIONS

MENTION = re.compile(r"(?<![\w@])@([\w./\\\\-]*\w\.\w{1,8})\b")
# Stop looking after this many files per folder (a whole drive could be authorized).
SEARCH_LIMIT = 20_000


def find_mentions(text: str) -> list[str]:
    seen: list[str] = []
    for match in MENTION.finditer(text):
        if match.group(1) not in seen:
            seen.append(match.group(1))
    return seen


def resolve(mention: str, roots: list[Path]) -> Path | None:
    """The file ``mention`` points to inside ``roots`` (a relative path or just a file name)."""
    relative = Path(mention.replace("\\", "/"))
    for root in roots:
        direct = root / relative
        if direct.is_file():
            return direct
    wanted = relative.parts
    for root in roots:
        scanned = 0
        for folder, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIPPED_DIRECTORIES and not d.startswith(".")]
            scanned += len(filenames)
            if relative.name in filenames:
                candidate = Path(folder) / relative.name
                if candidate.parts[-len(wanted) :] == wanted:
                    return candidate
            if scanned > SEARCH_LIMIT:
                break
    return None


def readable(path: Path) -> bool:
    return path.suffix.lower() in SUPPORTED_EXTENSIONS
