"""The quote as a picture for the customer: who prints it, the piece, the price, and none of the costs."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, QStandardPaths, Qt, QTimer
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QImageReader,
    QPainter,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from config.settings import WorkshopRules
from core.workshop import money, piece_name
from interface.components.guest_check import script
from interface.components.piece import piece_photo
from interface.styles.theme import CHROME_FONT, FONT_FAMILY, px
from interface.styles.tokens import LIGHT_PALETTE as INKS
from localization.i18n import TranslationManager

# Always drawn at this size: the same on every screen, theme and text size.
W, ZOOM, SENT = 480, 3, 1080
TRAY, SIDE, PHOTO = 14, 30, 212
PAPER, SOFT, RULE, DARK = "#FBFCFF", "#5B678F", "#C9D6F2", "#7A1A24"
PICTURES = "*.png *.jpg *.jpeg *.webp *.bmp"

LEFT, RIGHT, CENTER = Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignRight, Qt.AlignmentFlag.AlignHCenter
MIDDLE, TOP = Qt.AlignmentFlag.AlignVCenter, Qt.AlignmentFlag.AlignTop


@dataclass(frozen=True)
class ClientQuote:
    title: str
    client: str
    price: float
    pieces: int = 1
    due_at: datetime | None = None
    picture: bytes = b""  # the piece, from its sliced file
    resin: str = "grey"
    shop: str = ""
    number: int = 0  # the order on the board (0 = not there yet)
    contact: str = ""
    logo: str = ""  # a picture's path
    payment: str = ""
    notes: str = ""
    days: int = 0  # the price holds for these days
    delivery: str = ""  # in words, instead of the date
    photo: str = ""  # a picture's path, instead of the slicer's

    def signed(self, rules: WorkshopRules) -> ClientQuote:
        """With what the shop always says."""
        return replace(
            self,
            shop=rules.shop_name,
            contact=rules.shop_contact,
            logo=rules.shop_logo,
            payment=rules.quote_payment,
            notes=rules.quote_notes,
            days=rules.quote_days,
        )

    @property
    def when(self) -> str:
        if self.delivery or self.due_at is None:
            return self.delivery
        return f"{self.due_at.astimezone():%d/%m/%Y}"

    @property
    def until(self) -> str:
        return f"{date.today() + timedelta(days=self.days):%d/%m/%Y}" if self.days else ""


def client_text(i18n: TranslationManager, quote: ClientQuote) -> str:
    """The same in words."""
    t = i18n.t
    lines = [t("workshop.client.title", title=quote.title)]
    if quote.pieces > 1:
        each = money(quote.price / quote.pieces, i18n.language)
        lines.append(t("workshop.client.pieces", count=quote.pieces, value=each))
    lines.append(t("workshop.client.price", value=money(quote.price, i18n.language)))
    if quote.when:
        lines.append(t("workshop.client.due", date=quote.when))
    if quote.payment:
        lines.append(f"{t('workshop.client.payment')}: {quote.payment}")
    if quote.until:
        lines.append(f"{t('workshop.client.until')}: {quote.until}")
    if quote.notes:
        lines.append(quote.notes)
    signature = " · ".join(part for part in (quote.shop, quote.contact) if part)
    return "\n".join([*lines, *([signature] if signature else [])])


# ----- drawing ----------------------------------------------------------------------------------


@lru_cache(maxsize=8)
def _read(path: str, _changed: float) -> QImage | None:
    reader = QImageReader(path)
    reader.setAutoTransform(True)  # phones write which side is up
    size = reader.size()
    if size.isValid() and max(size.width(), size.height()) > 2400:  # a camera's: more than is needed
        reader.setScaledSize(size.scaled(2400, 2400, Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    return None if image.isNull() else image


def picture_from(path: str) -> QImage | None:
    """A picture of the user's (None when it is not there any more, or is not one)."""
    try:
        return _read(path, Path(path).stat().st_mtime) if path else None
    except OSError:
        return None


def _font(size: float, bold: bool = False, chrome: bool = False, spacing: float = 0.0) -> QFont:
    font = QFont()
    names = [name.strip(" '\"") for name in FONT_FAMILY.split(",")]
    font.setFamilies([CHROME_FONT] if chrome else ["Segoe UI", *names])
    font.setPixelSize(round(size))
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)  # measured small, drawn large
    font.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    if spacing:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return font


def _fitting(text: str, width: float, size: int, least: int, chrome: bool = False) -> QFont:
    """The largest font, down to ``least``, in which ``text`` fits."""
    while size > least and QFontMetricsF(_font(size, chrome=chrome)).horizontalAdvance(text) > width:
        size -= 1
    return _font(size, chrome=chrome)


class _Sheet:
    """The paper being written, from top to bottom."""

    def __init__(self, painter: QPainter) -> None:
        self.p = painter
        self.left, self.right = TRAY + SIDE, W - TRAY - SIDE
        self.width = self.right - self.left
        self.y = float(TRAY)

    def fill(self, x: float, y: float, w: float, h: float, color: str) -> None:
        self.p.fillRect(QRectF(x, y, w, h), QColor(INKS.get(color, color)))

    def line(self, text: str, x: float, y: float, w: float, h: float, how, color: str, font: QFont) -> None:
        """One line, cut short when it does not fit."""
        self.p.setFont(font)
        self.p.setPen(QColor(INKS.get(color, color)))
        shown = QFontMetricsF(font).elidedText(text, Qt.TextElideMode.ElideRight, w)
        self.p.drawText(QRectF(x, y, w, h), how | MIDDLE | Qt.TextFlag.TextDontClip, shown)

    def label(self, text: str, x: float, y: float, w: float, how=LEFT, color: str = SOFT) -> None:
        self.line(text.upper(), x, y, w, 14, how, color, _font(9, bold=True, spacing=0.7))

    def words(self, text: str, x: float, y: float, w: float, color: str, font: QFont, most: int = 6) -> float:
        """As many lines as it takes (up to ``most``); gives back their height."""
        metrics = QFontMetricsF(font)
        endless = any(metrics.horizontalAdvance(word) > w for word in text.split())  # a link, a file
        how = LEFT | TOP | (Qt.TextFlag.TextWrapAnywhere if endless else Qt.TextFlag.TextWordWrap)
        tall = metrics.boundingRect(QRectF(0, 0, w, 5000), how, text).height()
        tall = min(tall, metrics.lineSpacing() * most)
        self.p.save()
        self.p.setFont(font)
        self.p.setPen(QColor(INKS.get(color, color)))
        self.p.setClipRect(QRectF(x, y, w, tall + 1))
        self.p.drawText(QRectF(x, y, w, 5000), how, text)
        self.p.restore()
        return tall

    def picture(self, image: QImage, area: QRectF) -> QRectF:
        """As large as fits in ``area``, in its middle."""
        size = image.size().scaled(
            QSize(round(area.width() * ZOOM), round(area.height() * ZOOM)), Qt.AspectRatioMode.KeepAspectRatio
        )
        shown = image.scaled(size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        where = QRectF(0, 0, size.width() / ZOOM, size.height() / ZOOM)
        where.moveCenter(area.center())
        self.p.drawImage(where, shown)
        return where


def _cube(p: QPainter, x: float, y: float, size: float) -> None:
    """The mark of a shop without a logo: something that was printed."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    h, q = size / 2, size / 4
    sides = (
        ("#FFFFFF", ((0, -h), (h, -q), (0, 0), (-h, -q))),
        ("#B9C9F3", ((-h, -q), (0, 0), (0, h), (-h, q))),
        ("#8FA8E6", ((h, -q), (0, 0), (0, h), (h, q))),
    )
    for color, points in sides:
        p.setBrush(QColor(color))
        p.drawPolygon(QPolygonF([QPointF(x + dx, y + dy) for dx, dy in points]))
    p.restore()


def _letterhead(s: _Sheet, i18n: TranslationManager, quote: ClientQuote) -> None:
    """The blue band: who is selling, and which quote this is."""
    band, pale = 82, "#DCE5FB"
    s.fill(TRAY, s.y, W - 2 * TRAY, band, "check_line")
    s.fill(TRAY, s.y + band, W - 2 * TRAY, 3, "check_red")
    middle = s.y + band / 2
    logo = picture_from(quote.logo)
    if logo is not None:
        s.picture(logo, QRectF(s.left - 4, middle - 23, 46, 46))
    else:
        _cube(s.p, s.left + 17, middle, 38)
    x, heading = s.left + 50, i18n.t("workshop.check.quote")
    number = f"Nº {quote.number:06d}" if quote.number else ""
    side = 112 if quote.shop else 90 if number else 0  # what the right part takes
    room = s.right - x - side - 8
    name = quote.shop or heading
    font = _fitting(name, room, 24 if quote.shop else 30, 15, chrome=True)
    s.line(name, x, s.y + (17 if quote.contact else 27), room, 28, LEFT, "#FFFFFF", font)
    if quote.contact:
        font = _fitting(quote.contact, room, 11, 9)
        if QFontMetricsF(font).horizontalAdvance(quote.contact) > room:
            s.words(quote.contact, x, s.y + 45, room, pale, font, most=2)
        else:
            s.line(quote.contact, x, s.y + 45, room, 18, LEFT, pale, font)
    if quote.shop:
        place = s.y + (17 if number else 27)
        s.line(heading.upper(), s.right - side, place, side, 28, RIGHT, "#FFFFFF", _font(20, chrome=True))
    if number:
        s.line(number, s.right - 90, s.y + (45 if quote.shop else 32), 90, 18, RIGHT, pale, _font(12, bold=True))
    s.y += band + 3 + 16


def _who_and_when(s: _Sheet, i18n: TranslationManager, quote: ClientQuote) -> None:
    dates = [(i18n.t("workshop.client.issued"), f"{date.today():%d/%m/%Y}")]
    if quote.until:
        dates.append((i18n.t("workshop.client.until"), quote.until))
    share = s.width / 4
    first = s.right - share * len(dates)
    s.label(i18n.t("workshop.field.client"), s.left, s.y, first - s.left)
    s.line(quote.client or "—", s.left, s.y + 15, first - s.left - 10, 20, LEFT, "check_ink", _font(15, bold=True))
    for place, (name, value) in enumerate(dates):
        how = RIGHT if place == len(dates) - 1 else LEFT
        s.label(name, first + place * share, s.y, share, how)
        s.line(value, first + place * share, s.y + 15, share, 20, how, "check_ink", _font(13, bold=True))
    s.y += 48


def _piece(s: _Sheet, quote: ClientQuote) -> None:
    """The user's photo if there is one, or the piece as the slicer drew it."""
    photo = picture_from(quote.photo)
    drawn = piece_photo(quote.picture, quote.resin) if photo is None else None
    if photo is None and drawn is None:
        return
    area = QRectF(s.left, s.y, s.width, PHOTO)
    s.fill(area.x(), area.y(), area.width(), area.height(), "check_tint")
    if photo is not None:
        s.picture(photo, area)
    elif drawn is not None:
        inside = area.adjusted(30, 14, -30, -14)
        wide = min(inside.width(), drawn.width() * inside.height() / drawn.height())
        shade = QRadialGradient(0, 0, 1)
        shade.setColorAt(0, QColor(27, 36, 80, 70))
        shade.setColorAt(1, QColor(27, 36, 80, 0))
        tall = min(inside.height(), drawn.height() * inside.width() / drawn.width())
        s.p.save()
        s.p.translate(area.center().x(), area.center().y() + tall / 2 - 1)
        s.p.scale(wide * 0.62, 7)
        s.p.setPen(Qt.PenStyle.NoPen)
        s.p.setBrush(QBrush(shade))
        s.p.drawEllipse(QPointF(0, 0), 1, 1)
        s.p.restore()
        s.picture(drawn, inside)
    s.y += PHOTO + 16


def _table(s: _Sheet, i18n: TranslationManager, quote: ClientQuote) -> None:
    t, language, pad = i18n.t, i18n.language, 8
    count, each, total = s.right - 196, s.right - 146, s.right - 78
    s.fill(s.left, s.y, s.width, 22, "check_tint")
    s.label(t("workshop.client.what"), s.left + pad, s.y + 4, 150, LEFT, "check_line")
    s.label(t("workshop.client.count"), count, s.y + 4, 40, CENTER, "check_line")
    s.label(t("workshop.client.unit"), each, s.y + 4, 66, RIGHT, "check_line")
    s.label(t("workshop.check.total"), total, s.y + 4, 78 - pad, RIGHT, "check_line")
    s.y += 22 + 9
    room = count - s.left - pad - 6
    tall = s.words(quote.title, s.left + pad, s.y, room, "check_ink", _font(15, bold=True), most=3)
    tall += s.words(t("workshop.client.about"), s.left + pad, s.y + tall + 1, room, SOFT, _font(11), most=2)

    def figure(value: float) -> str:
        return money(value, language).removeprefix("R$ ")

    s.line(str(quote.pieces), count, s.y, 40, 20, CENTER, "check_ink", _font(13))
    s.line(figure(quote.price / max(1, quote.pieces)), each, s.y, 66, 20, RIGHT, "check_ink", _font(13))
    s.line(figure(quote.price), total, s.y, 78 - pad, 20, RIGHT, "check_ink", _font(13, bold=True))
    s.y += tall + 13
    s.fill(s.left, s.y, s.width, 1, RULE)
    s.y += 12


def _total(s: _Sheet, i18n: TranslationManager, quote: ClientQuote) -> None:
    s.fill(s.left, s.y, s.width, 56, "check_tint")
    s.fill(s.left, s.y, 4, 56, "check_red")
    name = i18n.t("workshop.check.total").upper()
    s.line(name, s.left + 18, s.y, 90, 56, LEFT, "check_ink", _font(20, chrome=True))
    value, room = money(quote.price, i18n.language), s.width - 124
    s.line(value, s.left + 110, s.y, room, 56, RIGHT, "check_red", _fitting(value, room, 40, 20, chrome=True))
    s.y += 56 + 16


def _terms(s: _Sheet, i18n: TranslationManager, quote: ClientQuote) -> None:
    """Only what was filled in."""
    t = i18n.t
    terms = (
        (t("workshop.check.delivery"), quote.when),
        (t("workshop.client.payment"), quote.payment),
        (t("workshop.client.notes"), quote.notes),
    )
    for name, value in terms:
        if value.strip():
            s.label(name, s.left, s.y + 2, 118)
            s.y += s.words(value.strip(), s.left + 124, s.y, s.width - 124, "check_ink", _font(12)) + 5
    if any(value.strip() for _name, value in terms):
        s.y += 8


def client_bill(i18n: TranslationManager, quote: ClientQuote) -> QImage:
    image = QImage(W * ZOOM, 1100 * ZOOM, QImage.Format.Format_RGB32)
    image.fill(QColor(INKS["check_tray"]))
    painter = QPainter(image)
    painter.scale(ZOOM, ZOOM)
    painter.setRenderHints(QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.TextAntialiasing)
    s = _Sheet(painter)
    wide = W - 2 * TRAY
    s.fill(TRAY + 4, TRAY + 4, wide, 1100, DARK)
    s.fill(TRAY, TRAY, wide, 1100, PAPER)
    _letterhead(s, i18n, quote)
    _who_and_when(s, i18n, quote)
    _piece(s, quote)
    _table(s, i18n, quote)
    _total(s, i18n, quote)
    _terms(s, i18n, quote)
    s.fill(s.left, s.y, s.width, 1, RULE)
    s.y += 10
    thanks = script(i18n.t("workshop.client.thanks"), INKS["check_line"], 13, 2)
    small = 0.62
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
    size = QRectF(0, 0, thanks.width() * small, thanks.height() * small)
    size.moveTopLeft(QPointF(s.left + (s.width - size.width()) / 2, s.y))
    painter.drawPixmap(size, thanks, QRectF(thanks.rect()))
    bottom = round(s.y + size.height() + 12)
    s.fill(0, bottom, W, 1100, "check_tray")  # the paper ends here, torn off the pad
    s.fill(TRAY + 4, bottom, wide, 4, DARK)
    for x in range(TRAY, TRAY + wide, 10):
        s.fill(x, bottom, min(5, TRAY + wide - x), 3, PAPER)
    painter.end()
    page = image.copy(QRect(0, 0, W * ZOOM, (bottom + TRAY + 4) * ZOOM))
    return page.scaledToWidth(SENT, Qt.TransformationMode.SmoothTransformation)


# ----- before sending it ------------------------------------------------------------------------


class ClientBillDialog(QDialog):
    """See it, put the last words right; then copy it, save it, or copy the words."""

    def __init__(
        self,
        i18n: TranslationManager,
        quote: ClientQuote,
        told: Callable[[str], None],
        parent: QWidget | None = None,
        keep: Callable[[dict[str, object]], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self._i18n, self._told, self._keep = i18n, told, keep
        self._quote = replace(quote, title=piece_name(quote.title), delivery=quote.when)
        self.setWindowTitle(i18n.t("workshop.copy"))
        outer = QHBoxLayout(self)
        outer.setContentsMargins(20, 20, 20, 16)
        outer.setSpacing(24)
        self._shown = QLabel(self)
        self._shown.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(self._shown)
        side = QVBoxLayout()
        side.setSpacing(8)
        outer.addLayout(side)
        self._build_fields(side)
        side.addStretch(1)
        self.copy = self._button("PrimaryButton", "workshop.client.copy_image", self.copy_image)
        self.save = self._button("SecondaryButton", "workshop.client.save", self.save_image)
        self.words = self._button("SecondaryButton", "workshop.client.copy_text", self.copy_words)
        side.addWidget(self.copy)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.save)
        row.addWidget(self.words)
        side.addLayout(row)
        self.copy.setDefault(True)
        self._soon = QTimer(self)  # not at every letter
        self._soon.setSingleShot(True)
        self._soon.setInterval(150)
        self._soon.timeout.connect(self._draw)
        self._draw()

    def _build_fields(self, side: QVBoxLayout) -> None:
        t, quote = self._i18n.t, self._quote
        self.fields: dict[str, QLineEdit] = {}

        def group(title: str, names: tuple[tuple[str, str, str], ...]) -> QFormLayout:
            heading = QLabel(t(title), self)
            heading.setObjectName("SectionTitle")
            side.addWidget(heading)
            form = QFormLayout()
            form.setHorizontalSpacing(12)
            form.setVerticalSpacing(8)
            for name, label, example in names:
                box = QLineEdit(str(getattr(quote, name)), self)
                box.setPlaceholderText(t(example) if example else "")
                box.setMinimumWidth(px(230))
                box.setCursorPosition(0)
                box.textChanged.connect(self._changed)
                form.addRow(t(label), box)
                self.fields[name] = box
            side.addLayout(form)
            return form

        this = group(
            "workshop.client.this_quote",
            (
                ("title", "workshop.field.title", ""),
                ("client", "workshop.field.client", ""),
                ("delivery", "workshop.check.delivery", "workshop.client.eg_delivery"),
            ),
        )
        self.photo = self._picker("photo", "workshop.client.pick_photo")
        this.addRow(t("workshop.client.photo"), self.photo)
        side.addSpacing(8)
        shop = group(
            "workshop.client.your_shop",
            (
                ("shop", "workshop.client.shop", "workshop.client.eg_shop"),
                ("contact", "workshop.client.contact", "workshop.client.eg_contact"),
                ("payment", "workshop.client.payment", "workshop.client.eg_payment"),
                ("notes", "workshop.client.notes", "workshop.client.eg_notes"),
            ),
        )
        self.days = QSpinBox(self)
        self.days.setRange(0, 365)
        self.days.setSpecialValueText(t("workshop.client.no_limit"))
        self.days.setSuffix(f" {t('workshop.client.days')}")
        self.days.setValue(quote.days)
        self.days.valueChanged.connect(self._changed)
        shop.addRow(t("workshop.client.holds"), self.days)
        self.logo = self._picker("logo", "workshop.client.pick_logo")
        shop.addRow(t("workshop.client.logo"), self.logo)

    def _button(self, name: str, key: str, run: Callable[[], None]) -> QPushButton:
        button = QPushButton(self._i18n.t(key), self)
        button.setObjectName(name)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setAutoDefault(False)
        button.clicked.connect(lambda _checked=False: run())
        return button

    # ----- pictures of his own ---------------------------------------------------------------------

    def _picker(self, name: str, key: str) -> QWidget:
        """Choose a picture, or go back to the one there was."""
        box = QWidget(self)
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        choose = self._button("SecondaryButton", key, lambda: self._choose(name))
        drop = self._button("TextAction", "workshop.client.drop_picture", lambda: self.use_picture(name, ""))
        drop.setVisible(bool(getattr(self._quote, name)))
        row.addWidget(choose)
        row.addWidget(drop)
        row.addStretch(1)
        self._drops = {**getattr(self, "_drops", {}), name: drop}
        return box

    def _choose(self, name: str) -> None:
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
        kinds = f"{self._i18n.t('workshop.client.pictures')} ({PICTURES})"
        path, _kind = QFileDialog.getOpenFileName(self, self._i18n.t(f"workshop.client.pick_{name}"), folder, kinds)
        if path:
            self.use_picture(name, path)

    def use_picture(self, name: str, path: str) -> None:
        """``name``: photo or logo; an empty ``path`` drops it."""
        if path and picture_from(path) is None:
            self._told(self._i18n.t("workshop.client.not_a_picture", name=Path(path).name))
            return
        self._quote = replace(self._quote, **{name: path})  # type: ignore[arg-type]
        self._drops[name].setVisible(bool(path))
        self._draw()

    # ----- what will be sent -------------------------------------------------------------------------

    def _changed(self) -> None:
        self._soon.start()

    def _draw(self) -> None:
        self._soon.stop()
        written = {name: box.text().strip() for name, box in self.fields.items()}
        written["title"] = written["title"] or self._i18n.t("workshop.no_name")
        self._quote = replace(self._quote, days=self.days.value(), **written)  # type: ignore[arg-type]
        self.image = client_bill(self._i18n, self._quote)
        screen = self.screen().availableGeometry().height()
        ratio = self.devicePixelRatioF()
        tall = max(320, min(px(620), screen - 160))
        shown = self.image.scaledToHeight(round(tall * ratio), Qt.TransformationMode.SmoothTransformation)
        shown.setDevicePixelRatio(ratio)
        self._shown.setPixmap(QPixmap.fromImage(shown))
        self._shown.setMinimumWidth(round(shown.width() / ratio))
        self._shown.setAccessibleName(client_text(self._i18n, self._quote))

    def _up_to_date(self) -> None:
        if self._soon.isActive():
            self._draw()

    def done(self, result: int) -> None:
        """What is said in every quote is kept, however he leaves."""
        self._up_to_date()
        quote = self._quote
        if self._keep is not None:
            self._keep(
                {
                    "shop_name": quote.shop,
                    "shop_contact": quote.contact,
                    "shop_logo": quote.logo,
                    "quote_payment": quote.payment,
                    "quote_notes": quote.notes,
                    "quote_days": quote.days,
                }
            )
        super().done(result)

    def copy_image(self) -> None:
        self._up_to_date()
        QApplication.clipboard().setImage(self.image)
        self._told(self._i18n.t("workshop.client.image_copied"))
        self.accept()

    def copy_words(self) -> None:
        self._up_to_date()
        QApplication.clipboard().setText(client_text(self._i18n, self._quote))
        self._told(self._i18n.t("workshop.copied"))
        self.accept()

    def suggested_path(self) -> Path:
        name = "".join(c if c not in '\\/:*?"<>|' else " " for c in self._quote.title).strip(" .") or "3D"
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
        return Path(folder or Path.home()) / f"{self._i18n.t('workshop.check.quote')} - {name}.png"

    def save_image(self) -> None:
        self._up_to_date()
        path, _kind = QFileDialog.getSaveFileName(
            self, self._i18n.t("workshop.client.save"), str(self.suggested_path()), "PNG (*.png)"
        )
        if path:
            self.save_to(Path(path))

    def save_to(self, path: Path) -> None:
        path = path if path.suffix.lower() == ".png" else path.with_name(path.name + ".png")
        if self.image.save(str(path)):
            self._told(self._i18n.t("workshop.client.saved", name=path.name))
            self.accept()
        else:
            self._told(self._i18n.t("workshop.client.not_saved", name=path.name))
