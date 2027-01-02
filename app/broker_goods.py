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
from pathlib import Path
from typing import NamedTuple

import broker_switches
from live_api import write_json

GOODS_PATH = Path(__file__).resolve().parent / "broker_goods.json"
PLAIN_TIMES = 10  # with his shelf closed there is nothing to save up for and no limit, so everything pays this much more


def is_open() -> bool:
    """The switch "His shelf and Soul limits". Off: Souls are only for dirt and bets, without limits, ranks or contracts."""
    return broker_switches.on("souls")

# --- Your standing in the trade. It opens the shelf and holds more Souls, and it never goes down. ---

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
# Minutes played -> (good, great). Good is about the middle of all players, great the best quarter. From
# /v1/analytics/player-stats/metrics for 10 to 31 December 2026, matches of 25-35, 35-45 and 45-55 minutes.
_BARS = {
    "quiet": ((30, 5, 3), (40, 6, 4), (50, 7, 5)),
    "loud": ((30, 16, 22), (40, 19, 25), (50, 24, 30)),
    "greedy": ((30, 32768, 37632), (40, 44288, 50176), (50, 59136, 65536)),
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


# --- The cursed set. In the game his corrupted items come in four tiers, for free, each with its own catch. So do these. ---

class Pact(NamedTuple):
    name: str
    matches: int   # how long it lasts
    says: str


PACTS = {
    "bent_penny": Pact("Bent penny", 1, "Heads or tails. Nobody's seen it land."),         # all your Souls on one match
    "hollow_bell": Pact("Hollow bell", 3, "It rings when you stop talking."),             # free dirt, against what there is between you two
    "blood_ink": Pact("Blood ink", 3, "Sign here. Don't ask whose."),                     # four times the Souls, or a debt
    "dead_watch": Pact("Dead man's watch", 5, "Still running. He isn't."),                # his whole shelf at half price, or he takes it back
}
INK_PERCENT = 300                 # so much more on everything you earn, and so much of your Souls gone when you fail
BELL_NEWS = 3                     # pieces of news, every match
WATCH_WORK = 3                    # contracts to deliver before the watch runs out
CATCHES = {
    "order": "I pick your contract, a new one every match.",
    "news": "Three pieces of news every match.",
    "face": "The same hero every match.",
    "shut": "No dirt and no bets until it's over.",
    "win": "Win at least one.",
}
LEAST_STAKE = 500                 # empty hands do not make a curse free
PACT_PENDING_KEPT_S = 30 * 86400  # staying away for a few days is no way out
CURSE = "The Curse"               # the paper that hangs while one runs, and yours to keep after all four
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


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and abs(value) < 1e12


def grade(order: str, match: dict, left_too: bool = False) -> tuple[int, str]:
    """
    (0 not delivered, 1 good, 2 great, -1 does not count; what he says about it), from one entry of the public history.
    Only ordinary matches count, and one you left only with left_too.
    """
    needs = ("match_duration_s", "player_kills", "player_deaths", "player_assists", "net_worth")
    if order not in _BARS or not all(_whole(match.get(key)) for key in needs):
        return -1, ""
    seconds = match["match_duration_s"]
    if match.get("game_mode") != 1 or seconds < SHORTEST_S or match.get("abandoned_time_s") and not left_too or match.get("player_match_outcome") in (0, 3, 4):
        return -1, ""
    good, great = bar(order, seconds)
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
        self.extra = 0            # what your things brought in the last settled match, next to the contract
        self.me = ""              # the hero you play
        self._on_the_watch: list[str] = []  # bought while the watch that just ended was running
        if self.book["pact"] and self.book["night"] and not self.book["night"].get("over") and not practice:
            self.hand_in(self.book["night"]["match_id"])  # closing him in the middle of a match is no way out either

    # --- The file ---

    def _read(self, old_stash: dict) -> dict:
        sold, bought = (old_stash.get(key, 0) for key in ("intel_sold", "tips_bought"))
        sold, bought = (max(0, int(n)) if _number(n) else 0 for n in (sold, bought))
        empty = {
            "trust": min(TRUST_FOR_OLD_TRADES, sold + 2 * bought), "spent": 100 * bought, "owned": [], "paper": "match", "hat": "",
            "done": {}, "work": "quiet", "night": {}, "heard": {}, "pending": [], "settled": [], "pact": {}, "lifted": [], "debt": 0,
            "signed_on": {},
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
            p for p in book["pending"] if isinstance(p, dict) and isinstance(p.get("match_id"), str) and p.get("work") in WORK
            and _whole(p.get("news")) and _number(p.get("at"))
        ][-12:]
        pact = book["pact"]
        if not (pact.get("key") in PACTS and _whole(pact.get("loss")) and pact["loss"] > 0 and _whole(pact.get("kept")) and isinstance(pact.get("seen"), list)
                and isinstance(pact.get("catch"), list) and all(x in CATCHES for x in pact["catch"]) and isinstance(pact.get("hero"), str)):
            book["pact"] = pact = {}
        if pact and pact["key"] != "blood_ink" and not _whole(pact.get("played")):
            book["pact"] = pact = {}  # signed when all four were the same deal: that one is off, and nobody owes anything
        if pact:
            pact["left"] = pact["left"] if _whole(pact.get("left")) else 0
            pact["played"] = pact["played"] if _whole(pact.get("played")) else pact["kept"]
            pact["bought"] = [x for x in pact["bought"] if isinstance(x, str)] if isinstance(pact.get("bought"), list) else []
        book["signed_on"] = {k: day for k, day in book["signed_on"].items() if k in PACTS and isinstance(day, str)}
        book["lifted"] = [x for x in PACTS if x in book["lifted"]]
        book["debt"] = max(0, book["debt"]) if _whole(book["debt"]) else 0
        book["settled"] = [x for x in book["settled"] if isinstance(x, str)][-20:]
        night = book["night"]
        if not (isinstance(night.get("match_id"), str) and all(_whole(night.get(k)) for k in ("news", "paid", "jobs")) and _number(night.get("at"))):
            book["night"] = {}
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
        if self.is_inked():  # blood ink pays past any purse
            return self.boosted(more)
        return max(0, min(more, self.room() - souls))

    def boosted(self, souls: int) -> int:
        """What an earning comes to while blood ink runs."""
        return souls + souls * INK_PERCENT // 100 if self.is_inked() else souls

    def is_inked(self) -> bool:
        return self.runs("blood_ink")

    def runs(self, key: str) -> bool:
        return self.book["pact"].get("key") == key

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
        most = self.boosted(NEWS_MOST + self.sway("most"))
        if night["paid"] >= most:
            return 0, "enough"
        glut = GLUT * max(0, 100 - self.sway("again")) / 100
        pay = base * (WANTED_PAYS * (100 + self.sway("wanted")) / 100 if hero in self.wanted() else 1) / (1 + glut * self._fresh(hero))
        pay = max(5, round(pay * (100 + self.sway("news") + (0 if hero else self.sway("map"))) / 100))
        if self.is_inked():
            return min(self.boosted(pay), most - night["paid"]), ""
        fits = self.fits(souls, min(pay, most - night["paid"]))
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
            self.book["pending"] = [*others, {"match_id": match_id, "work": order, "news": night["news"], "at": time.time()}][-12:]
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
        level, did = grade(work["work"], match)
        pay, signed, self.verdict, self.extra = 0, "", (), 0
        on = lambda effect: self.sway(effect, hero)
        if level >= 0:
            self.extra = on("gift")
        if level > 0:
            won = match.get("match_result") in (0, 1) and match.get("match_result") == match.get("player_team")
            percent = 100 + on(work["work"]) + on("great" if level == 2 else "good")
            pay = (GOOD_PAY, GREAT_PAY)[level - 1] * percent // 100 + (WIN_BONUS + on("win") if won else on("lost"))
            if work["news"] < NEWS_FOR_FULL_PAY:
                pay //= 2
                did += " You told me nothing, so half."
            self.book["trust"] += 2 + level + on("trust")
            if hero in self.heroes:
                self.book["done"][hero] = self.book["done"].get(hero, 0) + 1
                signed = hero if self.book["done"][hero] == SIGNED_AT and self.owns(f"paper:{hero}") else ""
        if match_id in self.book["pact"].get("seen", ()):  # not for a match from before you signed
            pay = self.boosted(pay)
        did = " ".join(filter(None, (did, self._judge_pact(match_id, match, hero, work["work"], work["news"]))))
        self.save()
        return None if level < 0 and not self.verdict else (pay, max(level, 0), did, signed)

    # --- Curses ---

    def is_caught(self, catch: str) -> bool:
        return catch in self.book["pact"].get("catch", ())

    def catch_of(self, key: str) -> list[str]:
        """Blood ink comes with a catch. The same until midnight, so looking again does not find a better one."""
        rng = random.Random(f"catch {key} {time.strftime('%Y-%m-%d')}")
        return rng.sample(sorted(CATCHES), 1) if key == "blood_ink" else []

    def stake_of(self, key: str, souls: int) -> int:
        """The Souls he takes if you fail, fixed when you sign. The bell and the watch take something else."""
        return {"blood_ink": INK_PERCENT * max(souls, LEAST_STAKE) // 100, "bent_penny": souls}.get(key, 1)

    def dearest(self, but=()) -> str:
        """The best thing he can take from you. What no Souls can buy is safe."""
        mine = [x for x in self.book["owned"] if x not in but and x != f"paper:{CURSE}" and not (x not in WARES and self.is_signed(x[6:]))]
        return max(mine, key=lambda x: self.ware(x).price, default="")

    def take_back(self) -> list[str]:
        """The watch ran out: everything you bought on it goes, and your best thing with it. Returns their names."""
        gone = [x for x in self._on_the_watch if self.owns(x)]
        gone += [x for x in (self.dearest(gone),) if x]
        names = [self.ware(x).name for x in gone]
        book = self.book
        book["owned"] = [x for x in book["owned"] if x not in gone]
        book["hat"] = "" if book["hat"] in gone else book["hat"]
        book["paper"] = "match" if f"paper:{book['paper']}" in gone else book["paper"]
        self.save()
        return names

    def _roll_order(self):
        if self.is_caught("order"):
            self.book["work"] = random.choice([x for x in WORK if x != self.book["work"]])

    def was_signed_today(self, key: str) -> bool:
        return self.book["signed_on"].get(key) == time.strftime("%Y-%m-%d") and not self.practice

    def sign(self, key: str, souls: int):
        """The caller has asked twice."""
        if not self.practice:
            self.book["night"] = {}  # it starts with the next match
        self.book["pact"] = {
            "key": key, "loss": self.stake_of(key, souls), "kept": 0, "played": 0, "seen": [], "catch": self.catch_of(key),
            "hero": "", "won": False, "left": 0, "bought": [], "at": time.time(),
        }
        self.book["signed_on"][key] = time.strftime("%Y-%m-%d")
        self._roll_order()
        self.save()

    def _judge_pact(self, match_id: str, match: dict, hero: str, order: str, news: int) -> str:
        """
        Sets self.verdict when this match ends the curse. Returns why it broke, or how far you are.
        A crash ends nothing: the first match you leave does not count. From then on one you left is judged by how
        it ended, or leaving would be the way out of every loss.
        """
        pact = self.book["pact"]
        if not pact or match_id not in pact["seen"]:
            return ""
        pact["seen"].remove(match_id)
        level, _ = grade(order, match, left_too=True)
        if level < 0:
            return ""  # too short, or no ordinary match: it never happened
        if match.get("abandoned_time_s"):
            pact["left"] += 1
            if pact["left"] == 1:
                self.verdict = ("left", pact["key"], 0)
                return f"{PACTS[pact['key']].name} still runs. Next time you leave, that match counts."
        key, won = pact["key"], match.get("match_result") in (0, 1) and match.get("match_result") == match.get("player_team")
        pact["played"] += 1
        is_last = pact["played"] >= PACTS[key].matches
        broken, says, is_done = False, "", is_last
        if key == "bent_penny":
            broken, says = not won, "Heads." if won else "Tails."
        elif key == "hollow_bell":
            broken = news < BELL_NEWS
            says = "It went quiet, and the bell rang." if broken else f"{pact['played']} of {PACTS[key].matches} on the bell."
        elif key == "dead_watch":
            pact["kept"] += level > 0
            left = PACTS[key].matches - pact["played"]
            is_done = pact["kept"] >= WATCH_WORK
            broken = not is_done and pact["kept"] + left < WATCH_WORK
            says = "Time's up." if broken else f"{pact['kept']} of {WATCH_WORK} on the watch, {left} match{'es' * (left != 1)} left."
        else:
            pact["won"] = bool(pact.get("won")) or won
            pact["hero"] = pact["hero"] or hero
            says = (
                "" if not level else "I said three pieces of news." if self.is_caught("news") and news < 3
                else f"I said {pact['hero']} every match." if self.is_caught("face") and hero != pact["hero"]
                else "I said win one." if self.is_caught("win") and is_last and not pact["won"] else ""
            )
            broken = not level or bool(says)
            pact["kept"] += not broken
            says = says or ("" if broken else f"{pact['kept']} of {PACTS[key].matches}.")
        if not broken and not is_done:
            return says
        self.verdict, self._on_the_watch, self.book["pact"] = ("broken" if broken else "lifted", key, pact["loss"]), pact["bought"], {}
        if not broken and key not in self.book["lifted"]:
            self.book["lifted"].append(key)
            if len(self.book["lifted"]) == len(PACTS) and not self.owns(f"paper:{CURSE}"):
                self.book["owned"].append(f"paper:{CURSE}")
        return says if broken or key == "bent_penny" else ""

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
        key, whole = pact["key"], PACTS[pact["key"]]
        left = whole.matches - pact["played"]
        if key == "bent_penny":
            return f"{whole.name}: win your next match. {pact['loss']} Souls are on it."
        if key == "hollow_bell":
            return f"{whole.name}: {pact['played']} of {whole.matches}. Dirt's free. Three pieces of news every match, or it rings."
        if key == "dead_watch":
            return f"{whole.name}: {pact['kept']} of {WATCH_WORK} contracts, {left} match{'es' * (left != 1)} left. Everything's half price. {WORK[self.book['work']][1]}"
        face = f" As {pact['hero']}." if self.is_caught("face") and pact["hero"] else ""
        return f"{whole.name}: {pact['kept']} of {whole.matches}. {WORK[self.book['work']][1]}{face} " + " ".join(CATCHES[x] for x in pact["catch"] if x != "face" or not face)

    def drop_old_work(self):
        if not is_open():
            return
        seen = self.book["pact"].get("seen", ())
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
            return Ware("The cursed paper", 0, 0, "paper", "You lifted all four. Nobody else can have it.", {"news": 10, "great": 20})
        if hero not in self.heroes:
            return None
        price, says, does = HERO_PAPERS.get(hero, (PAPER_PRICE, "New in town.", {"news": 5}))
        return Ware(f"{hero}'s paper" if hero[-1:] != "s" else f"{hero}' paper", price, PAPER_RANK, "paper", says, does)

    def owns(self, key: str) -> bool:
        return key in self.book["owned"]

    def is_signed(self, hero: str) -> bool:
        """No Souls buy this one: a paper you own, and enough contracts as that hero."""
        return self.owns(f"paper:{hero}") and self.book["done"].get(hero, 0) >= SIGNED_AT

    def price(self, key: str, mood: str, bond: int) -> int:
        """Dearer when he does business with you and nothing else, cheaper for family."""
        cost = self.ware(key).price // (2 if self.runs("dead_watch") else 1)
        return cost * 5 // 4 if mood == "customer" else cost * 9 // 10 if bond == 4 else cost

    def missing(self, key: str) -> str:
        """Why he will not sell it yet, Souls aside. "" when he would."""
        ware = self.ware(key)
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
        if self.runs("dead_watch"):
            self.book["pact"]["bought"].append(key)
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
