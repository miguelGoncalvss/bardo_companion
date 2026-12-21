"""Build the Windows executable: generates the mascot icon, runs PyInstaller, self-tests.

Usage:  python packaging/build.py [--installer]
Result: dist/Bardo/Bardo.exe (and dist/Bardo-<version>-setup.exe with --installer)
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def make_icon(target: Path) -> None:
    from PySide6.QtGui import QGuiApplication

    from interface.components import mascot_sprites as sprites
    from interface.components.mascot import HEAD_ROWS, _render

    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841 - QPixmap needs an app
    rows = tuple(sprites.IDLE[HEAD_ROWS[0] : HEAD_ROWS[1]])
    pixmap = _render(rows, 256 // len(rows[0]))
    if not pixmap.save(str(target), "ICO"):
        raise SystemExit(f"Could not write icon {target}")


def main() -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    icon = ROOT / "packaging" / "bardo.ico"
    make_icon(icon)
    print(f"icon: {icon}")
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", str(ROOT / "packaging" / "bardo.spec")],
        cwd=ROOT,
        check=True,
    )
    exe = ROOT / "dist" / "Bardo" / "Bardo.exe"
    print(f"built: {exe}")
    with tempfile.TemporaryDirectory() as profile:
        # Isolated profile: the self-test never touches the user's real settings/database.
        env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "BARDO_DATA_DIR": profile}
        # The very first launch of a fresh build can be slow while Windows Defender scans it.
        result = subprocess.run([str(exe), "--self-test"], env=env, timeout=300)
        log = Path(profile) / "bardo.log"
        if log.exists():
            print("".join(line for line in log.read_text(encoding="utf-8").splitlines(keepends=True)[-6:]))
    print(f"self-test exit code: {result.returncode}")
    if result.returncode == 0 and "--installer" in sys.argv:
        return build_installer()
    return result.returncode


def find_iscc() -> Path | None:
    import shutil

    found = shutil.which("ISCC") or shutil.which("iscc")
    if found:
        return Path(found)
    for base in (
        os.environ.get("PROGRAMFILES(X86)", ""),
        os.environ.get("PROGRAMFILES", ""),
        os.environ.get("LOCALAPPDATA", ""),
    ):
        for sub in ("Inno Setup 6", r"Programs\Inno Setup 6"):
            candidate = Path(base) / sub / "ISCC.exe"
            if base and candidate.is_file():
                return candidate
    return None


def build_installer() -> int:
    """Package dist/Bardo into a per-user setup.exe with Inno Setup."""
    from config.settings import APP_VERSION

    iscc = find_iscc()
    if iscc is None:
        print("Inno Setup not found. Install it (winget install JRSoftware.InnoSetup) and run again.")
        return 2
    script = ROOT / "packaging" / "installer.iss"
    subprocess.run([str(iscc), f"/DAppVersion={APP_VERSION}", str(script)], check=True)
    print(f"installer: {ROOT / 'dist' / f'Bardo-{APP_VERSION}-setup.exe'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
