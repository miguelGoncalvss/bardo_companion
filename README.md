# Bardo — Local AI Desktop Companion

**Bardo** is a local-first desktop AI companion built with **Python + PySide6** and powered by **Ollama**. Everything — chat, memory, documents, voice — runs on your machine; nothing is sent to the cloud (the only exception, web search, is off by default).

> **Current release:** `v0.7` · default model `qwen3.5:4b` · see [ROADMAP.md](ROADMAP.md) for what is done and what is next.

---

## Highlights

| Area | What you get |
|---|---|
| **Chat** | Streaming Markdown with highlighted code, a **"Pensar"** toggle (reasoning on/off), visible reasoning that folds away when the answer starts, per-reply stats (time, tokens, tok/s, GPU), image attachments for vision models (button, drag & drop, Ctrl+V). |
| **Quick ask** | **Ctrl+Alt+B** from any app opens a floating box that answers in place; tray icon and desktop notifications. |
| **Memory** | SQLite conversations with token-aware context and rolling summaries; long-term memories recalled by **meaning** (local embeddings) + keywords. |
| **Knowledge** | Index folders of Markdown, text, code, **PDF** and **Word**; Bardo searches them with the `search_knowledge` tool and cites the source file. Past conversations are searchable too. |
| **Tools** | `get_system_info`, `list_processes`, `search_files`, `analyze_storage`, `open_application` (allowlist + confirmation), `search_knowledge`, `search_conversations`, `web_search` (off by default). Every call is validated and audited. |
| **System** | CPU/RAM/GPU/disk dashboard with history sparklines, VRAM and temperature, disk/RAM alerts, "Analisar meu PC", persistent activity feed, how much of the model sits on the GPU. |
| **Voice** | Hold-to-talk dictation (faster-whisper) and spoken replies (Piper), all offline. |
| **Personality** | Four styles (balanced, technical, friendly, teacher) plus your own instructions. |
| **Mascot** | A pixel-art bard that reacts to what happens in the chat: listening, thinking, writing, coding (nerd glasses), searching, saving a memory, dozing… |
| **Languages** | Portuguese (default) and English, switchable live. |

---

## Requirements

1. **Python 3.12+** (tested on 3.13) — not needed for the packaged `.exe`.
2. **Ollama** running locally: <https://ollama.com>. On first launch Bardo offers to download what is missing:
   - `qwen3.5:4b` (~3.3 GB) — chat model with vision and switchable reasoning.
   - `nomic-embed-text` (~274 MB) — embeddings for meaning-based search (runs on the CPU).

## Install & run (from source)

```bash
python -m venv .venv
.venv\Scripts\Activate.ps1        # Windows PowerShell
pip install -e .                  # core app
pip install -e ".[gpu,documents]" # optional: GPU stats, PDF/Word in the knowledge base
pip install -e ".[voice]"         # optional: dictation and spoken replies
python main.py
```

`pip install -r requirements.txt` still works for the core dependencies.

## Build the Windows executable

```bash
pip install -e ".[dev,gpu,documents]"
python packaging/build.py         # → dist/Bardo/Bardo.exe, then runs a self-test
```

The executable keeps settings and data in `%APPDATA%\Bardo`. Voice is not bundled (it would add several hundred MB); the voice controls hide themselves when it is absent.

## Data locations

| What | Where |
|---|---|
| Database | `%APPDATA%\Bardo\bardo.db` (an existing `D:\BARDODNB\bardo.db` keeps being used) — change it in **Settings** |
| Settings & log (from source) | `data/settings.json`, `data/bardo.log` |
| Attachments, voices | `%APPDATA%\Bardo\attachments`, `%APPDATA%\Bardo\voices` |
| Override everything | set `BARDO_DATA_DIR` to use another folder (separate profile) |

Database schema changes are applied automatically by `memory/migrations.py`; the previous file is copied to `bardo.backup-v<N>.db` first.

---

## Development

```bash
pip install -e ".[dev]"
git config core.hooksPath .githooks   # run ruff + mypy + pytest before each commit
pytest                                # all tests use mocked Ollama; no daemon needed
pytest --cov                          # coverage report
ruff check . && mypy ai config core memory monitoring tools localization interface knowledge voice main.py
```

### Architecture

```text
Bardo/
├── main.py                 # entry point (logging, --self-test)
├── config/settings.py      # AppSettings (pydantic) + data locations
├── localization/           # TranslationManager + pt_BR.json / en_US.json
├── ai/                     # Ollama client (chat, embed, pull, show), model manager, prompts/personality
├── core/                   # assistant turn loop, orchestrator, context + token budget, permissions, events
├── memory/                 # SQLAlchemy schema, migrations, conversation store, long-term memory, activity store
├── knowledge/              # embedder, document readers/chunker, knowledge base (index + search)
├── tools/                  # tool registry and the individual tools
├── monitoring/             # psutil telemetry, NVML GPU sampler, resource alerts
├── voice/                  # Whisper STT, mic recorder, Piper TTS, text cleanup
├── interface/              # PySide6 UI: main window, pages, components, theme, tray, quick window, workers
├── packaging/              # PyInstaller spec + build script
└── tests/                  # pytest suite (mocked HTTP, offscreen Qt)
```

**Design rules:** `ai/`, `core/`, `memory/`, `knowledge/`, `monitoring/`, `voice/` and `config/` never import the UI; Qt threading lives in `interface/workers.py`. Heavy optional features (GPU, documents, voice, embeddings) degrade gracefully when their package or model is missing.
