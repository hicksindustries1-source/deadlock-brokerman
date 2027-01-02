"""
What the player wants from him, on or off. Shown under "House rules" in the panel, kept in
broker_switches.json. Asking him always works: a switch only covers what he does by himself.

A new part needs one row in ROWS and `broker_switches.on("its_key")` where it does its work.
"""
import json
from pathlib import Path

from live_api import write_json

HERE = Path(__file__).resolve().parent
SWITCHES_FILE = HERE / "broker_switches.json"

# key, the words next to the switch, on at first, a file it cannot do without
ROWS = (
    ("lane_card", "Lane card at the start", True, ""),
    ("foe_tips", "Tips on your enemies", True, ""),
    ("next_buys", "Next buys", True, ""),
    ("past_builds", "Reads my past builds", True, "broker_habits.py"),
    ("ranked", "Ranked hero swaps", False, "broker_odds.json"),
    ("souls", "His shelf and Soul limits", False, "broker_goods.py"),
    ("fights", "Rift and Mid-Boss calls", True, ""),
    ("timers", "Buff and Urn timers", True, ""),
    ("remarks", "Remarks about heroes", True, ""),
    ("small_talk", "Chatter between matches", True, ""),
    ("own_words", "Makes up his own replies", True, ""),
    ("match_talk", "Own replies in a match", True, ""),
    ("talks", "Remembers our old talks", True, "broker_talks.py"),
    ("motion", "Paper and eyes move", True, ""),
    ("voice", "Hears me when I talk", True, "broker_ears.json"),
)
# Off at first, but whoever used one of these before keeps it: its own saved file says so.
USED_BEFORE = {"ranked": "broker_ranked.json", "souls": "broker_goods.json"}
SEASONS = ("date", "winter", "spring", "summer", "autumn", "off")  # what his shop looks like
FIRST_VOLUME = 50  # of 100, his boops. 0 is silence
_FIRST = {key: first for key, _, first, _ in ROWS}
_chosen: dict = {}


def _is_good(key: str, value) -> bool:
    if key == "season":
        return isinstance(value, str) and value in SEASONS
    if key == "volume":
        return type(value) is int and 0 <= value <= 100
    return isinstance(value, bool)


def _read() -> dict:
    try:
        saved = json.loads(SWITCHES_FILE.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return {}
    return {k: v for k, v in saved.items() if _is_good(k, v)} if isinstance(saved, dict) else {}


_chosen.update(_read())
_chosen.update({key: True for key, name in USED_BEFORE.items() if key not in _chosen and (HERE / name).exists()})


def on(key: str) -> bool:
    """Safe from any thread. A key nobody listed counts as on."""
    return _chosen.get(key, _FIRST.get(key, True))


def turn(key: str, value: bool, keep: bool = True):
    """keep=False: for this run only, as in the demo."""
    _chosen[key] = bool(value)
    _save(keep)


def season() -> str:
    """One of SEASONS. "date": whatever the calendar says."""
    return _chosen.get("season", "date")


def pick_season(name: str, keep: bool = True):
    _chosen["season"] = name if name in SEASONS else "date"
    _save(keep)


def volume() -> int:
    """0 to 100. Safe from any thread."""
    return _chosen.get("volume", FIRST_VOLUME)


def set_volume(value: int, keep: bool = True):
    _chosen["volume"] = max(0, min(100, int(value)))
    _save(keep)


def _save(keep: bool):
    if not keep:
        return
    try:
        write_json(SWITCHES_FILE, dict(_chosen))
    except OSError as e:
        print(f"[switches] Could not save broker_switches.json: {e}", flush=True)


def rows() -> list[tuple[str, str]]:
    """(key, words) for every switch that has something to switch on this PC."""
    return [(key, words) for key, words, _, needs in ROWS if not needs or (HERE / needs).exists()]
