"""
Ranked: which heroes you have unlocked, and whether to use your one swap in the waiting area.

A hero is unlocked for Ranked with 30 points from Standard matches, 2 for a win and 1 for a loss
(the game's own ranked_seasons file). The game shows that to nobody else, so it is added up here from
the public match history. That list can miss a match, so a hero you played in Ranked this season counts
too, and you can correct him with a click. The advice rests on ranked matches (broker_odds.json). No Qt in here.
"""
import json
import math
import threading
import time
from collections import deque
from pathlib import Path
from typing import NamedTuple

import cv2
import numpy as np

from live_api import (
    API_BASE, PORTRAITS_DIR, PORTRAIT_CROP, PORTRAIT_H, PORTRAIT_MIN_COUNT, PORTRAIT_SEARCH, PORTRAIT_W, REF_H, REF_W,
    TOPBAR_DX, TOPBAR_LEFT_X, TOPBAR_TEAM_SIZE, TopBarReader, _read_picture, sync_hero_portraits,
)

HERE = Path(__file__).resolve().parent
ODDS_FILE = HERE / "broker_odds.json"
SHELF_FILE = HERE / "broker_ranked.json"  # your own games and clicks: stays on this PC, never ships with the app

UNLOCK_POINTS = 30
WIN_POINTS, LOSS_POINTS = 2, 1
NORMAL_MODE, STANDARD, RANKED = 1, 1, 4  # game_mode, and the two match modes of the match history
PROOF_FROM = 1793908800  # Beta Season 2, 5 Nov 2026. Before it, new heroes could be played in Ranked without points
FRESH_S = 600            # your games are not asked for again sooner than this
DRAFT_S = 30             # how long the waiting area lasts

# Checked on 39,117 real swaps after the ones the numbers were made from: heroes alone carry over a
# little less than in full, and somebody who just swapped wins slightly less than one who did not.
ALONE_WEIGHT, BESIDE_WEIGHT, SWAP_COST = 0.8, 0.85, 50
PRACTICE_WEIGHT = 0.65   # from 24,778 ranked matches of 248 players, each compared only with themselves
WORTH_IT = 120           # about 3 wins in 100. Below this he tells you to stay
BETTER_BY = 60           # a new name must beat the one he already gave by this much
ENOUGH_FOES = 4          # he waits for this many enemy faces...
PATIENCE_S = 6           # ...but no longer than this
REASON_FROM = 15         # one matchup has to weigh this much before he names it


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


class Odds:
    def __init__(self, path: Path = ODDS_FILE):
        data = _read_json(path)
        try:
            self.names = [str(name) for name in data["heroes"]]
            self.by_id = dict(zip(map(int, data["ids"]), self.names))
            self._at = {name: i for i, name in enumerate(self.names)}
            self.alone, self.into, self.beside = data["alone"], data["into"], data["beside"]
            self.practice = [(int(games), int(value)) for games, value in data["practice"]]
            n = len(self.names)
            assert n and self.practice and len(self.alone) == n
            assert all(len(table) == n and all(len(row) == n for row in table) for table in (self.into, self.beside))
        except (KeyError, TypeError, ValueError, AssertionError):
            self.names, self.by_id, self._at, self.practice = [], {}, {}, []

    def knows(self, name: str) -> bool:
        return name in self._at

    def against(self, me: str, foe: str) -> int:
        return self.into[self._at[me]][self._at[foe]] if me in self._at and foe in self._at else 0

    def with_(self, me: str, friend: str) -> int:
        return self.beside[self._at[me]][self._at[friend]] if me in self._at and friend in self._at else 0

    def practised(self, games: int) -> float:
        """What having played the hero this often is worth. Straight lines between the measured steps."""
        return float(np.interp(games, *zip(*self.practice))) if self.practice else 0.0

    def worth(self, me: str, friends: list[str], foes: list[str], games: int) -> float:
        return (
            ALONE_WEIGHT * self.alone[self._at[me]]
            + sum(self.against(me, foe) for foe in foes)
            + BESIDE_WEIGHT * sum(self.with_(me, friend) for friend in friends)
            + PRACTICE_WEIGHT * self.practised(games)
        )


class Advice(NamedTuple):
    hero: str       # "" means stay
    spare: str      # when somebody took the first one, "" when nothing else is worth it
    wins: int       # more wins in 100, about
    why: str        # "foes", "friend", "practice", "strong", "best" (nothing beats yours) or "" (too close)
    names: tuple    # who the reason is about
    worth: float    # how far ahead, in the numbers' own unit


def advise(odds: Odds, me: str, friends: list[str], foes: list[str], shelf: dict[str, int], taken=()) -> Advice | None:
    """shelf: the heroes you may play, with your games on each. None when nothing can be said."""
    if not odds.knows(me):
        return None
    gone = {me, *friends, *foes, *taken}
    friends = [name for name in friends if name != me]
    now = odds.worth(me, friends, foes, shelf.get(me, 0))
    ahead = sorted(
        ((odds.worth(name, friends, foes, games) - now - SWAP_COST, name)
         for name, games in shelf.items() if name not in gone and odds.knows(name)),
        reverse=True,
    )
    good = [(worth, name) for worth, name in ahead if worth >= WORTH_IT]
    if not good:
        return Advice("", "", 0, "" if ahead and ahead[0][0] > 0 else "best", (), ahead[0][0] if ahead else 0.0)
    worth, pick = good[0]
    eaten = sorted(foes, key=lambda foe: -odds.against(pick, foe))
    eaten = [foe for foe in eaten if odds.against(pick, foe) >= REASON_FROM][:2]
    pairs = max(friends, key=lambda friend: odds.with_(pick, friend), default="")
    if eaten:
        why, names = "foes", tuple(eaten)
    elif pairs and odds.with_(pick, pairs) >= REASON_FROM:
        why, names = "friend", (pairs,)
    elif PRACTICE_WEIGHT * (odds.practised(shelf[pick]) - odds.practised(shelf.get(me, 0))) > ALONE_WEIGHT * (odds.alone[odds._at[pick]] - odds.alone[odds._at[me]]):
        why, names = "practice", ()
    else:
        why, names = "strong", ()
    chance = 1 / (1 + math.exp(-worth / 1000))
    return Advice(pick, good[1][1] if len(good) > 1 else "", round((chance - 0.5) * 100), why, names, worth)


class Shelf:
    """The heroes you can take into Ranked. load() is the only part that uses the network."""

    def __init__(self, odds: Odds, get_json, write_json, practice: bool = False):
        self.odds, self._get_json, self._write_json, self._practice = odds, get_json, write_json, practice
        self._lock = threading.Lock()
        self._asked_at = -FRESH_S
        self.account, self.is_read = "", False
        self.points: dict[str, int] = {}
        self.games: dict[str, int] = {}
        self.proven: set[str] = set()
        self.clicked: dict[str, bool] = {}
        if practice:  # the demo: made up, and never saved
            self.is_read = True
            self.points = {"Mina": 49, "Pocket": 65, "Haze": 32, "Apollo": 30, "Lash": 41, "Vyper": 36, "Venator": 27, "Abrams": 25}
            self.games = {name: points * 2 // 3 for name, points in self.points.items()}
            return
        saved = _read_json(SHELF_FILE)
        self.account = str(saved.get("account", ""))
        self._take(saved.get("points"), saved.get("games"), saved.get("proven"), saved.get("clicked"))

    def _take(self, points, games, proven, clicked):
        def _counts(value) -> dict[str, int]:
            value = value if isinstance(value, dict) else {}
            return {k: v for k, v in value.items() if self.odds.knows(k) and type(v) is int and v >= 0}
        self.points, self.games = _counts(points), _counts(games)
        self.proven = {k for k in proven if isinstance(k, str) and self.odds.knows(k)} if isinstance(proven, list) else set()
        self.clicked = {k: v for k, v in clicked.items() if self.odds.knows(k) and isinstance(v, bool)} if isinstance(clicked, dict) else {}
        self.is_read = bool(self.points or self.proven)

    def load(self, account: str, force: bool = False) -> bool:
        """Blocking, so only on a worker thread. True when your games were read."""
        account = str(account or "")
        if self._practice or not account or not self.odds.names:
            return False
        with self._lock:
            if account == self.account and not force and time.monotonic() - self._asked_at < FRESH_S:
                return False
            self._asked_at = time.monotonic()
            history = self._get_json(f"{API_BASE}/players/{account}/match-history")
            if not isinstance(history, list):
                self._asked_at += 60 - FRESH_S  # try again in a minute
                return False
            points, games, proven = count_points(history, self.odds)
            if account != self.account:
                self.clicked = {}  # somebody else's clicks
            self.account = account
            self.points, self.games, self.proven = points, games, proven
            self.is_read = bool(points or proven)
            self._save()
            return True

    def _save(self):
        if self._practice:
            return
        try:
            self._write_json(SHELF_FILE, {
                "account": self.account, "points": self.points, "games": self.games,
                "proven": sorted(self.proven), "clicked": self.clicked,
            })
        except OSError as e:
            print(f"[ranked] Could not save {SHELF_FILE.name}: {e}", flush=True)

    def has(self, name: str) -> bool:
        by_games = name in self.proven or self.points.get(name, 0) >= UNLOCK_POINTS
        return self.clicked.get(name, by_games)

    def click(self, name: str):
        """He had it wrong. A second click takes your word back."""
        if not self.odds.knows(name):
            return
        if name in self.clicked:
            del self.clicked[name]
        else:
            self.clicked[name] = not self.has(name)
        self._save()

    def unlocked(self) -> dict[str, int]:
        """Every hero you can take, with your games on it."""
        return {name: self.games.get(name, 0) for name in self.odds.names if self.has(name)}

    def nearest(self) -> tuple[str, int]:
        """The locked hero closest to 30, and the points still missing. ("", 0) when none has any."""
        locked = [(points, name) for name, points in self.points.items() if not self.has(name) and 0 < points < UNLOCK_POINTS]
        points, name = max(locked, default=(0, ""))
        return name, UNLOCK_POINTS - points if name else 0

    def best_three(self) -> list[str]:
        """What to queue with: the strongest of yours before anything is known about the match."""
        mine = self.unlocked()
        return sorted(mine, key=lambda name: -self.odds.worth(name, [], [], mine[name]))[:3]


def count_points(history: list, odds: Odds) -> tuple[dict, dict, set]:
    points, games, proven = {}, {}, set()
    for match in history:
        if not isinstance(match, dict) or match.get("game_mode") != NORMAL_MODE:
            continue
        hero_id = match.get("hero_id")
        name = odds.by_id.get(hero_id) if isinstance(hero_id, int) else None
        if not name or match.get("match_mode") not in (STANDARD, RANKED):
            continue
        games[name] = games.get(name, 0) + 1
        if match["match_mode"] == RANKED:
            start = match.get("start_time")
            if isinstance(start, (int, float)) and start >= PROOF_FROM:
                proven.add(name)
        else:
            won = match.get("match_result") == match.get("player_team")
            points[name] = points.get(name, 0) + (WIN_POINTS if won else LOSS_POINTS)
    return points, games, proven


# --- The faces in the waiting area ---

FADED_BLUR = 2.0         # only the fine lines of a face are compared, which the street behind it lacks
FADED_LOOKS = 3          # pictures put on top of each other before a faded face counts
FADED_KEEP = 6
FADED_SCORE, FADED_LEAD = 0.22, 0.11  # an empty place reached 0.18 and 0.09 on real scenery
FADED_BELOW = 0.5        # the game draws the enemies at 0.2 while you may still swap, and your team at 1


class DraftReader(TopBarReader):
    """
    The same row of faces in the 30 seconds before the match. The game fades the enemy team to a fifth
    there, so their faces are read from several pictures on top of each other. Everything is looked
    at again each time, because your own team may still swap.
    """

    def __init__(self):
        super().__init__()
        self._looks = [deque(maxlen=FADED_KEEP) for _ in range(2 * TOPBAR_TEAM_SIZE)]
        self._faded: tuple = ()
        self._mine: int | None = None  # the side your team stands on

    def _load_faded(self):
        x, y, w, h = PORTRAIT_CROP
        names, vectors, masks, sizes = [], [], [], []
        for name, file_name in sync_hero_portraits().items():
            raw = _read_picture(PORTRAITS_DIR / file_name)
            if raw is None or raw.ndim != 3 or raw.shape[2] != 4:
                continue
            card = cv2.resize(raw, (PORTRAIT_W, PORTRAIT_H), interpolation=cv2.INTER_AREA).astype(np.float32)
            solid = (card[:, :, 3:] > 200).astype(np.float32)
            inside = cv2.erode(solid, np.ones((5, 5)))[y:y + h, x:x + w, None]
            if not inside.any():
                continue
            lines = (_fine(card[:, :, :3] * solid))[y:y + h, x:x + w]
            lines = (lines - (lines * inside).sum(axis=(0, 1)) / inside.sum()) * inside
            size = float(np.linalg.norm(lines))
            names.append(name)
            vectors.append((lines / max(1e-6, size)).ravel())
            masks.append(np.repeat(inside, 3, axis=2).ravel())
            sizes.append(size)
        if names:
            self._faded = names, np.stack(vectors), np.stack(masks), np.array(sizes)

    def _strength(self, name: str, patch: np.ndarray) -> float:
        """How strongly a face already known is drawn, 1 is in full."""
        names, vectors, _, sizes = self._faded
        if name not in names:
            return 1.0
        _, _, w, h = PORTRAIT_CROP
        at, lines = names.index(name), _fine(patch.astype(np.float32))
        return max(
            float(lines[y:y + h, x:x + w].ravel() @ vectors[at]) / float(sizes[at])
            for y in range(PORTRAIT_SEARCH - 1, PORTRAIT_SEARCH + 2) for x in range(PORTRAIT_SEARCH - 1, PORTRAIT_SEARCH + 2)
        )

    def _read_faded(self, looks) -> tuple[str, float]:
        """(hero, how strongly it is drawn from 0 to 1), or ("", 0) while it is not clear."""
        if len(looks) < FADED_LOOKS or not self._faded:
            return "", 0.0
        names, vectors, masks, sizes = self._faded
        _, _, w, h = PORTRAIT_CROP
        patch = _fine(np.mean(looks, axis=0))
        views = np.lib.stride_tricks.sliding_window_view(patch, (h, w), axis=(0, 1))
        middle = PORTRAIT_SEARCH
        views = views[middle - 1:middle + 2, middle - 1:middle + 2].transpose(0, 1, 3, 4, 2).reshape(9, -1)
        products = views @ vectors.T  # the vectors have no mean inside their mask, so the patch needs none taken off
        energy = (views * views) @ masks.T
        scores = products / np.sqrt(np.maximum(energy, 1e-6))
        best = scores.max(axis=0)
        order = np.argsort(best)
        first, second = order[-1], order[-2]
        if best[first] < FADED_SCORE or best[first] - best[second] < FADED_LEAD:
            return "", 0.0
        return names[first], float(products[:, first].max() / sizes[first])

    def look(self, frame, me: str) -> dict:
        """
        {} until the row is on screen. Otherwise friends, foes (names, in the order of the row), hero (yours
        when it is found) and is_draft: the other team is faded, which only happens while you may swap.
        """
        if frame is None:
            return {}
        if self._bank is None:
            self._load_templates()
            self._load_faded()
        if self._bank is None or not self._faded:
            return {}
        h, w = frame.shape[:2]
        scale = h / REF_H
        x0, y0, cw, ch = PORTRAIT_CROP
        pad = PORTRAIT_SEARCH
        bar_h = y0 + ch + pad
        bar = frame[:int(round(bar_h * scale))]
        if scale != 1:
            bar = cv2.resize(bar, (int(round(w / scale)), bar_h), interpolation=cv2.INTER_AREA)
        n, middle = TOPBAR_TEAM_SIZE, bar.shape[1] / 2
        patches, clear = [], []
        for i in range(2 * n):
            side = i if i < n else 2 * n - 1 - i
            offset = REF_W / 2 - (TOPBAR_LEFT_X + TOPBAR_DX * side)
            x = int(round((middle - offset if i < n else middle + offset) - PORTRAIT_W / 2)) + x0
            if x - pad < 0 or x + cw + pad > bar.shape[1]:
                return {}
            patches.append(bar[y0 - pad:bar_h, x - pad:x + cw + pad, :3])
            clear.append(self._match(patches[-1])[0])
        sides = clear[:n], clear[n:]
        count = [sum(map(bool, side)) for side in sides]
        if max(count) < PORTRAIT_MIN_COUNT - 1:  # a team in costumes may leave only three
            return {}
        if (me in sides[0]) != (me in sides[1]):
            mine = 0 if me in sides[0] else 1
        elif self._mine is not None:
            mine = self._mine  # you swapped, or something covers your face
        elif min(count) <= 1:
            mine = 0 if count[0] > count[1] else 1
        else:  # you wear a costume: the faded team is the other one
            drawn = [np.mean([self._strength(name, patches[k * n + i]) for i, name in enumerate(side) if name]) for k, side in enumerate(sides)]
            if not min(drawn) < FADED_BELOW < max(drawn):
                return {}
            mine = int(drawn[1] > drawn[0])
        self._mine = mine
        friends = [name for name in sides[mine] if name]
        foes, faded = [], 0
        for i in range(n):
            slot = (1 - mine) * n + i
            self._looks[slot].append(patches[slot].astype(np.float32))
            name = clear[slot]  # a plain wall behind it makes even a faded face clear
            name, strength = (name, self._strength(name, patches[slot])) if name else self._read_faded(self._looks[slot])
            if name and name not in foes and name not in friends:
                foes.append(name)
                faded += strength < FADED_BELOW
        return {"friends": friends, "foes": foes, "hero": me if me in friends else "", "is_draft": faded >= 3}


def _fine(picture: np.ndarray) -> np.ndarray:
    return picture - cv2.GaussianBlur(picture, (0, 0), FADED_BLUR)
