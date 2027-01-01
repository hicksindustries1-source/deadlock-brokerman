"""
The looks he sells: a paper for each of the 44 heroes, hats for him, and what stands on the ledge of his shop.
Everything is drawn here in code. broker_style.py asks look() and calls the draw functions; overlay.py says what is worn.

The first colour of each paper is the hero's own, from the game ("style" in /v1/assets/heroes, 2027-01-01). The second one
and the print are ours.
"""
import importlib
import math
import random
import sys
from functools import lru_cache

_QT = next(name for name in ("PyQt6", "PySide6", "PyQt5") if f"{name}.QtWidgets" in sys.modules)
_core, _gui = importlib.import_module(f"{_QT}.QtCore"), importlib.import_module(f"{_QT}.QtGui")
_widgets = importlib.import_module(f"{_QT}.QtWidgets")
Qt, QPointF, QRectF = _core.Qt, _core.QPointF, _core.QRectF
QColor, QLinearGradient, QPainter, QPainterPath = _gui.QColor, _gui.QLinearGradient, _gui.QPainter, _gui.QPainterPath
QPainterPathStroker, QPixmap, QRadialGradient, QTransform = _gui.QPainterPathStroker, _gui.QPixmap, _gui.QRadialGradient, _gui.QTransform
QWidget = _widgets.QWidget

GOLD, GOLD_DEEP = "#E9C44D", "#8A5A12"
DARK = "#15170F"

# hero: (the hero's own colour, the second sheet, what is printed on it)
PAPERS = {
    "Abrams": ("#2092AE", "#7A4A22", "book"), "Apollo": ("#FF3333", "#F0C24A", "sword"), "Baba": ("#895672", "#5F8F3A", "cauldron"),
    "Bebop": ("#9F4734", "#D9A13B", "hook"), "Billy": ("#D4AD0E", "#B3253A", "horns"), "Calico": ("#572798", "#C9C2E8", "cat"),
    "Celeste": ("#BBA9E1", "#3A4FA8", "star"), "Deadman Danny": ("#CE8D2A", "#7C2414", "dynamite"), "Drifter": ("#9D2C2B", "#2B2A33", "drop"),
    "Dynamo": ("#D0B945", "#2F5FA0", "orbit"), "Graves": ("#D9F334", "#3C2A5C", "skull"), "Grey Talon": ("#5EB083", "#7B5230", "arrow"),
    "Haze": ("#AC6133", "#4A4360", "smoke"), "Holliday": ("#A35A1B", "#D8C39A", "badge"), "Infernus": ("#C93C26", "#F2A324", "flame"),
    "Ivy": ("#9D8CA9", "#4F8A3A", "leaf"), "Kelvin": ("#74ABBC", "#E6F4FA", "flake"), "Lady Geist": ("#218440", "#7E1F3A", "goblet"),
    "Lash": ("#4174BB", "#C23B2E", "whip"), "McGinnis": ("#23549D", "#D98A2B", "gear"), "Mina": ("#A9171E", "#24162B", "bat"),
    "Mirage": ("#6A2E68", "#D2A24C", "dune"), "Mo & Krill": ("#C58428", "#4B3B66", "tunnel"), "Nurse Harrow": ("#55C9BA", "#C8323C", "cross"),
    "Paige": ("#258F63", "#E3D3A8", "page"), "Paradox": ("#983952", "#3DA6A0", "hourglass"), "Pocket": ("#858617", "#545F95", "frog"),
    "Rat King": ("#733033", "#C9A23A", "crown"), "Rem": ("#5383D1", "#E6DFF5", "moon"), "Seven": ("#CC861E", "#3A56B8", "bolt"),
    "Shiv": ("#E52A68", "#3A3A44", "knife"), "Silver": ("#BFBC9F", "#6B2431", "claws"), "Sinclair": ("#6B6B6B", "#B32A48", "wand"),
    "Solomon": ("#AA9E7E", "#4A3B78", "chess"), "The Doorman": ("#B77528", "#2E5E74", "key"), "Venator": ("#BD3599", "#D9CFA6", "stake"),
    "Victor": ("#658B6F", "#8A7FC0", "stitch"), "Vindicta": ("#A2C7E5", "#3A3550", "feather"), "Violet": ("#653CBC", "#F0924C", "brush"),
    "Viscous": ("#319826", "#A6E05A", "bubble"), "Vyper": ("#A7AD00", "#6B3B8C", "fang"), "Warden": ("#4D68A3", "#B8A878", "shackle"),
    "Wraith": ("#944D78", "#D9D2E6", "card"), "Yamato": ("#625789", "#B8324A", "blossom"),
}

CURSE = "The Curse"  # hangs while a cursed deal runs. The same name as in broker_goods.py
PAPERS_AND_CURSE = {**PAPERS, CURSE: ("#5BE36A", "#7B2FD0", "eye")}


# --- The prints: each fits a square from -1 to 1 ---
# Qt rounds curves off when it joins or outlines small shapes, so all of them are built FINE times as large.

FINE = 64


def _points(numbers) -> list:
    return [QPointF(numbers[i] * FINE, numbers[i + 1] * FINE) for i in range(0, len(numbers), 2)]


def _line(points, closed=True) -> QPainterPath:
    return _curve(*points, closed=closed)


def _curve(start, *parts, closed=False) -> QPainterPath:
    """parts: (cx, cy, x, y) for a bend, (x, y) for a straight line."""
    path = QPainterPath(*_points(start))
    for part in parts:
        path.lineTo(*_points(part)) if len(part) == 2 else path.quadTo(*_points(part))
    if closed:
        path.closeSubpath()
    return path


def _oval(x, y, rx, ry=None) -> QPainterPath:
    path = QPainterPath()
    path.addEllipse(*_points((x, y)), rx * FINE, (rx if ry is None else ry) * FINE)
    return path


def _box(x, y, w, h, r=0.0) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(QRectF(x * FINE, y * FINE, w * FINE, h * FINE), r * FINE, r * FINE)
    return path


def _pen(path: QPainterPath, width: float) -> QPainterPath:
    stroke = QPainterPathStroker()
    stroke.setWidth(width * FINE)
    stroke.setCapStyle(Qt.PenCapStyle.RoundCap)
    stroke.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return stroke.createStroke(path)


def _at(path: QPainterPath, x: float, y: float, size: float = 1.0, turn: float = 0.0) -> QPainterPath:
    return QTransform().translate(x * FINE, y * FINE).rotate(turn).scale(size, size).map(path)


def _turn(path: QPainterPath, angle: float, x=0.0, y=0.0) -> QPainterPath:
    return _at(path, x, y, 1.0, angle)


def _all(*paths) -> QPainterPath:
    whole = QPainterPath()
    for path in paths:
        whole = whole.united(path)
    return whole


def _put(painter: QPainter, path: QPainterPath):
    painter.save()
    painter.scale(1 / FINE, 1 / FINE)
    painter.drawPath(path)
    painter.restore()


def _book():
    return _box(-.75, -.95, 1.5, 1.9, .12).subtracted(_all(_box(-.5, -.95, .07, 1.9), _pen(_oval(.12, -.1, .38), .09), _line([(.12, -.38), (.37, .06), (-.13, .06)])))


def _sword():
    return _all(_line([(-.11, -.72), (0, -1), (.11, -.72), (.11, .45), (-.11, .45)]), _box(-.5, .42, 1, .13, .05), _box(-.07, .5, .14, .36), _oval(0, .9, .13))


def _cauldron():
    pot = _curve((-.8, -.2), (-1, .9, 0, .9), (1, .9, .8, -.2), (-.8, -.2))
    return _all(pot, _box(-.95, -.35, 1.9, .2, .1), _oval(-.3, -.62, .15), _oval(.15, -.8, .1), _oval(.42, -.55, .12)).subtracted(_all(_oval(-.25, .2, .12), _oval(.25, .2, .12)))


def _hook():
    return _all(_pen(_curve((0, -.9), (0, .1), (0, .8, -.45, .65), (-.85, .45, -.6, 0)), .22), _line([(-.85, .12), (-.5, -.3), (-.32, .2)]), _pen(_oval(0, -.82, .16), .1))


def _horns():
    half = _curve((.12, .55), (.95, .5, .8, -.9), (.55, -.15, .12, 0))
    return _all(half, QTransform().scale(-1, 1).map(half), _curve((-.3, .1), (.3, .1), (.25, .8, 0, .95), (-.25, .8, -.3, .1)))


def _cat():
    head = _all(_oval(0, .15, .72, .62), _line([(-.7, .1), (-.66, -.85), (-.15, -.38)]), _line([(.7, .1), (.66, -.85), (.15, -.38)]))
    eye = _curve((-.45, .1), (-.28, -.12, -.1, .16), (-.28, .25, -.45, .1))
    return head.subtracted(_all(eye, QTransform().scale(-1, 1).map(eye), _line([(-.07, .38), (.07, .38), (0, .47)])))


def _star(points=5, inner=.42):
    turn = [(math.sin(i * math.pi / points) * r, -math.cos(i * math.pi / points) * r) for i in range(points * 2) for r in (1 if i % 2 == 0 else inner,)]
    return _line(turn)


def _sparkle():
    return _all(*(_at(_star(4, .24), x, y, s) for x, y, s in ((-.15, .1, .85), (.68, -.66, .32), (.62, .68, .22))))


def _dynamite():
    sticks = _all(*(_box(x, -.35, .42, 1.25, .08) for x in (-.68, -.21, .26)))
    return _all(sticks.subtracted(_box(-.8, .12, 1.6, .1)), _pen(_curve((0, -.35), (.05, -.8, .45, -.7)), .09), _at(_star(6, .4), .58, -.72, .28))


def _drop():
    drop = _curve((0, -.95), (.75, .05, .6, .4), (.45, .95, 0, .95), (-.45, .95, -.6, .4), (-.75, .05, 0, -.95))
    return drop.subtracted(_pen(_curve((-.32, .38), (-.28, .66, -.02, .7)), .1))


def _orbit():
    return _all(_oval(0, 0, .3), *(_turn(_pen(_oval(0, 0, .95, .34), .08), a) for a in (20, 80, 140)))


def _eye():
    lids = _curve((-1, 0), (-.45, -.75, .45, -.75), (1, 0), (.45, .75, -.45, .75), (-1, 0))
    return _all(lids.subtracted(_oval(0, 0, .42)), _oval(0, 0, .13, .36), *(_turn(_box(-.05, -1, .1, .28), a) for a in (-32, 0, 32)))


def _skull():
    return _all(_oval(0, -.2, .72, .68), _box(-.4, .3, .8, .55, .1)).subtracted(
        _all(_oval(-.3, -.12, .2), _oval(.3, -.12, .2), _line([(0, .1), (.1, .32), (-.1, .32)]), *(_box(x, .55, .07, .32) for x in (-.22, -.03, .16))))


def _arrow():
    return _turn(_all(_box(-.05, -.7, .1, 1.5), _line([(0, -1), (.24, -.55), (-.24, -.55)]), *(_line([(s * .05, .35 + k), (s * .32, .55 + k), (s * .32, .78 + k), (s * .05, .58 + k)]) for s in (-1, 1) for k in (0, .2))), 35)


def _smoke():
    return _all(*(_pen(_curve((x, .9), (x - .4, .5, x, .15), (x + .4, -.2, x, -.5), (x - .25, -.75, x + .05, -.95)), w) for x, w in ((-.5, .14), (.02, .2), (.54, .14))))


def _badge():
    star = _all(_star(5, .5), *(_oval(math.sin(a) * .98, -math.cos(a) * .98, .12) for a in (i * 2 * math.pi / 5 for i in range(5))))
    return star.subtracted(_pen(_oval(0, 0, .3), .07))


def _flame():
    outer = _curve((0, -1), (.15, -.45, .5, -.2), (.95, .35, .45, .8), (0, 1.1, -.45, .8), (-.95, .3, -.38, -.18), (-.3, .1, -.16, .1), (-.35, -.5, 0, -1))
    return outer.subtracted(_curve((.02, .15), (.4, .5, .2, .78), (0, .9, -.2, .78), (-.38, .5, .02, .15)))


def _leaf():
    leaf = _curve((0, -1), (.9, -.35, .05, .6), (-.05, .6), (-.9, -.35, 0, -1))
    return _turn(_all(leaf.subtracted(_all(_pen(_line([(0, -.7), (0, .5)], False), .07), *(_pen(_line([(0, y), (s * .3, y - .2)], False), .05) for y in (-.2, .05, .3) for s in (-1, 1)))), _box(-.05, .5, .1, .45)), 30)


def _flake():
    arm = _all(_box(-.06, -.95, .12, .95), *(_pen(_line([(0, y), (s * .24, y - .2)], False), .09) for y in (-.45, -.68) for s in (-1, 1)))
    return _all(*(_turn(arm, 60 * i) for i in range(6)))


def _goblet():
    return _all(_curve((-.6, -.9), (.6, -.9), (.6, .1, 0, .12), (-.6, .1, -.6, -.9)).subtracted(_curve((-.42, -.6), (.42, -.45), (.35, -.08, 0, -.05), (-.35, -.08, -.42, -.6))), _box(-.07, .1, .14, .65), _box(-.42, .72, .84, .16, .08))


def _whip():
    return _all(_pen(_curve((-.8, .8), (-.2, .9, .1, .4), (.5, -.3, 0, -.5), (-.5, -.55, -.35, -.1), (-.1, .3, .45, -.1), (.85, -.5, .8, -.95)), .13), _turn(_box(-.1, -.28, .2, .56, .08), 62, -.76, .8))


def _gear():
    teeth = _all(*(_turn(_box(-.17, -1, .34, .5, .05), 45 * i) for i in range(8)))
    return _all(_oval(0, 0, .72), teeth).subtracted(_oval(0, 0, .3))


def _bat():
    wing = _curve((0, -.15), (.3, -.5, .5, -.45), (.75, -.6, 1, -.35), (.9, 0, .98, .3), (.8, .05, .62, .32), (.45, .1, .3, .42), (.15, .2, 0, .5))
    return _all(wing, QTransform().scale(-1, 1).map(wing), _line([(-.16, -.1), (-.14, -.48), (0, -.28), (.14, -.48), (.16, -.1)]))


def _dune():
    return _all(_oval(.35, -.5, .28), _curve((-1, .35), (-.4, -.35, .1, .15), (.5, .5, 1, .1), (1, .3), (.5, .7, .1, .35), (-.4, -.1, -1, .55)), _curve((-1, .75), (-.3, .3, .3, .7), (.7, .9, 1, .65), (1, .85), (.7, 1.1, .2, .88), (-.3, .55, -1, .95)))


def _tunnel():
    claw = _curve((-.1, .1), (-.18, -.6, .08, -.95), (.2, -.5, .12, .1))
    return _all(*(_turn(claw, a, x, .1) for a, x in ((-28, -.45), (-9, -.16), (9, .16), (28, .45))), _curve((-.75, .05), (0, -.25, .75, .05), (.6, .9, 0, .9), (-.6, .9, -.75, .05)))


def _cross():
    return _all(_box(-.28, -.9, .56, 1.8, .08), _box(-.9, -.28, 1.8, .56, .08))


def _page():
    leaf = _curve((.04, -.6), (.5, -.9, .98, -.62), (.98, .66), (.5, .4, .04, .72))
    lines = _all(*(_pen(_line([(.22, y), (.8, y - .03)], False), .07) for y in (-.35, -.08, .19)))
    half = leaf.subtracted(lines)
    return _all(half, QTransform().scale(-1, 1).map(half))


def _hourglass():
    return _all(_box(-.68, -.98, 1.36, .2, .06), _box(-.68, .78, 1.36, .2, .06), _curve((-.5, -.78), (.5, -.78), (.5, -.25, .07, 0), (.5, .25, .5, .78), (-.5, .78), (-.5, .25, -.07, 0), (-.5, -.25, -.5, -.78)).subtracted(_all(_line([(-.34, -.7), (.34, -.7), (.24, -.45), (-.24, -.45)]), _line([(-.05, .12), (.05, .12), (.3, .5), (-.3, .5)]))))


def _frog():
    return _all(_oval(0, .25, .85, .58), _oval(-.45, -.35, .3), _oval(.45, -.35, .3)).subtracted(_all(_oval(-.45, -.35, .13), _oval(.45, -.35, .13), _pen(_curve((-.5, .3), (0, .65, .5, .3)), .08)))


def _crown():
    return _all(_line([(-.85, .5), (-.95, -.5), (-.42, 0), (0, -.85), (.42, 0), (.95, -.5), (.85, .5)]), _box(-.85, .58, 1.7, .22, .05), _oval(-.95, -.6, .11), _oval(0, -.92, .11), _oval(.95, -.6, .11))


def _moon():
    return _all(_oval(-.1, 0, .85).subtracted(_oval(.28, -.2, .74)), _line([(.25, -.6), (.7, -.6), (.7, -.48), (.44, -.18), (.72, -.18), (.72, -.05), (.22, -.05), (.22, -.17), (.48, -.47), (.25, -.47)]))


def _bolt():
    return _line([(.2, -1), (-.55, .15), (-.08, .15), (-.25, 1), (.55, -.25), (.08, -.25)])


def _knife():
    return _turn(_all(_curve((-.14, .2), (-.14, -.5), (-.1, -.85, .16, -1), (.16, .2)), _box(-.26, .18, .54, .12, .04), _box(-.1, .28, .22, .68, .08)), 40)


def _claws():
    slash = _curve((-.05, -.95), (.2, 0, -.05, .95), (-.14, 0, -.05, -.95))
    return _all(*(_turn(slash, 16, x, y) for x, y in ((-.6, .05), (-.2, -.05), (.2, .05), (.6, -.02))))


def _wand():
    return _all(_turn(_box(-.09, -.65, .18, 1.5, .06), 40), *(_at(_star(4, .24), x, y, s) for x, y, s in ((.58, -.62, .38), (.1, -.8, .2), (.85, -.05, .2))))


def _chess():
    return _all(_box(-.62, .72, 1.24, .22, .05), _line([(-.42, .72), (-.24, -.2), (.24, -.2), (.42, .72)]), _box(-.42, -.32, .84, .16, .06), _line([(-.3, -.3), (-.44, -.72), (.44, -.72), (.3, -.3)]), _box(-.05, -1, .1, .32), _box(-.16, -.92, .32, .1))


def _key():
    return _all(_oval(0, -.55, .42).subtracted(_oval(0, -.55, .2)), _box(-.09, -.2, .18, 1.15), _box(.05, .45, .34, .15), _box(.05, .75, .26, .15))


def _stake():
    return _all(_line([(-.13, -.9), (.13, -.9), (.13, .55), (0, 1), (-.13, .55)]), _box(-.52, -.5, 1.04, .24, .04))


def _stitch():
    wound = _pen(_curve((-.9, .3), (-.2, -.45, .9, -.25)), .1)
    return _all(wound, *(_pen(_line([(x - .1, y - .28), (x + .06, y + .3)], False), .1) for x, y in ((-.62, .05), (-.25, -.14), (.15, -.25), (.58, -.28))))


def _feather():
    vane = _curve((0, -1), (.55, -.3, .08, .6), (-.08, .6), (-.55, -.3, 0, -1))
    return _turn(_all(vane.subtracted(_all(_pen(_line([(0, -.75), (0, .6)], False), .05), _line([(.45, -.05), (.1, .08), (.42, .12)]), _line([(-.45, -.35), (-.1, -.2), (-.45, -.18)]))), _box(-.035, .5, .07, .48)), 32)


def _brush():
    return _all(_turn(_all(_box(-.08, .05, .16, .95, .06), _box(-.15, -.2, .3, .28, .04), _curve((-.17, -.2), (-.3, -.6, .05, -.95), (.28, -.55, .17, -.2))), 38), _oval(-.62, -.5, .22), _oval(-.28, -.82, .1), _oval(-.85, -.12, .09))


def _bubble():
    def ring(x, y, r):
        return _all(_pen(_oval(x, y, r), .1), _oval(x - r * .35, y - r * .35, r * .18))
    return _all(ring(-.2, .25, .6), ring(.58, -.42, .32), ring(-.5, -.72, .18))


def _fang():
    tooth = _curve((-.3, -.5), (.3, -.5), (.25, .35, 0, .95), (-.25, .35, -.3, -.5))
    return _all(_turn(tooth, 6, -.45, 0), _turn(tooth, -6, .45, 0), _curve((-.95, -.45), (0, -1.1, .95, -.45), (0, -.72, -.95, -.45)))


def _shackle():
    return _all(*(_pen(_turn(_box(-.24, -.38, .48, .76, .24), 45, x, y), .15) for x, y in ((-.55, .55), (0, 0), (.55, -.55))))


def _card():
    def one(angle, x):
        heart = _curve((0, .28), (-.42, -.08, -.2, -.24), (-.06, -.3, 0, -.12), (.06, -.3, .2, -.24), (.42, -.08, 0, .28))
        return _turn(_box(-.42, -.68, .84, 1.36, .1).subtracted(heart), angle, x, 0)
    return _all(one(-14, -.38), one(12, .38).subtracted(_turn(_box(-.5, -.76, 1, 1.52, .1), -14, -.38, 0)))


def _blossom():
    petal = _curve((0, -.12), (-.42, -.6, -.16, -.95), (0, -.82), (.16, -.95), (.42, -.6, 0, -.12))
    return _all(*(_turn(petal, 72 * i) for i in range(5)), _oval(0, 0, .14))


_PRINTS = {
    "book": _book, "sword": _sword, "cauldron": _cauldron, "hook": _hook, "horns": _horns, "cat": _cat, "star": _sparkle, "dynamite": _dynamite,
    "drop": _drop, "orbit": _orbit, "skull": _skull, "eye": _eye, "arrow": _arrow, "smoke": _smoke, "badge": _badge, "flame": _flame, "leaf": _leaf,
    "flake": _flake, "goblet": _goblet, "whip": _whip, "gear": _gear, "bat": _bat, "dune": _dune, "tunnel": _tunnel, "cross": _cross,
    "page": _page, "hourglass": _hourglass, "frog": _frog, "crown": _crown, "moon": _moon, "bolt": _bolt, "knife": _knife, "claws": _claws,
    "wand": _wand, "chess": _chess, "key": _key, "stake": _stake, "stitch": _stitch, "feather": _feather, "brush": _brush, "bubble": _bubble,
    "fang": _fang, "shackle": _shackle, "card": _card, "blossom": _blossom,
}


@lru_cache(maxsize=64)
def print_of(name: str) -> QPainterPath:
    return _PRINTS[name]()


# --- What hangs now ---

class Dress:
    """overlay.py sets it. paper: whose. tried: one you are only looking at. hat: on his poster."""

    def __init__(self):
        self.paper, self.signed, self.tried, self.hat = "", False, "", ""

    @property
    def hero(self) -> str:
        return self.tried if self.tried in PAPERS_AND_CURSE else self.paper if self.paper in PAPERS_AND_CURSE else ""


DRESS = Dress()


def _bright(color: str, at_least: int = 105) -> str:
    """Dark hero colours are lifted until the torn edge shows against the game."""
    c = QColor(color)
    h, s, light, _ = c.getHsl()
    return QColor.fromHsl(max(h, 0), s, max(light, at_least)).name()


@lru_cache(maxsize=96)
def _sheets(hero: str, signed: bool) -> tuple[str, str, str]:
    own, second, _ = PAPERS_AND_CURSE[hero]
    return _bright(own), GOLD if signed else _bright(second, 70), "#FFF3C4" if signed else QColor(_bright(second, 190)).name()


def look() -> tuple[str, str, str] | None:
    """(the bright torn sheet, the one behind it, the specks in them), None for the shop's own."""
    hero = DRESS.hero
    return _sheets(hero, DRESS.signed and not DRESS.tried) if hero else None


def _start(width: float, height: float, dpr: float):
    pix = QPixmap(max(1, int(width * dpr)), max(1, int(height * dpr)))
    pix.setDevicePixelRatio(dpr)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    return pix, painter


def _ink(color: str, alpha: int) -> QColor:
    c = QColor(color)
    c.setAlpha(alpha)
    return c


def _soft(color: str, alpha: int) -> QColor:
    """Ink behind words: the brighter the colour, the thinner, so the palest letters stay readable on every paper."""
    c = QColor(color)
    shine = 0.21 * c.redF() ** 2.2 + 0.72 * c.greenF() ** 2.2 + 0.07 * c.blueF() ** 2.2
    return _ink(color, round(alpha * min(1.0, max(0.45, 1.1 - shine))))


def _stamp(painter: QPainter, name: str, x: float, y: float, size: float, turn: float, color: QColor):
    painter.save()
    painter.translate(x, y)
    painter.rotate(turn)
    painter.scale(size, size)
    painter.setBrush(color)
    _put(painter, print_of(name))
    painter.restore()


def backdrop(width: int, height: int, dpr: float) -> QPixmap:
    return _backdrop(DRESS.hero, DRESS.signed and not DRESS.tried, width, height, dpr)


@lru_cache(maxsize=16)
def _backdrop(hero: str, signed: bool, width: int, height: int, dpr: float) -> QPixmap:
    """The print on the paper, behind the words. Kept dark enough for cream and lime letters."""
    pix, painter = _start(width, height, dpr)
    own, second, name = PAPERS_AND_CURSE[hero]
    own, second = _bright(own, 120), _bright(second, 110)
    wash = QLinearGradient(0, 0, width * 0.4, height)
    for stop, color, alpha in ((0.0, own, 52), (0.55, own, 20), (1.0, second, 48)):
        wash.setColorAt(stop, _soft(color, alpha))
    painter.fillRect(QRectF(0, 0, width, height), wash)
    step, row, y = 46.0, 0, 26.0
    rng = random.Random(hero)
    while y < height + 20:
        x = 20.0 + (step / 2 if row % 2 else 0)
        while x < width + 20:
            _stamp(painter, name, x, y, 9.5, rng.uniform(-16, 16), _soft(own if row % 2 else second, 26))
            x += step
        y, row = y + step * 0.8, row + 1
    if height > 110:  # and once large, in the corner the words reach last
        size = min(74.0, height * 0.32)
        _stamp(painter, name, width - size * 0.82, height - size * 0.86, size, -10, _soft(GOLD if signed else own, 46))
    painter.end()
    return pix


@lru_cache(maxsize=32)
def _gilding(width: int, height: int, dpr: float) -> QPixmap:
    pix, painter = _start(width, height, dpr)
    pen = _gui.QPen(_ink(GOLD, 190), 1.3)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    inside = QRectF(13, 9.5, width - 27, height - 24)
    painter.drawRoundedRect(inside, 5, 5)
    painter.setPen(Qt.PenStyle.NoPen)
    for x in (inside.left(), inside.right()):
        for y in (inside.top(), inside.bottom()):
            _stamp(painter, "star", x, y, 5.5, 0, QColor(GOLD))
    painter.end()
    return pix


def gilding(painter: QPainter, width: int, height: int, dpr: float):
    """The thin gold line of a signed paper."""
    if DRESS.signed and not DRESS.tried and DRESS.hero and height > 60:
        painter.drawPixmap(0, 0, _gilding(width, height, dpr))


def draw_print(painter: QPainter, spot: QRectF, hero: str):
    """The paper as a small swatch, for the shelf."""
    under, deep, _ = _sheets(hero, False)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(deep))
    painter.drawRoundedRect(spot.translated(-1.5, 1.5), 3, 3)
    painter.setBrush(QColor(under))
    painter.drawRoundedRect(spot.translated(1, -0.5), 3, 3)
    painter.setBrush(QColor(DARK))
    painter.drawRoundedRect(spot.adjusted(2, 2, -2, -2), 2, 2)
    _stamp(painter, PAPERS_AND_CURSE[hero][2], spot.center().x(), spot.center().y(), spot.width() * 0.31, 0, QColor(_bright(PAPERS_AND_CURSE[hero][0], 140)))


# --- Hats, on the top corner of his poster, clear of his eyes ---

def hat(painter: QPainter, size: float) -> bool:
    """True when he wears one you bought. Then the season's own stays off."""
    if not DRESS.hat:
        return False
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.scale(size / 64, size / 64)
    draw_hat(painter, DRESS.hat)
    painter.restore()
    return True


def draw_hat(painter: QPainter, name: str):
    """On a picture 64 wide. Nothing reaches lower than 21, where his lids begin."""
    if name == "fedora":
        painter.translate(32, 13)
        painter.rotate(-7)
        painter.setBrush(QColor("#6B5A48"))
        _put(painter, _curve((-15, 2), (-15, -13, -6, -12), (0, -8, 6, -12), (15, -13, 15, 2)))
        painter.setBrush(QColor("#B8862F"))
        _put(painter, _curve((-15, 2.5), (-15, -1.5), (0, 0, 15, -1.5), (15, 2.5)))
        painter.setBrush(QColor("#80705C"))
        _put(painter, _curve((-27, 1), (0, 9, 27, 1), (20, 8, 0, 7.5), (-20, 8, -27, 1)))
    elif name == "top_hat":
        painter.translate(33, 14)
        painter.rotate(6)
        painter.setBrush(QColor("#4A4759"))
        _put(painter, _curve((-12, 2), (-14, -14), (0, -16, 14, -14), (12, 2)))
        painter.setBrush(QColor("#8638C9"))
        _put(painter, _line([(-12.3, 1), (-12.8, -4), (12.8, -4), (12.3, 1)]))
        painter.setBrush(QColor("#5E5A70"))
        _put(painter, _curve((-21, 1), (0, 5, 21, 1), (14, 7, 0, 6.5), (-14, 7, -21, 1)))
    elif name == "horns":
        for side in (-1, 1):
            painter.save()
            painter.translate(32, 0)
            painter.scale(side, 1)
            shape = QLinearGradient(10, 20, 24, 0)
            shape.setColorAt(0, QColor("#5A1F16"))
            shape.setColorAt(1, QColor("#F0DDB4"))
            painter.setBrush(shape)
            _put(painter, _curve((9, 19), (27, 17, 24, 1), (20, 9, 8, 10)))
            painter.restore()
    elif name == "crown":
        painter.translate(32, 11)
        painter.rotate(-5)
        gold = QLinearGradient(0, -9, 0, 9)
        gold.setColorAt(0, QColor("#FFE58A"))
        gold.setColorAt(1, QColor("#C8912A"))
        painter.setBrush(gold)
        _put(painter, _line([(-18, 8), (-20, -6), (-10, 1), (0, -10), (10, 1), (20, -6), (18, 8)]))
        for x, color in ((-10, "#3FB36B"), (0, "#D1344B"), (10, "#3F7FD1")):
            painter.setBrush(QColor(color))
            painter.drawEllipse(QPointF(x, 4.5), 2.1, 2.1)


# --- What stands on the ledge. Each in a box 40 wide and 40 high, standing on its bottom edge. ---

def draw_piece(painter: QPainter, name: str, tick: int = 0):
    painter.setPen(Qt.PenStyle.NoPen)
    brush = lambda color: painter.setBrush(QColor(color))
    if name == "lockbox":
        brush("#4F6D4A")
        painter.drawRoundedRect(QRectF(5, 20, 30, 20), 2, 2)
        brush("#6F9468")
        painter.drawRoundedRect(QRectF(5, 17, 30, 8), 3, 3)
        brush("#E9C44D")
        painter.drawRect(QRectF(17, 23, 6, 7))
        _put(painter, _pen(_curve((15, 17), (20, 9, 25, 17)), 2))
    elif name == "wall_safe":
        brush("#59606E")
        painter.drawRoundedRect(QRectF(5, 8, 30, 32), 2, 2)
        brush("#7B8494")
        painter.drawRoundedRect(QRectF(8, 11, 24, 26), 2, 2)
        brush("#2A2E37")
        painter.drawEllipse(QPointF(20, 24), 7.5, 7.5)
        brush("#D8DCE4")
        _put(painter, _at(_all(*(_turn(_box(-.1, -1, .2, 2), a) for a in (0, 60, 120))), 20, 24, 6))
    elif name == "vault":
        brush("#3D3A30")
        painter.drawRoundedRect(QRectF(1, 2, 38, 38), 3, 3)
        brush("#C79A3A")
        painter.drawEllipse(QPointF(20, 21), 17, 17)
        brush("#8C6A22")
        painter.drawEllipse(QPointF(20, 21), 13, 13)
        brush("#F4DB8C")
        _put(painter, _at(_wheel(), 20, 21, 10, tick * 3 % 360))
    elif name == "radio":
        brush("#7A3E22")
        _put(painter, _curve((6, 40), (6, 22), (6, 8, 20, 8), (34, 8, 34, 22), (34, 40)))
        brush("#D9B36A")
        _put(painter, _curve((10, 27), (10, 21), (11, 12, 20, 12), (29, 12, 30, 21), (30, 27)))
        brush("#7A3E22")
        for x in (14, 19, 24):
            painter.drawRect(QRectF(x, 11, 2, 17))
        brush("#FFE9A8" if tick % 7 else "#C79A3A")
        painter.drawRoundedRect(QRectF(11, 30, 18, 3), 1, 1)
        brush("#E9C44D")
        painter.drawEllipse(QPointF(13, 36.5), 2, 2)
        painter.drawEllipse(QPointF(27, 36.5), 2, 2)
    elif name == "neon":
        is_lit = tick % 41 not in (3, 5, 6)  # a bad wire
        for width, color, alpha in ((7, "#FF3F7A", 50 if is_lit else 0), (2.4, "#FF8FB3" if is_lit else "#6B3346", 255)):
            painter.setBrush(_ink(color, alpha))
            _put(painter, _neon_words(width))
        painter.setBrush(_ink("#63E6FF" if is_lit else "#2B5560", 255))
        _put(painter, _pen(_box(1.5, 10, 37, 20, 6), 1.6))
        brush("#55555E")
        painter.drawRect(QRectF(19, 31, 2, 9))
        painter.drawRect(QRectF(12, 38, 16, 2))
    elif name == "lamp":
        glow = QRadialGradient(QPointF(20, 18), 20)
        glow.setColorAt(0, _ink("#FFD97A", 110))
        glow.setColorAt(1, _ink("#FFD97A", 0))
        painter.setBrush(glow)
        painter.drawEllipse(QPointF(20, 18), 20, 20)
        for i, color in enumerate(("#C8383A", "#E0A030", "#3F9A62", "#3F6FC0", "#8A46B0")):
            brush(color)
            _put(painter, _line([(13 + i * 2.8, 7), (15.8 + i * 2.8, 7), (9.6 + i * 6.2, 22), (4 + i * 6.2, 22)]))
        brush("#8C6A22")
        painter.drawRect(QRectF(12, 5, 16, 2.4))
        painter.drawRect(QRectF(18.6, 22, 2.8, 15))
        painter.drawRoundedRect(QRectF(11, 36.5, 18, 3.5), 1.5, 1.5)
    elif name == "cat":
        brush("#4A4560")
        _put(painter, _curve((9, 40), (6, 24, 16, 19), (26, 19, 29, 40)))
        painter.drawEllipse(QPointF(16, 14), 8, 7.2)
        _put(painter, _line([(8.5, 13), (9, 3), (15, 8)]))
        _put(painter, _line([(23.5, 13), (23, 3), (17, 8)]))
        sway = math.sin(tick * 0.16) * 3
        _put(painter, _pen(_curve((27, 38), (38, 38, 35, 26 + sway), (33, 19, 37 + sway, 16)), 3.4))
        if tick % 34 not in (0, 1):
            brush("#D8EC57")
            painter.drawEllipse(QPointF(12.8, 14), 1.9, 2.3)
            painter.drawEllipse(QPointF(19.2, 14), 1.9, 2.3)
            brush("#15170F")
            painter.drawRect(QRectF(12.3, 12.2, 1, 3.6))
            painter.drawRect(QRectF(18.7, 12.2, 1, 3.6))
    elif name in ("bent_penny", "hollow_bell", "blood_ink", "dead_watch"):
        aura = QRadialGradient(QPointF(20, 22), 20)
        glow = 75 + round(35 * math.sin(tick * 0.12))
        aura.setColorAt(0, _ink("#5BE36A", glow))
        aura.setColorAt(0.55, _ink("#7B2FD0", glow))
        aura.setColorAt(1, _ink("#7B2FD0", 0))
        painter.setBrush(aura)
        painter.drawEllipse(QPointF(20, 21), 19, 19)
        _draw_cursed(painter, name, tick)
    elif name == "sign":
        painter.save()
        painter.translate(20, 22)
        painter.rotate(172)  # hung upside down, on purpose
        brush("#1F5E57")
        painter.drawRoundedRect(QRectF(-18, -11, 36, 22), 3, 3)
        painter.setBrush(QColor("#E9C44D"))
        _put(painter, _pen(_box(-16, -9, 32, 18, 2), 1.2))
        _put(painter, _at(print_of("star"), 0, 0, 7))
        painter.restore()
        painter.setBrush(_ink("#FF6232", 235))
        _put(painter, _pen(_line([(4, 34), (36, 11)], False), 3))


def _draw_cursed(painter: QPainter, name: str, tick: int):
    brush = lambda color: painter.setBrush(QColor(color))
    if name == "bent_penny":
        for color, shift in (("#7A3E1E", 1.6), ("#C97A3D", 0)):
            brush(color)
            _put(painter, _curve((6, 24 + shift), (7, 9 + shift, 20, 8 + shift), (34, 8 + shift, 34, 19 + shift), (25, 23 + shift, 33, 29 + shift), (28, 39 + shift, 18, 37.5 + shift), (7, 36 + shift, 6, 24 + shift)))
        brush("#6B3217")
        _put(painter, _at(print_of("skull"), 19, 23, 8.5, -12))
    elif name == "hollow_bell":
        brush("#3E6B5C")
        _put(painter, _curve((6, 33), (11, 29), (10, 9, 20, 9), (30, 9, 29, 29), (34, 33)))
        brush("#6FA890")
        _put(painter, _curve((12, 29), (13, 13, 19, 11.5), (15, 17, 16, 29)))
        brush("#2A4A40")
        painter.drawRoundedRect(QRectF(5, 32, 30, 4), 2, 2)
        _put(painter, _pen(_oval(20, 7, 2.6), 1.8))
        brush("#15170F")
        _put(painter, _pen(_line([(24, 12), (22, 18), (26, 22), (23, 31)], False), 1.5))  # cracked
    elif name == "blood_ink":
        brush("#2A2433")
        painter.drawRoundedRect(QRectF(7, 20, 22, 19), 4, 4)
        painter.drawRect(QRectF(13, 15, 10, 7))
        brush("#B3182B")
        painter.drawRoundedRect(QRectF(9.5, 25, 17, 11.5), 2.5, 2.5)
        brush("#E9E2D0")
        _put(painter, _curve((18, 17), (22, 4, 36, 2), (35, 14, 20.5, 18)))
        brush("#8C8472")
        _put(painter, _pen(_line([(17, 22), (34, 4)], False), 1))
        brush("#E5394F")
        fall = tick % 30 / 30  # one drop runs down the glass
        painter.drawEllipse(QPointF(29, 25 + 13 * fall), 1.5, 2.1)
    else:
        brush("#B8923A")
        _put(painter, _pen(_oval(20, 6.5, 3.2), 1.6))
        painter.drawRect(QRectF(18.3, 8.5, 3.4, 4))
        painter.drawEllipse(QPointF(20, 25), 14, 14)
        brush("#EDE6CF")
        painter.drawEllipse(QPointF(20, 25), 11.3, 11.3)
        brush("#2A2433")
        _put(painter, _all(*(_at(_turn(_box(-.05, -1, .1, .2), a), 20, 25, 10.4) for a in range(0, 360, 30))))
        _put(painter, _all(_at(_turn(_box(-.07, -.55, .14, .6), 330), 20, 25, 10.4), _at(_turn(_box(-.05, -.85, .1, .95), -tick * 6 % 360), 20, 25, 10.4)))  # it runs backwards
        brush("#B3182B")
        painter.drawEllipse(QPointF(20, 25), 1.5, 1.5)


@lru_cache(maxsize=1)
def _wheel() -> QPainterPath:
    return _all(_pen(_oval(0, 0, .55), .18), *(_turn(_box(-.08, -1, .16, 2, .05), a) for a in (0, 60, 120)))


@lru_cache(maxsize=4)
def _neon_words(width: float) -> QPainterPath:
    """OPEN, in glass tubes."""
    letters = (
        _oval(7.5, 20, 3, 4.6), _curve((13.5, 25), (13.5, 15.4), (19.5, 15, 18.6, 18.4), (18, 20.6, 13.5, 20.4)),
        _all_lines(((26.5, 15.4), (22.3, 15.4), (22.3, 24.6), (26.5, 24.6)), ((22.3, 20), (25.6, 20))), _all_lines(((29.8, 24.8), (29.8, 15.4), (34.6, 24.6), (34.6, 15.2))),
    )
    whole = QPainterPath()
    for letter in letters:
        whole.addPath(letter)
    return _pen(whole, width)


def _all_lines(*lines) -> QPainterPath:
    whole = QPainterPath()
    for points in lines:
        whole.addPath(_line(points, False))
    return whole


def draw_ware(painter: QPainter, spot: QRectF, key: str, tick: int = 0):
    """Something he sells, as large as the spot allows."""
    painter.save()
    painter.translate(spot.topLeft())
    if key in ("fedora", "top_hat", "horns", "crown"):
        painter.scale(spot.width() / 64, spot.width() / 64)
        painter.translate(0, 20)
        draw_hat(painter, key)
    else:
        painter.scale(spot.width() / 40, spot.width() / 40)
        draw_piece(painter, key, tick)
    painter.restore()
