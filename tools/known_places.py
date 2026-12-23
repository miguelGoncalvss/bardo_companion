"""Places as people name them: "Downloads" is a folder, "obsidian" is a program."""

from __future__ import annotations

import os
import struct
import sys
import unicodedata
from pathlib import Path

# Name typed (no accents, lower case) -> Windows' own name for the folder.
_FOLDERS = {
    "downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
    "transferencias": "{374DE290-123F-4565-9164-39C4925E467B}",
    "documents": "Personal",
    "documentos": "Personal",
    "meus documentos": "Personal",
    "desktop": "Desktop",
    "area de trabalho": "Desktop",
    "pictures": "My Pictures",
    "imagens": "My Pictures",
    "fotos": "My Pictures",
    "music": "My Music",
    "musicas": "My Music",
    "videos": "My Video",
}
_FALLBACK = {
    "{374DE290-123F-4565-9164-39C4925E467B}": "Downloads",
    "Personal": "Documents",
    "Desktop": "Desktop",
    "My Pictures": "Pictures",
    "My Music": "Music",
    "My Video": "Videos",
}


def _plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.strip().lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _windows_folder(name: str) -> Path:
    """Where Windows keeps that folder (the user may have moved it, or OneDrive did)."""
    if sys.platform == "win32":
        import winreg

        shell = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, shell) as key:
                return Path(os.path.expandvars(str(winreg.QueryValueEx(key, name)[0])))
        except OSError:
            pass
    return Path.home() / _FALLBACK[name]


def user_path(text: str) -> Path:
    """A path as typed by a person or a model: ``~``, quotes and "Downloads/x" understood."""
    cleaned = text.strip().strip("\"'").strip()
    path = Path(cleaned).expanduser()
    if path.is_absolute() or not path.parts:
        return path
    known = _FOLDERS.get(_plain(path.parts[0]))
    return _windows_folder(known).joinpath(*path.parts[1:]) if known else path


def may_offer(folder: Path) -> bool:
    """Whether the chat may offer to open up ``folder``.

    A whole disk, Windows, the programs, the user's entire profile or the folder where
    programs keep passwords and tokens are too much for one click in a conversation.
    """
    try:
        target = folder.resolve()
    except OSError:
        return False
    home = Path.home().resolve()
    if target == Path(target.anchor) or target == home or target in home.parents:
        return False
    guarded = [os.environ.get(name) for name in ("WINDIR", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA")]
    guarded += [os.environ.get("APPDATA"), os.environ.get("LOCALAPPDATA")]
    for root in filter(None, guarded):
        if target.is_relative_to(Path(root).resolve()):
            return False
    # ~/.ssh, ~/.aws and the like
    hidden = target.relative_to(home).parts if target.is_relative_to(home) else target.parts[1:]
    return not any(part.startswith(".") or part.lower() == "appdata" for part in hidden)


# ----- programs --------------------------------------------------------------------------------


def shortcut_target(link: Path) -> str | None:
    """The file a Windows shortcut (.lnk) points to, or None."""
    try:
        data = link.read_bytes()
        if len(data) < 0x4C or struct.unpack_from("<I", data, 0)[0] != 0x4C:
            return None
        flags = struct.unpack_from("<I", data, 0x14)[0]
        at = 0x4C
        if flags & 0x01:  # an item list comes first
            at += 2 + struct.unpack_from("<H", data, at)[0]
        if not flags & 0x02:
            return None
        header, info_flags = struct.unpack_from("<II", data, at + 4)
        if not info_flags & 0x01:  # not on a local disk
            return None
        if header >= 0x24:
            start = at + struct.unpack_from("<I", data, at + 0x1C)[0]
            end = start
            while data[end : end + 2] not in (b"\0\0", b""):
                end += 2
            return data[start:end].decode("utf-16-le") or None
        start = at + struct.unpack_from("<I", data, at + 0x10)[0]
        return data[start : data.index(b"\0", start)].decode("mbcs" if sys.platform == "win32" else "latin-1") or None
    except (OSError, struct.error, ValueError, UnicodeDecodeError):
        return None


def _start_menus() -> list[Path]:
    roots = (os.environ.get("APPDATA"), os.environ.get("PROGRAMDATA"))
    return [Path(root) / "Microsoft/Windows/Start Menu/Programs" for root in roots if root]


def find_program(name: str, menus: list[Path] | None = None) -> Path | None:
    """The .exe of an installed program, looked up by name in the Start menu."""
    wanted = _plain(name).removesuffix(".exe").removesuffix(".lnk").strip()
    if len(wanted) < 2:
        return None
    best: tuple[int, Path] | None = None
    for menu in menus if menus is not None else _start_menus():
        if not menu.is_dir():
            continue
        for link in menu.rglob("*.lnk"):
            title = _plain(link.stem)
            if title != wanted and not title.startswith(wanted + " "):
                continue
            target = shortcut_target(link)
            if not target or not target.lower().endswith(".exe") or "uninst" in target.lower():
                continue
            rank = len(title) - len(wanted)  # the exact name wins over "name something"
            if Path(target).is_file() and (best is None or rank < best[0]):
                best = (rank, Path(target))
    return best[1] if best else None
