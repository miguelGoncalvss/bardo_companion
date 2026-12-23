"""The notebook: notes, tasks and reminders as sticky notes on the desk."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from functools import partial

from PySide6.QtCore import QDateTime, QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.orchestrator import BardoOrchestrator
from core.when import REPEATS, When, next_time, parse_when
from core.workshop import PrintJob
from interface.components.board import Board
from interface.components.empty_state import empty_state
from interface.components.layout import DESK_MARGIN, clear_layout, scroll_area
from interface.components.pane import Note, Pane
from interface.components.sticky import StickyWidget, when_text
from interface.components.tabs import SegmentedTabs
from interface.pages.production import ProductionBoard
from interface.styles.theme import px
from interface.undo import pending_deletes
from memory.notebook import COLORS, Sticky


class RemindDialog(QDialog):
    """A day, a time and how often."""

    def __init__(self, t: Callable[..., str], sticky: Sticky, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(t("notebook.remind"))
        column = QVBoxLayout(self)
        column.setContentsMargins(24, 20, 24, 16)
        column.setSpacing(12)
        start = sticky.due_at.astimezone() if sticky.due_at else datetime.now().astimezone() + timedelta(hours=1)
        self.moment = QDateTimeEdit(QDateTime(start.replace(tzinfo=None, second=0, microsecond=0)), self)  # type: ignore[call-overload]
        self.moment.setDisplayFormat("dd/MM/yyyy  HH:mm")
        self.moment.setCalendarPopup(True)
        self.moment.setMinimumWidth(px(240))
        column.addWidget(self.moment)
        self.repeat = QComboBox(self)
        for value in REPEATS:
            self.repeat.addItem(t(f"notebook.repeat.{value or 'never'}"), userData=value)
        self.repeat.setCurrentIndex(REPEATS.index(sticky.repeat))
        column.addWidget(self.repeat)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save, self)
        save = buttons.button(QDialogButtonBox.StandardButton.Save)
        save.setText(t("memory.save"))
        save.setDefault(True)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(t("style.cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        column.addWidget(buttons)

    def due(self) -> datetime:
        chosen = self.moment.dateTime().toPython()
        assert isinstance(chosen, datetime)
        return chosen.astimezone()


class NotebookPage(QWidget):
    ask_requested = Signal(str)  # talk to Bardo about a note
    question_asked = Signal(str)  # to be answered in the chat, at once
    told = Signal(str)  # a line for the toast

    FILTERS = ("all", "today", "tasks", "notes", "done", "production")

    def __init__(self, orchestrator: BardoOrchestrator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._i18n = orchestrator.i18n
        self._notebook = orchestrator.notebook
        self._shop = orchestrator.workshop
        self._widgets: dict[int, StickyWidget] = {}
        self._ignore_time = False  # "don't make this a reminder"
        self._timed = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(DESK_MARGIN, DESK_MARGIN, 0, 0)
        outer.setSpacing(DESK_MARGIN)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, DESK_MARGIN, 0)
        self._pane = Pane(parent=self)
        top.addWidget(self._pane)
        outer.addLayout(top)
        self._build_writing()

        scroll = scroll_area(self)
        content = QWidget()
        inside = QVBoxLayout(content)
        inside.setContentsMargins(0, 0, DESK_MARGIN, DESK_MARGIN)
        inside.setSpacing(0)
        self._nothing = QVBoxLayout()
        inside.addLayout(self._nothing)
        self._board = Board(content)
        self._board.moved.connect(self._on_moved)
        inside.addWidget(self._board)
        inside.addStretch(1)
        scroll.setWidget(content)
        self._desk = scroll
        outer.addWidget(scroll, stretch=1)
        workshop = QHBoxLayout()
        workshop.setContentsMargins(0, 0, DESK_MARGIN, DESK_MARGIN)
        self.production = ProductionBoard(orchestrator, self)
        self.production.told.connect(self.told)
        self.production.setVisible(False)
        workshop.addWidget(self.production)
        outer.addLayout(workshop, stretch=1)

        # "Hoje" becomes "Atrasado" and midnight passes while the page is open.
        self._clock = QTimer(self)
        self._clock.setInterval(60_000)
        self._clock.timeout.connect(self.refresh)
        self._clock.start()
        self.retranslate()
        pending_deletes().changed.connect(self.refresh)

    def _build_writing(self) -> None:
        inside = QVBoxLayout()
        inside.setContentsMargins(16, 16, 16, 0)
        inside.setSpacing(8)
        self._pane.body.addLayout(inside)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.input = QLineEdit(self._pane)
        self.input.setObjectName("ComposerInput")
        self.input.returnPressed.connect(self.add_written)
        self.input.textChanged.connect(self._on_typing)
        row.addWidget(self.input, stretch=1)
        self._task = QCheckBox(self._pane)
        row.addWidget(self._task)
        self._add = QPushButton(self._pane)
        self._add.setObjectName("PrimaryButton")
        self._add.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add.clicked.connect(self.add_written)
        row.addWidget(self._add)
        inside.addLayout(row)
        # What was understood, before anything is saved.
        self._understood = QWidget(self._pane)
        understood = QHBoxLayout(self._understood)
        understood.setContentsMargins(0, 0, 0, 0)
        understood.setSpacing(4)
        self._understood_text = QLabel(self._understood)
        self._understood_text.setObjectName("Feedback")
        self._understood_text.setProperty("tone", "info")
        understood.addWidget(self._understood_text)
        self._no_time = QPushButton(self._understood)
        self._no_time.setObjectName("TextAction")
        self._no_time.setCursor(Qt.CursorShape.PointingHandCursor)
        self._no_time.clicked.connect(self._drop_time)
        understood.addWidget(self._no_time)
        understood.addStretch(1)
        self._understood.setVisible(False)
        inside.addWidget(self._understood)
        inside.addSpacing(4)
        self._tabs = SegmentedTabs(self._pane)
        self._tabs.changed.connect(self._on_tab)
        inside.addWidget(self._tabs)

    @property
    def _producing(self) -> bool:
        return self.FILTERS[self._tabs.current()] == "production"

    def _on_tab(self, _index: int) -> None:
        self._task.setVisible(not self._producing)
        self.input.setPlaceholderText(
            self._i18n.t("workshop.placeholder" if self._producing else "notebook.placeholder")
        )
        self._on_typing(self.input.text())
        self.refresh()

    def show_production(self) -> None:
        self._tabs.set_current(self.FILTERS.index("production"))

    # ----- writing a note ----------------------------------------------------------------------

    def _when(self) -> When | None:
        return None if self._ignore_time else parse_when(self.input.text())

    def _on_typing(self, text: str) -> None:
        if not text.strip():
            self._ignore_time = False
        asking = self._producing and text.rstrip().endswith("?")
        self._add.setText(self._i18n.t("home.quick_button" if asking else "notebook.add"))
        when = None if asking else self._when()
        self._understood.setVisible(when is not None)
        self._task.setEnabled(when is None)  # with a time it is something to do
        if when is not None:
            self._task.setChecked(True)
        elif self._timed:
            self._task.setChecked(False)
        self._timed = when is not None
        if when is not None:
            shown = Sticky(0, "", due_at=when.due, repeat=when.repeat)
            key = "workshop.will_deliver" if self._producing else "notebook.will_remind"
            self._understood_text.setText(self._i18n.t(key, when=when_text(self._i18n, shown)))

    def _drop_time(self) -> None:
        self._ignore_time = True
        self._on_typing(self.input.text())
        self.input.setFocus()

    def add_written(self) -> None:
        text = self.input.text().strip()
        if not text:
            return
        when = self._when()
        if self._producing and text.endswith("?"):  # not an order: something he wants to know
            self.input.clear()
            self.ask_in_the_workshop(text)
            return
        if self._producing:
            timed = when is not None and bool(when.rest)
            job = PrintJob(0, when.rest if when and timed else text, due_at=when.due if when and timed else None)
            self._shop.add_job(job)
            self.input.clear()
            return
        if when is not None and when.rest:
            self._notebook.add(when.rest, True, when.due, when.repeat)
        else:
            self._notebook.add(text, self._task.isChecked())
        self.input.clear()
        if self.FILTERS[self._tabs.current()] == "done":
            self._tabs.set_current(0)
        self.refresh()

    def ask_in_the_workshop(self, text: str) -> None:
        """He answers there, in his balloon (in the chat, when the window is too low for the room)."""
        if self.production.talk.possible():
            self.production.courier.finish()
            self.production.talk.ask(text)
        else:
            self.question_asked.emit(text)

    def focus_input(self) -> None:
        self.input.setFocus()

    # ----- one note --------------------------------------------------------------------------------

    def _make(self, sticky: Sticky) -> StickyWidget:
        widget = StickyWidget(sticky, self._i18n, self._board)
        widget.text_changed.connect(self._on_text)
        widget.ticked.connect(self._on_ticked)
        widget.when_requested.connect(self._choose_time)
        widget.menu_requested.connect(self._show_menu)
        widget.grabbed.connect(self._board.grab_item)
        widget.dragged.connect(lambda point: self._board.drag_to(self._board.mapFromGlobal(point)))
        widget.dropped.connect(self._board.drop)
        return widget

    def _on_text(self, sticky_id: int, text: str) -> None:
        changed = self._notebook.write(sticky_id, text)
        if changed is not None and sticky_id in self._widgets:
            self._widgets[sticky_id].sticky = changed

    def _on_ticked(self, sticky_id: int, done: bool) -> None:
        # Leave the tick on screen for a moment before the note goes away.
        QTimer.singleShot(260 if done else 0, self, partial(self._notebook.set_done, sticky_id, done))

    def _on_moved(self, widget: QWidget, after: QWidget | None) -> None:
        assert isinstance(widget, StickyWidget)
        self._notebook.move(widget.sticky.id, after.sticky.id if isinstance(after, StickyWidget) else None)

    def _choose_time(self, sticky_id: int) -> None:
        sticky = self._notebook.get(sticky_id)
        if sticky is None:
            return
        dialog = RemindDialog(self._i18n.t, sticky, self)
        if dialog.exec():
            self._notebook.remind(sticky_id, dialog.due(), str(dialog.repeat.currentData() or ""))

    def _delete(self, sticky_id: int) -> None:
        def commit() -> None:
            self._notebook.delete(sticky_id)

        pending_deletes().schedule(f"sticky:{sticky_id}", self._i18n.t("notebook.deleted"), commit)

    def _show_menu(self, sticky_id: int, point: QPoint) -> None:
        sticky = self._notebook.get(sticky_id)
        if sticky is not None:
            self.menu_for(sticky).popup(point)

    def menu_for(self, sticky: Sticky) -> QMenu:
        t, book, i = self._i18n.t, self._notebook, sticky.id
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.addAction(t("notebook.ask"), lambda: self.ask_requested.emit(sticky.text))
        if sticky.done:
            menu.addAction(t("notebook.reopen"), lambda: book.set_done(i, False))
        else:
            menu.addSeparator()
            menu.addAction(t("notebook.to_note" if sticky.task else "notebook.to_task"), lambda: self._turn(sticky))
            now = datetime.now().astimezone()
            tomorrow = (now + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
            evening = now.replace(hour=19, minute=0, second=0, microsecond=0)
            remind = menu.addMenu(t("notebook.remind"))
            remind.addAction(t("notebook.in_an_hour"), partial(self._remind, i, now + timedelta(hours=1)))
            if evening > now:
                remind.addAction(t("notebook.this_evening"), partial(self._remind, i, evening))
            remind.addAction(t("notebook.tomorrow_morning"), partial(self._remind, i, tomorrow))
            remind.addAction(t("notebook.choose"), partial(self._choose_time, i))
            if sticky.due_at is not None:
                remind.addSeparator()
                remind.addAction(t("notebook.no_reminder"), partial(self._remind, i, None))
                repeat = menu.addMenu(t("notebook.repeat"))
                for value in REPEATS:
                    action = repeat.addAction(
                        t(f"notebook.repeat.{value or 'never'}"), partial(self._repeat, sticky, value)
                    )
                    action.setCheckable(True)
                    action.setChecked(value == sticky.repeat)
        colors = menu.addMenu(t("notebook.color"))
        for color in COLORS:
            action = colors.addAction(t(f"notebook.color.{color}"), partial(self._color, i, color))
            action.setCheckable(True)
            action.setChecked(color == sticky.color)
        menu.addSeparator()
        menu.addAction(t("memory.erase"), lambda: self._delete(i))
        return menu

    def _turn(self, sticky: Sticky) -> None:
        self._notebook.set_task(sticky.id, not sticky.task)

    def _remind(self, sticky_id: int, due: datetime | None) -> None:
        self._notebook.remind(sticky_id, due)

    def _repeat(self, sticky: Sticky, repeat: str) -> None:
        if sticky.due_at is not None:
            now = datetime.now().astimezone()
            due = next_time(sticky.due_at, repeat, now) if repeat else sticky.due_at
            self._notebook.remind(sticky.id, due, repeat)

    def _color(self, sticky_id: int, color: str) -> None:
        self._notebook.set_color(sticky_id, color)

    # ----- view ----------------------------------------------------------------------------------------

    def refresh(self) -> None:
        if self._board.dragging:
            return  # the order is being changed by hand
        t = self._i18n.t
        self.production.refresh()
        hidden = pending_deletes().pending_with_prefix("sticky:")
        everything = [s for s in self._notebook.open() if str(s.id) not in hidden]
        finished = [s for s in self._notebook.finished() if str(s.id) not in hidden]
        today = {s.id for s in self._notebook.today()}
        groups = {
            "all": everything,
            "today": sorted((s for s in everything if s.id in today), key=lambda s: s.due_at or datetime.max),
            "tasks": [s for s in everything if s.task],
            "notes": [s for s in everything if not s.task],
            "done": finished,
        }
        counts = {key: len(found) for key, found in groups.items()} | {"production": self.production.count()}
        self._tabs.set_labels([f"{t(f'notebook.tab.{key}')} {counts[key]}" for key in self.FILTERS])
        chosen = self.FILTERS[self._tabs.current()]
        self.production.setVisible(self._producing)
        self._desk.setVisible(not self._producing)
        if self._producing:
            clear_layout(self._nothing)
            return
        shown = groups[chosen]

        widgets: list[QWidget] = []
        for sticky in shown:
            widget = self._widgets.get(sticky.id)
            if widget is None:
                widget = self._widgets[sticky.id] = self._make(sticky)
            else:
                widget.show_sticky(sticky)
            widget.movable = chosen in ("all", "tasks", "notes")
            widgets.append(widget)
        self._board.set_items(widgets)
        for sticky_id in [i for i, w in self._widgets.items() if w not in widgets]:
            gone = self._widgets.pop(sticky_id)
            gone.save()
            gone.deleteLater()

        clear_layout(self._nothing)
        if not shown:
            note = Note(self)
            inside = QVBoxLayout(note)
            inside.setContentsMargins(16, 4, 16, 8)
            key = "all" if not everything and chosen != "done" else chosen
            inside.addWidget(empty_state(t(f"notebook.empty.{key}"), t("notebook.empty_hint"), "quill"))
            self._nothing.addWidget(note)

    def save_all(self) -> None:
        for widget in self._widgets.values():
            widget.save()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.refresh()

    def hideEvent(self, event) -> None:
        self.save_all()
        super().hideEvent(event)

    def retranslate(self) -> None:
        t = self._i18n.t
        self._pane.set_title(t("notebook.title"))
        self._task.setText(t("notebook.task"))
        self._add.setText(t("notebook.add"))
        self._no_time.setText(t("notebook.without_time"))
        self.production.talk.balloon.retranslate()
        self._on_tab(self._tabs.current())
