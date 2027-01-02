"""
What Souls are worth: how many your purse holds, what news pays, the work he hands out, and what he sells.

No Qt and no network in here. Souls are play money, earned by playing and by bringing him news. They cannot be
bought. What he sells changes what he pays, charges and forgives. His tips never depend on anything in this file.

Kept in broker_goods.json. Delete it to start over; your Souls are in broker_stash.json.
"""
import json
import random
import re
import time
from datetime import date
from pathlib import Path
from typing import NamedTuple

import broker_curses
import broker_switches
from broker_curses import BOOST, CATCHES, PACTS, WORK_DUE
from live_api import write_json

GOODS_PATH = Path(__file__).resolve().parent / "broker_goods.json"
PLAIN_TIMES = 10  # with his shelf closed there is nothing to save up for and no limit, so everything pays this much more


def is_open() -> bool:
    """The switch "His shelf and Soul limits". Off: Souls are only for dirt and bets, without limits, ranks or contracts."""
    return broker_switches.on("souls")

# --- Your standing in the trade. It opens the shelf and holds more Souls, and it never goes down, unless he takes something back. ---

class Rank(NamedTuple):
    name: str
    trust: int     # earned with news, jobs and contracts
    spent: int     # Souls that went over his counter
    holds: int     # Souls your purse holds


RANKS = (
    Rank("Stranger", 0, 0, 500),
    Rank("Runner", 20, 200, 1000),
    Rank("Regular", 60, 1200, 2000),
    Rank("Partner", 140, 4000, 3500),
    Rank("Silent partner", 280, 9000, 5000),
)
TRUST_FOR_OLD_TRADES = 25  # what you did before there were ranks counts up to here

# --- What news pays ---

NEWS_BASE, NEWS_DETAIL = 10, 10   # a name alone, and each thing that makes it worth more
TAP_NEWS = 10                     # one tap on a face
MAP_NEWS = 15
NEWS_MOST = 120                   # from one match
GLUT = 0.5                        # each piece about the same hero within a day makes the next one cheaper
STALE_S = 86400
WANTED_PAYS, WANTED_COUNT = 2, 5  # names he pays double for, new ones every day
JOBS_A_MATCH = 3                  # he pays for so many items in one match

# --- Contracts: one a match, checked against the public result ---

NEWS_FOR_FULL_PAY = 2             # he is a broker: without two pieces of news a contract pays half
GOOD_PAY, GREAT_PAY, WIN_BONUS = 60, 100, 20
SHORTEST_S = 900                  # a match shorter than this proves nothing
PENDING_KEPT_S = 3 * 86400        # no result by then, and it lapses
SIGNED_AT = 5                     # contracts as one hero until their paper is signed

WORK = {
    "quiet": ("Quiet", "Die less than most."),
    "loud": ("Loud", "More kills and assists than most."),
    "greedy": ("Greedy", "More souls than most."),
}
# In Ranked five others pay for it when you play for a contract instead of for the team. So there he only pays when the
# team wins, asks for nothing that could cost the win, and never takes anything.
RANKED_WORK = {
    "win": ("Win", "Win. Nothing else counts."),
    "stand": ("Stay up", "Win, and die less than most."),
    "hands": ("Lend a hand", "Win, with more assists than most."),
}
RANKED_PAYS = {"win": (120, 120), "stand": (80, 140), "hands": (80, 140)}  # a win, and a win with the rest of it
STANDARD, RANKED, NO_MATCHMAKING = 1, 4, (2, 3, 5, 6)  # match_mode in the public history. The last ones: custom, bots, tests, tutorial
# Minutes played -> (good, great). Good is about the middle of all players, great the best quarter. From
# /v1/analytics/player-stats/metrics for 10 to 31 December 2026, matches of 25-35, 35-45 and 45-55 minutes.
_BARS = {
    "quiet": ((30, 5, 3), (40, 6, 4), (50, 7, 5)),
    "loud": ((30, 16, 22), (40, 19, 25), (50, 24, 30)),
    "greedy": ((30, 32768, 37632), (40, 44288, 50176), (50, 59136, 65536)),
    "hands": ((30, 10, 15), (40, 12, 17), (50, 15, 20)),
}

# --- The shelf ---

# Everything he sells does a little something for you. The words on the shelf are made from the same number as the
# effect, so the two can never differ. Nothing here has a downside (that is what the cursed set is for) or touches his tips.
EFFECTS = {
    "news": "News pays {}% more.",
    "map": "News about the map pays {}% more.",
    "wanted": "Wanted names pay {}% more.",
    "again": "News on the same name holds its price {}% better.",
    "most": "I buy {} Souls more of news a match.",
    "quiet": "Quiet work pays {}% more.",
    "loud": "Loud work pays {}% more.",
    "greedy": "Greedy work pays {}% more.",
    "great": "Great contracts pay {}% more.",
    "good": "Good contracts pay {}% more.",
    "win": "A win adds {} more to a contract.",
    "lost": "A lost match adds {} to a contract.",
    "trust": "{} more trust per contract.",
    "bet": "Bets win {}% more.",
    "back": "Lose a bet, and {}% comes back.",
    "job": "Jobs pay {}% more.",
    "jobs": "{} more job a match.",
    "dirt": "Dirt costs {} less.",
    "cool": "Heat cools {}% faster.",
    "spare": "I let {} more insult go.",
    "warm": "I like you more after every match.",
    "gift": "{} Souls after every match.",
    "holds": "Holds {} more Souls.",
}


class Ware(NamedTuple):
    name: str
    price: int
    rank: int      # index in RANKS
    kind: str      # "safe", "piece" for the ledge, "hat", "paper"
    says: str = ""
    does: dict = {}  # effect -> how much. A hat while it is worn, a paper while it hangs, the rest always


WARES = {
    "lockbox": Ware("Lockbox", 400, 0, "safe", "Fits under your coat.", {"holds": 250}),
    "wall_safe": Ware("Wall safe", 1000, 1, "safe", "Behind a painting. Everybody knows.", {"holds": 750}),
    "vault": Ware("The vault", 3000, 3, "safe", "Comes with a guard. He pays rent.", {"holds": 2000, "gift": 5}),
    "radio": Ware("Radio", 300, 0, "piece", "Jazz, and the police band.", {"map": 25}),
    "neon": Ware("Neon sign", 800, 1, "piece", "Says OPEN. Most nights it's true.", {"most": 20}),
    "lamp": Ware("Glass lamp", 1500, 2, "piece", "Fell off a church. Calms me down.", {"cool": 25}),
    "cat": Ware("Shop cat", 1800, 2, "piece", "Not for sale. She just likes you, and brings things.", {"gift": 10}),
    "sign": Ware("My brother's sign", 6000, 4, "piece", "He's still looking for it. His customers found me.", {"news": 20}),
    "fedora": Ware("Fedora", 350, 0, "hat", "Makes me look honest.", {"trust": 1}),
    "top_hat": Ware("Top hat", 900, 1, "hat", "For when the work's great.", {"great": 15}),
    "horns": Ware("Horns", 1500, 2, "hat", "Don't ask whose. They love a gamble.", {"bet": 20}),
    "crown": Ware("Crown", 3000, 3, "hat", "Slightly cursed. It likes winners.", {"win": 15}),
}
PAPER_RANK = 1     # a hero's paper, once you have delivered a contract as that hero
PAPER_PRICE = 600  # for a hero who is not on the list yet
HERO_PAPERS = {    # hero: (price, what he says about it, what it does)
    "Abrams": (600, "For the Detective. I still want that book.", {"loud": 12, "trust": 1}),
    "Apollo": (950, "Royal. He only signs what's great.", {"great": 20, "spare": 1}),
    "Baba": (600, "Something's always simmering.", {"gift": 8}),
    "Bebop": (550, "Pick a name, champ. Reel it in.", {"wanted": 20}),
    "Billy": (500, "Loud. I got used to it.", {"loud": 10, "spare": 1}),
    "Calico": (650, "Nobody heard her. Nobody will.", {"quiet": 15}),
    "Celeste": (600, "The crowd loves a winner.", {"win": 10}),
    "Deadman Danny": (700, "Demonstrations draw a crowd.", {"loud": 15, "most": 10}),
    "Drifter": (650, "Hunts alone. Eats well.", {"quiet": 10, "gift": 4}),
    "Dynamo": (500, "The Professor vouches for you. At length.", {"trust": 2}),
    "Graves": (600, "What you lose comes crawling back.", {"back": 20}),
    "Grey Talon": (600, "One arrow, one name.", {"wanted": 15, "quiet": 8}),
    "Haze": (550, "Agents read the whole file.", {"quiet": 8, "news": 5}),
    "Holliday": (650, "The Sheriff pays for names.", {"wanted": 25}),
    "Infernus": (500, "Two old hands. Fern gets a discount.", {"dirt": 10}),
    "Ivy": (450, "Everybody's honest around her. Even me.", {"warm": 2}),
    "Kelvin": (450, "Keeps the whole room cold.", {"cool": 40}),
    "Lady Geist": (900, "My lady attracts money.", {"greedy": 15, "gift": 5}),
    "Lash": (700, "Always the biggest bet in the room.", {"bet": 20}),
    "McGinnis": (600, "Always one more thing to build.", {"jobs": 1}),
    "Mina": (850, "A Viscount only does splendid.", {"great": 15, "quiet": 5}),
    "Mirage": (600, "He hears every door.", {"map": 20, "most": 10}),
    "Mo & Krill": (650, "Dig deep, boys.", {"greedy": 15}),
    "Nurse Harrow": (550, "For when it hurt.", {"lost": 10, "cool": 15}),
    "Paige": (500, "A good story's worth hearing twice.", {"again": 30}),
    "Paradox": (700, "It never happened.", {"back": 25}),
    "Pocket": (600, "More room in there than you'd think. Never saw it.", {"holds": 300}),
    "Rat King": (750, "His Majesty's subjects hear everything.", {"news": 10}),
    "Rem": (500, "Shh. He's asleep. Nobody shouts.", {"cool": 25, "spare": 1}),
    "Seven": (700, "It hums. People pay up.", {"loud": 15, "job": 10}),
    "Shiv": (700, "Clean cut. He's proud of it.", {"great": 20}),
    "Silver": (600, "She's got rent to make.", {"loud": 10, "gift": 4}),
    "Sinclair": (650, "They love a trick. Both of them.", {"bet": 12, "back": 10}),
    "Solomon": (650, "He's seen you win already.", {"win": 8, "trust": 1}),
    "The Doorman": (650, "Excellent service.", {"job": 20, "warm": 1}),
    "Venator": (600, "He has a list. He prays for them too.", {"wanted": 15, "cool": 10}),
    "Victor": (500, "He always gets back up.", {"lost": 15}),
    "Vindicta": (700, "Every name in the drawer, madam.", {"wanted": 15, "again": 15}),
    "Violet": (650, "It sells itself.", {"gift": 6, "good": 8}),
    "Viscous": (600, "Very helpful. It drips.", {"job": 30}),
    "Vyper": (800, "She knows a cheaper way in.", {"dirt": 15}),
    "Warden": (600, "By the book. The book's fine.", {"good": 15}),
    "Wraith": (900, "The boss plays high.", {"bet": 20, "dirt": 5}),
    "Yamato": (800, "One perfect cut.", {"great": 12, "win": 6}),
}


def effect_words(does: dict) -> str:
    parts = (EFFECTS[key].format("one" if n == 1 else n) for key, n in does.items())
    return " ".join(part[:1].upper() + part[1:] for part in parts)


# --- The cursed set: broker_curses.py holds the deals, this file what they do to your things ---

LETS_GO_S = 7 * 86400             # he lets one match that you left go in so long. More often, and leaving would pay
PENDING_MOST = 40                 # matches he waits to hear about
LEAST_STAKE = 500                 # empty hands do not make a curse free
CASH_WAITS_S = 86400              # a match he never heard about keeps the coin's pot locked this long
PACT_COLD_S = 45 * 86400          # no Standard match for so long, and a curse lets go
PACT_PENDING_KEPT_S = 30 * 86400  # staying away for a few days is no way out
CURSE = "The Curse"               # the paper that hangs while one runs, and yours to keep after the first four
FOR_THE_PAPER = 4                 # different deals you have to lift for it. All of them, and he signs it
DEBT_WIPES, DEBT_WIPES_GREAT = 10, 20  # percent of the debt that a delivered contract takes off, on top of its pay

_PLACE = re.compile(
    r"\b(?:green|yellow|blue|purple|mid|middle|lanes?|jungle|base|bridge|shop|urn|rift|camps?|guardian|walker|shrine|patron|zip ?lines?|tunnels?|roof|left|right|side)\b", re.I)
_DETAIL = re.compile(r"\b(?:ult\w*|abilit\w+|souls|no stamina|low|half|first|max(?:ed|es|ing)?|bought|buys?|buying|has|built|building|\d+)\b", re.I)


def wanted(day: str, heroes) -> list[str]:
    """The names he pays double for today. The same for everybody, all day."""
    heroes = sorted(heroes)
    return sorted(random.Random(f"wanted {day}").sample(heroes, min(WANTED_COUNT, len(heroes))))


def worth(note: str, has_deed: bool, names_item: bool) -> int:
    """Who, what they did, where, and with what: each part makes a note worth more."""
    return NEWS_BASE + NEWS_DETAIL * sum((has_deed, bool(_PLACE.search(note)), names_item or bool(_DETAIL.search(note))))


def bar(order: str, seconds: float) -> tuple[float, float]:
    """What counts as good and as great after so long. Between the measured lengths it moves in a straight line."""
    rows, minutes = _BARS[order], seconds / 60
    if minutes <= rows[0][0] or minutes >= rows[-1][0]:
        row = rows[0] if minutes <= rows[0][0] else rows[-1]
        return row[1] * minutes / row[0], row[2] * minutes / row[0]
    low, high = next((a, b) for a, b in zip(rows, rows[1:]) if a[0] <= minutes <= b[0])
    part = (minutes - low[0]) / (high[0] - low[0])
    return low[1] + (high[1] - low[1]) * part, low[2] + (high[2] - low[2]) * part


def _whole(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and abs(value) < 10**9


def _one_of(value, names) -> bool:
    return isinstance(value, str) and value in names


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and abs(value) < 1e12


def counts(match: dict, left_too: bool = False) -> bool:
    """An ordinary match, long enough to prove something, and not one you left (unless left_too)."""
    needs = ("match_duration_s", "player_kills", "player_deaths", "player_assists", "net_worth")
    return (
        all(_whole(match.get(key)) for key in needs) and match.get("game_mode") == 1 and match.get("match_mode") not in NO_MATCHMAKING
        and match["match_duration_s"] >= SHORTEST_S and (left_too or not match.get("abandoned_time_s")) and match.get("player_match_outcome") not in (0, 3, 4)
    )


def has_won(match: dict) -> bool:
    return match.get("match_result") in (0, 1) and match.get("match_result") == match.get("player_team")


def is_standard(match: dict) -> bool:
    """Only when the history says so. Whatever it does not name is treated like Ranked."""
    return match.get("game_mode") == 1 and match.get("match_mode") == STANDARD


def grade_ranked(order: str, match: dict) -> tuple[int, str]:
    """The same for Ranked: (0 lost, 1 won, 2 won with the rest of it, -1 does not count; what he says about it)."""
    if not counts(match):
        return -1, ""
    if not has_won(match):
        return 0, "Your team lost. It costs you nothing here."
    good, _ = bar("quiet" if order == "stand" else "hands", match["match_duration_s"])
    deaths, assists = match["player_deaths"], match["player_assists"]
    if order == "stand":
        return 1 + (deaths <= good), f"You won, and died {deaths} time{'s' * (deaths != 1)}."
    return (1 + (assists >= good), f"You won, with {assists} assists.") if order == "hands" else (1, "You won.")


def grade(order: str, match: dict, left_too: bool = False) -> tuple[int, str]:
    """
    (0 not delivered, 1 good, 2 great, -1 does not count; what he says about it), from one entry of the public history.
    Only ordinary matches count, and one you left only with left_too.
    """
    if order not in WORK or not counts(match, left_too):
        return -1, ""
    good, great = bar(order, match["match_duration_s"])
    if order == "quiet":
        done = match["player_deaths"]
        level = 2 if done <= great else 1 if done <= good else 0
        return level, "You never died." if not done else f"You died {done} time{'s' * (done != 1)}."
    done = match["net_worth"] if order == "greedy" else match["player_kills"] + match["player_assists"]
    level = 2 if done >= great else 1 if done >= good else 0
    return level, f"You made {done // 1000}k souls." if order == "greedy" else f"{done} kills and assists."


class Goods:
    """Your rank, what you own and wear, and the contract you are on. UI thread only."""

    def __init__(self, heroes, old_stash: dict, practice: bool = False):
        self.heroes, self.practice = sorted(heroes), practice
        self.book = self._read(old_stash)
        self.verdict: tuple = ()  # ("lifted" or "broken", pact key, its stake) when the last settled match ended a curse, ("left", key, 0) when he let one go
        self.side = 0             # Souls a curse gave or took in the last settled match, next to the contract
        self.leak = 0             # percent of your Souls that leaked out of the moth purse
        self.mode = ""            # "Ranked" or "Standard" while a match runs and he knows
        self._owed = 0            # what a curse adds to the news he just took, paid once he has seen the match
        self.extra = 0            # what your things brought in the last settled match, next to the contract
        self.me = ""              # the hero you play
        self._on_the_watch: list[str] = []  # bought while the watch that just ended was running, and what it cost
        self._it_cost = 0
        if self.book["pact"] and self.book["night"] and not self.book["night"].get("over") and not practice:
            self.hand_in(self.book["night"]["match_id"])  # closing him in the middle of a match is no way out either

    # --- The file ---

    def _read(self, old_stash: dict) -> dict:
        sold, bought = (old_stash.get(key, 0) for key in ("intel_sold", "tips_bought"))
        sold, bought = (max(0, int(n)) if _number(n) else 0 for n in (sold, bought))
        empty = {
            "trust": min(TRUST_FOR_OLD_TRADES, sold + 2 * bought), "spent": 100 * bought, "owned": [], "paper": "match", "hat": "",
            "done": {}, "work": "quiet", "ranked_work": "win", "week": -10**6, "night": {}, "heard": {}, "pending": [], "settled": [], "pact": {}, "lifted": [], "debt": 0,
            "signed_on": {}, "lifted_in": {}, "let_go": 0.0,
        }
        if self.practice:  # the demo shows a shop with something in it
            return {**empty, "trust": 70, "spent": 1500, "owned": ["paper:Mina", "radio", "neon", "cat", "wall_safe"],
                    "done": {"Mina": 2, "Haze": 1}}
        try:
            data = json.loads(GOODS_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            return empty
        if not isinstance(data, dict):
            return empty
        book = {key: data[key] if isinstance(data.get(key), type(value)) else value for key, value in empty.items()}
        for key in ("trust", "spent"):
            book[key] = max(0, book[key]) if _whole(book[key]) else empty[key]
        book["owned"] = list(dict.fromkeys(x for x in book["owned"] if isinstance(x, str) and self.ware(x)))
        book["done"] = {h: n for h, n in book["done"].items() if h in self.heroes and _whole(n) and n > 0}
        book["heard"] = {h: [at for at in ats if _number(at)] for h, ats in book["heard"].items() if isinstance(ats, list)}
        book["pending"] = [
            p for p in book["pending"] if isinstance(p, dict) and isinstance(p.get("match_id"), str) and _one_of(p.get("work"), WORK)
            and _whole(p.get("news")) and _number(p.get("at"))
        ][-PENDING_MOST:]
        pact = book["pact"]
        if not (_one_of(pact.get("key"), PACTS) and _whole(pact.get("loss")) and pact["loss"] > 0 and _whole(pact.get("kept")) and pact["kept"] >= 0 and isinstance(pact.get("seen"), list)
                and isinstance(pact.get("catch"), list) and all(_one_of(x, CATCHES) for x in pact["catch"]) and isinstance(pact.get("hero"), str)):
            book["pact"] = pact = {}
        if pact:  # one signed before the numbers changed every week has none
            first = {name: values[0] for name, values in PACTS[pact["key"]].terms.items()}
            saved = pact["terms"] if isinstance(pact.get("terms"), dict) else {}
            pact["terms"] = {name: saved[name] if _whole(saved.get(name)) and saved[name] > 0 else value for name, value in first.items()}
            pact["pot"], pact["paid"] = (max(0, pact[x]) if _whole(pact.get(x)) else 0 for x in ("pot", "paid"))
            pact["pawn"] = pact["pawn"] if isinstance(pact.get("pawn"), str) and self.ware(pact["pawn"]) else ""
            pact["at"] = pact["at"] if _number(pact.get("at")) else time.time()
        if pact and pact["key"] != "blood_ink" and not _whole(pact.get("played")):
            book["pact"] = pact = {}  # signed when all four were the same deal: that one is off, and nobody owes anything
        if pact:
            pact["left"] = max(0, pact["left"]) if _whole(pact.get("left")) else 0
            pact["played"] = max(0, pact["played"]) if _whole(pact.get("played")) else pact["kept"]
            pact["bought"] = [x for x in pact["bought"] if isinstance(x, str)] if isinstance(pact.get("bought"), list) else []
            pact["cost"] = max(0, pact["cost"]) if _whole(pact.get("cost")) else 0
        book["signed_on"] = {k: day for k, day in book["signed_on"].items() if k in PACTS and isinstance(day, str)}
        book["lifted_in"] = {k: week for k, week in book["lifted_in"].items() if k in PACTS and _whole(week)}
        book["let_go"] = book["let_go"] if _number(book["let_go"]) else 0.0
        book["lifted"] = list(dict.fromkeys(x for x in book["lifted"] if isinstance(x, str) and x in PACTS))  # in the order you lifted them
        book["week"] = book["week"] if _whole(book["week"]) else empty["week"]
        if book["ranked_work"] not in RANKED_WORK:
            book["ranked_work"] = "win"
        book["debt"] = max(0, book["debt"]) if _whole(book["debt"]) else 0
        book["settled"] = [x for x in book["settled"] if isinstance(x, str)][-20:]
        night = book["night"]
        if not (isinstance(night.get("match_id"), str) and all(_whole(night.get(k)) for k in ("news", "paid", "jobs")) and _number(night.get("at"))):
            book["night"] = night = {}
        if night:
            night["due"] = night["due"] if _whole(night.get("due")) else 0
            night["names"] = [x for x in night["names"] if isinstance(x, str)] if isinstance(night.get("names"), list) else []
        if book["work"] not in WORK:
            book["work"] = "quiet"
        if book["paper"] not in ("", "match") and f"paper:{book['paper']}" not in book["owned"]:
            book["paper"] = "match"
        if book["hat"] not in book["owned"]:
            book["hat"] = ""
        return book

    def save(self):
        if self.practice or not is_open():
            return
        try:
            write_json(GOODS_PATH, self.book)
        except OSError as e:
            print(f"[broker_goods] Could not save: {e}", flush=True)

    # --- Rank and room ---

    def rank(self) -> int:
        """Index in RANKS: the last one you have both the trust and the spending for."""
        return max(i for i, r in enumerate(RANKS) if self.book["trust"] >= r.trust and self.book["spent"] >= r.spent)

    def room(self) -> int:
        """How many Souls your purse holds."""
        return RANKS[self.rank()].holds + self.sway("holds")

    # --- What your things do ---

    def sway(self, effect: str, me: str | None = None) -> int:
        """All your things together on one effect: what stands in the shop, the hat he wears, the paper that hangs. me: as whom you played."""
        if not is_open():
            return 0
        book = self.book
        keys = [x for x in book["owned"] if x in WARES and WARES[x].kind != "hat" or x == book["hat"]]
        paper = f"paper:{self.paper_for(self.me if me is None else me)}"
        if self.owns(paper):
            keys.append(paper)
        return sum(self.ware(x).does.get(effect, 0) for x in keys)

    def fits(self, souls: int, more: int) -> int:
        """How much of a payment still fits. What you already carry above the limit stays yours."""
        if not is_open():
            return more
        if self.is_boosted() and self.mode != "Ranked":  # such a curse pays past any purse
            return more
        return max(0, min(more, self.room() - souls))

    def boosted(self, souls: int) -> int:
        """What an earning comes to while blood ink or the moth purse runs."""
        return souls + souls * BOOST.get(self.book["pact"].get("key"), 0) // 100

    def is_boosted(self) -> bool:
        return self.book["pact"].get("key") in BOOST

    def runs(self, key: str) -> bool:
        return self.book["pact"].get("key") == key

    def acts(self, key: str) -> bool:
        """It runs, and this is not a Ranked match, where every curse sleeps."""
        return self.runs(key) and self.mode != "Ranked"

    def due_later(self, souls: int):
        """A curse's extra on something you earned in this match. He pays it once the history says it was no Ranked match."""
        if self.is_boosted() and self.book["night"]:
            self.book["night"]["due"] = self.book["night"].get("due", 0) + self.boosted(souls) - souls
            self.save()

    def next_rank(self) -> str:
        """What is missing for the next one, "" at the top."""
        at = self.rank()
        if at + 1 == len(RANKS):
            return ""
        up = RANKS[at + 1]
        trust, spent = up.trust - self.book["trust"], up.spent - self.book["spent"]
        parts = [f"{trust} more trust" if trust > 0 else "", f"{spent} Souls spent" if spent > 0 else ""]
        return f"{up.name}: {' and '.join(filter(None, parts))} to go."

    def close(self) -> str:
        """Why his shelf cannot be closed now, "" when it is. Call it while the switch is still on."""
        if self.book["pact"]:
            return "Not while a curse runs."
        if self.book["debt"]:
            return "Pay what you owe me first."
        self.book["night"] = {}  # the contract of a match that still runs
        self.save()
        return ""

    def trusted(self, by: int):
        if not is_open():
            return
        self.book["trust"] += by
        self.save()

    def spent(self, souls: int):
        if not is_open():
            return
        self.book["spent"] += souls
        self.save()

    # --- News ---

    def start(self, match_id: str):
        """A match began, or the app was restarted in the middle of one: then the count goes on."""
        if not is_open():
            return
        night = self.book["night"]
        if self.book["pact"] and night and not night.get("over") and match_id.isdigit() and night["match_id"] != match_id:
            self.hand_in(night["match_id"])
        same = night and (night["match_id"] == match_id or "?" in (night["match_id"], match_id)
                          and not night.get("over") and time.time() - night["at"] < 5400)
        if same:
            night["match_id"] = match_id if match_id != "?" else night["match_id"]
            night.pop("over", None)
        else:
            self.book["night"] = {"match_id": match_id, "news": 0, "paid": 0, "jobs": 0, "at": time.time()}
        self.save()

    def named(self, match_id: str, before: str = "?"):
        """The match he only knew as "?", or by a misread number, has an ID now."""
        if self.book["night"] and self.book["night"].get("match_id") in ("?", before):
            self.book["night"]["match_id"] = match_id
            self.save()

    def _fresh(self, hero: str) -> int:
        return sum(0 <= time.time() - at < STALE_S for at in self.book["heard"].get(hero, ()))

    def wanted(self) -> list[str]:
        return [] if not is_open() else wanted(time.strftime("%Y-%m-%d"), self.heroes)

    def quote(self, hero: str, base: int, is_live: bool, souls: int) -> tuple[int, str]:
        """(Souls for this piece of news, why it pays nothing). "": it pays. hero: "" for news about the map."""
        night = self.book["night"]
        if not is_open():
            return base * PLAIN_TIMES, ""
        if not is_live or not night:
            return 0, "no_match"
        most, self._owed = NEWS_MOST + self.sway("most"), 0
        if night["paid"] >= most:
            return 0, "enough"
        glut = GLUT * max(0, 100 - self.sway("again")) / 100
        pay = base * (WANTED_PAYS * (100 + self.sway("wanted")) / 100 if hero in self.wanted() else 1) / (1 + glut * self._fresh(hero))
        pay = max(5, round(pay * (100 + self.sway("news") + (0 if hero else self.sway("map"))) / 100))
        pay = min(pay, most - night["paid"])
        fits, self._owed = self.fits(souls, pay), pay if self.is_boosted() else 0
        return fits, "" if fits else "full"

    def heard(self, hero: str, pay: int, why: str):
        """He took it. News he had no room to pay for still counts for your name and your contract."""
        if why not in ("", "full") or not self.book["night"] or not is_open():
            return
        night, ats = self.book["night"], self.book["heard"]
        for name in list(ats):
            ats[name] = [at for at in ats[name] if 0 <= time.time() - at < STALE_S]
            if not ats[name]:
                del ats[name]
        ats.setdefault(hero, []).append(time.time())
        night["news"] += 1
        night["paid"] += pay or 5  # news a full purse had no room for still uses up the night
        if hero and hero not in night.setdefault("names", []):
            night["names"].append(hero)
        self.due_later(self._owed)
        self._owed = 0
        if night["news"] <= 4:
            self.book["trust"] += 1
        self.save()

    def may_promise(self) -> bool:
        return not self.book["night"] or self.book["night"]["jobs"] < JOBS_A_MATCH + self.sway("jobs")

    def promised(self):
        if self.book["night"]:
            self.book["night"]["jobs"] += 1
            self.save()

    # --- Contracts ---

    def pick_work(self, order: str):
        if order in WORK and not self.is_caught("order"):
            self.book["work"] = order
            self.save()
        elif order in RANKED_WORK:
            self.book["ranked_work"] = order
            self.save()

    def asked(self) -> tuple[str, str]:
        """(name, words) of the contract that counts in the match you are in, or in the next one."""
        return RANKED_WORK[self.book["ranked_work"]] if self.mode == "Ranked" else WORK[self.book["work"]]

    def hand_in(self, match_id: str):
        """The match is over for you. What you did in it is looked up later."""
        night = self.book["night"]
        if not night or night["match_id"] != match_id or not is_open():
            return
        night["over"] = True
        if match_id.isdigit() and match_id not in self.book["settled"]:
            before = next((p for p in self.book["pending"] if p["match_id"] == match_id), None)  # you were gone for a while and came back
            others = [p for p in self.book["pending"] if p is not before]
            order = before["work"] if before and self.is_caught("order") else self.book["work"]  # he had picked the next one by then
            self.book["pending"] = [*others, {"match_id": match_id, "work": order, "ranked": self.book["ranked_work"], "news": night["news"],
                                                "names": len(night.get("names", ())), "due": night.get("due", 0), "at": time.time()}][-PENDING_MOST:]
            pact = self.book["pact"]
            if pact and match_id not in pact["seen"]:
                pact["seen"].append(match_id)
                self._roll_order()
        self.save()

    def settle(self, match: dict, hero: str) -> tuple[int, int, str, str] | None:
        """(Souls, level, what you did, hero whose paper was just signed) for a match in the public history, None when it is no contract."""
        if not is_open():
            return None  # it waits on his list
        match_id = str(match.get("match_id"))
        work = next((p for p in self.book["pending"] if p["match_id"] == match_id), None)
        if work is None:
            return None
        self.book["pending"].remove(work)
        self.book["settled"] = [*self.book["settled"], match_id][-20:]
        in_standard = is_standard(match)
        order = work["work"] if in_standard else work["ranked"] if _one_of(work.get("ranked"), RANKED_WORK) else "win"
        was_judged = False
        level, did = grade(order, match) if in_standard else grade_ranked(order, match)
        pay, signed, self.verdict, self.extra, self.side, self.leak = 0, "", (), 0, 0, 0
        on = lambda effect: self.sway(effect, hero)
        if level >= 0:
            self.extra = on("gift")
        if level > 0:
            percent = 100 + on({"stand": "quiet", "hands": "loud"}.get(order, order) if order != "win" else "good") + on("great" if level == 2 else "good") * (order != "win")
            pays = RANKED_PAYS.get(order, (GOOD_PAY, GREAT_PAY))[level - 1] * percent // 100
            pay = pays + (on("win") if not in_standard else WIN_BONUS + on("win") if has_won(match) else on("lost"))
            if in_standard and work["news"] < NEWS_FOR_FULL_PAY:  # nobody has to type in a Ranked match
                pay //= 2
                did += " You told me nothing, so half."
            self.book["trust"] += 2 + level + on("trust")
            if hero in self.heroes:
                self.book["done"][hero] = self.book["done"].get(hero, 0) + 1
                signed = hero if self.book["done"][hero] == SIGNED_AT and self.owns(f"paper:{hero}") else ""
        if match_id in self.book["pact"].get("seen", ()):  # not for a match from before you signed
            self.book["pact"]["seen"].remove(match_id)
            if in_standard:
                full = self.boosted(pay)
                news = self._judge_pact(match_id, match, hero, work, pay)
                was_judged, did = bool(news), " ".join(filter(None, (did, news)))
                pay = pay if self.verdict[:1] == ("broken",) else full
            elif level >= 0:
                did += " Your curse slept through it."
        self.save()
        return None if level < 0 and not self.verdict and not was_judged else (pay, max(level, 0), did, signed)

    # --- Curses ---

    def is_caught(self, catch: str) -> bool:
        return catch in self.book["pact"].get("catch", ()) and not (catch == "shut" and self.mode == "Ranked")

    def catch_of(self, key: str) -> list[str]:
        """Blood ink comes with a catch. The same until midnight, so looking again does not find a better one."""
        rng = random.Random(f"catch {key} {time.strftime('%Y-%m-%d')}")
        return rng.sample(sorted(CATCHES), 1) if key == "blood_ink" else []

    @staticmethod
    def week() -> int:
        return broker_curses.week_of(date.today())

    def on_offer(self) -> list[str]:
        """This week's four. One from an older week stays beside them while it runs."""
        four, running = broker_curses.four(self.week()), self.book["pact"].get("key", "")
        return four if not running or running in four else [*four, running]

    def are_new(self) -> bool:
        """You have not looked at this week's four yet."""
        return self.book["week"] != self.week()

    def looked(self):
        if self.are_new():
            self.book["week"] = self.week()
            self.save()

    def face(self) -> str:
        return broker_curses.face_of(self.week(), self.heroes)

    def deal_of(self, key: str) -> tuple[dict, str, int]:
        """(this week's numbers, what it is about, that thing's price): your dearest thing, or the mask's paper."""
        about = f"paper:{self.face()}" if key == "wax_mask" else self.dearest()
        return broker_curses.terms_of(key, self.week()), about, self.ware(about).price if about else 0

    def stake_of(self, key: str, souls: int) -> int:
        """The Souls he takes if you fail, fixed when you sign. 1: he takes something else."""
        terms, _, price = self.deal_of(key)
        return broker_curses.stake(key, terms, souls, price, LEAST_STAKE)

    def dearest(self, but=()) -> str:
        """The best thing he can take from you. What no Souls can buy is safe."""
        mine = [x for x in self.book["owned"] if x not in but and x != f"paper:{CURSE}" and not (x not in WARES and self.is_signed(x[6:]))]
        return max(mine, key=lambda x: self.ware(x).price, default="")

    def take_back(self, and_best: bool = True) -> list[str]:
        """Everything you bought on a curse goes, and with and_best your best thing too. Returns their names."""
        gone = [x for x in self._on_the_watch if self.owns(x)]
        self.book["spent"] = max(0, self.book["spent"] - self._it_cost)  # what he takes back never went over the counter
        gone += [x for x in (self.dearest(gone),) if x and and_best]
        self._take_off(gone)
        self.save()
        return [self.ware(x).name for x in gone]

    def _take_off(self, gone: list[str]):
        book = self.book
        book["owned"] = [x for x in book["owned"] if x not in gone]
        book["hat"] = "" if book["hat"] in gone else book["hat"]
        book["paper"] = "match" if f"paper:{book['paper']}" in gone else book["paper"]

    def _roll_order(self):
        if self.is_caught("order"):
            self.book["work"] = random.choice([x for x in WORK if x != self.book["work"]])

    def was_signed_today(self, key: str) -> bool:
        return self.book["signed_on"].get(key) == time.strftime("%Y-%m-%d") and not self.practice

    def was_lifted_this_week(self, key: str) -> bool:
        """Each pays once a week, or the easiest of the four would be all anybody plays."""
        return self.book["lifted_in"].get(key) == self.week() and not self.practice

    def sign(self, key: str, souls: int):
        """The caller has asked twice, and pays out what you get for signing."""
        terms, thing, price = self.deal_of(key)
        if not self.practice:
            self.book["night"] = {}  # it starts with the next match
        self.book["pact"] = {
            "key": key, "loss": self.stake_of(key, souls), "kept": 0, "played": 0, "seen": [], "catch": self.catch_of(key),
            "hero": self.face() if key == "wax_mask" else "", "won": False, "left": 0, "bought": [], "cost": 0, "at": time.time(), "terms": terms,
            "pot": terms["wax"] if key == "black_candle" else broker_curses.ROPE_START if key == "frayed_rope" else 0, "paid": 0,
            "pawn": thing if key == "pawn_ticket" else "",
        }
        if key == "pawn_ticket":
            self._take_off([thing])
        self.book["signed_on"][key] = time.strftime("%Y-%m-%d")
        self._roll_order()
        self.save()

    def _judge_pact(self, match_id: str, match: dict, hero: str, work: dict, pay: int) -> str:
        """
        Sets self.verdict when this Standard match ends the curse, and self.side and self.leak to what it moves now.
        Returns why it broke, or how far you are. A crash ends nothing: the first match you leave does not count. Leave
        another one within a week, in this deal or the next, and it is judged by how it ended, or leaving would be the
        way out of every loss.
        """
        pact = self.book["pact"]
        levels = {order: grade(order, match, left_too=True)[0] for order in WORK}
        if levels["quiet"] < 0:
            return ""  # too short, or no ordinary match: it never happened
        pact["at"] = time.time()
        again = ""
        if match.get("abandoned_time_s"):
            pact["left"] += 1
            if not 0 <= time.time() - self.book["let_go"] < LETS_GO_S:
                self.book["let_go"] = time.time()
                self.verdict = ("left", pact["key"], 0)
                return f"{PACTS[pact['key']].name} still runs. Leave again within a week, and that match counts."
            again = "You left again, so this one counts. "
        key, due = pact["key"], work["due"] if _whole(work.get("due")) else 0
        names = work["names"] if _whole(work.get("names")) else 0
        seen = broker_curses.Seen(
            match_id, hero, has_won(match), levels[work["work"]], levels, match["player_deaths"], work["news"], names, pay, {x: WORK[x][0] for x in WORK})
        end, says, self.side = broker_curses.judge(pact, seen)
        self.side += due * (end != "broken")
        self.leak = pact["terms"].get("leaks", 0)
        if end:
            self._end_pact(end, pact)
        return (again + says).strip()

    def _end_pact(self, end: str, pact: dict):
        """end: "lifted", "broken", or "due" when it depends on what is in your purse."""
        key = pact["key"]
        gain = {"ferry_coin": pact["pot"], "black_candle": pact["pot"]}.get(key, pact["terms"].get("pays", 0) if key in ("glass_eye", "frayed_rope", "two_calf") else 0)
        self._on_the_watch, self._it_cost, self.book["pact"] = pact["bought"], pact["cost"], {}
        if end == "lifted":
            if key == "pawn_ticket" and not self.owns(pact["pawn"]):
                self.book["owned"].append(pact["pawn"])
            if key == "wax_mask":
                paper = f"paper:{pact['hero']}"
                gain = pact["terms"]["pays"] if self.owns(paper) else 0
                if not gain:
                    self.book["owned"].append(paper)
            self.lift(key)
        self.verdict = (end, key, gain if end == "lifted" and key != "bent_penny" else pact["loss"])

    def lift(self, key: str):
        if key not in self.book["lifted"]:
            self.book["lifted"].append(key)
        self.book["lifted_in"][key] = self.week()
        if len(self.book["lifted"]) >= FOR_THE_PAPER and not self.owns(f"paper:{CURSE}"):
            self.book["owned"].append(f"paper:{CURSE}")
        self.save()

    def why_not_cash(self) -> str:
        """Why you cannot take the coin's pot now, "" when you can."""
        pact = self.book["pact"]
        if not self.runs("ferry_coin") or pact["kept"] < broker_curses.COIN_WAITS:
            return "Two wins first."
        open_ones = [p for p in self.book["pending"] if p["match_id"] in pact["seen"] and time.time() - p["at"] < CASH_WAITS_S]
        return "I haven't heard how your last match went." if open_ones else ""

    def cash(self) -> int:
        """You take the pot and go. The caller has asked why_not_cash and pays."""
        pact = self.book["pact"]
        self._end_pact("lifted", pact)
        self.save()
        return pact["pot"]

    def owe(self, souls: int):
        """Your Souls after a loss: below zero it is a debt, and contracts take it off."""
        self.book["debt"] = max(0, -souls)
        self.save()

    def wipe(self, level: int, souls: int) -> int:
        """What a delivered contract takes off your debt, as Souls. Ten good ones clear any debt."""
        if souls >= 0:
            if self.book["debt"]:
                self.book["debt"] = 0
                self.save()
            return 0
        part = DEBT_WIPES_GREAT if level == 2 else DEBT_WIPES
        return min(-souls, max(1, -(-max(self.book["debt"], LEAST_STAKE) * part // 100)))

    def pact_words(self) -> str:
        """Where you stand with the one you signed."""
        pact = self.book["pact"]
        if not pact:
            return ""
        says = broker_curses.status(pact, WORK[self.book["work"]][1], self.ware(pact["pawn"]).name if pact["pawn"] else "")
        return f"{says} Asleep: this one's Ranked." if self.mode == "Ranked" else says

    def drop_old_work(self):
        if not is_open():
            return
        pact = self.book["pact"]
        if pact and time.time() - pact["at"] > PACT_COLD_S and not any(p["match_id"] in pact["seen"] for p in self.book["pending"]):
            if pact["pawn"] and not self.owns(pact["pawn"]):
                self.book["owned"].append(pact["pawn"])
            self.book["pact"] = pact = {}  # no Standard match in all that time: it went cold, and nobody owes anything
            self.save()
        seen = pact.get("seen", ())
        kept = [p for p in self.book["pending"] if 0 <= time.time() - p["at"] < (PACT_PENDING_KEPT_S if p["match_id"] in seen else PENDING_KEPT_S)]
        if kept != self.book["pending"]:
            self.book["pending"] = kept
            self.save()

    # --- The shelf ---

    def ware(self, key: str) -> Ware | None:
        if key in WARES:
            return WARES[key]
        hero = key[6:] if key.startswith("paper:") else ""
        if hero == CURSE:
            return Ware("The cursed paper", 0, 0, "paper", "Lift four, and it's yours. No Souls buy it.", {"news": 10, "great": 20})
        if hero not in self.heroes:
            return None
        price, says, does = HERO_PAPERS.get(hero, (PAPER_PRICE, "New in town.", {"news": 5}))
        return Ware(f"{hero}'s paper" if hero[-1:] != "s" else f"{hero}' paper", price, PAPER_RANK, "paper", says, does)

    def owns(self, key: str) -> bool:
        return key in self.book["owned"]

    def is_signed(self, hero: str) -> bool:
        """No Souls buy this one: a paper you own, and enough contracts as that hero."""
        if hero == CURSE:
            return self.owns(f"paper:{CURSE}") and len(self.book["lifted"]) == len(PACTS)
        return self.owns(f"paper:{hero}") and self.book["done"].get(hero, 0) >= SIGNED_AT

    def price(self, key: str, mood: str, bond: int) -> int:
        """Dearer when he does business with you and nothing else, cheaper for family."""
        cost = self.ware(key).price // (2 if self.runs("dead_watch") else 1)
        return cost * 5 // 4 if mood == "customer" else cost * 9 // 10 if bond == 4 else cost

    def missing(self, key: str) -> str:
        """Why he will not sell it yet, Souls aside. "" when he would."""
        ware = self.ware(key)
        if key == self.book["pact"].get("pawn"):
            return "It's in my drawer. Win it back."
        if self.runs("dead_watch"):
            return ""  # every lock on his shelf is open
        if self.rank() < ware.rank:
            return f"For a {RANKS[ware.rank].name} and up."
        if ware.kind == "paper" and not self.book["done"].get(key[6:]):
            return f"Deliver one contract as {key[6:]}."
        return ""

    def take(self, key: str, price: int):
        """It is yours and goes straight up. The caller has checked and charged."""
        self.book["owned"].append(key)
        self.book["spent"] += price
        if self.runs("dead_watch") or self.runs("shark_tooth"):
            self.book["pact"]["bought"].append(key)
            self.book["pact"]["cost"] += price
        if key in WARES and WARES[key].kind == "hat":
            self.book["hat"] = key
        elif key not in WARES and not self.book["paper"]:
            self.book["paper"] = "match"
        self.save()

    def use(self, key: str):
        """A hat goes on or off. A paper hangs when you play that hero, then always, then not at all."""
        kind = self.ware(key).kind
        if kind == "hat":
            self.book["hat"] = "" if self.book["hat"] == key else key
        elif kind == "paper":
            self.book["paper"] = {"": "match", key[6:]: ""}.get(self.book["paper"], key[6:])
        self.save()

    def use_words(self, key: str) -> str:
        """What the button for something you own says: the next thing it does."""
        kind = self.ware(key).kind
        if kind == "hat":
            return "Take it off" if self.book["hat"] == key else "Put it on"
        if kind == "paper":
            return {"": "Hang my hero's", key[6:]: "Take it down"}.get(self.book["paper"], "Hang it always")
        return ""

    def paper_for(self, me: str) -> str:
        """Whose paper hangs now. "match": that of the hero you play, when you own it. A running curse hangs its own."""
        if not is_open():
            return ""
        if self.book["pact"]:
            return CURSE
        hero = me if self.book["paper"] == "match" else self.book["paper"]
        return hero if self.owns(f"paper:{hero}") else ""
