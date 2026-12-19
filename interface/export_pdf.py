"""Write Markdown to a PDF with Qt (light page, readable when printed)."""

from __future__ import annotations

from markdown_it import MarkdownIt
from PySide6.QtCore import QMarginsF
from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument

_CSS = """
body { font-family: 'Segoe UI', sans-serif; font-size: 10.5pt; color: #1b1e27; }
h1 { font-size: 18pt; margin-bottom: 10pt; }
pre, code { font-family: Consolas, monospace; font-size: 9pt; background-color: #f2f3f6; }
pre { padding: 6pt; }
a { color: #3451c7; }
hr { color: #d0d4de; }
"""


def markdown_to_pdf(markdown_text: str, path: str) -> None:
    html = MarkdownIt("commonmark", {"breaks": True}).enable("table").render(markdown_text)
    document = QTextDocument()
    document.setDefaultStyleSheet(_CSS)
    document.setHtml(f"<html><body>{html}</body></html>")
    writer = QPdfWriter(path)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(18, 18, 18, 18), QPageLayout.Unit.Millimeter)
    writer.setTitle("Bardo")
    document.print_(writer)
