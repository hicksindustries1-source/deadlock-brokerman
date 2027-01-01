"""
How the overlay looks: dark torn paper, poster lettering, and the colours Deadlock itself uses for
the Broker, Souls and the three item types. Everything is drawn here in code. Hero and item
pictures are the ones live_api.py already keeps on this PC; without them the text stands alone.
"""
import base64
import html
import importlib
import json
import random
import sys
from functools import lru_cache
from pathlib import Path

import broker_season
import broker_skins
from agent import GAME_DATA
from live_api import ITEMS_CACHE_DIR, ITEMS_INDEX_FILE, PORTRAITS_DIR, PORTRAITS_INDEX_FILE

# Use whichever Qt overlay.py already loaded.
_QT = next(name for name in ("PyQt6", "PySide6", "PyQt5") if f"{name}.QtWidgets" in sys.modules)
_core = importlib.import_module(f"{_QT}.QtCore")
_gui = importlib.import_module(f"{_QT}.QtGui")
_widgets = importlib.import_module(f"{_QT}.QtWidgets")
Qt, QBuffer, QIODevice, QPointF, QRect, QRectF, QSize, QTimer = (
    _core.Qt, _core.QBuffer, _core.QIODevice, _core.QPointF, _core.QRect, _core.QRectF, _core.QSize, _core.QTimer
)
QColor, QFont, QFontDatabase, QFontMetrics = _gui.QColor, _gui.QFont, _gui.QFontDatabase, _gui.QFontMetrics
QPainter, QPainterPath, QPen, QPixmap, QRegion = _gui.QPainter, _gui.QPainterPath, _gui.QPen, _gui.QPixmap, _gui.QRegion
QLabel, QPushButton, QWidget = _widgets.QLabel, _widgets.QPushButton, _widgets.QWidget

FONTS_DIR = Path(__file__).resolve().parent / "assets" / "fonts"

# Colours from the game's own interface (SteamDatabase/GameTracking-Deadlock, checked 2026-12-30).
INK = "#10130D"
CREAM = "#FFEFD7"
FADED = "#BCB29E"      # cream, for what may be overlooked
LIME = "#D8EC57"       # the Broker's own colour
PURPLE = "#6A1FA8"
DEEP = "#38105E"       # the sheet behind the purple one
SOUL = "#99FFD6"
DANGER = "#FF6232"
DEMO = "#E7C8FF"
ITEM_COLORS = {"Weapon": "#F5A02A", "Vitality": "#8FD12B", "Spirit": "#CE90FF"}

EDGE = 5               # how far a torn edge may cut in
PAPER_CACHE = 48

TICK_MS = 150          # he moves like cut paper filmed picture by picture, not smoothly
SETTLE_TICKS = 5       # in a match a card only settles this long when it lands, then nothing moves
SHAPES = 6             # torn edges each sheet goes through

ITEM_KIND = {
    item: shelf.rsplit("_", 1)[-1] for shelf, items in GAME_DATA.get("shop_items", {}).items() for item in items
}


# --- Lettering ---

@lru_cache(maxsize=None)
def _family(file_name: str, fallback: str) -> str:
    families = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(str(FONTS_DIR / file_name)))
    return families[0] if families else fallback


def body_family() -> str:
    return _family("Laila-SemiBold.ttf", "Georgia")


def poster_font(size: int) -> QFont:
    font = QFont(_family("Piedra-Regular.ttf", "Georgia"))
    font.setPixelSize(size)
    return font


def text_css(size: int, color: str = CREAM) -> str:
    return (
        f"color: {color}; font-size: {size}px; font-family: '{body_family()}', Georgia, serif; "
        "border: none; background: transparent;"
    )


def input_css() -> str:
    return f"""
        QLineEdit {{
            {text_css(14)}
            background-color: rgba(0, 0, 0, 120);
            border-bottom: 1px solid rgba(255, 239, 215, 60);
            padding: 5px 8px;
            selection-background-color: {PURPLE};
        }}
        QLineEdit:focus {{ border-bottom: 1px solid {LIME}; background-color: rgba(0, 0, 0, 170); }}
        QLineEdit:disabled {{ color: {FADED}; }}
    """


def item_color(item: str) -> str:
    return ITEM_COLORS.get(ITEM_KIND.get(item, ""), LIME)


def paint(text: str, color: str) -> str:
    return f'<span style="color:{color};">{html.escape(text)}</span>'


# --- What moves ---

class Motion:
    """
    One slow clock for everything that moves. It only runs while something is on screen, and in a match
    it stops as soon as a new card has settled, so it takes nothing from the game.
    """

    def __init__(self):
        self._timer = None
        self._left: dict = {}    # widget on screen -> ticks it may still move in a match
        self._is_on, self._in_match = True, False
        self.is_thinking = lambda: False

    def wake(self, widget: QWidget):
        """Call from showEvent. The widget needs step(), which repaints as little as it can."""
        self._left[widget] = SETTLE_TICKS
        self._run()

    def set_rules(self, is_on: bool, in_match: bool):
        if (is_on, in_match) != (self._is_on, self._in_match):
            self._is_on, self._in_match = is_on, in_match
            if in_match:
                self._left = dict.fromkeys(self._left, SETTLE_TICKS)
            self.refresh()
            if not is_on:
                for widget in list(self._left):
                    try:
                        widget.step(resting=True)  # never frozen in the middle of a blink
                    except RuntimeError:
                        del self._left[widget]
            self._run()

    @property
    def is_playing(self) -> bool:
        """Weather only moves while no match is on."""
        return self._is_on and not self._in_match

    @property
    def in_match(self) -> bool:
        return self._in_match

    def refresh(self):
        """The season or his mood changed: everything on screen is drawn again, once."""
        for widget in list(self._left):
            try:
                widget.update()
            except RuntimeError:
                del self._left[widget]

    def _run(self):
        if self._timer is None:
            self._timer = QTimer()
            self._timer.timeout.connect(self._tick)
        if self._is_on and self._left and not self._timer.isActive():
            self._timer.start(TICK_MS)

    def _tick(self):
        moved = False
        for widget, left in list(self._left.items()):
            try:
                if not widget.isVisible():
                    del self._left[widget]  # its next showEvent brings it back
                    continue
                if self._is_on and (left > 0 or not self._in_match):
                    if self._in_match:
                        self._left[widget] = left - 1
                    widget.step(resting=self._in_match and left == 1)
                    moved = True
            except RuntimeError:  # Qt has already deleted it
                self._left.pop(widget, None)
        if not moved:
            self._timer.stop()


MOTION = Motion()


class Mood:
    """What he thinks of you, in his eyes. broker_lore sets it from Heat and from what you two have done."""

    NORMAL, WARM, WARY, ANGRY, GLAD = "normal", "warm", "wary", "angry", "glad"

    def __init__(self):
        self.now = self.NORMAL


MOOD = Mood()


def draw_eye(painter: QPainter, spot: QPointF, wide: float, tall: float, side: int):
    """One eye. side: -1 for the left one, 1 for the right one. The lids make the expression."""
    mood = MOOD.now
    if mood == Mood.GLAD:
        wide, tall = wide * 1.18, tall * 1.42
    elif mood == Mood.ANGRY:
        wide, tall = wide * 1.15, tall * 1.2
    elif mood == Mood.WARM:
        wide, tall = wide * 1.2, tall * 1.25
    eye = QPainterPath()
    eye.addEllipse(spot, wide, tall)
    lid = QPainterPath()
    if mood == Mood.WARM:  # a smile pushes the lower lid up
        lid.addEllipse(spot + QPointF(0, tall * 1.02), wide * 1.25, tall * 1.05)
    elif mood == Mood.WARY:  # half shut, one more than the other
        shut = 0.10 if side < 0 else 0.42
        lid.addRect(QRectF(spot.x() - wide * 2, spot.y() - tall * 2, wide * 4, tall * (2 - 0.62 + shut)))
        lid.addRect(QRectF(spot.x() - wide * 2, spot.y() + tall * 0.55, wide * 4, tall * 2))
    elif mood == Mood.ANGRY:  # brows down towards the middle
        lid.moveTo(spot + QPointF(side * wide * 1.6, -tall * 1.5))
        lid.lineTo(spot + QPointF(side * wide * 1.6, -tall * 1.05))
        lid.lineTo(spot + QPointF(-side * wide * 1.4, tall * 0.42))
        lid.lineTo(spot + QPointF(-side * wide * 1.4, -tall * 1.5))
        lid.closeSubpath()
    painter.drawPath(eye.subtracted(lid) if not lid.isEmpty() else eye)


class Gaze:
    """Where his eyes are: they blink, look around, and wander while he thinks."""

    def __init__(self):
        self.x, self.open, self._wait, self._n = 0.0, 1.0, random.randint(10, 30), 0

    def step(self, resting: bool = False) -> bool:
        """True when they moved."""
        before = self.x, self.open
        self._n += 1
        if resting:
            self.x, self.open = 0.0, 1.0
        elif MOTION.is_thinking():
            self.x, self.open = (-1.0, 0.0, 1.0, 0.0)[self._n // 3 % 4], 1.0
        elif self.open < 1:
            self.open = 1.0
        else:
            self._wait -= 1
            if self._wait <= 0:
                self._wait = random.randint(9, 34)
                if random.random() < 0.6:
                    self.open = 0.12
                else:
                    self.x = random.choice([x for x in (-1.0, 0.0, 0.0, 1.0) if x != self.x])
        return before != (self.x, self.open)


# --- Torn paper ---

def _torn_outline(area: QRectF, rng: random.Random, bite: float) -> QPainterPath:
    """A rectangle ripped by hand: short straight tears, the corners knocked off."""
    corners = [area.topLeft(), area.topRight(), area.bottomRight(), area.bottomLeft()]
    path, first = QPainterPath(), True
    for i, start in enumerate(corners):
        end = corners[(i + 1) % 4]
        length = abs(end.x() - start.x()) + abs(end.y() - start.y())
        inward = ((0, 1), (-1, 0), (0, -1), (1, 0))[i]
        at = rng.uniform(3, 6)
        while at < length - 3:
            cut = rng.uniform(0, bite) if rng.random() < 0.8 else bite * 1.5
            point = QPointF(
                start.x() + (end.x() - start.x()) * at / length + inward[0] * cut,
                start.y() + (end.y() - start.y()) * at / length + inward[1] * cut,
            )
            path.moveTo(point) if first else path.lineTo(point)
            first = False
            at += rng.uniform(5, 19)
    path.closeSubpath()
    return path


@lru_cache(maxsize=PAPER_CACHE)
def _under(width: int, height: int, seed: int, sheet: int, shape: int) -> QPainterPath:
    """One of the two purple sheets behind a card, in one of its shapes. They stick out on opposite sides."""
    rng, bite = random.Random(seed * 101 + sheet * 17 + shape), _bite(height)
    side = 1 if sheet == 0 else -1
    moved = _sheet(width, height, True).translated(
        side * bite * rng.uniform(0.75, 1.25), bite * (rng.uniform(1.0, 1.4) if sheet else rng.uniform(-0.5, 0.7))
    )
    return _torn_outline(moved, rng, bite)


def _bite(height: int) -> float:
    return min(EDGE, height / 9)


def _sheet(width: int, height: int, has_under: bool) -> QRectF:
    """Where the paper itself lies. With sheets behind it, it leaves room for them to show."""
    bite = _bite(height)
    if not has_under:
        return QRectF(bite, bite * 0.4, width - bite * 2, height - bite * 1.6)
    return QRectF(bite * 1.8, bite * 0.9, width - bite * 3.5, height - bite * 2.9)


@lru_cache(maxsize=PAPER_CACHE)
def _paper(width: int, height: int, dpr: float, fill: str, has_under: bool, seed: int) -> QPixmap:
    """Drawn once per size, then only copied to the screen."""
    pix = QPixmap(max(1, int(width * dpr)), max(1, int(height * dpr)))
    pix.setDevicePixelRatio(dpr)
    pix.fill(Qt.GlobalColor.transparent)
    rng = random.Random(seed * 7919 + width)  # not the height: a card keeps its edge while it grows
    bite, sheet = _bite(height), _sheet(width, height, has_under)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    outline = _torn_outline(sheet, rng, bite * 0.6)
    # The pale core of the paper shows along the tear.
    base = QColor(fill)
    rim = QColor(CREAM)
    rim.setAlpha(120)
    painter.setBrush(rim)
    painter.drawPath(outline)
    painter.setBrush(base)
    painter.drawPath(outline.translated(0.9, 0.9).intersected(outline))
    painter.setClipPath(outline)
    # Print grain and a few creases.
    dark = base.lightness() < 110
    for _ in range(int(width * height / 90)):
        speck = QColor(CREAM if dark else INK)
        speck.setAlpha(rng.randint(4, 16 if dark else 34))
        size = rng.uniform(0.6, 2.2)
        painter.fillRect(QRectF(rng.uniform(0, width), rng.uniform(0, height), size * rng.uniform(1, 3), size), speck)
    for _ in range(1 + height // 160):
        crease = QColor(CREAM if dark else INK)
        crease.setAlpha(13)
        painter.setPen(QPen(crease, 1.2))
        x = rng.uniform(0, width)
        painter.drawLine(QPointF(x, 0), QPointF(x + rng.uniform(-width * 0.5, width * 0.5), height))
    painter.end()
    return pix


def draw_paper(widget: QWidget, painter: QPainter, fill: str = INK, under: str = PURPLE, seed: int = 1):
    """A widget that moves counts its ticks in _tick. The two sheets behind it shift at different speeds."""
    width, height, tick = widget.width(), widget.height(), getattr(widget, "_tick", 0)
    season, dpr = broker_season.current(), widget.devicePixelRatioF()
    look, is_card = broker_season.LOOKS[season], bool(under) and height >= broker_season.SMALL
    worn = broker_skins.look()  # a hero's paper takes the season's colours, never its snow or lights
    if worn:
        look = broker_season.Look(*worn)
    if under:
        deep, under = look.deep or DEEP, look.under or under
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        for sheet, color, pace in ((0, deep, 3), (1, under, 2)):
            painter.setBrush(QColor(color))
            painter.drawPath(_under(width, height, seed, sheet, tick // pace % SHAPES))
        if tick:
            _static(painter, width, height, tick * 7919 + seed, look.specks or "#C98BFF")
        painter.restore()
    painter.drawPixmap(0, 0, _paper(width, height, dpr, fill, bool(under), seed))
    if season == "off" and not worn:
        return
    if is_card:
        painter.save()
        painter.setClipPath(_card_shape(width, height, seed))
        painter.setOpacity(0.4 if MOTION.in_match else 1.0)  # in a match the words come first
        painter.drawPixmap(0, 0, broker_skins.backdrop(width, height, dpr) if worn else broker_season.backdrop(season, width, height, dpr))
        painter.restore()
        broker_skins.gilding(painter, width, height, dpr)
    if season == "off":
        return
    if is_card:
        if MOTION.is_playing and tick:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            broker_season.weather(painter, season, width, height, tick, seed)
    if under or season == "winter":
        painter.drawPixmap(0, 0, broker_season.trim(season, width, height, dpr, seed % 100, is_card))


@lru_cache(maxsize=PAPER_CACHE)
def _card_shape(width: int, height: int, seed: int) -> QPainterPath:
    """The same tear _paper draws."""
    return _torn_outline(_sheet(width, height, True), random.Random(seed * 7919 + width), _bite(height) * 0.6)


def _static(painter: QPainter, width: int, height: int, seed: int, light: str):
    """Specks that jump about in the purple, like a bad signal."""
    rng, rim = random.Random(seed), _bite(height) * 2.6
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)  # only where there is paper
    pale, dark = QColor(light), QColor(INK)
    pale.setAlpha(170)
    dark.setAlpha(150)
    for i in range((width + 2 * height) // 9):
        at = rng.uniform(0, width + 2 * height)
        deep = rng.uniform(0, rim)
        if at < width:
            spot = QPointF(at, height - deep)
        else:
            along = (at - width) / 2
            spot = QPointF(deep if rng.random() < 0.6 else width - deep, along)
        painter.fillRect(QRectF(spot.x(), spot.y(), rng.uniform(1, 4.5), rng.uniform(0.8, 1.8)), dark if i % 3 else pale)


def move_paper(widget: QWidget, resting: bool = False):
    """The next picture of a card's edge. Repaints the edge alone, never the text, unless it snows behind it."""
    widget._tick = getattr(widget, "_tick", 0) + 1
    if resting or (MOTION.is_playing and widget.height() >= broker_season.SMALL and broker_season.current() != "off"):
        widget.update()
        return
    rim = int(_bite(widget.height()) * 3)
    widget.update(QRegion(widget.rect()).subtracted(QRegion(widget.rect().adjusted(rim, rim, -rim, -rim))))


class Paper(QWidget):
    """The sheet a card is printed on."""

    def __init__(self, seed: int = 1, under: str = PURPLE):
        super().__init__()
        self._seed, self._under = seed, under

    def showEvent(self, event):
        super().showEvent(event)
        MOTION.wake(self)

    def step(self, resting: bool = False):
        move_paper(self, resting)

    def paintEvent(self, _event):
        painter = QPainter(self)
        draw_paper(self, painter, INK, self._under, self._seed)
        painter.end()


class Poster(QLabel):
    """A headline in poster lettering, set slightly crooked like the game's own."""

    def __init__(self, text: str = "", size: int = 19, color: str = LIME, tilt: float = -1.6):
        super().__init__(text)
        self._color, self._tilt = QColor(color), tilt
        self.setFont(poster_font(size))
        self.setStyleSheet("border: none; background: transparent;")

    def sizeHint(self) -> QSize:
        metrics = QFontMetrics(self.font())
        width = metrics.horizontalAdvance(self.text())
        return QSize(width + 6, metrics.height() + int(width * abs(self._tilt) / 57) + 2)

    def minimumSizeHint(self) -> QSize:
        return QSize(10, self.sizeHint().height())  # a long title is cut off, never a wider card

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        metrics = QFontMetrics(self.font())
        painter.setFont(self.font())
        painter.translate(2, self.height() - metrics.descent() - 2)
        painter.rotate(self._tilt)
        painter.setPen(QColor(0, 0, 0, 200))
        painter.drawText(QPointF(1.5, 1.5), self.text())
        painter.setPen(self._color)
        painter.drawText(QPointF(0, 0), self.text())
        painter.end()


class OrderLabel(QLabel):
    """Plain text in, item names in their shop colours out. text() still gives the plain words."""

    def __init__(self, item_pattern):
        super().__init__("")
        self._pattern, self._plain = item_pattern, ""
        self.setTextFormat(Qt.TextFormat.RichText)

    def text(self) -> str:
        return self._plain

    def setText(self, text: str):
        self._plain = text
        super().setText(paint_items(text, self._pattern).replace("\n", "<br>"))


def paint_items(text: str, item_pattern) -> str:
    pieces = item_pattern.split(text)
    return "".join(paint(p, item_color(p)) if i % 2 else html.escape(p) for i, p in enumerate(pieces))


class PaperButton(QPushButton):
    """A torn strip of paper. Under the mouse it turns cream, like the game's buttons."""

    def __init__(self, text: str, fill: str = "#2A2C24", ink: str = CREAM, size: int = 16, seed: int = 3):
        super().__init__(text)
        self._fill, self._ink, self._seed, self._twitch = fill, ink, seed, 0
        self.setFont(poster_font(size))
        self.setMinimumHeight(size + 17)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self) -> QSize:
        return QSize(QFontMetrics(self.font()).horizontalAdvance(self.text()) + 30, self.minimumHeight())

    def enterEvent(self, event):
        super().enterEvent(event)
        MOTION.wake(self)

    def step(self, resting: bool = False):
        """The strip shivers under the mouse."""
        twitch = 0 if resting or not (self.underMouse() and self.isEnabled()) else (self._twitch + 1) % 6
        if twitch // 2 != self._twitch // 2:
            self.update()
        self._twitch = twitch

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        hot = self.isEnabled() and self.underMouse()
        draw_paper(self, painter, CREAM if hot else self._fill, "", self._seed + self._twitch // 2 * 100)
        color = QColor(INK if hot else self._ink)
        if not self.isEnabled():
            color.setAlpha(120)
        painter.setPen(color)
        painter.setFont(self.font())
        place = self.rect().translated(0, 1 if self.isDown() else 0)
        painter.drawText(place, Qt.AlignmentFlag.AlignCenter, self.text())
        painter.end()


class Switch(QPushButton):
    """One house rule. On: his eyes are open. Off: they are shut."""

    def __init__(self, words: str, is_on: bool):
        super().__init__(words)
        self.setCheckable(True)
        self.setChecked(is_on)
        self.setFixedHeight(20)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._words_font = QFont(body_family())
        self._words_font.setPixelSize(15)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        is_on, middle = self.isChecked(), Qt.AlignmentFlag.AlignVCenter
        painter.setFont(self._words_font)
        painter.setPen(QColor(LIME if self.underMouse() else CREAM if is_on else FADED))
        painter.drawText(self.rect().adjusted(0, 0, -70, 0), middle | Qt.AlignmentFlag.AlignLeft, self.text())
        painter.setFont(poster_font(13))
        painter.setPen(QColor(LIME if is_on else FADED))
        painter.drawText(self.rect().adjusted(0, 0, -36, 0), middle | Qt.AlignmentFlag.AlignRight, "ON" if is_on else "OFF")
        for x in (self.width() - 22, self.width() - 10):
            spot = QPointF(x, self.height() / 2)
            if is_on:
                painter.setPen(Qt.PenStyle.NoPen)
                glow = QColor(LIME)
                glow.setAlpha(60)
                painter.setBrush(glow)
                painter.drawEllipse(spot, 5.5, 5.5)
                painter.setBrush(QColor("#FFFBE8"))
                painter.drawEllipse(spot, 2.8, 2.8)
            else:
                painter.setPen(QPen(QColor(FADED), 1.6))
                painter.drawLine(spot + QPointF(-4, 0), spot + QPointF(4, 0))
        painter.end()


class Slider(QWidget):
    """A line to pull along: words on the left, how much on the right. All the way left is off."""

    changed = _core.pyqtSignal(int) if hasattr(_core, "pyqtSignal") else _core.Signal(int)
    let_go = _core.pyqtSignal() if hasattr(_core, "pyqtSignal") else _core.Signal()
    TRACK_W = 112

    def __init__(self, words: str, value: int):
        super().__init__()
        self._words, self.value, self._is_held = words, value, False
        self.setFixedHeight(20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._words_font = QFont(body_family())
        self._words_font.setPixelSize(15)

    def _track(self) -> tuple[float, float]:
        right = self.width() - 42.0
        return right - self.TRACK_W, right

    def _pull(self, event):
        left, right = self._track()
        value = round(max(0.0, min(1.0, (event.pos().x() - left) / (right - left))) * 20) * 5
        self._set(value)

    def _set(self, value: int):
        value = max(0, min(100, value))
        if value != self.value:
            self.value = value
            self.changed.emit(value)
            self.update()

    def mousePressEvent(self, event):
        event.accept()  # or the panel would be dragged along
        if event.button() == Qt.MouseButton.LeftButton and event.pos().x() >= self._track()[0] - 10:
            self._is_held = True
            self._pull(event)

    def mouseMoveEvent(self, event):
        event.accept()
        if self._is_held:
            self._pull(event)

    def mouseReleaseEvent(self, event):
        event.accept()
        if self._is_held:
            self._is_held = False
            self.let_go.emit()

    def wheelEvent(self, event):
        event.accept()
        self._set(self.value + (5 if event.angleDelta().y() > 0 else -5))
        self.let_go.emit()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        middle, is_on = Qt.AlignmentFlag.AlignVCenter, self.value > 0
        painter.setFont(self._words_font)
        painter.setPen(QColor(LIME if self.underMouse() else CREAM if is_on else FADED))
        painter.drawText(self.rect(), middle | Qt.AlignmentFlag.AlignLeft, self._words)
        painter.setFont(poster_font(13))
        painter.setPen(QColor(LIME if is_on else FADED))
        painter.drawText(self.rect(), middle | Qt.AlignmentFlag.AlignRight, str(self.value) if is_on else "OFF")
        (left, right), y = self._track(), self.height() / 2
        at = left + (right - left) * self.value / 100
        painter.setPen(QPen(QColor(FADED), 2))
        painter.drawLine(QPointF(left, y), QPointF(right, y))
        painter.setPen(QPen(QColor(LIME), 3))
        if is_on:
            painter.drawLine(QPointF(left, y), QPointF(at, y))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#FFFBE8" if is_on else FADED))
        painter.drawEllipse(QPointF(at, y), 5.5, 5.5)
        painter.end()


def how_long(seconds: float) -> str:
    """"3 days", "2 hours 5 minutes", "40 seconds": the two biggest parts."""
    left = max(1, int(seconds + 0.999))
    if left < 60:
        return f"{left} second{'s' * (left != 1)}"
    minutes = -(-left // 60)
    parts = [(minutes // 1440, "day"), (minutes // 60 % 24, "hour"), (minutes % 60, "minute")]
    first = next(i for i, (n, _) in enumerate(parts) if n)
    return " ".join(f"{n} {word}{'s' * (n != 1)}" for n, word in parts[first:first + 2] if n)


class LockScreen(QWidget):
    """He threw you out: his whole panel goes black, with a lock on it and the time you still have to wait."""

    HEIGHT = 390

    def __init__(self, panel: QWidget):
        super().__init__(panel)
        self.whole, self.left, self.said = 0.0, 0.0, ""
        self.hide()

    def show_time(self, whole: float, left: float, said: str):
        before = (how_long(self.left), self.said)
        self.whole, self.left, self.said = whole, left, said
        self.setGeometry(self.parentWidget().rect())
        if before != (how_long(left), said):
            self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        # Only on paper that is there already, so the black ends at the torn edge.
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
        painter.fillRect(self.rect(), QColor("#050506"))
        middle = self.width() / 2
        # The lock: shackle, body, and his eyes where the keyhole would be
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(FADED), 11, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        shackle = QPainterPath(QPointF(middle - 29, 110))
        shackle.lineTo(middle - 29, 83)
        shackle.arcTo(QRectF(middle - 29, 54, 58, 58), 180, -180)
        shackle.lineTo(middle + 29, 110)
        painter.drawPath(shackle)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(LIME))
        painter.drawRoundedRect(QRectF(middle - 47, 106, 94, 74), 9, 9)
        painter.setBrush(QColor("#050506"))
        painter.drawRoundedRect(QRectF(middle - 32, 128, 64, 30), 6, 6)
        for side in (-1, 1):
            painter.setBrush(QColor("#FFFBE8"))
            draw_eye(painter, QPointF(middle + side * 14, 143), 7.5, 4.5, side)

        flags = Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap
        wide = QRectF(24, 0, self.width() - 48, 60)
        painter.setFont(poster_font(30))
        painter.setPen(QColor(LIME))
        painter.drawText(wide.translated(0, 194), flags, "LOCKED OUT")
        words = QFont(body_family())
        words.setPixelSize(16)
        painter.setFont(words)
        painter.setPen(QColor(CREAM))
        painter.drawText(wide.translated(0, 240), flags, f"You have been locked from entering the Brokerman's shop for {how_long(self.whole)}.")
        painter.setFont(poster_font(18))
        painter.setPen(QColor(DANGER))
        painter.drawText(wide.translated(0, 294), flags, f"{how_long(self.left)} left")
        words.setPixelSize(14)
        painter.setFont(words)
        painter.setPen(QColor(FADED))
        painter.drawText(wide.translated(0, 326), flags, f'You said "{self.said}".' if self.said else "You know what you said.")
        painter.end()


class Tab(PaperButton):
    """What stays on screen while you play: a scrap of paper with two eyes looking out of it."""

    EYES_W = 30

    def __init__(self, text: str):
        super().__init__(text, INK, LIME, 14, 5)
        self.setMinimumHeight(30)
        self._gaze = Gaze()

    def showEvent(self, event):
        super().showEvent(event)
        MOTION.wake(self)

    def step(self, resting: bool = False):
        self._tick = getattr(self, "_tick", 0) + 1
        self._gaze.step(resting)
        self.update()  # too small to be worth less

    def sizeHint(self) -> QSize:
        return super().sizeHint() + QSize(self.EYES_W - 4, 0)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        hot = self.underMouse()
        draw_paper(self, painter, CREAM if hot else INK, PURPLE, self._seed)
        painter.setPen(QColor(INK if hot else self._ink))
        painter.setFont(self.font())
        words = self.rect().adjusted(self.EYES_W + 6, 0, -8, 0)
        painter.drawText(words, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())
        painter.setPen(Qt.PenStyle.NoPen)
        for x in (18, 28):
            spot = QPointF(x + self._gaze.x * 1.5, self.height() / 2 - 1)
            glow = QColor(LIME)
            glow.setAlpha(0 if hot else int(60 * self._gaze.open))
            painter.setBrush(glow)
            painter.drawEllipse(spot, 5.5, 5.5)
            painter.setBrush(QColor(INK if hot else "#FFFBE8"))
            draw_eye(painter, spot, 2.9, 2.9 * self._gaze.open, -1 if x == 18 else 1)
        painter.end()


# --- The Brokerman and his shop, drawn here ---

PEEK_EYES = ((0.37, 0.51), (0.63, 0.48))  # where his eyes are in the picture, as fractions of it


RAY_STEPS = 6  # pictures until the rays look the same again


@lru_cache(maxsize=36)
def peek(size: int, dpr: float, turned: int = 0) -> QPixmap:
    """A poster on the wall, ripped open. Portrait puts his eyes in the hole."""
    pix = QPixmap(int(size * dpr), int(size * dpr))
    pix.setDevicePixelRatio(dpr)
    pix.fill(Qt.GlobalColor.transparent)
    rng, unit = random.Random(11), size / 64
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    sheet = _torn_outline(QRectF(unit, unit, size - 2 * unit, size - 2 * unit), rng, 2.2 * unit)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(PURPLE))
    painter.drawPath(sheet)
    painter.setClipPath(sheet)
    # Old print on the poster: rays in his own colour, from behind the rip.
    middle = QPointF(size * 0.5, size * 0.49)
    ray = QColor(LIME)
    ray.setAlpha(46)
    painter.setBrush(ray)
    for turn in range(0, 360, 30):
        painter.save()
        painter.translate(middle)
        painter.rotate(turn + 7 + turned * 30 / RAY_STEPS)
        beam = QPainterPath(QPointF(0, 0))
        beam.lineTo(size, -size * 0.13)
        beam.lineTo(size, size * 0.13)
        beam.closeSubpath()
        painter.drawPath(beam)
        painter.restore()
    # The rip: pale paper core around a dark hole, ragged along both lips.
    for grow, color in ((2.2 * unit, CREAM), (0.0, "#070806")):
        rng = random.Random(23)
        steps = 13
        upper, lower = [], []
        for step in range(steps + 1):
            along = step / steps
            opening = size * 0.17 * (1 - abs(2 * along - 1) ** 5)
            x, tilt = size * (0.06 + 0.88 * along), size * 0.10 * (0.5 - along)
            tooth = 5.5 * unit if step % 2 else 0
            upper.append(QPointF(x, middle.y() + tilt - opening - grow - tooth * rng.uniform(0.3, 1.2)))
            lower.append(QPointF(x, middle.y() + tilt + opening + grow + (5.5 * unit - tooth) * rng.uniform(0.3, 1.2)))
        hole = QPainterPath(QPointF(size * 0.03 - grow * 0.6, middle.y()))
        for point in upper:
            hole.lineTo(point)
        hole.lineTo(QPointF(size * 0.97 + grow * 0.6, middle.y()))
        for point in reversed(lower):
            hole.lineTo(point)
        hole.closeSubpath()
        painter.setBrush(QColor(color))
        painter.drawPath(hole)
    painter.end()
    return pix


class Portrait(QWidget):
    """His picture on a card. Sharp on every screen, because it is drawn for that screen."""

    def __init__(self, size: int):
        super().__init__()
        self.setFixedSize(size, size)
        self.gaze, self._tick, self._turned = Gaze(), 0, 0

    def eyes(self) -> list:
        """Where they are now, for the glow that broker_lore puts over them."""
        size = self.width()
        return [QPointF((x + self.gaze.x * 0.045) * size, y * size) for x, y in PEEK_EYES]

    def showEvent(self, event):
        super().showEvent(event)
        MOTION.wake(self)

    def step(self, resting: bool = False):
        """The rays behind him turn slowly, faster while he thinks."""
        self._tick += 1
        turns = self._tick % (1 if MOTION.is_thinking() else 4) == 0
        self._turned = (self._turned + turns) % RAY_STEPS
        if self.gaze.step(resting) or turns:
            self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.drawPixmap(0, 0, peek(self.width(), self.devicePixelRatioF(), self._turned))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#FFFBE8"))
        unit = self.width() / 64
        for side, spot in zip((-1, 1), self.eyes()):
            draw_eye(painter, spot, 4.6 * unit, 4.0 * unit * self.gaze.open, side)
        if not broker_skins.hat(painter, self.width()):
            broker_season.hat(painter, broker_season.current(), self.width())
        painter.end()


@lru_cache(maxsize=8)
def shelves(width: int, height: int, dpr: float) -> QPixmap:
    """The stock at the back of the shop: rows of bottles, boxes and books. Meant to be barely seen."""
    pix = QPixmap(max(1, int(width * dpr)), max(1, int(height * dpr)))
    pix.setDevicePixelRatio(dpr)
    pix.fill(Qt.GlobalColor.transparent)
    rng = random.Random(5)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(CREAM))
    board = 96
    while board < height + 90:
        painter.drawRect(QRectF(0, board, width, 4))
        x = rng.uniform(4, 16)
        while x < width - 14:
            kind = rng.choice(("bottle", "box", "books", "jar", "gap"))
            if kind == "bottle":
                w, h = rng.uniform(13, 18), rng.uniform(38, 56)
                painter.drawRoundedRect(QRectF(x, board - h * 0.62, w, h * 0.62), 3, 3)
                painter.drawRect(QRectF(x + w * 0.34, board - h, w * 0.32, h * 0.42))
            elif kind == "jar":
                w, h = rng.uniform(20, 28), rng.uniform(24, 34)
                painter.drawRoundedRect(QRectF(x, board - h, w, h), 7, 7)
                painter.drawRect(QRectF(x + 3, board - h - 5, w - 6, 4))
            elif kind == "box":
                w, h = rng.uniform(26, 44), rng.uniform(18, 36)
                painter.drawRect(QRectF(x, board - h, w, h * 0.28))
                painter.drawRect(QRectF(x, board - h * 0.68, w, h * 0.68))
            elif kind == "books":
                w = 0
                for _ in range(rng.randint(2, 5)):
                    thick, h = rng.uniform(5, 9), rng.uniform(28, 44)
                    painter.drawRect(QRectF(x + w, board - h, thick, h))
                    w += thick + 1.5
            else:
                w = rng.uniform(10, 26)
            x += w + rng.uniform(5, 12)
        board += 92
    painter.end()
    return pix


# --- Faces and items, from the pictures on this PC ---

def _read_index(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


@lru_cache(maxsize=1)
def _index_at(stamps: tuple) -> tuple[dict, dict]:
    return _read_index(PORTRAITS_INDEX_FILE), _read_index(ITEMS_INDEX_FILE)


def _picture_file(name: str) -> Path | None:
    def _stamp(path: Path) -> float:
        try:
            return path.stat().st_mtime
        except OSError:
            return 0.0

    heroes, items = _index_at((_stamp(PORTRAITS_INDEX_FILE), _stamp(ITEMS_INDEX_FILE)))
    if isinstance(heroes.get(name), str):
        path = PORTRAITS_DIR / heroes[name]
    elif isinstance(items.get(name), dict) and items[name].get("icon_path"):
        # Saved with the full path of whichever PC wrote it, so only the file name counts.
        path = ITEMS_CACHE_DIR / str(items[name]["icon_path"]).replace("\\", "/").rsplit("/", 1)[-1]
    else:
        return None
    return path if path.is_file() else None


@lru_cache(maxsize=128)
def _picture_pix(path: str, _changed: float, size: int, dpr: float, is_hero: bool) -> QPixmap | None:
    source = QPixmap(path)
    if source.isNull():
        return None
    pix = QPixmap(int(size * dpr), int(size * dpr))
    pix.fill(Qt.GlobalColor.transparent)
    side = pix.width()
    painter = QPainter(pix)
    painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    if is_hero:
        # A head looking out over the rim of a coin, as in the game's top bar.
        coin = QRectF(side * 0.06, side * 0.12, side * 0.88, side * 0.88)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#8638C9"))  # his purple, lit up enough for dark faces
        painter.drawEllipse(coin)
        window = QPainterPath()
        window.addEllipse(coin)
        above = QPainterPath()
        above.addRect(QRectF(0, 0, side, coin.center().y()))
        painter.setClipPath(window.united(above))
        head = QRect(0, 0, source.width(), min(source.width(), source.height()))
    else:
        head = source.rect()
    scaled = source.copy(head).scaled(
        side, side, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
    )
    painter.drawPixmap((side - scaled.width()) // 2, (side - scaled.height()) // 2, scaled)
    painter.end()
    return pix


@lru_cache(maxsize=128)
def _picture_html(path: str, changed: float, size: int, dpr: float, is_hero: bool) -> str:
    pix = _picture_pix(path, changed, size, dpr, is_hero)
    if pix is None:
        return ""
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pix.save(buffer, "PNG")
    data = base64.b64encode(bytes(buffer.data())).decode("ascii")
    return f'<img src="data:image/png;base64,{data}" width="{size}" height="{size}">'


def picture(name: str, size: int, dpr: float) -> str:
    """The hero or item as an HTML image, or "" when this PC does not have the picture."""
    path = _picture_file(name)
    if path is None:
        return ""
    return _picture_html(str(path), path.stat().st_mtime, size, dpr, path.parent == PORTRAITS_DIR)


def face(name: str, size: int, dpr: float) -> QPixmap | None:
    """The hero's head on a coin, or None when this PC does not have the picture."""
    path = _picture_file(name)
    if path is None:
        return None
    pix = _picture_pix(str(path), path.stat().st_mtime, int(size * dpr), 1.0, True)
    return pix


def _coin(painter: QPainter, spot: QRectF, name: str, dpr: float):
    """A hero's face, or their first letters while the picture is missing."""
    pix = face(name, int(spot.width()), dpr) if name else None
    if pix is not None:
        painter.drawPixmap(spot, pix, QRectF(pix.rect()))
        return
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#8638C9" if name else "#2A2C24"))
    painter.drawEllipse(spot.adjusted(2, 4, -2, 0))
    painter.setPen(QColor(CREAM if name else FADED))
    painter.setFont(poster_font(15))
    painter.drawText(spot.adjusted(0, 4, 0, 0), Qt.AlignmentFlag.AlignCenter, name[:2] or "?")


def draw_lineup(painter: QPainter, area, names: list[str], lit: int, slots: int, size: int, dpr: float):
    """"Who got you?" with one face lit. The place after the last face is the way out."""
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    out = lit >= len(names)
    painter.setFont(poster_font(19))
    painter.setPen(QColor(LIME))
    painter.drawText(area.adjusted(0, 0, 0, -area.height() + 28), Qt.AlignmentFlag.AlignVCenter, "WHO GOT YOU?")
    painter.setPen(QColor(FADED if out else DANGER))
    painter.drawText(
        area.adjusted(0, 0, 0, -area.height() + 28), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
        "NEVER MIND" if out else names[lit].upper(),
    )
    step = area.width() / slots
    for i in range(len(names) + 1):
        here = i == lit
        side = size if here else size * 0.8
        spot = QRectF(area.left() + i * step + (step - side) / 2, area.top() + 36 + (size - side) / 2, side, side)
        painter.setOpacity(1.0 if here else 0.5)
        if i < len(names):
            _coin(painter, spot, names[i], dpr)
        else:
            painter.setFont(poster_font(24))
            painter.setPen(QColor(CREAM))
            painter.drawText(spot, Qt.AlignmentFlag.AlignCenter, "X")
        if here:
            painter.fillRect(QRectF(spot.left() + 4, spot.bottom() + 5, side - 8, 4), QColor(LIME))
    painter.setOpacity(1.0)


class Street(QWidget):
    """
    Who is in the match, as faces: you on the left, the other team on the right. Nothing to type.
    A click on an enemy picks them, a second click lets them go.
    """

    ME, FOE, TEAM = 44, 36, 6

    def __init__(self, on_pick):
        super().__init__()
        self._on_pick = on_pick
        self.me, self.foes, self.lane, self.picked, self.marked = "", [], [], [], []
        self.show_team = False
        self.setFixedHeight(56)
        self.setMouseTracking(True)
        self.setStyleSheet(f"QToolTip {{ color: {CREAM}; background-color: {INK}; border: 1px solid {PURPLE}; }}")

    def show_match(self, me: str, foes: list[str], lane: list[str], picked: list[str], marked: list[str], team: bool):
        state = (me, list(foes), list(lane), list(picked), list(marked), team)
        if state != (self.me, self.foes, self.lane, self.picked, self.marked, self.show_team):
            self.me, self.foes, self.lane, self.picked, self.marked, self.show_team = state
            self.update()

    def _spots(self) -> list[QRectF]:
        step = (self.width() - self.ME - 16) / self.TEAM
        y = (self.height() - self.FOE) / 2 - 2
        return [QRectF(self.ME + 16 + i * step + (step - self.FOE) / 2, y, self.FOE, self.FOE) for i in range(self.TEAM)]

    def _foe_at(self, point) -> str:
        if self.show_team:
            for i, spot in enumerate(self._spots()):
                if spot.adjusted(-2, -6, 2, 8).contains(QPointF(point)):
                    return self.foes[i] if i < len(self.foes) else "?"
        return ""

    def mousePressEvent(self, event):
        name = self._foe_at(event.pos())
        if name and name != "?" and event.button() == Qt.MouseButton.LeftButton:
            self._on_pick(name)
            event.accept()
        else:
            event.ignore()  # so the panel can still be dragged by the paper around the faces

    def mouseMoveEvent(self, event):
        name = self._foe_at(event.pos())
        self.setToolTip("Can't see this one yet" if name == "?" else name)
        self.setCursor(Qt.CursorShape.PointingHandCursor if name and name != "?" else Qt.CursorShape.ArrowCursor)
        event.ignore()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        dpr = self.devicePixelRatioF()
        me = QRectF(0, (self.height() - self.ME) / 2 - 2, self.ME, self.ME)
        _coin(painter, me, self.me, dpr)
        if not self.show_team:
            painter.setPen(QColor(LIME))
            painter.setFont(poster_font(20))
            painter.drawText(
                self.rect().adjusted(self.ME + 10, 0, 0, -2), Qt.AlignmentFlag.AlignVCenter, self.me or "Pick a hero"
            )
            painter.end()
            return
        for i, spot in enumerate(self._spots()):
            name = self.foes[i] if i < len(self.foes) else ""
            if self.picked and name not in self.picked:
                painter.setOpacity(0.45)
            _coin(painter, spot, name, dpr)
            painter.setOpacity(1.0)
            bar = QRectF(spot.left() + 4, spot.bottom() + 4, spot.width() - 8, 3)
            if name in self.picked:
                painter.fillRect(bar, QColor(LIME))
            elif name in self.lane:
                painter.fillRect(bar, QColor(DANGER))
            if name in self.marked:
                painter.setPen(QPen(QColor(INK), 1.5))
                painter.setBrush(QColor(DANGER))
                painter.drawEllipse(QPointF(spot.right() - 4, spot.top() + 5), 4.5, 4.5)
        painter.end()


class Shelf(QWidget):
    """All heroes as small faces: lit when you can take them into Ranked. A click corrects him."""

    ACROSS, STEP = 9, 33

    def __init__(self, on_click):
        super().__init__()
        self._on_click = on_click
        self.names, self.mine, self.gone, self.best, self.words = [], set(), set(), "", {}
        self.setMouseTracking(True)
        self.setStyleSheet(f"QToolTip {{ color: {CREAM}; background-color: {INK}; border: 1px solid {PURPLE}; }}")

    def show_heroes(self, names: list[str], mine: set[str], gone: set[str], best: str, words: dict[str, str]):
        """gone: already in this match. best: the one to swap to. words: what a face says under the pointer."""
        state = (list(names), set(mine), set(gone), best, dict(words))
        if state != (self.names, self.mine, self.gone, self.best, self.words):
            self.names, self.mine, self.gone, self.best, self.words = state
            self.setFixedHeight(-(-len(self.names) // self.ACROSS) * self.STEP + 2)
            self.update()

    def _spot(self, i: int) -> QRectF:
        step = self.width() / self.ACROSS
        return QRectF(i % self.ACROSS * step + (step - 28) / 2, i // self.ACROSS * self.STEP, 28, 28)

    def _name_at(self, point) -> str:
        return next((name for i, name in enumerate(self.names) if self._spot(i).adjusted(-2, -1, 2, 4).contains(QPointF(point))), "")

    def mousePressEvent(self, event):
        name = self._name_at(event.pos())
        if name and event.button() == Qt.MouseButton.LeftButton:
            self._on_click(name)
            event.accept()
        else:
            event.ignore()

    def mouseMoveEvent(self, event):
        name = self._name_at(event.pos())
        self.setToolTip(self.words.get(name, name))
        self.setCursor(Qt.CursorShape.PointingHandCursor if name else Qt.CursorShape.ArrowCursor)
        event.ignore()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        dpr = self.devicePixelRatioF()
        for i, name in enumerate(self.names):
            spot = self._spot(i)
            painter.setOpacity(1.0 if name in self.mine and name not in self.gone else 0.22)
            _coin(painter, spot, name, dpr)
            painter.setOpacity(1.0)
            if name == self.best or name in self.gone:
                bar = QRectF(spot.left() + 3, spot.bottom() + 1, spot.width() - 6, 3)
                painter.fillRect(bar, QColor(LIME if name == self.best else DANGER))
        painter.end()


class Rack(QWidget):
    """What he sells, side by side: bright when it is yours, paler while he keeps it from you."""

    def __init__(self, on_click):
        super().__init__()
        self._on_click = on_click
        self.keys, self.mine, self.open, self.picked, self.up, self.words = [], set(), set(), "", set(), {}
        self.across, self.side = 9, 28
        self.setMouseTracking(True)
        self.setStyleSheet(f"QToolTip {{ color: {CREAM}; background-color: {INK}; border: 1px solid {PURPLE}; }}")

    def show_wares(self, keys: list[str], mine: set[str], can: set[str], picked: str, up: set[str], words: dict[str, str]):
        """can: what he would sell you. up: what hangs or is worn now."""
        self.keys, self.mine, self.open, self.picked, self.up, self.words = list(keys), set(mine), set(can), picked, set(up), dict(words)
        self.across, self.side = (9, 28) if len(keys) > 20 else (6, 40) if len(keys) > 5 else (len(keys), 52)
        self.setFixedHeight(-(-len(keys) // self.across) * (self.side + 6) + 1)
        self.update()

    def _spot(self, i: int) -> QRectF:
        step = self.width() / self.across
        return QRectF(i % self.across * step + (step - self.side) / 2, i // self.across * (self.side + 6), self.side, self.side)

    def _key_at(self, point) -> str:
        return next((key for i, key in enumerate(self.keys) if self._spot(i).adjusted(-2, -1, 2, 5).contains(QPointF(point))), "")

    def mousePressEvent(self, event):
        key = self._key_at(event.pos())
        if key and event.button() == Qt.MouseButton.LeftButton:
            self._on_click(key)
            event.accept()
        else:
            event.ignore()

    def mouseMoveEvent(self, event):
        key = self._key_at(event.pos())
        self.setToolTip(self.words.get(key, ""))
        self.setCursor(Qt.CursorShape.PointingHandCursor if key else Qt.CursorShape.ArrowCursor)
        event.ignore()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for i, key in enumerate(self.keys):
            spot = self._spot(i)
            painter.setOpacity(1.0 if key in self.mine or key == self.picked else 0.62 if key in self.open else 0.3)
            if key.startswith("paper:"):
                broker_skins.draw_print(painter, spot, key[6:])
            else:
                broker_skins.draw_ware(painter, spot, key)
            painter.setOpacity(1.0)
            if key == self.picked or key in self.up:
                painter.fillRect(QRectF(spot.left() + 3, spot.bottom() + 2, spot.width() - 6, 2.5), QColor(LIME if key == self.picked else SOUL))
        painter.end()


class Ledge(QWidget):
    """A board across his shop with what you bought for it. Only between matches, so it costs nothing while you play."""

    def __init__(self):
        super().__init__()
        self.pieces, self._tick = [], 0
        self.setFixedHeight(48)

    def show_pieces(self, pieces: list[str]):
        if pieces != self.pieces:
            self.pieces = list(pieces)
            self.update()

    def showEvent(self, event):
        super().showEvent(event)
        MOTION.wake(self)

    def step(self, resting: bool = False):
        self._tick += 1
        if resting or self._tick % 2 == 0:
            self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#5B3F27"))
        painter.drawRect(QRectF(0, 42, self.width(), 4))
        painter.setBrush(QColor("#8A6340"))
        painter.drawRect(QRectF(0, 42, self.width(), 1.5))
        step = self.width() / max(1, len(self.pieces))
        for i, piece in enumerate(self.pieces):
            painter.save()
            size = min(36.0, step)
            painter.translate(i * step + (step - size) / 2, 42 - size)
            painter.scale(size / 40, size / 40)
            broker_skins.draw_piece(painter, piece, self._tick)
            painter.restore()
        painter.end()
