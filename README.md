# BARDO — Local AI Desktop Companion

**Bardo** is a local-first desktop AI companion built in Python with **PySide6** and powered by **Qwen3:4B** through **Ollama**. It is designed as a modular personal intelligence platform — privacy-first, cloud-free, and engineered for clean extensibility toward persistent memory, controlled tools, and OS integration.

> **Current release:** `v0.3 — Tools`

---

## Features Implemented

### v0.3 — Modular Tool Engine & Permissions (`tools/`, `core/permissions.py`)
- **Modular Tool Registry (`tools/registry.py`)**
  - Pydantic argument validation for every tool call and automatic Ollama JSON schema generation.
  - Structured multi-round tool-calling loop in `BardoAssistant` with automatic fallback if a model does not support tools.
- **Four Initial Controlled Tools**
  - `get_system_info`: on-demand CPU, RAM, disk, OS, processor, and local date/time readout.
  - `search_files`: filename substring/glob search strictly confined to user-authorized directories (blocks path traversal).
  - `open_application`: allowlist-only application launcher (`shell=False`, shell binaries hard-blocked, requires explicit user confirmation dialog).
  - `analyze_storage`: disk utilization and top largest files/directories inside authorized directories.
- **Permissions, Allowlists & Audit Log (`interface/pages/tools_page.py`, SQLite `tool_audit_logs`)**
  - Visible security policy, per-tool enable/disable toggles, interactive folder authorization, allowlist management, and persistent SQLite audit trail.

### v0.2 — Memory Engine (SQLite + SQLAlchemy)
- **SQLite Persistent Database (`memory/database.py`)**
  - Stores conversations, messages, and long-term memories locally in `D:\BARDODNB\bardo.db` by default (configurable in **Settings**, WAL mode + foreign keys).
  - Schema includes dedicated `embedding_json` and `embedding_model` columns ready for future semantic search.
  - Automatic one-time migration of legacy v0.1 `data/conversations.json` into SQLite.
- **Short-Term Memory (`memory/short_term.py`, `memory/conversation_store.py`)**
  - Active conversation windowing, multi-session recovery across restarts, creation, clearing, and deletion.
- **Long-Term Memory (`memory/long_term.py`)**
  - Selective persistence of user preferences, explicit requests (`"Lembre que..."`, `"Remember that..."`), and facts — ordinary chat messages are never blindly stored.
  - Deduplication, tagging, importance ranking (1–5), access tracking, and relevance-based prompt recall across conversations.
- **Memory Management Interface (`interface/pages/memory_page.py`)**
  - Live telemetry counters, manual memory creation (category, importance, tags), search & category filtering, and individual memory deletion.

### v0.1 — First Contact

- **Futuristic Sci-Fi Minimalist Desktop Interface (PySide6)**
  - Dark navy and obsidian surfaces with cyan / electric-blue luminous highlights.
  - Five-section sidebar navigation (**Home**, **Chat**, **Memory**, **Tools**, **Settings**).
  - Animated custom-painted **AI Status Indicator** reflecting Bardo's 5 operational states: `IDLE`, `THINKING`, `EXECUTING`, `SUCCESS`, `ERROR`.
- **Independent Ollama AI Engine (`ai/`)**
  - Zero PySide6 dependency; built on `httpx` and `pydantic`.
  - Connects to `http://localhost:11434` using `/api/chat` with streaming enabled (`stream: true`).
  - Uses `qwen3.5:4b` by default (its reasoning can be switched off with the chat's "Think" toggle) and discovers locally installed models via `/api/tags`.
  - Structured tool-call response parsing ready for v0.3 without hardcoding model-specific logic.
  - Cooperative + socket-level cancellation (**Stop** button immediately aborts active generation).
  - Graceful handling of offline Ollama or missing models with actionable troubleshooting instructions.
- **Responsive Streaming Chat**
  - Background `QThread` workers so the UI never freezes during inference.
  - Real-time streaming with Markdown rendering and Pygments syntax-highlighted code blocks.
  - Multi-conversation history persisted locally in `data/conversations.json` (new, switch, clear, delete).
  - Auto-scroll toggle and quick command input from the Home dashboard.
- **Bilingual Internationalization (PT-BR & EN-US)**
  - Centralized `TranslationManager` loading `localization/pt_BR.json` and `localization/en_US.json`.
  - Portuguese (`pt_BR`) as default language; live runtime language switching in **Settings** without restarting.
  - System prompt instructs Bardo to reply in whichever language the user writes.
- **Bardo Personality**
  - Configurable `PersonalityProfile` in `ai/prompts.py` — intelligent, curious, friendly, slightly sarcastic when appropriate, technically sharp, never fabricating execution results.
- **Real-Time Local Telemetry (`monitoring/`)**
  - Independent `psutil` monitor displaying CPU, RAM, and disk usage on the Home dashboard without flooding the LLM context.
- **Automated Test Suite (`tests/`)**
  - Mocked unit tests for `OllamaClient`, `ModelManager`, `BardoAssistant`, `ContextManager`, `BardoOrchestrator`, `TranslationManager`, and `SystemMonitor` (no live Ollama instance required).

---

## Prerequisites

1. **Python 3.12+** (tested on Python 3.13)
2. **Ollama** installed locally: [https://ollama.com](https://ollama.com)
3. Pull the default model:

```bash
ollama pull qwen3.5:4b
```

Make sure the Ollama service is running (`ollama serve` or the Ollama desktop tray service).

---

## Installation & Running

```bash
# 1. (Optional) Create and activate a virtual environment
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# Linux / macOS:
source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Launch Bardo
python main.py
```

---

## Running Tests & Verification

All tests use mocked HTTP transports and run without requiring a running Ollama daemon:

```bash
pytest
```

Syntax verification:

```bash
python -m compileall main.py config localization ai core monitoring interface tests
```

---

## Project Architecture

```text
Bardo/
├── main.py                     # Desktop entry point & logging setup
├── requirements.txt            # Python dependencies
├── pyproject.toml              # Pytest configuration
├── config/
│   └── settings.py             # Pydantic AppSettings & JSON persistence
├── localization/
│   ├── i18n.py                 # Centralized TranslationManager (observable)
│   ├── pt_BR.json              # Portuguese (Brazil) strings
│   └── en_US.json              # English (US) strings
├── ai/
│   ├── schemas.py              # Pydantic models (ChatMessage, ToolCall, StreamChunk, etc.)
│   ├── ollama_client.py        # Pure HTTPX Ollama client (streaming + cancellation + tool calls)
│   ├── model_manager.py        # Active model & discovered model catalog
│   └── prompts.py              # PersonalityProfile & system prompt builder
├── core/
│   ├── states.py               # Operational states (IDLE, THINKING, EXECUTING, SUCCESS, ERROR)
│   ├── events.py               # Localized session activity log
│   ├── context.py              # Conversation model, context windowing & JSON store
│   ├── assistant.py            # Conversational turn & stream lifecycle
│   └── orchestrator.py         # Non-UI coordinator wiring config, AI, state & history
├── memory/
│   ├── database.py             # SQLAlchemy 2.0 + SQLite schema (embedding-ready)
│   ├── conversation_store.py   # SQLite persistent conversation repository & JSON migration
│   ├── short_term.py           # Active conversation & context window management
│   └── long_term.py            # Explicit/preference/fact long-term memory & recall
├── tools/
│   ├── registry.py             # Modular ToolRegistry, validation, confirmation & audit hook
│   ├── system_info.py          # get_system_info tool
│   ├── file_search.py          # search_files tool (authorized directories only)
│   ├── app_launcher.py         # open_application tool (allowlist + confirmation)
│   └── storage_analyzer.py     # analyze_storage tool (authorized directories only)
├── monitoring/
│   └── system_monitor.py       # Independent psutil hardware telemetry
├── interface/
│   ├── main_window.py          # PySide6 shell, sidebar, timers & worker coordination
│   ├── workers.py              # QThread workers for health checks & streaming chat
│   ├── styles/theme.py         # Sci-fi minimalism QSS stylesheet & palette
│   ├── components/             # StatusIndicator, Sidebar, MetricCard, ChatMessage, MarkdownRenderer
│   └── pages/                  # Home, Chat, Memory (v0.2 preview), Tools (v0.3 preview), Settings
├── tests/                      # Automated unit tests with HTTPX MockTransport
└── data/                       # Local runtime settings, conversation history & logs (gitignored)
```

### Key Architectural Decisions

- **Strict UI/Core Separation:** `ai/`, `core/`, `monitoring/`, `config/`, and `localization/` never import `PySide6`. All Qt threading and signal/slot bridging lives exclusively in `interface/workers.py`.
- **Storage Protocol Ready for v0.2:** `ContextManager` depends on a `ConversationRepository` protocol (`JsonConversationRepository` in v0.1), enabling a clean transition to SQLite + SQLAlchemy in v0.2.
- **Model-Agnostic AI Layer:** Tool-call parsing and optional reasoning/thinking fields follow Ollama's standard `/api/chat` response schema without hardcoding model names.

---

## Roadmap

- [x] **v0.1 — First Contact:** Sci-fi PySide6 UI, Ollama + Qwen3:4B streaming chat, PT-BR/EN-US localization, personality, conversation history, live telemetry, mocked tests.
- [x] **v0.2 — Memory:** SQLite + SQLAlchemy persistence, short-term & long-term memory engine, explicit memory capture & recall, memory inspection and deletion UI.
- [x] **v0.3 — Tools:** Modular tool registry (`get_system_info`, `search_files`, `open_application`, `analyze_storage`), strict argument validation, user confirmation prompts, SQLite audit logging, and interactive Permissions UI.
- [ ] **v0.4 — System Awareness:** Expanded resource dashboard, AI-assisted system analysis, persistent activity history.
- [ ] **v0.5 — Personality & Interaction:** Configurable personality UI, voice I/O, notifications, global shortcuts.
