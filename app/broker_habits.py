"""
How you usually build a hero, and after each purchase one verdict: stay on it, or take a counter first.

Your games come from the public match history (api.deadlock-api.com) for the Steam account the overlay
already found, with the builds you published yourself. A hidden profile, a new hero or no network
falls back to the standard build. No Qt in here; load() is the only thing that uses the network.
"""
import calendar
import json
import math
import time
from pathlib import Path

import broker_live

HERE = Path(__file__).resolve().parent
COUNTERS_FILE = HERE / "broker_counters.json"
HABITS_FILE = HERE / "broker_habits.json"  # your own games: stays on this PC, never ships with the app
API = "https://api.deadlock-api.com/v1"

GAMES_LIMIT = 30          # newest games on the hero
FRESH_S = 2 * 3600        # ask again for a hero after this long
HALF_LIFE_DAYS = 21.0     # an old game counts half after three weeks
BUILD_WEIGHT = 0.4        # a build you published, next to a game you played yesterday (1.0)
STANDARD_WEIGHT = 0.05    # only decides when nothing of yours fits
YOURS_FROM_GAMES = 2      # games that must agree before he calls it your usual
FIRST_ITEM_S = 120        # until here he names the part you can pay for
PART_WINDOW_S = 240       # a part finished this soon is named by the item it becomes
LONG_PAST = 0.6           # an item you usually own by 60% of the time played was skipped or never read

LANE_ENDS_S = 540         # until here the enemies of your lane count in full, the others half
MIN_LIFT = 1.15           # how much more than usual a counter is bought against this team
MIN_NEED = 0.25           # share of strong players on your hero who buy it against this team
NEED_MARGIN = 0.9         # and it has to be about as common as the item it pushes back
BIG_COUNTER_FROM = {3200: (480, 0.6), 6400: (900, 0.7)}  # earliest second, and share of its usual minute
PRICIER_FROM_S = 300      # before this a counter never costs more than what it pushes back
MAX_TIMES_TOLD = 2        # an item you walked past twice is your call, or he cannot read it

TOO_EARLY_S = {3200: 180, 6400: 480}  # nobody owns one yet, so such a reading is wrong


def _read_json(path: Path, default):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, type(default)) else default
    except (OSError, ValueError, RecursionError):
        return default


_DATA = broker_live.fix_counters(_read_json(COUNTERS_FILE, {}))
_BY_ID = {int(i): row[0] for i, row in _DATA.get("items", {}).items()}
COST = {row[0]: row[1] for row in _DATA.get("items", {}).values()}
if not COST:  # without the counters he still knows your build and what things cost
    for _shelf, _names in broker_live.fix_ledger(_read_json(HERE / "deadlock_data.json", {})).get("shop_items", {}).items():
        COST.update({_name: int(_shelf.split("_")[0]) for _name in _names})
_PARTS = {row[0]: row[2] for row in _DATA.get("items", {}).values()}


def _all_parts(item: str) -> set[str]:
    parts: set[str] = set()
    todo = list(_PARTS.get(item, []))
    while todo:
        part = todo.pop()
        if part not in parts:
            parts.add(part)
            todo += _PARTS.get(part, [])
    return parts


PARTS_OF = {item: _all_parts(item) for item in COST}


def with_parts(owned) -> set[str]:
    """What you own and everything it was made from. Unknown names are dropped."""
    have = {item for item in owned if item in COST}
    return have.union(*(PARTS_OF[item] for item in have)) if have else have


# --- Your games ---

def _start_ts(value) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(calendar.timegm(time.strptime(str(value)[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S")))
    except ValueError:
        return 0.0


def _read_games(matches: list, account: int) -> list:
    """[[start, [[second, item], ...]], ...], newest first."""
    games = []
    for match in matches:
        for player in match.get("players") or []:
            if player.get("account_id") != account:
                continue
            buys, seen = [], set()
            for buy in sorted(player.get("items") or [], key=lambda b: b.get("game_time_s") or 0):
                name = _BY_ID.get(buy.get("item_id"))
                if name and name not in seen:
                    seen.add(name)
                    buys.append([int(buy.get("game_time_s") or 0), name])
            if len(buys) >= 3:  # less is a game someone left
                games.append([_start_ts(match.get("start_time")), buys])
    return sorted(games, key=lambda g: -g[0])


def _read_builds(found: list) -> list:
    """[[last updated, name, [items]], ...], newest first, without the parts marked optional."""
    builds = []
    for row in found:
        build = row.get("hero_build") or {}
        items = []
        for group in (build.get("details") or {}).get("mod_categories") or []:
            if group.get("optional"):
                continue
            named = [_BY_ID.get(mod.get("ability_id")) for mod in group.get("mods") or []]
            # A list in the shop is not in buying order, so cheap comes first.
            items += sorted((n for n in named if n and n not in items), key=lambda n: COST[n])
        if len(items) >= 3:
            builds.append([_start_ts(build.get("last_updated_timestamp")), str(build.get("name", "")), items])
    return sorted(builds, key=lambda b: -b[0])


class Habits:
    def __init__(self, get_json, save_json, file: Path = HABITS_FILE):
        """get_json(url) -> data or None when it failed. save_json(path, data)."""
        self._get, self._save, self._file = get_json, save_json, file
        self._book = self._check(_read_json(file, {}))

    @staticmethod
    def _check(book: dict) -> dict:
        """The saved file, or an empty book when it is damaged. It is only a copy of public data."""
        try:
            for hero in book["heroes"].values():
                float(hero["at"])
                for start, buys in hero["games"]:
                    float(start), [(second + 0, COST.get(name)) for second, name in buys]
                for updated, _, items in hero["builds"]:
                    float(updated), [COST.get(name) for name in items]
            return book if isinstance(book["account"], str) else {"account": "", "heroes": {}}
        except (AttributeError, KeyError, TypeError, ValueError):
            return {"account": "", "heroes": {}}

    def load(self, account: str, hero: str, hero_id: int) -> bool:
        """Off the UI thread. True when something new was learned. A failed request keeps the old games."""
        if not str(account).isdigit() or int(account) <= 0 or not hero:
            return False
        book = self._book
        if book["account"] != str(account):
            book = {"account": str(account), "heroes": {}}
        old = book["heroes"].get(hero, {})
        if time.time() - old.get("at", 0) < FRESH_S:
            return False
        try:
            matches = self._get(
                f"{API}/matches/metadata?account_ids={int(account)}&hero_ids={int(hero_id)}"
                "&only_filtered_players=true&include_info=true&include_player_info=true&include_player_items=true"
                f"&game_mode=normal&order_by=start_time&order_direction=desc&limit={GAMES_LIMIT}"
            )
            if not isinstance(matches, list):
                return False
            # hero_ids matches the lobby, not the player: keep only games where you were this hero.
            for match in matches:
                match["players"] = [p for p in match.get("players") or [] if p.get("hero_id") == int(hero_id)]
            games = _read_games(matches, int(account))
            found = self._get(f"{API}/builds?author_id={int(account)}&hero_id={int(hero_id)}&only_latest=true&limit=5")
            builds = _read_builds(found) if isinstance(found, list) else old.get("builds", [])
        except (AttributeError, KeyError, TypeError, ValueError) as e:
            print(f"[habits] The match history looked different than expected: {e!r}", flush=True)
            return False
        heroes = {**book["heroes"], hero: {"at": time.time(), "games": games, "builds": builds}}
        self._book = {"account": str(account), "heroes": heroes}  # one swap, safe to read meanwhile
        try:
            self._save(self._file, self._book)
        except OSError as e:
            print(f"[habits] Could not save your games: {e}", flush=True)
        return True

    def games(self, hero: str) -> list:
        games = self._book["heroes"].get(hero, {}).get("games", [])
        return [[start, [buy for buy in buys if buy[1] in COST]] for start, buys in games]  # saved before an item went

    def builds(self, hero: str) -> list:
        builds = self._book["heroes"].get(hero, {}).get("builds", [])
        return [[updated, name, [item for item in items if item in COST]] for updated, name, items in builds]

    # --- What you would buy next ---

    def _paths(self, hero: str, standard: list[str], now: float) -> list[tuple[str, float, list]]:
        def _age(ts):
            return 0.5 ** (max(0.0, now - ts) / 86400 / HALF_LIFE_DAYS)

        paths = [("yours", _age(start), buys) for start, buys in self.games(hero)]
        paths += [("published", BUILD_WEIGHT * _age(ts), [[None, i] for i in items]) for ts, _, items in self.builds(hero)]
        return paths + [("standard", STANDARD_WEIGHT, [[None, i] for i in standard if i in COST])]

    @staticmethod
    def _next_on(path: list, have: set[str], clock=None) -> tuple[str, float]:
        """
        The next item on one path, and how much of that path you have followed so far (0 to 1). Works
        from the point that fits your items best, so an item that was never read is not named again.
        """
        best, at, score = 0.0, 0, 0.0
        for n, (_, item) in enumerate(path, 1):
            score += 1.0 if item in have else -0.25
            if item in have and score >= best:
                best, at = score, n
        done = {item for _, item in path[:at]}
        rest = [
            (second, item) for second, item in path[at:]
            if item not in have and (clock is None or second is None or second >= clock * LONG_PAST)
        ]
        if not rest:
            return "", 0.0
        second, item = rest[0]
        for later, bigger in rest[1:4]:
            if later is None or second is None:  # a list without times: name the big one once it is in reach
                soon = clock is not None and clock >= BIG_COUNTER_FROM.get(COST[bigger], (0,))[0]
            else:
                soon = later - second <= PART_WINDOW_S
            if not have and clock is not None and clock < FIRST_ITEM_S and COST[bigger] > COST[item]:
                soon = False  # the first Souls pay for the part, not for what it becomes
            if item in PARTS_OF[bigger] and soon:
                item = bigger
        every = have | done
        return item, len(have & done) / len(every) if every else 1.0

    def usual_next(self, hero: str, owned, standard: list[str], clock=None, now: float | None = None,
                   yours: bool = True) -> tuple[str, str]:
        """(item, "yours" | "published" | "standard"), or ("", "") when every path is finished."""
        have, votes, backing = with_parts(owned), {}, {}
        for source, weight, path in self._paths(hero, standard, time.time() if now is None else now):
            if source != "standard" and not yours:
                continue
            item, fit = self._next_on(path, have, clock)
            if item:
                votes[item] = votes.get(item, 0.0) + weight * (0.15 + fit) ** 2
                backing.setdefault(item, []).append(source)
        if not votes:
            return "", ""
        item = max(votes, key=votes.get)
        if backing[item].count("yours") >= YOURS_FROM_GAMES:
            return item, "yours"
        return item, "published" if "published" in backing[item] else "standard"


# --- Stay, or a counter first ---

def counter_need(hero: str, item: str, enemies: list[str], lane=(), clock=None) -> tuple[float, float, list[str]]:
    """
    (need, lift, who it is for). need: share of strong players on your hero who would buy it against
    this team. lift: how much that is above usual. Checked on 1000 real matches: see the test notes.
    """
    usual = _DATA.get("rates", {}).get(hero, {}).get(item, 0.0)
    early = clock is not None and clock < LANE_ENDS_S and any(e in lane for e in enemies)
    total, pull = 0.0, {}
    for foe in dict.fromkeys(enemies):
        lift = math.log(max(0.05, _DATA.get("lifts", {}).get(foe, {}).get(item, 1.0)))
        pull[foe] = lift * (0.5 if early and foe not in lane else 1.0)
        total += pull[foe]
    if not 0 < usual < 1:
        return usual, math.exp(total), []
    odds = usual / (1 - usual) * math.exp(total)
    why = sorted((f for f in pull if pull[f] >= math.log(1.08)), key=lambda f: -pull[f])
    return odds / (1 + odds), math.exp(total), why[:2]


def _in_time(hero: str, item: str, clock) -> bool:
    """A big counter only from the time players of this hero start buying it."""
    if COST[item] not in BIG_COUNTER_FROM:
        return True
    earliest, share = BIG_COUNTER_FROM[COST[item]]
    minute = _DATA.get("times", {}).get(hero, {}).get(item)
    return clock is not None and minute is not None and clock >= max(earliest, share * minute * 60)


def best_counter(hero: str, planned: str, owned, enemies, lane=(), clock=None, skip=()) -> tuple[str, list[str]]:
    """The counter worth taking before the planned item, and who it is for. ("", []) means stay."""
    have = with_parts(owned)
    if not enemies or (planned and PARTS_OF.get(planned, set()) & with_parts(owned)):
        return "", []  # finishing what you started comes first
    hurry = clock is not None and clock < PRICIER_FROM_S
    planned_need = counter_need(hero, planned, enemies, lane, clock)[0] if planned else 0.0
    best = (0.0, "", [])
    for item in _DATA.get("times", {}).get(hero, {}):
        if item in have or item == planned or item in skip or item in PARTS_OF.get(planned, ()):
            continue
        if not _in_time(hero, item, clock) or (hurry and COST[item] > COST.get(planned, 0)):
            continue
        need, lift, why = counter_need(hero, item, enemies, lane, clock)
        if lift >= MIN_LIFT and need >= max(MIN_NEED, NEED_MARGIN * planned_need) and why:
            best = max(best, (need, item, why))
    return best[1], best[2]


class BuyAdvisor:
    """One verdict per purchase, with what he already told you this match in mind."""

    def __init__(self, habits: Habits):
        self.habits = habits
        self.new_match()

    def new_match(self):
        self._told: dict[str, int] = {}

    def fits(self, hero: str, item: str) -> bool:
        """False for an item nobody buys on this hero, you included: most likely a wrong reading."""
        usual = _DATA.get("rates", {}).get(hero)
        return not usual or item in usual or any(item == name for _, buys in self.habits.games(hero) for _, name in buys)

    def advise(self, hero: str, owned, enemies, lane, clock, standard: list[str], now: float | None = None,
               yours: bool = True) -> dict:
        """
        {"item", "cost", "instead", "why": [enemies], "source"}, or {} when there is nothing to name.
        "instead" is the planned item a counter pushes back, "" when he tells you to stay.
        """
        if not hero:
            return {}
        skip = {item for item, times in self._told.items() if times >= MAX_TIMES_TOLD}
        planned, source = self.habits.usual_next(hero, set(owned) | skip, standard, clock, now, yours)
        counter, why = best_counter(hero, planned, owned, list(enemies), lane, clock, skip)
        item = counter or planned
        if not item:
            return {}
        return {
            "item": item, "cost": COST[item], "instead": planned if counter else "", "why": why, "source": source,
        }

    def told(self, advice: dict):
        """He said it out loud."""
        if advice.get("item"):
            self._told[advice["item"]] = self._told.get(advice["item"], 0) + 1

    def has_told(self, item: str) -> bool:
        return item in self._told

    def pass_on(self, item: str):
        """You said no to it: he names something else for the rest of the match."""
        self._told[item] = MAX_TIMES_TOLD


STAY_LINES = ("Stick to it.", "Stay on it.", "Same as always.", "No need to change.")


def speak(advice: dict) -> tuple[str, str]:
    """(title, order) for the card."""
    item, cost = advice["item"], advice["cost"]
    if advice["why"]:
        who = " and ".join(advice["why"])
        if advice["instead"]:
            return "Change of plan", f"Get {item} ({cost}) for {who}. {advice['instead']} can wait."
        return "Next buy", f"Get {item} ({cost}) for {who}."
    if advice["source"] == "yours":
        return "Your usual", f"{STAY_LINES[sum(map(ord, item)) % len(STAY_LINES)]} Get {item} ({cost})."
    return "Next buy", f"Get {item} ({cost})."


def reason(advice: dict, hero: str, does: str = "") -> str:
    """What he says when you ask why."""
    if advice["why"]:
        why = f"Good players on {hero} take it against {' and '.join(advice['why'])}."
    elif advice["source"] == "yours":
        why = "It's what you buy next in your own games."
    else:
        why = "It's next in the build."
    return f"{does} {why}".strip()


# --- Purchases, as the item scanner sees them ---

STRANGE_LOOKS = 40  # at RESCAN_S or SCAN_S between two looks that is longer than anybody is dead


class PurchaseWatch:
    """
    Turns raw scans into purchases. An item counts once it was seen in two of the last three looks, so
    one bad reading never sets off advice. While something waits for its second look, look again soon.
    """

    def __init__(self):
        self.new_match()

    def new_match(self):
        self.owned: set[str] = set()
        self._looks: list[set[str]] = []
        self._worn: set[str] = set()  # what was in the bar when it was last surely yours
        self._strange = 0             # looks in a row at a bar that is not yours
        self.waiting = False

    def look(self, items, clock=None) -> set[str]:
        """Returns what you just bought. While you are dead the bar may be that of whoever you watch."""
        real = {
            i for i in items
            if i in COST and not (clock is not None and clock < TOO_EARLY_S.get(COST[i], 0))
        }
        if self._is_strange(real):
            self._strange += 1
            self._looks, self.waiting = [], False
            if self._strange < STRANGE_LOOKS:
                return set()
            self._worn = set()  # nobody stays dead that long: you sold the lot
        self._strange = 0
        self._looks = (self._looks + [real])[-3:]
        sure = {i for i in real if sum(i in look for look in self._looks) >= 2}
        new = sure - self.owned
        self.owned |= sure
        if len(real & self._worn) * 2 >= len(self._worn):  # else something covers the bar
            self._worn = {i for i in self._worn | sure if any(i in look for look in self._looks)}
        self.waiting = bool(real - self.owned)
        return new

    def _is_strange(self, real: set[str]) -> bool:
        """Most of what you wore is gone at once, and other things are there: that is somebody else's bar."""
        return len(self._worn) >= 2 and bool(real - self.owned) and len(real & self._worn) * 2 < len(self._worn)
