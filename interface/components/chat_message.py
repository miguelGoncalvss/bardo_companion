"""Chat message widget with Markdown/code rendering and streaming updates."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QTextCursor
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ai.schemas import GenerationStats, Source
from interface.components.file_chip import FileChip
from interface.components.flow_layout import FlowLayout
from interface.components.icons import icon_size, make_icon
from interface.components.image_thumb import ImageThumb
from interface.components.markdown_renderer import MarkdownRenderer
from interface.components.mascot import mascot_pixmap
from interface.components.thinking_block import ThinkingBlock
from interface.motion import fade_to
from interface.styles.theme import PALETTE, px

_IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".jfif", ".webp", ".gif", ".bmp")


def _is_local_image(target: str) -> bool:
    return not target.startswith(("http://", "https://")) and target.lower().endswith(_IMAGE_SUFFIXES)


class _AutoHeightTextBrowser(QTextBrowser):
    """QTextBrowser that automatically adjusts its height to match its rich document."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("MessageContent")
        # Links are handled by the message (copy-code links, external URLs).
        self.setOpenExternalLinks(False)
        self.setOpenLinks(False)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.document().setDocumentMargin(0)
        self.document().contentsChanged.connect(self.update_height)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.update_height()

    def trim_trailing_margin(self) -> None:
        """Drop the bottom margin of the last block so content hugs the container edge."""
        cursor = QTextCursor(self.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        fmt = cursor.blockFormat()
        if fmt.bottomMargin() > 0:
            fmt.setBottomMargin(0)
            cursor.setBlockFormat(fmt)

    def update_height(self) -> None:
        viewport_width = self.viewport().width()
        if viewport_width > 20:
            self.document().setTextWidth(viewport_width)
        doc_height = int(self.document().size().height()) + 2
        self.setFixedHeight(max(20, doc_height))


def _action_button(icon: str, parent: QWidget, size: int = 26) -> QPushButton:
    button = QPushButton(parent)
    button.setObjectName("IconButton")
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setIcon(make_icon(icon, PALETTE["text_muted"], 15))
    button.setIconSize(icon_size(15))
    button.setFixedSize(px(size), px(size))
    return button


class ChatMessageWidget(QWidget):
    """Renders a single user or assistant message.

    User messages appear as a compact right-aligned bubble; assistant replies are laid
    out as full-width prose under an avatar + name row, which reads better for long
    answers and code.
    """

    copied = Signal()  # a code block or the whole reply went to the clipboard

    def __init__(
        self,
        role: str,
        role_label: str,
        content: str,
        renderer: MarkdownRenderer,
        timestamp: datetime | None = None,
        parent: QWidget | None = None,
        images: list[str] | None = None,
        files: list[str] | None = None,
    ) -> None:
        super().__init__(parent)
        self._role = role
        self._renderer = renderer
        self._raw_content = content
        self._render_dirty = False

        # Coalesce rapid token updates (~30 FPS) to keep Markdown rendering fluid during streaming.
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(35)
        self._render_timer.timeout.connect(self._flush_render)

        is_user = role == "user"
        self._bubble: QFrame | None = None
        self._stats_label: QLabel | None = None
        self.thinking: ThinkingBlock | None = None
        self.speak_button: QPushButton | None = None
        self.copy_button: QPushButton | None = None
        self.regenerate_button: QPushButton | None = None
        self.edit_button: QPushButton | None = None
        self.images = list(images or [])
        self.files = list(files or [])
        self._media_host: QWidget | None = None
        self._shown_images: set[str] = set()
        # Right-click menu on images Bardo hands back (see ImageThumb.menu_labels).
        self.image_menu_labels: dict[str, str] | None = None
        self.code_blocks: list[str] = []
        self._sources_host: QWidget | None = None
        self.stats: GenerationStats | None = None  # shown under assistant replies, if any
        ts = (timestamp or datetime.now()).astimezone()

        outer = QHBoxLayout(self)
        outer.setSpacing(0)

        self._role_label = QLabel(role_label, self)
        self._role_label.setObjectName("MessageRole")
        time_label = QLabel(ts.strftime("%H:%M"), self)
        time_label.setObjectName("MessageTime")

        if is_user:
            outer.setContentsMargins(80, 8, 0, 8)
            bubble = QFrame(self)
            bubble.setObjectName("UserBubble")
            bubble.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
            bubble_layout = QVBoxLayout(bubble)
            bubble_layout.setContentsMargins(16, 12, 16, 12)
            bubble_layout.setSpacing(0)
            self._browser = _AutoHeightTextBrowser(bubble)
            self._browser.anchorClicked.connect(self._on_link)
            bubble_layout.addWidget(self._browser)

            column = QVBoxLayout()
            column.setSpacing(4)
            if images:
                thumbs = QHBoxLayout()
                thumbs.setSpacing(8)
                thumbs.addStretch(1)
                for path in images:
                    thumbs.addWidget(ImageThumb(path, height=120, parent=self))
                column.addLayout(thumbs)
            if files:
                chips = QHBoxLayout()
                chips.setSpacing(8)
                chips.addStretch(1)
                for path in files:
                    chips.addWidget(FileChip(path, parent=self))
                column.addLayout(chips)
            column.addWidget(bubble)
            meta = QHBoxLayout()
            meta.addStretch(1)
            # Role label is redundant beside the user's own bubble; keep it for retranslation only.
            self._role_label.setVisible(False)
            self._action_bar = QWidget(self)
            bar = QHBoxLayout(self._action_bar)
            bar.setContentsMargins(0, 0, 0, 0)
            self.edit_button = _action_button("edit", self._action_bar, size=24)
            bar.addWidget(self.edit_button)
            meta.addWidget(self._action_bar)
            meta.addWidget(time_label)
            column.addLayout(meta)

            self._bubble = bubble
            outer.addStretch(1)
            outer.addLayout(column)
        else:
            outer.setContentsMargins(0, 12, 40, 12)
            column = QVBoxLayout()
            column.setSpacing(8)

            header = QHBoxLayout()
            header.setSpacing(8)
            avatar = QLabel(self)
            avatar.setPixmap(mascot_pixmap(height=22, head_only=True))
            avatar.setFixedSize(22, 22)
            avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
            header.addWidget(avatar)
            header.addWidget(self._role_label)
            header.addWidget(time_label)
            header.addStretch(1)
            column.addLayout(header)
            # Copy / regenerate / listen sit under the reply, next to its text (see the end).
            self._action_bar = QWidget(self)
            actions = QHBoxLayout(self._action_bar)
            actions.setContentsMargins(28, 0, 0, 0)
            actions.setSpacing(4)
            self.copy_button = _action_button("copy", self._action_bar, size=28)
            self.copy_button.clicked.connect(self._copy_reply)
            actions.addWidget(self.copy_button)
            self.regenerate_button = _action_button("refresh", self._action_bar, size=28)
            self.regenerate_button.setVisible(False)  # only on the latest reply
            actions.addWidget(self.regenerate_button)
            self.speak_button = _action_button("volume", self._action_bar, size=28)
            self.speak_button.setVisible(False)
            actions.addWidget(self.speak_button)
            actions.addStretch(1)

            # Reasoning (only shown when the model actually thinks).
            thinking_row = QHBoxLayout()
            thinking_row.setContentsMargins(32, 0, 0, 0)
            self.thinking = ThinkingBlock(self)
            thinking_row.addWidget(self.thinking)
            column.addLayout(thinking_row)

            body = QHBoxLayout()
            body.setContentsMargins(32, 0, 0, 0)
            self._browser = _AutoHeightTextBrowser(self)
            self._browser.anchorClicked.connect(self._on_link)
            body.addWidget(self._browser)
            column.addLayout(body)

            # Files / pages the answer was based on, as clickable chips.
            self._sources_host = QWidget(self)
            self._sources_row = FlowLayout(self._sources_host)
            self._sources_row.setContentsMargins(32, 4, 0, 0)
            self._sources_row.setSpacing(8)
            self._sources_host.setVisible(False)
            column.addWidget(self._sources_host)

            # Images a tool produced for this reply (e.g. the capture_screen screenshot).
            self._media_host = QWidget(self)
            self._media_row = FlowLayout(self._media_host)
            self._media_row.setContentsMargins(32, 4, 0, 0)
            self._media_host.setVisible(False)
            column.addWidget(self._media_host)

            # Discreet per-reply metrics (thinking time, tokens, speed, CPU).
            self._stats_label = QLabel(self)
            self._stats_label.setObjectName("MessageStats")
            self._stats_label.setContentsMargins(32, 0, 0, 0)
            self._stats_label.setVisible(False)
            column.addWidget(self._stats_label)
            column.addWidget(self._action_bar)

            outer.addLayout(column, stretch=1)

        # Actions show on hover or keyboard focus (always on the latest reply); they stay
        # in the layout, transparent, so nothing jumps and Tab still reaches them.
        self._actions_pinned = False
        self._hovered = False
        self._actions_target = 0.0
        self._actions_effect = QGraphicsOpacityEffect(self._action_bar)
        self._action_bar.setGraphicsEffect(self._actions_effect)
        for button in self._action_bar.findChildren(QPushButton):
            button.installEventFilter(self)
        self._update_actions()
        self._flush_render()

    def set_actions_pinned(self, pinned: bool) -> None:
        self._actions_pinned = pinned
        self._update_actions()

    def actions_shown(self) -> bool:
        """Whether the actions are shown (or fading in)."""
        return self._actions_target > 0.5

    def _update_actions(self) -> None:
        focused = any(b.hasFocus() for b in self._action_bar.findChildren(QPushButton))
        self._actions_target = 1.0 if self._actions_pinned or self._hovered or focused else 0.0
        fade_to(self._actions_effect, self._actions_target)

    def enterEvent(self, event) -> None:
        self._hovered = True
        self._update_actions()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self._update_actions()
        super().leaveEvent(event)

    def eventFilter(self, watched, event) -> bool:
        if event.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            QTimer.singleShot(0, self._update_actions)
        return super().eventFilter(watched, event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_user_bubble()

    def _fit_user_bubble(self) -> None:
        """Size the user bubble to its text, capped at ~70% of the available width."""
        if self._bubble is None:
            return
        max_width = max(180, int(self.width() * 0.70))
        doc = self._browser.document()
        doc.setTextWidth(-1)
        ideal = doc.idealWidth()
        bubble_layout = self._bubble.layout()
        if bubble_layout is None:
            return
        margins = bubble_layout.contentsMargins()
        target = int(min(max_width, ideal + margins.left() + margins.right() + 6))
        self._bubble.setFixedWidth(max(60, target))
        self._browser.update_height()

    @property
    def role(self) -> str:
        return self._role

    @property
    def content(self) -> str:
        return self._raw_content

    def set_role_label(self, label: str) -> None:
        self._role_label.setText(label)

    def add_images(self, paths: list[str]) -> None:
        """Show images a tool attached to this reply (screenshots, clean copies of photos)."""
        if self._media_host is None:
            return
        for path in paths:
            if path in self._shown_images:
                continue
            self._shown_images.add(path)
            self._media_row.addWidget(
                ImageThumb(path, height=140, parent=self._media_host, menu_labels=self.image_menu_labels)
            )
        self._media_host.setVisible(self._media_row.count() > 0)
        self._media_row.invalidate()

    # Sources shown before the "+N" chip that reveals the rest.
    VISIBLE_SOURCES = 3

    def set_sources(self, sources: list[Source], label: str = "", expanded: bool = False) -> None:
        """Show the files/pages behind this reply as compact chips (click opens them).

        Web pages show their site (``pt.wikipedia.org``), files their name; the full title and
        address are in the tooltip. Beyond ``VISIBLE_SOURCES`` a "+N" chip expands the list.
        """
        if self._sources_host is None:
            return
        # Image files (e.g. clean copies of photos) show as thumbnails, not chips.
        images = [s.target for s in sources if _is_local_image(s.target)]
        if images:
            self.add_images(images)
            sources = [s for s in sources if s.target not in images]
        while self._sources_row.count():
            item = self._sources_row.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()
        if not sources:
            self._sources_host.setVisible(False)
            return
        if label:
            caption = QLabel(label, self._sources_host)
            caption.setObjectName("MessageStats")
            self._sources_row.addWidget(caption)
        shown = sources if expanded else sources[: self.VISIBLE_SOURCES]
        for source in shown:
            self._sources_row.addWidget(self._source_chip(source))
        hidden = len(sources) - len(shown)
        if hidden > 0:
            more = QPushButton(f"+{hidden}", self._sources_host)
            more.setObjectName("SourceChip")
            more.setCursor(Qt.CursorShape.PointingHandCursor)
            more.setToolTip("\n".join(s.title for s in sources[len(shown) :]))
            more.clicked.connect(lambda _c=False: self.set_sources(sources, label, expanded=True))
            self._sources_row.addWidget(more)
        self._sources_host.setVisible(True)
        self._sources_row.invalidate()

    def _source_chip(self, source: Source) -> QPushButton:
        is_web = source.target.startswith(("http://", "https://"))
        if is_web:
            host = QUrl(source.target).host()
            text = host[4:] if host.startswith("www.") else host
        else:
            text = source.title
        text = text or source.title
        chip = QPushButton(text[:32] + ("…" if len(text) > 32 else ""), self._sources_host)
        chip.setObjectName("SourceChip")
        chip.setCursor(Qt.CursorShape.PointingHandCursor)
        chip.setIcon(make_icon("search" if is_web else "book", PALETTE["text_secondary"], 13))
        chip.setIconSize(icon_size(13))
        chip.setToolTip(f"{source.title}\n{source.target}" if source.title != source.target else source.target)
        url = QUrl(source.target) if is_web else QUrl.fromLocalFile(source.target)
        chip.clicked.connect(lambda _c=False, u=url: QDesktopServices.openUrl(u))
        return chip

    def set_stats_text(self, text: str, tooltip: str = "") -> None:
        """Show a one-line metrics summary under an assistant reply (no-op for user messages)."""
        if self._stats_label is None:
            return
        self._stats_label.setText(text)
        self._stats_label.setToolTip(tooltip)
        self._stats_label.setVisible(bool(text))

    def append_text(self, delta: str) -> None:
        self._raw_content += delta
        self._render_dirty = True
        if not self._render_timer.isActive():
            self._render_timer.start()

    def _on_link(self, url: QUrl) -> None:
        if url.scheme() == "bardo-copy":
            try:
                code = self.code_blocks[int(url.path())]
            except (ValueError, IndexError):
                return
            QGuiApplication.clipboard().setText(code)
            self.copied.emit()
            return
        QDesktopServices.openUrl(url)

    def _copy_reply(self) -> None:
        QGuiApplication.clipboard().setText(self._raw_content)
        self.copied.emit()

    def set_text(self, full_text: str) -> None:
        self._raw_content = full_text
        self._render_timer.stop()
        self._flush_render()

    def finalize_stream(self) -> None:
        self._render_timer.stop()
        self._flush_render()

    def _flush_render(self) -> None:
        self._render_dirty = False
        rendered_html = self._renderer.render(self._raw_content)
        self.code_blocks = list(self._renderer.code_blocks)
        self._browser.setHtml(rendered_html)
        # Assistant replies may start with reasoning only; keep the body hidden until text arrives.
        if self._role != "user":
            self._browser.setVisible(bool(self._raw_content.strip()))
        self._browser.trim_trailing_margin()
        self._fit_user_bubble()
        self._browser.update_height()
