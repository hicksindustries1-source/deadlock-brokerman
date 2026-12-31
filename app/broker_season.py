"""
What the season does to his shop: the colour of the torn sheets, what hangs on the edge, what falls past
the shelves. Everything is drawn here in code. broker_style.py asks look() and calls the three draw functions.

The season comes from this PC's date and time zone, or from what the player picked under "House rules".
"""
import importlib
import math
import random
import sys
import time
from functools import lru_cache
from typing import NamedTuple

import broker_switches

_QT = next(name for name in ("PyQt6", "PySide6", "PyQt5") if f"{name}.QtWidgets" in sys.modules)
_core, _gui = importlib.import_module(f"{_QT}.QtCore"), importlib.import_module(f"{_QT}.QtGui")
Qt, QPointF, QRectF = _core.Qt, _core.QPointF, _core.QRectF
QColor, QLinearGradient, QPainter, QPainterPath = _gui.QColor, _gui.QLinearGradient, _gui.QPainter, _gui.QPainterPath
QPen, QPixmap, QRadialGradient = _gui.QPen, _gui.QPixmap, _gui.QRadialGradient

SMALL = 60           # lower than this it is a button or a strip: no weather, no garland
SNOW, SHADE = "#F2F9FF", "#A9CBE3"
BULBS = ("#FF4B4B", "#4BE07A", "#FFD24B", "#5BB8FF")
PETALS = ("#FFB7D3", "#FFD9E8", "#FFF3B0")
LEAVES = ("#E8782A", "#C9401F", "#F0B030", "#9C4A1A")


class Look(NamedTuple):
    under: str       # the bright torn sheet, "" for his own purple
    deep: str        # the one behind it
    specks: str      # the light static in them


LOOKS = {
    "off": Look("", "", ""),
    "winter": Look("#CFE6F5", "#2D6FA8", "#FFFFFF"),
    "spring": Look("#FFD84A", "#F07FAE", "#FFFFFF"),
    "summer": Look("#FF8B3D", "#0E9AA0", "#FFE9A0"),
    "autumn": Look("#C8501C", "#E5A52E", "#FFD08A"),
}

# Time zones south of the equator, by Windows' own names, which are the same in every language.
_SOUTH = (
    "AUS ", "E. Australia", "W. Australia", "Aus Central W", "Cen. Australia", "Tasmania", "Lord Howe", "New Zealand", "Chatham",
    "Fiji", "Tonga", "Samoa", "Norfolk", "South Africa", "Namibia", "Mauritius", "Madagascar", "Argentina", "E. South America",
    "SA Eastern", "Bahia", "Tocantins", "Central Brazilian", "Montevideo", "Paraguay", "Pacific SA", "Magallanes", "SA Western",
)


@lru_cache(maxsize=1)
def is_south() -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\TimeZoneInformation") as key:
            return str(winreg.QueryValueEx(key, "TimeZoneKeyName")[0]).startswith(_SOUTH)
    except (ImportError, OSError, AttributeError):  # then the date alone decides, and the player can pick
        return False


def by_date(month: int, south: bool) -> str:
    return ("winter", "spring", "summer", "autumn")[(month % 12 // 3 + (2 if south else 0)) % 4]


def current() -> str:
    picked = broker_switches.season()
    return picked if picked in LOOKS else by_date(time.localtime().tm_mon, is_south())


def look() -> Look:
    return LOOKS[current()]


def _alpha(color: str, alpha: int) -> QColor:
    result = QColor(color)
    result.setAlpha(alpha)
    return result


def _start(width: int, height: int, dpr: float) -> tuple[QPixmap, QPainter]:
    pix = QPixmap(max(1, int(width * dpr)), max(1, int(height * dpr)))
    pix.setDevicePixelRatio(dpr)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    return pix, painter


# --- On the paper, behind the words. Kept dark enough for cream and lime letters. ---

@lru_cache(maxsize=16)
def backdrop(season: str, width: int, height: int, dpr: float) -> QPixmap:
    pix, painter = _start(width, height, dpr)
    rng = random.Random(41)
    if season == "winter":
        sky = QLinearGradient(0, 0, 0, height)
        for stop, alpha in ((0.0, 80), (0.5, 34), (1.0, 60)):
            sky.setColorAt(stop, _alpha("#2F6FB0", alpha))
        painter.fillRect(QRectF(0, 0, width, height), sky)
        if height > 150:
            for row, alpha in ((0.0, 30), (1.0, 46)):  # a line of firs
                painter.setBrush(_alpha("#7FB6DC" if not row else "#0A2B22", alpha + 40 * int(row)))
                x = -10.0
                while x < width:
                    tall = rng.uniform(46, 84) * (1 - 0.25 * row)
                    for part in range(3):
                        top, half = height - tall + part * tall * 0.24, (6 + part * 5) * tall / 70
                        tree = QPainterPath(QPointF(x, top))
                        tree.lineTo(x + half, top + tall * 0.42)
                        tree.lineTo(x - half, top + tall * 0.42)
                        painter.drawPath(tree)
                    x += rng.uniform(16, 34)
    elif season == "spring":
        painter.fillRect(QRectF(0, 0, width, height), _alpha("#3F8A34", 58))
        sun = QPointF(width * 0.93, 0)
        light = QRadialGradient(sun, max(width, height) * 0.95)
        for stop, alpha in ((0.0, 66), (0.35, 28), (1.0, 0)):
            light.setColorAt(stop, _alpha("#FFE070", alpha))
        painter.fillRect(QRectF(0, 0, width, height), light)
        painter.translate(sun)
        painter.setBrush(_alpha("#FFF0A8", 12))
        for turn in range(96, 200, 13):
            painter.save()
            painter.rotate(turn)
            beam = QPainterPath(QPointF(0, 0))
            beam.lineTo(height * 1.6, -height * 0.07)
            beam.lineTo(height * 1.6, height * 0.07)
            painter.drawPath(beam)
            painter.restore()
        painter.resetTransform()
    elif season == "summer":
        dusk = QLinearGradient(0, 0, 0, height)
        for stop, color, alpha in ((0.0, "#1B4F78", 90), (0.55, "#8A2C63", 74), (1.0, "#E8622A", 96)):
            dusk.setColorAt(stop, _alpha(color, alpha))
        painter.fillRect(QRectF(0, 0, width, height), dusk)
        if height > 150:
            painter.setBrush(_alpha("#FFC04A", 60))
            painter.drawEllipse(QPointF(width * 0.72, height - 52), 44, 44)
            x = 0.0
            while x < width:  # rooftops and water tanks
                w, h = rng.uniform(20, 40), rng.uniform(26, 74)
                painter.setBrush(QColor(14, 12, 20, 170))
                painter.drawRect(QRectF(x, height - h, w + 0.5, h))
                if rng.random() < 0.35:
                    painter.drawRect(QRectF(x + w * 0.3, height - h - 11, w * 0.4, 9))
                    roof = QPainterPath(QPointF(x + w * 0.25, height - h - 11))
                    roof.lineTo(x + w * 0.5, height - h - 17)
                    roof.lineTo(x + w * 0.75, height - h - 11)
                    painter.drawPath(roof)
                painter.setBrush(_alpha("#FFD56B", 90))
                for _ in range(int(w * h / 420)):
                    painter.drawRect(QRectF(x + rng.uniform(3, w - 5), height - rng.uniform(8, h - 4), 2, 3))
                x += w
    elif season == "autumn":
        glow = QLinearGradient(0, 0, 0, height)
        for stop, alpha in ((0.0, 34), (0.6, 56), (1.0, 104)):
            glow.setColorAt(stop, _alpha("#B4531A", alpha))
        painter.fillRect(QRectF(0, 0, width, height), glow)
        if height > 150:
            pen = QPen(QColor(24, 12, 6, 130), 7)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            _branch(painter, QPointF(width + 4, height * 0.62), -152, 74, 7, rng, pen)
    painter.end()
    return pix


def _branch(painter: QPainter, at, angle: float, length: float, thick: float, rng: random.Random, pen):
    if thick < 0.9:
        return
    end = QPointF(at.x() + math.cos(math.radians(angle)) * length, at.y() + math.sin(math.radians(angle)) * length)
    pen.setWidthF(thick)
    painter.setPen(pen)
    painter.drawLine(at, end)
    for turn in (-rng.uniform(14, 34), rng.uniform(12, 38)):
        _branch(painter, end, angle + turn, length * rng.uniform(0.6, 0.8), thick * 0.62, rng, pen)
    painter.setPen(Qt.PenStyle.NoPen)


# --- On the torn edge, over it ---

@lru_cache(maxsize=64)
def trim(season: str, width: int, height: int, dpr: float, seed: int, is_card: bool) -> QPixmap:
    """What hangs from the top edge and lies on the bottom one. Never reaches the words."""
    pix, painter = _start(width, height, dpr)
    rng = random.Random(seed * 31 + 7)
    if season == "winter":
        _snow_cap(painter, width, height, rng, is_card)
        if is_card and width > 200:
            _lights(painter, width, rng)
    elif is_card and width > 200:
        {"spring": _blossom, "summer": _bunting, "autumn": _fallen}[season](painter, width, height, rng)
    painter.end()
    return pix


def _snow_cap(painter, width, height, rng, is_card):
    """Snow lying on the top edge, and a drift in the bottom corners."""
    thick = min(7.0, height / 7) if is_card else 3.4
    left, right, top = 5.0, width - 6.0, (1.0 if is_card else 0.4)
    for color, drop in ((SHADE, 1.3), (SNOW, 0.0)):
        shape = random.Random(width)  # both layers the same
        cap = QPainterPath(QPointF(left, top + thick * 0.7 + drop))
        x = left
        cap.quadTo(QPointF(left + 1, top), QPointF(left + 7, top))
        cap.lineTo(right - 7, top)
        cap.quadTo(QPointF(right - 1, top), QPointF(right, top + thick * 0.7 + drop))
        x = right
        while x > left + 6:
            step = min(shape.uniform(9, 26), x - left)
            deep = thick * shape.uniform(0.45, 1.25)
            cap.quadTo(QPointF(x - step / 2, top + deep * 1.6 + drop), QPointF(x - step, top + thick * shape.uniform(0.4, 0.7) + drop))
            x -= step
        cap.closeSubpath()
        painter.setBrush(QColor(color))
        painter.drawPath(cap)
        if is_card:
            for at, reach, tall in ((7.0, 58, 13), (width - 9.0, -84, 16)):
                drift = QPainterPath(QPointF(at, height - 5))
                drift.lineTo(at, height - 5 - tall + drop)
                drift.cubicTo(
                    QPointF(at + reach * 0.35, height - 5 - tall + drop), QPointF(at + reach * 0.5, height - 7 + drop),
                    QPointF(at + reach, height - 5),
                )
                painter.drawPath(drift)


def _lights(painter, width, rng):
    """A string of bulbs under the snow."""
    wire, x, count = QPainterPath(QPointF(10, 6)), 10.0, 0
    bulbs, span = [], (width - 20) / max(3, round(width / 88))
    while x < width - 12:
        end = min(x + span, width - 10.0)
        wire.quadTo(QPointF((x + end) / 2, 17), QPointF(end, 6))
        for part in (0.2, 0.5, 0.8):
            y = 6 * (1 - part) ** 2 + 2 * 17 * part * (1 - part) + 6 * part ** 2
            bulbs.append(QPointF(x + (end - x) * part, y))
        x = end
    painter.setPen(QPen(QColor("#1E3B2C"), 1.3))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(wire)
    painter.setPen(Qt.PenStyle.NoPen)
    for count, spot in enumerate(bulbs):
        color, spot = BULBS[count % len(BULBS)], spot + QPointF(0, 3)
        halo = QRadialGradient(spot, 8)
        halo.setColorAt(0, _alpha(color, 130))
        halo.setColorAt(1, _alpha(color, 0))
        painter.setBrush(halo)
        painter.drawEllipse(spot, 8, 8)
        painter.setBrush(QColor(color))
        painter.drawEllipse(spot, 2.2, 3.0)
        painter.setBrush(QColor(255, 255, 255, 190))
        painter.drawEllipse(spot + QPointF(-0.6, -1), 0.7, 1.0)


def _flower(painter, spot, size, color, heart="#F2A93B", turn=0.0):
    painter.save()
    painter.translate(spot)
    painter.rotate(turn)
    painter.setBrush(QColor(color))
    for _ in range(5):
        painter.drawEllipse(QPointF(0, -size * 0.62), size * 0.44, size * 0.58)
        painter.rotate(72)
    painter.setBrush(QColor(heart))
    painter.drawEllipse(QPointF(0, 0), size * 0.3, size * 0.3)
    painter.restore()


def _blade(painter, spot, size, color, angle):
    """One leaf, from its stem outwards."""
    painter.save()
    painter.translate(spot)
    painter.rotate(angle)
    leaf = QPainterPath(QPointF(0, 0))
    leaf.quadTo(QPointF(size * 0.5, -size * 0.45), QPointF(size, 0))
    leaf.quadTo(QPointF(size * 0.5, size * 0.45), QPointF(0, 0))
    painter.setBrush(QColor(color))
    painter.drawPath(leaf)
    painter.restore()


def _blossom(painter, width, height, rng):
    """A flowering twig along the top, grass and flowers at the foot."""
    twig, x = QPainterPath(QPointF(4, 8)), 4.0
    painter.setBrush(Qt.BrushStyle.NoBrush)
    points = []
    while x < width - 8:
        x = min(x + rng.uniform(22, 38), width - 6.0)
        y = rng.uniform(4, 9)
        twig.lineTo(x, y)
        points.append(QPointF(x, y))
    painter.setPen(QPen(QColor("#6B4326"), 2))
    painter.drawPath(twig)
    painter.setPen(Qt.PenStyle.NoPen)
    for spot in points:
        _blade(painter, spot, rng.uniform(8, 11), rng.choice(("#7CC142", "#A6DB5C")), rng.uniform(-20, 40))
        _blade(painter, spot, rng.uniform(7, 10), "#5DA832", rng.uniform(150, 200))
        _flower(painter, spot + QPointF(rng.uniform(-4, 4), rng.uniform(-1, 2)), rng.uniform(5, 6.8), rng.choice(PETALS[:2]), turn=rng.uniform(0, 72))
    x = 6.0
    while x < width - 8:
        _blade(painter, QPointF(x, height - 2), rng.uniform(6, 11), rng.choice(("#4E9A2E", "#7CC142", "#9BD653")), -90 + rng.uniform(-24, 24))
        if rng.random() < 0.09:
            _flower(painter, QPointF(x, height - rng.uniform(7, 9)), 4.2, rng.choice(("#FFFFFF", "#FFE04A", "#FF9CC4")))
        x += rng.uniform(3, 6)


def _bunting(painter, width, height, rng):
    """Block party: flags on a line, and warm bulbs between them."""
    span = (width - 16) / max(2, round(width / 120))
    colors, count = ("#FFD24B", "#FF6A4D", "#1FC2B8", "#FFF0D0"), 0
    x = 8.0
    while x < width - 14:
        line = QPainterPath(QPointF(x, 4))
        line.quadTo(QPointF(x + span / 2, 13), QPointF(x + span, 4))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#F3E3C4"), 1.1))
        painter.drawPath(line)
        painter.setPen(Qt.PenStyle.NoPen)
        flags = 6
        for i in range(flags):
            a, b = (i + 0.12) / flags, (i + 0.88) / flags
            points = [QPointF(x + span * t, 4 + 18 * t * (1 - t)) for t in (a, b)]
            flag = QPainterPath(points[0])
            flag.lineTo(points[1])
            flag.lineTo((points[0].x() + points[1].x()) / 2, max(p.y() for p in points) + 9.5)
            painter.setBrush(QColor(colors[count % len(colors)]))
            painter.drawPath(flag)
            count += 1
        x += span


def _maple(painter, spot, size, color, turn):
    painter.save()
    painter.translate(spot)
    painter.rotate(turn)
    leaf = QPainterPath()
    outline = ((0, -1), (.18, -.55), (.42, -.68), (.38, -.3), (.95, -.38), (.72, -.05), (.85, .12), (.35, .34), (.38, .5), (.05, .42), (.04, .95))
    points = [*outline, *((-x, y) for x, y in reversed(outline[1:]))]
    leaf.moveTo(QPointF(points[0][0] * size, points[0][1] * size))
    for x, y in points[1:]:
        leaf.lineTo(x * size, y * size)
    leaf.closeSubpath()
    painter.setBrush(QColor(color))
    painter.drawPath(leaf)
    painter.restore()


def _fallen(painter, width, height, rng):
    """Leaves along the top, a heap of them below, and a pumpkin with his eyes."""
    x = 8.0
    while x < width - 8:
        _maple(painter, QPointF(x, rng.uniform(4, 8)), rng.uniform(5, 8), rng.choice(LEAVES), rng.uniform(0, 360))
        x += rng.uniform(8, 24)
    x = 7.0
    while x < width - 7:
        edge = min(x, width - x) / (width / 2)
        _maple(painter, QPointF(x, height - rng.uniform(4, 6 + 9 * (1 - edge) ** 2)), rng.uniform(5, 8.5), rng.choice(LEAVES), rng.uniform(0, 360))
        x += rng.uniform(4, 9)
    spot = QPointF(width - 27, height - 11)
    for shift, half, color in ((-6, 5.5, "#D9651A"), (6, 5.5, "#D9651A"), (0, 6.5, "#F07F22")):
        painter.setBrush(QColor(color))
        painter.drawEllipse(spot + QPointF(shift, 0), half, 7.5)
    painter.setBrush(QColor("#4E6B22"))
    painter.drawRect(QRectF(spot.x() - 1, spot.y() - 11, 2.6, 4.5))
    painter.setBrush(QColor("#FFF3A8"))
    for shift in (-4, 4):
        painter.drawEllipse(spot + QPointF(shift, -1), 2.1, 1.8)


# --- What falls. Only while nothing is at stake: never in a match. ---

def weather(painter: QPainter, season: str, width: int, height: int, tick: int, seed: int):
    rng = random.Random(seed * 53)
    painter.save()
    painter.setClipRect(QRectF(9, 7, width - 18, height - 18))
    painter.setPen(Qt.PenStyle.NoPen)
    for i in range(max(6, width * height // (3400 if season == "winter" else 9000))):
        x0, y0, pace, sway, size = rng.uniform(0, width), rng.uniform(0, height), rng.uniform(1.2, 3.4), rng.uniform(0, 6.3), rng.random()
        up = season == "summer"
        y = (y0 + (-0.5 if up else 1) * pace * tick) % (height + 16) - 8
        x = (x0 + math.sin(tick * 0.11 + sway) * (9 if season != "winter" else 5) + tick * (0.5 if season != "summer" else 0)) % width
        spot = QPointF(x, y)
        if season == "winter":
            painter.setBrush(_alpha(SNOW, int(70 + 110 * size)))
            r = 0.9 + 1.5 * size
            painter.drawEllipse(spot, r, r)
        elif season == "spring":
            painter.save()
            painter.translate(spot)
            painter.rotate((tick * 9 + i * 47) % 360)
            painter.setBrush(_alpha(PETALS[i % 3], 170))
            painter.drawEllipse(QPointF(0, 0), 3.4, 1.9)
            painter.restore()
        elif season == "summer":  # fireflies
            light = 0.5 + 0.5 * math.sin(tick * 0.35 + sway * 3)
            painter.setBrush(_alpha("#FFE86B", int(60 * light)))
            painter.drawEllipse(spot, 5, 5)
            painter.setBrush(_alpha("#FFF7B8", int(220 * light)))
            painter.drawEllipse(spot, 1.4, 1.4)
        elif season == "autumn":
            color = _alpha(LEAVES[i % 4], 185)
            _maple(painter, spot, 4 + 3 * size, color, (tick * 7 + i * 61) % 360)
    painter.restore()


# --- On the corner of his poster ---

def hat(painter: QPainter, season: str, size: float):
    """Something small on the top corner of his picture, clear of his eyes."""
    unit = size / 64
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    if season == "winter":
        painter.translate(15 * unit, 13 * unit)
        painter.rotate(-20)
        cone = QPainterPath(QPointF(-13 * unit, 3 * unit))
        cone.quadTo(QPointF(-5 * unit, -15 * unit), QPointF(8 * unit, -11 * unit))
        cone.quadTo(QPointF(19 * unit, -8 * unit), QPointF(20 * unit, 1 * unit))
        cone.quadTo(QPointF(13 * unit, -4 * unit), QPointF(12 * unit, 3 * unit))
        painter.setBrush(QColor("#D4242F"))
        painter.drawPath(cone)
        painter.setBrush(QColor(SNOW))
        painter.drawRoundedRect(QRectF(-15 * unit, 1 * unit, 29 * unit, 6.5 * unit), 3.2 * unit, 3.2 * unit)
        painter.drawEllipse(QPointF(20 * unit, 3 * unit), 3.8 * unit, 3.8 * unit)
    elif season == "spring":
        for x, y, s, color in ((9, 13, 8, PETALS[0]), (20, 7, 6.5, "#FFFFFF"), (7, 25, 5, "#FFE04A")):
            _blade(painter, QPointF(x * unit, y * unit), 12 * unit, "#7CC142", 30 + x * 9)
            _flower(painter, QPointF(x * unit, y * unit), s * unit, color, "#F2A93B", x * 5)
    elif season == "summer":
        painter.translate(53 * unit, 11 * unit)
        painter.setBrush(QColor("#FFC93C"))
        for _ in range(8):
            ray = QPainterPath(QPointF(-2.6 * unit, -7 * unit))
            ray.lineTo(0, -11.5 * unit)
            ray.lineTo(2.6 * unit, -7 * unit)
            painter.drawPath(ray)
            painter.rotate(45)
        painter.setBrush(QColor("#FFE28A"))
        painter.drawEllipse(QPointF(0, 0), 6 * unit, 6 * unit)
    elif season == "autumn":
        for x, y, s, color, turn in ((11, 13, 10, LEAVES[0], -30), (24, 8, 7, LEAVES[2], 25), (8, 27, 6, LEAVES[1], -70)):
            _maple(painter, QPointF(x * unit, y * unit), s * unit, color, turn)
    painter.restore()
