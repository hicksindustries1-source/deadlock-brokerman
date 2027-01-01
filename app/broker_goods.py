"""
What Souls are worth: how many your purse holds, what news pays, the work he hands out, and what he sells.

No Qt and no network in here. Souls are play money, earned by playing and by bringing him news. They cannot be
bought. His tips never depend on anything in this file: it only sells looks, and room for more Souls.

Kept in broker_goods.json. Delete it to start over; your Souls are in broker_stash.json.
"""
import json
import random
import re
import time
from pathlib import Path
from typing import NamedTuple

from live_api import write_json

GOODS_PATH = Path(__file__).resolve().parent / "broker_goods.json"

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

class Ware(NamedTuple):
    name: str
    price: int
    rank: int      # index in RANKS
    kind: str      # "safe", "piece" for the ledge, "hat"
    holds: int = 0
    says: str = ""


WARES = {
    "lockbox": Ware("Lockbox", 400, 0, "safe", 250, "Holds 250 more Souls."),
    "wall_safe": Ware("Wall safe", 1000, 1, "safe", 750, "Holds 750 more Souls."),
    "vault": Ware("The vault", 3000, 3, "safe", 2000, "Holds 2000 more Souls."),
    "radio": Ware("Radio", 300, 0, "piece", 0, "One station. It's always jazz."),
    "neon": Ware("Neon sign", 800, 1, "piece", 0, "Says OPEN. Most nights it's true."),
    "lamp": Ware("Glass lamp", 1500, 2, "piece", 0, "Fell off a church. Long story."),
    "cat": Ware("Shop cat", 1800, 2, "piece", 0, "Not for sale. She just likes you."),
    "sign": Ware("My brother's sign", 6000, 4, "piece", 0, "He's still looking for it."),
    "fedora": Ware("Fedora", 350, 0, "hat", 0, "Makes me look honest."),
    "top_hat": Ware("Top hat", 900, 1, "hat", 0, "For when the money's good."),
    "horns": Ware("Horns", 1500, 2, "hat", 0, "Don't ask whose."),
    "crown": Ware("Crown", 3000, 3, "hat", 0, "Slightly cursed."),
}
PAPER_PRICE, PAPER_RANK = 600, 1  # a hero's paper, once you have delivered a contract as that hero

# --- The cursed set. In the game his corrupted items come in four tiers, for free, each with a random catch. So do these. ---

class Pact(NamedTuple):
    name: str
    matches: int   # contracts to deliver, all of them
    percent: int   # so much more on everything you earn while it runs, and so much of your Souls gone when you fail
    catches: int
    says: str


PACTS = {
    "bent_penny": Pact("Bent penny", 1, 100, 0, "Lands on its edge. Nobody asks why."),
    "hollow_bell": Pact("Hollow bell", 2, 200, 1, "It only rings for somebody else."),
    "blood_ink": Pact("Blood ink", 3, 300, 1, "Sign here. Don't ask whose."),
    "dead_watch": Pact("Dead man's watch", 4, 400, 2, "Still running. He isn't."),
}
CATCHES = {
    "order": "I pick your contract, a new one every match.",
    "news": "Three pieces of news every match.",
    "face": "The same hero every match.",
    "shut": "No dirt and no bets until it's over.",
    "win": "Win at least one.",
}
LEAST_STAKE = 500                 # signing with empty hands does not make a curse free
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


def grade(order: str, match: dict) -> tuple[int, str]:
    """
    (0 not delivered, 1 good, 2 great, -1 does not count; what he says about it), from one entry of the public history.
    Only ordinary matches count, and never one you walked out of.
    """
    needs = ("match_duration_s", "player_kills", "player_deaths", "player_assists", "net_worth")
    if order not in _BARS or not all(_whole(match.get(key)) for key in needs):
        return -1, ""
    seconds = match["match_duration_s"]
    if match.get("game_mode") != 1 or seconds < SHORTEST_S or match.get("abandoned_time_s") or match.get("player_match_outcome") in (0, 3, 4):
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
        self.verdict: tuple = ()  # ("lifted" or "broken", pact key) when the last settled match ended a curse
        if self.book["pact"] and self.book["night"] and not self.book["night"].get("over") and not practice:
            self.hand_in(self.book["night"]["match_id"])  # closing him in the middle of a match is no way out either

    # --- The file ---

    def _read(self, old_stash: dict) -> dict:
        sold, bought = (old_stash.get(key, 0) for key in ("intel_sold", "tips_bought"))
        sold, bought = (max(0, int(n)) if _number(n) else 0 for n in (sold, bought))
        empty = {
            "trust": min(TRUST_FOR_OLD_TRADES, sold + 2 * bought), "spent": 100 * bought, "owned": [], "paper": "match", "hat": "",
            "done": {}, "work": "quiet", "night": {}, "heard": {}, "pending": [], "settled": [], "pact": {}, "lifted": [], "debt": 0,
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
            book["pact"] = {}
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
        if self.practice:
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
        return RANKS[self.rank()].holds + sum(WARES[x].holds for x in self.book["owned"] if x in WARES)

    def fits(self, souls: int, more: int) -> int:
        """How much of a payment still fits. What you already carry above the limit stays yours."""
        if self.book["pact"]:  # a curse pays past any purse
            return self.boosted(more)
        return max(0, min(more, self.room() - souls))

    def boosted(self, souls: int) -> int:
        """What an earning comes to while a curse runs."""
        pact = self.book["pact"]
        return souls + souls * PACTS[pact["key"]].percent // 100 if pact else souls

    def next_rank(self) -> str:
        """What is missing for the next one, "" at the top."""
        at = self.rank()
        if at + 1 == len(RANKS):
            return ""
        up = RANKS[at + 1]
        trust, spent = up.trust - self.book["trust"], up.spent - self.book["spent"]
        parts = [f"{trust} more trust" if trust > 0 else "", f"{spent} Souls spent" if spent > 0 else ""]
        return f"{up.name}: {' and '.join(filter(None, parts))} to go."

    def trusted(self, by: int):
        self.book["trust"] += by
        self.save()

    def spent(self, souls: int):
        self.book["spent"] += souls
        self.save()

    # --- News ---

    def start(self, match_id: str):
        """A match began, or the app was restarted in the middle of one: then the count goes on."""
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

    def named(self, match_id: str):
        """The match he only knew as "?" has an ID now."""
        if self.book["night"].get("match_id") == "?":
            self.book["night"]["match_id"] = match_id
            self.save()

    def _fresh(self, hero: str) -> int:
        return sum(0 <= time.time() - at < STALE_S for at in self.book["heard"].get(hero, ()))

    def wanted(self) -> list[str]:
        return wanted(time.strftime("%Y-%m-%d"), self.heroes)

    def quote(self, hero: str, base: int, is_live: bool, souls: int) -> tuple[int, str]:
        """(Souls for this piece of news, why it pays nothing). "": it pays. hero: "" for news about the map."""
        night = self.book["night"]
        if not is_live or not night:
            return 0, "no_match"
        most = self.boosted(NEWS_MOST)
        if night["paid"] >= most:
            return 0, "enough"
        pay = base * (WANTED_PAYS if hero in self.wanted() else 1) / (1 + GLUT * self._fresh(hero))
        pay = max(5, 5 * round(pay / 5))
        if self.book["pact"]:
            return min(self.boosted(pay), most - night["paid"]), ""
        fits = self.fits(souls, min(pay, most - night["paid"]))
        return fits, "" if fits else "full"

    def heard(self, hero: str, pay: int, why: str):
        """He took it. News he had no room to pay for still counts for your name and your contract."""
        if why not in ("", "full"):
            return
        night, ats = self.book["night"], self.book["heard"]
        for name in list(ats):
            ats[name] = [at for at in ats[name] if 0 <= time.time() - at < STALE_S]
            if not ats[name]:
                del ats[name]
        ats.setdefault(hero, []).append(time.time())
        night["news"] += 1
        night["paid"] += max(pay, 5)
        if night["news"] <= 4:
            self.book["trust"] += 1
        self.save()

    def may_promise(self) -> bool:
        return not self.book["night"] or self.book["night"]["jobs"] < JOBS_A_MATCH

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
        if not night or night["match_id"] != match_id:
            return
        night["over"] = True
        if match_id.isdigit() and match_id not in self.book["settled"]:
            others = [p for p in self.book["pending"] if p["match_id"] != match_id]
            self.book["pending"] = [*others, {"match_id": match_id, "work": self.book["work"], "news": night["news"], "at": time.time()}][-12:]
            pact = self.book["pact"]
            if pact and match_id not in pact["seen"]:
                pact["seen"].append(match_id)
                self._roll_order()
        self.save()

    def settle(self, match: dict, hero: str) -> tuple[int, int, str, str] | None:
        """(Souls, level, what you did, hero whose paper was just signed) for a match in the public history, None when it is no contract."""
        match_id = str(match.get("match_id"))
        work = next((p for p in self.book["pending"] if p["match_id"] == match_id), None)
        if work is None:
            return None
        self.book["pending"].remove(work)
        self.book["settled"] = [*self.book["settled"], match_id][-20:]
        level, did = grade(work["work"], match)
        pay, signed, self.verdict = 0, "", ()
        if level > 0:
            won = match.get("match_result") in (0, 1) and match.get("match_result") == match.get("player_team")
            pay = (0, GOOD_PAY, GREAT_PAY)[level] + WIN_BONUS * won
            if work["news"] < NEWS_FOR_FULL_PAY:
                pay //= 2
                did += " You told me nothing, so half."
            self.book["trust"] += 2 + level
            if hero in self.heroes:
                self.book["done"][hero] = self.book["done"].get(hero, 0) + 1
                signed = hero if self.book["done"][hero] == SIGNED_AT and self.owns(f"paper:{hero}") else ""
        if match_id in self.book["pact"].get("seen", ()):  # not for a match from before you signed
            pay = self.boosted(pay)
        did = " ".join(filter(None, (did, self._judge_pact(match_id, match, hero, level, work["news"]))))
        self.save()
        return None if level < 0 and not self.verdict else (pay, max(level, 0), did, signed)

    # --- Curses ---

    def is_caught(self, catch: str) -> bool:
        return catch in self.book["pact"].get("catch", ())

    def catch_of(self, key: str) -> list[str]:
        """Today's catch, the same until midnight, so looking again does not find a better one."""
        rng = random.Random(f"catch {key} {time.strftime('%Y-%m-%d')}")
        return sorted(rng.sample(sorted(CATCHES), PACTS[key].catches))

    def stake_of(self, key: str, souls: int) -> int:
        """What he takes if you fail. Fixed when you sign."""
        return PACTS[key].percent * max(souls, LEAST_STAKE) // 100

    def _roll_order(self):
        if self.is_caught("order"):
            self.book["work"] = random.choice([x for x in WORK if x != self.book["work"]])

    def sign(self, key: str, souls: int):
        """The caller has asked twice."""
        if not self.practice:
            self.book["night"] = {}  # it starts with the next match
        self.book["pact"] = {"key": key, "loss": self.stake_of(key, souls), "kept": 0, "seen": [], "catch": self.catch_of(key), "hero": "", "won": False, "at": time.time()}
        self._roll_order()
        self.save()

    def _judge_pact(self, match_id: str, match: dict, hero: str, level: int, news: int) -> str:
        """Sets self.verdict when this match ends the curse. Returns why it broke, or how far you are."""
        pact = self.book["pact"]
        if not pact or match_id not in pact["seen"]:
            return ""
        pact["seen"].remove(match_id)
        walked = match.get("game_mode") == 1 and bool(match.get("abandoned_time_s"))
        if level < 0 and not walked:
            return ""  # too short, or no ordinary match: it never happened
        key = pact["key"]
        pact["won"] = bool(pact.get("won")) or match.get("match_result") == match.get("player_team")
        pact["hero"] = pact["hero"] or hero
        is_last = pact["kept"] + 1 >= PACTS[key].matches
        why = (
            "You walked out." if walked else "" if not level
            else "I said three pieces of news." if self.is_caught("news") and news < 3
            else f"I said {pact['hero']} every match." if self.is_caught("face") and hero != pact["hero"]
            else "I said win one." if self.is_caught("win") and is_last and not pact["won"] else ""
        )
        if why or not level:
            self.verdict, self.book["pact"] = ("broken", key, pact["loss"]), {}
            return why
        pact["kept"] += 1
        if not is_last:
            return f"{pact['kept']} of {PACTS[key].matches}."
        self.verdict, self.book["pact"] = ("lifted", key, 0), {}
        if key not in self.book["lifted"]:
            self.book["lifted"].append(key)
        if len(self.book["lifted"]) == len(PACTS) and not self.owns(f"paper:{CURSE}"):
            self.book["owned"].append(f"paper:{CURSE}")
        return ""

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
        whole = PACTS[pact["key"]]
        face = f" As {pact['hero']}." if self.is_caught("face") and pact["hero"] else ""
        return f"{whole.name}: {pact['kept']} of {whole.matches}. {WORK[self.book['work']][1]}{face} " + " ".join(CATCHES[x] for x in pact["catch"] if x != "face" or not face)

    def drop_old_work(self):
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
            return Ware("The cursed paper", 0, 0, "paper")
        return Ware(f"{hero}'s paper" if hero[-1:] != "s" else f"{hero}' paper", PAPER_PRICE, PAPER_RANK, "paper") if hero in self.heroes else None

    def owns(self, key: str) -> bool:
        return key in self.book["owned"]

    def is_signed(self, hero: str) -> bool:
        """No Souls buy this one: a paper you own, and enough contracts as that hero."""
        return self.owns(f"paper:{hero}") and self.book["done"].get(hero, 0) >= SIGNED_AT

    def price(self, key: str, mood: str, bond: int) -> int:
        """Dearer when he does business with you and nothing else, cheaper for family."""
        cost = self.ware(key).price
        return cost * 5 // 4 if mood == "customer" else cost * 9 // 10 if bond == 4 else cost

    def missing(self, key: str) -> str:
        """Why he will not sell it yet, Souls aside. "" when he would."""
        ware = self.ware(key)
        if self.rank() < ware.rank:
            return f"For a {RANKS[ware.rank].name} and up."
        if ware.kind == "paper" and not self.book["done"].get(key[6:]):
            return f"Deliver one contract as {key[6:]}."
        return ""

    def take(self, key: str, price: int):
        """It is yours and goes straight up. The caller has checked and charged."""
        self.book["owned"].append(key)
        self.book["spent"] += price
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
        if self.book["pact"]:
            return CURSE
        hero = me if self.book["paper"] == "match" else self.book["paper"]
        return hero if self.owns(f"paper:{hero}") else ""
