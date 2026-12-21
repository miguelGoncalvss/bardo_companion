"""What a round of BardoCode changed in a file, line by line."""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from datetime import datetime

MAX_SHOWN_LINES = 400
# Comparing is quadratic at worst: above this the file is only listed.
MAX_COMPARED_LINES = 12_000
CONTEXT_LINES = 2


@dataclass(frozen=True)
class FileChange:
    path: str
    created: bool
    added: int = 0
    removed: int = 0
    # ("+" added | "-" removed | " " unchanged around it | "@" lines skipped, text)
    lines: list[tuple[str, str]] = field(default_factory=list)
    hidden: int = 0  # lines of the comparison left out
    compared: bool = True


@dataclass(frozen=True)
class RoundChanges:
    id: str
    when: datetime
    files: list[FileChange]

    @property
    def added(self) -> int:
        return sum(f.added for f in self.files)

    @property
    def removed(self) -> int:
        return sum(f.removed for f in self.files)


def _lines(data: bytes) -> list[str]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    return text.replace("\r\n", "\n").split("\n") if text else []


def compare(path: str, before: bytes | None, after: bytes) -> FileChange | None:
    """The difference between two versions of a file; None when nothing really changed."""
    created = before is None
    if not created and before == after:
        return None
    old, new = _lines(before or b""), _lines(after)
    if len(old) + len(new) > MAX_COMPARED_LINES:
        return FileChange(path, created, compared=False)
    if new and new[-1] == "" and (not old or old[-1] == ""):  # the final newline is not a line
        new, old = new[:-1], old[:-1]
    lines: list[tuple[str, str]] = []
    # The first two lines are the "---"/"+++" file names.
    for line in list(difflib.unified_diff(old, new, lineterm="", n=CONTEXT_LINES))[2:]:
        if line.startswith("@@"):
            if lines:
                lines.append(("@", ""))
        else:
            lines.append((line[0], line[1:]))
    return FileChange(
        path,
        created,
        added=sum(kind == "+" for kind, _ in lines),
        removed=sum(kind == "-" for kind, _ in lines),
        lines=lines[:MAX_SHOWN_LINES],
        hidden=max(0, len(lines) - MAX_SHOWN_LINES),
    )
