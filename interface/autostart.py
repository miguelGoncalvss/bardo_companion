"""Start Bardo with Windows: a value under HKCU\\...\\Run (no admin rights needed)."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "Bardo"


def launch_command() -> str:
    """How Windows should start Bardo: the executable, or pythonw + main.py from source."""
    from config.settings import is_frozen

    if is_frozen():
        return f'"{sys.executable}"'
    python = Path(sys.executable)
    windowless = python.with_name("pythonw.exe")
    interpreter = windowless if windowless.is_file() else python
    main = Path(__file__).resolve().parent.parent / "main.py"
    return f'"{interpreter}" "{main}"'


def is_enabled() -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, VALUE_NAME)
            return True
    except OSError:
        return False


def set_enabled(enabled: bool) -> bool:
    """Add or remove the Run entry; returns False when it could not be changed."""
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, launch_command())
            else:
                try:
                    winreg.DeleteValue(key, VALUE_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError as exc:
        logger.warning("Could not change start-with-Windows: %s", exc)
        return False
