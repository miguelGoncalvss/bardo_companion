"""Opens Ollama when it is installed on this computer but not running."""

from __future__ import annotations

import logging
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
START_TIMEOUT_S = 60.0
RETRY_AFTER_S = 120.0  # it did not open: do not insist at every message

_lock = threading.Lock()
_last_failure = 0.0


def is_local(base_url: str) -> bool:
    return (urlsplit(base_url).hostname or "").lower() in LOCAL_HOSTS


def is_listening(base_url: str, timeout: float = 0.5) -> bool:
    """Is anything answering at that address? (Quick: no request is made.)"""
    parts = urlsplit(base_url)
    host = parts.hostname or "localhost"
    port = parts.port or (443 if parts.scheme == "https" else 80)
    # Ollama listens on 127.0.0.1; asking "localhost" would first wait for ::1 to refuse.
    for address in ("127.0.0.1", "::1") if host == "localhost" else (host,):
        try:
            with socket.create_connection((address, port), timeout=timeout):
                return True
        except OSError:
            continue
    return False


def find_command() -> list[str] | None:
    """How to open Ollama here: its tray app without a window, or the bare server."""
    if sys.platform == "win32":
        for root in (os.environ.get("LOCALAPPDATA"), os.environ.get("PROGRAMFILES")):
            for folder in ("Programs/Ollama", "Ollama"):
                app = Path(root) / folder / "ollama app.exe" if root else None
                if app is not None and app.is_file():
                    return [str(app), "hidden"]
    found = shutil.which("ollama")
    return [found, "serve"] if found else None


def _environment() -> dict[str, str]:
    """Our environment plus the user's OLLAMA_* settings as they are now in Windows.

    Bardo may have been open since before the user moved the models to another disk; an
    Ollama that inherited the old values would find no models.
    """
    env = dict(os.environ)
    if sys.platform != "win32":
        return env
    import winreg

    keys = (
        (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
        (winreg.HKEY_CURRENT_USER, "Environment"),
    )
    for hive, path in keys:
        try:
            with winreg.OpenKey(hive, path) as key:
                for index in range(winreg.QueryInfoKey(key)[1]):
                    name, value, _kind = winreg.EnumValue(key, index)
                    if name.upper().startswith("OLLAMA_"):
                        env[name.upper()] = os.path.expandvars(str(value))
        except OSError:
            continue
    return env


def launch(command: list[str]) -> None:
    """Start it on its own: it goes on running after Bardo closes."""
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        command,
        env=_environment(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        creationflags=flags,
    )


def ensure_running(
    base_url: str,
    on_starting: Callable[[], None] | None = None,
    cancelled: Callable[[], bool] = lambda: False,
    timeout: float = START_TIMEOUT_S,
) -> bool:
    """Open Ollama if it is closed and wait until it answers. True when it is up.

    ``on_starting`` is called only when it really has to be opened. Another computer's
    Ollama is left alone. Safe to call from several threads: only one opens it.
    """
    global _last_failure
    if is_listening(base_url):
        return True
    if not is_local(base_url):
        return False
    with _lock:
        if is_listening(base_url):  # another thread opened it meanwhile
            return True
        if _last_failure and time.monotonic() - _last_failure < RETRY_AFTER_S:
            return False
        command = find_command()
        if command is None:
            return False
        logger.info("Ollama is not running: opening it.")
        if on_starting is not None:
            on_starting()
        try:
            launch(command)
        except OSError as exc:
            logger.warning("Could not open Ollama: %s", exc)
            _last_failure = time.monotonic()
            return False
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and not cancelled():
            if is_listening(base_url):
                logger.info("Ollama is up.")
                _last_failure = 0.0
                return True
            time.sleep(0.4)
        if not cancelled():
            logger.warning("Ollama did not answer within %.0f s of being opened.", timeout)
            _last_failure = time.monotonic()
        return False
