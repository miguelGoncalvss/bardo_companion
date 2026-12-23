# PyInstaller spec for Bardo (one-folder build, no console window).
# Build with:  python packaging/build.py
# Voice (faster-whisper / Piper) is left out to keep the download small; the app hides
# the voice controls automatically when those packages are absent.
from pathlib import Path

ROOT = Path(SPECPATH).parent

datas = [
    (str(ROOT / "localization" / "*.json"), "localization"),
    (str(ROOT / "interface" / "styles" / "assets" / "*.svg"), "interface/styles/assets"),
    (str(ROOT / "interface" / "styles" / "assets" / "Jersey20*"), "interface/styles/assets"),
    (str(ROOT / "interface" / "styles" / "assets" / "pixel" / "*.png"), "interface/styles/assets/pixel"),
    (str(ROOT / "plugins" / "examples" / "*.py"), "plugins/examples"),
]

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=["pynvml", "pypdf", "docx"],
    excludes=[
        "faster_whisper", "ctranslate2", "piper", "piper_tts", "onnxruntime", "av",
        "sounddevice", "tokenizers", "huggingface_hub", "tkinter", "matplotlib", "pytest",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Bardo",
    icon=str(ROOT / "packaging" / "bardo.ico"),
    console=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Bardo")
