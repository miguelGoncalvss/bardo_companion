"""Application configuration and persistent settings management."""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator

logger = logging.getLogger(__name__)

SupportedLanguage = Literal["pt_BR", "en_US"]
# Where earlier versions kept the database on this author's machine. Still honoured
# when it exists so upgrading never "loses" an existing database.
LEGACY_DATABASE_PATH = r"D:\BARDODNB\bardo.db"


def get_user_data_dir() -> Path:
    """Per-user application data folder (%APPDATA%\\Bardo, ~/Library/..., ~/.local/share/...).

    ``BARDO_DATA_DIR`` overrides it (isolated profiles, packaging self-tests).
    """
    override = os.environ.get("BARDO_DATA_DIR")
    if override:
        return Path(override)
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "Bardo"


def default_database_path() -> str:
    """Default database file: the legacy location if it already exists, else the user data dir."""
    if not os.environ.get("BARDO_DATA_DIR") and Path(LEGACY_DATABASE_PATH).exists():
        return LEGACY_DATABASE_PATH
    return str(get_user_data_dir() / "bardo.db")


DEFAULT_DATABASE_PATH = default_database_path()


def get_project_root() -> Path:
    """Return the root directory of the Bardo project."""
    return Path(__file__).resolve().parent.parent


APP_VERSION = "1.0.0"


def is_frozen() -> bool:
    """True when running from the PyInstaller executable."""
    return bool(getattr(sys, "frozen", False))


def get_default_data_dir() -> Path:
    """Directory for settings, logs and legacy data.

    From source it is the project's data/ folder; inside the executable the install
    folder may not be writable, so the per-user data folder is used instead.
    """
    use_user_dir = is_frozen() or bool(os.environ.get("BARDO_DATA_DIR"))
    data_dir = get_user_data_dir() if use_user_dir else get_project_root() / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def resolve_database_path(path_value: str | Path | None) -> Path:
    """Resolve a configured database file or directory path into a concrete .db file Path."""
    if path_value is None or not str(path_value).strip():
        return get_default_data_dir() / "bardo.db"
    candidate = Path(str(path_value).strip())
    if candidate.suffix.lower() in {".db", ".sqlite", ".sqlite3"}:
        return candidate
    return candidate / "bardo.db"


def get_default_authorized_directories() -> list[str]:
    """Return safe initial directories the user commonly searches (Documents/Desktop if present)."""
    home = Path.home()
    candidates = [home / "Documents", home / "Desktop"]
    existing = [str(p.resolve()) for p in candidates if p.exists() and p.is_dir()]
    return existing or [str(get_project_root())]


def get_default_allowed_applications() -> dict[str, str]:
    """Return a conservative, shell-free default allowlist of desktop applications."""
    import os

    if os.name == "nt":
        return {
            "notepad": "notepad.exe",
            "calculator": "calc.exe",
            "explorer": "explorer.exe",
        }
    return {}


class WorkshopRules(BaseModel):
    """The user's own prices for 3D printing (the defaults are only examples)."""

    kwh_price: float = Field(default=0.95, ge=0.0, le=100.0)
    waste_percent: float = Field(default=10.0, ge=0.0, le=200.0)  # left in the vat, cleaned away
    failure_percent: float = Field(default=10.0, ge=0.0, le=200.0)
    supplies_per_print: float = Field(default=3.0, ge=0.0, le=10000.0)  # alcohol, gloves, paper
    hour_price: float = Field(default=20.0, ge=0.0, le=10000.0)  # washing, supports, sanding
    paint_hour_price: float = Field(default=30.0, ge=0.0, le=10000.0)
    margin_percent: float = Field(default=50.0, ge=0.0, le=1000.0)
    fee_percent: float = Field(default=0.0, ge=0.0, le=90.0)  # marketplace, card
    round_to: float = Field(default=1.0, ge=0.0, le=100.0)
    # What the customer reads on the quote.
    shop_name: str = Field(default="", max_length=200)
    shop_contact: str = Field(default="", max_length=200)
    shop_logo: str = Field(default="", max_length=1000)  # a picture's path ("" = the printed cube)
    quote_payment: str = Field(default="", max_length=300)
    quote_notes: str = Field(default="", max_length=600)
    quote_days: int = Field(default=7, ge=0, le=365)  # how long the price holds (0 = not said)
    reviewed: bool = Field(default=False)  # the user looked at these numbers


class AppSettings(BaseModel):
    """Validated user and runtime settings for Bardo."""

    language: SupportedLanguage = Field(default="pt_BR")
    ollama_base_url: str = Field(default="http://localhost:11434")
    default_model: str = Field(default="qwen3.5:4b")
    request_timeout_seconds: float = Field(default=120.0, ge=5.0, le=600.0)
    connect_timeout_seconds: float = Field(default=3.0, ge=1.0, le=60.0)
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_context_messages: int = Field(default=30, ge=2, le=200)
    enable_long_term_memory: bool = Field(default=True)
    max_recalled_memories: int = Field(default=8, ge=0, le=30)
    database_path: str = Field(default=DEFAULT_DATABASE_PATH)
    enable_tools: bool = Field(default=True)
    authorized_directories: list[str] = Field(default_factory=get_default_authorized_directories)
    allowed_applications: dict[str, str] = Field(default_factory=get_default_allowed_applications)
    disabled_tools: list[str] = Field(default_factory=list)
    workshop: WorkshopRules = Field(default_factory=WorkshopRules)
    auto_scroll: bool = Field(default=True)
    # Tokens of context Ollama keeps per request (its own default is only 4096).
    context_window: int = Field(default=16384, ge=2048, le=131072)
    # Keep the model loaded in memory between messages (0 = Ollama default of 5 min).
    keep_alive_minutes: int = Field(default=30, ge=0, le=1440)
    # "Calibrar desempenho": layers on the GPU and CPU threads that ran fastest for
    # ``calibrated_for`` ("model@context"); ignored for any other model or context size.
    gpu_layers: int | None = Field(default=None, ge=0, le=999)
    cpu_threads: int | None = Field(default=None, ge=1, le=256)
    calibrated_for: str = Field(default="")
    calibration_summary: str = Field(default="")
    # One calibration per "model@context": {"num_gpu": int|None, "num_thread": int|None, "summary": str}.
    calibrations: dict[str, dict] = Field(default_factory=dict)
    # Load the model when Bardo opens and keep it ready while Bardo is open.
    keep_model_ready: bool = Field(default=True)
    # Local embedding model (runs on the CPU) for meaning-based memory and document search.
    embedding_model: str = Field(default="bge-m3")
    semantic_search: bool = Field(default=True)
    # Folders indexed into the local knowledge base (their files are read and embedded).
    knowledge_directories: list[str] = Field(default_factory=list)
    # The only tool that sends data off the machine; stays off until switched on.
    web_search_enabled: bool = Field(default=False)
    # Tone preset (see ai/prompts.PERSONALITY_PRESETS) and the user's own instructions.
    personality_preset: str = Field(default="balanced")
    personality_instructions: str = Field(default="", max_length=1500)
    # Styles the user made: [{"name", "description", "traits": [..]}]; preset "custom:<name>".
    custom_styles: list[dict] = Field(default_factory=list)
    # Ctrl+Alt+B opens the quick-ask box from any app (Windows).
    global_hotkey_enabled: bool = Field(default=True)
    # Open Bardo when Windows starts (an entry under HKCU\...\Run).
    start_with_windows: bool = Field(default=False)
    # Open Ollama when it is installed here but closed.
    auto_start_ollama: bool = Field(default=True)
    # When each resource warning ("disk", "ram") was last notified (ISO time).
    alerts_notified: dict[str, str] = Field(default_factory=dict)
    # Look for a newer Bardo on GitHub when it opens (off by default: it goes online).
    check_updates: bool = Field(default=False)
    # Encrypt the database whenever Bardo is closed (see core.db_crypto).
    encrypt_database: bool = Field(default=False)
    last_update_seen: str = Field(default="")
    # Main sidebar: "auto" (full only on wide windows), "collapsed" (icons) or "expanded".
    sidebar_mode: str = Field(default="auto", pattern="^(auto|collapsed|expanded)$")
    # Desktop notification when a reply finishes while Bardo is not in focus.
    notify_on_reply: bool = Field(default=True)
    # Voice (optional extras): Whisper size for dictation, and speaking replies aloud.
    stt_model: str = Field(default="base")
    auto_send_dictation: bool = Field(default=False)
    auto_speak_replies: bool = Field(default=False)
    # Folder where save_note writes Markdown notes (also part of the knowledge base).
    notes_directory: str = Field(default_factory=lambda: str(Path.home() / "Documents" / "Bardo Notas"))
    # A copy of the database and settings every week (paused while the database is encrypted).
    auto_backup: bool = Field(default=True)
    backup_directory: str = Field(default_factory=lambda: str(Path.home() / "Documents" / "Bardo Backups"))
    # Folder where clean_image_metadata saves the metadata-free copies of images.
    clean_images_directory: str = Field(
        default_factory=lambda: str(Path.home() / "Documents" / "Bardo" / "imagens_limpas")
    )
    # Model routing: hard messages (Pensar on, documents, long/code/analysis requests) go
    # to ``strong_model``; everything else to ``default_model``. Off until enabled.
    model_routing: bool = Field(default=False)
    strong_model: str = Field(default="")
    # Memory contradictions the user said are both true (keys from memory.organizer.Conflict).
    dismissed_conflicts: list[str] = Field(default_factory=list)
    # "Quer que eu lembre disso?" offers left unanswered in a chat: [{"text", "category"}].
    memory_suggestions: list[dict] = Field(default_factory=list)
    # Day (ISO date) the mascot last told the daily briefing, so it speaks once a day.
    last_briefing_date: str = Field(default="")
    # Tool plugins the user switched on (file names in the plugins folder, without .py).
    enabled_plugins: list[str] = Field(default_factory=list)
    # Appearance (applied at start-up): "dark" | "light", and text size 0.9–1.25.
    theme: str = Field(default="dark")
    ui_scale: float = Field(default=1.0, ge=0.8, le=1.5)
    # No transitions or mascot animation (Configurações › Aparência › Reduzir movimento).
    reduce_motion: bool = Field(default=False)
    # The mascot's little stage beside the chat (shown when the window leaves room for it).
    mascot_stage: bool = Field(default=True)
    # The first-run assistant is shown once, only if Ollama or a model is missing.
    first_run_done: bool = Field(default=False)
    # "Pensar" toggle in the chat: let the model reason before answering (slower).
    think_enabled: bool = Field(default=False)
    # With "Pensar" off, still reason first on hard requests (see core.router.needs_thinking).
    auto_think: bool = Field(default=True)
    # Model for programming (slower, better at code); "" = none. Code requests go to it by
    # themselves when ``auto_coding`` is on; the chat's "Programador" button forces it.
    coding_model: str = Field(default="")
    auto_coding: bool = Field(default=True)
    # The chat's "Programador" button: a slower, better coder that reasons first ("" = coding_model).
    coding_model_heavy: str = Field(default="")
    # Where "@arquivo.py" in a message is looked up first (then authorized/knowledge folders).
    project_directory: str = Field(default="")
    # BardoCode (chats with a project folder) may search the web for solutions by itself.
    project_web_search: bool = Field(default=True)

    @field_validator("ollama_base_url")
    @classmethod
    def normalize_base_url(cls, value: str) -> str:
        cleaned = value.strip().rstrip("/")
        if not cleaned.startswith(("http://", "https://")):
            raise ValueError("Ollama URL must start with http:// or https://")
        return cleaned

    @field_validator("default_model")
    @classmethod
    def validate_model_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Model name cannot be empty")
        return cleaned

    @field_validator("database_path")
    @classmethod
    def normalize_database_path(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            return DEFAULT_DATABASE_PATH
        return str(resolve_database_path(cleaned))


class SettingsStore:
    """Loads and persists AppSettings to a local JSON file."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (get_default_data_dir() / "settings.json")

    def load(self) -> AppSettings:
        """Load settings from disk, falling back to defaults if absent or invalid."""
        if not self.path.exists():
            return AppSettings()

        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return AppSettings.model_validate(raw)
        except Exception as exc:
            logger.warning("Failed to load settings from %s: %s. Using defaults.", self.path, exc)
            return AppSettings()

    def save(self, settings: AppSettings) -> None:
        """Persist validated settings to disk."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = settings.model_dump(mode="json")
        self.path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        logger.info("Settings saved to %s", self.path)
