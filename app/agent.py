import json
import re
import urllib.request
import zlib
from datetime import datetime, timezone
from pathlib import Path
from fight_calls import lane_order, suits
from live_api import (
    detect_items_in_slots,
    detect_logged_in_steam32_id,
    get_steam_match_history,
    normalize_steam32_id,
    write_json,
)

BASE_DIR = Path(__file__).parent


def _load_json(path: Path, default):
    """The saved data, or the default when the file is missing, damaged or of another kind."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
    return data if isinstance(data, type(default)) else default


GAME_DATA = _load_json(BASE_DIR / "deadlock_data.json", {})
COUNTER_MATRIX = _load_json(BASE_DIR / "counter_matrix.json", {})

HISTORY_PATH = BASE_DIR / "match_history.jsonl"
STEAM_CONFIG_PATH = BASE_DIR / "steam_profile.json"
STASH_PATH = BASE_DIR / "broker_stash.json"
PATCHES_PATH = BASE_DIR / "broker_patches.json"
COLLATERAL_PATH = BASE_DIR / "broker_collateral.json"

OLLAMA_URL = "http://localhost:11434/api/chat"
OLLAMA_MODEL = "llama3.2:3b"
MODEL_DOWNLOAD_GB = 2.0
MODEL_MAX_GB = 7        # a bigger one takes too long to answer, or does not fit beside the game
# Without the wanted one he talks with another that is there, these first.
OTHER_MODELS = ("llama3.2", "qwen3:8b", "qwen3:4b", "llama3.1:8b", "gemma3:4b", "qwen2.5:7b", "qwen2.5:3b", "mistral", "phi4-mini")
_NO_TALKER = re.compile(r"embed|minilm|bge-|rerank|code|coder|vision|llava|moondream|ocr|guard|math|:0\.|:1b|:1\.|:270m|:135m|:360m|cloud", re.IGNORECASE)
_model = [OLLAMA_MODEL]  # the one in use, set by whoever last looked


def choose_model(installed: list) -> str:
    """The one he talks with, from the "models" of Ollama's /api/tags. "" when none of them will do."""
    there = {str(m.get("name", "")): m.get("size") or 0 for m in installed if isinstance(m, dict)} if isinstance(installed, list) else {}
    for name in (OLLAMA_MODEL, f"{OLLAMA_MODEL}:latest"):
        if name in there:
            return name
    fits = [name for name, size in there.items()
            if name and not _NO_TALKER.search(name) and isinstance(size, (int, float)) and 1e9 < size <= MODEL_MAX_GB * 1e9]
    for wanted in OTHER_MODELS:
        found = next((name for name in fits if name.startswith(wanted)), "")
        if found:
            return found
    return min(fits, key=lambda name: there[name], default="")


def model_in_use() -> str:
    return _model[0]


def use_model(name: str):
    _model[0] = name or OLLAMA_MODEL


def without_thinking(payload: dict) -> dict:
    """Models that think out loud first take far too long. Others refuse the setting, so only these get it."""
    if re.match(r"qwen3(?![.\w]*coder)|deepseek-r1|magistral", str(payload.get("model", ""))):
        payload["think"] = False
    return payload

DEAL_COST = 100
MAX_HEAT = 3
LANE_ENEMY_COUNT = 2
NOTE_MAX_WORDS = 6
REPLY_MAX_WORDS = 24

NO_SOULS_LINE = "No Souls, no freebies. Sell me real match intel first."
MAX_HEAT_LINE = "Shutter's down at Heat 3/3. Drop real match intel to cool the block first."

HERO_ALIASES = {
    "mo": "Mo & Krill",
    "krill": "Mo & Krill",
    "mo and krill": "Mo & Krill",
    "mo & krill": "Mo & Krill",
    "mnk": "Mo & Krill",
    "m&k": "Mo & Krill",
    "pocket": "Pocket",
    "pock": "Pocket",
    "mina": "Mina",
    "mirage": "Mirage",
    "billy": "Billy",
    "shiv": "Shiv",
    "apollo": "Apollo",
    "silver": "Silver",
    "drifter": "Drifter",
    "rat king": "Rat King",
    "ratking": "Rat King",
    "paige": "Paige",
    "victor": "Victor",
    "infernus": "Infernus",
    "inf": "Infernus",
    "abrams": "Abrams",
    "abe": "Abrams",
    "bebop": "Bebop",
    "bop": "Bebop",
    "calico": "Calico",
    "dynamo": "Dynamo",
    "dyno": "Dynamo",
    "grey talon": "Grey Talon",
    "talon": "Grey Talon",
    "gt": "Grey Talon",
    "haze": "Haze",
    "holliday": "Holliday",
    "ivy": "Ivy",
    "kelvin": "Kelvin",
    "kelv": "Kelvin",
    "lady geist": "Lady Geist",
    "geist": "Lady Geist",
    "lash": "Lash",
    "mcginnis": "McGinnis",
    "mcginny": "McGinnis",
    "mcg": "McGinnis",
    "paradox": "Paradox",
    "para": "Paradox",
    "seven": "Seven",
    "7": "Seven",
    "sinclair": "Sinclair",
    "vindicta": "Vindicta",
    "vin": "Vindicta",
    "viscous": "Viscous",
    "goo": "Viscous",
    "vyper": "Vyper",
    "warden": "Warden",
    "wraith": "Wraith",
    "yamato": "Yamato",
    "yam": "Yamato",
    "doorman": "The Doorman",
    "danny": "Deadman Danny",
    "harrow": "Nurse Harrow",
}

# When each situational buy is worth it, in the Broker's words.
SITUATION_CUES = {
    "Healbane": "They heal?",
    "Toxic Bullets": "They heal?",
    "Decay": "Big health bars?",
    "Inhibitor": "One gun carrying them?",
    "Dispel Magic": "Debuffs sticking?",
    "Debuff Reducer": "Stuns too long?",
    "Counterspell": "One spell keeps landing?",
    "Spellbreaker": "One big spell killing you?",
    "Reactive Barrier": "Getting grabbed?",
    "Weapon Shielding": "Bullets hurt early?",
    "Spirit Shielding": "Spells hurt early?",
    "Bullet Resilience": "Bullets finish you?",
    "Spirit Resilience": "Spells finish you?",
    "Metal Skin": "Gun ult coming?",
    "Plated Armor": "Guns run the game?",
    "Return Fire": "One gun on you?",
    "Knockdown": "They fly?",
    "Silence Wave": "Casters grouped up?",
    "Slowing Hex": "They run?",
    "Disarming Hex": "One gun carrying them?",
    "Rebuttal": "They punch?",
    "Unstoppable": "Locked down?",
    "Indomitable": "Locked down?",
    "Witchmail": "All spells over there?",
    "Suppressor": "They shoot too fast?",
    "Ethereal Shift": "They all dive you?",
    "Cursed Relic": "One hero running it?",
}
SITUATION_LIMIT = 2


def _save_json(path: Path, data):
    write_json(path, data)


def _load_stash() -> dict:
    stash = {"souls": 400, "heat": 0, "strikes": 0, "intel_sold": 0, "tips_bought": 0}
    for key, value in _load_json(STASH_PATH, {}).items():
        if key not in stash or (isinstance(value, (int, float)) and not isinstance(value, bool)):
            stash[key] = value
    return stash


def get_stash_status() -> dict:
    return _load_stash()


def get_stash_balance() -> int:
    return int(_load_stash().get("souls", 0))


def check_broker_payment(stash_souls: int, heat: int, cost: int = DEAL_COST) -> tuple[str, int]:
    """
    Returns (access_tier, cost_charged):
    - 'EMPTY' : 0 souls -> outright refusal, zero intel
    - 'BAD'   : short on souls (or Heat maxed) -> unreliable / distorted tip
    - 'FULL'  : paid in full -> accurate counter intel
    """
    if stash_souls <= 0:
        return "EMPTY", 0
    if stash_souls < cost:
        return "BAD", 0
    if heat >= MAX_HEAT:
        return "BAD", 0
    return "FULL", cost


def _get_live_items_str() -> str:
    """Safely scans the Deadlock HUD for current equipped items."""
    try:
        items = detect_items_in_slots()
        return ", ".join(items) if items else "None detected yet"
    except Exception:
        return "None detected yet"


def _find_heroes_in_text(text: str) -> dict:
    lower = text.lower()
    heroes = GAME_DATA.get("heroes", {})
    found = {}

    for h_name, h_data in heroes.items():
        if re.search(rf"\b{re.escape(h_name.lower())}\b", lower):
            found[h_name] = h_data

    for alias, real_name in HERO_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", lower):
            if real_name in heroes and real_name not in found:
                found[real_name] = heroes[real_name]
            elif real_name not in found:
                for h_name, h_data in heroes.items():
                    if alias in h_name.lower():
                        found[h_name] = h_data
                        break

    return found


def resolve_heroes(raw_input: str):
    text = raw_input.strip().lower()
    parts = re.split(r"\bvs\.?\b", text, maxsplit=1)
    left, right = (parts[0], parts[1]) if len(parts) == 2 else (text, "")
    return _find_heroes_in_text(left), _find_heroes_in_text(right)


def _parse_hero_names(text: str) -> tuple[list[str], list[str]]:
    """Returns (heroes with local data, names without it), each in typed order."""
    heroes = GAME_DATA.get("heroes", {})
    lookup = {name.lower(): name for name in heroes}
    for alias, real_name in HERO_ALIASES.items():
        lookup.setdefault(alias, real_name)

    # Longest first, so "mo & krill" wins over "mo".
    names = sorted(lookup, key=len, reverse=True)
    pattern = re.compile(
        r"(?<!\w)(?:" + "|".join(re.escape(n) for n in names) + r")(?!\w)", re.IGNORECASE
    )

    found: list[str] = []
    missing: list[str] = []

    def _add_leftover(chunk: str):
        for part in re.split(r"[,/&+;|]|\b(?:and|with)\b", chunk, flags=re.IGNORECASE):
            part = " ".join(part.split()).strip(".:-?! ")
            if re.search(r"[^\W\d_]", part) and part.lower() != "the" and part not in missing:
                missing.append(part)

    pos = 0
    for m in pattern.finditer(text):
        _add_leftover(text[pos:m.start()])
        pos = m.end()
        name = lookup[m.group(0).lower()]
        bucket = found if name in heroes else missing
        if name not in bucket:
            bucket.append(name)
    _add_leftover(text[pos:])
    return found, missing


def _split_numbered(text: str) -> list[tuple[str, str]]:
    """'800: A, B | 1600: C' -> [('800', 'A, B'), ('1600', 'C')]"""
    rows = []
    for part in text.split("|"):
        label, sep, value = part.partition(":")
        if sep and value.strip():
            rows.append((label.strip(), value.strip()))
        elif part.strip():
            rows.append(("", part.strip()))
    return rows


# Item names that can open an order, from every hero's list of answers.
_COUNTER_ITEMS = {
    item.strip()
    for data in GAME_DATA.get("heroes", {}).values()
    for item in data.get("answers", "").split(",")
    if item.strip()
}


def _drop_item(sentence: str, item: str) -> str:
    """The sentence without its advice on this item, or "" when nothing else is left in it."""
    any_item = "|".join(map(re.escape, sorted(_COUNTER_ITEMS, key=len, reverse=True)))
    name, price = re.escape(item), r"(?: \(\d+\))"
    # "Metal Skin or Disarming Hex (3200)": keep the other one, with a price.
    sentence = re.sub(rf"{name}{price}? (?:or|and) (?={any_item})", "", sentence)
    sentence = re.sub(rf"((?:{any_item}){price}) (?:or|and) {name}{price}?", r"\1", sentence)
    sentence = re.sub(rf"({any_item}) (?:or|and) {name}({price}?)", r"\1\2", sentence)
    parts = re.split(rf", (?=(?:then )?(?:{any_item}))", sentence.rstrip("."))
    kept = ", ".join(part for part in parts if item not in part).removeprefix("then ")
    return f"{kept}." if " " in kept else ""  # one leftover word, such as "Late", says nothing


def _fit_line(line: str, name: str, hero: str) -> str:
    """The Broker's line without the advice on items this hero's players almost never buy."""
    kept = []
    # A question stays with its answer, except "No Knockdown?", whose answer needs no item.
    for sentence in re.findall(r"\s*No [A-Z][^.!?]*\?|(?:[^.!?]+\?\s*)?[^.!?]+[.!?]", line):
        sentence = sentence.strip()
        for item in sorted(_COUNTER_ITEMS):
            if item in sentence and not suits(hero, item):
                sentence = _drop_item(sentence, item)
        if sentence:
            kept.append(sentence)
    text = " ".join(kept)
    if not any(item in text for item in _COUNTER_ITEMS):
        text = f"{text} {lane_order(name, hero, priced=True)}".strip()
    return text


def _broker_line(name: str, hero: str = "") -> str:
    """What the Broker says about an enemy, fitted to the player's hero when known. Always names the enemy."""
    data = GAME_DATA.get("heroes", {}).get(name, {})
    line = data.get("broker", "").strip()
    if line:
        return line if all(suits(hero, i) for i in _COUNTER_ITEMS if i in line) else _fit_line(line, name, hero)
    counter = data.get("counter", "").strip()
    return f"{name}: {counter}" if counter else f"{name}? Got nothing solid. Play around their cooldowns."


def _quick_order(name: str, hero: str = "") -> str:
    """The one order for this enemy, short enough to read mid-fight. Fits the player's hero when known."""
    order = GAME_DATA.get("heroes", {}).get(name, {}).get("quick", "").strip() or "Play around their cooldowns."
    first = min((i for i in _COUNTER_ITEMS if i in order), key=order.find, default="")
    if hero and first and not suits(hero, first):
        return lane_order(name, hero) or order
    return order


def _split_items(text: str) -> list[str]:
    return [item.strip() for item in text.split(",") if item.strip()]


def _extra_buys(data: dict, foes: list[str]) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """
    What goes on top of the core build: (enemy, item) counter buys, then (cue, item) situational buys.
    A counter is only named if players of this hero really buy it, so it never breaks the build.
    """
    core = {item for _, items in _split_numbered(data.get("spikes", "")) for item in _split_items(items)}
    flex = _split_items(data.get("flex", ""))
    counters, used = [], set()
    for foe in foes:
        answers = _split_items(GAME_DATA.get("heroes", {}).get(foe, {}).get("answers", ""))
        pick = next((a for a in answers if a in flex and a not in core and a not in used), "")
        if pick:
            counters.append((foe, pick))
            used.add(pick)
    situations, cues = [], set()
    for item in flex:
        cue = SITUATION_CUES.get(item, "")
        if cue and item not in used and cue not in cues:
            situations.append((cue, item))
            cues.add(cue)
        if len(situations) == SITUATION_LIMIT:
            break
    return counters, situations


# {hero} and {foes} are filled in; the pick is fixed per matchup so F9 never reshuffles it.
MATCHUP_OPENERS = (
    "{hero} against {foes}. Listen close, I only say this once.",
    "Keep it quiet. You're {hero}, and {foes} got it coming.",
    "So it's {foes} across the street. Here's your play, {hero}.",
    "{hero}, huh? Fine. Here's how you clip {foes}.",
)


def _speak_ap(text: str) -> str:
    """'2 AP Charge (2), max X (1) & Y (3)' -> 'Put 2 AP in Charge (2), max X (1) and Y (3)'"""
    text = re.sub(r"(?<=\d) (?=\d)", "\u00a0", text)  # keep each run of points on one line
    text = re.sub(r"\b2 AP (?=[A-Z])", "2 AP in ", text).replace(" & ", " and ")
    return f"Put {text}" if text.startswith("2 AP in ") else text


def build_matchup_card(hero_text: str, lane_text: str) -> dict:
    """
    Free matchup facts from deadlock_data.json. Never touches the network, Ollama,
    Souls or Heat, so it is safe to call on the UI thread.
    lane_text is the enemies, or "allies vs enemies".
    """
    heroes = GAME_DATA.get("heroes", {})
    lane_parts = re.split(r"\bvs\b", lane_text, maxsplit=1, flags=re.IGNORECASE)
    enemy_text = lane_parts[-1]
    ally_text = lane_parts[0] if len(lane_parts) == 2 else ""
    own_text = re.split(r"\bvs\b", hero_text, maxsplit=1, flags=re.IGNORECASE)[0]

    mine, mine_missing = _parse_hero_names(own_text if own_text.strip() else ally_text)
    foes, foes_missing = _parse_hero_names(enemy_text)

    hero = mine[0] if mine else ""
    data = heroes.get(hero, {})
    ability_names = {
        num: desc.split("(")[0].strip()
        for num, desc in _split_numbered(data.get("abilities", ""))
    }
    ap_text = data.get("ap", "").strip()
    unlock = re.match(r"Unlock\s+(\d(?:\s*->\s*\d)+)\.?\s*", ap_text)
    unlock_order = re.findall(r"\d", unlock.group(1)) if unlock else []

    counters, situations = _extra_buys(data, foes[:LANE_ENEMY_COUNT])
    foe_names = foes[:LANE_ENEMY_COUNT] + foes_missing
    opener = ""
    if hero and foe_names:
        pick = zlib.crc32("|".join([hero] + foe_names).encode("utf-8")) % len(MATCHUP_OPENERS)
        opener = MATCHUP_OPENERS[pick]

    return {
        "opener": opener,
        "hero": hero,
        "hero_missing": mine_missing[0] if mine_missing and not mine else "",
        "build": _split_numbered(data.get("spikes", "")),
        "counters": counters,
        "situations": situations,
        "unlock": [(num, ability_names.get(num, "")) for num in unlock_order],
        "ap": _speak_ap(ap_text[unlock.end():] if unlock else ap_text),
        "enemies": [
            (name, _broker_line(name, hero)) for name in foes[:LANE_ENEMY_COUNT]
        ],
        "quick": [(name, _quick_order(name, hero)) for name in foes[:LANE_ENEMY_COUNT]],
        "enemies_missing": foes_missing,
        "enemies_extra": foes[LANE_ENEMY_COUNT:],
    }


def _counter_with_note(name: str, patches: dict) -> str:
    """Real counter first. The user's newest ledger note is added to it, never swapped in."""
    counter = GAME_DATA.get("heroes", {}).get(name, {}).get("counter", "").strip()
    text = f"{name}: {counter or 'play around their cooldowns.'}"
    notes = patches.get(name) or []
    if notes and notes[-1].get("tip"):
        text += f" (User's own note: {notes[-1]['tip']})"
    return text


def log_match_note(note: str):
    entry = {"timestamp": datetime.now(timezone.utc).isoformat(), "note": note.strip()}
    with open(HISTORY_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


# Word on the map counts as intel too, even when no hero is named.
MAP_WORDS = re.compile(r"\b(?:guardians?|walkers?|shrines?|patron|urn|mid-?\s?boss|rift|rejuv\w*)\b", re.IGNORECASE)
MAP_SUBJECT = "the map"
MAP_PAYOUT = 150


def _validate_intel(note: str) -> tuple[bool, str, str]:
    clean = note.strip()
    lower = clean.lower()

    # Whole words only: "test" must not fine a note about a "contest", nor "your mom" one about "your moment".
    if re.search(r"\b(?:yo momma|your mom|your mama|sell yo|deez|ligma)\b", lower):
        return False, "insult", ""

    if any(b in lower for b in ("itemshopman", "curiosity dealer", "your brother")):
        return False, "brother", ""

    if re.search(r"\basdf|\b(?:test|idk|fake|nothing|bruh)\b", lower):
        return False, "junk", ""

    if len(clean.split()) < 3:
        return False, "too_short", ""

    matched = _find_heroes_in_text(clean)
    if not matched and MAP_WORDS.search(clean):
        return True, "ok", MAP_SUBJECT
    if not matched:
        return False, "no_hero", ""

    hero_name = next(iter(matched.keys()))
    return True, "ok", hero_name


def _check_reply(reply: str, facts: str) -> str:
    """
    The small local model invents items, prices and matchups. Returns its reply cut to whole
    sentences that fit the card, or "" when it says something the ledger does not back up.
    """
    kept: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", " ".join(reply.split()).strip('" ')):
        if len(" ".join(kept + [sentence]).split()) > REPLY_MAX_WORDS:
            break
        kept.append(sentence)
    text = " ".join(kept)
    if not text:
        return ""

    known = facts.lower()
    named = _parse_hero_names(text)[0]
    if any(name.lower() not in known for name in named):
        return ""
    if any(number not in re.findall(r"\d+", facts) for number in re.findall(r"\d+", text)):
        return ""

    heroes = GAME_DATA.get("heroes", {})
    backed = " ".join(heroes[n].get("counter", "") + heroes[n].get("answers", "") for n in named).lower()
    for items in GAME_DATA.get("shop_items", {}).values():
        for item in items:
            if re.search(rf"\b{re.escape(item.lower())}\b", text.lower()):
                if item.lower() not in known or (named and item.lower() not in backed):
                    return ""
    return text


def _call_broker_llm(
    user_text: str, heat: int, context: str = "", tier: str = "FULL", fallback: str = ""
) -> str:
    if tier == "EMPTY":
        return "Ledger's bone dry, kid. Sell me real intel before you ask for favors."

    if tier == "BAD" or heat >= MAX_HEAT:
        stance = (
            "UNPAID OR MAX HEAT: Do NOT give real or accurate counter advice. "
            "Either brush them off with a sharp 1940s noir refusal, or deliberately "
            "give bad/useless Deadlock advice like rushing Magic Carpet."
        )
    elif heat <= 0:
        stance = "Be helpful, dry, and sarcastic. Give accurate Deadlock counter advice."
    elif heat == 1:
        stance = "Be mildly annoyed and skeptical, like a grumpy New York shopkeeper. Still accurate."
    else:
        stance = "Be sharp, impatient, and sarcastic, still in-character and accurate."

    system_prompt = (
        "This is a fictional comedic video game roleplay for Deadlock. "
        "You play The Brokerman, a grumpy, sarcastic 1940s noir shopkeeper who competes "
        "with his brother's fancy curiosity shop. Keep it PG-13 movie banter—no real-world harm. "
        "RULES: Reply in ONE short, witty sentence (max 16 words) directly reacting to the user's line. "
        f"CURRENT HEAT: {heat}/{MAX_HEAT}. PAYMENT TIER: {tier}. TONE: {stance} "
        f"CONTEXT: {context}"
    )

    payload = json.dumps(without_thinking({
        "model": model_in_use(),
        "stream": False,
        "options": {"temperature": 0.6},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_text.strip()},
        ],
    })).encode("utf-8")

    try:
        req = urllib.request.Request(
            OLLAMA_URL,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            content = data.get("message", {}).get("content", "")
            checked = _check_reply(content, f"{user_text} {context}") if isinstance(content, str) else ""
            if checked:
                return checked
    except Exception:
        pass

    if fallback:
        return fallback
    return f"Line's hot—'{user_text[:28].strip()}' ain't worth the collar. Keep moving."


def analyze_auto_lobby(hero: str, allies: list[str], enemies: list[str]) -> tuple[str, dict]:
    stash = _load_stash()
    balance = int(stash.get("souls", 0))
    heat = int(stash.get("heat", 0))
    tier, _ = check_broker_payment(balance, heat, cost=DEAL_COST)

    if tier == "EMPTY":
        return "Ledger's bone dry, kid. Sell me match intel before I read the street.", stash

    if tier == "BAD":
        prompt = f"Match loaded. I'm on {hero} against {', '.join(enemies)}. Give me an opening call."
        reply = _call_broker_llm(
            prompt,
            heat,
            context="User is short on Souls or at max Heat. Withhold real counters.",
            tier="BAD",
            fallback=MAX_HEAT_LINE if heat >= MAX_HEAT else NO_SOULS_LINE,
        )
        return reply, stash

    patches = _load_json(PATCHES_PATH, {})
    lobby_notes = []
    for e in enemies:
        if e in GAME_DATA.get("heroes", {}):
            lobby_notes.append(_counter_with_note(e, patches))

    items_str = _get_live_items_str()
    context = (
        f"User Hero: {hero}. Current Items: {items_str}. "
        f"Allies: {', '.join(allies)}. Enemies: {', '.join(enemies)}. "
        f"Known counters: {'; '.join(lobby_notes[:4])}"
    )
    prompt = f"Match just loaded. I'm on {hero} against {', '.join(enemies)}. Give me the opening call."
    known = [e for e in enemies if e in GAME_DATA.get("heroes", {})]
    opening = f"{known[0]}: {_quick_order(known[0], hero)}" if known else "Quiet street. Watch their cooldowns."
    reply = _call_broker_llm(
        prompt, heat, context=context, tier="FULL", fallback=opening
    )
    return reply, stash


def submit_match_intel(note: str, chatty: bool = True, stash: dict | None = None) -> tuple[str, dict]:
    """
    chatty=False answers at once instead of asking the local model, for use during a match.
    With a stash given nothing is saved: that is the demo's play money.
    """
    saved = stash is None
    stash = _load_stash() if saved else dict(stash)

    def _reply(*args, **kwargs) -> str:
        return _call_broker_llm(*args, **kwargs) if chatty else kwargs["fallback"]

    valid, reason, hero = _validate_intel(note)

    if valid:
        if saved:
            log_match_note(note)
            patches = _load_json(PATCHES_PATH, {})
            patches.setdefault(hero, []).append({
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "tip": note.strip(),
            })
            patches[hero] = patches[hero][-5:]
            _save_json(PATCHES_PATH, patches)

        payout = MAP_PAYOUT if hero == MAP_SUBJECT else 400 if len(note.split()) >= 6 else 250
        stash["souls"] = int(stash.get("souls", 0)) + payout
        stash["heat"] = max(0, int(stash.get("heat", 0)) - 1)
        stash["intel_sold"] = int(stash.get("intel_sold", 0)) + 1
        if saved:
            _save_json(STASH_PATH, stash)

        reply = _reply(
            note,
            stash["heat"],
            context=f"User just gave VALID intel on {hero} (+{payout} Souls). Acknowledge briefly.",
            tier="FULL",
            fallback=f"Good word on {hero}. {payout} Souls, and we never spoke.",
        )
        return reply, stash

    penalty = 300 if reason == "insult" else 200
    stash["souls"] = max(0, int(stash.get("souls", 0)) - penalty)
    stash["heat"] = min(MAX_HEAT, int(stash.get("heat", 0)) + 1)
    stash["strikes"] = int(stash.get("strikes", 0)) + 1
    if saved:
        _save_json(STASH_PATH, stash)

    if saved and stash["heat"] >= MAX_HEAT:
        collateral = _load_json(COLLATERAL_PATH, [])
        collateral.append({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "bad_intel": note.strip(),
            "reason": reason,
        })
        _save_json(COLLATERAL_PATH, collateral)

    reply = _reply(
        note,
        stash["heat"],
        context=f"User submitted BAD/UNRULY text (reason: {reason}, -{penalty} Souls). React directly to what they said.",
        tier="BAD",
        fallback=f"That's not intel. {penalty} Souls, gone.",
    )
    return reply, stash


def ask_broker_for_tip(question: str, cost: int = DEAL_COST) -> tuple[str, int]:
    stash = _load_stash()
    balance = int(stash.get("souls", 0))
    heat = int(stash.get("heat", 0))
    tier, charged = check_broker_payment(balance, heat, cost=cost)

    if tier == "EMPTY":
        return (
            f"Empty pockets (0/{cost} Souls). Bring me real street intel first—or go visit my idiot brother.",
            balance,
        )

    if tier == "BAD":
        if heat >= MAX_HEAT:
            return (
                MAX_HEAT_LINE,
                balance,
            )
        return (
            f"Short on Souls ({balance}/{cost}). Ledger stays shut until you bring real intel.",
            balance,
        )

    q = question.strip()
    if not q:
        return "Talk fast—what do you need?", balance

    stash["souls"] = balance - charged
    stash["tips_bought"] = int(stash.get("tips_bought", 0)) + 1
    _save_json(STASH_PATH, stash)

    items_str = _get_live_items_str()
    _, enemies = resolve_heroes(f"vs {q}")
    context = f"User paid {charged} Souls for advice. Current Items: {items_str}."
    if enemies:
        patches = _load_json(PATCHES_PATH, {})
        for e_name in list(enemies)[:LANE_ENEMY_COUNT]:
            context += f" Counter on {_counter_with_note(e_name, patches)}"

    reply = _call_broker_llm(q, heat, context=context, tier="FULL")
    return reply, stash["souls"]


def save_steam_account(account_id: str) -> dict:
    clean_id = normalize_steam32_id(account_id)
    profile = {"steam_account_id": clean_id}
    write_json(STEAM_CONFIG_PATH, profile)
    return profile


def load_steam_account() -> str:
    detected = detect_logged_in_steam32_id()
    if detected:
        return detected

    if not STEAM_CONFIG_PATH.exists():
        return ""
    try:
        data = json.loads(STEAM_CONFIG_PATH.read_text(encoding="utf-8"))
        return normalize_steam32_id(data.get("steam_account_id") or "")
    except Exception:
        return ""


def get_steam_ledger_summary(account_id: str | None = None) -> str:
    acc_id = normalize_steam32_id(account_id or load_steam_account())
    if not acc_id:
        return "Steam unlinked — enter Steam32 or Steam64 ID to sync match ledger."
    try:
        matches = get_steam_match_history(acc_id, limit=10)
    except Exception as exc:
        return f"Steam ID {acc_id} (offline/cache fallback: {exc})"
    if not matches:
        return f"Steam ID {acc_id} linked — no recent tracked matches returned yet."
    return f"Steam ID {acc_id} synced ({len(matches)} recent matches pulled from ledger)."


def build_callout(matchup: str, demo: bool = False) -> str:
    """demo=True skips the Souls gate and the user's saved ledger notes, and changes neither."""
    if not demo:
        stash = _load_stash()
        tier, _ = check_broker_payment(int(stash.get("souls", 0)), int(stash.get("heat", 0)))
        if tier != "FULL":
            return NO_SOULS_LINE

    has_vs = re.search(r"\bvs\b", matchup, re.IGNORECASE)
    card = build_matchup_card("", matchup) if has_vs else build_matchup_card(matchup, "")
    hero_name = card["hero"] or card["hero_missing"]
    if not hero_name:
        return "Give me a name before 'vs'—cops are watching, make it quick."

    if not card["enemies"]:
        if card["enemies_missing"]:
            return f"Got nothing in the ledger on {', '.join(card['enemies_missing'])}. Play around their cooldowns."
        return f"Running {hero_name}? Tell me who's across the street before I risk my neck."

    # One order per lane enemy first, then at most one short note of the user's own.
    lines = [f"{name}: {order}" for name, order in card["quick"]]
    if card["enemies_missing"]:
        lines.append(f"Got nothing on {', '.join(card['enemies_missing'])}.")
    patches = {} if demo else _load_json(PATCHES_PATH, {})
    for name, _ in card["enemies"]:
        notes = patches.get(name) or []
        if notes and notes[-1].get("tip"):
            words = notes[-1]["tip"].split()
            tip = " ".join(words[:NOTE_MAX_WORDS]) + ("..." if len(words) > NOTE_MAX_WORDS else "")
            lines.append(f"You said: \"{tip}\"")
            break
    return " ".join(lines)


if __name__ == "__main__":
    print("=== THE BROKERMAN v4.5 [GATED LEDGER + DYNAMIC LLM + AUTO LOBBY] ===")
    print("Commands: '[Hero] vs [Enemies]', 'log: <intel>', 'ask: <question>', or 'q' to quit.")
    while True:
        try:
            raw = input("\nInput: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not raw or raw.lower() == "q":
            break
        if raw.lower().startswith("log:"):
            reply, stash = submit_match_intel(raw[4:])
            print(f"\n[{stash['souls']} Souls | Heat {stash['heat']}/{MAX_HEAT}] {reply}")
            continue
        if raw.lower().startswith("ask:"):
            reply, balance = ask_broker_for_tip(raw[4:])
            print(f"\n[{balance} Souls] {reply}")
            continue
        print("\n" + build_callout(raw))