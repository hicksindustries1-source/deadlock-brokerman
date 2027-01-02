"""
What the shop sells today, next to what his notes were written for.

Deadlock changes between two versions of this app. live_api saves the public item list while the overlay runs, and
from the next start on items that are gone drop out of his builds and answers, and the prices are today's.
Without that list, or when it looks wrong, his own notes stand as they are.
"""
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHOP_FILE = HERE / "deadlock_shop_cache.json"
LISTS, SENTENCES = ("spikes", "flex", "answers"), ("counter", "broker", "quick")  # the parts of a hero that name items
ENOUGH_ITEMS = 100   # a shorter list is no whole shop
ENOUGH_KNOWN = 0.6   # with fewer of his items in it, the list is wrong, or the game is another one by now

gone: set[str] = set()       # in his notes, and not for sale any more
prices: dict[str, int] = {}  # what the rest costs today
is_outgrown = False          # the list is whole, but most of what he knows is not in it


def _read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}


def _read_shop() -> dict[str, int]:
    saved = _read(SHOP_FILE)
    shop = {k: v for k, v in saved.items() if type(v) is int and 0 < v < 100000} if isinstance(saved, dict) else {}
    return shop if len(shop) >= ENOUGH_ITEMS else {}


def _shelves(data) -> dict[str, str]:
    """Item -> the shelf it stands on, such as "800_Weapon"."""
    shelves = data.get("shop_items") if isinstance(data, dict) else None
    return {item: shelf for shelf, items in shelves.items() for item in items} if isinstance(shelves, dict) else {}


def _compare():
    global is_outgrown
    shop = _read_shop()
    known = _shelves(_read(HERE / "deadlock_data.json")) if shop else {}
    if not known:
        return
    left = [item for item in known if item in shop]
    if len(left) < ENOUGH_KNOWN * len(known):
        is_outgrown = True
        print("[live] The shop looks nothing like his notes. He needs an update.", flush=True)
        return
    gone.update(set(known) - set(left))
    if gone or any(known[item].split("_")[0] != str(shop[item]) for item in left):
        prices.update({item: shop[item] for item in left})
        print(f"[live] The shop has changed. Gone: {', '.join(sorted(gone)) or 'nothing'}.", flush=True)


_compare()


def fix_ledger(data: dict) -> dict:
    """deadlock_data.json: the shelves, and every hero's builds and answers."""
    if not prices:
        return data
    new: dict[str, list[str]] = {}
    for item, shelf in _shelves(data).items():
        if item in prices:
            new.setdefault(f"{prices[item]}_{shelf.rsplit('_', 1)[-1]}", []).append(item)
    data["shop_items"] = new
    for hero in data.get("heroes", {}).values():
        for part in LISTS + SENTENCES:
            if isinstance(hero.get(part), str):
                hero[part] = fix_words(hero[part], is_list=part in LISTS)
    return data


def fix_words(text: str, is_list: bool = False) -> str:
    """Takes out what is gone and puts in today's prices. In a sentence "Buy A (800), B (1600)." the rest stays."""
    def _left(items: str) -> str:
        return ", ".join(x for x in items.split(", ") if re.sub(r" \(\d+\)$", "", x.strip(" .")) not in gone)

    if is_list:
        stages = []
        for stage in text.split(" | "):
            name, colon, items = stage.rpartition(": ")
            stages.append(name + colon + _left(items))
        return " | ".join(x for x in stages if x and not x.endswith(": "))
    out = []
    for sentence in re.split(r"(?<=[.!?]) ", text):
        buys = re.fullmatch(r"Buy (.+)\.", sentence)
        if buys and mentions_gone(sentence):
            left = _left(buys.group(1))
            sentence = f"Buy {left}." if left else ""
        if sentence and not mentions_gone(sentence):
            out.append(re.sub(r"([A-Z][\w' -]*?) \((\d{3,5})\)", _price, sentence))
    return " ".join(out)


def _price(found: re.Match) -> str:
    item = next((x for x in sorted(prices, key=len, reverse=True) if found.group(1).endswith(x)), "")
    return f"{found.group(1)} ({prices[item]})" if item else found.group(0)


def mentions_gone(text: str) -> bool:
    return any(re.search(rf"(?<!\w){re.escape(item)}(?!\w)", text) for item in gone)


def gone_from(note: str) -> str:
    """The item you ask about that nobody sells any more, "" when there is none."""
    return next((item for item in gone if re.search(rf"(?<!\w){re.escape(item)}(?!\w)", note, re.IGNORECASE)), "")


def fix_counters(data: dict) -> dict:
    """broker_counters.json: {"items": {id: [name, price, parts]}, and per hero what is bought}."""
    if not prices:
        return data
    data["items"] = {
        i: [row[0], prices.get(row[0], row[1]), [x for x in row[2] if x not in gone], *row[3:]]
        for i, row in data.get("items", {}).items() if row[0] not in gone
    }
    for part in ("rates", "times", "lifts"):
        data[part] = {hero: {k: v for k, v in rows.items() if k not in gone} for hero, rows in data.get(part, {}).items()}
    return data


def fix_fights(data: dict) -> dict:
    """fight_calls.json: what to buy for the next fight, and against whom."""
    if not prices:
        return data
    data["items"] = {k: prices.get(k, v) for k, v in data.get("items", {}).items() if k not in gone}
    data["active_items"] = [x for x in data.get("active_items", []) if x not in gone]
    for hero in data.get("heroes", {}).values():
        hero["items"] = [
            [row[0], f"Get {row[0]}." if mentions_gone(row[1]) else row[1], *row[2:]] for row in hero.get("items", []) if row[0] not in gone
        ]
        lines = [x for x in hero.get("lines", []) if not mentions_gone(x)]
        hero["lines"] = lines or hero.get("lines", [])
    return data
