"""
The Brokerman in character.

Everything he says is in broker_lore.json. This file adds motion, his face, and the Souls and Heat
counter on top of overlay.py. It never changes, delays or hides a tip, and a
fault in here leaves the normal overlay running.
"""
import ctypes
import html
import importlib
import json
import random
import sys
import threading
import time
import zlib
from pathlib import Path

import broker_sound
from broker_deals import COSTLY_FROM, FRIEND_TO, SHUT_FROM
import broker_style as style
import broker_switches
from live_api import MATCH_PHASES, find_deadlock_window, get_steam_match_history, write_json

# Use whichever Qt overlay.py already loaded.
_QT = next(name for name in ("PyQt6", "PySide6", "PyQt5") if f"{name}.QtWidgets" in sys.modules)
_core = importlib.import_module(f"{_QT}.QtCore")
_gui = importlib.import_module(f"{_QT}.QtGui")
_widgets = importlib.import_module(f"{_QT}.QtWidgets")
Qt, QEvent, QObject, QRect, QTimer = _core.Qt, _core.QEvent, _core.QObject, _core.QRect, _core.QTimer
QPointF, QRectF, QVariantAnimation = _core.QPointF, _core.QRectF, _core.QVariantAnimation
pyqtSignal = getattr(_core, "pyqtSignal", None) or _core.Signal
QColor, QFont, QLinearGradient, QPainter = _gui.QColor, _gui.QFont, _gui.QLinearGradient, _gui.QPainter
QPainterPath, QPixmap, QRadialGradient = _gui.QPainterPath, _gui.QPixmap, _gui.QRadialGradient
QLabel, QWidget = _widgets.QLabel, _widgets.QWidget

LORE_FILE = Path(__file__).resolve().parent / "broker_lore.json"
TIES_FILE = Path(__file__).resolve().parent / "broker_ties.json"  # every hero's story, and who has history
MEMORY_FILE = Path(__file__).resolve().parent / "broker_lore_memory.json"  # visits only, stays on this PC

SLIDE_PX = 22
SLIDE_MS = 140      # the words are readable from the first frame, this only settles them
ENTRANCE_MS = 520   # flash and eye glow fade out over this
FADE_MS = 110       # overlay.py uses 250
COUNT_MS = 900

SOON_S = 3600
ASIDE_MAX_WORDS = 12      # what fits under a tip without taking over
MOOD_MAX_WORDS = 30       # a longer line would push the panel off a small screen
CHAT_GAP_S = 60           # between two chatty cards outside a match
HERO_SETTLE_MS = 1500     # so flicking through heroes does not set him off
RESULT_WAITS_S = (20, 40, 60, 120)  # the public API lists a match a while after it ends

HEAT_COLORS = (QColor("#FFF8DC"), QColor(style.LIME), QColor("#F2E14C"), QColor("#FFC23D"), QColor("#FF9A3D"), QColor("#FF6E3D"), QColor(style.DANGER))


# Deadlock slows itself to about 40 frames a second while another window has the keyboard. So he gives it back
# as soon as you are done with him: pointer off his panel, nothing being typed.
FRONT_MS = 300
TYPING_S, CHATTING_S = 15, 8   # half a line still in the box, and just after you sent one between matches
# What he thinks of you: sales count once, dirt you bought twice, a wasted note costs a little, visits add up slowly.
LAMP_GAP = 13
REACTS_MS = 3500     # wide eyes after a good trade, a glare after a bad one
MOOD_WORDS = {
    style.Mood.WARM: "You two are on good terms", style.Mood.NORMAL: "Business as usual",
    style.Mood.WARY: "He's watching you", style.Mood.ANGRY: "You've worn out your welcome",
}
MATCH_IDLE_S = 4               # in a match he does not wait for the pointer longer than this


class Lines:
    """broker_lore.json. A missing or odd entry means he keeps quiet, never an error."""

    def __init__(self):
        self.problem = ""
        self.data: dict = {}
        self._last: dict[str, str] = {}
        try:
            data = json.loads(LORE_FILE.read_text(encoding="utf-8-sig"))
            self.data = data if isinstance(data, dict) else {}
        except json.JSONDecodeError as e:
            self.problem = f"broker_lore.json has a typo near line {e.lineno}."
        except (OSError, ValueError, RecursionError):
            self.problem = "broker_lore.json is missing or unreadable."
        try:
            ties = json.loads(TIES_FILE.read_text(encoding="utf-8-sig"))
            self.data["who"] = ties if isinstance(ties, dict) else {}
        except (OSError, ValueError, RecursionError) as e:
            self.data["who"] = {}
            self.problem = self.problem or "broker_ties.json is missing or has a typo."
            print(f"[broker_lore] broker_ties.json: {e!r}", flush=True)

    def _at(self, path: str):
        node = self.data
        for key in path.split("/"):
            node = node.get(key) if isinstance(node, dict) else None
        return node

    def text(self, path: str) -> str:
        found = self._at(path)
        return found.strip() if isinstance(found, str) else ""

    def all(self, path: str, max_words: int = 0) -> list[str]:
        found = self._at(path)
        lines = [x.strip() for x in found if isinstance(x, str) and x.strip()] if isinstance(found, list) else []
        return [x for x in lines if not max_words or len(x.split()) <= max_words]

    def pick(self, path: str, max_words: int = 0) -> str:
        """A line from this list, never the same one twice in a row."""
        lines = self.all(path, max_words)
        fresh = [x for x in lines if x != self._last.get(path)] or lines
        self._last[path] = random.choice(fresh) if fresh else ""
        return self._last[path]

    def tie(self, me: str, foe: str) -> str:
        """What he tells this hero about that one, if the two have history."""
        for pair, side in ((f"{me}+{foe}", 0), (f"{foe}+{me}", 1)):
            lines = self._at(f"who/ties/{pair}")
            if isinstance(lines, list) and len(lines) == 2 and isinstance(lines[side], str):
                return lines[side].strip() if len(lines[side].split()) <= ASIDE_MAX_WORDS else ""
        return ""

    def about_foe(self, me: str, foe: str) -> list[str]:
        """All he has on this enemy for this hero, the history between them first."""
        return [x for x in [self.tie(me, foe)] if x] + self.all(f"who/foe/{foe}", ASIDE_MAX_WORDS)

    def about_you(self, me: str) -> list[str]:
        return self.all(f"who/own/{me}", ASIDE_MAX_WORDS)

    def on_hero(self, hero: str) -> str:
        """Hello in the hideout: your own story, or his line about the hero."""
        lines = self.about_you(hero) + [x for x in [self.text(f"hero/{hero}")] if x]
        fresh = [x for x in lines if x != self._last.get(hero)] or lines
        if fresh:
            self._last[hero] = random.choice(fresh)
            return self._last[hero]
        return self.pick("hero_any").replace("{hero}", hero)


class Face(QWidget):
    """The glow of his eyes, over his picture. They flare when he speaks and redden with Heat."""

    def __init__(self, portrait: QWidget):
        super().__init__(portrait)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.resize(portrait.size())
        self._portrait = portrait
        self.heat = 0
        self.flare = 0.0

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        radius = self.width() * (0.11 + 0.17 * self.flare)
        for spot in self._portrait.eyes():
            glow = QRadialGradient(spot, radius)
            for stop, alpha in ((0.0, 150 + 105 * self.flare), (0.35, 60 + 120 * self.flare), (1.0, 0)):
                color = QColor(HEAT_COLORS[self.heat])
                color.setAlpha(int(alpha * self._portrait.gaze.open))
                glow.setColorAt(stop, color)
            painter.setBrush(glow)
            painter.drawEllipse(spot, radius, radius)
        painter.end()


class Entrance(QWidget):
    """
    A card slides in and its edge flashes. Only the inside moves: the window is placed at
    once where it belongs, so nothing that measures it sees a half-way position.
    """

    def __init__(self, card: QWidget, face: Face | None):
        super().__init__(card)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.card, self.face, self._flash = card, face, 0.0
        self.anim = QVariantAnimation(self)
        self.anim.setDuration(ENTRANCE_MS)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.valueChanged.connect(self._step)
        self.hide()

    def play(self):
        self.anim.stop()
        self.setGeometry(0, 0, 90, self.card.height())
        self.show()
        self.raise_()
        self._step(0.0)
        self.anim.start()

    def _step(self, value):
        done = float(value)
        left = max(0.0, 1 - done * ENTRANCE_MS / SLIDE_MS)
        self.card.move(int(round(SLIDE_PX * left ** 3)), 0)
        self._flash = (1 - done) ** 2
        if self.face:
            self.face.flare = self._flash
            self.face.update()
        self.update()
        if done >= 1:
            self.hide()

    def paintEvent(self, _event):
        painter = QPainter(self)
        # Only on what is painted already, so the light stops at the torn edge.
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
        sweep = QLinearGradient(0, 0, self.width(), 0)
        for stop, alpha in ((0.0, 210), (0.08, 90), (1.0, 0)):
            color = QColor(style.LIME)
            color.setAlpha(int(alpha * self._flash))
            sweep.setColorAt(stop, color)
        painter.fillRect(self.rect(), sweep)
        painter.end()


class StashBar(QWidget):
    """Souls that count up or down, a heart for what is between you two, and Heat as six lamps."""

    def __init__(self, souls: int, heat: int):
        super().__init__()
        self.setFixedHeight(26)
        self.setToolTip("Intel and contracts earn Souls, up to what your purse holds. Intel cools the Heat. Rude words and deals warm it up. At 6 he locks the door.")
        self.souls, self.heat, self.bond, self.room = souls, heat, 3, 0
        self._from, self._shown, self._left = souls, souls, 0.0
        self.anim = QVariantAnimation(self)
        self.anim.setDuration(COUNT_MS)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.valueChanged.connect(self._step)

    def set_room(self, room: int):
        """How many Souls your purse holds."""
        if room != self.room:
            self.room = room
            self.update()

    def set_values(self, souls: int, heat: int):
        if (souls, heat) == (self.souls, self.heat):
            return
        self._from, self.souls, self.heat = self._shown, souls, heat
        self.anim.stop()
        self.anim.start()

    def _step(self, value):
        done = float(value)
        self._left = 1 - done
        self._shown = int(round(self.souls + (self._from - self.souls) * self._left ** 3))
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(style.poster_font(19))
        middle = Qt.AlignmentFlag.AlignVCenter
        painter.setPen(QColor(style.DANGER if self._shown < 0 else style.SOUL))
        text = f"{self._shown} Souls"
        painter.drawText(self.rect(), middle, text)
        wide = painter.fontMetrics().horizontalAdvance(text)
        change = self.souls - self._from
        is_counting = self._left > 0 and change
        if self.room and not is_counting:  # the change takes this place for a moment
            painter.setFont(style.poster_font(13))
            painter.setPen(QColor(style.DANGER if self.souls >= self.room or self.souls < 0 else style.FADED))
            holds = "owed" if self.souls < 0 else f"of {self.room}"
            painter.drawText(self.rect().adjusted(wide + 5, 1, 0, 0), middle, holds)
        if is_counting:
            painter.setFont(style.poster_font(19 if abs(change) < 1000 else 13))  # a big one has to fit beside the heart
            color = QColor(126, 224, 138) if change > 0 else QColor(255, 110, 90)
            color.setAlpha(int(255 * min(1.0, self._left * 2)))
            painter.setPen(color)
            place = self.rect().adjusted(wide + 7, 0, 0, 0)
            painter.drawText(place, middle, f"{change:+d}")

        right, lamps = self.width() - 8, len(HEAT_COLORS) - 1
        painter.setPen(Qt.PenStyle.NoPen)
        self._paint_heart(painter, right - lamps * LAMP_GAP - 52)
        for i in range(lamps):
            lit = lamps - i <= self.heat
            spot = QPointF(right - i * LAMP_GAP, self.height() / 2)
            if lit:
                halo = QColor(HEAT_COLORS[self.heat])
                halo.setAlpha(int(50 + 120 * self._left))
                painter.setBrush(halo)
                painter.drawEllipse(spot, 6 + 2 * self._left, 6 + 2 * self._left)
            painter.setBrush(HEAT_COLORS[self.heat] if lit else QColor(58, 62, 74))
            painter.drawEllipse(spot, 4, 4)
        painter.setFont(style.poster_font(13))
        painter.setPen(QColor(style.FADED))
        painter.drawText(self.rect().adjusted(0, 0, -(lamps * LAMP_GAP + 6), 0), middle | Qt.AlignmentFlag.AlignRight, "HEAT")
        painter.end()

    def set_bond(self, level: int):
        if level != self.bond:
            self.bond = level
            self.update()

    def _paint_heart(self, painter: QPainter, x: float):
        """It fills up from the bottom, a quarter for each step you two are closer."""
        y, w = self.height() / 2 - 6, 14.0
        heart = QPainterPath(QPointF(x + w / 2, y + 13))
        heart.cubicTo(x - 3, y + 6, x, y - 2, x + w / 2, y + 3.5)
        heart.cubicTo(x + w, y - 2, x + w + 3, y + 6, x + w / 2, y + 13)
        painter.setBrush(QColor(104, 110, 126))
        painter.drawPath(heart)
        painter.save()
        painter.setClipRect(QRectF(x - 2, y + 13 * (1 - self.bond / 4), w + 4, 14))
        painter.setBrush(QColor(style.DANGER) if self.bond == 1 else QColor("#E8607A"))
        painter.drawPath(heart)
        painter.restore()


class Shop(QObject):
    """Everything he does beyond the plain overlay. Lives on the UI thread."""

    result_known = pyqtSignal(str, bool)

    def __init__(self, overlay, toast, bridge):
        super().__init__(overlay)
        self.overlay, self.toast, self.bridge = overlay, toast, bridge
        self.lines = Lines()
        self.memory = self._read_memory()
        self._react_timer = QTimer(self)
        self._react_timer.setSingleShot(True)
        self._react_timer.timeout.connect(lambda: self._look(self._standing(self.overlay.back_room.stash())))
        self._last_stash: dict = {}
        self._to_meep, self._meep_timer = "", QTimer(self)
        self._meep_timer.setSingleShot(True)
        self._meep_timer.timeout.connect(self._meep_now)
        self._phase = ""
        self._hero = ""
        self._heroes_met: set[str] = set()
        self._last_match_id = ""
        self._last_chat = 0.0
        self._said: set[str] = set()  # remarks already made this match
        self._said_in = -1

        self.stash_bar = None
        stash = overlay.back_room.stash()
        self._last_heat = self._heat_of(stash)
        try:
            self._dress_cards()
            self._dress_panel(stash)
            self._set_heat(stash)
            overlay.panel.installEventFilter(self)
            overlay.note_input.installEventFilter(self)
            self._game_was_front = False  # only then is the keyboard the game's to get back
            self._touched, self._typed, self._ready_ticks, self._pointer = 0.0, 0.0, 0, None
            self._front_timer = QTimer(self)
            self._front_timer.timeout.connect(self._watch_front)
            if sys.platform == "win32":
                self._front_timer.start(FRONT_MS)
        except Exception:
            # He is not coming, so the plain Souls line has to be back.
            if self.stash_bar is not None:
                self.stash_bar.hide()
            overlay.steam_label.show()
            raise

        bridge.game_state_changed.connect(self._on_game_state)
        bridge.stash_changed.connect(self._on_stash_changed)
        bridge.steam_status_ready.connect(lambda _text: self._set_heat(overlay.back_room.stash()))
        self.result_known.connect(self._on_result)

        self._hero_timer = QTimer(self)
        self._hero_timer.setSingleShot(True)
        self._hero_timer.timeout.connect(self._greet_hero)
        # The game's log needs a moment to say whether a match is already on.
        QTimer.singleShot(1500, self._greet)

    # --- What is going on ---

    def in_match(self) -> bool:
        game = self.overlay._game.get("phase", "")
        return self.overlay.demo or game in MATCH_PHASES or bool(self.overlay._live_match_id)

    def _is_talking(self) -> bool:
        return self.toast.isVisible() or self.overlay.matchup_card.isVisible()

    # --- How he looks ---

    def _dress_cards(self):
        toast, card = self.toast, self.overlay.matchup_card
        self.faces = [Face(portrait) for portrait in (toast.broker_pic, card._pic, self.overlay.header_pic)]
        toast_in = Entrance(toast.card, self.faces[0])
        card_in = Entrance(card.card, self.faces[1])
        self.entrances = (toast_in, card_in)
        toast.fade_anim.setDuration(FADE_MS)

        plain_insight, plain_toggle = toast.show_insight, card.toggle_card

        def show_insight(title, message, *args, **kwargs):
            if not toast.may_say(title, message):
                return
            if title == "THE BROKER" and self.in_match():
                title = random.choice([self._call(), self.lines.pick("titles", max_words=3)]) or title
            plain_insight(title, message, *args, **kwargs)
            toast_in.play()
            self._meep(str(message))

        def toggle_card(facts):
            stage = card.next_stage(facts)
            if stage == "quick" and self.overlay.back_room.mood() not in ("customer", "enemy"):
                facts = {**facts, "aside": self._aside_on_card(facts)}
            plain_toggle(self._with_opener(facts) if stage == "full" else facts)
            if card.isVisible():
                card_in.play()
                if stage == "quick":
                    self._meep("Here you go.")

        toast.show_insight, card.toggle_card = show_insight, toggle_card

    # --- Who you are, and who they are to you ---

    def aside(self, foe: str = "") -> str:
        """A remark to go under a tip: about you and this enemy, or only you. Each one once a match."""
        if not broker_switches.on("remarks"):
            return ""
        me, match = self.overlay._hero, self.overlay.matches_seen
        if match != self._said_in:
            self._said, self._said_in = set(), match
        lines = self.lines.about_foe(me, foe) if foe else self.lines.about_you(me)
        line = next((x for x in lines if x not in self._said), "")
        self._said.add(line)
        return line

    def _manners(self, mood: str) -> str:
        """His line for the hero you play, in the way he treats that hero."""
        return self.overlay.back_room.manners.line(self._hero or self.overlay._hero, mood)

    def _call(self) -> str:
        return self.overlay.back_room.manners.call(self.overlay._hero or self._hero).upper()

    def known(self, name: str = "") -> str:
        """The first thing he would tell you about them, or about yourself. May be repeated."""
        me = self.overlay._hero
        if not name or name == me:
            lines = self.lines.about_you(name or me)
            return random.choice(lines) if lines else ""
        return next(iter(self.lines.about_foe(me, name)), "")

    def _aside_on_card(self, facts: dict) -> str:
        """One remark, on the enemy with history first. Never two: the orders are the point."""
        me = facts["hero"]
        foes = [name for name, _ in facts["quick"]]
        fresh = [name for name in foes if self.lines.tie(me, name) and self.lines.tie(me, name) not in self._said]
        for name in fresh + foes:
            line = self.aside(name)
            if line:
                return line
        return "" if foes else self.aside()

    def _with_opener(self, facts: dict) -> dict:
        """His hello on the full card, fixed per matchup. The advice under it is not touched."""
        me, foes = facts["hero"], [name for name, _ in facts["enemies"]]
        # The first page named the enemy with history. Here it is the other one, or your own story.
        ties = [x for x in (self.lines.tie(me, name) for name in foes) if x]
        ties = [html.escape(x) for x in (ties[1:] or self.lines.about_you(me)[:1]) if "{" not in x and "}" not in x]
        openers = ties[:1] or self.lines.all("openers", max_words=12)
        if not facts.get("opener") or not openers:
            return facts
        names = facts["hero"] + "".join(name for name, _ in facts["enemies"])
        opener = openers[zlib.crc32(names.encode("utf-8")) % len(openers)]
        try:
            opener.format(hero=facts["hero"], foes="")
        except Exception:  # format() can fail in many ways
            return facts  # a stray brace in the file must not cost anyone their tip
        return {**facts, "opener": opener}

    def _dress_panel(self, stash: dict):
        overlay = self.overlay
        layout = overlay.panel.layout()
        self.stash_bar = StashBar(int(stash["souls"]), self._heat_of(stash))
        layout.insertWidget(layout.indexOf(overlay.steam_label), self.stash_bar)
        overlay.steam_label.hide()
        self.mood = QLabel("")
        self.mood.setWordWrap(True)
        self.mood.setStyleSheet(style.text_css(15))
        layout.insertWidget(1, self.mood)
        self.mood.hide()

    def _set_mood(self, text: str):
        """His line in the panel. Never during a match: the panel stays short then."""
        show = bool(text) and not self.in_match()
        if show:
            words = text.split()
            text = " ".join(words[:MOOD_MAX_WORDS]) + ("..." if len(words) > MOOD_MAX_WORDS else "")
            width = self.overlay.panel.width() - sum(self.overlay.panel.layout().getContentsMargins()[::2])
            self.mood.setText(text)
            self.mood.setFixedWidth(width)
            self.mood.setFixedHeight(self.mood.heightForWidth(width))
        else:
            self.mood.setText("")
        show = show and self.overlay.shelf_page.isHidden() and self.overlay.rules.isHidden() and self.overlay.ranked.isHidden()
        if show or not self.mood.isHidden():
            self.mood.setVisible(show)
            self.overlay.panel.layout().activate()
            self.overlay._hold_corner()

    @staticmethod
    def _heat_of(stash: dict) -> int:
        return max(0, min(len(HEAT_COLORS) - 1, int(stash.get("heat", 0))))

    def _set_heat(self, stash: dict):
        heat = self._heat_of(stash)
        self.stash_bar.set_values(int(stash.get("souls", 0)), heat)
        self.stash_bar.set_room(self.overlay.back_room.goods.room())
        self.stash_bar.set_bond(self.overlay.back_room.bond_level())
        for face in self.faces:
            face.heat = heat
            face.update()
        before, self._last_stash = self._last_stash, dict(stash)
        reaction = self._reaction(before, stash) if before else ""
        if reaction:
            self._look(reaction)
            self._meep(broker_sound.NOISES[reaction], is_noise=True)
            self._react_timer.start(REACTS_MS)
        elif not self._react_timer.isActive():
            self._look(self._standing(stash))

    # --- His meeps ---

    def _meep(self, text: str, is_noise: bool = False):
        """One sound for what happens at the same moment. Words go before noises."""
        if is_noise and self._meep_timer.isActive():
            return
        self._to_meep = text
        self._meep_timer.start(broker_sound.SETTLE_MS)

    def _meep_now(self):
        ears = self.overlay.ears
        if ears is not None and ears.busy:
            return  # the microphone is open: he would hear himself
        broker_sound.VOICE.say(self._to_meep, bool(self.overlay._teams) and not self.overlay.demo)

    # --- His eyes ---

    def _standing(self, stash: dict) -> str:
        """Heat first, because he does. Without Heat it is what you two have done together."""
        heat = self._heat_of(stash)
        if heat >= COSTLY_FROM:
            return style.Mood.ANGRY if heat >= SHUT_FROM else style.Mood.WARY
        level = self.overlay.back_room.bond_level()
        if level == 1:
            return style.Mood.WARY
        return style.Mood.WARM if level >= 3 and heat <= FRIEND_TO else style.Mood.NORMAL

    @staticmethod
    def _reaction(before: dict, now: dict) -> str:
        more = lambda key: float(now.get(key, 0) or 0) - float(before.get(key, 0) or 0)
        if more("strikes") > 0:
            return style.Mood.ANGRY
        return style.Mood.GLAD if more("souls") > 0 or more("tips_bought") > 0 else ""

    def _look(self, mood: str):
        if mood in MOOD_WORDS:
            self.overlay.header_pic.setToolTip(MOOD_WORDS[mood])
        if mood != style.MOOD.now:
            style.MOOD.now = mood
            for widget in (self.overlay.pill_btn, self.overlay.header_pic, self.toast.broker_pic, self.overlay.matchup_card._pic):
                widget.update()

    # --- What he says ---

    def _chat(self, text: str, always: bool = False):
        """A card with some flavour. Outside matches only, and never over something else."""
        if not text or self.overlay.back_room.locked_for() or self.in_match() or not broker_switches.on("small_talk"):
            return
        self._set_mood(text)
        if self._is_talking() or (not always and time.monotonic() - self._last_chat < CHAT_GAP_S):
            return
        self._last_chat = time.monotonic()
        self.toast.show_insight("THE BROKER", text)

    def _read_memory(self) -> dict:
        try:
            data = json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
            return {"visits": int(data["visits"]), "last_visit": float(data["last_visit"])}
        except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
            return {"visits": 0, "last_visit": 0.0}

    def _greet(self):
        if self.lines.problem:
            self.toast.show_insight("BROKER_LORE.JSON", self.lines.problem)
            return
        if self.overlay.demo:
            return
        visits, away = self.memory["visits"], time.time() - self.memory["last_visit"]
        try:
            write_json(MEMORY_FILE, {"visits": visits + 1, "last_visit": time.time()})
        except OSError:
            pass
        if not visits:
            kind = "first"
        elif 0 <= away < SOON_S:
            kind = "soon"
        else:
            kind = "late" if time.localtime().tm_hour < 5 else "back"
        hello = self.lines.pick(f"greeting/{kind}")
        self._chat(hello, always=True)

    def _on_game_state(self, game: dict):
        """Runs after the overlay has dealt with the same change."""
        phase, before = game["phase"], self._phase
        self._phase = phase
        if phase in MATCH_PHASES:
            self._last_match_id = game["match_id"] or self._last_match_id
        if phase != before:
            if phase in MATCH_PHASES:
                self._set_mood("")
                if phase == "LOADING":
                    line = self.lines.pick("loading", max_words=5)
                    if line and not self._is_talking():
                        self.toast.show_insight("THE BROKER", line)
            elif phase == "HIDEOUT":
                # Straight after a match, let what he said about it stand.
                if before not in ("POST_MATCH", "LEFT_MATCH"):
                    self._set_mood(self.lines.pick("hideout"))
            elif phase == "QUEUE":
                self._chat(self.lines.pick("queue"))
            elif phase == "POST_MATCH":
                self._chat(self.lines.pick("match_over"), always=True)
                if before == "IN_MATCH" and self._last_match_id:
                    self._ask_result(self._last_match_id)
                self._last_match_id = ""
            elif phase == "LEFT_MATCH":
                self._chat(self.lines.pick("left_match"), always=True)
        hero = game["hero"] if phase in ("HIDEOUT", "QUEUE") else ""
        if hero and hero != self._hero:
            self._hero = hero
            self._hero_timer.start(HERO_SETTLE_MS)

    def _greet_hero(self):
        if self._hero in self._heroes_met:
            self._set_mood(self.lines.on_hero(self._hero))
            return
        self._heroes_met.add(self._hero)
        # The first time you walk in as this hero, he greets that hero.
        known = self.overlay.back_room.manners.call(self._hero)
        self._chat((self._manners("hello") if known else "") or self.lines.on_hero(self._hero))

    def _ask_result(self, match_id: str):
        """Who won, from the public match history. If it never turns up, he does not guess."""
        account = self.overlay.steam32_id
        if not account or self.overlay.demo:
            return

        def _worker():
            for wait in RESULT_WAITS_S:
                time.sleep(wait)
                if self.in_match():
                    return
                for match in get_steam_match_history(account, limit=3):
                    if str(match.get("match_id")) == str(match_id):
                        winner, team = match.get("match_result"), match.get("player_team")
                        if winner in (0, 1) and team in (0, 1):
                            self.result_known.emit(match_id, winner == team)
                        return

        threading.Thread(target=_worker, daemon=True).start()

    def _on_result(self, _match_id: str, won: bool):
        mood = "won" if won else "lost"
        known = self.overlay.back_room.manners.call(self._hero or self.overlay._hero)
        self._chat((self._manners(mood) if known else "") or self.lines.pick(mood), always=True)

    # --- Giving the keyboard back ---

    def eventFilter(self, watched, event):
        if watched is self.overlay.panel and event.type() in (QEvent.Type.Show, QEvent.Type.Hide) and not event.spontaneous():
            self._meep(broker_sound.NOISES["open" if event.type() == QEvent.Type.Show else "close"], is_noise=True)
        if watched is self.overlay.panel and event.type() == QEvent.Type.Hide:
            QTimer.singleShot(0, self._back_to_game)
        elif watched is self.overlay.note_input and event.type() in (QEvent.Type.KeyPress, QEvent.Type.MouseButtonPress):
            sent = event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
            # Between matches you may want to say more. In a match you go straight back to playing.
            self._typed = 0.0 if sent and self._is_playing() else time.monotonic()
        return False

    def _watch_front(self):
        """Panel open and he holds the keyboard: gives it back once you are done, never while you type."""
        overlay = self.overlay
        try:
            if not overlay.isActiveWindow():
                window = self._game_window()
                front = ctypes.windll.user32.GetForegroundWindow() or 0
                self._game_was_front = bool(window) and (front - window) % 2**32 == 0
                self._ready_ticks = 0
                return
        except (AttributeError, OSError):
            return
        if not self._game_was_front or not self._is_done_with_him():
            self._ready_ticks = 0
            return
        self._ready_ticks += 1
        if self._ready_ticks >= 2:  # not in the moment the pointer slips off the edge
            self._ready_ticks = 0
            window = self._game_window()
            if window:
                ctypes.windll.user32.SetForegroundWindow(window)

    def _is_done_with_him(self) -> bool:
        overlay, now = self.overlay, time.monotonic()
        pointer = _gui.QCursor.pos()
        if pointer != self._pointer:
            self._pointer, self._touched = pointer, now
        if _widgets.QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            self._touched = now
            return False
        if self._typed and now - self._typed < (TYPING_S if overlay.note_input.text().strip() else CHATTING_S):
            return False
        if overlay.frameGeometry().contains(pointer):
            return self._is_playing() and now - self._touched >= MATCH_IDLE_S
        return True

    def _is_playing(self) -> bool:
        return bool(self.overlay._teams) and not self.overlay.demo

    @staticmethod
    def _game_window() -> int:
        try:
            return int(find_deadlock_window() or 0)
        except (AttributeError, OSError):
            return 0

    def _back_to_game(self):
        """Only when this overlay holds the keyboard. Without it, W types into nothing until you click."""
        if self.overlay.panel.isVisible() or not self.overlay.isActiveWindow():
            return
        window = self._game_window()
        if window:
            ctypes.windll.user32.SetForegroundWindow(window)

    def _on_stash_changed(self, stash: dict):
        self._set_heat(stash)
        heat_lines = self.lines.all("heat")
        heat = self._heat_of(stash)
        if heat != self._last_heat and heat < len(heat_lines):
            self._set_mood(heat_lines[heat])
        self._last_heat = heat
