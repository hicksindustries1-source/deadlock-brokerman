"""
Talking to the Brokerman. Hold a key, say it, let go.

An extra: without this file, its speech model or a microphone the overlay runs as before. Speech is
turned into text on this PC. Sound is kept in memory while the key is held and is never saved or sent.
Turn it on with setup_voice.bat. Settings are in broker_ears.json.
"""
import ctypes
import importlib
import json
import queue
import re
import sys
import threading
import time
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

import broker_switches
from agent import GAME_DATA, _parse_hero_names, _validate_intel
from broker_manners import Manners, is_about_the_match
from live_api import find_deadlock_window, plain_path

# Use whichever Qt overlay.py already loaded.
_QT = next(name for name in ("PyQt6", "PySide6", "PyQt5") if f"{name}.QtWidgets" in sys.modules)
_core = importlib.import_module(f"{_QT}.QtCore")
_gui = importlib.import_module(f"{_QT}.QtGui")
_widgets = importlib.import_module(f"{_QT}.QtWidgets")
Qt, QObject, QRectF, QTimer = _core.Qt, _core.QObject, _core.QRectF, _core.QTimer
pyqtSignal = getattr(_core, "pyqtSignal", None) or _core.Signal
QColor, QFontMetrics, QPainter = _gui.QColor, _gui.QFontMetrics, _gui.QPainter
QWidget = _widgets.QWidget

HERE = Path(__file__).resolve().parent
SETTINGS_FILE = HERE / "broker_ears.json"
MODEL_DIR = HERE / "voice"
PIECES_FILE = HERE / "voice_pieces.txt"  # word pieces of the model, needed to listen for hero names
MODEL_FILES = {
    "encoder": "encoder-epoch-30-avg-1.int8.onnx",
    "decoder": "decoder-epoch-30-avg-1.onnx",
    "joiner": "joiner-epoch-30-avg-1.int8.onnx",
    "tokens": "tokens.txt",
}

RATE = 16000
DEFAULT_KEY = "N"
TAKEN_KEYS = ("F6", "F8", "F9", "F10")
POLL_S = 0.02
MIN_HOLD_S = 0.3     # shorter is a letter typed in chat
SHOW_AFTER_S = 0.15  # so typing does not flash the card
MAX_HOLD_S = 45.0    # a long story is fine, a stuck key is not
PIECE_S = 15.0       # the model was made for lines of up to about 20 s: longer ones are cut in a pause
TAIL_S = 0.3         # people let go on the last syllable: he listens until you were quiet this long
TAIL_MOST_S = 0.8    # and never longer than this
QUIET = 0.25         # of your loudest: below it you have stopped talking
LOUD_ENOUGH = 0.004  # loudest 30 ms of speech; a muted or blocked microphone stays far below
TARGET_LEVEL = 0.08
MAX_GAIN = 30.0
NAME_BOOST = 3.0     # measured: more did not help
ECHO_MS = 1800
SILENT_TIMES = 2     # holds in a row without a sound before he blames the microphone
ASKED_FOR_S = 0.8    # held this long without him being able to hear, he says why
LOOK_AGAIN_S = 2.0   # how soon he notices that the voice setup has finished

LISTENING = "I'm listening"
LINES = {
    "unclear": "Didn't catch that. Say it again.",
    "silent": "I can't hear you. Check your microphone.",
    "no_mic": "No microphone. Plug one in and try again.",
    "not_set_up": "I can't hear you yet. The readme says how.",
    "broken": "My ears are out. Run the voice setup again.",
}

VK = {
    **{chr(c): c for c in range(0x30, 0x3A)}, **{chr(c): c for c in range(0x41, 0x5B)},
    **{f"F{n}": 0x6F + n for n in range(1, 25)},
    "CAPSLOCK": 0x14, "MOUSE4": 0x05, "MOUSE5": 0x06, "BACKTICK": 0xC0, "BACKSLASH": 0xDC,
}
VK_ALT, VK_CTRL = 0x12, 0x11


def read_settings() -> dict:
    """{"on", "key", "microphone"}. No file means he is not listening."""
    settings = {"on": False, "key": DEFAULT_KEY, "microphone": ""}
    try:
        saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return settings
    if not isinstance(saved, dict):
        return settings
    settings["on"] = saved.get("on") is True
    key = str(saved.get("key", "")).upper().replace(" ", "")
    if key in VK and key not in TAKEN_KEYS:
        settings["key"] = key
    elif key:
        print(f"[ears] {key} cannot be the talk key, using {DEFAULT_KEY}.", flush=True)
    if isinstance(saved.get("microphone"), str):
        settings["microphone"] = saved["microphone"].strip()
    return settings


# --- From what was heard to what was meant ---

# What the speech model writes when a name is said clearly. Found by testing every name.
SOUNDS_LIKE = {
    "Abrams": ("abrahams", "abraham"),
    "Baba": ("bubba", "barbara"),
    "Bebop": ("be bop", "bee bop", "b bop"),
    "Calico": ("calicoe", "kaliko"),
    "Deadman Danny": ("dead man danny", "deadman", "danny"),
    "Grey Talon": ("gray talon", "great talon", "grey talent", "great talent"),
    "Holliday": ("holiday", "holidays"),
    "Infernus": ("inferno", "infernos", "infernis"),
    "Ivy": ("ivey", "i v"),
    "Lady Geist": ("lady guist", "lady gist", "lady guys", "lady guy", "leading guy"),
    "McGinnis": ("mcginness", "mcguinness", "maginnis", "mick ginnis"),
    "Mo & Krill": ("mo and krill", "moe and krill", "mow and krill", "mo and crill", "moe and crill", "mo an krill"),
    "Nurse Harrow": ("nurse harold", "nurse arrow", "harrow"),
    "Paige": ("page",),
    "Rat King": ("ratking", "rat kin"),
    "Rem": ("rhem",),
    "Shiv": ("schiff", "shiff", "chiv", "shive"),
    "The Doorman": ("the dorman", "the doormen", "dorman", "doorman", "doormen"),
    "Venator": ("venetor", "vanator", "venatar"),
    "Viscous": ("viscus", "vicious", "discuss"),
    "Vyper": ("viper", "vipers"),
    "Warden": ("wardon", "warton"),
    "Wraith": ("wrath", "raith", "wraiths"),
    "Yamato": ("yamoto", "yamatto", "the motto"),
}
# Everyday words: only a name where a name belongs, as in "against page" or "page killed me".
EVERYDAY = {"page", "vicious", "discuss", "wrath", "the motto", "i v", "danny", "holiday", "holidays", "leading guy"}
WORD_FIXES = (
    # Listening hard for Dynamo and Paige makes "dying to" and "hey broker" sound like them.
    (r"\bkeep (?:dynamo (?:and|to)|dyna|dyn to|dyn|dying)(?: to)?\b", "keep dying to"),
    (r"^(?:paige |hey )?(?:broker|brooker|brokers|broke her|broka)\b", "broker"),
    (r"\bkill (me|us)\b", r"killed \1"),
    (r"^can you hear me\b.*", "hello"),
    (r"\b(?:mid|made|my|mit|midd?le) ?(?:boss|bus|buss|buse|bosses)\b", "mid boss"),
    (r"\b(?:the|and) (?:earn|earth|ern|herne?|urns|erne)\b", "the urn"),
    (r"\b(?:the|a) (?:rifts|rif|wrist)\b", "the rift"),
    (r"\bguard(?:ing|ians?)\b", "guardian"),
)
# Only with a match on: elsewhere a lifestyle is a lifestyle.
LIFESTEAL = re.compile(r"\b(?:life ?(?:style|still|steel|stil|steal|stele)|(?:lie|lies) ?(?:still|steel|steal))\b")
# "Hey broker, ..." in front hides the question from the talk line.
OPENER = re.compile(r"^(?:(?:hey|hi|yo|okay|ok|so|um+|uh+|er|well|listen|look|alright|but|and|broker|brokerman|broker man)\s+)+(?=\S+\s+\S+)")
ASKING = re.compile(
    r"\b(?:what (?:do|should|can|would) (?:i|we)|how (?:do|should|can) (?:i|we)|(?:should|can|do) (?:i|we)|help me"
    r"|i need help|need help|any (?:tips?|advice|ideas?)|i do against|what about|what beats|who beats)\b"
)
_NAME_ENDS = r"(?=$|\s+(?:and|with|in|on|at|now|then|again|please|here|when|under|by|or|what|rotating|roaming|pushing|farming|hiding|going|coming)\b)"
_BEFORE = r"(?:against|again|versus|vs|about|dying to|died to|something on|dirt on|do i be|i saw|beat|beats|counter|fight|fighting|stop|kill|killed|sell you|by|playing|facing|laning)"
_AFTER = (
    r"(?:is|was|has|had|keeps?|kept|killed|kills|just|got|gets|hides?|sits?|roams?|always|never|bought|buys|built|"
    r"went|goes|ults?|pushes|flanks?|ganks?|dives?|camps?|took|takes|fed|used|uses|holds?|saves?|and)"
)
_SLOTS = (
    re.compile(rf"\b{_BEFORE}\s+((?:\S+\s+){{0,2}}?\S+){_NAME_ENDS}"),
    re.compile(rf"^((?:\S+\s+){{0,2}}?\S+)\s+{_AFTER}\b"),
)
# What the model makes of noise with nobody talking.
FILLER = {"are", "um", "uh", "so", "the", "a", "and", "oh", "i", "you", "it", "in", "yeah", "hm", "mm", "mhm", "er", "ah", "but", "to"}
# Someone was named and is still not a hero: "what do i do against bay", "but bob keeps diving me".
_UNPLACED = (
    re.compile(r"\b(?:against|versus|vs)\s+(?!(?:them|him|her|this|that|these|those|the|my|our|their|both|all)\b)\S"),
    re.compile(r"^((?:\S+\s+){0,2}?\S+)\s+(?:keeps?|killed|hides?|roams?|sits?|dives?|flanks?|ganks?|camps?|ults?|fed)\b"),
)
NOT_NAMES = {
    "i", "we", "me", "us", "he", "she", "they", "it", "this", "that", "him", "her", "them", "you", "someone", "everyone",
    "nobody", "what", "who", "how", "when", "where", "why", "which", "the", "a", "an", "my", "our", "their", "his", "there",
    "the enemy", "enemy", "the mid boss", "mid boss", "the urn", "the rift", "the walker", "the guardian", "the patron",
    "the shrine", "these guys", "those guys", "the team", "my team", "their team", "the lane", "my lane", "both", "all",
}
# Items whose one-word name is said about nothing else. The others only count when heard exactly.
RARE_ITEMS = ("healbane", "fleetfoot", "spellbreaker", "counterspell", "lifestrike", "tankbuster", "witchmail", "ricochet", "knockdown")
ITEM_FIXES = (
    (r"\bfleet ?(?:f\w*|clothes|club)(?!\w)", "Fleetfoot"),
    (r"\bmer[ck]\w{0,3} ?(?:m[aeu]gs?|mack?|mar(?:y|ie?))\b", "merc mag"),
    (r"\bmer[ck]ur\w* (?:m[aeu]gs?|magn\w+)\b", "Mercurial Magnum"),
)
ITEM_WORDS = ("merc mag", "mercurial mag")  # what players call them, listened for too
LIKELY_ITEM = 0.86     # measured on about 5,000 lines of talk: three came out as an item nobody had said
HALF_ITEM = 0.74       # when one of its words was heard right: "middle skin"
SAME_PLACE = 0.60      # both ways of listening have it at the same spot
LIKELY = 0.60        # among the six enemies of this match
LIKELY_ANYONE = 0.74  # among all heroes
CLEAR_LEAD = 0.05


@lru_cache(maxsize=4096)
def _sound(text: str) -> str:
    """Rough sound of a word: spellings of one sound become one letter, vowels one vowel."""
    s = re.sub(r"[^a-z]", "", text.lower().replace("&", "and"))
    for pattern, letter in (
        (r"^(?:wr|rh)", "r"), (r"ph", "f"), (r"^mc", "mak"), (r"sch|sh|ch|j", "S"), (r"ck|qu|q|c(?![ei])", "k"),
        (r"c", "s"), (r"x", "ks"), (r"z", "s"), (r"v", "f"), (r"th", "t"), (r"d", "t"), (r"b", "p"), (r"g", "k"),
        (r"[aeiouy]+", "a"), (r"(?<=.)[hw]", ""), (r"(.)\1+", r"\1"),
    ):
        s = re.sub(pattern, letter, s)
    return s


@lru_cache(maxsize=4096)
def _alike(heard: str, name: str) -> float:
    letters = SequenceMatcher(None, heard.replace(" ", ""), name.replace(" ", "")).ratio()
    return 0.45 * letters + 0.55 * SequenceMatcher(None, _sound(heard), _sound(name)).ratio()


def _said_as(hero: str) -> tuple[str, ...]:
    return (hero.lower().replace("&", "and"), *SOUNDS_LIKE.get(hero, ()))


def _closest(heard: str, enemies: tuple[str, ...]) -> str:
    """The hero this was most likely meant to be, or "" when it is not clear."""
    if heard in NOT_NAMES or len(heard) < 2:
        return ""
    for pool, needed in ((enemies, LIKELY), (tuple(GAME_DATA.get("heroes", {})), LIKELY_ANYONE)):
        ranked = sorted(((max(_alike(heard, way) for way in _said_as(hero)), hero) for hero in pool), reverse=True)
        if ranked and ranked[0][0] >= needed and (len(ranked) < 2 or ranked[0][0] - ranked[1][0] >= CLEAR_LEAD):
            return ranked[0][1]
    return ""


@lru_cache(maxsize=1)
def _plain_variants() -> tuple:
    pairs = [(way, hero) for hero, ways in SOUNDS_LIKE.items() for way in ways if way not in EVERYDAY]
    pairs.sort(key=lambda pair: -len(pair[0]))
    return tuple((re.compile(rf"\b{re.escape(way)}\b"), hero) for way, hero in pairs if hero in GAME_DATA.get("heroes", {}))


@lru_cache(maxsize=1)
def _name_pattern():
    names = sorted((hero.lower().replace("&", "and") for hero in GAME_DATA.get("heroes", {})), key=len, reverse=True)
    return re.compile(r"\b(?:" + "|".join(map(re.escape, names)) + r")\b" if names else r"(?!)")


def _in_slot(text: str, slot, enemies: tuple[str, ...]) -> str:
    match = slot.search(text)
    if not match:
        return text
    heard = match.group(1)
    if _parse_hero_names(heard)[0]:
        return text
    hero = next((h for h, ways in SOUNDS_LIKE.items() if heard in ways), "") or _closest(heard, enemies)
    return f"{text[:match.start(1)]}{hero}{text[match.end(1):]}" if hero else text


@lru_cache(maxsize=1)
def _item_names() -> dict:
    """{"metal skin": "Metal Skin"}, as they are written after repair()."""
    every = [item for group in GAME_DATA.get("shop_items", {}).values() for item in group]
    return {" ".join(re.sub(r"[^\w\s']", " ", item.lower()).split()): item for item in every}


def _items_in(words: list[str]):
    """(from, to, name) of every item said exactly."""
    names, at = _item_names(), 0
    while at < len(words):
        for size in range(min(4, len(words) - at), 0, -1):
            name = " ".join(words[at:at + size])
            if name in names:
                yield at, at + size, name
                at += size
                break
        else:
            at += 1


def _nearest_item(heard: list[str]) -> str:
    """The item these words were meant to be, or ""."""
    said = " ".join(heard)
    length = len(said.replace(" ", ""))
    if min(map(len, heard)) < 3 or length < 7:
        return ""
    best, score = "", 0.0
    for name in _item_names():
        words, size = name.split(), len(name.replace(" ", ""))
        if size < 8 or abs(size - length) > 3:
            continue
        if len(words) == 1:
            if name not in RARE_ITEMS or len(heard) > 2 or heard[0][:2] != name[:2]:
                continue
            needed = LIKELY_ITEM if len(heard) == 1 else 0.80
        elif len(words) != len(heard):
            continue
        else:
            sure = any(len(word) > 3 and word != "long" and word in heard for word in words)
            needed = HALF_ITEM if sure and all(_alike(a, b) >= LIKELY for a, b in zip(heard, words)) else LIKELY_ITEM
        alike = _alike(said, name)
        if alike >= max(needed, score):
            best, score = name, alike
    return best


def mend_items(text: str) -> str:
    """"Middle skin" is Metal Skin. Needs a line in small letters."""
    for pattern, right in ITEM_FIXES:
        text = re.sub(pattern, right, text)
    words = text.split()
    fixed = {at for start, end, _ in _items_in([word.lower() for word in words]) for at in range(start, end)}
    for size in (4, 3, 2, 1):
        for at in range(len(words) - size + 1):
            here = range(at, at + size)
            if fixed.isdisjoint(here) and (name := _nearest_item(words[at:at + size])):
                words[at:at + size] = [_item_names()[name]] + [""] * (size - 1)
                fixed.update(here)
    return " ".join(word for word in words if word)


def join_ears(plain: str, hinted: str) -> str:
    """
    One line heard twice: once with the heroes in mind and once with every item as well. Listening for
    155 items bends ordinary words, so only the items come from the second, and only where both agree on the sound.
    """
    words, others = (" ".join(re.sub(r"[^\w\s']", " ", text.lower()).split()).split() for text in (plain, hinted))
    steps = SequenceMatcher(None, words, others, autojunk=False).get_opcodes()

    def _place(at: int, end: bool) -> int:
        for kind, a, b, c, d in steps:
            if c <= at < d or end and c < at <= d:
                return a + at - c if kind == "equal" else b if end else a
        return -1

    for start, stop, name in _items_in(others):
        a, b = _place(start, False), _place(stop, True)
        if 0 <= a < b and _alike(" ".join(word for word in words[a:b] if word), name) >= SAME_PLACE:
            words[a:b] = [name] + [""] * (b - a - 1)
    return " ".join(word for word in words if word)


def opening(text: str) -> str:
    """"okay", "well": not needed to understand the line, but you said it, so the card shows it."""
    text = " ".join(re.sub(r"[^\w\s'&]", " ", text.lower()).split())
    front = OPENER.match(text)
    return front.group() if front else ""


def repair(text: str, enemies: list[str] | tuple = ()) -> str:
    """The heard line with hero and map names put right. Unsure means unchanged: a wrong name is worse than none."""
    text = " ".join(re.sub(r"[^\w\s'&]", " ", text.lower()).split())
    text = OPENER.sub("", text)
    for pattern, right in WORD_FIXES:
        text = re.sub(pattern, right, text)
    if enemies:
        text = LIFESTEAL.sub("lifesteal", text)
    text = mend_items(text)
    for pattern, hero in _plain_variants():
        text = pattern.sub(hero, text)
    known = tuple(name for name in enemies if name in GAME_DATA.get("heroes", {}))
    for slot in _SLOTS:
        text = _in_slot(text, slot, known)
    text = _name_pattern().sub(lambda m: _parse_hero_names(m.group(0))[0][0], text)
    named = _parse_hero_names(text)[0]
    if len(named) == 1:  # "haze is fed" comes out as "haze said"
        text = re.sub(rf"^({re.escape(named[0])})(?: is)? (?:said|sad|set|fad|fat|fair|fred|dead fed)$", r"\1 is fed", text)
    return f"{text}?" if text and ASKING.search(text) else text


def worth_passing_on(text: str) -> bool:
    """False when he should ask again: a name he could not place, or junk he would fine you for."""
    if not set(text.lower().split()) - FILLER:
        return False
    if len(text.split()) > 3 and re.match(r"(?:i|i'm|i'll|my|we|you|your)\b", text) and not is_about_the_match(text):
        return True  # talking to him in character: "i fight against tyranny", "i have nothing to fear"
    if _validate_intel(text)[1] == "junk":
        return False
    if _parse_hero_names(text)[0]:
        return True
    against, subject = _UNPLACED[0].search(text), _UNPLACED[1].search(text)
    return not against and not (subject and subject.group(1) not in NOT_NAMES)


# --- From sound to words ---

class Speech:
    """The speech model. Uses one CPU core for a moment after you let go, and nothing in between."""

    def __init__(self):
        import sherpa_onnx
        missing = [name for name in MODEL_FILES.values() if not (MODEL_DIR / name).is_file()]
        if missing:
            raise FileNotFoundError(f"speech model not found in {MODEL_DIR}: {', '.join(missing)}")
        self._model = sherpa_onnx.OfflineRecognizer.from_transducer(
            **{part: plain_path(MODEL_DIR / name) for part, name in MODEL_FILES.items()},
            num_threads=1, decoding_method="modified_beam_search", hotwords_score=NAME_BOOST,
            modeling_unit="bpe", bpe_vocab=plain_path(PIECES_FILE),
        )
        names = [hero.replace("&", "and") for hero in GAME_DATA.get("heroes", {})]
        items = [item for group in GAME_DATA.get("shop_items", {}).values() for item in group]
        words = [*names, "mid boss", "rift", "urn", "walker", "guardian", "patron", "geist", "talon", "krill"]
        self._hints, self._items = ("/".join(word.upper() for word in group) for group in (words, [*items, *ITEM_WORDS]))

    def words(self, sound, names: list[str] | tuple = ()) -> str:
        """names: places and people from your hero's story, listened for on top of the heroes."""
        hints = "/".join([self._hints, *(name.upper() for name in names)])
        said = [join_ears(self._heard(piece, hints), self._heard(piece, f"{hints}/{self._items}")) for piece in in_pieces(sound)]
        return " ".join(x for x in said if x)

    def _heard(self, piece, hints: str) -> str:
        stream = self._model.create_stream(hotwords=hints)
        stream.accept_waveform(RATE, piece)
        self._model.decode_stream(stream)
        return stream.result.text.strip()


def in_pieces(sound) -> list:
    """A long line in parts he can follow, each cut where you were quietest."""
    import numpy as np
    parts, size, most = [], RATE // 5, int(PIECE_S * RATE)
    while len(sound) > most + RATE:
        late = sound[most // 2:most]
        blocks = late[: len(late) // size * size].reshape(-1, size)
        cut = most // 2 + int((blocks ** 2).mean(axis=1).argmin()) * size + size // 2
        parts.append(sound[:cut])
        sound = sound[cut:]
    return [*parts, sound]


def loudness(sound) -> float:
    """The loudest 30 ms, so a short word after a long pause still counts."""
    import numpy as np
    size = RATE * 30 // 1000
    blocks = sound[: len(sound) // size * size].reshape(-1, size)
    return float(np.sqrt((blocks ** 2).mean(axis=1)).max()) if len(blocks) else 0.0


def level_out(sound):
    """Centred and brought to an ordinary speaking volume."""
    import numpy as np
    sound = sound - sound.mean()
    gain = min(MAX_GAIN, TARGET_LEVEL / max(loudness(sound), 1e-6))
    return np.clip(sound * gain, -1.0, 1.0).astype(np.float32)


class Microphone:
    """Open only while the key is held and for your last word, so Windows shows the microphone in use only then."""

    def __init__(self, wanted: str = ""):
        import sounddevice
        self._sd, self._wanted = sounddevice, wanted
        self._blocks: list = []
        self._stream = None
        self.level = 0.0

    def _device(self):
        if self._wanted:
            for number, device in enumerate(self._sd.query_devices()):
                if device["max_input_channels"] > 0 and self._wanted.lower() in device["name"].lower():
                    return number
            print(f"[ears] No microphone called {self._wanted!r}, using the Windows default.", flush=True)
        return None

    def _on_sound(self, block, _frames, _time, _status):
        self._blocks.append(block[:, 0].copy())
        self.level = float((block ** 2).mean() ** 0.5)

    def open(self):
        self._blocks, self.level = [], 0.0
        for attempt in range(2):
            stream = None
            try:
                stream = self._sd.InputStream(
                    samplerate=RATE, channels=1, dtype="float32", device=self._device(), callback=self._on_sound
                )
                stream.start()
                self._stream = stream
                return
            except Exception:
                if stream is not None:
                    stream.close(ignore_errors=True)
                if attempt:
                    raise
                self.look_again()  # the list of devices is from the start: a headset may be new

    def look_again(self):
        self._sd._terminate()
        self._sd._initialize()

    def close(self):
        """Everything heard since open(), as one array."""
        import numpy as np
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.abort()
            finally:
                stream.close(ignore_errors=True)
        blocks, self._blocks = self._blocks, []
        return np.concatenate(blocks) if blocks else np.zeros(0, dtype=np.float32)


# --- On screen ---

class EarCard(QWidget):
    """One line of paper: that he listens, then what he heard. Click-through, never takes focus."""

    def __init__(self, overlay, toast):
        super().__init__()
        import broker_style
        self._style, self._overlay, self._toast = broker_style, overlay, toast
        flags = Qt.WindowType
        self.setWindowFlags(
            flags.FramelessWindowHint | flags.WindowStaysOnTopHint | flags.Tool | flags.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._font = broker_style.poster_font(18)
        self._text, self._level, self._live = "", 0.0, False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def showEvent(self, event):
        super().showEvent(event)
        self._style.MOTION.wake(self)

    def step(self, resting: bool = False):
        self._style.move_paper(self, resting)

    def _put(self, text: str):
        metrics = QFontMetrics(self._font)
        self._text = metrics.elidedText(text, Qt.TextElideMode.ElideRight, 360)
        self.resize(metrics.horizontalAdvance(self._text) + (78 if self._live else 40), 42)
        self.place()
        self.show()
        self.update()

    def place(self):
        """Left of him, or the next free spot, so it covers no tip."""
        him = self._overlay.frameGeometry()
        others = (self._overlay, self._toast, self._overlay.matchup_card, self._overlay.strip)
        taken = [w.frameGeometry() for w in others if w.isVisible()]
        screen = (_widgets.QApplication.screenAt(him.center()) or _widgets.QApplication.primaryScreen()).availableGeometry()
        spots = [(him.left() - self.width() - 10, him.top())]
        for area in taken:
            spots += [(area.right() - self.width(), area.bottom() + 10), (area.left() - self.width() - 10, area.top())]
        spots.append((screen.center().x() - self.width() // 2, screen.top() + 150))
        for spot in spots:
            place = self.geometry()
            place.moveTo(*spot)
            if screen.contains(place) and not any(place.intersects(area) for area in taken):
                break
        self.move(place.topLeft())

    def listen(self, on: bool):
        self._timer.stop()
        self._live, self._level = on, 0.0
        if on:
            self._put(LISTENING)
        else:
            self.hide()

    def set_level(self, level: float):
        if self._live:
            self._level = min(1.0, (level / 0.12) ** 0.5)
            self.update()

    def echo(self, text: str):
        self._live = False
        self._put(f"\u201c{text}\u201d")
        self._timer.start(ECHO_MS)

    def paintEvent(self, _event):
        style = self._style
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        style.draw_paper(self, painter, seed=5)
        painter.setFont(self._font)
        painter.setPen(QColor(style.LIME if self._live else style.CREAM))
        painter.drawText(self.rect().adjusted(18, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, self._text)
        if self._live:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(style.SOUL))
            for i, share in enumerate((0.6, 1.0, 0.75, 0.45)):
                tall = 4 + 18 * self._level * share
                painter.drawRoundedRect(QRectF(self.width() - 46 + i * 7, (self.height() - tall) / 2, 4, tall), 2, 2)
        painter.end()


class Ears(QObject):
    """
    Emits heard(text) on the UI thread. One background thread follows the key and the microphone, a second one
    turns sound into words, so you can say the next thing while he still works on the last.
    """

    heard = pyqtSignal(str)
    said = pyqtSignal(str)  # the same line with its "okay" and "well", for the card
    failed = pyqtSignal(str)
    listening = pyqtSignal(bool)
    level = pyqtSignal(float)

    def __init__(self, overlay, toast):
        super().__init__(overlay)
        self._overlay = overlay
        self._settings = read_settings()
        self._stop = threading.Event()
        self.ready = threading.Event()
        self.busy = False  # from the key going down to the words; he does not speak up by himself then
        self._holds = False  # the key is down
        self._silent = 0  # holds in a row without a sound
        self._manners = Manners()
        self.card = EarCard(overlay, toast)
        self.listening.connect(self.card.listen)
        self.level.connect(self.card.set_level)
        self.said.connect(self.card.echo)
        self.failed.connect(lambda why: toast.show_insight("THE BROKER", LINES[why]))
        self._lines: queue.Queue = queue.Queue()  # what you said and he has not worked out yet
        self._thread = threading.Thread(target=self._run, daemon=True, name="ears")

    def start(self):
        self._thread.start()

    def _step_back(self):
        """The game comes first: this thread only gets the processor when nobody else needs it."""
        try:
            kernel32 = ctypes.WinDLL("kernel32")
            kernel32.GetCurrentThread.restype = ctypes.c_void_p
            kernel32.SetThreadPriority(ctypes.c_void_p(kernel32.GetCurrentThread()), -1)
        except (AttributeError, OSError):
            pass

    def _work_out(self, speech):
        self._step_back()
        while not self._stop.is_set():
            try:
                sound = self._lines.get(timeout=1)
            except queue.Empty:
                continue
            try:
                self._understand(speech, sound)
            except Exception as e:  # one bad line must not end the listening
                print(f"[ears] {e!r}", flush=True)
                self.failed.emit("unclear")
            finally:
                self._lines.task_done()
                self.busy = self._holds or self._lines.unfinished_tasks > 0

    def stop(self):
        self._stop.set()

    def _me(self) -> str:
        try:
            return str(self._overlay._who())
        except Exception:  # only a hint
            return ""

    def _enemies(self) -> list[str]:
        try:
            return list(self._overlay._enemies())
        except Exception:  # only a hint
            return []

    def _may_listen(self, user32) -> bool:
        """Only over Deadlock, his own window or the bare desktop. In any other program the key is just a letter."""
        if not broker_switches.on("voice"):
            return False
        if self._overlay.demo:
            return True
        front = user32.GetForegroundWindow()
        if not front:
            return False
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(ctypes.c_void_p(front), ctypes.byref(owner))
        name = ctypes.create_unicode_buffer(32)
        user32.GetClassNameW(ctypes.c_void_p(front), name, len(name))
        if name.value in ("Progman", "WorkerW"):  # the bare desktop, where people first try it
            return True
        return front == find_deadlock_window() or owner.value == ctypes.windll.kernel32.GetCurrentProcessId()

    @staticmethod
    def _is_shortcut(user32, down) -> bool:
        """Ctrl+N is a command elsewhere. In Deadlock you hold Ctrl to crouch and slide, and talk all the same."""
        return (down(VK_ALT) or down(VK_CTRL)) and user32.GetForegroundWindow() != find_deadlock_window()

    def _run(self):
        user32 = ctypes.WinDLL("user32")
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        user32.GetAsyncKeyState.argtypes, user32.GetAsyncKeyState.restype = [ctypes.c_int], ctypes.c_short

        def _down(vk: int) -> bool:
            return bool(user32.GetAsyncKeyState(vk) & 0x8000)

        speech, mic = self._wait_for_setup(user32, _down)
        if speech is None:
            return
        threading.Thread(target=self._work_out, args=(speech,), daemon=True, name="ears words").start()
        code = VK[self._settings["key"]]
        was_down = _down(code)
        self.ready.set()
        while not self._stop.wait(POLL_S):
            down = _down(code)
            if down and not was_down and not self._is_shortcut(user32, _down) and self._may_listen(user32):
                self.busy = self._holds = True
                let_go = True
                try:
                    let_go = self._one_line(mic, lambda: _down(code))
                except Exception as e:  # one bad line must not end the listening
                    print(f"[ears] {e!r}", flush=True)
                    self.listening.emit(False)
                    self.failed.emit("unclear")
                finally:
                    self._holds = False
                    self.busy = self._lines.unfinished_tasks > 0
                down = _down(code) and not let_go  # pressed again while the microphone was closing: that is the next line
            was_down = down

    def _wait_for_setup(self, user32, down) -> tuple:
        """
        (model, microphone) once both can be used. Until then the settings are looked at again every
        2 s, so a voice setup that finishes while he is running counts. Nothing else is loaded or opened.
        """
        why, looked, held_since, told, tried = "", 0.0, 0.0, False, 0
        while not self._stop.is_set():
            now = time.monotonic()
            if not looked or now - looked >= LOOK_AGAIN_S:
                looked, self._settings = now, read_settings()
                importlib.invalidate_caches()
                if self._settings["on"]:
                    stamp = SETTINGS_FILE.stat().st_mtime_ns if SETTINGS_FILE.exists() else 0
                    if stamp != tried:  # else it is still the setup that did not work
                        tried, told = stamp, False
                        try:
                            return Speech(), Microphone(self._settings["microphone"])
                        except Exception:
                            why = "broken"  # said when asked, and the reason is in overlay_errors.log
                            sys.excepthook(*sys.exc_info())
                else:
                    # Switched off by hand is what they want, so then he keeps quiet.
                    why = "" if SETTINGS_FILE.exists() else "not_set_up"
            if not down(VK[self._settings["key"]]):
                held_since = 0.0
            elif why and not told and self._may_listen(user32):
                held_since = held_since or now
                if now - held_since >= ASKED_FOR_S:
                    told = True
                    self.failed.emit(why)
            self._stop.wait(POLL_S)
        return None, None

    def _one_line(self, mic, held) -> bool:
        """Returns False when it ended with the key still down."""
        start = time.monotonic()
        try:
            mic.open()
        except Exception as e:
            print(f"[ears] Microphone: {e!r}", flush=True)
            while held() and time.monotonic() - start < MIN_HOLD_S:
                time.sleep(POLL_S)
            if held():
                self.failed.emit("no_mic")
                return False
            return True
        shown, loudest, let_go = False, 0.0, False
        try:
            while True:
                while held() and time.monotonic() - start < MAX_HOLD_S and not self._stop.is_set():
                    time.sleep(POLL_S)
                    loudest = max(loudest, mic.level)
                    if not shown and time.monotonic() - start >= SHOW_AFTER_S:
                        shown = True
                        self.listening.emit(True)
                    if shown:
                        self.level.emit(mic.level)
                let_go = not held()
                took = time.monotonic() - start
                if took < MIN_HOLD_S or not let_go or self._has_finished(mic, held, loudest):
                    break
        finally:
            sound = mic.close()
            if shown:
                self.listening.emit(False)
        if took < MIN_HOLD_S:
            return let_go
        if loudness(sound - sound.mean() if len(sound) else sound) < LOUD_ENOUGH:
            self._silent += 1  # once is a key you let go of, or a word that came too late
            self.failed.emit("silent" if self._silent >= SILENT_TIMES else "unclear")
            mic.look_again()
            return let_go
        self._silent = 0
        self._lines.put(sound)
        return let_go

    @staticmethod
    def _has_finished(mic, held, loudest: float) -> bool:
        """You let go while still talking: he hears you out. False when the key is down again, then the line goes on."""
        let_go = spoke = time.monotonic()
        while (now := time.monotonic()) - let_go < TAIL_MOST_S and now - spoke < TAIL_S:
            if held():
                return False
            time.sleep(POLL_S)
            if mic.level > loudest * QUIET:
                spoke = time.monotonic()
        return True

    def _understand(self, speech, sound):
        enemies = self._enemies()
        me = self._me()
        raw = speech.words(level_out(sound), self._manners.names(me))
        front, text = opening(raw), self._manners.mend(me, repair(raw, enemies))
        if re.search(r"\b(?:never ?mind|forget it)$", text):
            return
        if worth_passing_on(text):
            self.said.emit(front + text)
            self.heard.emit(text)
        else:
            self.failed.emit("unclear")


def open_ears(overlay, toast) -> Ears:
    """What overlay.py calls. Costs next to nothing until setup_voice.bat has switched him on."""
    ears = Ears(overlay, toast)
    ears.start()
    return ears
