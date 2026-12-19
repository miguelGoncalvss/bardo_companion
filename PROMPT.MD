# PROJECT: BARDO — Local AI Desktop Companion

Act as a Senior Software Engineer and Software Architect. Your task is to design and implement a complete, modular desktop AI assistant called **Bardo**.

Do not create a generic chatbot. Build a local-first AI companion with its own identity, personality, memory architecture, and the ability to interact with the user's computer through controlled tools.

The project should prioritize functionality, clean architecture, extensibility, and an enjoyable user experience.

---

# 1. PROJECT VISION

**Name:** Bardo

**Concept:** A local AI companion that runs on the user's computer, powered by Qwen3:4B through Ollama.

Bardo should be capable of:
- Natural conversations.
- Remembering useful information about the user.
- Understanding user intentions.
- Executing authorized computer operations.
- Monitoring system resources.
- Using modular tools.
- Developing a recognizable personality.

The application must work locally without requiring cloud AI APIs.

The long-term goal is to create an extensible personal intelligence platform that could eventually integrate with operating systems such as MigOS.

# 2. TECHNOLOGY STACK

Use the following technologies:

- Python 3.12+
- PySide6 — Desktop interface.
- Ollama — Local LLM runtime.
- Qwen3:4B — Default AI model.
- Requests or HTTPX — Ollama API communication.
- SQLite — Persistent memory and conversation history.
- SQLAlchemy — Database management.
- Pydantic — Data validation.
- psutil — System monitoring.
- pytest — Automated tests.
- PyInstaller — Future executable packaging.

Default Ollama endpoint:

http://localhost:11434

Default model:

qwen3:4b

Use Ollama's `/api/chat` endpoint with streaming enabled.

Support tool calling through the model's structured tool-call responses.

Do not hardcode model-specific behavior into the application architecture.

# 3. VISUAL IDENTITY

Create a premium futuristic desktop interface.

Visual direction: Sci-fi minimalism.

Design characteristics:
- Dark navy and almost-black backgrounds.
- Cyan and electric blue highlights.
- Subtle glowing elements.
- Modern typography.
- Minimalist icons.
- Smooth transitions.
- Rounded panels.
- Clean spacing.
- Subtle animations.

Avoid excessive cyberpunk aesthetics or visual clutter.

The application should feel like a sophisticated personal AI operating environment.

## Main interface

Create a sidebar with:

1. Home
2. Chat
3. Memory
4. Tools
5. Settings

The main dashboard should contain:

- Bardo identity and greeting.
- AI connection status.
- Current model.
- CPU usage.
- RAM usage.
- Disk usage.
- Recent activity.
- Quick command input.

The chat interface should support:
- User and assistant message separation.
- Streaming responses.
- Markdown rendering.
- Code formatting.
- Auto-scroll.
- Stop generation.
- Clear conversation.
- Conversation history.

Create a visually distinctive AI status indicator.

Bardo must have the following operational states:

- IDLE: Waiting for interaction.
- THINKING: Processing a request.
- EXECUTING: Running an authorized tool.
- SUCCESS: Operation completed.
- ERROR: Something went wrong.

The status indicator should visually change according to the current state.

# 4. LANGUAGE SUPPORT

The interface must support both Portuguese and English.

Implement a centralized internationalization system.

Requirements:
- Language selector in Settings.
- Portuguese as the initial language.
- English as an alternative.
- All interface labels must use translation dictionaries.
- The assistant should automatically respond in the language used by the user.

Do not duplicate interface code to implement different languages.

# 5. AI ENGINE

Create an independent AI engine responsible for communication with Ollama.

Responsibilities:
- Check Ollama availability.
- Retrieve installed models.
- Select the active model.
- Send conversation messages.
- Stream generated responses.
- Handle errors and timeouts.
- Support tool calling.
- Allow generation cancellation.
- Manage conversation context.

The AI engine must not depend on PySide6.

Implement asynchronous or background execution so that the desktop interface never freezes during inference.

Use proper Qt threading and signal/slot communication.

Never claim that an operation was completed if it was not actually executed.

# 6. PERSONALITY SYSTEM

Bardo should have a distinctive personality.

Initial personality:

You are Bardo, a local AI companion running on the user's computer.

PERSONALITY:
- Intelligent and curious.
- Friendly and approachable.
- Slightly sarcastic when appropriate.
- Technically knowledgeable.
- Direct and humorous.
- Never unnecessarily formal.

BEHAVIOR:
- Understand the user's intentions.
- Use available tools when appropriate.
- Explain technical operations clearly.
- Never fabricate execution results.
- Ask permission before sensitive operations.
- Remember useful information when explicitly requested.
- Maintain conversational context.

IDENTITY:
You are Bardo.
You are a local intelligence designed to help, explore and create.

Make the personality configurable in future versions.

# 7. MEMORY ENGINE

Implement a persistent memory system using SQLite.

Separate memory into:

**Short-term memory**
- Current conversation.
- Recent messages.
- Context management.

**Long-term memory**
- User preferences.
- Explicitly saved information.
- Important facts.
- Relevant interaction history.

Requirements:
- Save conversations persistently.
- Recover previous conversations.
- Allow users to inspect stored memories.
- Allow users to delete individual memories.
- Avoid saving every message as a permanent memory.
- Prioritize information explicitly requested to be remembered.

Create a clean database architecture that can later support semantic search and embeddings.

# 8. TOOL ENGINE

Create a modular tool registry.

Every tool must have:
- Unique name.
- Description.
- Validated arguments.
- Execution handler.
- Permission requirements.
- Structured execution result.

Initial tools:

**get_system_info**
Returns:
- CPU usage.
- RAM usage.
- Disk usage.
- Operating system.
- Processor information.

**search_files**
Searches for files by name in user-authorized directories.

**open_application**
Opens applications from an explicitly configured allowlist.

**analyze_storage**
Analyzes disk usage and identifies large directories and files.

The AI should decide when a tool is useful and request its execution through structured tool calls.

Never directly execute arbitrary code generated by the LLM.

SECURITY REQUIREMENTS:

- No unrestricted shell execution.
- No arbitrary file deletion.
- No unrestricted filesystem access.
- Validate every tool argument.
- Require explicit user confirmation for sensitive actions.
- Log tool executions.
- Make permissions visible in the interface.

# 9. SYSTEM AWARENESS

Create a monitoring module using psutil.

Display real-time:
- CPU usage.
- RAM usage.
- Disk utilization.
- Available memory.
- System information.

Monitoring must run independently of the AI engine.

Do not continuously send monitoring information to the LLM unless needed for a specific request.

The AI should be able to retrieve current system information through its tools.

# 10. PROJECT ARCHITECTURE

Use a modular structure similar to:

Bardo/
│
├── main.py
├── requirements.txt
├── README.md
├── .gitignore
│
├── ai/
│   ├── ollama_client.py
│   ├── model_manager.py
│   └── prompts.py
│
├── core/
│   ├── assistant.py
│   ├── orchestrator.py
│   ├── context.py
│   ├── permissions.py
│   └── events.py
│
├── memory/
│   ├── database.py
│   ├── conversation_store.py
│   ├── short_term.py
│   └── long_term.py
│
├── tools/
│   ├── registry.py
│   ├── system_info.py
│   ├── file_search.py
│   ├── app_launcher.py
│   └── storage_analyzer.py
│
├── monitoring/
│   └── system_monitor.py
│
├── interface/
│   ├── main_window.py
│   ├── pages/
│   │   ├── home_page.py
│   │   ├── chat_page.py
│   │   ├── memory_page.py
│   │   ├── tools_page.py
│   │   └── settings_page.py
│   ├── components/
│   ├── styles/
│   └── assets/
│
├── localization/
│   ├── pt_BR.json
│   └── en_US.json
│
├── tests/
│
└── data/

You may improve this structure when technically justified.

Keep business logic, AI communication, database operations, and UI code completely separated.

# 11. DEVELOPMENT ROADMAP

Implement the project incrementally.

## Version 0.1 — First Contact

Implement:
- Working PySide6 desktop application.
- Sci-fi interface.
- Ollama connection.
- Qwen3:4B integration.
- Streaming chat.
- Portuguese and English localization.
- Initial personality.
- Conversation history.

## Version 0.2 — Memory

Implement:
- SQLite database.
- Persistent conversations.
- Short-term context.
- Long-term memory.
- Memory management interface.

## Version 0.3 — Tools

Implement:
- Tool registry.
- Structured tool calling.
- System information.
- File search.
- Application launcher.
- Permission system.

## Version 0.4 — System Awareness

Implement:
- Real-time monitoring.
- Resource dashboard.
- AI-powered system analysis.
- Activity history.

## Version 0.5 — Personality and Interaction

Implement:
- Configurable personality.
- Voice input.
- Voice output.
- Notifications.
- Global shortcuts.
- More expressive AI states.

Do not attempt to implement every future feature immediately.

# 12. FIRST DEVELOPMENT TASK

Start by inspecting the current repository.

If it is empty, initialize the project.

If existing files are present, inspect them before modifying anything.

Implement **Version 0.1 — First Contact** completely.

The first version must:
1. Launch successfully.
2. Display the desktop interface.
3. Connect to Ollama.
4. Use Qwen3:4B by default.
5. Stream responses.
6. Support Portuguese and English.
7. Allow the user to stop generation.
8. Handle unavailable Ollama services gracefully.
9. Keep the interface responsive.
10. Include a README with installation and execution instructions.

Add automated tests for the AI client and core behavior using mocks. Tests must not require a running Ollama instance.

Do not implement unsafe or unrestricted computer operations.

# 13. ENGINEERING REQUIREMENTS

Follow these principles:

- Clean architecture.
- SOLID principles where appropriate.
- Type hints.
- Clear naming conventions.
- Small, reusable modules.
- Meaningful error handling.
- Logging.
- Automated tests.
- No unnecessary dependencies.
- No monolithic Python files.
- No fake functionality or placeholder implementations presented as complete features.

Prefer reliable, simple implementations over unnecessary complexity.

Document architectural decisions.

Do not silently swallow exceptions.

If Ollama is unavailable, show a useful connection status and explain how to fix it.

# 14. CODEX WORKFLOW

Work directly in the repository.

Before implementing:
1. Inspect the existing files.
2. Identify the current project state.
3. Propose a short implementation plan.

Then implement the first version.

After implementation:
1. Install or verify dependencies where possible.
2. Run automated tests.
3. Run Python syntax checks.
4. Fix detected issues.
5. Review the application architecture.
6. Update README.md.
7. Report exactly what was implemented and what remains incomplete.

Do not merely provide code snippets or instructions. Create the actual project files and implement the application.

**Final objective:** Deliver a functional first version of Bardo, a local AI desktop companion powered by Qwen3:4B, with a beautiful futuristic interface and a solid foundation for future development.