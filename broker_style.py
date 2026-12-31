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

from agent import GAME_DATA
from live_api import ITEMS_CACHE_DIR, ITEMS_INDEX_FILE, PORTRAITS_DIR, PORTRAITS_INDEX_FILE

# Use whichever Qt overlay.py already loaded.
_QT = next(name for name in ("PyQt6", "PySide6", "PyQt5") if f"{name}.QtWidgets" in sys.modules)
_core = importlib.import_module(f"{_QT}.QtCore")
_gui = importlib.import_module(f"{_QT}.QtGui")
_widgets = importlib.import_module(f"{_QT}.QtWidgets")
Qt, QBuffer, QIODevice, QPointF, QRect, QRectF, QSize = (
    _core.Qt, _core.QBuffer, _core.QIODevice, _core.QPointF, _core.QRect, _core.QRectF, _core.QSize
)
QColor, QFont, QFontDatabase, QFontMetrics = _gui.QColor, _gui.QFont, _gui.QFontDatabase, _gui.QFontMetrics
QPainter, QPainterPath, QPen, QPixmap = _gui.QPainter, _gui.QPainterPath, _gui.QPen, _gui.QPixmap
QLabel, QPushButton, QWidget = _widgets.QLabel, _widgets.QPushButton, _widgets.QWidget

FONTS_DIR = Path(__file__).resolve().parent / "assets" / "fonts"

# Colours from the game's own interface (SteamDatabase/GameTracking-Deadlock, checked 2026-12-30).
INK = "#10130D"
CREAM = "#FFEFD7"
FADED = "#A89E8C"      # cream, for what may be overlooked
LIME = "#D8EC57"       # the Broker's own colour
PURPLE = "#6A1FA8"
SOUL = "#99FFD6"
DANGER = "#FF6232"
DEMO = "#E7C8FF"
ITEM_COLORS = {"Weapon": "#F5A02A", "Vitality": "#8FD12B", "Spirit": "#CE90FF"}

EDGE = 5               # how far a torn edge may cut in
PAPER_CACHE = 48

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
def _paper(width: int, height: int, dpr: float, fill: str, under: str, seed: int) -> QPixmap:
    """Drawn once per size, then only copied to the screen."""
    pix = QPixmap(max(1, int(width * dpr)), max(1, int(height * dpr)))
    pix.setDevicePixelRatio(dpr)
    pix.fill(Qt.GlobalColor.transparent)
    rng = random.Random(seed * 7919 + width)  # not the height: a card keeps its edge while it grows
    bite = min(EDGE, height / 9)
    sheet = QRectF(bite, bite * 0.4, width - bite * 2, height - bite * 1.6)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    if under:  # a second sheet showing at the lower left
        painter.setBrush(QColor(under))
        painter.drawPath(_torn_outline(sheet.translated(-bite * 0.8, bite), rng, bite))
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
    size = widget.size()
    painter.drawPixmap(0, 0, _paper(size.width(), size.height(), widget.devicePixelRatioF(), fill, under, seed))


class Paper(QWidget):
    """The sheet a card is printed on."""

    def __init__(self, seed: int = 1, under: str = PURPLE):
        super().__init__()
        self._seed, self._under = seed, under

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
        self._fill, self._ink, self._seed = fill, ink, seed
        self.setFont(poster_font(size))
        self.setMinimumHeight(size + 17)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self) -> QSize:
        return QSize(QFontMetrics(self.font()).horizontalAdvance(self.text()) + 30, self.minimumHeight())

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        hot = self.isEnabled() and self.underMouse()
        draw_paper(self, painter, CREAM if hot else self._fill, "", self._seed)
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
        self.setFixedHeight(22)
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


class Tab(PaperButton):
    """What stays on screen while you play: a scrap of paper with two eyes looking out of it."""

    EYES_W = 30

    def __init__(self, text: str):
        super().__init__(text, INK, LIME, 14, 5)
        self.setMinimumHeight(30)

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
            spot = QPointF(x, self.height() / 2)
            glow = QColor(LIME)
            glow.setAlpha(0 if hot else 60)
            painter.setBrush(glow)
            painter.drawEllipse(spot, 5.5, 5.5)
            painter.setBrush(QColor(INK if hot else "#FFFBE8"))
            painter.drawEllipse(spot, 2.8, 2.8)
        painter.end()


# --- The Brokerman and his shop, drawn here ---

PEEK_EYES = ((0.37, 0.51), (0.63, 0.48))  # where his eyes are in the picture, as fractions of it


@lru_cache(maxsize=16)
def peek(size: int, dpr: float) -> QPixmap:
    """A poster on the wall, ripped open, and somebody looking out from behind it."""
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
        painter.rotate(turn + 7)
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
    painter.setBrush(QColor("#FFFBE8"))
    for x, y in PEEK_EYES:
        painter.drawEllipse(QPointF(x * size, y * size), 4.6 * unit, 4.0 * unit)
    painter.end()
    return pix


class Portrait(QWidget):
    """His picture on a card. Sharp on every screen, because it is drawn for that screen."""

    def __init__(self, size: int):
        super().__init__()
        self.setFixedSize(size, size)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.drawPixmap(0, 0, peek(self.width(), self.devicePixelRatioF()))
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
