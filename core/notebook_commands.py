"""Clear requests for the notebook, understood without the model.

"anota na lista: leite, pão e ovos", "me lembra do dentista amanhã às 15h", "já comprei o
leite". A small model sometimes answers "anotado!" without writing anything; for something
people rely on, these are carried out by rule and at once. Anything less clear returns
None and goes to the model as usual.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from core.when import parse_when, plain_text
from memory.notebook import Sticky

MAX_LENGTH = 400

_PLACE = r"(?:n[ao]s?|[aà]s?|ao|em|to|on|in)\s+(?:minhas?\s+|meu\s+|my\s+|the\s+)?"
_LIST = (
    rf"(?:{_PLACE}(?P<%s>listas?(?:\s+d[aeo]s?\s+(?:compras|mercado|tarefas|afazeres))?|caderno|tarefas|notas|"
    r"(?:shopping |to-?do )?list|notebook))"
)
_BARDO = r"^\s*(?:(?:oi|ei|hey|bardo)[,!]?\s+){0,2}(?:(?:pode|por favor|please|can you)[,]?\s+)?"
_WRITE = re.compile(
    _BARDO + r"(?P<verb>anot(?:a|ar|e)|escrev[ae]r?|adicion(?:a|ar|e)|acrescent(?:a|ar|e)|coloc(?:a|ar)|coloque|"
    r"p[oõ]e|bot(?:a|ar|e)|add|write down|note down|put)"
    r"(?:\s+(?:a[ií]|isso|pra mim|para mim))*\s*"
    rf"(?:{_LIST % 'before'}\s*)?[:,\-–]?\s*(?P<what>.+?)"
    rf"(?:\s+{_LIST % 'after'})?\s*[.!]*\s*$",
    re.IGNORECASE | re.DOTALL,
)
_REMIND = re.compile(
    _BARDO
    + r"(?:me\s+(?:lembr[ae]r?|avis[ae]r?)|lembr[ae]-?\s?me|avis[ae]-?\s?me|remind\s+me)\s+(?P<what>.+?)\s*[.!]*\s*$",
    re.IGNORECASE | re.DOTALL,
)
_DONE = re.compile(
    _BARDO + r"(?:j[aá]\s+(?:comprei|fiz|paguei|terminei|entreguei|liguei|tomei|resolvi|acabei|fui)\s+(?P<did>.+?)"
    r"(?:[,.]?\s+(?:e\s+)?(?:pode|podes|pode j[aá])\s+(?:marcar|riscar|tirar).*)?"
    r"|(?:marc[ao]r?|marque|risc[ao]r?|risque)\s+(?P<mark>.+?)(?:\s+como\s+feit[ao]s?)?"
    r"|(?:mark|tick)\s+(?P<tick>.+?)\s+(?:as\s+)?done)\s*[.!]*\s*$",
    re.IGNORECASE | re.DOTALL,
)
# "me lembra o que falamos", "me lembra como faz": a question, not a reminder.
_QUESTION = re.compile(
    r"^(?:d?o que|quem|qual|quais|como|quando|onde|por ?que|se |what|who|how|when|where|why)\b", re.IGNORECASE
)
# "adiciona uma tarefa: estudar", "cria uma tarefa para estudar", "add a task: study".
_TASK = re.compile(
    _BARDO + r"(?:anot(?:a|ar|e)|adicion(?:a|ar|e)|cri(?:a|ar|e)|coloc(?:a|ar)|coloque|add|create)\s+"
    r"(?:uma?|a|an|a nova|uma nova)\s+(?:nova\s+|new\s+)?(?P<kind>tarefa|nota|task|note)"
    r"\s*(?::|\bpara\b|\bpra\b|\bde\b|\bto\b)\s*(?P<what>.+?)\s*[.!]*\s*$",
    re.IGNORECASE | re.DOTALL,
)
# "anota essa ideia: …": the words before the colon only point at what comes next.
_POINTER = re.compile(
    r"^(?:ess[ae]|est[ae]|uma?|this|an?)\s+(?:ideia|coisa|nota|idea|thing|note)\s*:\s*", re.IGNORECASE
)
# "anota isso", "anota tudo que eu disse": about something said before, which the model knows.
_BEFORE = re.compile(r"^(?:isso|isto|tudo|that|this|it|everything)\b(?!\s*:)")
_FILE = re.compile(r"\b(?:arquivo|file)\b|\.(?:md|txt|py|java|docx?)\b", re.IGNORECASE)
# "escreve uma função que… na lista" is a request for code or text, not something to stick on the board.
_WORK = re.compile(
    r"\b(?:funcao|metodo|classe|codigo|script|programa|botao|variavel|array|texto|redacao|paragrafo|poema|"
    r"function|method|class|code|button|variable|essay|paragraph|poem)\b"
)
_SMALL = re.compile(r"[oae]|as|os|umas?|uns?|d[aeo]s?|n[ao]s?|que|the|my|meu|minha|com|pr?a|para")


@dataclass(frozen=True)
class NotebookCommand:
    action: str  # "add" | "done"
    items: list[str] = field(default_factory=list)
    kind: str = "task"
    done_id: int = 0


def _split(text: str) -> list[str]:
    """ "leite, pão e ovos" -> three things."""
    parts = re.split(r"\s*[\n;]\s*(?:[-•*]\s*)?|\s*,\s*(?:e\s+|and\s+)?|\s+(?:e|and)\s+", text.strip(" -•*"))
    return [part.strip(" .!-•*") for part in parts if part.strip(" .!-•*")]


def _words(text: str) -> set[str]:
    return {word for word in re.findall(r"\w+", plain_text(text)) if not _SMALL.fullmatch(word)}


def _match(said: str, open_notes: list[Sticky]) -> int:
    """The one open note these words are about (0 when none or several are)."""
    words = _words(said)
    if not words:
        return 0
    found = [s.id for s in open_notes if words <= _words(s.text)] or [
        s.id for s in open_notes if s.task and _words(s.text) and _words(s.text) <= words
    ]
    return found[0] if len(found) == 1 else 0


def parse_command(text: str, open_notes: list[Sticky]) -> NotebookCommand | None:
    if len(text) > MAX_LENGTH or "?" in text:
        return None
    done = _DONE.match(text)
    if done is not None:
        said = next(value for value in done.groupdict().values() if value)
        found = _match(said, open_notes)
        return NotebookCommand("done", done_id=found) if found else None
    remind = _REMIND.match(text)
    if remind is not None:
        what = re.sub(r"^(?:de|do|da|dos|das|que|para|pra|to|of|about)\s+", "", remind["what"], flags=re.IGNORECASE)
        when = parse_when(what)
        if _QUESTION.match(plain_text(remind["what"])) or when is None or not when.rest:
            return None  # without a time, let him ask for it
        return NotebookCommand("add", [what])
    task = _TASK.match(text)
    if task is not None:
        is_note = plain_text(task["kind"]) in ("nota", "note")
        return NotebookCommand("add", [task["what"]], kind="note" if is_note else "task")
    write = _WRITE.match(text)
    if write is None or _FILE.search(text):
        return None
    place, what = write["before"] or write["after"], write["what"].strip()
    anota = plain_text(write["verb"]).startswith(("anot", "write", "note"))
    if not anota and _WORK.search(plain_text(what)):
        return None
    if not what or _QUESTION.match(plain_text(what)) or not (place or anota):
        return None  # "coloca um botão na tela" has nothing to do with the notebook
    if _BEFORE.match(plain_text(what)):
        return None
    pointed = _POINTER.sub("", what)
    if pointed != what:
        return NotebookCommand("add", [pointed], kind="note")
    listed = bool(place) and "nota" not in plain_text(place) and plain_text(place) != "caderno"
    if listed or (anota and re.match(r"^[^\n]*:\s*\S", text) and len(_split(what)) > 1):
        return NotebookCommand("add", _split(what))
    what = re.sub(r"^(?:que|that)\s+", "", what, flags=re.IGNORECASE)
    return NotebookCommand("add", [what], kind="note")


# What a model says when it (believes it) wrote something down.
_CLAIM = re.compile(
    r"\b(?:anotei|anotado|criei (?:um|o|seu) lembrete|lembrete (?:foi )?(?:criado|agendado|definido|configurado)|"
    r"configurei (?:um|o|seu) lembrete|vou te (?:lembrar|avisar)|i(?:'ve| have)? (?:noted|set a reminder)|"
    r"reminder (?:is |has been )?set|"
    # these verbs are common in other answers: only when they name the place
    r"(?:adicionei|acrescentei|coloquei|marquei|added)\b[^.!?\n]{0,80}\b(?:lista|caderno|tarefas?|lembretes?|"
    r"notas|list|notebook|tasks?|reminders?))\b",
    re.IGNORECASE,
)


def claims_to_have_written(reply: str) -> bool:
    return bool(_CLAIM.search(reply))
