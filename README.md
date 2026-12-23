# Bardo — Local AI Desktop Companion

**Bardo** is a local-first desktop AI companion built with **Python + PySide6** and powered by **Ollama**. Everything — chat, memory, documents, voice — runs on your machine; nothing is sent to the cloud. Three things go online, and each has its own switch: web search in the chat (off by default), web search for BardoCode, and the check for new versions (off by default).

> **Version:** `1.0` · default model `qwen3.5:4b` · see [ROADMAP.md](ROADMAP.md) for what is done and what is next.

![Bardo's home page: greeting, last conversations, daily briefing and system cards](docs/images/home.png)

| Dark | Light |
|---|---|
| ![Chat in the dark theme, with Bardo at his anvil](docs/images/chat-dark.png) | ![The same chat in the light theme](docs/images/chat-light.png) |

---

## Highlights

| Area | What you get |
|---|---|
| **Chat** | Streaming Markdown with highlighted code (one-click **copy**), a **"Pensar"** toggle (reasoning on/off), visible reasoning that folds away when the answer starts, per-reply stats (time, tokens, tok/s, GPU), image attachments for vision models (button, drag & drop, Ctrl+V), **regenerate**, **edit and resend**, **clickable sources** under answers, and "quer que eu lembre disso?" when you share a preference. |
| **BardoCode** | Pick **one project folder for a conversation** and Bardo works inside it on his own: lists, reads and searches files, creates folders, writes and edits code (up to 40 steps per request). He never leaves that folder, and `.git` is off limits. Every reply shows **what changed**, line by line, with one-click undo. Running the project's tests (`pytest` / `npm test`) **asks you every time**, inside the chat. |
| **History** | Search titles and message text, rename, pin to top, export to **Markdown** or **PDF**. |
| **Quick ask** | **Ctrl+Alt+B** from any app opens a floating box that answers in place; tray icon and desktop notifications. |
| **Memory** | SQLite conversations with token-aware context and rolling summaries; long-term memories kept as cards you can edit, recalled by **meaning** (local `bge-m3` embeddings, strong in Portuguese) + keywords. Duplicates merge themselves and contradictions ("moro em SP" × "moro em Campinas") ask which one holds. |
| **Notebook** | Sticky notes and tasks on Bardo's desk: edit in place, colour, tick, drag to reorder. Write *dentist tomorrow at 3pm* and he reminds you then; reminders can repeat. What is due today shows on Home. In the chat, *add to my list: milk, bread* or *remind me…* is written at once, without waiting for the model. |
| **Daily briefing** | When you open Bardo: today's reminders, the chat you left yesterday, a system alert — the mascot says it in one sentence, once a day. |
| **3D printing** | Open the sliced file (`.cxdlp`, `.cxdlpv4`, `.ctb`, `.goo`, Anycubic, `.sl1`) or an `.stl` and see what the print costs — resin, energy, wear of the machine, display and film, failures, your work — and what to charge. Bardo counts the hours and layers of your printer, and a Kanban in the notebook follows each job: to do, printing, cure and finish, paint, deliver. Behind it, Bardo works in his workshop. Ask in the chat: *what should I charge for 45 ml and 6h30?* — or anything about it: *how much did I earn last month? is there enough resin for the queue?* The sums are done by code; the model only gets the lines that answer. Or click Bardo in his workshop and he answers in a balloon. |
| **Knowledge** | Index folders of Markdown, text, code, **PDF** (scanned ones too, via OCR) and **Word**, up to 100 MB per file; Bardo searches them with the `search_knowledge` tool and cites the source file. Past conversations are searchable too. |
| **Tools** | `get_system_info`, `list_processes`, `search_files`, `read_file`, `analyze_storage`, `open_application`, `search_knowledge`, `search_conversations`, `notebook_add` / `notebook_list` / `notebook_done`, `print_quote` / `print_jobs` / `print_job_add` / `print_job_move`, `set_reminder` / `list_reminders` / `cancel_reminder`, `save_note`, `capture_screen`, `read_clipboard`, `web_search` (off by default). Anything that touches your screen, clipboard, files or apps asks first, **inside the conversation**: a folder or program Bardo does not have access to yet is one click away. After he reads something of yours, a web search with words you did not type is shown to you before it is sent. Every call is validated and audited. |
| **System** | CPU/RAM/GPU/disk dashboard with history sparklines, VRAM and temperature, disk/RAM alerts (at most one notification a day), Ollama opened by itself when it is closed, "Analisar meu PC", persistent activity feed, how much of the model sits on the GPU, and a warning when other AI apps (AnythingLLM, LM Studio…) crowd the GPU. |
| **Data** | One-click backup (.zip) and restore, in-app log viewer. |
| **Appearance** | A System 7 look (striped panes on a desk, pixel titles, control panels) with modern text for reading. Day, night or the same as Windows; text size 90–150%. |
| **Models** | Optional routing: simple messages to the fast model, hard ones (Pensar, documents, long/code/analysis) to a strong model you pick. Code goes to a coding model, and the **"Programador"** button calls a slower one that reasons first. |
| **Plugins** | Drop a `.py` defining `bardo_tools()` into `%APPDATA%\Bardo\plugins` and enable it on the Tools page (example: `plugins/examples/roll_dice.py`). |
| **Keyboard** | Ctrl+N new chat · Ctrl+L message field · Ctrl+K search chats · Ctrl+R regenerate · Esc stop · Ctrl+1…7 pages · Ctrl+T new note · F6 regions · Ctrl+Alt+B quick ask · F1 list. Full keyboard navigation with visible focus. |
| **Voice** | Hold-to-talk dictation (faster-whisper) and spoken replies (Piper), all offline. |
| **Personality** | Four styles (balanced, technical, friendly, teacher), **styles you create** (name + traits), plus your own instructions. |
| **Mascot** | A pixel-art bard with his own stage: he breathes, blinks, follows the mouse, plays the lute, walks to the shelf to look things up, hammers code on an anvil, mixes a potion while the tests run and celebrates when they pass. He dresses for the topic: sunglasses for travel, chef's hat for recipes, headphones for music, grad cap for studying. |
| **Languages** | Portuguese (default) and English, switchable live. |

---

## Requirements

1. **Python 3.12+** (tested on 3.13) — not needed for the packaged `.exe`.
2. **Ollama** running locally: <https://ollama.com>. On first launch Bardo offers to download what is missing:
   - `qwen3.5:4b` (~3.3 GB) — chat model with vision and switchable reasoning.
   - `bge-m3` (~1.2 GB) — multilingual embeddings for meaning-based search (runs on the CPU).
3. *Optional:* **Tesseract OCR** to read scanned PDFs (`winget install UB-Mannheim.TesseractOCR`). Bardo finds it on its own; English and Portuguese (`por.traineddata` in its `tessdata` folder) are used when installed. About 2 s per page; recognized pages are cached in `data/ocr_cache/`, so an interrupted book resumes where it stopped.

## Install & run (from source)

```bash
python -m venv .venv
.venv\Scripts\Activate.ps1        # Windows PowerShell
pip install -e .                  # core app
pip install -e ".[gpu,documents]" # optional: GPU stats, PDF/Word in the knowledge base
pip install -e ".[voice]"         # optional: dictation and spoken replies
python main.py
```

`pip install -r requirements.txt` still works for the core dependencies. Add `-c constraints.txt` to get exactly the versions this release was tested with.

## Build the Windows executable

```bash
pip install -e ".[dev,gpu,documents]"
python packaging/build.py         # → dist/Bardo/Bardo.exe, then runs a self-test
python packaging/build.py --installer   # also dist/Bardo-<version>-setup.exe (needs Inno Setup 6)
```

The executable keeps settings and data in `%APPDATA%\Bardo`. Voice is not bundled (it would add several hundred MB); the voice controls hide themselves when it is absent.

## Data locations

| What | Where |
|---|---|
| Database | `%APPDATA%\Bardo\bardo.db` (an existing `D:\BARDODNB\bardo.db` keeps being used) — change it in **Settings** |
| Settings & log (from source) | `data/settings.json`, `data/bardo.log` |
| Attachments, voices | `%APPDATA%\Bardo\attachments`, `%APPDATA%\Bardo\voices` |
| Notes written by Bardo | `Documents\Bardo Notas` (part of the knowledge base) |
| Backups | wherever you save them (Settings → Dados); restores keep `bardo.before-restore-<time>.db` |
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

## Credits

Titles and buttons use the font [Jersey 20](https://github.com/scfried/soft-type-jersey), under the SIL Open Font License (`interface/styles/assets/Jersey20-OFL.txt`).
