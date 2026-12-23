"""Send the model only the tools a message is about.

Twenty tool definitions are ~3.5k tokens in every request, and a 4B model picks better
among a few. The set is sticky per conversation (it only grows), so the start of the
prompt stays the same from turn to turn and Ollama keeps reusing what it already read.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

GROUPS: dict[str, frozenset[str]] = {
    "knowledge": frozenset(
        {"search_knowledge", "list_knowledge_documents", "search_conversations", "read_file", "save_note"}
    ),
    "files": frozenset(
        {
            "search_files",
            "read_file",
            "analyze_storage",
            "clean_image_metadata",
            "plan_folder_organization",
            "organize_folder",
            "undo_folder_organization",
        }
    ),
    "system": frozenset(
        {
            "get_system_info",
            "list_processes",
            "analyze_storage",
            "open_application",
            "capture_screen",
            "read_screen_text",
            "read_clipboard",
            "clipboard_history",
        }
    ),
    "routine": frozenset(
        {"set_reminder", "list_reminders", "cancel_reminder", "notebook_add", "notebook_list", "notebook_done"}
    ),
    "workshop": frozenset({"print_quote", "print_jobs", "print_job_add", "print_job_move"}),
    "web": frozenset({"web_search", "read_web_page"}),
    # Offered only while the conversation has a project folder (see project_tools).
    "project": frozenset(
        {
            "list_project_files",
            "read_project_file",
            "search_project",
            "write_project_file",
            "edit_project_file",
            "create_project_folder",
            "run_project_tests",
        }
    ),
}
# Always offered: looking things up is what most questions need.
CORE: frozenset[str] = frozenset({"search_knowledge", "list_knowledge_documents", "search_conversations", "web_search"})

_HINTS: dict[str, re.Pattern[str]] = {
    "knowledge": re.compile(
        r"document|pdf|livro|base|conhecimento|anota|nota\b|arquivo|cap[ií]tulo|p[áa]gina|trecho|resum|"
        r"conversa(mos)?|falamos|lembr|knowledge|note|book|chapter",
        re.IGNORECASE,
    ),
    "files": re.compile(
        r"arquivo|pasta|downloads?|disco|espa[cç]o|organiz|metadad|exif|foto|imagem|\.(pdf|docx?|xlsx?|jpe?g|png)\b|"
        r"file|folder|storage|metadata",
        re.IGNORECASE,
    ),
    "system": re.compile(
        r"cpu|ram|mem[óo]ria do pc|gpu|vram|processo|programa|lento|travad|desempenho|abr(e|a|ir)\b|"
        r"tela|print|copiei|copiado|[áa]rea de transfer|clipboard|screen|process|slow|open\b",
        re.IGNORECASE,
    ),
    "routine": re.compile(
        r"lembre-me|me lembr|lembrete|avis(e|a)-me|me avis|alarme|amanh[ãa]|[àa]s \d|remind|"
        r"caderno|anot(a|e|ar)\b|tarefa|afazer|pend[eê]n|lista\b|compras|post-?it|preciso (fazer|comprar)|"
        r"tenho (que|pra) fazer|notebook|to-?do|task|shopping",
        re.IGNORECASE,
    ),
    "workshop": re.compile(
        r"\b3d\b|resina|impress(ora|[ãa]o|[õo]es)|imprim|miniatura|or[cç]amento|precific|quanto cobr|halot|"
        r"encomenda|pedidos?\b|cliente|pintar|pintei|entreg(ar|a|uei)|\bml\b|resin|print job|quote",
        re.IGNORECASE,
    ),
    "web": re.compile(
        r"internet|web|pesquis|google|not[íi]cia|hoje|atual|pre[cç]o|cota[cç][ãa]o|search", re.IGNORECASE
    ),
}


def groups_for_text(text: str) -> set[str]:
    return {group for group, pattern in _HINTS.items() if pattern.search(text)}


def groups_of_tools(names: Iterable[str]) -> set[str]:
    used = set(names)
    return {group for group, tools in GROUPS.items() if used & tools}


def select_tools(all_tools: list[dict[str, Any]], groups: set[str]) -> list[dict[str, Any]]:
    """Tools of ``groups`` plus the core ones; tools in no group (plugins) always go."""
    known = frozenset().union(*GROUPS.values())
    wanted = set(CORE).union(*(GROUPS[g] for g in groups if g in GROUPS))
    return [t for t in all_tools if (name := t.get("function", {}).get("name")) in wanted or name not in known]


def project_tools(all_tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """BardoCode's set: the project folder and the web. Bardo's other file tools stay out, so
    the model never confuses "a file of the project" with "a file somewhere on the PC"."""
    wanted = GROUPS["project"] | GROUPS["web"]
    return [t for t in all_tools if t.get("function", {}).get("name") in wanted]
