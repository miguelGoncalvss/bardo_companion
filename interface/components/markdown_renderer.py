"""Markdown-to-HTML renderer with Pygments syntax highlighting for chat messages.

Qt's rich-text engine supports only a subset of HTML/CSS (no padding or borders on
``div``), so code blocks are emitted as single-cell tables, which it renders well.
"""

from __future__ import annotations

import html
import logging

from markdown_it import MarkdownIt
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import TextLexer, get_lexer_by_name
from pygments.util import ClassNotFound

from interface.styles.theme import PALETTE, scale_css

logger = logging.getLogger(__name__)

_P = PALETTE
_MONO = "'Cascadia Code', 'JetBrains Mono', Consolas, monospace"
_FORMATTERS: dict[str, HtmlFormatter] = {}


def _formatter() -> HtmlFormatter:
    """Pygments formatter matching the active theme (dark: one-dark, light: friendly)."""
    from interface.styles import theme

    style = "friendly" if theme.CURRENT_THEME == "light" else "one-dark"
    if style not in _FORMATTERS:
        _FORMATTERS[style] = HtmlFormatter(noclasses=True, nowrap=True, style=style)
    return _FORMATTERS[style]


def _highlight_code(code: str, lang: str, index: int | None = None, copy_label: str = "") -> str:
    """Render a fenced code block with inline-styled Pygments highlighting for QTextBrowser.

    With ``index`` the header gets a ``bardo-copy:<index>`` link the message widget handles.
    """
    language = lang.strip()
    language_label = html.escape(language.lower() or "code")
    try:
        lexer = get_lexer_by_name(language) if language else TextLexer()
    except ClassNotFound:
        lexer = TextLexer()

    try:
        highlighted = highlight(code.rstrip("\n"), lexer, _formatter())
    except Exception as exc:
        logger.debug("Falling back to plain code rendering: %s", exc)
        highlighted = html.escape(code.rstrip("\n"))

    header_style = (
        f"padding:6px 12px; background-color:{_P['surface_raised']}; "
        f"border-bottom:1px solid {_P['border']}; font-size:11px; font-family:{_MONO};"
    )
    copy_link = ""
    if index is not None and copy_label:
        copy_link = (
            f'<a href="bardo-copy:{index}" style="color:{_P["accent_text"]}; text-decoration:none;">'
            f"{html.escape(copy_label)}</a>"
        )
    # One header cell holding a borderless inner table (label left, copy link right): a
    # second outer cell would show the renderer's generic td border as a divider.
    plain = "border:0px; padding:0px;"
    header = (
        f'<table width="100%" cellspacing="0" cellpadding="0" style="border:0px; margin:0px;"><tr>'
        f'<td style="{plain} color:{_P["text_muted"]};">{language_label}</td>'
        f'<td align="right" style="{plain}">{copy_link}</td></tr></table>'
    )
    return (
        f'<table width="100%" cellspacing="0" cellpadding="0" '
        f'style="margin-top:6px; margin-bottom:10px; border-collapse:collapse; '
        f'border:1px solid {_P["border"]}; background-color:{_P["code_bg"]};">'
        f'<tr><td style="{header_style}">{header}</td></tr>'
        f'<tr><td style="padding:10px 12px;">'
        f'<pre style="margin:0px; white-space:pre-wrap; font-family:{_MONO}; '
        f'font-size:12.5px; color:{_P["code_text"]};">{highlighted}</pre>'
        "</td></tr></table>"
    )


class MarkdownRenderer:
    """Converts Markdown strings into rich HTML styled for Bardo's dark UI."""

    def __init__(self, copy_label: str = "") -> None:
        # Label of the per-block copy link; empty hides it. The raw code of each block from
        # the latest render() is kept in ``code_blocks`` so a click copies it exactly.
        self.copy_label = copy_label
        self.code_blocks: list[str] = []
        self._md = MarkdownIt(
            "commonmark",
            {
                "html": False,
                "breaks": True,
                "linkify": False,
                "highlight": self._highlight,
            },
        ).enable("table")

    def _highlight(self, code: str, lang: str, _attrs: str) -> str:
        self.code_blocks.append(code.rstrip("\n"))
        return _highlight_code(code, lang, len(self.code_blocks) - 1, self.copy_label)

    def render(self, markdown_text: str) -> str:
        """Render Markdown text into a self-contained HTML snippet."""
        self.code_blocks = []
        if not markdown_text:
            return ""

        body_html = self._md.render(markdown_text)
        return scale_css(
            "<html><head><style>"
            f"body {{ color: {_P['text_primary']}; font-family: 'Segoe UI Variable Text', 'Segoe UI', sans-serif; "
            "font-size: 13.5px; margin: 0; padding: 0; }"
            "p { margin-top: 0px; margin-bottom: 10px; line-height: 125%; }"
            f"h1, h2, h3, h4 {{ color: {_P['text_primary']}; font-weight: 600; margin-top: 14px; margin-bottom: 6px; }}"
            "h1 { font-size: 18px; } h2 { font-size: 16px; } h3, h4 { font-size: 14px; }"
            f"code {{ background-color: {_P['surface_raised']}; color: {_P['code_text']}; font-family: {_MONO}; "
            "font-size: 12.5px; }"
            f"a {{ color: {_P['accent_text']}; text-decoration: none; }}"
            f"blockquote {{ margin: 6px 0px 10px 0px; padding-left: 12px; color: {_P['text_secondary']}; "
            f"border-left: 3px solid {_P['border_strong']}; }}"
            "ul, ol { margin-top: 0px; margin-bottom: 10px; margin-left: 4px; }"
            "li { margin-bottom: 4px; line-height: 125%; }"
            "table { margin-top: 6px; margin-bottom: 10px; border-collapse: collapse; }"
            f"th, td {{ border: 1px solid {_P['border']}; padding: 6px 10px; }}"
            f"th {{ background-color: {_P['surface_raised']}; color: {_P['text_primary']}; font-weight: 600; }}"
            "</style></head><body>"
            f"{body_html}"
            "</body></html>"
        )
