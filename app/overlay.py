import ctypes
import html
import json
import os
import random
import re
import subprocess
import sys
import threading
import time
import traceback
from datetime import date
from pathlib import Path

from live_api import (
    MATCH_PHASES,
    GameStateReader,
    TopBarReader,
    build_current_match,
    ClockWatch,
    detect_items_in_slots,
    is_dead_now,
    _get_json as get_json,
    detect_logged_in_steam32_id,
    fetch_pictures,
    load_hero_id_map,
    fetch_active_match,
    is_same_match_id,
    fetch_listed_match,
    load_demo_match,
    get_api_status,
    get_steam_match_history,
    grab_deadlock_frame,
    read_clock,
    ocr_loading_hero_from_screen,
    normalize_steam32_id,
    write_json,
    write_picture,
)

from fight_calls import DATA as FIGHT_DATA, build_fight_call, call_order
from broker_auto import GEAR_SETTLES_S, AutoPilot
from broker_habits import BuyAdvisor, Habits, PurchaseWatch, reason, speak
from broker_ranked import BETTER_BY, DRAFT_S, ENOUGH_FOES, PATIENCE_S, UNLOCK_POINTS, DraftReader, Odds, Shelf, advise
from broker_manners import is_about_the_match, is_feeling
from broker_talks import Talks, words_of
from broker_deals import is_story
from broker_mind import LOAD_S, STILL_THINKING, THINKING, ItemJudge, Tongue, haggles, is_chat, is_lore
from agent import MAX_HEAT
from broker_curses import days_left
from broker_goods import CURSE, FOR_THE_PAPER, GOOD_PAY, GREAT_PAY, MAP_NEWS, PACTS, RANKED_PAYS, RANKED_WORK, RANKS, SIGNED_AT, WARES, WORK, effect_words, is_open
from broker_deals import BOND_NAMES, SHUT_FROM, SLIGHTS, LOST_BET_S, TAGS, ANYTIME, BackRoom, answers_to, item_price, plan_from, read_tag
from agent import (
    GAME_DATA,
    MAP_SUBJECT,
    _parse_hero_names,
    _validate_intel,
    build_matchup_card,
    get_steam_ledger_summary,
    get_stash_status,
    submit_match_intel,
)

# Prefer PyQt6, while supporting common Qt6/Qt5 installations used on Windows.
try:
    from PyQt6.QtCore import Qt, QPoint, QRect, QTimer, pyqtSignal, QObject, QPropertyAnimation, QEasingCurve
    from PyQt6.QtGui import QPainter, QColor
    from PyQt6.QtWidgets import (
        QApplication, QWidget, QVBoxLayout, QHBoxLayout,
        QLabel, QPushButton, QLineEdit, QGraphicsOpacityEffect
    )
    _WindowType = Qt.WindowType
    _WidgetAttribute = Qt.WidgetAttribute
    _EasingType = QEasingCurve.Type
    _AlignTop = Qt.AlignmentFlag.AlignTop
    _PlainText = Qt.TextFormat.PlainText
    _AntiAlias = QPainter.RenderHint.Antialiasing
except ImportError:
    try:
        from PySide6.QtCore import Qt, QPoint, QRect, QTimer, Signal as pyqtSignal, QObject, QPropertyAnimation, QEasingCurve
        from PySide6.QtGui import QPainter, QColor
        from PySide6.QtWidgets import (
            QApplication, QWidget, QVBoxLayout, QHBoxLayout,
            QLabel, QPushButton, QLineEdit, QGraphicsOpacityEffect
        )
        _WindowType = Qt.WindowType
        _WidgetAttribute = Qt.WidgetAttribute
        _EasingType = QEasingCurve.Type
        _AlignTop = Qt.AlignmentFlag.AlignTop
        _PlainText = Qt.TextFormat.PlainText
        _AntiAlias = QPainter.RenderHint.Antialiasing
    except ImportError:
        from PyQt5.QtCore import Qt, QPoint, QRect, QTimer, pyqtSignal, QObject, QPropertyAnimation, QEasingCurve
        from PyQt5.QtGui import QPainter, QColor
        from PyQt5.QtWidgets import (
            QApplication, QWidget, QVBoxLayout, QHBoxLayout,
            QLabel, QPushButton, QLineEdit, QGraphicsOpacityEffect
        )
        _WindowType = Qt
        _WidgetAttribute = Qt
        _EasingType = QEasingCurve
        _AlignTop = Qt.AlignTop
        _PlainText = Qt.PlainText
        _AntiAlias = QPainter.Antialiasing

import broker_sound
import broker_skins
import broker_live
import broker_switches
import broker_style as style  # after Qt: it uses the binding loaded above

TOAST_MAX_WORDS = 90  # fits counters for both lane enemies
TOAST_MS_PER_WORD = 280
PANEL_MARGIN = 20
QUICK_CARD_MS = 8000
MATCHUP_CARD_MS = 20000
FIGHT_CALL_MS = 9000
SCAN_S, RESCAN_S = 5, 1.5     # looks at your items this often, and sooner to confirm a purchase
SPREE_S = 8           # after a purchase he keeps looking that quickly for so long, in case you buy more
TROPHIES_SHOWN = 6    # the last curses you lifted, on the board across his shop
PAID_S = 2            # his next buy may take the place of "job done" after this long
HABITS_RETRY_S = 300  # how long before he asks for your past games again
COOL_LOOK_MS = 15_000  # how often he checks whether you behaved long enough
AUTO_LOOK_MS = 2000   # how often he checks whether there is something to say by himself
STALE_S = 10     # a line that had to wait longer than this is dropped
BUFFS_EVERY_S = 300
BELOW_FACES = 0.145  # he starts below the row of faces, so the open panel never hides an enemy
HUSH_S = 300     # told to be quiet, he keeps to fights and timers this long
LAUNCHER = Path(__file__).resolve().parent / "launcher.py"  # installs what is missing
# Words of his trade in talk about something else: "what's the deal with airline food", "is there free will".
ELSEWHERE = re.compile(
    r"\bwhat'?s the deal with\b|\bdeal(?:ing)? with (?:my|this|people|stress|life|being|losing)\b|\b(?:big|no|good|great|ideal) deal\b|\bfree (?:will|time|speech|country|fall|weekend)\b|"
    r"\b(?:my|a new|real|day|dream|lost|find|get|hate) (?:\w+ )?jobs?\b|\bheat (?:wave|death|like)\b|\bheat\b.*\b(?:summer|weather|kitchen|oven|outside)\b|"
    r"\b(?:summer|weather|kitchen|oven|miami)\b.*\bheat\b|\b(?:fight|fought|boxing|ufc|bar) (?:last night|on tv|with my|fight)\b|\bfight (?:a|an|with my)\b|"
    r"\b(?:i|you|he|she|they) bet (?:you|he|she|they|it|that)\b", re.IGNORECASE)
# Said by someone who may mean it. No joke, no model: a plain answer, also in the middle of a match.
IN_TROUBLE = re.compile(
    r"\b(?:kill|killing|hurt|hurting|harm|harming|cut|cutting) myself\b(?! (?:with|on) (?:the |my )?(?:own )?(?:ult|bomb|rocket|tower|guardian|walker))|"
    r"\bsuicid\w*|\bend (?:my life|it all)\b|\b(?:want|wanna|wish|going|gonna) (?:to )?(?:die|be dead)\b|\bdon'?t want to (?:live|be alive)\b|\bself.?harm\w*", re.IGNORECASE)
IN_TROUBLE_SAYS = "No jokes on this one. Please talk to someone tonight."
IN_TROUBLE_WHERE = "In the US, call or text 988. Elsewhere: findahelpline.com"
# "Should I swap?", "switch to Haze?", "who do I queue with?" Lanes and items are another matter.
SWAP_ASK = re.compile(
    r"\b(?:should|can|could|do|would) (?:i|we) (?:swap|switch|change)\b(?: now)?\W*$"
    r"|\b(?:swap|switch|swich|change)\b(?:(?!\b(?:lanes?|items?|builds?|mics?|sides?)\b).)*\b(?:hero|heroes|character|to|for|from|off)\b"
    r"|\bwh(?:o|at hero|ich hero|at heroes|ich heroes)\b.*\b(?:queue|ranked)\b",
    re.IGNORECASE,
)
ITS_LANE = re.compile(r"\blanes?\b|\bitems?\b|\bbuilds?\b", re.IGNORECASE)
# Said in full, because it cannot be taken back: "forget our talks", "forget everything I told you".
FORGET = re.compile(r"^(?:(?:hey|ok|okay|please|broker|brokerman|just) )*(?:forget|delete|erase|wipe) (?:about )?(?:(?:all )?(?:of )?our (?:old |last |previous )?(?:talks?|conversations?|chats?)|(?:everything|all) (?:that )?(?:i(?:'ve| have)? (?:ever )?(?:told|said)|we(?:'ve| have)? (?:ever )?(?:said|talked))(?: to)?(?: you)?(?: about)?)[.!]?$", re.IGNORECASE)
IN_A_MATCH = "A match is on and they are playing: six to twelve words."
MATCH_THINK_MS = 7000  # in a match he gives his written line when his own words take longer than this
FIGHT_SOON_S = 120     # a fight this close is worth a word whatever you are doing
READ_MS = 3500       # an answer stays at least this long before a timer may take its place
CALL_STAYS_S = 4      # a call from the match clock keeps the screen this long, whatever you two are talking about
JOB_GAP_S = 60        # he promises pay for one thing at a time: the next job waits this long, or for the first to be done
NAMED_S = 30          # "I have it" means the item on his last card this long
SPOKE_OF_S = 120      # and "he's on my team" the hero you two had last
# "He's on my team", "she's not on the enemy team". The first group says no to it.
_IS = r"\b(?:he|she|they|that|this|it)(?:'?s| is|'?re| are| was)?(n't| not)? (?:(?:also|actually|literally|just|still|really|even|clearly) )?"
ON_MY_SIDE = re.compile(_IS + r"(?:(?:on|in) (?:my|our) (?:own )?(?:team|side)|(?:my|our) (?:own )?(?:team ?mate|ally|guy)|with (?:me|us)|one of (?:us|ours|mine)|ours)\b")
ON_THEIR_SIDE = re.compile(_IS + r"(?:(?:on|in|with) )?(?:(?:the|an?|their) )?(?:(?:enemy|other|their|opposing) (?:team|side)|enemy|enem(?:y|ies))\b")
STRIP_STEP_MS = 600   # how long each face stays lit while you hold the key
STRIP_FIRST_MS = 800  # the first one a little longer, to find it
# Lets fight calls use souls and deaths read off the top bar. Off until it is checked against
# more real match screenshots: so far it was measured on one.
READ_STANDING = False
STANDING_WAIT_MS = 400  # a call never waits longer than this for the reading

PLACE_FILE = Path(__file__).resolve().parent / "broker_place.json"  # where the user dragged him to
ERROR_LOG = Path(__file__).resolve().parent / "overlay_errors.log"
ERROR_LOG_MAX_BYTES = 200_000

# Windows virtual key codes
HOTKEYS = {"F6": 0x75, "F8": 0x77, "F9": 0x78, "F10": 0x79, "F11": 0x7A}
VK_ALT = 0x12
HOTKEY_POLL_S = 0.02
HOLD_KEY, HOLD_S = "F9", 0.45  # a tap asks, holding it this long sells
BUY_KEY = "F11"  # a tap skips the buy he named, holding it says you have it
# After this many looks at a running match with a face still unknown, one picture of the bar is
# saved, so a skin, a wrong size or a wrong colour can be found. It stays on this PC.
TOPBAR_DEBUG = Path(__file__).resolve().parent / "topbar_debug.png"
TOPBAR_DEBUG_AFTER = 20
RANKED_DEBUG = Path(__file__).resolve().parent / "ranked_debug.png"  # the same row in the waiting area
DRAFT_LOOK_S = 0.5       # you have 30 seconds there, so he looks twice a second
NOT_RANKED_AFTER = 12    # so many pictures with full enemy faces: an ordinary match, he stops looking
TOPBAR_OFTEN, TOPBAR_SELDOM_S = 72, 45
BET_WAITS_S = (20, 40, 60, 120)  # the public API lists a match a while after it ends
RIFT_WINDOWS = FIGHT_DATA.get("rift_windows_s", [])
RIFT_ASK_S = 300  # how long he asks who took the Rift

# Seconds on the match clock, title, line. Checked 2026-12-30 against the game's own data and the
# 11-30-2026 patch. The Mid-Boss is up from 0:00, and the Rift opens at a random moment inside its
# window. A line of None is a fight call, built from the teams when its moment comes.
MATCH_CALLS = [
    (0,    "THE BROKER",  "Clock's running, kid."),
    (270,  "THE BROKER",  "Buffs in thirty. Move."),
    (450,  "THE BROKER",  "Sinner's opens in thirty."),
    (480,  "THE BROKER",  "Split up. Sharing costs souls now."),
    (540,  "THE BROKER",  "Urn and buffs in one minute."),
    (585,  "rift", None),
    (840,  "THE BROKER",  "Urn and buffs in one minute."),
    (945,  "rift", None),
    (1140, "THE BROKER",  "Urn and buffs in one minute."),
    (1260, "mid", None),
    (1305, "rift", None),
    (1440, "THE BROKER",  "Urn and buffs in one minute."),
    (1650, "mid", None),
    (1740, "THE BROKER",  "Urn and buffs in one minute."),
    (2040, "THE BROKER",  "Urn and buffs in one minute."),
]
FRIENDLY = re.compile(
    r"\b(?:welcome|my (?:star|dear|friend|sweet|love)|dear|darling|friend|pal|pleasure|glad|happy|delighted|highness|majesty|enjoy|thank\w*"
    r"|what brings you|take care|good (?:to see|evening|luck)|always|help you|sorry)\b", re.IGNORECASE)
GENTLE_S, GENTLE_FOR = 240, 4  # after bad news from real life he stays kind this long, for this many answers, whatever the Heat
# What nobody can know without looking, and how to get better: he has a line for it, the model would invent a president.
TIMELY = re.compile(r"\b(?:aim|aiming|climb|rank(?:ed)? up|get better at (?:this|the) game|get better at deadlock|super ?bowl|world cup|nba|nfl|i'?m (?:so |really |just )?(?:bad|trash)|i suck|president|prime minister|mayor|weather|forecast|elections?|stock market|bitcoin|crypto)\b", re.IGNORECASE)
ABOUT_SOMEBODY = re.compile(r"\b(?:know|heard|tell me|hear|story) (?:anything )?(?:about|of)\b|^who(?:'?s| is)\b|\bwhat(?:'?s| is) .+ like$", re.IGNORECASE)
HEARSAY = re.compile(r"\b(?:told|tells?|said|says|asked|texted|called) (?:me|us|you|i|that|it|he|she|they)\b|\bjoke\b|\bfunny\b", re.IGNORECASE)
HOW_TO_BEAT = re.compile(r"\b(?:beat|kill|stop|play\w*|good|bad|best|strong\w*|weak\w*|ult\w*|abilit\w+|skills?|max|first|survive|handle|fight\w*|dodge|escape|tips?)\b|\bdo\W*$", re.IGNORECASE)
ABOUT_THE_SHOP = re.compile(r"\b(?:items?|builds?|counter\w*|lanes?|hero(?:es)?|match(?:es)?|souls|jobs?|dirt|what (?:do|should|can) (?:i|we) (?:buy|get|build|play)|next buy"
                            r"|(?:any|no|what|your|the|make a|got) deals?|deals?\W*$)\b|\bdeals\b|\b(?:place|make|take) (?:a|the|my) bet\b|\bbet on\b", re.IGNORECASE)
REAL_SORROW = re.compile(
    r"\b(?:my|our) (?:\w+ )?(?:dog|cat|pet|mom|mum|mother|dad|father|parents?|brother|sister|son|daughter|baby|wife|husband|girlfriend|boyfriend"
    r"|friend|grand\w+|uncle|aunt|cousin)\b.*\b(?:died|dead|dying|passed|sick|ill|cancer|hospital|left me|gone)\b"
    r"|\bmy (?:\w+ )?(?:partner|buddy|best friend|boss|neighbou?r|teacher|roommate|brother|sister|wife|husband|kid|son|daughter) (?:just )?(?:(?:was|got|has been|'s been) (?:\w+ )?(?:shot|stabbed|murdered|hit by|run over)|(?:didn'?t|did not) make it|(?:took|lost) (?:his|her|their) (?:own )?life)\b"
    r"|\b(?:funeral|cancer|broke up with me|got dumped|lost my job|got fired|i'?m (?:so |really |very )?(?:sad|lonely|depressed|scared))\b", re.IGNORECASE)
PAID_LINES = ("Pleasure doing business.", "Cash, as promised.", "Paid. Count it later.", "Good eye. Same again soon.", "You shop, I pay. Strange trade.")
TURNS_ON = re.compile(r"\benem(?:y|ies)\b|\b(?:take|put|hunt|shoot|drop|cut|bring|gun|knock)\b.*\b(?:him|her|them) ?(?:down|up|out|off|fast|first)?\b|\b(?:kill|beat|finish|focus|counter)\b", re.IGNORECASE)
YOURS_LINES = ("{name}'s on your side. I only buy news about theirs.", "{name}'s yours. Sell me one of theirs.", "Your {name}, your problem. What are theirs doing?")
TIMER_LINES = {line for _, _, line in MATCH_CALLS if line}
SHOP_DOOR = "DeadlockBrokermanOverlay"  # name one running copy answers to

SHOP_ITEM_PATTERN = re.compile(
    r"\b(" + "|".join(
        re.escape(item)
        for item in sorted(
            (i for items in GAME_DATA.get("shop_items", {}).values() for i in items), key=len, reverse=True
        )
    ) + r")\b"
    if GAME_DATA.get("shop_items") else r"((?!))"  # no item list: match nothing
)


IS_UP = "He is up."  # launcher.py waits for this line in overlay_start.log


# What an order can be about. "What do I do with the bird" is about a bird, and his lane orders are no answer to it.
_ORDER_WORDS = words_of("play fight push win start begin stay leave help team wait engage run attack defend hold group rotate farm buy item next first game match round safe aggressive behind ahead "
                        "side middle mid lane lanes jungle camp base shop build level hit kill beat counter dodge win lose losing losing dive split objective orb souls money gold door map enemy enemies them later early "
                        "walker guardian shrine patron urn rift buff bridge sinner creeps troopers wave ult ultimate cooldown boss midboss spirit gun bullet armor damage speed stamina kills death deaths respawn cover solo duo died dying "
                        "position recall heal health stop chase everyone anybody else instead soon actually trying try point")


def _about_a_thing(note: str) -> bool:
    """It names something that is in no match: a bird, a landlord, a letter."""
    return bool(words_of(note) - _ORDER_WORDS) or bool(re.search(r"\bdo (?:to|with) (?:him|her|them|it)\b|\b(?:name|call|keep|eat|wear|sing|write|paint|bury|marry|kiss|get|give|tell) (?:it|him|her|them)\b|\bdo i (?:like|love|hate|look|sound|seem|smell)\b", note, re.IGNORECASE))


def _in_short(says: str) -> str:
    """An order the way he remembers it: without the price, and only its first sentence."""
    return re.split(r"(?<=[.!?])\s", re.sub(r"\s*\([^)]*\)", "", " ".join(str(says).split())))[0][:120]


def log_error(kind, value, tb):
    """
    pythonw has no console, and Qt closes the whole program on an unhandled error in a slot.
    With this as the hook, the error lands in overlay_errors.log and the overlay stays up.
    """
    text = "".join(traceback.format_exception(kind, value, tb))
    print(text, flush=True)
    try:
        too_big = ERROR_LOG.exists() and ERROR_LOG.stat().st_size > ERROR_LOG_MAX_BYTES
        with open(ERROR_LOG, "w" if too_big else "a", encoding="utf-8") as f:  # start over, keep the newest
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\n{text}\n")
    except OSError:
        pass


def _global_point(event):
    return event.globalPosition().toPoint() if hasattr(event, "globalPosition") else event.globalPos()


class OverlayBridge(QObject):
    """Safely bridges background threads & global hotkeys to the Qt UI thread."""
    toggle_panel = pyqtSignal()
    trigger_matchup = pyqtSignal()
    hold_started = pyqtSignal()
    hold_ended = pyqtSignal()
    trigger_toast = pyqtSignal(str, str)
    trigger_fight_call = pyqtSignal()
    restart_clock = pyqtSignal()
    buy_answered = pyqtSignal(bool)  # True: you have it, False: skip it
    fight_call_due = pyqtSignal(str, int)
    standing_seen = pyqtSignal(int, dict)
    steam_status_ready = pyqtSignal(str)
    match_detected = pyqtSignal(dict)
    game_state_changed = pyqtSignal(dict)
    teams_seen = pyqtSignal(dict)
    items_detected = pyqtSignal(list)
    status_changed = pyqtSignal(str, str)
    intel_result = pyqtSignal(str, dict)
    thought = pyqtSignal(int, str)  # (which question, his own words or "")
    stash_changed = pyqtSignal(dict)
    bet_settled = pyqtSignal(str, int)
    work_found = pyqtSignal(dict, str)  # a match you had a contract in, and your hero, from the public history
    clock_seen = pyqtSignal(float, float)
    draft_seen = pyqtSignal(dict)   # both teams in Ranked's waiting area
    shelf_read = pyqtSignal()       # your Standard games were counted


def _screen_area(near=None):
    """Usable area of the screen this rectangle is on, else of the main screen."""
    screen = QApplication.screenAt(near.center()) if near is not None else None
    return (screen or QApplication.primaryScreen()).availableGeometry()


class NoirPanel(QWidget):
    """His shop: dark paper with the shelves at the back barely showing through."""

    def showEvent(self, event):
        super().showEvent(event)
        style.MOTION.wake(self)

    def step(self, resting: bool = False):
        style.move_paper(self, resting)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(_AntiAlias)

        rect = self.rect()
        style.draw_paper(self, painter, seed=2)

        painter.save()
        painter.setOpacity(0.05)  # Tweak 0.03 to 0.10 to taste
        painter.setClipRect(rect.adjusted(13, 9, -13, -15))  # inside the torn edge
        # Drawn once per screen height, so a growing panel only uncovers more of it.
        painter.drawPixmap(0, 0, style.shelves(rect.width(), 1100, self.devicePixelRatioF()))
        painter.restore()

        super().paintEvent(event)


def _map_area(screen) -> QRect:
    """The minimap at the bottom right, at its usual size. Measured on a 1920x1080 screenshot."""
    wide, tall = round(screen.height() * 0.385), round(screen.height() * 0.41)
    return QRect(screen.right() - wide, screen.bottom() - tall, wide, tall)


class LoreToast(QWidget):
    """Click-through, auto-fading card sitting cleanly below the main panel."""
    def __init__(self):
        super().__init__()
        self.anchor_widget = None
        self.card_widget = None
        self.is_showing_orders = False
        self._shown_at = 0.0
        self._aside = ""  # for the next card only
        self._said = ()
        self._held_until = 0.0  # a timed call is up
        self.is_shut = False  # his shop is locked: not one word until the time is over

        self.setWindowFlags(
            _WindowType.FramelessWindowHint
            | _WindowType.WindowStaysOnTopHint
            | _WindowType.Tool
            | _WindowType.WindowTransparentForInput
        )
        self.setAttribute(_WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(_WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedWidth(400)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.card = style.Paper(seed=1)

        card_row = QHBoxLayout(self.card)
        card_row.setContentsMargins(18, 14, 18, 14)
        card_row.setSpacing(12)
        card_row.setAlignment(_AlignTop)

        self.broker_pic = style.Portrait(64)
        card_row.addWidget(self.broker_pic, 0, _AlignTop)

        text_col = QVBoxLayout()
        text_col.setSpacing(3)

        self.title_label = style.Poster("THE BROKER")

        self.body_label = style.OrderLabel(SHOP_ITEM_PATTERN)
        self.body_label.setWordWrap(True)
        self.body_label.setStyleSheet(style.text_css(15))

        text_col.addWidget(self.title_label)
        text_col.addWidget(self.body_label)
        self.aside_label = QLabel("")  # his remark, small, always under the tip
        self.aside_label.setTextFormat(_PlainText)
        self.aside_label.setWordWrap(True)
        self.aside_label.setStyleSheet(style.text_css(13, style.FADED))
        self.aside_label.hide()
        text_col.addWidget(self.aside_label)
        card_row.addLayout(text_col, stretch=1)

        layout.addWidget(self.card)

        self.opacity_effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.opacity_effect)

        self.fade_anim = QPropertyAnimation(self.opacity_effect, b"opacity")
        self.fade_anim.setDuration(250)
        self.fade_anim.setEasingCurve(_EasingType.InOutQuad)
        self.fade_anim.finished.connect(self._hide_after_fade)

        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.timeout.connect(self.fade_out)

    def may_say(self, title: str, message: str) -> bool:
        """Behind a locked door he only says that it is locked. Help for somebody in real trouble always gets out."""
        return not self.is_shut or title in ("LOCKED OUT", "OPEN AGAIN") or message == IN_TROUBLE_SAYS

    def show_orders(self, title: str, orders: list[str], aside: str = ""):
        """A fight call: one or two short orders, one per line, in larger type."""
        self._aside = aside
        self.show_insight(title, orders[0], FIGHT_CALL_MS, orders[1:])

    def show_insight(self, title: str, message: str, duration_ms: int = 6000, more_lines: list[str] | None = None):
        if not self.may_say(title, message):
            self._aside = ""
            return
        clean = " ".join(str(message).replace("\n", " ").split())
        words = clean.split()
        short_msg = " ".join(words[:TOAST_MAX_WORDS]) + ("..." if len(words) > TOAST_MAX_WORDS else "")
        duration_ms = max(duration_ms, min(len(words), TOAST_MAX_WORDS) * TOAST_MS_PER_WORD)

        self._said = (title, message, duration_ms, more_lines, self._aside)
        self.title_label.setText(str(title).upper())
        big = self.is_showing_orders = more_lines is not None
        self.body_label.setStyleSheet(style.text_css(18 if big else 15))
        self.body_label.setText("\n".join([short_msg] + (more_lines or [])))

        text_width = self.width() - (18 + 18 + 64 + 12)
        self.body_label.setFixedWidth(text_width)
        self.body_label.adjustSize()
        aside, self._aside = self._aside, ""
        self.aside_label.setVisible(bool(aside))
        aside_h = 0
        if aside:
            self.aside_label.setText(aside)
            self.aside_label.setFixedWidth(text_width)
            aside_h = self.aside_label.heightForWidth(text_width)
            self.aside_label.setFixedHeight(aside_h)
            aside_h += 3  # the gap above it

        needed_h = max(88, self.title_label.sizeHint().height() + self.body_label.height() + aside_h + 34)
        self.card.setMinimumHeight(needed_h)
        self.setMinimumHeight(needed_h)
        for inner in (self.card.layout(), self.layout()):
            inner.invalidate()
            inner.activate()
        self.resize(self.width(), max(needed_h, self.sizeHint().height()))  # adjustSize() left a short card as tall as the long one before it

        self.avoid_card()
        self.show()
        self.fade_anim.stop()
        self.fade_anim.setStartValue(0.0)
        self.fade_anim.setEndValue(1.0)
        self.fade_anim.start()
        self.hide_timer.start(duration_ms)
        self._shown_at = time.monotonic()
        if self.anchor_widget is not None:
            self.anchor_widget.make_room()

    def say_again(self) -> bool:
        """The last thing he said, once more. False when he has not said anything yet."""
        if not self._said:
            return False
        title, message, duration_ms, more_lines, self._aside = self._said
        self.show_insight(title, message, duration_ms, more_lines)
        return True

    def is_saying(self, line: str) -> bool:
        return self.isVisible() and bool(self._said) and self._said[1] == line and self.fade_anim.endValue() != 0.0

    def add_aside(self, aside: str):
        """His remark, under orders that are already there. They stay where they are and keep their time."""
        title, message, duration_ms, more_lines, _ = self._said
        shown_at, left = self._shown_at, max(READ_MS, self.hide_timer.remainingTime())
        self._aside = aside
        LoreToast.show_insight(self, title, message, duration_ms, more_lines)  # without the entrance
        self.fade_anim.stop()
        self.opacity_effect.setOpacity(1.0)
        self._shown_at = shown_at
        self.hide_timer.start(left)

    def unread_ms(self, for_call: bool = False) -> int:
        """How much longer what is on screen should be left alone, 0 when nothing would be lost. for_call: a fight call is next."""
        if not self.isVisible():
            return 0
        held = 0 if for_call else int((self._held_until - time.monotonic()) * 1000)
        return max(0, held, READ_MS - int((time.monotonic() - self._shown_at) * 1000) if self.is_showing_orders else 0)

    def hold(self):
        """What just came up is a call from the match clock: nothing you two say takes its place at once."""
        self._held_until = time.monotonic() + CALL_STAYS_S

    def is_held(self) -> bool:
        return self.isVisible() and time.monotonic() < self._held_until

    def avoid_card(self):
        """Sit under the overlay, or in the nearest spot on screen that covers neither it nor the F9 card."""
        gap = 14
        strip = getattr(self.anchor_widget, "strip", None)
        taken = [
            w.frameGeometry() for w in (self.anchor_widget, self.card_widget, strip)
            if w is not None and w.isVisible()
        ]
        corner = taken[0] if taken else None
        screen = _screen_area(corner)
        width, height = self.width(), self.height()
        right_x = screen.right() - width - 24
        spots = [] if corner else [(right_x, screen.top() + 110)]
        for area in taken:
            x = area.right() + 1 - width
            spots += [(x, area.bottom() + gap)]
        for area in taken:
            spots += [(area.left() - width - gap, area.top()), (area.right() + gap, area.top())]

        def _clamped(spot):
            x = max(screen.left() + 12, min(spot[0], screen.right() - width - 12))
            return x, max(screen.top() + 12, min(spot[1], screen.bottom() - height - 12))

        def _is_free(spot):
            place = self.geometry()
            place.moveTo(*spot)
            return not any(place.intersects(area) for area in taken)

        spots = [_clamped(spot) for spot in spots]
        cards = taken
        taken = cards + [_map_area(screen)]
        free = next((spot for spot in spots if _is_free(spot)), None)
        if free is None:  # better over the map than over a card
            taken = cards
            free = next((spot for spot in spots if _is_free(spot)), None)
        if free is None and corner:  # no room for all three: never cover the buttons
            taken = [corner]
            free = next((spot for spot in spots if _is_free(spot)), None)
        self.move(*(free or spots[0]))

    def fade_out(self):
        self.hide_timer.stop()
        self.fade_anim.stop()
        self.fade_anim.setStartValue(1.0)
        self.fade_anim.setEndValue(0.0)
        self.fade_anim.start()

    def _hide_after_fade(self):
        if self.fade_anim.endValue() == 0.0:
            self.hide()


class MatchupCard(QWidget):
    """Click-through F9 card from local data. First press: one order per enemy. Second: the full play."""
    def __init__(self, anchor_widget: QWidget):
        super().__init__()
        self.anchor_widget = anchor_widget
        self._quick_html = ""
        self._about = None
        self._stage = "hidden"  # hidden -> quick -> full -> hidden

        self.setWindowFlags(
            _WindowType.FramelessWindowHint
            | _WindowType.WindowStaysOnTopHint
            | _WindowType.Tool
            | _WindowType.WindowTransparentForInput
        )
        self.setAttribute(_WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(_WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedWidth(400)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.card = style.Paper(seed=4)
        layout.addWidget(self.card)

        text_w = self.width() - 40
        column = QVBoxLayout(self.card)
        column.setContentsMargins(20, 14, 20, 14)
        column.setSpacing(8)
        top_row = QHBoxLayout()
        top_row.setSpacing(10)
        self.head = QLabel("")
        self.head.setStyleSheet(style.text_css(17))
        self.head.setWordWrap(True)
        self._pic = style.Portrait(56)
        top_row.addWidget(self._pic)
        self.head.setFixedWidth(text_w - self._pic.width() - 10)
        top_row.addWidget(self.head)
        self.body = QLabel("")
        self.body.setWordWrap(True)
        self.body.setStyleSheet(style.text_css(13))
        self.body.setAlignment(_AlignTop)
        self.body.setFixedWidth(text_w)
        column.addLayout(top_row)
        column.addWidget(self.body)

        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.timeout.connect(self._dismiss)

    def dismiss(self):
        self._dismiss()

    def _dismiss(self):
        self.hide_timer.stop()
        self._stage = "hidden"
        self.hide()

    def warm_up(self, card: dict):
        """Loads the faces, icons and lettering ahead, so the first press of a match is as fast as any."""
        if self._stage == "hidden":
            self.body.setText(self._to_quick_html(card))
            self.body.grab()

    def _to_quick_html(self, card: dict) -> str:
        """One short order per lane enemy: their face, what to do, and the item to look for."""
        dpr = self.devicePixelRatioF()
        notes = card.get("notes") or {}

        def _row(name: str, order: str) -> str:
            item = next(iter(SHOP_ITEM_PATTERN.findall(order)), "")
            face, icon = style.picture(name, 46, dpr), style.picture(item, 34, dpr) if item else ""
            cells = [
                f'<td width="54" valign="middle">{face}</td>' if face else "",
                f'<td valign="middle" style="font-size:17px;">'
                f'<span style="font-size:13px;">{style.paint(name, style.DANGER)}'
                f'{style.paint(" • " + notes[name], style.FADED) if notes.get(name) else ""}</span><br>'
                f'{style.paint_items(order, SHOP_ITEM_PATTERN)}</td>',
                f'<td width="40" align="right" valign="middle">{icon}</td>' if icon else "",
            ]
            return f'<table width="100%" cellspacing="0" cellpadding="2"><tr>{"".join(cells)}</tr></table>'

        rows = [_row(name, order) for name, order in card["quick"]]
        rows += [_row(name, "Not in my ledger.") for name in card["enemies_missing"][:2]]
        if not rows and card.get("unseen"):
            rows.append('<p style="margin:0 0 4px 0; font-size:17px;">Can\'t see their faces yet.</p>')
        item, cost = card.get("next_buy") or ("", 0)
        if item:
            icon = style.picture(item, 34, dpr)
            rows.append(
                '<table width="100%" cellspacing="0" cellpadding="2"><tr><td valign="middle" style="font-size:15px;">'
                f'<span style="color:{style.FADED};">Next buy</span> {style.paint_items(item, SHOP_ITEM_PATTERN)}'
                f'{f" ({cost})" if cost else ""}</td>'
                + (f'<td width="40" align="right" valign="middle">{icon}</td>' if icon else "") + "</tr></table>"
            )
        if rows and card.get("aside"):  # his remark, small, always under the tips
            rows.append(
                f'<p style="margin:5px 2px 0 2px; font-size:13px; color:{style.DANGER if card.get("hostile") else style.FADED};">'
                f'{html.escape(card["aside"])}</p>'
            )
        return "".join(rows) or '<p style="margin:0; font-size:17px;">Pick a hero. Then ask me.</p>'

    @staticmethod
    def _to_html(card: dict) -> tuple[str, str]:
        """(what he says next to his picture, the rest of it)"""
        red, dim = style.DANGER, style.FADED

        _paint = style.paint

        def _say(text: str, gap: int = 5) -> str:
            return f'<p style="margin:0 0 {gap}px 0;">{text}</p>'

        def _and(parts: list[str]) -> str:
            return " and ".join(parts) if len(parts) < 3 else f"{', '.join(parts[:-1])} and {parts[-1]}"

        def _paint_items(text: str) -> str:
            return style.paint_items(text, SHOP_ITEM_PATTERN)

        hero = card["hero"] or card["hero_missing"]
        foes = [name for name, _ in card["enemies"]] + card["enemies_missing"]
        if not hero and not foes:
            return "Nobody here yet.", _say("Pick a hero. I'll do your shopping.")

        painted_foes = _and([_paint(name, red) for name in foes])
        if card["opener"]:
            head = card["opener"].format(hero=_paint(hero, style.LIME), foes=painted_foes)
        elif not foes:
            head = f"{_paint(hero, style.LIME)}, huh? Here's your list."
        else:
            head = f"So it's {painted_foes} across the street."

        out = []
        for name, line in card["enemies"]:
            out.append(_say(_paint(name, red) + _paint_items(line[len(name):])))
        for name in card["enemies_missing"]:
            out.append(_say(
                f"{_paint(name, red)}? Not in my ledger. Play around their cooldowns."
            ))
        if card["enemies_extra"]:
            out.append(_say(
                f'<span style="color:{dim};">Two at a time, kid. '
                f'Ask me about {html.escape(_and(card["enemies_extra"]))} after.</span>'
            ))
        if not foes and card.get("unseen"):
            out.append(_say("Can't see their faces yet. I'll name them when I do."))

        if card["hero"]:
            rule = '<hr style="background-color:#4a4b40;" width="100%">'
            out.append(rule)
            leads = {"Lane": "Open with", "Mid": "Then get", "Late": "Finish with"}
            for stage, items in card["build"]:
                lead = leads.get(stage, "Get")
                out.append(_say(f"{lead} {_paint_items(_and(items.split(', ')))}.", 3))
            if card["counters"]:
                buys = [f"{_paint_items(item)} for {_paint(foe, red)}" for foe, item in card["counters"]]
                out.append(_say(f"Squeeze in {_and(buys)}.", 3))
            if card["situations"]:
                out.append(_say(" ".join(
                    f"{html.escape(cue)} {_paint_items(item)}." for cue, item in card["situations"]
                ), 3))
            if not card["build"]:
                out.append(_say("No shopping list for you. Buy what kills them."))
            out.append(rule)
            if card["unlock"]:
                steps = [f"{_paint(num, style.LIME)} {html.escape(name)}".strip() for num, name in card["unlock"]]
                out.append(_say(f"Learn {', then '.join(steps[:2])}, {', '.join(steps[2:])}.".replace(", .", "."), 3))
            if card["ap"]:
                out.append(_say(html.escape(card["ap"]), 0))
        elif card["hero_missing"]:
            out.append(_say(f"{_paint(hero, style.LIME)} ain't in my ledger, so no shopping list."))
        else:
            out.append(_say("Can't tell who you're running yet, so no shopping list."))
        return head, "".join(out)

    @staticmethod
    def _about_whom(card: dict) -> tuple:
        """What makes it the same card: a new item on you must not send the second press back to page one."""
        return card["hero"], [name for name, _ in card["quick"]], card["enemies_missing"]

    def next_stage(self, card: dict) -> str:
        """What the next press would show: "quick", "full" or "hidden"."""
        if self._stage == "hidden" or self._about_whom(card) != self._about:
            return "quick"
        return "full" if self._stage == "quick" and (card["hero"] or card["enemies"]) else "hidden"

    def toggle_card(self, card: dict):
        """Each press on the same matchup moves on: quick order, full play, hidden."""
        stage = self.next_stage(card)
        self._about = self._about_whom(card)
        if stage == "hidden":
            self._dismiss()
            return
        self._stage = stage
        self._quick_html = quick_html = self._to_quick_html(card)
        full = stage == "full"
        head, body = self._to_html(card) if full else ("", quick_html)
        self.head.setVisible(full)
        self._pic.setVisible(full)
        room = _screen_area(self.anchor_widget.frameGeometry()).height()
        for size in (13, 12, 11):  # smaller letters only when a small screen would cut the card off
            self.body.setStyleSheet(style.text_css(size))
            for label, text in ((self.head, head), (self.body, body)):
                label.setText(text)
                # Measure without the last card's fixed height, or the card could only ever grow.
                label.setMinimumHeight(0)
                label.setMaximumHeight(16777215)
                label.ensurePolished()
                label.setFixedHeight(max(0, label.heightForWidth(label.width())))
            self.card.layout().activate()
            height = self.card.sizeHint().height()
            if height <= room or not full:
                break
        self.setFixedHeight(height)
        self.place()
        self.show()
        self.hide_timer.start(MATCHUP_CARD_MS if full else QUICK_CARD_MS)

    def place(self):
        geo = self.anchor_widget.frameGeometry()
        screen = _screen_area(geo)
        if self.anchor_widget.is_expanded:
            # Beside the open panel, on whichever side has room.
            x, y = geo.left() - self.width() - 14, geo.top()
            if x < screen.left():
                x = geo.right() + 14
        else:
            x, y = geo.right() - self.width(), geo.bottom() + 14
            if QRect(x, y, self.width(), self.height()).intersects(_map_area(screen)) and geo.left() - self.width() > screen.left() + 14:
                x, y = min(geo.left(), _map_area(screen).left()) - self.width() - 14, geo.top()  # the full play is tall: beside him, off the map
        x = max(screen.left(), min(x, screen.right() - self.width()))
        y = max(screen.top(), min(y, screen.bottom() - self.height()))
        self.move(x, y)


class RivalStrip(QWidget):
    """
    "Who got you?" while the key is held: the enemy faces light up one after the other, and letting go
    picks the lit one. Click-through and never focused, so it works in the middle of a fight.
    """
    FACE, SLOTS = 46, 7  # six enemies and a way out

    def __init__(self, anchor_widget: QWidget):
        super().__init__()
        self.anchor_widget = anchor_widget
        self.names: list[str] = []
        self.at = 0
        self.setWindowFlags(
            _WindowType.FramelessWindowHint
            | _WindowType.WindowStaysOnTopHint
            | _WindowType.Tool
            | _WindowType.WindowTransparentForInput
        )
        self.setAttribute(_WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(_WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedSize(400, 128)
        self.step_timer = QTimer(self)
        self.step_timer.setSingleShot(True)
        self.step_timer.timeout.connect(self._step)

    def start(self, names: list[str]):
        self.names, self.at = list(names)[: self.SLOTS - 1], 0
        self.place()
        self.update()
        self.show()
        self.anchor_widget.make_room()
        self.step_timer.start(STRIP_FIRST_MS)

    def place(self):
        geo, screen = self.anchor_widget.frameGeometry(), _screen_area(self.anchor_widget.frameGeometry())
        x, y = geo.right() + 1 - self.width(), geo.bottom() + 14
        if self.anchor_widget.is_expanded:  # beside the open panel, on whichever side has room
            x, y = geo.left() - self.width() - 14, geo.top()
            if x < screen.left():
                x = geo.right() + 14
        self.move(
            max(screen.left(), min(x, screen.right() - self.width())),
            max(screen.top(), min(y, screen.bottom() - self.height())),
        )

    def showEvent(self, event):
        super().showEvent(event)
        style.MOTION.wake(self)

    def step(self, resting: bool = False):
        style.move_paper(self, resting)

    def _step(self):
        """On to the next face. After the last one comes the way out, and there it stays."""
        self.at = min(self.at + 1, len(self.names))
        self.update()
        if self.at < len(self.names):
            self.step_timer.start(STRIP_STEP_MS)

    def stop(self) -> str:
        """Closes it. Returns the lit enemy, or "" for the way out."""
        lit = self.names[self.at] if self.isVisible() and self.at < len(self.names) else ""
        self.step_timer.stop()
        self.hide()
        return lit

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(_AntiAlias)
        style.draw_paper(self, painter, seed=5)
        style.draw_lineup(painter, self.rect().adjusted(18, 8, -18, -12), self.names, self.at, self.SLOTS,
                          self.FACE, self.devicePixelRatioF())
        painter.end()


class BrokermanOverlay(QWidget):
    """In-lore Deadlock Brokerman counter — deals, tips, intel economy, and whispers."""
    def __init__(self, bridge: OverlayBridge, toast: LoreToast, demo: bool = False):
        super().__init__()
        self.ears = None  # broker_ears.py, when speech is set up and switched on
        self.demo = demo
        self._live_match_id = ""
        # Who is playing. Read from the game, never typed.
        self._hero = ""
        self._lane: list[str] = []      # the enemies in your lane, when known
        self._picked: list[str] = []    # enemies whose faces were clicked
        self._card_foes: list[str] | None = None  # who the open F9 card is about, when you asked by name
        self._owned: set[str] = set()   # every item seen on you this match, and what you told him you have
        self._seen: set[str] = set()    # only what was seen: he pays for nothing else
        self._offered: str | None = None  # the buy he named last, "" once you answered it, None before the first
        self._named = ("", -1e9)        # the item on his last card, and when
        self._spoke_of = ("", -1e9)     # the hero you two had last, and when
        self._told_side: dict[str, bool] = {}  # what you told him: True is your team, False theirs
        self._is_due = False            # the fight call being put together comes from the match clock
        self._job_at = -1e9             # when he last promised pay for an item
        self._paid_at = 0.0             # when he last showed "job done"
        self._asked_rift = -1           # the last Rift whose result he asked for
        self.back_room = BackRoom(practice=demo)
        self.judge = ItemJudge()        # his opinion on items, from saved data
        self.judge.plan = self._next_buy  # and he never argues with his own orders
        self.judge.told = lambda item: self.advisor.has_told(item)
        self.judge.passed_on = self._pass_on
        self.judge.claimed = self._claim
        self.tongue = Tongue()          # his own words, when the local model is there
        self.tongue.talks = Talks(practice=demo)  # and what you two said, this match and before
        self.tongue.talks.keeps = lambda: broker_switches.on("talks")
        self._thinking: tuple = ()      # (which question, what you said, his written line for it)
        self._told_why = False          # he has said once why he is on written lines
        self._talked_as = "friend"  # how he sounded when you last talked, one of broker_mind.MANNER
        self.tongue.samples = lambda me: self.back_room.manners.samples(me)
        self._gentle_until, self._gentle_left = 0.0, 0
        self._still_timer = QTimer(self)
        self._still_timer.setSingleShot(True)
        self._still_timer.timeout.connect(self._still_thinking)
        style.MOTION.is_thinking = lambda: bool(self._thinking)
        self.bridge = bridge
        self.toast = toast
        self.is_expanded = False
        self._drag_pos = None
        self._corner = (0, 0)  # top-right corner, where the user left it
        self._clock_cancel = threading.Event()
        self._clock_key = None
        self.last_match_signature = None
        # Latest state from the game's log. The poll threads use _latest_game; _game and
        # _listed_match belong to the UI thread.
        self._latest_game: dict = {}
        self._poll_wake = threading.Event()
        self._unlisted_polls = 0
        self._listed_id = ""
        self._game: dict = {}
        self._listed_match: dict = {}
        self._seen_teams: dict = {}
        self._teams_cleared = 0  # counts up when the screen drops the teams, so the reader sends them again
        self.last_detected_items: list[str] = []
        # For fight calls: the newest teams, and when 0:00 was (None while the clock is unknown).
        self._teams: dict = {}
        self._clock_zero: float | None = None
        self._clock_held: float | None = None  # the game is paused, and this is where its clock stands
        self._top_bar = None  # the TopBarReader that knows this match's portraits
        self._standing: dict = {}  # souls and deaths for the newest call, see TopBarReader.standing
        self._waiting_call: tuple = ()  # (number, objective, clock) of a call waiting for them
        self._calls_made = 0
        self._shown_fight = ""
        self._last_order = ""  # what he last told you when you said what you were up to
        self.matchup_card = MatchupCard(self)
        self.toast.card_widget = self.matchup_card
        self.strip = RivalStrip(self)
        # Standard mode: he speaks up by himself while the panel is closed. The panel is manual mode.
        self.auto = AutoPilot(at for at, _, _ in MATCH_CALLS)
        # How you usually build, and one verdict after each purchase.
        self.advisor = BuyAdvisor(Habits(get_json, write_json))
        self._habits_asked: dict[str, float] = {}
        # Ranked: the heroes you have unlocked, and your one swap before the match.
        self.odds = Odds()
        self.shelf = Shelf(self.odds, get_json, write_json, practice=demo)
        self._draft: dict = {}       # both teams in the waiting area, see DraftReader.look
        self._draft_since = 0.0
        self._advice = None          # what he last said about it
        self._swapped = ""           # the hero you swapped to, as seen on screen
        self.matches_seen = 0
        self._last_busy = 0.0       # when something of his was last on screen
        self._waiting_say = ()       # what waits until his last orders have been read
        self._turn_timer = QTimer(self)
        self._turn_timer.setSingleShot(True)
        self._turn_timer.timeout.connect(self._take_turn)
        self._hush_until = 0.0
        self._was_spoken = False
        self._heard_next = ""  # said while he was still paying for the last one
        self._seen_since = 0.0      # when this match's enemies were first known

        self.setWindowFlags(
            _WindowType.FramelessWindowHint
            | _WindowType.WindowStaysOnTopHint
            | _WindowType.Tool
        )
        self.setAttribute(_WidgetAttribute.WA_TranslucentBackground)

        self.root_layout = QVBoxLayout(self)
        self.root_layout.setContentsMargins(0, 0, 0, 0)

        # --- Minimized Pill ---
        self.pill_btn = style.Tab("BROKERMAN • DEMO MATCH" if demo else "BROKERMAN")
        self.pill_btn.clicked.connect(self.toggle)

        # --- Expanded Panel (his shop) ---
        self.panel = NoirPanel()
        self.panel.setObjectName("BrokerPanel")
        self.panel.setFixedWidth(340)
        self.panel.setStyleSheet("background: transparent; border: none;")

        p_layout = QVBoxLayout(self.panel)
        p_layout.setContentsMargins(PANEL_MARGIN, 14, PANEL_MARGIN, 18)
        p_layout.setSpacing(8)

        # Header
        header = QHBoxLayout()
        title = QVBoxLayout()
        title.setSpacing(0)
        title.addWidget(style.Poster("THE", 15, style.CREAM, tilt=-3))
        title.addWidget(style.Poster("BROKERMAN", 31, tilt=-3))
        self.header_pic = style.Portrait(54)

        close_btn = QPushButton("–")
        close_btn.setFixedSize(24, 24)
        close_btn.setToolTip("Step back")
        close_btn.clicked.connect(self.toggle)
        self._way_out = [close_btn]  # stays on top of the lock

        quit_btn = QPushButton("✕")
        quit_btn.setFixedSize(24, 24)
        quit_btn.setToolTip("Close shop")
        for button in (close_btn, quit_btn):
            button.setStyleSheet(f"""
                QPushButton {{ color: {style.FADED}; background: transparent; border: none; font-size: 15px; }}
                QPushButton:hover {{ color: {style.DANGER}; }}
            """)
        quit_btn.clicked.connect(QApplication.quit)
        self._way_out.append(quit_btn)

        header.setSpacing(10)
        header.addWidget(self.header_pic)
        header.addLayout(title)
        header.addStretch()
        header.addWidget(close_btn, 0, _AlignTop)
        header.addWidget(quit_btn, 0, _AlignTop)

        # Stash / Heat / Ledger status
        self.steam_label = QLabel(self._stash_words(self.back_room.open_shop()))
        if not demo and (broker_live.gone or broker_live.is_outgrown):
            QTimer.singleShot(4000, self._own_up)
        self.steam_label.setWordWrap(True)
        self.steam_label.setStyleSheet(style.text_css(13, style.FADED))

        # Connection problems only (API down, no Steam ID); hidden when all is well
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet(style.text_css(13, style.DANGER))
        self.status_label.hide()

        # Which match is on screen: live, last match (old) or demo
        self.match_label = QLabel("")
        self.match_label.setWordWrap(True)
        self.match_label.hide()

        # Who is playing, as faces, and what he has on the one you picked
        self.street = style.Street(self.pick_foe)
        self.street.hide()
        self.dossier = QLabel("")
        self.dossier.setWordWrap(True)
        self.dossier.setStyleSheet(style.text_css(14))
        self.dossier.setFixedWidth(self.panel.width() - PANEL_MARGIN * 2)
        self.dossier.hide()

        # One tap of intel on the picked enemy
        self.taps_row = QWidget()
        taps = QHBoxLayout(self.taps_row)
        taps.setContentsMargins(0, 0, 0, 0)
        taps.setSpacing(4)
        for i, (tag, (words, _)) in enumerate(TAGS.items()):
            button = style.PaperButton(words, size=14, seed=10 + i)
            button.clicked.connect(lambda _=False, t=tag: self.tap_intel(t))
            taps.addWidget(button, 1)
        self.taps_row.hide()

        # Who took the Rift
        self.rift_row = QWidget()
        rift = QHBoxLayout(self.rift_row)
        rift.setContentsMargins(0, 0, 0, 0)
        rift.setSpacing(4)
        for words, won, seed in (("We took it", True, 15), ("They did", False, 16)):
            button = style.PaperButton(words, size=14, seed=seed)
            button.clicked.connect(lambda _=False, w=won: self.tell_rift(w))
            rift.addWidget(button, 1)
        self.rift_row.hide()

        # His next buy, and your answer to it
        self.buy_row = QWidget()
        buy = QHBoxLayout(self.buy_row)
        buy.setContentsMargins(0, 0, 0, 0)
        buy.setSpacing(4)
        self.buy_label = QLabel("")
        self.buy_label.setWordWrap(True)
        self.buy_label.setStyleSheet(style.text_css(14))
        buy.addWidget(self.buy_label, 1)
        self.buy_btns = []
        for words, have, seed in (("Skip it", False, 31), ("Have it", True, 32)):
            button = style.PaperButton(words, size=14, seed=seed)
            button.clicked.connect(lambda _=False, h=have: self.answer_buy(h, self._row_buy))
            buy.addWidget(button, 0)
            self.buy_btns.append(button)
        self._row_buy = ""
        self.buy_row.hide()

        fight_btn = style.PaperButton("Next fight?", seed=6)
        fight_btn.clicked.connect(self.show_fight_call)
        card_btn = style.PaperButton("What do I do?", style.LIME, style.INK, 19, seed=7)
        card_btn.clicked.connect(lambda: self.show_matchup_card())
        pop_btn = style.PaperButton("Make a deal", seed=8)
        pop_btn.clicked.connect(self.open_counter)

        # The counter: what he sells under it. Takes the place of the buttons while it is open.
        self.counter = QWidget()
        counter = QVBoxLayout(self.counter)
        counter.setContentsMargins(0, 0, 0, 0)
        counter.setSpacing(8)
        self.counter_label = QLabel("")
        self.counter_label.setWordWrap(True)
        self.counter_label.setStyleSheet(style.text_css(15))
        self.counter_label.setFixedWidth(self.panel.width() - PANEL_MARGIN * 2)
        counter.addWidget(self.counter_label)
        self.offer_btns = []
        for i in range(4):
            button = style.PaperButton("", size=16, seed=20 + i)
            button.clicked.connect(lambda _=False, n=i: self.take_offer(n))
            counter.addWidget(button)
            self.offer_btns.append(button)
        back_btn = style.PaperButton("Never mind", style.LIME, style.INK, 15, seed=24)
        back_btn.clicked.connect(self.close_counter)
        counter.addWidget(back_btn)
        self.counter.hide()
        self._offers: list[dict] = []
        self._build_shelf()

        # What he does by himself, on or off
        self.rules = QWidget()
        rules = QVBoxLayout(self.rules)
        rules.setContentsMargins(0, 0, 0, 0)
        rules.setSpacing(0)  # fifteen switches have to fit a screen 540 high (1080p at 200%)
        rules_label = QLabel("What do I do for you?")
        rules_label.setWordWrap(True)
        rules_label.setStyleSheet(style.text_css(15))
        rules_label.setFixedWidth(self.panel.width() - PANEL_MARGIN * 2)
        rules_label.setFixedHeight(rules_label.heightForWidth(rules_label.width()) + 4)
        rules.addWidget(rules_label)
        self.rules_label = rules_label
        rules_label.mousePressEvent = lambda _event: self._open_launcher()
        self._rules_timer = QTimer(self)
        self._rules_timer.timeout.connect(self._show_words_state)
        self.switches = {}
        for key, words in broker_switches.rows():
            switch = style.Switch(words, broker_switches.on(key))
            switch.toggled.connect(lambda is_on, k=key: self._on_switch(k, is_on))
            rules.addWidget(switch)
            self.switches[key] = switch
        self.volume = style.Slider("His boops", broker_switches.volume())
        self.volume.changed.connect(lambda value: broker_switches.set_volume(value, keep=False))
        self.volume.let_go.connect(self._try_volume)
        rules.addWidget(self.volume)
        done_btn = style.PaperButton("Done", style.LIME, style.INK, 15, seed=25)
        done_btn.clicked.connect(self.close_counter)
        self.season_btn = style.PaperButton("", size=13, seed=27)
        self.season_btn.setToolTip("How the shop looks: by the date, one you like, or plain")
        self.season_btn.setMinimumHeight(done_btn.minimumHeight())
        self.season_btn.clicked.connect(self._next_season)
        self._show_season()
        last_row = QHBoxLayout()
        last_row.setSpacing(8)
        last_row.addWidget(self.season_btn, 1)
        last_row.addWidget(done_btn, 1)
        rules.addSpacing(3)
        rules.addLayout(last_row)
        self.rules.hide()

        # Ranked: what to queue with, what to swap to, and which heroes are yours
        self.ranked = QWidget()
        ranked = QVBoxLayout(self.ranked)
        ranked.setContentsMargins(0, 0, 0, 0)
        ranked.setSpacing(6)
        self.ranked_label = QLabel("")
        self.ranked_label.setWordWrap(True)
        self.ranked_label.setStyleSheet(style.text_css(17))
        self.ranked_note = QLabel("")
        self.ranked_note.setWordWrap(True)
        self.ranked_note.setStyleSheet(style.text_css(13, style.FADED))
        for label in (self.ranked_label, self.ranked_note):
            label.setFixedWidth(self.panel.width() - PANEL_MARGIN * 2)
            ranked.addWidget(label)
        self.shelf_faces = style.Shelf(self._click_shelf)
        self.shelf_faces.setFixedWidth(self.panel.width() - PANEL_MARGIN * 2)
        ranked.addWidget(self.shelf_faces)
        leave_btn = style.PaperButton("Done", style.LIME, style.INK, 15, seed=28)
        leave_btn.clicked.connect(self.close_counter)
        ranked.addWidget(leave_btn)
        self.ranked.hide()

        # Talk to him: ask, or sell what you saw
        self.note_input = QLineEdit()
        self.note_input.setPlaceholderText("Ask me, or sell me intel")
        self.note_input.setMaxLength(200)
        self.note_input.setStyleSheet(style.input_css())
        self.note_input.returnPressed.connect(self.save_quick_note)
        log_btn = style.PaperButton("Talk", seed=9)
        log_btn.clicked.connect(self.save_quick_note)
        self.log_btn = log_btn
        self._intel_busy = False

        self.ledge = style.Ledge()  # what you bought for his shop
        self.ledge.hide()
        for part in (header, self.ledge, self.match_label, self.steam_label, self.status_label,
                     self.street, self.dossier, self.taps_row, self.rift_row, self.buy_row):
            p_layout.addLayout(part) if part is header else p_layout.addWidget(part)
        self.asks = QWidget()  # the two rows the counter replaces
        asks = QVBoxLayout(self.asks)
        asks.setContentsMargins(0, 0, 0, 0)
        asks.setSpacing(8)
        asks.addWidget(card_btn)
        pair = QHBoxLayout()
        pair.setSpacing(8)
        pair.addWidget(fight_btn, 1)
        pair.addWidget(pop_btn, 1)
        asks.addLayout(pair)
        self.rules_btn = style.PaperButton("House rules", size=14, seed=26)
        self.rules_btn.clicked.connect(self.open_rules)
        self.ranked_btn = style.PaperButton("Ranked", size=14, seed=29)
        self.ranked_btn.clicked.connect(self.open_ranked)
        self.goods_btn = style.PaperButton("Shelf", size=14, seed=30)
        self.goods_btn.clicked.connect(self.open_goods)
        self.last_asks = QWidget()
        last = QHBoxLayout(self.last_asks)
        last.setContentsMargins(0, 0, 0, 0)
        last.setSpacing(8)
        last.addWidget(self.goods_btn, 1)
        last.addWidget(self.ranked_btn, 1)
        last.addWidget(self.rules_btn, 1)
        self._show_asked_for()
        asks.addWidget(self.last_asks)
        p_layout.addWidget(self.asks)
        p_layout.addWidget(self.counter)
        p_layout.addWidget(self.rules)
        p_layout.addWidget(self.ranked)
        p_layout.addWidget(self.shelf_page)
        talk = QHBoxLayout()
        talk.setSpacing(8)
        talk.addWidget(self.note_input, 1)
        talk.addWidget(log_btn, 0)
        p_layout.addLayout(talk)

        self.lock_screen = style.LockScreen(self.panel)
        self._lock_timer = QTimer(self)
        self._lock_timer.timeout.connect(self._watch_lock)
        self._tag = "DEMO MATCH" if demo else ""

        self.root_layout.addWidget(self.pill_btn)
        self.root_layout.addWidget(self.panel)
        self.panel.hide()

        self._warm_timer = QTimer(self)
        self._warm_timer.setSingleShot(True)
        self._warm_timer.timeout.connect(self._warm_card)
        self._warm_timer.start(400)
        # The clock moves on by itself: lanes end, and a Rift window closes.
        self._street_timer = QTimer(self)
        self._street_timer.timeout.connect(lambda: self.is_expanded and self._teams and self._refresh_street())
        self._street_timer.start(5000)

        self._auto_timer = QTimer(self)
        self._auto_timer.timeout.connect(self._speak_up)
        self._auto_timer.start(AUTO_LOOK_MS)
        self._cool_timer = QTimer(self)
        self._cool_timer.timeout.connect(self._cool_down)
        self._cool_timer.start(COOL_LOOK_MS)

        self._dress()
        self._watch_lock()  # he may have locked you out before the last restart
        self.position_corner()
        self.refresh_steam_async()

        self.steam32_id = self._load_steam_id()
        self.bridge.match_detected.connect(self._on_match_polled)
        self.bridge.game_state_changed.connect(self._on_game_state)
        self.bridge.teams_seen.connect(self._on_teams_seen)
        self.bridge.draft_seen.connect(self._on_draft_seen)
        self.bridge.shelf_read.connect(lambda: self.ranked.isHidden() or self._show_ranked())
        self.bridge.items_detected.connect(self._on_items_detected)
        self.bridge.status_changed.connect(self._on_status_changed)
        self.bridge.intel_result.connect(self._on_intel_result)
        self.bridge.thought.connect(self._on_thought)
        self.bridge.bet_settled.connect(self._on_bet_settled)
        self.bridge.work_found.connect(self._on_work_found)
        self.bridge.clock_seen.connect(self._on_clock_seen)
        self.bridge.fight_call_due.connect(self._on_fight_call_due)
        self.bridge.standing_seen.connect(self._on_standing_seen)
        if self.demo:
            self._start_demo()
        else:
            self.start_game_state_poller()
            self.start_live_match_poller()
            self.start_team_reader()
            self.start_item_scanner_poller()
            self._settle_bet()
            self._settle_work()
            self._count_unlocked()

    def _start_demo(self):
        """Loads the saved match. Starts no pollers, so nothing here touches the network."""
        info = load_demo_match()
        if not info:
            self._show_match_banner("DEMO: demo_match.json is missing or damaged", style.DANGER)
            return
        self._on_match_detected(info)
        self._on_items_detected(info.get("items", []))

    def _show_match_banner(self, text: str, color: str):
        self.match_label.setText(text)
        self.match_label.setStyleSheet(style.text_css(12, color))
        # Reserve the wrapped height and grow the window in place, so a second line is not clipped
        width = self.panel.width() - PANEL_MARGIN * 2
        self.match_label.setFixedWidth(width)
        self.match_label.setFixedHeight(self.match_label.heightForWidth(width))
        self.match_label.setVisible(self.rules.isHidden() and self.ranked.isHidden() and self.shelf_page.isHidden() and not self._is_counter_full())  # they need the room
        self.panel.layout().activate()
        self._hold_corner()

    # --- Who is playing ---

    def _enemies(self) -> list[str]:
        """Everyone seen on the other team, your lane first. What you told him yourself counts for more."""
        seen = self._lane + list(self._teams.get("enemies", [])) + [name for name, mine in self._told_side.items() if not mine]
        return [name for name in dict.fromkeys(seen) if not self._told_side.get(name)]

    def _allies(self) -> list[str]:
        """Your own team, without the ones you told him are not on it."""
        seen = list(self._teams.get("allies", [])) + [name for name, mine in self._told_side.items() if mine]
        return [name for name in dict.fromkeys(seen) if self._told_side.get(name, True)]

    def _is_yours(self, name: str, note: str = "") -> bool:
        """You or a teammate. "My Dynamo" is one too, as long as he has seen no Dynamo over there."""
        if name == self._hero or name in self._allies():
            return True
        return name not in self._enemies() and bool(re.search(rf"\b(?:my|our) {re.escape(name)}\b", note, re.IGNORECASE))

    def _clock(self) -> float | None:
        zero, held = self._clock_zero, self._clock_held
        return None if zero is None else time.time() - zero if held is None else held

    def _follow_clock(self, seen: tuple[float, bool] | None, at: float):
        """From the item reader: what the clock on the screen says. A pause holds his clock, and every call with it."""
        clock = self._clock()
        if seen is None:
            return
        now, stands = seen
        if clock is None:
            if not stands:
                self.bridge.clock_seen.emit(now, at)
        elif not (self._clock_key == "log" and now > clock + 15):  # the log knows the start, and a pause only holds the clock back
            if stands or self._clock_held is not None or abs(now - (at - self._clock_zero)) > 1.5:
                self._clock_zero = at - now
            self._clock_held = now if stands else None

    def _on_clock_seen(self, now: float, at: float):
        """UI thread: the log did not show the start, but the clock can be read on the screen."""
        if self._clock_zero is None and self._teams.get("match_state") == "IN_PROGRESS" and self._teams.get("game_mode") not in self.NO_TIMER_MODES:
            self._clock_key = "screen"
            self.start_match_clock(now + time.time() - at)
            self._show_current_match()

    def _targets(self) -> list[str]:
        return self._picked or self.back_room.targets(self._lane, self._enemies(), self._clock())

    def _card_facts(self, foes: list[str] | None = None) -> dict:
        """The F9 card's facts, with what he noticed this match."""
        foes = self._targets() if foes is None else foes
        card = build_matchup_card(self._hero, ", ".join(foes))
        card["unseen"] = bool(self._teams) and not foes
        advice = self._next_buy()
        card["next_buy"] = (advice.get("item", ""), advice.get("cost", 0))
        card["notes"] = {name: self.back_room.note_on(name) for name in foes}
        if self.back_room.mood() == "enemy":  # one page, one line each, and maybe a lie
            card["quick"] = [(name, self.back_room.lie("foe") or order) for name, order in card["quick"]]
            card.update(hostile=True, hero="", enemies=[], next_buy=("", 0), aside=f"He's hostile. {self.back_room.manners.on_temper('sneer')}")
        return card

    def pick_foe(self, name: str):
        """A face was clicked. The newest two count."""
        self._picked = [n for n in self._picked if n != name] if name in self._picked else (self._picked + [name])[-2:]
        self._card_foes = None
        self.close_counter() if self.counter.isHidden() else self.open_counter()

    def _refresh_street(self):
        """Faces, what he has on the picked one, and the taps that fit the moment."""
        enemies, in_match = self._enemies(), bool(self._teams)
        self._picked = [name for name in self._picked if name in enemies]
        self.street.show_match(
            self._hero, enemies, self._lane, self._picked, self.back_room.dangerous(), in_match
        )
        self.street.setVisible(in_match or bool(self._hero))
        rival = self.back_room.worst_rival(enemies)
        number = self._rift_to_ask()
        if not in_match:
            text = ""
        elif self._picked:
            text = self.back_room.history(self._picked[-1]) or self._remark("known", self._picked[-1])
            text = text or f"{self._picked[-1]}. What did they do?"
        elif number is not None:
            text = "Who took the Rift?"
        elif not enemies:
            text = "Can't see their faces yet. Your build still stands."
        elif rival:
            text = self.back_room.history(rival)
        else:
            text = f"Your lane: {' and '.join(self._lane[:2])}." if self._lane else "Point at a face. I'll tell you."
            pays = [name for name in self.back_room.goods.wanted() if name in enemies]
            if pays:
                text += f" News on {' and '.join(pays[:2])} pays double."
        self.dossier.setText(text)
        self.dossier.setFixedHeight(self.dossier.heightForWidth(self.dossier.width()) if text else 0)
        shopping = not self.shelf_page.isHidden()
        ruling = shopping or not self.rules.isHidden() or not self.ranked.isHidden()
        dealing = ruling or not self.counter.isHidden()
        if ruling:
            self.street.hide()  # the switches need the room
            self.match_label.hide()
        else:
            self._rules_timer.stop()
            self.match_label.setVisible(bool(self.match_label.text()) and not self._is_counter_full())
        self.status_label.setVisible(bool(self.status_label.text()) and not self._is_counter_full())
        for part in (self.note_input, self.log_btn, getattr(getattr(self, "lore", None), "stash_bar", None)):
            if part is not None:
                part.setVisible(not ruling or shopping and part not in (self.note_input, self.log_btn))
        mood = getattr(getattr(self, "lore", None), "mood", None)
        if mood is not None:
            mood.setVisible(bool(mood.text()) and not ruling)  # his greeting waits while you look at the shelf
        # Between matches what you bought stands in his shop. In a match the panel stays short.
        self.ledge.setVisible(bool(self.ledge.pieces) and (shopping and self._tab_now == "shop" or not in_match and not dealing))
        # With a face picked it is about that enemy, and there are enough buttons.
        self.last_asks.setVisible(not (in_match and (self._picked or number is not None)))
        self.dossier.setVisible(bool(text) and not dealing)
        self.taps_row.setVisible(in_match and bool(self._picked) and not dealing)
        self.rift_row.setVisible(in_match and not self._picked and number is not None and not dealing)
        self._row_buy = self._next_buy().get("item", "") if in_match and self.is_expanded and self.back_room.mood() != "enemy" else ""
        if self._row_buy:
            cost = item_price(self._row_buy)
            self.buy_label.setText(f"Next: {self._row_buy}{f' ({cost})' if cost else ''}")
            room_for = self.panel.width() - PANEL_MARGIN * 2 - sum(b.sizeHint().width() for b in self.buy_btns) - 8
            self.buy_label.setFixedWidth(room_for)
            self.buy_label.setFixedHeight(self.buy_label.heightForWidth(room_for))
        self.buy_row.setVisible(bool(self._row_buy) and not self._picked and not dealing)
        self.panel.layout().activate()
        self._hold_corner()

    def _rift_to_ask(self) -> int | None:
        """The Rift whose window closed in the last minutes, while he has not heard who took it."""
        clock = self._clock()
        if clock is None or self._teams.get("game_mode") in self.NO_TIMER_MODES:
            return None
        for number, (_, last) in enumerate(RIFT_WINDOWS):
            if last <= clock < last + RIFT_ASK_S and number > self._asked_rift:
                return number
        return None

    def _load_steam_id(self) -> str:
        # 1. Auto-detect active logged-in Steam account
        detected = detect_logged_in_steam32_id()
        if detected:
            return detected

        # 2. Fallback to saved steam_profile.json
        profile_path = Path(__file__).parent / "steam_profile.json"
        if profile_path.exists():
            try:
                data = json.loads(profile_path.read_text(encoding="utf-8"))
                return normalize_steam32_id(data.get("steam_account_id", ""))
            except Exception:
                pass
        return ""

    def start_game_state_poller(self):
        """Follows the game's own log once a second, so state changes do not wait for the API."""
        def _watch():
            reader = GameStateReader()
            while True:
                try:
                    game = reader.poll()
                    if game != self._latest_game:
                        self._latest_game = game
                        self.bridge.game_state_changed.emit(game)
                        self._poll_wake.set()
                except Exception as e:
                    print(f"[overlay] Reading the game state failed, retrying: {e!r}", flush=True)
                time.sleep(1)

        threading.Thread(target=_watch, daemon=True).start()

    def start_team_reader(self):
        """Reads both teams off the top of the screen. Works in bot and custom matches too."""
        def _read():
            reader, match_key, scans, sent, cleared = TopBarReader(), None, 0, None, 0
            next_look = 0.0
            warmed_up = not READ_STANDING
            draft, looks, draft_match, was_draft, is_plain, was_waiting = None, 0, None, False, False, False
            while True:
                rest = 3 if scans < 60 else 10
                while rest > 0 and not (self._latest_game.get("waiting") and not is_plain and broker_switches.on("ranked")):
                    time.sleep(min(rest, DRAFT_LOOK_S))
                    rest -= DRAFT_LOOK_S
                try:
                    game = self._latest_game
                    helps = broker_switches.on("ranked")
                    if not game.get("waiting"):
                        is_plain = False
                        if was_waiting and draft is None:  # not looked at there, and somebody may have swapped
                            match_key = sent = None
                        was_waiting = False
                        if draft is not None:  # everybody may have swapped: read the row afresh
                            draft, match_key, sent = None, None, None
                        if draft_match != (game.get("match_id") or "?"):
                            was_draft = False
                    elif not helps:
                        was_waiting = was_draft = True
                        draft_match = game["match_id"] or "?"
                    elif not is_plain:
                        if draft is None:
                            draft, looks, was_draft = DraftReader(), 0, False
                            draft_match = game["match_id"] or "?"
                        time.sleep(DRAFT_LOOK_S)
                        looks += 1
                        frame = grab_deadlock_frame()
                        seen = draft.look(frame, game["hero"] or self._hero)
                        was_draft = was_draft or bool(seen.get("is_draft"))
                        if looks == 6 and frame is not None:
                            write_picture(RANKED_DEBUG, frame[: max(1, frame.shape[0] // 8)])
                        if seen:
                            self.bridge.draft_seen.emit(dict(seen, match_id=game["match_id"]))
                        # Full enemy faces in every picture: nobody can swap here.
                        is_plain = looks >= NOT_RANKED_AFTER and not was_draft and len(seen.get("foes", [])) >= ENOUGH_FOES
                        continue
                    if game.get("phase") not in MATCH_PHASES or game["mode"] == "Sandbox":
                        if match_key == "?":
                            match_key = None  # a match without an ID cannot be recognised again
                        continue
                    key = game["match_id"] or "?"
                    if cleared != self._teams_cleared:
                        cleared, sent = self._teams_cleared, None
                        if key == "?":
                            match_key = None
                    if match_key is None or (key != match_key and match_key != "?"):
                        reader, scans, sent, next_look = TopBarReader(), 0, None, 0.0
                    match_key = key
                    self._top_bar = reader
                    if not reader.is_complete() and time.monotonic() >= next_look:
                        scans += 1
                        # Every picture of the game costs it a moment. A face still unknown after five minutes, or a
                        # mode with fewer than twelve players, will hardly change: look once in a while.
                        next_look = time.monotonic() + (0 if scans < TOPBAR_OFTEN else TOPBAR_SELDOM_S)
                        frame = grab_deadlock_frame()
                        reader.scan(frame)
                        if scans == TOPBAR_DEBUG_AFTER and frame is not None and not reader.is_complete():
                            write_picture(TOPBAR_DEBUG, frame[: max(1, frame.shape[0] // 8)])
                    me = game["hero"] or self._hero
                    if was_draft:
                        me = next((name for name in (me, game.get("newest_hero"), self._swapped) if name and name in reader.slots), me)
                    teams = reader.teams(me)
                    if teams:
                        teams.update(after_swap=was_draft, hero=me)
                        if not warmed_up:  # the first reading takes half a second, too long for a call
                            warmed_up = True
                            reader.standing(game["hero"], grab_deadlock_frame())
                        teams.update(match_id=game["match_id"], complete=reader.is_complete())
                        if teams != sent:
                            sent = teams
                            self.bridge.teams_seen.emit(dict(teams))
                except Exception as e:
                    print(f"[overlay] Reading the teams failed, retrying: {e!r}", flush=True)

        threading.Thread(target=_read, daemon=True).start()

    def start_live_match_poller(self):
        def _poll():
            failures = 0
            self._poll_wake.wait(3)  # let the game's log answer first
            while True:
                problem = ""
                try:
                    problem = self._poll_match_once()
                except Exception as e:
                    problem = "error"
                    print(f"[overlay] Match poll failed, retrying: {e!r}", flush=True)

                failures = failures + 1 if problem in ("down", "limited", "error") else 0
                # One dropped request is noise; only speak up when it repeats.
                if not problem or problem in ("no_steam", "no_log") or failures >= 2:
                    self.bridge.status_changed.emit(*self.STATUS_MESSAGES[problem])
                # 5s normally, then 10s, 20s, 30s while the API is struggling.
                # A match the public list does not have is unlikely to appear later, so ask less often.
                delay = 30 if self._unlisted_polls > 12 else 5 * 2 ** min(max(failures - 1, 0), 3)
                # A change in the game cuts the wait short, unless the API asked for a pause.
                if failures:
                    time.sleep(min(30, delay))
                else:
                    self._poll_wake.wait(delay)
                self._poll_wake.clear()

        threading.Thread(target=_poll, daemon=True).start()

    # problem -> (short tag on the pill, message in the panel)
    STATUS_MESSAGES = {
        "": ("", ""),
        "no_steam": (
            "NO STEAM ID",
            "No Steam ID. Sign in to Steam, or fill in steam_profile.json.",
        ),
        "no_log": (
            "NO GAME LOG",
            "Can't see lobby or custom match state. In Steam, add -condebug to Deadlock's "
            "launch options, then restart the game.",
        ),
        "down": ("API DOWN", "Match API is down. My tips still work."),
        "limited": ("API BUSY", "Match API is busy. Trying again soon."),
        "error": ("RETRYING", "Lost your match. Trying again."),
    }

    def _poll_match_once(self) -> str:
        """Runs on the poller thread. Returns a STATUS_MESSAGES key ("" when healthy)."""
        # Re-reads steam_profile.json too, so a corrected ID works without a restart.
        acct = self._load_steam_id() or self.steam32_id
        if not acct:
            return "no_steam"
        self.steam32_id = acct

        game = self._latest_game
        if game and game["phase"] != "NO_LOG":
            return self._poll_listed_match(acct, game)

        self._unlisted_polls = 0
        info = fetch_active_match(acct)
        api_state = get_api_status()
        problem = "" if api_state == "ok" else api_state

        # While the API is failing, keep the match already on screen instead of blanking it.
        if info and (not problem or self.last_match_signature is None):
            sig = (
                info.get("match_id"),
                info.get("match_state"),
                info.get("user_hero"),
                len(info.get("allies", [])),
                len(info.get("enemies", [])),
            )
            if sig != self.last_match_signature:
                self.last_match_signature = sig
                self.bridge.match_detected.emit(info)
        return problem or ("no_log" if game else "")

    def _poll_listed_match(self, acct: str, game: dict) -> str:
        """The log says what the game is doing. Ask the public list only for a match's players."""
        self.last_match_signature = None
        if game["phase"] not in MATCH_PHASES or game["is_local"]:
            self._unlisted_polls = 0
            self._listed_id = ""
            return ""
        if self._listed_id and self._listed_id == game["match_id"]:
            return ""  # already have the players, and they do not change

        # The loading screen names the user's hero in any match type, listed or not.
        hero = "" if game["hero"] or self._unlisted_polls > 12 else ocr_loading_hero_from_screen()
        if hero:
            self.bridge.match_detected.emit({"match_id": game["match_id"], "user_hero": hero})

        info = fetch_listed_match(acct, game["match_id"])
        if info:
            self._unlisted_polls = 0
            self._listed_id = info["match_id"]
            self.bridge.match_detected.emit(info)
        api_state = get_api_status()
        if api_state != "ok":
            return api_state
        if not info:
            self._unlisted_polls += 1
        return ""

    def _on_status_changed(self, tag: str, message: str):
        if self.status_label.text() == message:
            return
        self.status_label.setText(message)
        self.status_label.setVisible(bool(message) and not self._is_counter_full())
        self._tag = tag
        self._name_tab()
        self._hold_corner()

    def start_item_scanner_poller(self):
        def _scan_loop():
            watch, match, pictures, clock, bought_at = PurchaseWatch(), None, False, ClockWatch(), -SPREE_S
            while True:
                # The item row only exists in a match. Without the log there is no telling, so look anyway.
                phase = self._latest_game.get("phase", "NO_LOG")
                if phase not in ("IN_MATCH", "NO_LOG"):
                    match = None  # the next match may open with the very same items
                    try:
                        pictures = pictures or fetch_pictures()
                    except Exception as e:
                        print(f"[overlay] Fetching the pictures failed: {e!r}", flush=True)
                    time.sleep(2)
                    continue
                try:
                    if match != self.matches_seen:
                        match = self.matches_seen
                        watch.new_match()
                        clock.new_match()
                    at, frame = time.time(), grab_deadlock_frame()  # one picture for the clock and the items
                    self._follow_clock(clock.look(read_clock(frame), at, self._clock()), at)
                    if is_dead_now(frame):  # you may be watching a teammate, and that is their row of items
                        time.sleep(SCAN_S)
                        continue
                    if watch.look(detect_items_in_slots(threshold=0.40, icon_size=56, frame=frame), self._clock()):
                        bought_at = time.monotonic()
                    if watch.owned - self._seen:  # also when the last try came before the teams were known
                        self.bridge.items_detected.emit(sorted(watch.owned))
                except Exception as e:
                    print(f"[overlay] Reading your items failed: {e!r}", flush=True)
                is_buying = time.monotonic() - bought_at < SPREE_S
                time.sleep(RESCAN_S if watch.waiting or clock.waiting or is_buying else SCAN_S)

        threading.Thread(target=_scan_loop, daemon=True).start()

    def _on_items_detected(self, items: list[str]):
        self.last_detected_items = list(items)
        if self._teams or self.demo:
            if any(self.advisor.fits(self._hero, item) for item in set(items) - self._owned):
                self.auto.new_gear(time.monotonic())
                QTimer.singleShot(int(GEAR_SETTLES_S * 1000) + 60, self._speak_up)  # no need to wait for his next look round
            self._owned.update(items)
            self._seen.update(items)
            paid, souls = [], 0
            while done := self.back_room.check_job(self._seen):
                paid.append(done[0])
                souls += self.back_room.got
                self._stash_changed(done[1])
            if paid and not self.matchup_card.isVisible():
                match_id, words = self._live_match_id, f"{' and '.join(paid)}. {self._paid_line()}"

                def _say_paid():
                    if self._live_match_id == match_id:
                        self._say_orders(f"JOB DONE • +{souls} SOULS" if souls else "JOB DONE • PURSE FULL", [words])
                        self._paid_at = time.monotonic()
                        QTimer.singleShot(int(PAID_S * 1000) + 60, self._speak_up)

                self._in_turn(_say_paid)

    def _paid_line(self) -> str:
        """The line for this hero once, and then the plain ones in turn."""
        manners = self.back_room.manners
        line = manners.line(self._who(), "paid")
        return line if line and manners.is_new(line) else next((x for x in PAID_LINES if manners.is_new(x)), PAID_LINES[0])

    # phase -> banner while the game is running but no match is
    IDLE_BANNERS = {
        "NOT_RUNNING": "DEADLOCK IS NOT RUNNING",
        "MENU": "MAIN MENU",
        "HIDEOUT": "IN THE HIDEOUT",
        "QUEUE": "SEARCHING FOR A MATCH",
        "POST_MATCH": "MATCH OVER",
        "LEFT_MATCH": "YOU LEFT THE MATCH",
        "SPECTATING": "SPECTATING",
    }

    def _on_game_state(self, game: dict):
        """UI thread: the game's own log reported a change."""
        if game.get("hero") and self._game.get("hero") not in ("", None, game["hero"]):
            self.judge.moved_on()  # somebody else walked in: what the last one said is not theirs
            self._gentle_left = 0
        self._game = game
        phase = game["phase"]
        self.tongue.talks.is_out = self.tongue.talks.is_out or phase not in MATCH_PHASES
        QTimer.singleShot(0, self._meet)  # once it is known who you play now
        if self.tongue.make_room(phase in MATCH_PHASES):  # he was awake, so he comes back with fewer threads, or with all of them
            QTimer.singleShot(3000, self.get_ready_to_talk)
        QTimer.singleShot(0, self._set_motion)
        if not game.get("waiting") and self._draft:
            self._draft, self._advice = {}, None
            self.ranked.isHidden() or self._show_ranked()
        if phase not in MATCH_PHASES:
            self._swapped = ""
            if phase in ("MENU", "HIDEOUT", "QUEUE"):
                self._count_unlocked()
                self._settle_work()
        if phase in MATCH_PHASES:
            self._show_current_match()
            return

        self._stop_match_clock()
        self._live_match_id = ""
        self._seen_teams = {}
        self._teams_cleared += 1
        self._top_bar, self._standing, self._waiting_call = None, {}, ()
        # Between matches the hideout hero is a real fact, so F9 can show that build early.
        self._teams = {}
        self._set_players(game["hero"], [])
        self._owned, self._seen, self._offered = set(), set(), None
        if self.back_room.match_id:
            self._leave_match(self.back_room.match_id)
        if phase == "NO_LOG":
            self.match_label.setText("")
            self.match_label.hide()  # the match poller takes over with the public API
            self._hold_corner()
            return
        self._on_items_detected([])  # last match's gear must not shape the next match's calls
        text = self.IDLE_BANNERS[phase]
        if phase in ("HIDEOUT", "QUEUE") and game["hero"]:
            text += f" • {game['hero']}"
        self._show_match_banner(text, style.FADED)

    def _set_motion(self):
        """Nothing keeps moving in a match: no distraction, no redrawing. The demo shows it all."""
        in_match = self._game.get("phase") in MATCH_PHASES or bool(self._teams)
        style.MOTION.set_rules(broker_switches.on("motion"), in_match and not self.demo)

    def _on_match_polled(self, info: dict):
        """UI thread: the match poller found something. The game's own state outranks it."""
        phase = self._game.get("phase", "NO_LOG")
        if phase == "NO_LOG":
            if not info.get("match_state"):
                return
            self._on_match_detected(info)
        elif phase in MATCH_PHASES:
            if self._game["match_id"] and info["match_id"] != self._game["match_id"]:
                return  # answer for an earlier match
            self._listed_match = info
            self._show_current_match()

    def _on_teams_seen(self, teams: dict):
        """UI thread: portraits were read. They may arrive just after their match ended."""
        if self._game.get("phase") in MATCH_PHASES and teams["match_id"] == self._game["match_id"]:
            self._seen_teams = teams
            self._show_current_match()

    def _show_current_match(self):
        if self._seen_teams and self._seen_teams["match_id"] != self._game["match_id"]:
            self._seen_teams = {}
        if not self._game["match_id"] and not self._live_match_id:
            self._listed_match = {}  # a new unnamed match: old players do not belong to it
        self._on_match_detected(build_current_match(self._game, self._listed_match, self._seen_teams))

    # The macro timers (Urn, Mid-Boss, buffs) are for the standard map only.
    NO_TIMER_MODES = ("Sandbox", "Street Brawl")

    def start_manual_clock(self):
        """F10: the match is at 0:00 now. Kept until the match ends."""
        self._clock_key = "manual"
        self.start_match_clock(0)

    def _stop_match_clock(self):
        self._clock_cancel.set()
        self._clock_key = None
        self._clock_zero = self._clock_held = None

    def _on_match_detected(self, info: dict):
        if self._clock_key == "screen" and not info.get("clock_source"):
            info = dict(info, clock_source="screen")
        enemies = info.get("enemies", [])
        hero = info.get("user_hero", "")
        state = info.get("match_state", "POST_MATCH")
        match_id = info.get("match_id", "")
        elapsed = info.get("elapsed_seconds", 0)

        is_old = state == "POST_MATCH"
        # Runs many times per match as heroes are read, so the newest teams always win.
        self._teams = {} if is_old else info

        if is_old:
            self._live_match_id = ""
            if self.back_room.match_id:
                self._leave_match(self.back_room.match_id)
        elif (match_id or "?") != self._live_match_id:
            # "?" is a match the log has not named yet; learning its ID does not make it a new one.
            if self._live_match_id == "?" or self._is_misread(info):
                self.back_room.match_named(match_id)
            else:
                self._stop_match_clock()
                if self.back_room.match_id:
                    self._leave_match(self.back_room.match_id)
                self.back_room.new_match(match_id or "?")
                self._picked, self._owned, self._asked_rift = [], set(), -1
                self._seen, self._offered = set(), None
                self._named = self._spoke_of = ("", -1e9)
                self._told_side, self._job_at = {}, -1e9
                self.auto.new_match()
                self._hush_until = 0.0
                self.advisor.new_match()
                self.matches_seen += 1
                self._stop_thinking()
            self._live_match_id = match_id or "?"
        goods = self.back_room.goods
        goods.mode = "" if is_old else {"Ranked": "Ranked", "Unranked": "Standard"}.get(info.get("game_mode"), goods.mode)
        lanes = info.get("lanes", [])
        if is_old:
            self._set_players("", [])  # F9 never advises on a finished match
        else:
            self._set_players(hero, lanes[0]["enemies"] if lanes else [])
            self._warm_timer.start(200)

        so_far = "" if info.get("roster_complete", True) else " so far"
        roster = f"\nEnemy team{so_far}: {', '.join(enemies)}" if enemies and not info.get("lanes_known") else ""
        if info.get("is_demo"):
            self._show_match_banner("DEMO MATCH • saved example, not a live game", style.DEMO)
        elif is_old:
            ended_at = info.get("ended_at", 0)
            when = time.strftime("%b %d, %H:%M", time.localtime(ended_at)) if ended_at else "earlier"
            self._show_match_banner(f"LAST MATCH, NOT LIVE • ended {when}{roster}", style.DANGER)
        elif info.get("from_game_log"):
            self._show_match_banner(self._current_match_text(info) + roster, style.SOUL)
        elif state == "IN_PROGRESS":
            self._show_match_banner(f"LIVE • match {match_id}{roster}", style.SOUL)
        else:
            status = "LOADING" if enemies else "NO PLAYER DATA YET"
            self._show_match_banner(f"{status} • match {match_id}{roster}", style.SOUL)

        if state == "IN_PROGRESS":
            # Restart only for a new match or a better source, so details arriving later
            # never repeat a callout or undo a manual F10.
            clock_key = info.get("clock_source", "api")
            if info.get("game_mode") in self.NO_TIMER_MODES:
                self._stop_match_clock()
            elif clock_key and clock_key != self._clock_key and self._clock_key not in ("log", "manual", "screen"):
                self.start_match_clock(initial_elapsed=elapsed)
                self._clock_key = clock_key
        elif self._clock_key or not info.get("from_game_log"):
            # Without the log he can't tell loading from playing, so what you or the screen started goes on.
            if is_old or info.get("from_game_log") or self._clock_key not in ("manual", "screen"):
                self._stop_match_clock()

        if info.get("is_demo"):
            QTimer.singleShot(1200, lambda: self.matchup_card.isVisible() or self.show_matchup_card())

    def _is_misread(self, info: dict) -> bool:
        """The same match under a better reading of its number. Numbers from the game's log are never misread."""
        before, now = self._live_match_id, str(info.get("match_id", ""))
        return not info.get("from_game_log") and before.isdigit() and now.isdigit() and is_same_match_id(before, now)

    @staticmethod
    def _current_match_text(info: dict) -> str:
        """Says what is known about the current match, and what is not."""
        live = info["match_state"] == "IN_PROGRESS"
        text = " • ".join(filter(None, ("LIVE" if live else "LOADING", info["game_mode"].upper())))
        if live and not info["clock_source"] and info["game_mode"] not in BrokermanOverlay.NO_TIMER_MODES:
            text += "\nClock unknown, so no timers."
        if live and not info["enemies"] and info["game_mode"] != "Sandbox":
            text += "\nReading the teams."
        return text

    def position_corner(self):
        screen = _screen_area()
        self._corner = (screen.right() - 24, screen.top() + max(24, round(screen.height() * BELOW_FACES)))
        try:
            place = json.loads(PLACE_FILE.read_text(encoding="utf-8"))
            right, top = int(place["right"]), int(place["top"])
            # Only while that screen is still there. It may have been unplugged since.
            if QApplication.screenAt(QPoint(right - 30, top + 10)):
                self._corner = (right, top)
        except (OSError, ValueError, KeyError, TypeError, OverflowError):
            pass  # never moved
        self._hold_corner()

    # --- Locked out ---

    def _is_locked(self) -> bool:
        return self.back_room.locked_for() > 0

    def _name_tab(self):
        tag = "LOCKED" if self._is_locked() else "HOSTILE" if self.back_room.mood() == "enemy" else self._tag
        name = f"BROKERMAN • {tag}" if tag else "BROKERMAN"
        if name != self.pill_btn.text():
            self.pill_btn.setText(name)
            if not self.is_expanded:
                self._hold_corner()  # a longer name grows to the left, not off the screen

    def _watch_lock(self):
        """
        Once a second while the door is locked. Nothing works until the time is over: no calls, no cards,
        no talk. The match is still followed in silence, so he is right again the moment he opens.
        """
        room, was_locked = self.back_room, self._lock_timer.isActive()
        left, lock = room.locked_for(), room.book["lock"]
        if left:
            self.lock_screen.show_time(lock["hours"] * 3600, left, lock.get("said", ""))
        if bool(left) == was_locked:
            return
        for part in (self.asks, self.counter, self.rules, self.shelf_page, self.street, self.taps_row, self.rift_row, self.note_input, self.log_btn):
            part.setEnabled(not left)
        self.lock_screen.setVisible(bool(left))
        self.toast.is_shut = bool(left)
        if left:
            self._lock_timer.start(1000)
            self._stop_thinking()
            self.note_input.clear()
            self.close_counter()
            self.matchup_card.dismiss()
            self.strip.stop()
            self.lock_screen.raise_()
            for button in self._way_out:
                button.raise_()
        else:
            self._lock_timer.stop()
            stash = room.reopen()
            if stash:
                self._stash_changed(stash)
                if not (self._teams and self.toast.isVisible()):
                    self.toast.show_insight("OPEN AGAIN", room.manners.on_temper("reopened"))
        self._name_tab()
        self._hold_corner()

    def _say_locked(self) -> bool:
        """True when the door is locked, and he has told you for how long."""
        if self._is_locked():
            self.toast.show_insight("LOCKED OUT", f"Closed to you. {style.how_long(self.back_room.locked_for())} left.")
        return self._is_locked()

    def _hold_corner(self):
        """Resizes around the top-right corner, so a dragged overlay stays where it was put, on screen."""
        if self.is_expanded:
            # Wrapped labels report a height for the wrong width, which left gaps between the rows.
            layout, room = self.panel.layout(), _screen_area(self.geometry()).height() - 24
            for part in (None, self.buy_row, self.match_label, self.dossier, self.status_label, self.street):  # what goes first when a small screen has no room
                if part is not None and part.isHidden():
                    continue
                if part is not None:
                    part.hide()
                layout.activate()
                tall = layout.totalHeightForWidth(self.panel.width()) if layout.hasHeightForWidth() else -1
                tall = tall if tall > 0 else layout.totalSizeHint().height()
                if tall <= room:
                    break
            self.panel.setFixedHeight(tall)
            if self._lock_timer.isActive():
                self.panel.setFixedHeight(self.lock_screen.HEIGHT)
                self._watch_lock()  # fits the lock to the panel
        self.root_layout.activate()
        self.adjustSize()
        right, top = self._corner
        place = self.geometry()
        place.moveTo(right - self.width(), top)
        screen = _screen_area(place)
        x = max(screen.left() + 12, min(place.x(), screen.right() - self.width() - 12))
        y = max(screen.top() + 12, min(place.y(), screen.bottom() - self.height() - 12))
        self.move(x, y)
        self.make_room()

    def make_room(self):
        """Whatever hangs around him moves aside when something grows or appears, so nothing is covered."""
        if self.matchup_card.isVisible():
            self.matchup_card.place()
        if self.strip.isVisible():
            self.strip.place()
        if self.toast.isVisible():
            self.toast.avoid_card()
        if self.ears is not None and self.ears.card.isVisible():
            self.ears.card.place()

    def toggle(self):
        self.is_expanded = not self.is_expanded
        if self.is_expanded:
            self.close_counter()
            self.pill_btn.hide()
            self.panel.show()
            if not self._is_locked():
                self.get_ready_to_talk()
        else:
            self.panel.hide()
            self.pill_btn.show()
        self._hold_corner()

    def closeEvent(self, event):
        # Alt+F4 on the panel would otherwise leave a hidden copy running with live hotkeys.
        event.accept()
        QApplication.quit()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = _global_point(event) - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(_global_point(event) - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event):
        if self._drag_pos is not None:
            corner = (self.x() + self.width(), self.y())
            if corner != self._corner:
                self._corner = corner
                try:
                    write_json(PLACE_FILE, {"right": corner[0], "top": corner[1]})
                except OSError as e:
                    print(f"[overlay] Could not save his place: {e}", flush=True)
        self._drag_pos = None

    def keyPressEvent(self, event):
        """Escape steps back out of the shop. The text boxes pass it on to here."""
        if event.key() == Qt.Key.Key_Escape and self.is_expanded:
            self.toggle()
            return
        super().keyPressEvent(event)

    def _set_players(self, hero: str, lane: list[str]):
        self._hero, self._lane = hero, list(lane)
        self._learn_habits()
        self._dress()
        self._refresh_street()

    def _learn_habits(self):
        """Your past games on this hero, once per hero and off the UI thread. Never in the demo."""
        hero, account = self._hero, self.steam32_id
        now = time.monotonic()
        if self.demo or not hero or not account or not broker_switches.on("past_builds"):
            return
        if now - self._habits_asked.get(hero, -1e9) < HABITS_RETRY_S:
            return
        self._habits_asked[hero] = now

        def _worker():
            hero_id = next((i for i, name in load_hero_id_map().items() if name == hero), 0)
            if hero_id:
                self.advisor.habits.load(account, hero, hero_id)

        threading.Thread(target=_worker, daemon=True).start()

    def _next_buy(self) -> dict:
        """What to buy next and why, see BuyAdvisor.advise. {} when he cannot know."""
        clock = self._clock()
        standard = plan_from(self._hero, self._owned, clock)
        if standard is None:
            return {}
        return self.advisor.advise(
            self._hero, self._owned, self._enemies(), self._lane, clock, standard,
            yours=broker_switches.on("past_builds"),
        )

    def show_matchup_card(self, foes: list[str] | None = None):
        """F9: local data only, no Souls, no network, no model."""
        if self._say_locked():
            return
        if foes is not None:
            self._card_foes = foes
        elif not self.matchup_card.isVisible():
            self._card_foes = None
        self.strip.stop()  # it sits in the card's place
        facts = self._card_facts(self._card_foes)
        self._offered = facts["next_buy"][0] or self._offered
        self.matchup_card.toggle_card(facts)
        self.make_room()

    def _warm_card(self):
        self.matchup_card.warm_up(self._card_facts())

    # --- Standard mode: he speaks up by himself ---

    def _remark(self, kind: str, *about) -> str:
        """A line in character from broker_lore.py. "" without it: a remark is an extra, a tip is not."""
        lore = getattr(self, "lore", None)
        try:
            return getattr(lore, kind)(*about) if lore else ""
        except Exception as e:
            print(f"[overlay] No remark: {e!r}", flush=True)
            return ""

    def _is_busy(self) -> bool:
        spoken_to = self.ears is not None and self.ears.busy
        return spoken_to or any(w.isVisible() for w in (self.toast, self.matchup_card, self.strip))

    def _speak_up(self):
        """Every two seconds: is there one thing worth saying, and is the screen free for it?"""
        self._set_motion()
        now = time.monotonic()
        just_paid = (
            self.auto.has_new_gear() and now - self._paid_at >= PAID_S and self.toast.title_label.text().startswith("JOB DONE")
            and not (self.matchup_card.isVisible() or self.strip.isVisible() or self.ears is not None and self.ears.busy)
        )
        if just_paid:
            self._last_busy = min(self._last_busy, now - PAID_S)  # that card is read, and you wait for the next buy
        if self._is_locked() or self._is_busy() and not just_paid or self.is_expanded or now < self._hush_until:
            self._last_busy = now
            return
        if self._teams.get("match_state") != "IN_PROGRESS" or self._teams.get("game_mode") == "Sandbox" or self._clock_held is not None:
            return  # not in a pause either
        room, clock = self.back_room, self._clock()
        if room.goods.mode == "Ranked" and room.goods.book["pact"] and self._told_asleep != room.match_id:
            self._told_asleep = room.match_id
            self.toast.show_insight("RANKED", f"{PACTS[room.goods.book['pact']['key']].name} sleeps. Just win.")
            return
        tips, buy, advice = broker_switches.on("foe_tips") and room.mood() != "customer", "", {}  # then you have to ask
        if broker_switches.on("next_buys"):
            advice = self._next_buy()
            buy = advice.get("item") or room.book["job"].get("item", "")
        word = self.auto.next_word(
            now, clock, now - self._last_busy, self._targets(), room.dangerous() if tips else [],
            self._enemies() if tips else [], buy, with_card=broker_switches.on("lane_card"), with_tips=tips,
        )
        if not word:
            return
        kind, name, number = word
        if kind == "open":
            self._card_foes = None
            self.show_matchup_card()
        elif kind == "foe":
            orders = answers_to(name, self._hero, self._owned, clock, room.tired())
            self._spoke_of = (name, now)
            self._say_orders(name, [orders[number % len(orders)]], self._remark("aside", name), "foe")
        else:
            self._say_buy(name, advice)

    def _say_buy(self, item: str, advice: dict | None = None):
        """The next buy, as a job: he pays when he sees you own it. No click needed."""
        room, self._offered = self.back_room, item
        promised = item == room.book["job"].get("item") or item in room.book["jobs"]
        now, is_open_still = time.monotonic(), bool(room.book["job"] or room.book["jobs"])
        may_promise = room.goods.may_promise() and not (is_open_still and now - self._job_at < JOB_GAP_S)
        if room.mood() != "enemy" and (not room.book["job"] or room.book["job"].get("auto")) and (promised or may_promise):  # one you took yourself stays open
            self._job_at = self._job_at if promised else now
            room.take_job(item, auto=True)
        pays = room.job_pays() if room.book["job"].get("item") == item else 0
        cost = item_price(item)
        advice = advice or {}
        title, order = "Next buy", f"Get {item}{f' ({cost})' if cost else ''}."
        if advice.get("item") == item:
            title, order = speak(advice)
            self.advisor.told(advice)
        self._say_orders(f"{title} • pays {pays}" if pays else title, [order], self._remark("aside"), "buy")
        if advice.get("item") == item:
            self.judge.talked_about(item, advice["instead"], reason(advice, self._hero, self.judge.does(item)))

    def _pass_on(self, item: str):
        """You do not want it. He names something else for the rest of the match."""
        self.advisor.pass_on(item)
        self.back_room.push(item, 99)
        self._job_at = -1e9  # the one he names instead is worth as much
        self.back_room.set_aside(item)
        self._offered = ""

    def _claim(self, item: str):
        """You say you have it. He believes you, but pays only for what he sees."""
        self._job_at = -1e9
        self._owned.add(item)
        self.back_room.set_aside(item)
        self._offered = ""

    def answer_buy(self, have: bool, item: str = ""):
        """"Skip it" or "I have it", about the buy he named last: the next one follows at once."""
        if self._say_locked() or not (self._teams or self.demo):
            return
        item = item or self._offered or (self._next_buy().get("item", "") if self._offered is not None else "")
        if item:  # before he has named one there is nothing to skip, so he names the first
            self._claim(item) if have else self._pass_on(item)
        self._stop_thinking()
        self.matchup_card.dismiss()
        advice = self._next_buy()
        if advice.get("item"):
            self.auto.named(advice["item"], time.monotonic())
            self._say_buy(advice["item"], advice)
        else:
            unread = plan_from(self._hero, self._owned, self._clock()) is None
            self._say_orders("Next buy", [self.back_room.say("no_items" if unread else "no_buy")])
        if self.is_expanded:
            self._refresh_street()

    # --- Selling with one held key ---

    def start_tell(self):
        """The key is being held: "Who got you?" Your lane is lit first."""
        if self._say_locked():
            return
        self.matchup_card.dismiss()
        if self.toast.isVisible():
            self.toast.hide()
        names = list(dict.fromkeys(self._targets() + self._enemies())) if self._teams else []
        if names:
            self.strip.start(names)
        else:
            self.toast.show_insight("THE BROKER", "Can't see their faces yet." if self._teams else "No match, no intel.")

    def end_tell(self):
        """The key was let go. The lit enemy got you: he pays, and says what stops them."""
        name = self.strip.stop()
        if name:
            self._sell_tap(name, "got_me")

    def _is_live(self) -> bool:
        """News only pays in a real match that is running. His demo plays along."""
        teams = self._teams
        return self.demo or teams.get("match_state") == "IN_PROGRESS" and teams.get("game_mode") != "Sandbox" and not self._game.get("is_local")

    def _sell_tap(self, name: str, tag: str):
        if self._say_locked():
            return
        title, order, stash = self.back_room.tap(name, tag, self._hero, self._owned, self._clock(), self._is_live())
        self._stash_changed(stash)
        orders = [order]
        if self.back_room.mood() == "friend" and tag != "got_them":  # a friend gets the second trick too
            orders += [x for x in answers_to(name, self._hero, self._owned, self._clock(), self.back_room.tired()) if x != order][:1]
        self._say_orders(title, orders, self._remark("aside", name), "foe" if tag != "got_them" else "")
        self._refresh_street()

    def _fight_situation(self, clock) -> dict:
        """What is known right now, for build_fight_call. New inputs go in here."""
        return {
            "match_id": self._teams.get("match_id", ""),
            "clock": clock,
            "hero": self._hero,
            "allies": self._allies(),
            "enemies": self._enemies(),
            "tired": self.back_room.tired(),
            "marked": self._picked or self.back_room.dangerous(),
            "last_rift": self.back_room.last_rift,
            "items": sorted(self._owned) or self.last_detected_items,
            **self._standing,
        }

    def _say_fight_call(self, objective: str, clock=None, is_due: bool = False):
        """UI thread. Local data only. Souls and deaths are read first, but never waited for long. is_due: you did not ask."""
        self._is_due = is_due
        self._standing = {}  # only what is true right now goes into a call
        self._calls_made += 1
        self._waiting_call = (self._calls_made, objective, clock)
        reader, hero = self._top_bar, self._game.get("hero", "")
        in_match = self._game.get("phase") in MATCH_PHASES
        if not (READ_STANDING and reader and hero and in_match and not self.demo):
            self._finish_fight_call()
            return
        number = self._calls_made

        def _read():
            standing = {}
            try:
                standing = reader.standing(hero, grab_deadlock_frame())
            except Exception as e:
                print(f"[overlay] Reading souls failed: {e!r}", flush=True)
            self.bridge.standing_seen.emit(number, standing)

        threading.Thread(target=_read, daemon=True).start()
        QTimer.singleShot(STANDING_WAIT_MS, lambda: self._on_standing_seen(number, {}))

    def _on_fight_call_due(self, objective: str, clock: int):
        """A call from the match clock. The match can end while it waits its turn."""
        if self._shown_fight == objective and self.toast.unread_ms():
            return  # you just asked for this very call
        match_id = self._live_match_id

        def _call():
            if self._live_match_id == match_id:
                self._say_fight_call(objective, clock, is_due=True)

        self._in_turn(_call, first=True)

    def on_line_due(self, title: str, message: str):
        """A timer line, or the thanks for intel."""
        match_id, is_timed = self._live_match_id, message in TIMER_LINES
        if is_timed:
            lie = self.back_room.lie("time")
            if lie:
                title, message = "HOSTILE", lie

        def _say():
            if self._live_match_id == match_id:
                self.toast.show_insight(title, message)
                is_timed and self.toast.hold()

        self._in_turn(_say, first=is_timed)

    def _in_turn(self, say, first: bool = False):
        """
        Says it now, or a moment later when he has only just answered you. One thing waits at a time:
        the newest, but a fight call (first=True) is not pushed out by a plain line.
        """
        wait = self.toast.unread_ms(first)
        if not wait:
            say()
        elif first or not (self._waiting_say and self._waiting_say[1]):
            self._waiting_say = (say, first, time.monotonic() + STALE_S)
            self._turn_timer.start(wait)

    def _take_turn(self):
        if not self._waiting_say or time.monotonic() > self._waiting_say[2]:
            self._waiting_say = ()  # "Buffs in thirty" is wrong by now
            return
        wait = self.toast.unread_ms(self._waiting_say[1])
        if wait:  # you asked for something else meanwhile
            self._turn_timer.start(wait)
            return
        say, self._waiting_say = self._waiting_say[0], ()
        say()

    def _on_standing_seen(self, number: int, standing: dict):
        """UI thread: the reading for this call is in, or time is up. The first of the two counts."""
        if self._waiting_call and self._waiting_call[0] == number:
            self._standing = standing
            self._finish_fight_call()

    def _finish_fight_call(self):
        _, objective, clock = self._waiting_call
        self._waiting_call = ()
        self._shown_fight = objective
        call = build_fight_call(objective, self._fight_situation(clock))
        self._note_items(call["orders"], True)
        if self._named[0] and any(self._named[0] in order for order in call["orders"]):
            self.judge.talked_about(self._named[0], "", self.judge.does(self._named[0]))  # "I have it" and "is it any good?"
        self.toast.show_orders(*self._his_way("fight", call["title"], call["orders"], ""))
        if self._is_due:
            self._is_due = False
            self.toast.hold()

    def show_fight_call(self):
        """F6: the next fight, then the ones after it, then hidden."""
        if self._say_locked():
            return
        if self._teams.get("game_mode") in self.NO_TIMER_MODES:
            self.toast.show_insight("THE BROKER", "No Rift or Mid-Boss here, kid.")
            return
        clock = self._clock()
        order = call_order(clock)
        shown = self._shown_fight if self.toast.isVisible() and self.toast.is_showing_orders else ""
        at = order.index(shown) + 1 if shown in order else 0
        if at == len(order):
            self.toast.fade_out()
            self._shown_fight = ""
            return
        self._say_fight_call(order[at], clock)

    def _his_way(self, kind: str, title: str, orders: list[str], aside: str) -> tuple[str, list[str], str]:
        """
        Advice the way he feels about you. Everything for a friend, only the order for a customer. An enemy gets
        one line, and it may be a lie. It says HOSTILE on it, so nobody takes a lie for a mistake.
        """
        mood = self.back_room.mood()
        if mood == "enemy":
            return "HOSTILE", [self.back_room.lie(kind) or orders[0]], self.back_room.manners.on_temper("sneer")
        return title, orders, "" if mood == "customer" else aside

    def _note_items(self, orders: list[str], counts: bool):
        """Which item is on his card. counts: told against somebody, and you do not have it, so its price is there."""
        names = [(name, order) for order in orders for name in SHOP_ITEM_PATTERN.findall(order)]
        if names:
            self._named = (names[0][0], time.monotonic())
        for name, order in names:
            if counts and name not in self._owned and re.search(r"\d", order):
                self.back_room.push(name)

    def _say_orders(self, title: str, orders: list[str], aside: str = "", kind: str = ""):
        """Not a fight call, so F6 starts from the top. kind: "foe", "buy" or "plan" when it is advice."""
        if kind and self._teams and self.toast.is_held():
            self._in_turn(lambda: self._say_orders(title, orders, aside, kind))  # a call from the clock just came up
            return
        self._shown_fight = ""
        bought = SHOP_ITEM_PATTERN.search(orders[0])
        self._note_items(orders, kind != "buy")
        if bought:
            self.judge.talked_about(bought.group(0), "", self.judge.does(bought.group(0)))  # "is it any good?"
        elif kind in ("foe", "plan"):
            self.judge.moved_on()  # "how do I dodge it" is about the hook you just sold him
        if kind:
            title, orders, aside = self._his_way(kind, title, orders, aside)
        self.toast.show_orders(title, orders, aside)

    # --- Souls and Heat ---

    def _own_up(self):
        """Once per start, when Deadlock sells other things than his notes know."""
        self.toast.show_insight(
            "THE BROKER", "The shop's all new. Don't trust my builds until I'm updated." if broker_live.is_outgrown
            else "The shop's changed since my notes. I dropped what's gone.", 9000)

    def _stash_words(self, stash: dict) -> str:
        limit = f" of {self.back_room.goods.room()}" if is_open() else ""
        return f"Stash: {stash.get('souls', 0)}{limit} Souls | Heat {min(MAX_HEAT, stash.get('heat', 0))}/{MAX_HEAT}"

    def _stash_changed(self, stash: dict):
        self.steam_label.setText(self._stash_words(stash))
        self._name_tab()
        self.bridge.stash_changed.emit(stash)
        self.shelf_page.isHidden() or self._show_shelf()

    # --- Make a deal ---

    def _look_at_offers(self) -> list[dict]:
        # A bet needs a match the public history will list, and an account to look it up by.
        can_bet = self._live_match_id.isdigit() and bool(self.steam32_id) and not self._game.get("is_local")
        self._offers = self.back_room.offers(
            self._hero, self._targets(), self._owned, self._clock(), bool(self._teams), can_bet
        )
        return self._offers

    def open_counter(self):
        in_match, room = bool(self._teams), self.back_room
        self._look_at_offers()
        self.counter_label.setText(room.counter_line(in_match))
        self.counter_label.setFixedHeight(self.counter_label.heightForWidth(self.counter_label.width()))
        for i, button in enumerate(self.offer_btns):
            button.setVisible(i < len(self._offers))
            if i < len(self._offers):
                button.setText(self._offers[i]["label"])
                button.setEnabled(self._offers[i]["open"])
        self.asks.hide()
        self.rules.hide()
        self.ranked.hide()
        self._put_back()
        self.counter.show()
        self.counter.layout().activate()
        self._refresh_street()

    def _is_counter_full(self) -> bool:
        """Four offers only fit on a small screen without the lines about the match."""
        return not self.counter.isHidden() and len(self._offers) > 3

    def close_counter(self):
        self.counter.hide()
        self.rules.hide()
        self.ranked.hide()
        self._put_back()
        self.asks.show()
        self._refresh_street()

    # --- Ranked: your one swap ---

    def _count_unlocked(self):
        """Your Standard games, counted on a worker thread. At most once in ten minutes."""
        if self.demo or not (broker_switches.on("ranked") and broker_switches.on("past_builds")):
            return

        def _work():
            try:
                if self.shelf.load(self._load_steam_id()):
                    self.bridge.shelf_read.emit()
            except Exception as e:
                print(f"[overlay] Counting your games failed: {e!r}", flush=True)

        threading.Thread(target=_work, daemon=True).start()

    def open_ranked(self):
        self.asks.hide()
        self.counter.hide()
        self.rules.hide()
        self._put_back()
        self.ranked.show()
        self._show_ranked()

    def _click_shelf(self, name: str):
        self.shelf.click(name)
        self._show_ranked()

    def _lineup(self) -> tuple[str, list[str], list[str]]:
        """You, your team and the other one, as far as he sees them."""
        if self._draft:
            return self._draft.get("hero") or self._who(), self._draft["friends"], self._draft["foes"]
        return self._who(), list(self._teams.get("allies", [])), self._enemies()

    def _can_swap(self) -> bool:
        is_ordinary = self._listed_match.get("game_mode", "Ranked") not in ("", "Ranked") or bool(self._game.get("mode"))
        return self.demo or bool(self._game.get("waiting")) and not self._swapped and not is_ordinary

    def _show_ranked(self):
        me, friends, foes = self._lineup()
        mine, lit, note = self.shelf.unlocked(), "", ""
        if not mine:
            says = "Which heroes are yours?"
            note = "I can't see your games. Point at the faces."
        elif self.back_room.mood() == "enemy":
            says = "Pick your own hero."
        elif self._can_swap() and (friends or foes):
            advice = advise(self.odds, me, friends, foes, mine)
            lit = advice.hero if advice else ""
            says = f"Swap to {lit}." if lit else f"Stay on {me}." if advice else "Can't see your hero yet."
            note = self._why_swap(advice) if advice else ""
            if lit:
                note += f" About {advice.wins} more wins in 100."
        else:
            three = self.shelf.best_three()
            says = f"Queue with {' and '.join(filter(None, (', '.join(three[:-1]), three[-1])))}."
            name, missing = self.shelf.nearest()
            note = f"{name} unlocks in {missing} point{'s' * (missing != 1)}." if name else ""
        for label, text in ((self.ranked_label, says), (self.ranked_note, note)):
            label.setText(text)
            label.setFixedHeight(label.heightForWidth(label.width()) if text else 0)
        words = {}
        for name in self.odds.names:
            points = self.shelf.points.get(name, 0)
            words[name] = f"{name} • yours" if self.shelf.has(name) else f"{name} • {min(points, UNLOCK_POINTS)} of {UNLOCK_POINTS} points"
        gone = {me, *friends, *foes} if self._can_swap() and (friends or foes) else set()
        self.shelf_faces.show_heroes(sorted(self.odds.names), set(mine), gone & set(self.odds.names), lit, words)
        self.ranked.layout().activate()
        self._refresh_street()

    def _why_swap(self, advice) -> str:
        """One short reason in his words, from the numbers that decided it."""
        if advice.why == "foes":
            return f"{' and '.join(advice.names)} will hate it."
        if advice.why == "friend":
            return f"Works well beside {advice.names[0]}."
        if advice.why == "practice":
            return "You know that one better."
        if advice.why == "strong":
            return "Wins more than yours lately."
        return "Nothing of yours beats it here." if advice.why == "best" else "Anything else is a coin toss."

    def _say_swap(self, advice, me: str):
        self.matchup_card.dismiss()
        if self.back_room.mood() == "enemy":  # a swap can't be taken back, so he refuses instead of lying
            self._say_orders("HOSTILE", ["Pick your own hero."], self.back_room.manners.on_temper("sneer"))
            return
        orders = [f"Swap to {advice.hero}."] if advice.hero else [f"Stay on {me}."]
        if advice.spare:
            orders.append(f"Taken? Then {advice.spare}.")
        aside = "" if self.back_room.mood() == "customer" else self._why_swap(advice)
        self._say_orders("RANKED • ONE SWAP", orders, aside)

    def _on_draft_seen(self, draft: dict):
        """UI thread: the row of faces in the waiting area was read again."""
        if not self._game.get("waiting") or draft["match_id"] != self._game["match_id"]:
            return
        before, me = self._draft, self._draft.get("hero") or self._who()
        if not before:
            self._draft_since = time.monotonic()
        # You were there, and now somebody new stands there instead: that was your swap.
        newest = self._game.get("newest_hero", "")
        if self._swapped and me != self._swapped and me in draft["friends"]:
            self._swapped = ""  # a teammate's swap, not yours
        if before.get("hero") and not draft["hero"] and newest in draft["friends"] and newest not in before["friends"]:
            self._swapped, draft = newest, dict(draft, hero=newest)
        if not draft["hero"]:
            draft["hero"] = before.get("hero", "")
        # A face read once stays known for the whole wait: the other team's swaps are not shown.
        draft["foes"] = list(dict.fromkeys(before.get("foes", []) + draft["foes"]))[:6]
        draft["is_draft"] = draft["is_draft"] or before.get("is_draft", False)
        if draft == before and self._advice:
            return
        self._draft = draft
        self._advise_swap()
        self.ranked.isHidden() or self._show_ranked()

    def _advise_swap(self):
        """Says it once, and again only when somebody took that hero or a clearly better one turns up."""
        draft = self._draft
        is_ranked = draft["is_draft"] or self._listed_match.get("game_mode") == "Ranked"
        if not is_ranked or self._swapped or self._is_locked() or not broker_switches.on("ranked"):
            return
        waited = time.monotonic() - self._draft_since
        if len(draft["foes"]) < ENOUGH_FOES and waited < PATIENCE_S or waited > DRAFT_S:
            return
        me, mine, last = draft["hero"] or self._who(), self.shelf.unlocked(), self._advice
        if not mine:
            if last is None:
                self._advice = False
                self.toast.show_insight("RANKED", "I can't see your heroes. Point them out in my shop.")
            return
        advice = advise(self.odds, me, draft["friends"], draft["foes"], mine)
        if not advice:
            return
        if last:
            is_gone = last.hero in {*draft["friends"], *draft["foes"]}
            is_better = advice.hero and advice.hero != last.hero and advice.worth > last.worth + BETTER_BY
            if not is_gone and not is_better:
                return
        self._advice = advice
        self._say_swap(advice, me)

    def _answer_swap(self, note: str) -> bool:
        """"Should I swap?", also with names: "switch to Haze?", "they have Abrams and Seven, should I swap?"."""
        if not self.odds.names or not SWAP_ASK.search(note) or ITS_LANE.search(note) or SHOP_ITEM_PATTERN.search(note):
            return False
        named = [name for name in _parse_hero_names(note)[0] if self.odds.knows(name)]
        is_swap = re.search(r"\b(?:hero|heroes|character|ranked|queue)\b", note, re.IGNORECASE)
        if not (named or is_swap or re.search(r"\b(?:swap|switch|change)\b(?: now)?\W*$", note, re.IGNORECASE)):
            return False  # "should I switch to a better chair"
        self._stop_thinking()
        if not broker_switches.on("ranked"):
            self.toast.show_insight("THE BROKER", "I can do that. Switch on Ranked under House rules.")
            return True
        me, friends, foes = self._lineup()
        mine, title = self.shelf.unlocked(), "RANKED • ONE SWAP"
        wanted = re.search(r"\b(?:to|for)\s+(?:the\s+)?(.+)$", note, re.IGNORECASE)
        wanted = [name for name in _parse_hero_names(wanted.group(1))[0] if name in named][:1] if wanted else []
        if self._teams.get("match_state") == "IN_PROGRESS" and not self.demo:
            self.toast.show_insight("THE BROKER", "Too late. The doors are shut, so play what you have.")
        elif not mine:
            self.toast.show_insight("THE BROKER", "I can't see your heroes. Point them out in my shop.")
        elif self.back_room.mood() == "enemy":
            self._say_orders("HOSTILE", ["Pick your own hero."], self.back_room.manners.on_temper("sneer"))
        elif not (me and (self._can_swap() or named)) or re.search(r"\bqueue\b", note, re.IGNORECASE):
            three = self.shelf.best_three()
            self._say_orders("RANKED", [f"Queue with {' and '.join(filter(None, (', '.join(three[:-1]), three[-1])))}."])
        elif wanted and not self.shelf.has(wanted[0]):
            missing = UNLOCK_POINTS - self.shelf.points.get(wanted[0], 0)
            self._say_orders(title, [f"{wanted[0]} isn't unlocked. {missing} points to go." if missing > 0 else f"{wanted[0]} isn't yours yet."])
        elif wanted and wanted[0] in {*friends, *foes}:
            self._say_orders(title, [f"{wanted[0]} is taken."])
        elif wanted:
            advice = advise(self.odds, me, friends, foes, {wanted[0]: mine[wanted[0]], me: mine.get(me, 0)})
            is_good = bool(advice and advice.hero)
            self._say_orders(title, [f"Yes. Swap to {wanted[0]}." if is_good else f"No. Stay on {me}."], self._why_swap(advice) if advice else "")
        else:
            if named and not foes:
                off = re.search(r"\bfrom\s+(.+)$", note, re.IGNORECASE)
                foes = [name for name in named if name != me and not (off and name in _parse_hero_names(off.group(1))[0])]
            advice = advise(self.odds, me, friends, foes, mine)
            if not advice:
                return False
            self._say_swap(advice, me)
        return True

    # --- House rules ---

    def open_rules(self):
        self.asks.hide()
        self.counter.hide()
        self.ranked.hide()
        self._put_back()
        self.rules.show()
        self._show_words_state()
        self._rules_timer.start(1000)
        self.rules.layout().activate()
        self._refresh_street()

    def _try_volume(self):
        """Saved when you let go, and he lets you hear it."""
        broker_switches.set_volume(self.volume.value, keep=not self.demo)
        broker_sound.VOICE.say("How is that?")

    def _show_season(self):
        self.season_btn.setText({"date": "Season: auto", "off": "Season: none"}.get(broker_switches.season(), f"Season: {broker_switches.season()}"))

    def _next_season(self):
        seasons = broker_switches.SEASONS
        broker_switches.pick_season(seasons[(seasons.index(broker_switches.season()) + 1) % len(seasons)], keep=not self.demo)
        self._show_season()
        style.MOTION.refresh()
        for button in self.panel.findChildren(QPushButton):
            button.update()

    def _show_asked_for(self):
        """The buttons of the two parts that are off at first."""
        self.goods_btn.setVisible(is_open())
        self._name_goods_button()
        self.ranked_btn.setVisible(bool(self.odds.names) and broker_switches.on("ranked"))

    def _on_switch(self, key: str, is_on: bool):
        """Counts from now on, also in the middle of a match. The demo forgets it afterwards."""
        if key == "souls" and not is_on and is_open():
            why = self.back_room.goods.close()
            if why:  # switching it off is no way out
                self.switches[key].setChecked(True)
                self.toast.show_insight("THE BROKER", why)
                return
        broker_switches.turn(key, is_on, keep=not self.demo)
        if key == "souls":
            if is_on and self.back_room.match_id:
                self.back_room.goods.start(self.back_room.match_id)
            self._dress()
            self._stash_changed(self.back_room.stash())
        if key == "ranked" and not is_on:
            self._draft, self._advice = {}, None
        self._show_asked_for()
        if key == "past_builds" and is_on:
            self._learn_habits()
        if key in ("past_builds", "ranked") and is_on:
            self._count_unlocked()
        if key == "own_words" and not is_on:
            self._stop_thinking()
            self.tongue.rest()
        if key == "match_talk" and not is_on and self._teams:
            self._stop_thinking()
            self.tongue.rest()
        self._set_motion()
        self._show_words_state()

    def _show_words_state(self):
        """The line above the switches: normally a question, but when he is short of words it says why."""
        state = self.tongue.state if not self.demo and broker_switches.on("own_words") else ""
        can_fix = LAUNCHER.exists() and state == "missing"
        says = {
            "missing": "Written lines only. Click to fix that." if can_fix else "Written lines only. My model is missing.",
            "asleep": "Written lines only. My model won't start.",
        }.get(state, "What do I do for you?")
        self.rules_label.setText(says)
        self.rules_label.setToolTip("Click to set it up" if can_fix else "")
        self.rules_label.setCursor(Qt.CursorShape.PointingHandCursor if can_fix else Qt.CursorShape.ArrowCursor)

    def _open_launcher(self):
        """A click on "Written lines only" opens the window that installs what is missing."""
        if self.demo or self.tongue.state != "missing" or not LAUNCHER.exists():
            return
        try:
            subprocess.Popen([sys.executable, *subprocess._args_from_interpreter_flags(), str(LAUNCHER), "--setup"], cwd=str(LAUNCHER.parent))
        except OSError as e:
            print(f"[overlay] The launcher did not open: {e!r}", flush=True)

    def take_offer(self, number: int):
        """One click on the counter. Each deal checks Souls and Heat again before it charges."""
        if number < len(self._offers) and self._offers[number]["key"] == "smooth":
            made_up = self.back_room.make_up("bribe")
            if made_up:
                self._stash_changed(made_up[1])
                self.toast.show_insight("THE BROKER", made_up[0])
            self.open_counter()
            return
        if number >= len(self._offers) or not self._teams:
            self.close_counter()
            return
        offer, room = self._offers[number], self.back_room
        if offer["key"] == "job":
            title, orders = room.take_job(offer["item"])
        elif offer["key"] == "bet":
            title, orders, stash = room.place_bet()
            self._stash_changed(stash)
        else:
            title, orders, stash = room.buy_dirt(offer["foe"], self._hero, self._owned, self._clock())
            self._stash_changed(stash)
        self._say_orders(title, orders)
        self.open_counter()

    # --- His shelf: papers, hats, safes, and the contract for your next match ---

    def _build_shelf(self):
        wide = self.panel.width() - PANEL_MARGIN * 2
        self.shelf_page = QWidget()
        page = QVBoxLayout(self.shelf_page)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(5)
        self.rank_label, self.ware_label = QLabel(""), QLabel("")
        for label, size, color in ((self.rank_label, 13, style.FADED), (self.ware_label, 14, style.CREAM)):
            label.setWordWrap(True)
            if label is self.rank_label:
                label.setTextFormat(_PlainText)  # the other one shows what a thing does in its own colour
            label.setStyleSheet(style.text_css(size, color))
            label.setFixedWidth(wide)
        self.work_btn = style.PaperButton("", size=14, seed=31)
        self.work_btn.setToolTip("What he asks of you every match, until you pick something else")
        self.work_btn.clicked.connect(self._next_work)
        self.tab_btn = style.PaperButton("", size=14, seed=32)
        self.tab_btn.clicked.connect(self._turn_shelf)
        self.rack = style.Rack(self._pick_ware)
        self.rack.setFixedWidth(wide)
        self.buy_btn = style.PaperButton("", size=15, seed=33)
        self.buy_btn.clicked.connect(self._buy_ware)
        leave = style.PaperButton("Done", style.LIME, style.INK, 15, seed=34)
        leave.clicked.connect(self.close_counter)
        rows = []
        for pair in ((self.work_btn, self.tab_btn), (self.buy_btn, leave)):
            row = QHBoxLayout()
            row.setSpacing(8)
            for button in pair:
                row.addWidget(button, 1)
            rows.append(row)
        page.addWidget(self.rank_label)
        page.addLayout(rows[0])
        page.addWidget(self.rack)
        page.addWidget(self.ware_label)
        page.addLayout(rows[1])
        self.shelf_page.hide()
        self._picked_ware, self._tab_now, self._shelf_says = "", "papers", ""
        self._told_asleep = ""  # the Ranked match in which he said that your curse sleeps
        self._asked_twice = ""  # the curse whose price you have read
        self._report: tuple = ()     # (title, what he said about your last contract, still to be told)
        self._work_busy = False
        self._worn: tuple = ()

    def _dress(self):
        """Hangs the paper and puts on the hat that belong there now: yours, or the one you are looking at."""
        goods, trying = self.back_room.goods, self._picked_ware
        goods.me = self._who()
        hero = goods.paper_for(self._who())
        tried = trying[6:] if trying.startswith("paper:") else ""
        hat = trying if trying in WARES and WARES[trying].kind == "hat" and not goods.owns(trying) else goods.book["hat"] if is_open() else ""
        worn = (hero, goods.is_signed(hero), "" if tried and tried == hero else tried, hat)
        self.ledge.show_pieces([x for x in WARES if goods.owns(x) and WARES[x].kind != "hat"] + goods.book["lifted"][-TROPHIES_SHOWN:] if is_open() else [])
        if worn != self._worn:
            self._worn = worn
            dress = broker_skins.DRESS
            dress.paper, dress.signed, dress.tried, dress.hat = worn
            style.MOTION.refresh()
            for widget in (self.pill_btn, self.header_pic, *self.panel.findChildren(QPushButton)):
                widget.update()

    def open_goods(self):
        self.asks.hide()
        self.counter.hide()
        self.rules.hide()
        self.ranked.hide()
        self._shelf_says = f"{self._report[0]}: {self._report[1]}" if self._report else ""
        self.shelf_page.show()
        self._show_shelf()

    def _put_back(self):
        """What you only looked at goes back on the shelf."""
        self.shelf_page.hide()
        self._picked_ware = self._asked_twice = ""
        self._dress()

    # which tab -> (the button that leads to it, what he says there)
    SHELF_TABS = {
        "papers": ("Hero papers", "Every hero has a paper, and no two do the same."), "shop": ("His shop", "Things for the shop, and for my head. Each one helps a little."),
        "cursed": ("Cursed", f"Free, all four. New ones every Monday. Lift {FOR_THE_PAPER} different ones, and the cursed paper is yours."),
        "ranked": ("For Ranked", "In Ranked I only pay when your team wins. No curses there."),
    }

    def _turn_shelf(self):
        tabs = list(self.SHELF_TABS)
        self._tab_now = tabs[(tabs.index(self._tab_now) + 1) % len(tabs)]
        self._picked_ware, self._shelf_says, self._asked_twice = "", "", ""
        self._dress()
        self._show_shelf()

    def _next_work(self):
        goods = self.back_room.goods
        in_ranked = goods.mode == "Ranked" or self._tab_now == "ranked"
        orders, now = (list(RANKED_WORK), goods.book["ranked_work"]) if in_ranked else (list(WORK), goods.book["work"])
        order = orders[(orders.index(now) + 1) % len(orders)]
        goods.pick_work(order)
        self._shelf_says = self._about_ranked(order) if in_ranked else f"{WORK[goods.book['work']][1]} {GOOD_PAY} if it's good, {GREAT_PAY} if it's great."
        self._picked_ware = ""
        self._dress()
        self._show_shelf()

    def _pick_ware(self, key: str):
        self._picked_ware, self._shelf_says, self._asked_twice = "" if key == self._picked_ware else key, "", ""
        self._dress()
        self._show_shelf()

    def _about_ware(self, key: str) -> str:
        """Its name, its price, what it is and what it does."""
        if key in RANKED_WORK:
            return self._about_ranked(key)
        room, ware = self.back_room, self.back_room.goods.ware(key)
        if key in PACTS:
            return " ".join(filter(None, (room.curse_words(key) if room.why_not_sign(key) != "One curse at a time." else f"{PACTS[key].name}. {PACTS[key].says}", room.why_not_sign(key))))
        if room.goods.owns(key):
            return f"{ware.name}. {ware.says}{self._what_it_does(ware)}"
        return f"{ware.name}, {room.cost(key)}. {ware.says}{self._what_it_does(ware)}"

    @staticmethod
    def _about_ranked(key: str) -> str:
        (name, says), (won, more) = RANKED_WORK[key], RANKED_PAYS[key]
        return f"{name}. {says} {won} for the win{f', {more} with the rest' if more > won else ''}. Lose, and it costs nothing."

    def _what_is_missing(self, key: str) -> str:
        """The small line on top: why this one is not for you yet, or how far you got with it. Else your rank."""
        room, goods = self.back_room, self.back_room.goods
        if key and not goods.owns(key) and room.why_not(key):
            return room.why_not(key)
        if key.startswith("paper:") and key != f"paper:{CURSE}" and goods.owns(key):
            done = goods.book["done"].get(key[6:], 0)
            return "Signed. No Souls buy that." if done >= SIGNED_AT else f"I sign it after {SIGNED_AT} contracts. You have {done}."
        return f"{RANKS[goods.rank()].name}. {goods.next_rank()}".strip()

    @staticmethod
    def _what_it_does(ware) -> str:
        return f'<br><span style="color:{style.SOUL}">{effect_words(ware.does)}</span>'

    def _show_shelf(self):
        room, goods, key = self.back_room, self.back_room.goods, self._picked_ware
        names = [*goods.heroes, CURSE] if goods.owns(f"paper:{CURSE}") else goods.heroes
        keys = {"papers": [f"paper:{name}" for name in names], "shop": list(WARES), "cursed": goods.on_offer(), "ranked": list(RANKED_WORK)}[self._tab_now]
        if self._tab_now == "cursed":
            self._show_curses(keys)
            return
        if self._tab_now == "ranked":
            self._show_ranked_work(keys)
            return
        up = {f"paper:{goods.paper_for(self._who())}", goods.book["hat"]}
        words = {x: goods.ware(x).name + (" • yours" if goods.owns(x) else f" • {room.cost(x)}") for x in keys}
        self.rack.show_wares(keys, {x for x in keys if goods.owns(x)}, {x for x in keys if not goods.missing(x)}, key, up, words)
        self._name_shelf_buttons()
        says = self._shelf_says or (self._about_ware(key) if key else self.SHELF_TABS[self._tab_now][1])
        self._say_on_shelf(self._what_is_missing(key), says)
        use = goods.use_words(key) if key and goods.owns(key) else ""
        self.buy_btn.setText(use if use else "It's yours" if key and goods.owns(key) else f"Buy for {room.cost(key)}" if key else "Buy")
        self.buy_btn.setEnabled(bool(use) or bool(key) and not room.why_not(key))
        self._fit_shelf()

    def _say_on_shelf(self, small: str, says: str):
        for label, text in ((self.rank_label, small), (self.ware_label, says)):
            label.setText(text)
            label.setMinimumHeight(0)  # else a label never gets shorter again
            label.setFixedHeight(label.heightForWidth(label.width()))

    def _fit_shelf(self):
        self.shelf_page.layout().activate()
        self.shelf_page.updateGeometry()
        self._refresh_street()

    def _show_ranked_work(self, keys: list[str]):
        """What he asks of you in Ranked: all three are paid only when your team wins."""
        goods, key = self.back_room.goods, self._picked_ware
        mine = goods.book["ranked_work"]
        self.rack.show_wares(keys, {mine}, set(keys), key, {mine}, {x: RANKED_WORK[x][0] + (" • yours" if x == mine else "") for x in keys})
        self._name_shelf_buttons()
        small = f"{PACTS[goods.book['pact']['key']].name} sleeps in Ranked. Nothing won, nothing lost." if goods.book["pact"] else "Five people are counting on you."
        self._say_on_shelf(small, self._shelf_says or (self._about_ranked(key) if key else self.SHELF_TABS["ranked"][1]))
        self.buy_btn.setText("Yours" if key == mine else "Take it")
        self.buy_btn.setEnabled(bool(key) and key != mine)
        self._fit_shelf()

    def _name_shelf_buttons(self):
        goods, tabs = self.back_room.goods, list(self.SHELF_TABS)
        self.tab_btn.setText(self.SHELF_TABS[tabs[(tabs.index(self._tab_now) + 1) % len(tabs)]][0])
        in_ranked = goods.mode == "Ranked" or self._tab_now == "ranked"
        self.work_btn.setText(f"Ranked: {RANKED_WORK[goods.book['ranked_work']][0]}" if in_ranked else f"Contract: {WORK[goods.book['work']][0]}")
        self.work_btn.setEnabled(in_ranked or not goods.is_caught("order"))  # then he picks it

    def _show_curses(self, keys: list[str]):
        room, goods, key = self.back_room, self.back_room.goods, self._picked_ware
        running, no = goods.book["pact"].get("key", ""), room.why_not_sign(key) if key else ""
        goods.looked()
        self._name_goods_button()
        words = {x: PACTS[x].name + (" • running" if x == running else " • lifted" if x in goods.book["lifted"] else "") for x in keys}
        self.rack.show_wares(keys, set(goods.book["lifted"]) | {running}, set() if running else set(keys), key, {running}, words)
        self._name_shelf_buttons()
        about = goods.pact_words() if running and key in ("", running) else self._about_ware(key) if key else self.SHELF_TABS["cursed"][1]
        owes = -int(room.stash().get("souls", 0))
        days, lifted = days_left(date.today()), len(goods.book["lifted"])
        new = "New ones tomorrow." if days == 1 else f"New ones in {days} days."
        goal = len(PACTS) if goods.owns(f"paper:{CURSE}") else FOR_THE_PAPER
        self._say_on_shelf(f"You owe {owes}. Every contract wipes some." if owes > 0 else f"{new} Lifted: {lifted} of {goal}.", self._shelf_says or about)
        can_cash = running == "ferry_coin" and key in ("", running) and not room.goods.why_not_cash()
        self.buy_btn.setText(f"Take the {goods.book['pact']['pot']}" if can_cash else "Running" if key and key == running else "Sign in blood" if key and key == self._asked_twice else "Sign")
        self.buy_btn.setEnabled(can_cash or bool(key) and not no)
        self._fit_shelf()

    def _name_goods_button(self):
        self.goods_btn.setText("Shelf • new" if self.back_room.goods.are_new() else "Shelf")

    def _sign_curse(self, key: str):
        """The first click shows once more what it costs, the second one signs."""
        room = self.back_room
        if room.why_not_sign(key):
            self._asked_twice = ""
        elif self._asked_twice != key:
            self._asked_twice, self._shelf_says = key, room.sure_words(key)
        else:
            self._asked_twice, self._shelf_says = "", room.sign(key)
            self._stash_changed(room.stash())  # some pay you for signing

    def _buy_ware(self):
        room, key = self.back_room, self._picked_ware
        if self._tab_now == "cursed" and not key and room.goods.runs("ferry_coin"):
            key = "ferry_coin"
        if not key or self._is_locked():
            return
        if self._intel_busy:  # that sale is about to write the same Souls
            self._shelf_says = "One moment. Still counting your last one."
        elif key in RANKED_WORK:
            room.goods.pick_work(key)
        elif key == "ferry_coin" and room.goods.runs(key):
            self._shelf_says, stash = room.cash()
            self._stash_changed(stash)
        elif key in PACTS:
            self._sign_curse(key)
        elif room.goods.owns(key):
            room.goods.use(key)
            self._shelf_says = ""
        else:
            self._shelf_says, stash = room.buy(key)
            self._stash_changed(stash)
        self._dress()
        self._show_shelf()

    def _settle_work(self, waits=(0,)):
        """Looks up the matches you had a contract in, in the public history. One lookup at a time."""
        goods, account = self.back_room.goods, self.steam32_id
        goods.drop_old_work()
        ids = {p["match_id"] for p in goods.book["pending"]}
        limit = 50 if goods.book["pact"] else 10  # playing on does not push a bad match off the list
        if self.demo or not ids or not account or self._work_busy or not is_open():
            return
        self._work_busy = True

        def _worker():
            try:
                for wait in waits:
                    time.sleep(wait)
                    found = [m for m in get_steam_match_history(account, limit=limit) if isinstance(m, dict)]
                    for match in sorted(found, key=lambda m: str(m.get("match_id")).zfill(20)):  # the oldest first: a curse counts in order
                        if str(match.get("match_id")) in ids:
                            ids.discard(str(match["match_id"]))
                            self.bridge.work_found.emit(match, load_hero_id_map().get(match.get("hero_id"), ""))
                    if not ids:
                        return
            except Exception as e:
                print(f"[overlay] Looking up your contract failed: {e!r}", flush=True)
            finally:
                self._work_busy = False

        threading.Thread(target=_worker, daemon=True).start()

    def _on_work_found(self, match: dict, hero: str):
        if self._is_locked() or self._intel_busy:
            return  # it stays on his list, and he looks again after the next match
        done = self.back_room.settle_work(match, hero)
        if not done:
            return
        title, says, stash = done
        self._report = (title, says, True)
        self._stash_changed(stash)
        self._dress()
        if not self._teams and not self._is_busy():
            self._tell_report()

    def _tell_report(self):
        title, says, _ = self._report
        self._report = (title, says, False)
        self.toast.show_insight(title, says, 9000)

    def _deal_by_word(self, wanted: str, foe: str = ""):
        """A deal asked for in words, with the panel closed: "bet on me", "dirt on Haze", "any deals?"."""
        room = self.back_room
        if not self._teams:
            self._say_orders("THE BROKER", [room.counter_line(False)])
        elif wanted == "dirt":
            title, orders, stash = room.buy_dirt(foe, self._hero, self._owned, self._clock())
            self._stash_changed(stash)
            self._say_orders(title, orders, self._remark("aside", foe))
        elif wanted == "bet":
            offer = next((o for o in self._look_at_offers() if o["key"] == "bet"), None)
            if offer and offer["open"]:
                title, orders, stash = room.place_bet()
                self._stash_changed(stash)
                self._say_orders(title, orders)
            else:
                self._say_orders("THE BET", [offer["label"] if offer else "No bets on this one."])
        else:
            labels = [offer["label"] for offer in self._look_at_offers() if offer["open"]]
            self._say_orders("ON THE COUNTER", labels[:2] or [room.counter_line(True)])

    def _leave_match(self, match_id: str):
        """Whatever was open in this match is settled, once."""
        self.strip.stop()
        self.back_room.goods.mode = ""
        self._stash_changed(self.back_room.match_over())
        self.back_room.new_match("")
        self._picked = []
        self.close_counter()
        self._settle_bet(match_id)
        self._settle_work(BET_WAITS_S)

    def _settle_bet(self, match_id: str = ""):
        """Looks the result up in the public match history. A bet from an earlier evening too."""
        bet = self.back_room.book["bet"]
        if self.demo or not bet or (match_id and bet["match_id"] != match_id):
            return
        wanted, account = bet["match_id"], self.steam32_id
        waits = BET_WAITS_S if match_id else (0,)
        too_old = time.time() - bet["at"] > LOST_BET_S

        def _worker():
            for wait in waits:
                time.sleep(wait)
                for match in get_steam_match_history(account, limit=10) if account else []:
                    if isinstance(match, dict) and str(match.get("match_id")) == wanted:
                        winner, team = match.get("match_result"), match.get("player_team")
                        if winner in (0, 1) and team in (0, 1):
                            self.bridge.bet_settled.emit(wanted, int(winner == team))
                            return
            if match_id or too_old:
                self.bridge.bet_settled.emit(wanted, -1)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_bet_settled(self, match_id: str, result: int):
        settled = self.back_room.settle_bet(match_id, None if result < 0 else bool(result))
        if settled:
            line, stash = settled
            self._stash_changed(stash)
            if not self.matchup_card.isVisible() and not (self.toast.isVisible() and self.toast.is_showing_orders):
                self.toast.show_insight("THE BET", line)

    # --- Intel ---

    def tap_intel(self, tag: str):
        if not self._picked:
            return
        self._sell_tap(self._picked[-1], tag)

    def tell_rift(self, won: bool):
        number = self._rift_to_ask()
        if number is not None:
            self._asked_rift = number
            self._stash_changed(self.back_room.rift_result(number, won, self._is_live()))
            self._say_orders(f"+{self.back_room.got} SOULS" if self.back_room.got else "THE RIFT", ["Good. We take the next one too." if won else "Then the next one's ours."])
        self._refresh_street()

    def start_match_clock(self, initial_elapsed: int = 0):
        self._clock_cancel.set()
        self._clock_cancel = threading.Event()
        cancel_evt = self._clock_cancel
        self._clock_zero, self._clock_held = time.time() - max(0, int(initial_elapsed)), None

        def _clock_worker():
            now = max(0, int(initial_elapsed))
            for target_sec, title, msg in MATCH_CALLS:
                if target_sec < now - 2:
                    continue
                while True:  # looks at the clock every second, because a pause can hold it at any time
                    now = None if cancel_evt.is_set() else self._clock()
                    if now is None:
                        return
                    if now >= target_sec:
                        break
                    if cancel_evt.wait(min(1.0, target_sec - now)):
                        return
                if now - target_sec > 20:
                    continue  # the clock was set ahead, and this is over
                if msg is None:
                    if broker_switches.on("fights"):
                        self.bridge.fight_call_due.emit(title, target_sec)
                elif broker_switches.on("timers"):
                    self.bridge.trigger_toast.emit(title, msg)

        threading.Thread(target=_clock_worker, daemon=True).start()

    def save_quick_note(self):
        """The talk line in the panel. What he could not place stays in it, so it can be fixed."""
        if self.hear(self.note_input.text()):
            self.note_input.clear()

    def hear_spoken(self, text: str):
        """From the microphone, which may have misheard: that never costs you more than an hour."""
        self.hear(text, spoken=True)

    def _meet(self):
        """Another hero or another match is another talk. Costs nothing when it is still the same one."""
        match = str(self._game.get("match_id") or "") if self._game.get("phase") in MATCH_PHASES else ""
        if self.tongue.meet(self._who(), match):
            self._gentle_left = 0

    def hear(self, text: str, spoken: bool = False) -> bool:
        """What you say to him, typed or spoken: see _hear. Whatever he does with it, he remembers that you said it."""
        note = " ".join(str(text).split())[:600]
        if not note or IN_TROUBLE.search(note) or self._is_locked():
            return self._hear(note, spoken)
        self._meet()
        if FORGET.search(note):
            self._stop_thinking()
            self.tongue.talks.forget()
            self.tongue.change_tone()
            self._chat("THE BROKER", "What talks? Never met you.")
            return True
        if self._thinking and not self._thinking[4]:  # you said more before he could answer
            self.tongue.remember(self._thinking[1], "", self._talked_as)
            self._thinking = (*self._thinking[:1], "", *self._thinking[2:])
        said, shown = self.tongue.said[-1:], self.toast._shown_at
        dealt_with = self._hear(note, spoken)
        if dealt_with and not self._thinking and self.tongue.said[-1:] == said and self.toast._shown_at != shown and not (said and self.toast._said[1] == said[0][1]):
            self.tongue.remember(note, _in_short(self.toast._said[1]), self._tone())
        return dealt_with

    def _names_in(self, note: str) -> list[str]:
        """The heroes you mean. "The warden had a glass eye" is a story about a jail, unless Warden is in this match or you ask about him."""
        names = _parse_hero_names(note)[0]
        if not names or "?" in note or ABOUT_SOMEBODY.search(note) or HOW_TO_BEAT.search(note) or read_tag(note):
            return names
        here = {*self._allies(), *self._enemies(), self._hero}
        return [name for name in names if name in here or not re.search(rf"\b(?:an?|the|my|his|her|your|our|their|that|this|some) (?:\w+ )?{re.escape(name.lower())}s?\b", note)]

    def _goes_on(self, note: str) -> bool:
        """The story goes on, and it only sounds like business: "okay deal" after you two haggled, "how many shoes did I buy", "where should he go"."""
        if _parse_hero_names(note)[0] or self.judge.named(note) or re.search(r"\b(?:souls?|heat|lanes?|items?)\b", note, re.IGNORECASE):
            return False
        return bool(
            re.search(r"\bdeal\b", note, re.IGNORECASE) and len(note.split()) < 5 and not re.search(r"\?|\b(?:any|no|what|new|make)\b", note, re.IGNORECASE) and haggles(". ".join(you for you, *_ in self.tongue.said[-4:]))
            or re.search(r"\b(?:where|what|when|how|who) (?:should|would|could|can) (?:he|she|it)\b", note, re.IGNORECASE)
            or re.search(r"\bat (?:dawn|noon|midnight|sunset)\b|\b(?:on|until|next|this) (?:mon|tues|wednes|thurs|fri|satur|sun)day\b", note, re.IGNORECASE)
            or re.search(r"\b(?:did (?:i|we)|do (?:i|we) (?:still|owe)|(?:does|did|is|was) (?:he|she|it|his|her|they))\b", note, re.IGNORECASE) and self.tongue.told_me(note)
            or _about_a_thing(note) and re.search(r"\b(?:who|what|where|when|how many)(?:'s| is| was| were| did) (?:my|the|in)\b", note, re.IGNORECASE) and self.tongue.told_me(note))

    def _tone(self) -> str:
        mood = self.back_room.mood()
        return {"regular": "friend"}.get(mood, mood)

    def _hear(self, text: str, spoken: bool = False) -> bool:
        """
        One line of plain words, typed or spoken: a question gets an answer, anything else is intel for
        sale. UI thread only. Works with the panel closed and never takes the keyboard from the game.
        Returns True once he has dealt with it, False if he could not or is still busy with the last one.
        """
        note = " ".join(str(text).split())[:600]
        if not note:
            return False
        if IN_TROUBLE.search(note):
            self._stop_thinking()
            self.matchup_card.dismiss()
            self.toast.show_insight("THE BROKER", IN_TROUBLE_SAYS, 20000, [IN_TROUBLE_WHERE])
            return True
        if self._is_locked():
            self._stop_thinking()
            return self._say_locked()
        if self._intel_busy:  # the box is locked meanwhile, so you said this one out loud
            self._heard_next = note
            return True
        room = self.back_room
        room.me, self._was_spoken = self._who(), spoken
        if self._feel(note):
            return True
        if REAL_SORROW.search(note) and not _parse_hero_names(note)[0] and not (self._teams and re.search(r"\bfriend\b", note, re.IGNORECASE)):
            return self._talk(note, "")  # before "I got fired" is taken for news of a fight
        if self.tongue.said and self._goes_on(note):
            return self._talk(note, room.manners.improvise(note))
        answer = ""
        if self._teams or self.demo:  # "skip Decay" is "skip it" while Decay is what he named
            named, named_at = self._named
            named = named if time.monotonic() - named_at < NAMED_S and named not in self._owned else ""
            about = re.sub("|".join(re.escape(x) for x in {named, self._offered} if x) or r"(?!)", "it", note, flags=re.IGNORECASE)
            answer = self.judge.about_the_buy(about)
            if named and self._offered and self._offered.lower() in note.lower():
                named = ""  # you said which one
        if answer and (named or self._offered is not None) and (self.judge.topic() or note.lower().startswith("skip")):
            self.answer_buy(answer == "have", named)
            return True
        if self._tells_side(note):
            return True
        if self._name_a_place(note):
            return True
        if self._answer_swap(note):
            return True
        if self._answer_plan(note, room.plan_of(note)):
            return True
        if self._answer_plainly(room.plain_ask(note), note):
            return True
        # "How do I deal with healing" is no deal, and "healing reduction" is a shopping list.
        if not ELSEWHERE.search(note):
            note = re.sub(r"\b[Dd]eal(?:ing)? with\b(?! (?:my|this|people|stress|life|being|a|losing)\b)", "counter", note)
        note = re.sub(r"\banti-?\s?heal\w*|\bheal\w* reduction\b", "a counter to healing", note, flags=re.IGNORECASE)
        lost = broker_live.gone_from(note)
        if lost and re.search(r"\?|\b(?:buy|get|good|worth|should|need|best|use)\b", note, re.IGNORECASE):
            self._stop_thinking()
            self.toast.show_insight("THE BROKER", f"The shop doesn't carry {lost} any more.")
            return True
        if self._judge_item(note):
            return True
        if room.manners.exact(note):
            return self._talk(note, "")  # "what's 7+5" is two words, and no hero
        names = self._names_in(note)
        if not names and _parse_hero_names(note)[0]:
            return self._talk(note, room.manners.improvise(note))
        others = [name for name in names if not self._is_yours(name, note)] if self._teams else names
        if others:
            self._spoke_of = (others[0], time.monotonic())
        elif names:
            self._spoke_of = (names[0], time.monotonic())
        intent, rest = room.understand(note)
        if others and len(others) < len(names) and intent in ("ask", "tap", "dirt", "gossip"):
            rest = [x for x in rest if x not in names or x in others] or others[:1]  # "Haze got my Dynamo" is about Haze
        answer = self._in_character(note, intent, rest)
        if answer:
            return self._talk(note, answer, self._your_title())
        if names and not others and intent in ("intel", "ask", "tap", "dirt"):
            return self._about_yours(note, names, intent)
        if not (self._teams or self.demo):
            if intent == "ask" and len(rest) == 1 and len(note.split()) > 2 and (ABOUT_SOMEBODY.search(note) or is_chat(note) and not HOW_TO_BEAT.search(note)):
                intent = "gossip"  # with no match on, "tell me about Warden" wants the man and not his counters
            elif (intent in ("ask", "deal") and not rest or intent == "say" and room.said == "lost") and self.tongue.recent() and not ABOUT_THE_SHOP.search(note):
                return self._talk(note, room.manners.improvise(note))  # you two were talking, and there is nothing to fight
        if intent != "intel":
            if intent == "say" and room.said in ("hello", "thanks"):
                return self._talk(note, rest[0])
            if self._is_small_talk(note, intent, rest):
                return self._talk(note, room.manners.improvise(note))
            if intent == "say" and room.said == "lost":
                self.matchup_card.dismiss()
                self.show_matchup_card(None)  # "should I go in?" gets his orders, not a joke
                return True
            if intent == "say":
                self.toast.show_insight("THE BROKER", rest[0])
            elif intent == "gossip":
                line = self._remark("known", *rest)
                if line or not rest:
                    return self._talk(note, line or room.manners.improvise(note), known=bool(line and rest))  # "tell me a story"
                elif names and not others:
                    return self._about_yours(note, names, intent)
                else:
                    self.matchup_card.dismiss()
                    self.show_matchup_card(rest or None)
            elif intent == "ask":
                self.matchup_card.dismiss()  # asking by name always starts at the short answer
                self.show_matchup_card(rest or None)
            elif intent == "deal" and self.is_expanded:
                self.open_counter()
            elif intent in ("deal", "dirt", "bet"):
                self._deal_by_word(intent, *rest)
            elif intent == "tap" and self._smells(note, rest[0]):
                return True
            elif intent == "tap":
                self._picked = [rest[0]] if self.is_expanded and rest[0] in self._enemies() else self._picked
                self._sell_tap(*rest)
            elif self._teams.get("game_mode") in self.NO_TIMER_MODES:
                self.toast.show_insight("THE BROKER", "No Rift or Mid-Boss here, kid.")
            else:
                self._say_fight_call(call_order(self._clock())[0] if intent == "fight" else intent, self._clock())
            return True

        verdict = _validate_intel(note)
        if verdict[0] and others and verdict[2] not in others and verdict[2] != MAP_SUBJECT:
            verdict = (True, verdict[1], others[0])
        if verdict[0] and not (self._teams or self.demo or read_tag(note)) and HEARSAY.search(note):
            return self._talk(note, room.manners.improvise(note))  # "Abrams told me a joke" is worth a laugh, not Souls
        if verdict[0] and self._smells(note, verdict[2]):
            return True
        if verdict[1] == "no_hero" and self._picked:
            note = f"{self._picked[-1]} {note}"  # "keeps diving me", said about the face you picked
            verdict = _validate_intel(note)
        if verdict[1] == "junk" and len(note.split()) >= 3 or verdict[1] == "brother" and self._may_think():
            return self._talk(note, room.manners.improvise(note))
        # He asks again instead of fining you for a note he cannot place. Anything else is just talk.
        if verdict[1] in ("too_short", "no_hero"):
            if re.search(r"\bwhat (?:do|should|can|would) (?:i|we|you) (?:buy|get|build)\b", note, re.IGNORECASE):
                self.matchup_card.dismiss()
                self.show_matchup_card(None)
                return True
            if self._answer_plan(note, {"got_me": "who_got_you", "got_them": "you_got", "roams": "missing"}.get("" if is_story(note) else read_tag(note), "")):
                return True  # "he killed me again": he asks who it was, and says what helps meanwhile
            if read_tag(note) and not room.manners.is_about_something(note):
                return self._talk(note, room.say("unclear")) and self._may_think()
            is_yours = re.search(r"\b(?:i|i'?m|im|we|we'?re)\b", note, re.IGNORECASE)  # not "my teammates flame me"
            if is_yours and is_about_the_match(note) and not room.manners.is_about_something(note) and self._answer_plan(note, "any"):
                return True
            return self._talk(note, room.manners.improvise(note))
        if verdict[0] and room.heard_before(note):
            self.toast.show_insight("THE BROKER", room.say("heard"))
            return True
        # The local model can take up to 20s, so it never runs on the UI thread, and never during a match. One
        # sale at a time: two at once would overwrite each other's Souls in broker_stash.json.
        self._intel_busy = True
        self._selling = (note, verdict)
        self.note_input.setEnabled(False)
        self.log_btn.setEnabled(False)
        # In a match he pays at once. The answer is an order, or a word about your kill from the talk you two have.
        chatty = self._may_think() and not (self._teams and verdict[0])
        practice = room.stash() if self.demo else None
        about = "" if verdict[2] == MAP_SUBJECT else verdict[2]
        pay, why = room.goods.quote(about, room.worth(note) if about else MAP_NEWS, self._is_live(), int(room.stash().get("souls", 0)))
        self._paying, unpaid = (about, pay, why), room.say(why) if why else ""

        def _worker():
            try:
                reply, stash = submit_match_intel(note, chatty=chatty, stash=practice, pay=pay, unpaid=unpaid, about=verdict[2])
            except Exception as e:
                print(f"[overlay] Selling intel failed: {e!r}", flush=True)
                reply, stash = "Couldn't file that one. Try it again.", {}
            self.bridge.intel_result.emit(reply, stash)

        threading.Thread(target=_worker, daemon=True).start()
        return False  # the line stays in the box until he has paid for it

    def _tells_side(self, note: str) -> bool:
        """"He's on my team." He takes your word for it, and has no more orders against them."""
        if not self._teams or "?" in note or len(note.split()) > 12:
            return False
        names = _parse_hero_names(note)[0]
        name = names[0] if names else self._spoke_of[0] if time.monotonic() - self._spoke_of[1] < SPOKE_OF_S else ""
        low = " ".join(re.sub(r"[^\w\s']", " ", note.lower().replace("\u2019", "'")).split())
        for known in names:
            low = re.sub(rf"\b{re.escape(known.lower())}\b", "he", low)
        mine, theirs = ON_MY_SIDE.search(low), ON_THEIR_SIDE.search(low)
        if not (mine or theirs) or len(names) > 1 or name == self._hero and name:
            return False
        is_mine = not mine.group(1) if mine else bool(theirs.group(1))
        self._stop_thinking()
        self.matchup_card.dismiss()
        if not name:
            self.toast.show_insight("THE BROKER", "Who? Say the name.")
            return True
        was_mine = name in self._allies()
        self._told_side[name] = is_mine
        if is_mine:
            self.back_room.marks.pop(name, None)
            self._picked = [x for x in self._picked if x != name]
        says = (f"{name}'s yours. I knew that." if was_mine else f"My mistake. {name}'s yours.") if is_mine else f"Noted. {name}'s on the other side."
        self.toast.show_insight("THE BROKER", says)
        self.tongue.remember(note, says)
        if self.is_expanded:
            self._refresh_street()
        return True

    def _about_yours(self, note: str, names: list[str], intent: str) -> bool:
        """About you or a teammate: no counters, and no Souls, because that is no news of the enemy."""
        friend = next((name for name in names if name != self._hero), "")
        fights = bool(re.search(r"\b(?:against|versus|vs|beat|counter\w*|kill|stop|dodge)\b", note, re.IGNORECASE))
        if intent != "intel" and not friend or intent == "ask" and not fights and re.search(r"\b(?:buy|get|build|with|i do|i go)\b", note, re.IGNORECASE):
            self.matchup_card.dismiss()
            self.show_matchup_card(None)  # "what do I do as Vyper?" gets his orders for your lane
            return True
        line = self._remark("known", friend) if friend and intent == "ask" and not fights else ""
        says = f"I know who you are, {self._hero}."
        if friend:
            lines = [x.format(name=friend) for x in YOURS_LINES]
            says = next((x for x in lines if self.back_room.manners.is_new(x)), random.choice(lines))
        if read_tag(note) or fights or not friend:
            self._stop_thinking()
            self.toast.show_insight(self._your_title(), says)
            self.tongue.remember(note, says)
            return True
        return self._talk(note, line or says, self._your_title(), known=bool(line))

    # --- His temper ---

    def _feel(self, note: str) -> bool:
        """Insults, threats and lies turn the Heat up, manners and Souls turn it down. True when that was his answer."""
        room = self.back_room
        why = room.why_the_heat(note)
        title = f"HEAT {room.heat()} OF {MAX_HEAT}" if why or room.mood() in ("customer", "enemy") else BOND_NAMES[room.bond_level() - 1]
        why = why or room.where_we_stand(note)
        if why and room.mood() in ("friend", "regular") and self._who() and re.search(r"\bthink (?:of|about) me\b", note, re.IGNORECASE):
            why = room.manners.line(self._who(), "who") or why  # what he makes of this hero, under what he feels for you
        if why:
            self._stop_thinking()
            self.matchup_card.dismiss()
            self.toast.show_insight(title, why)
            self.tongue.remember(note, why)
            return True
        kind = room.weigh(note)
        if not kind or kind == "mild" and room.plain_ask(note) == "hush" and self._teams:
            return False  # "shut up" in a match only means quiet
        if kind in SLIGHTS:
            says, stash, it_cost = room.take_offence(kind, said=note, spoken=self._was_spoken)
            self._show_temper(note, says, stash, "Heat went up, and you are offended." if it_cost else
                              "You let it pass this once, but it stung.")
            return True
        made_up = room.make_up(kind)
        if not made_up:
            return False
        says, stash = made_up
        self._show_temper(note, says, stash)  # a second line could only take it back
        return True

    def _smells(self, note: str, hero: str) -> bool:
        """News about a match that is not on, or a hero who is not in it. He pays nothing and gets warmer."""
        if self.demo:
            return False
        playing = None
        if self._teams:
            everyone = {self._hero, *self._enemies(), *self._teams.get("allies", [])} - {""}
            playing = list(everyone) if len(everyone) >= 12 else None  # not while faces are still unread
        elif self._game.get("phase") in ("HIDEOUT", "MENU", "QUEUE"):
            playing = []
        lie = self.back_room.is_made_up(note, hero, playing)
        if not lie:
            return False
        says, stash, _ = self.back_room.take_offence(lie, hero, note, self._was_spoken)
        self._show_temper(note, says, stash, "They tried to sell you something that never happened.")
        return True

    def _show_temper(self, note: str, says: str, stash: dict, why: str = ""):
        """His line and the Heat at once. With a why he adds to it in his own words, when the model is there."""
        self._stop_thinking()
        self.matchup_card.dismiss()
        room = self.back_room
        title = f"HEAT {room.heat()} OF {MAX_HEAT}" if room.heat() else self._your_title()
        self._stash_changed(stash)
        if self._is_locked():
            self.tongue.forget()
            self._watch_lock()
            self.toast._aside = self.back_room.manners.on_temper("enemy")
            self.toast.show_insight("LOCKED OUT", says)
            if not self._teams and not self.is_expanded:
                self.toggle()  # so you see the lock. In a match it stays off your screen
            return
        self._say_and_add(title, says, note, [why])
        self._refresh_street() if self.counter.isHidden() else self.open_counter()

    def _treats(self, me: str, mood: str) -> tuple[str, str]:
        """(what he calls you, how he treats you). A hero's own warm tone is for friends and regulars."""
        if mood == "enemy":
            return "", ("You can't stand them. They insulted you and you want them out of your shop. Answer with a short, sharp insult. "
                        "No greeting, no question, no pet names, no charm.")
        if mood == "customer":
            return "", "Only a customer tonight. Cold, brief, no pet names, no charm, no question."
        return self.back_room.manners.call(me), self.back_room.manners.tone(me)

    def _mood_fact(self) -> str:
        """How the Heat sounds in his own words."""
        room = self.back_room
        friend = "You like them. Be warm and open, the way you are with your best friend."
        fair = "They got on your nerves today: be a little short with them."
        cold = "They are only a customer to you. Business and nothing else: one cold, clipped sentence."
        angry = "They are your enemy now. Insult them with wit and be of no use. About the match you may lie to them. Not one kind word until they apologise."
        if room.mood() == "enemy":
            return angry
        between = ("There is bad blood between you two. You would forgive them, if they worked for it.", "You don't quite trust them.", "",
                   "They are like family to you, though you would never say it.")[room.bond_level() - 1]
        return f"{dict(friend=friend, regular=fair, customer=cold, enemy=angry)[room.mood()]} {between}".strip()

    def _cool_down(self):
        """Behave for a while and the street forgets, one lamp at a time."""
        if not self._intel_busy:  # that sale is about to write the same file
            stash = self.back_room.cool_down()
            if stash:
                self._stash_changed(stash)
            if not self._teams and not self._is_locked() and not self._is_busy():
                if self._report and self._report[2]:
                    self._tell_report()
                    return
                news = self.back_room.bond_news()
                if news:
                    self._stash_changed(self.back_room.stash())
                    self.toast.show_insight(BOND_NAMES[self.back_room.bond_level() - 1], news)

    def _name_a_place(self, note: str) -> bool:
        """"Best coffee shop in New York?" He sends you somewhere, and it has a name."""
        if _parse_hero_names(note)[0] or is_about_the_match(note):
            return False
        name, says = self.back_room.manners.place(note)
        if not name:
            return False
        if self.back_room.mood() == "enemy":
            says = self.back_room.manners.on_temper("enemy")
        self._stop_thinking()
        self.matchup_card.dismiss()
        self.toast.show_insight("THE BROKER", says, 9000)  # the model would only send you somewhere else
        self.tongue.remember(note, says)
        return True

    def _say_and_add(self, title: str, says: str, note: str, facts: list[str]):
        """His line at once. When the model is there, a remark in his own words comes under it."""
        room, me = self.back_room, self._who()
        self.toast.show_insight(title, says, 9000)
        self.tongue.remember(note, says)
        if self._may_think() and not self._teams and any(facts):
            turn = self.tongue.think(note, me, *self._treats(me, room.mood()), [
                f"You just answered them: {says}", *facts,
                "Add one more dry remark of your own to that. Name nobody and no other place. Don't repeat yourself.",
            ], lambda number, said: self.bridge.thought.emit(number, said), False, "some", {"regular": "friend"}.get(room.mood(), room.mood()), self._mood_fact())
            self._thinking = (turn, note, "", title, [says])

    def _tell_last_match(self):
        """"How did I do last game?" Only what the public match history says."""
        account = "" if self.demo else self.steam32_id

        def _worker():
            says = "Nobody's told me about it yet."
            try:
                found = [m for m in (get_steam_match_history(account, limit=5) if account else []) if isinstance(m, dict)]
                if found:
                    last = max(found, key=lambda m: m.get("start_time") or 0)
                    hero = load_hero_id_map().get(int(last["hero_id"]), "")
                    won = last["match_result"] == last["player_team"]
                    says = (
                        f"{'Won' if won else 'Lost'} it{f' on {hero}' if hero else ''}. "
                        + ", ".join(f"{n} {what}{'' if n == 1 else 's'}" for what, n in (
                            (what, int(last[f"player_{what}s"])) for what in ("kill", "death", "assist"))) + "."
                    )
            except (KeyError, TypeError, ValueError) as e:
                print(f"[overlay] The match history looked different than expected: {e!r}", flush=True)
            self.bridge.trigger_toast.emit("LAST I HEARD", says)

        threading.Thread(target=_worker, daemon=True).start()

    def _answer_plainly(self, wanted: str, note: str = "") -> bool:
        """Short match questions that name nobody: who to watch, what to level, where to go."""
        room = self.back_room
        if not wanted or not (self._teams or self.demo or wanted in ANYTIME):
            return False
        self._stop_thinking()
        if wanted == "hush":
            self._hush_until = time.monotonic() + HUSH_S
            self.matchup_card.dismiss()
            self.toast.show_insight("THE BROKER", f"Quiet for {HUSH_S // 60} minutes. Fights and timers only.")
        elif wanted == "again":
            if not self.toast.say_again():
                self.toast.show_insight("THE BROKER", room.say("lost"))
        elif wanted == "last":
            self._tell_last_match()
        elif wanted == "rules" and self.is_expanded:
            self.open_rules()
        elif wanted in ("goods", "curse") and self.is_expanded and is_open():
            self._tab_now = "cursed" if wanted == "curse" else self._tab_now
            self.open_goods()
        elif wanted in ("goods", "work", "cap", "wanted", "curse"):
            self.toast.show_insight("THE BROKER", room.on_his_trade(wanted, note), 9000)
            self.shelf_page.isHidden() or self._show_shelf()
        elif wanted == "ask":
            self.matchup_card.dismiss()
            self.show_matchup_card(room.dangerous()[:2] or None)
        elif wanted in ("fight", "rift", "mid", "urn"):
            if self._teams.get("game_mode") in self.NO_TIMER_MODES:
                self.toast.show_insight("THE BROKER", "No Rift or Mid-Boss here, kid.")
            else:
                self._say_fight_call(call_order(self._clock())[0] if wanted == "fight" else wanted, self._clock())
        elif wanted == "buffs":
            clock = self._clock()
            due = BUFFS_EVERY_S * (int(clock // BUFFS_EVERY_S) + 1) if clock is not None else 0
            says = f"Buffs at {due // 60}:00." if due else f"Every {BUFFS_EVERY_S // 60} minutes, on the bridges."
            self.toast.show_insight("THE BROKER", says)
        else:
            self.toast.show_insight("THE BROKER", room.purse() if wanted == "purse" else room.say(wanted))
        return True

    # --- What you are up to ---

    def _coming_up(self) -> str:
        """The next fight, when it is close or can start any moment. "" otherwise."""
        clock = self._clock()
        if clock is None or self._teams.get("game_mode") in self.NO_TIMER_MODES:
            return ""
        for first, last in RIFT_WINDOWS:
            if first <= clock < last:
                return f"Rift any moment, by {last // 60}:{last % 60:02d}. Stay close."
            if 0 < first - clock <= FIGHT_SOON_S:
                return f"Rift from {first // 60}:{first % 60:02d}. Stay close."
        return ""

    def _order_for(self, plan: str) -> str:
        """The one fact that matters most for what you are doing, "" when he knows none."""
        clock, foes = self._clock(), self._targets()
        advice = self._next_buy()
        item, cost = advice.get("item", ""), advice.get("cost", 0)
        buy = f"Next buy: {item}{f' ({cost})' if cost else ''}." if item else ""
        soon = self._coming_up()
        against = [order for foe in foes for order in answers_to(foe, self._hero, self._owned, clock, self.back_room.tired())[:2]]
        if plan in ("low", "wait", "back", "ack", "stamina", "they_low", "outnumbered", "missing", "you_got"):
            return ""  # one thing to do, and nothing next to it
        if plan in ("dead", "shop", "need"):
            options = [buy, *(x for x in against if "(" in x), soon]
        elif plan in ("farm", "push", "rotate", "ahead", "behind", "any"):
            options = [soon, buy, *against]
        else:
            options = [*against, soon]
        options = [x for x in options if x]
        fresh = [x for x in options if x != self._last_order] or options  # never the same one twice in a row
        self._last_order = fresh[0] if fresh else ""
        return self._last_order

    def _answer_plan(self, note: str, plan: str) -> bool:
        """
        "Going to farm": an order at once, from what is known about this match. His own words follow under
        it when the model is there, so they can never delay the order or change it.
        """
        if not plan or not (self._teams or self.demo):
            return False
        manners, is_mine = self.back_room.manners, re.search(r"\b(?:i|i'?m|im|i'?ll|my|we|we'?re|our|let'?s|gonna)\b", note, re.IGNORECASE)
        if self._picked and not is_mine and plan not in ("who_got_you", "you_got"):
            return False  # "pushing alone" is said about the face you picked
        if plan == "any" and (manners.is_about_something(note) or ELSEWHERE.search(note) or _about_a_thing(note)):
            return False  # "going to a party" is none of the match's business
        if plan in ("rift", "mid", "urn", "buffs"):
            return self._answer_plainly(plan)
        self._stop_thinking()
        self.matchup_card.dismiss()
        says, order = manners.on_plan(plan), self._order_for(plan)
        orders = [says, order] if order else [says]
        title = self._your_title()
        self._say_orders(title, orders, "", "plan")
        self.tongue.remember(note, re.sub(r"\s*\([^)]*\)", "", " ".join(orders)))
        if self._may_think() and self.back_room.mood() != "enemy":
            me = self._who()
            turn = self.tongue.think(note, me, manners.call(me), manners.tone(me), [
                IN_A_MATCH,
                f"You have already told them what to do: {' '.join(orders)}",
                "That is settled. Now you only send them off with a wry word, the way you would across the counter: "
                "\"I'll keep the lamp on.\" or \"Come back rich.\" You want them to win. Make up your own.",
                *manners.knows(me)[:2],
            ], lambda number, said: self.bridge.thought.emit(number, said), manner={"regular": "friend"}.get(self.back_room.mood(), self.back_room.mood()), mood=self._mood_fact())
            self._thinking = (turn, note, "", title, orders)
        return True

    # --- His own judgement ---

    def _judge_item(self, note: str) -> bool:
        """"Wouldn't Trophy Collector be better?" True when it was about an item and he has answered."""
        if _validate_intel(note)[1] in ("insult", "brother"):
            return False
        if read_tag(note) and (_parse_hero_names(note)[0] or read_tag(note) != "got_them") and not re.search(r"\?|\bwhat\b|\bshould i\b|\bhow do\b", note, re.IGNORECASE):
            return False  # "Haze killed me with Silencer" is intel
        first = self._targets()
        foes = first + [name for name in self._enemies() if name not in first]
        self.judge.spoken = self._was_spoken
        found = self.judge.answer(note, self._who(), foes, self._owned, self._clock())
        if not found:
            return False
        self._stop_thinking()
        self.matchup_card.dismiss()
        self._say_orders(self._your_title(), [found.order], found.aside, "buy")
        if found.item:
            self.judge.talked_about(found.item, found.rival, found.why, asked=True)
        if self._offered == "" and self.is_expanded:
            self._refresh_street()  # you skipped it or have it, so the panel names the next
        self.tongue.remember(note, f"{found.order} {found.aside}".strip())
        return True

    def _is_small_talk(self, note: str, intent: str, rest: list[str]) -> bool:
        """"What's the word in New York?" is for him. "What now?" and "any deals?" are business."""
        if rest and intent != "say":
            return False  # about a hero
        if intent in ("fight", "deal", "bet", "say") and ELSEWHERE.search(note):
            return True
        if intent not in ("ask", "gossip") and not (intent == "say" and self.back_room.said == "lost"):
            return False
        if not is_chat(note) or intent == "gossip" and re.search(r"\bstory\b", note, re.IGNORECASE):
            return False  # "tell me a story" is about you
        return not self._wants_orders(note)

    def _wants_orders(self, note: str) -> bool:
        """Mid match "should I go in?" wants orders. "Should I call my ex?" does not."""
        return bool(
            (self._teams or self.demo)
            and not (self.tongue.said and is_chat(note) and _about_a_thing(note))
            and re.search(r"\b(?:should|do|can|must|could) (?:i|we)\b|\b(?:where|when|how) (?:to|do)\b|\bare we\b", note, re.IGNORECASE)
            and not self.back_room.manners.is_about_something(note)
            and not re.search(r"\bshould (?:i|we) (?:wear|eat|drink|cook|name|call|say|tell|steal|rob|bring|trust|marry|kiss|sing|watch|read|listen)\b", note, re.IGNORECASE)
        )

    def _may_think(self) -> bool:
        """In a match he only thinks about what you say to him. Calls and timers never wait for the model."""
        return (
            not self.demo and broker_switches.on("own_words") and (not self._teams or broker_switches.on("match_talk"))
            and self.tongue.ready()
        )

    def get_ready_to_talk(self):
        """You opened the panel or hold the talk key: he loads the model now, so his answer comes quicker."""
        if not self.demo and broker_switches.on("own_words") and (not self._teams or broker_switches.on("match_talk")):
            self.tongue.manner = {"regular": "friend"}.get(self.back_room.mood(), self.back_room.mood())
            mood, me = self.back_room.mood(), self._who()
            self.tongue.before_me = (me, *self._treats(me, mood), self._mood_fact())
            self.tongue.warm()

    def _chat(self, title: str, says: str, duration_ms: int = 0):
        """What he says when you two talk. A call that the match clock just brought up stays until you have read it."""
        def _say():
            self.toast.show_insight(title, says, *([duration_ms] if duration_ms else []))

        if self._teams and self.toast.is_held():
            self._in_turn(_say)
        else:
            _say()

    def _talk(self, note: str, written: str, title: str = "THE BROKER", known: bool = False) -> bool:
        """
        He answers in his own words when the local model is there, else with his written line.
        known: that line is what he really knows about somebody, so you hear it before he starts to chat.
        """
        exact, mood = self.back_room.manners.exact(note), self.back_room.mood()
        heat_mood = mood
        now_s = time.monotonic()
        if REAL_SORROW.search(note):
            self._gentle_until, self._gentle_left = now_s + GENTLE_S, GENTLE_FOR
        elif self._teams and is_about_the_match(note):
            self._gentle_until = 0.0
        is_sad = now_s < self._gentle_until and self._gentle_left > 0  # no quarrel is worth being cruel about that, and "his name was Max" comes after it
        self._gentle_left -= is_sad
        if is_sad:
            mood, written = "friend" if mood in ("customer", "enemy") else mood, self.back_room.manners.on_temper("sorrow")
        if is_sad and not exact and REAL_SORROW.search(note):
            sorry = self.back_room.manners.comfort()
            if sorry:  # the small model may miss that it is sad, so the first thing he says is written
                self._stop_thinking()
                if self._talked_as != "gentle":
                    self.tongue.change_tone()
                self._talked_as = self.tongue.manner = "gentle"
                self._chat(title, sorry)
                self.tongue.remember(note, sorry)
                return True
        if mood in ("customer", "enemy") and not exact:
            written = self.back_room.manners.on_temper("business" if mood == "customer" else mood)
        if mood == "enemy" and not exact:
            title = "HOSTILE"
        told = self.tongue.told_me(note) if not exact and mood != "enemy" and not is_sad else ""
        written = told or written  # when his own words come too late, he still knows it
        item = self.judge.topic()
        if item and not self.judge.is_about_it(note):
            if len(note.split()) > 3:
                self.judge.moved_on()
            item = ""
        if not exact and mood in ("friend", "regular") and not is_sad:
            manners = self.back_room.manners
            world = self.tongue.kind_of(note) == "fact"
            sure = "" if told else written if known and manners.is_new(written) else manners.greeting(self._who(), note) or manners.joke(note) or manners.tale(note) or ("" if world else manners.own_story(self._who(), note)) or (
                manners.improvise(note, sure=True) if TIMELY.search(note) else "")
            if sure:  # a line that is right beats one that is new
                self._stop_thinking()
                self._talked_as = "friend"
                self._chat(title, sure)
                self.tongue.remember(note, sure)
                return True
        if exact or not self._may_think():
            self._stop_thinking()
            if exact:
                written = exact
                self._chat(title, exact)
            else:
                self._say_written(title, written)
            self.tongue.remember(note, written)
            return True
        room, me = self.back_room, self._who()
        manner = "gentle" if is_sad else {"regular": "friend"}.get(mood, mood)
        if manner != self._talked_as:  # his own warm words from before would set the tone for the cold ones
            self.tongue.change_tone()
        self._talked_as = self.tongue.manner = manner
        stash = room.stash()
        manners = room.manners
        others = [name for name in self._names_in(note) if name != me][:2]
        # About the world outside he may speak freely. About heroes, items and lore only from what he knows.
        loose = not (others or is_about_the_match(note) or is_lore(note) or is_lore(manners.mend(me, note)))
        if loose and manners.asks_for_news(note):
            loose = "some"  # news is what the paper printed, not what he made up
        now = f"It is {time.strftime('%A')}, {time.strftime('%B')} {int(time.strftime('%d'))}, {int(time.strftime('%I'))}:{time.strftime('%M %p')}."
        business = re.search(r"\b(?:souls?|heat|owe|debt|balance|rich|broke)\b", note, re.IGNORECASE)
        facts = [
            now if re.search(r"\b(?:today|tonight|tomorrow|date|day|time|year|late|early|month|week)\b", note, re.IGNORECASE) else "",
            *(f"Word on the street today: {x}" for x in (manners.news(3) if manners.asks_for_news(note) else ())),
            IN_A_MATCH if self._teams else "",
            *(manners.knows(me, note)[:3] if mood != "enemy" and not is_sad else ()),
        ] if loose and not business else [
            *(f"About {name}: {self._remark('known', name)}" for name in others if not (self._teams and self._is_yours(name, note))),  # "my Dynamo died again" wants no gossip
            *(f"{name} is on their own team, so they fight side by side." for name in others if self._teams and self._is_yours(name, note)),
            self.judge.does(item) if item else "",
            f"They have {stash.get('souls', 0)} Souls with you, and Heat {room.heat()} of {MAX_HEAT}. Souls are earned by selling you intel{f' and with one contract a match. Their purse holds {room.goods.room()} and their rank is {RANKS[room.goods.rank()].name}' if is_open() else ', jobs and bets'}." if business else "",
            IN_A_MATCH if self._teams else "There is no match running." if is_about_the_match(note) else "",
            *(manners.knows(me, note)[:3] if mood != "enemy" and not is_sad else ()),
        ]
        thinks = "Something sad happened to them in real life. Drop every quarrel and be kind: one warm, plain sentence." if is_sad else self._mood_fact()
        turn = self.tongue.think(
            note, me, *((manners.call(me) if heat_mood in ("friend", "regular") else "", "Gently, like an old friend. Talk about them, never about yourself.")
                         if is_sad else self._treats(me, mood)), facts,
            lambda number, said: self.bridge.thought.emit(number, said), bool(others), loose, manner, thinks,
        )
        self._thinking = (turn, note, written, title, [])
        if not (self._teams and self.toast.is_held()):
            self.toast.show_insight(title, random.choice(THINKING), 2 * LOAD_S * 1000)
        self._still_timer.start(MATCH_THINK_MS if self._teams else 8000)
        return True

    def _on_thought(self, turn: int, said: str):
        if not self._thinking or self._thinking[0] != turn:
            return  # you asked something else since, or a match began
        _, note, written, title, orders = self._thinking
        self._thinking = ()
        self._still_timer.stop()
        said = self.back_room.manners.cover(self._who(), said)
        if self.back_room.mood() == "enemy" and (title == "HOSTILE" or orders) and FRIENDLY.search(said):
            said = ""  # the small model forgot that he is angry: his written line is not friendly
        in_match = bool(self._teams)
        if in_match and TURNS_ON.search(said) and any(self._is_yours(name, note) for name in _parse_hero_names(note)[0]):
            said = ""  # no advice against your own people
        if orders:  # his remark goes under the order you are reading, if that is still there
            if said and self.toast.is_saying(orders[0]):
                self.toast.add_aside(said)
            return
        if in_match and self.toast.isVisible() and (self.toast.is_showing_orders or self.toast.is_held()):
            self._after_call(time.monotonic() + STALE_S, title, said or written)  # a call came in meanwhile
            self.tongue.remember(note, said or written)
            return
        self._in_turn(lambda: bool(self._teams) != in_match or (
            self.toast.show_insight(title, said) if said else self._say_written(title, written)))
        self.tongue.remember(note, said or written)

    def _after_call(self, until: float, title: str, says: str):
        """A fight call took the screen while he was thinking: he lets it finish, or drops what he had."""
        if self._thinking or not self._teams or time.monotonic() > until:
            return
        if self._is_busy():
            QTimer.singleShot(500, lambda: self._after_call(until, title, says))
        else:
            self.toast.show_insight(title, says)

    def _say_written(self, title: str, written: str):
        """A written line. The first time he also says why it is not his own words."""
        why = {
            "missing": "Written line. The model for my own words is missing.",
            "asleep": "Written line. My model won't start.",
        }.get(self.tongue.state, "")
        if why and not (self._told_why or self.demo or self._teams) and broker_switches.on("own_words"):
            self._told_why = True
            self.toast._aside = why
        self._chat(title, written)

    def _still_thinking(self):
        """The model is still loading: he shows that he has not forgotten you."""
        if self._thinking and self._teams:
            _, _, written, title, _ = self._thinking
            note, self._thinking = self._thinking[1], ()
            self.tongue.forget()  # nobody waits seven seconds in a fight: what he had in mind comes too late
            self.tongue.read_less()
            self.tongue.remember(note, written)
            if not (self.toast.isVisible() and self.toast.is_showing_orders):
                self._chat(title, written)
        elif self._thinking:
            self.toast.show_insight(self._thinking[3], random.choice(STILL_THINKING), 2 * LOAD_S * 1000)

    def _stop_thinking(self):
        """A match began, or you moved on: whatever he was mulling over is dropped."""
        self._still_timer.stop()
        if self._thinking:
            has_orders, self._thinking = self._thinking[4], ()
            if not has_orders and not self.toast.is_showing_orders:
                self.toast.fade_out()
        if self._teams and not broker_switches.on("match_talk"):
            self.tongue.rest()

    def _who(self) -> str:
        """The hero you play: in a match, or picked in the hideout."""
        return self._hero or self._game.get("hero", "")

    def _your_title(self) -> str:
        """In a match his small title is what he calls you: YOUR HIGHNESS, DETECTIVE."""
        call = self.back_room.manners.call(self._who()) if self._teams or self.demo else ""
        if self.back_room.mood() in ("customer", "enemy"):
            call = ""  # no pet names for you
        return call.upper() or "THE BROKER"

    def _in_character(self, note: str, intent: str, rest: list[str]) -> str:
        """
        His answer when you talk to him as your hero, "" when you want advice, a deal or to sell intel.
        Costs and pays nothing.
        """
        room, me = self.back_room, self._who()
        valid, reason, about = _validate_intel(note)
        if reason in ("insult", "brother"):
            return ""  # he has always had an answer for those
        if ELSEWHERE.search(note) or intent != "intel" and self._wants_orders(note):
            return ""
        if intent == "gossip" and not rest:
            return room.manners.line(me, "who") if re.search(r"\bwho(?:'?s| is| am| do you think)? (?:am )?(?:i|me)\b", note, re.IGNORECASE) else ""
        named = [name for name in _parse_hero_names(note)[0] if name != me]
        if named:
            # "I hate Pocket" is between you two. It is neither a question nor intel worth paying for.
            if intent not in ("intel", "ask") or read_tag(note) or not is_feeling(note):
                return ""
            return room.manners.answer(me, note, sure=True) or self._remark("known", named[0])
        if intent == "say":
            return room.manners.answer(me, note) if room.said in ("hello", "thanks", "lost") else ""
        if intent != "intel":
            # "Will you fight for Ixia?" is no question about the next fight.
            return "" if is_about_the_match(note) else room.manners.answer(me, note, sure=True)
        if read_tag(note):
            return ""
        if self._picked and reason == "no_hero":
            return room.manners.answer(me, note, sure=True)  # otherwise it is about the face you picked
        if valid and about == MAP_SUBJECT and not re.search(r"\bpatrons?\b.*\b(?:wish|serve)\b|\b(?:serve|summon|stop|trust|wish)\b.*\bpatrons?\b", note, re.IGNORECASE):
            return ""  # word on the map is real intel
        if reason == "junk" and len(note.split()) < 4:
            return ""
        return room.manners.answer(me, note)

    def _on_intel_result(self, reply: str, stash: dict):
        self._intel_busy = False
        if self._heard_next:
            waiting, self._heard_next = self._heard_next, ""
            QTimer.singleShot(READ_MS, lambda: self.hear(waiting, spoken=True))
        self.note_input.setEnabled(not self._is_locked())
        self.log_btn.setEnabled(not self._is_locked())
        if not stash:  # failed: leave the text in the box so it can be resent
            self.bridge.trigger_toast.emit("THE BROKER", reply)
            return
        self.note_input.clear()
        (note, (valid, _, hero)), room = self._selling, self.back_room
        if self.demo:
            room.keep_practice(stash)
        tag = ""
        if stash.get("heat", 0) >= MAX_HEAT:  # nonsense alone closes the shutter, never the door
            stash = room._pay(heat=SHUT_FROM - MAX_HEAT)
        about, pay, why = self._paying
        if valid:
            room.goods.heard(about, pay, why)
            room.warm(2)
            room.remember(note)
            tag = room.read_note(note, hero)
        self._stash_changed(stash)
        if valid and self._teams and hero != MAP_SUBJECT and tag != "got_them":
            # During a match the answer is worth more than the thanks.
            order = answers_to(hero, self._hero, self._owned, self._clock(), room.tired())[0]
            if re.search(r"\blifesteal\b|\bheal", note, re.IGNORECASE):  # then that is what it takes, whoever it is
                heal = self.judge.against("lifesteal", self._hero, self._owned | room.tired(), self._clock())
                order = heal.order if heal else order
            self._say_orders(f"{hero} • +{pay} Souls" if pay else f"{hero} • purse full" if why == "full" else f"{hero} • noted", [order], self._remark("aside", hero), "foe")
            self.tongue.remember(note, _in_short(order), self._tone())
        elif valid and self._teams and hero != MAP_SUBJECT and pay and self._may_think():
            self._talk(note, reply, f"{hero} • +{pay} Souls")
        else:
            heat = min(MAX_HEAT, stash.get("heat", 0))
            self.bridge.trigger_toast.emit(f"SOULS: {stash['souls']} | HEAT {heat}/{MAX_HEAT}", reply)
            self.tongue.remember(note, reply, self._tone())
        self._refresh_street()

    def refresh_steam_async(self):
        if self.demo:
            return

        def _worker():
            get_steam_ledger_summary()
            stash = get_stash_status()
            self.bridge.steam_status_ready.emit(self._stash_words(stash))

        threading.Thread(target=_worker, daemon=True).start()


def start_hotkey_listener(bridge: OverlayBridge):
    """
    Watches the hotkeys by asking Windows which keys are down. A keyboard hook matched only when
    no other key was held, so F9 did nothing while running with W. One press counts once,
    however long it is held. Alt+F9 and Alt+F10 belong to the graphics card's recorder.
    """
    signals = {
        "F6": bridge.trigger_fight_call,
        "F8": bridge.toggle_panel,
        "F9": bridge.trigger_matchup,
        "F10": bridge.restart_clock,
    }
    key_state = ctypes.WinDLL("user32").GetAsyncKeyState
    key_state.argtypes, key_state.restype = [ctypes.c_int], ctypes.c_short
    # The top bit means down now; the bottom bit catches a tap shorter than one look.
    held = {name: bool(key_state(code)) for name, code in HOTKEYS.items()}
    pressed_at, holding, buy_at = None, False, None
    while True:
        time.sleep(HOTKEY_POLL_S)
        for name, code in HOTKEYS.items():
            state = key_state(code)
            if state and not held[name] and not key_state(VK_ALT) & 0x8000:
                if name == BUY_KEY:
                    buy_at = time.monotonic()
                else:
                    signals[name].emit()
                if name == HOLD_KEY:
                    pressed_at = time.monotonic()
            held[name] = bool(state & 0x8000)
        # Skipping and having it are opposites, so this one waits until he knows which it is.
        if buy_at is not None and (not held[BUY_KEY] or time.monotonic() - buy_at >= HOLD_S):
            bridge.buy_answered.emit(held[BUY_KEY])
            buy_at = None
        # The tap has already been answered. Holding on turns it into "who got you?".
        if held[HOLD_KEY]:
            if pressed_at is not None and not holding and time.monotonic() - pressed_at >= HOLD_S:
                holding = True
                bridge.hold_started.emit()
        else:
            if holding:
                bridge.hold_ended.emit()
            pressed_at, holding = None, False


def replace_running_copy(app: QApplication):
    """
    Two copies would draw on top of each other and both answer F9, so the newest one asks the
    other to close. Returns the server to keep alive, or None if this Qt has no local sockets.
    """
    try:
        if "PyQt6" in sys.modules:
            from PyQt6.QtNetwork import QLocalServer, QLocalSocket
        elif "PySide6" in sys.modules:
            from PySide6.QtNetwork import QLocalServer, QLocalSocket
        else:
            from PyQt5.QtNetwork import QLocalServer, QLocalSocket
    except ImportError:
        return None
    door = QLocalSocket()
    door.connectToServer(SHOP_DOOR)
    if door.waitForConnected(300):
        door.waitForDisconnected(2000)
    door.abort()
    QLocalServer.removeServer(SHOP_DOOR)
    server = QLocalServer(app)
    server.newConnection.connect(app.quit)
    server.listen(SHOP_DOOR)
    return server


if __name__ == "__main__":
    sys.excepthook = log_error
    threading.excepthook = lambda args: log_error(args.exc_type, args.exc_value, args.exc_traceback)
    try:  # his own name and logo instead of Python's
        import broker_mark
        broker_mark.claim()
    except Exception:
        broker_mark = None
        log_error(*sys.exc_info())
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    running_copy = replace_running_copy(app)
    bridge = OverlayBridge()
    toast = LoreToast()
    overlay = BrokermanOverlay(bridge, toast, demo="--demo" in sys.argv[1:])
    toast.anchor_widget = overlay
    try:  # must come before the signals below
        from broker_lore import Shop
        overlay.lore = Shop(overlay, toast, bridge)
    except Exception:  # his chatter is an extra: without it the overlay carries on
        log_error(*sys.exc_info())

    try:  # talking to him is an extra too
        from broker_ears import open_ears
        overlay.ears = open_ears(overlay, toast)
        if overlay.ears:
            overlay.ears.heard.connect(overlay.hear_spoken)
            overlay.ears.listening.connect(lambda is_on: is_on and overlay.get_ready_to_talk())
    except Exception:
        log_error(*sys.exc_info())

    bridge.toggle_panel.connect(overlay.toggle)
    bridge.trigger_matchup.connect(overlay.show_matchup_card)
    bridge.hold_started.connect(overlay.start_tell)
    bridge.hold_ended.connect(overlay.end_tell)
    bridge.trigger_fight_call.connect(overlay.show_fight_call)
    bridge.buy_answered.connect(overlay.answer_buy)
    bridge.restart_clock.connect(overlay.start_manual_clock)
    bridge.trigger_toast.connect(overlay.on_line_due)
    bridge.steam_status_ready.connect(lambda msg: overlay.steam_label.setText(msg))

    threading.Thread(target=start_hotkey_listener, args=(bridge,), daemon=True).start()

    overlay.show()
    try:  # after the overlay, so the taskbar button never holds him up
        app.setWindowIcon(broker_mark.icon())
        taskbar = broker_mark.TaskbarButton()
        taskbar.pressed.connect(overlay.toggle)
    except Exception:
        log_error(*sys.exc_info())
    QTimer.singleShot(0, lambda: print(IS_UP, file=sys.stderr, flush=True) if sys.stderr else None)
    exit_code = app.exec()
    overlay.tongue.talks.save()
    overlay.tongue.close()  # the model does not stay behind
    # The worker threads may still be waiting on the network. Saved files are replaced in one
    # step, so stopping here at once cannot damage them, and nothing is left running.
    if running_copy:
        running_copy.close()
    os._exit(exit_code)
