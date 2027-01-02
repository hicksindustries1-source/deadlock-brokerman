"""
The Broker's calls for the next big fight: how to walk into the Rift or the Mid-Boss, and what
to buy for it, judged from who is in the match.

Local and instant: no network, no Ollama, no Qt. All wording and hero facts are in fight_calls.json.
"""
import json
import re
import zlib
from pathlib import Path
from typing import Optional

import broker_live
from broker_habits import with_parts

FIGHT_CALLS_FILE = Path(__file__).resolve().parent / "fight_calls.json"

PLACES = {"rift": "ring", "mid": "pit", "urn": "Urn"}
TITLES = {"rift": "RIFT", "mid": "MID-BOSS", "urn": "URN"}
URN_FIRST_S, URN_EVERY_S = 600, 300
# Before this, 6400 is not a realistic price for one item.
BIG_ITEM_FROM_S = 15 * 60
BIG_ITEM_COST = 6400
# The first Mid-Boss falls at about 28 minutes in a typical match, so the second call is a new angle.
MID_SECOND_CALL_S = 1650
OWN_ULT_WEIGHT = 7.5
ALLY_ULT_WEIGHT = 6.5
PAIR_BONUS = 1.4
# A soul lead (in thousands) from here on wins about two matches in three, so it leads the call.
LEAD_WORTH_SAYING = 5
# This many more down on one side decides the fight.
DEAD_WORTH_SAYING = 2
# Before this nobody takes the Mid-Boss, however many are down.
MID_FROM_S = 1200


def _load() -> dict:
    try:
        return broker_live.fix_fights(json.loads(FIGHT_CALLS_FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError) as e:
        print(f"[fight_calls] fight_calls.json could not be read: {e}", flush=True)
        return {}


DATA = _load()


def _key(name: str) -> str:
    return re.sub(r"^the\s+", "", name.strip().lower())


_HEROES = {_key(name): name for name in DATA.get("heroes", {})}


def known_heroes(names: list[str]) -> list[str]:
    """Names this file has facts on, spelled its way, without repeats. Unknown names are dropped."""
    found = [_HEROES[_key(n)] for n in names if _key(n) in _HEROES]
    return list(dict.fromkeys(found))


def suits(hero: str, item: str) -> bool:
    """False when players of this hero almost never buy the item. An unknown hero can buy anything."""
    return item not in DATA.get("rarely_bought", {}).get(hero, [])


def lane_order(enemy: str, hero: str, priced: bool = False) -> str:
    """One order against this enemy for a hero who has no use for the usual item."""
    data = DATA.get("heroes", {}).get(enemy)
    if not data:
        return ""
    for item, order in data["items"]:
        cost = DATA["items"][item]
        if suits(hero, item) and cost < BIG_ITEM_COST:
            return order.replace(item, f"{item} ({cost})", 1) if priced else order
    return data["lines"][0]


def rift_number(clock_s: Optional[float]) -> int:
    """Which Rift comes next: 0 is the first. Past the last known window it keeps the last number + 1."""
    windows = DATA.get("rift_windows_s", [])
    for i, (_, latest) in enumerate(windows):
        if clock_s is None or clock_s < latest:
            return i
    return len(windows)


def urn_number(clock_s: Optional[float]) -> int:
    """Which Urn comes next: 0 is the first, at 10:00. A minute after one landed the next one counts."""
    if clock_s is None or clock_s < URN_FIRST_S + 60:
        return 0
    return int((clock_s - URN_FIRST_S - 60) // URN_EVERY_S) + 1


def call_order(clock_s: Optional[float]) -> list[str]:
    """Every fight worth asking about, the next one first."""
    if clock_s is None:
        return ["rift", "mid", "urn"]
    if clock_s >= MID_FROM_S:  # around 21 minutes the Mid-Boss starts to fall
        return ["mid", "rift", "urn"]
    windows, number = DATA.get("rift_windows_s", []), rift_number(clock_s)
    rift_at = max(clock_s, windows[number][0]) if number < len(windows) else float("inf")
    urn_at = URN_FIRST_S + urn_number(clock_s) * URN_EVERY_S
    return ["rift", "urn", "mid"] if rift_at <= urn_at else ["urn", "rift", "mid"]


def _title(objective: str, number: int, clock_s: Optional[float] = None) -> str:
    windows = DATA.get("rift_windows_s", [])
    if objective == "urn":
        # They alternate between Yellow and Green, but a late delivery shifts the later ones.
        return f"{TITLES[objective]} • YELLOW, 10 MIN" if number == 0 else TITLES[objective]
    if objective == "rift" and number < len(windows):
        first, last = windows[number]
        if clock_s is not None and clock_s >= first:
            return f"{TITLES[objective]} • BY {last // 60} MIN"
        return f"{TITLES[objective]} • {first // 60} TO {last // 60} MIN"
    return TITLES[objective]


def _approaches(objective: str, me: str, allies: list[str], enemies: list[str], pick) -> list[tuple]:
    """(weight, order, heroes it is about), the most pressing first."""
    heroes, weights = DATA["heroes"], DATA["kind_weight"][objective]
    options = []
    by_kind: dict[str, list[str]] = {}
    for name in enemies:
        by_kind.setdefault(heroes[name]["kind"], []).append(name)
    for kind, names in by_kind.items():
        if len(names) > 1:
            a, b = names[:2]
            options.append((weights[kind] * PAIR_BONUS, pick(DATA["pairs"][kind]).format(a=a, b=b), [a, b]))
        options += [(weights[kind], pick(heroes[n]["lines"]), [n]) for n in names]
    openers = DATA["openers"]
    if me in openers:
        options.append((OWN_ULT_WEIGHT, f"Save {openers[me]} for the {PLACES[objective]}.", []))
    for ally in allies:
        if ally in openers and ally != me:
            options.append((ALLY_ULT_WEIGHT, f"Let {ally} go first. Follow {openers[ally]}.".replace("!.", "!"), []))
    return sorted(options, key=lambda o: -o[0])


def _purchase(names: list[str], owned: set[str], budget: int, me: str = "", tired=()) -> str:
    """The first counter for these heroes the player can use: one to buy, or one already owned to hold."""
    inside = with_parts(owned)  # an item built into a bigger one is off the row, but not missing
    for name in names:
        hero = DATA["heroes"][name]
        for item, order in hero["items"]:
            if item in owned:
                if item in DATA["active_items"]:
                    return f"Hold {item} for {name}."
                break  # this hero is covered
            if item in inside:
                break
            if item in tired:
                continue
            cost = DATA["items"][item]
            if cost > budget or not suits(me, item):
                continue
            if cost >= BIG_ITEM_COST:
                return f"Got {cost}? {order}"
            return order.replace(item, f"{item} ({cost})", 1)
    return ""


def _standing_order(objective: str, number: int, situation: dict, me: str, pick) -> tuple[str, bool]:
    """(order, whether it is about who is down right now) from souls and deaths, or ("", False)."""
    lines, clock = DATA.get("standing", {}).get(objective, {}), situation.get("clock")
    if not lines:
        return "", False
    windows = DATA.get("rift_windows_s", [])
    if clock is None:
        on_now = False
    elif objective == "mid":
        on_now = clock >= MID_FROM_S
    else:
        on_now = number < len(windows) and windows[number][0] <= clock <= windows[number][1]

    ours, theirs = situation.get("our_dead"), situation.get("their_dead")
    if on_now and ours is not None and theirs is not None:
        words = DATA["standing"]["count"]
        if theirs - ours >= DEAD_WORTH_SAYING and me not in situation.get("dead", []):
            return pick(lines["they_are_down"]).format(n=words[theirs]), True
        if ours - theirs >= DEAD_WORTH_SAYING:
            return pick(lines["we_are_down"]).format(n=words[ours]), True

    lead = situation.get("lead")
    if lead is not None and abs(lead) >= LEAD_WORTH_SAYING:
        return pick(lines["ahead" if lead > 0 else "behind"]).format(n=round(abs(lead))), False
    return "", False


def build_fight_call(objective: str, situation: dict) -> dict:
    """
    objective: "rift", "mid" or "urn".
    situation, every key optional:
      match_id   any text; keeps the wording steady within a match and different between matches
      clock      seconds into the match, None when unknown
      number     which one this is (0 = first); worked out from the clock when missing
      hero, allies, enemies   names; unknown ones are ignored
      items      the player's detected items
      tired      items he has named often enough in this match
      lead       our souls minus theirs, in thousands
      marked     enemies the player warned about, the worst first
      last_rift  (which one, "won" or "lost"), as the player told it
      our_dead, their_dead, dead   how many are down right now, and the names known among them
    New inputs belong here as more optional keys.
    Returns {"title", "orders"} with one or two short orders.
    """
    if not DATA:
        return {"title": TITLES[objective], "orders": ["Ledger's missing. Trust your gut."]}

    clock = situation.get("clock")
    number = situation.get("number")
    if number is None:
        number = {
            "rift": lambda: rift_number(clock),
            "urn": lambda: urn_number(clock),
            "mid": lambda: int((clock or 0) >= MID_SECOND_CALL_S),
        }[objective]()
    me = (known_heroes([situation.get("hero") or ""]) or [""])[0]
    allies = known_heroes(situation.get("allies") or [])
    enemies = known_heroes(situation.get("enemies") or [])
    seed = zlib.crc32(f"{situation.get('match_id', '')}|{objective}|{number}".encode("utf-8"))

    def pick(lines: list[str]) -> str:
        return lines[seed % len(lines)]

    standing, down_now = _standing_order(objective, number, situation, me, pick)
    last_rift = situation.get("last_rift")
    if not standing and objective == "rift" and last_rift and last_rift[0] == number - 1:
        standing = pick(DATA.get("last_rift", {}).get(last_rift[1]) or [""])
    if down_now:
        dead = known_heroes(situation.get("dead") or [])
        allies = [n for n in allies if n not in dead]
        enemies = [n for n in enemies if n not in dead]

    options = _approaches(objective, me, allies, enemies, pick)
    if options:
        # Each later fight moves on to the next angle, so the same match never repeats one call.
        # Someone the player warned about comes first.
        marked = known_heroes(situation.get("marked") or [])
        hot = [option for name in marked for option in options if name in option[2]]
        options = hot or options
        _, approach, about = options[number % min(len(options), 4)]
    else:
        approach, about = pick(DATA["basics"][objective]), []

    ranked = sorted(enemies, key=lambda n: -DATA["kind_weight"][objective][DATA["heroes"][n]["kind"]])
    # Nobody takes the Mid-Boss early, so plan its shopping for later in the match.
    big_money = objective == "mid" or (clock is not None and clock >= BIG_ITEM_FROM_S)
    budget = BIG_ITEM_COST if big_money else BIG_ITEM_COST - 1
    names = about + [n for n in ranked if n not in about]
    purchase = _purchase(names, set(situation.get("items") or []), budget, me, situation.get("tired") or ())
    if down_now:
        orders = [standing, approach]  # no time to shop
    elif standing:
        orders = [standing, purchase or approach]
    else:
        orders = [approach, purchase]
    return {"title": _title(objective, number, clock), "orders": [o for o in orders if o]}
