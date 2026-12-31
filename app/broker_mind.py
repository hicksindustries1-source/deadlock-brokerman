"""
The Brokerman's own judgement.

ItemJudge weighs any item you name: your hero's build, how often players of that hero really buy it, who is
across from you, the clock and what you own. Pure lookups in saved match data, so it is instant and offline.

Tongue lets the local Ollama model answer everything else in his voice. Its reply is checked before it is
shown: a sentence with an item, a hero or lore he was not given is thrown away. An installed Ollama that is not
running is started. Without one nothing here is needed, and he answers from his written lines.
"""
import json
import os
import re
import subprocess
import threading
import time
import urllib.request
from collections import deque
from difflib import SequenceMatcher
from pathlib import Path

import agent
import fight_calls
from broker_deals import _build, _stage_of, item_price, next_buy

ITEMS_FILE = Path(__file__).resolve().parent / "broker_items.json"
STAGES = ("Lane", "Mid", "Late")
TOPIC_S = 120           # how long "is it any good?" still means the item he just talked about
RARE, GOOD = 5, 25      # percent of games: below the first almost nobody buys it, from the second it is a real pick
OFF_TYPE = 15           # a hero spends less than this percent on guns: then a gun item is wasted on them
EARLY_S = 600           # before this he does not send you for a 3200 item
COUNT = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen",
         "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty")
ALIKE = 0.86            # how close a misheard item name has to be

# What players call them, besides the full name.
NICKNAMES = {
    "trophy": "Trophy Collector", "echo": "Echo Shard", "refresh": "Refresher", "ethereal": "Ethereal Shift",
    "e shift": "Ethereal Shift", "eshift": "Ethereal Shift", "carpet": "Magic Carpet", "boundless": "Boundless Spirit",
    "enchanters": "Enchanter's Emblem", "emblem": "Enchanter's Emblem", "kevlar": "Diviner's Kevlar",
    "crippling": "Crippling Headshot", "siphon": "Siphon Bullets", "tesla": "Tesla Bullets",
    "toxic": "Toxic Bullets", "torment": "Torment Pulse", "divine": "Divine Barrier", "relic": "Cursed Relic",
    "curse": "Cursed Relic", "warpstone": "Warp Stone", "shadowweave": "Shadow Weave", "locket": "Restorative Locket",
    "arcane": "Arcane Surge", "unstop": "Unstoppable", "berserk": "Berserker", "improved": "Improved Spirit",
    "superior cd": "Superior Cooldown", "transcendent": "Transcendent Cooldown", "reverb": "Mystic Reverb",
    "headshot": "Headshot Booster", "healing right": "Healing Rite", "heal bane": "Healbane",
    "leap": "Majestic Leap", "colossal": "Colossus", "vamp burst": "Vampiric Burst",
}
# Also ordinary words: "I am unstoppable" is not about the item.
EVERYDAY = {
    "grit", "decay", "leech", "frenzy", "silencer", "berserker", "stalker", "scourge", "colossus", "juggernaut", "fortitude",
    "refresher", "refresh", "ricochet", "unstoppable", "indomitable", "headhunter", "longrange", "extrahealth", "cheatdeath",
    "pointblank", "luckyshot", "relic", "curse", "divine", "toxic", "torment", "arcane", "echo", "leap", "trophy", "headshot",
    "carpet", "locket", "emblem", "improved", "boundless", "berserk", "capacitor", "infuser", "colossal", "crippling", "ethereal",
    "siphon", "tesla", "transcendent", "capacitor", "suppressor", "inhibitor", "rebuttal", "glasscannon",
}
_BUYING = re.compile(
    r"\b(?:buy|buying|build|get|getting|items?|worth|better|instead|skip|rush|slot|upgrade|cost|should i|good on me|what does|"
    r"how much|need|or|vs|over|is [\w']+ (?:any )?good)\b"
)
# "They heal too much": what he can offer against it, for any hero. The one your hero buys most wins.
NEEDS = (
    (r"\bheal\w*|\blifesteal\b|\bsustain\b|\bregen\w*", ("Healbane", "Toxic Bullets", "Spirit Burn", "Inhibitor", "Decay")),
    (r"\bstun\w*|\block(?:ed|ing)? (?:me|us) down\b|\bsilenc\w*|\broot(?:ed|ing)?\b|\bgrab\w*|\bhook\w*|\bcc\b|\bcrowd control\b",
     ("Reactive Barrier", "Debuff Reducer", "Unstoppable", "Indomitable", "Counterspell")),
    (r"\bslow(?:s|ed|ing)? (?:me|us)\b", ("Enduring Speed", "Debuff Reducer", "Dispel Magic", "Fleetfoot")),
    (r"\bfly\w*|\bin the air\b|\bairborne\b", ("Knockdown",)),
    (r"\b(?:run|runs|running|get|gets|getting|slip\w*) away\b|\bescap\w*|\bslippery\b|\bcatch (?:them|him|her|it)\b",
     ("Slowing Hex", "Cold Front", "Mystic Slow", "Slowing Bullets", "Weighted Shots", "Lightning Scroll")),
    (r"\bbullets?\b|\bguns?\b|\bshoot\w*|\bshot\b", ("Weapon Shielding", "Return Fire", "Bullet Resilience", "Metal Skin",
     "Plated Armor", "Juggernaut", "Disarming Hex")),
    (r"\bspells?\b|\bspirit damage\b|\bburst\w*|\bmagic\b|\babilit\w+", ("Spirit Shielding", "Spirit Resilience", "Enchanter's Emblem",
     "Spellbreaker", "Witchmail")),
    (r"\bpunch\w*|\bmelee\w*", ("Rebuttal", "Return Fire", "Metal Skin")),
    (r"\btank\w*|\btoo much health\b|\bso much health\b|\bbig health\b", ("Tankbuster", "Decay", "Toxic Bullets", "Siphon Bullets")),
)
_BOUGHT = re.compile(r"^(?:ok |okay )?(?:i|we)(?:'ve| have)? (?:just )?(?:bought|got|have|own|already (?:have|got|bought))\b")
_SUFFERS = re.compile(r"\b(?:get|gets|got|getting|being) (?:silenced|stunned|slowed|rooted|hooked|disarmed)\b")
_AGAINST = re.compile(r"\b(?:they|them|their|they're|he|him|his|she|her|enem(?:y|ies)|against|versus|counters?|stop|team|everyone|somebody|someone|getting|being|keep)\b")
_WEIGH = re.compile(
    r"\?|\b(?:better|best|worse|worth|good|bad|great|useless|trash|instead|rather|over|or|vs|versus|should|shall|could|can|buy|buying|build|"
    r"get|getting|grab|take|need|want|rush|skip|sell|upgrade|think\w*|about|does|do|how|why|what|whats|when|is|are|would|wouldn't|next|first|try)\b"
)
_TOLD = re.compile(r"\b(?:has|have|had|got|gets|bought|buys|building|builds|built|uses|used|rushed|rushing|running|finished|owns|stops|counters)\b")
_MINE = re.compile(r"\b(?:i|i'm|i've|i'll|i'd|me|my|we|we're)\b")
_THAT = re.compile(r"\b(?:it|that|this|that one|this one)\b")
_ABOUT_IT = re.compile(r"\b(?:good|better|best|worth|buy|get|need|does|do|cost|costs|much|instead|work|works|help|helps|useful|early|late|now|against|vs|first)\b")
_WHY = re.compile(r"^(?:(?:but|and|ok|okay|so|wait|no|really|huh) )?(?:why|how come|how so|what for|are you sure|you sure|says who|explain|really)\b")
_EFFECT = re.compile(r"\bwhat(?:'?s| is| does| do)\b.*\b(?:do|for|does)\b|\bhow does\b.*\bwork\b|\bwhat is\b")
_COST = re.compile(r"\bhow much\b|\bcosts?\b|\bprice\b")


def _plain(text: str) -> str:
    text = str(text).lower().replace("\u2019", "'")
    return " ".join(re.sub(r"[^\w\s'?]", " ", text).replace("?", " ? ").split())


def _bare(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _read_items() -> dict:
    """{"items": ..., "bought": ...}, both empty when the file is missing or odd."""
    try:
        data = json.loads(ITEMS_FILE.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError) as e:
        print(f"[mind] broker_items.json could not be read: {e!r}", flush=True)
        data = {}
    data = data if isinstance(data, dict) else {}
    return {part: data[part] if isinstance(data.get(part), dict) else {} for part in ("items", "bought")}


class Verdict:
    def __init__(self, order: str, aside: str = "", item: str = "", rival: str = "", why: str = ""):
        self.order, self.aside, self.item, self.rival, self.why = order, aside, item, rival, why


class ItemJudge:
    def __init__(self):
        data = _read_items()
        self._does = data["items"]
        self._bought = {hero: items for hero, items in data["bought"].items() if isinstance(items, dict)}
        self.items = [item for group in agent.GAME_DATA.get("shop_items", {}).values() for item in group]
        self._names = {_bare(item): item for item in self.items}
        self._names.update({_bare(k): v for k, v in NICKNAMES.items() if v in self.items})
        self._longest = max((len(item.split()) for item in self.items), default=0)
        self._asked = False
        self._topic: tuple[str, str, str, float] = ("", "", "", 0.0)  # item, rival, why, when

    # --- Reading what you said ---

    def named(self, text: str) -> list[str]:
        """Items named in the text, in order, also as "heal bane" or "trophy collecter"."""
        words = [w.removesuffix("'s") if w not in ("enchanter's", "diviner's", "hunter's") else w for w in _plain(text).replace("?", " ").split()]
        heroes = {w for name in agent.GAME_DATA.get("heroes", {}) for w in name.lower().split()} | set(agent.HERO_ALIASES)
        found, at, plain_item = [], 0, len(words) <= 2 or bool(_BUYING.search(_plain(text)))
        while at < len(words):
            for size in range(min(self._longest + 1, len(words) - at), 0, -1):
                item = self._match(words[at:at + size], heroes)
                if item and (plain_item or _bare("".join(words[at:at + size])) not in EVERYDAY):
                    if item not in found:
                        found.append(item)
                    at += size
                    break
            else:
                at += 1
        return found

    def _match(self, words: list[str], heroes: set) -> str:
        heard = _bare("".join(words))
        if heard in self._names:
            return self._names[heard]
        # Close is only good enough for long names, and never when it swallows a hero or a small word.
        if len(heard) < 8 or any(w in heroes or len(w) < 3 for w in words):
            return ""
        best, score = "", ALIKE
        for name, item in self._names.items():
            if abs(len(name) - len(heard)) <= 2 and name[0] == heard[0]:
                ratio = SequenceMatcher(None, name, heard).ratio()
                if ratio >= score:
                    best, score = item, ratio
        return best

    def talked_about(self, item: str, rival: str = "", why: str = "", asked: bool = False):
        """asked: you brought it up. Otherwise he did, in one of his orders."""
        self._asked = asked
        self._topic = (item, rival, why, time.monotonic())

    def topic(self) -> str:
        item, _, _, at = self._topic
        return item if item and time.monotonic() - at < TOPIC_S else ""

    # --- What he knows ---

    plan = None  # overlay.py sets it: his running order for this match, see BuyAdvisor.advise

    def _order(self, clock) -> dict:
        return (self.plan() if self.plan and clock is not None else None) or {}

    def _next(self, me: str, owned, clock) -> str:
        return self._order(clock).get("item") or next_buy(me, owned, clock)[0]

    def does(self, item: str) -> str:
        """"Healbane cuts their healing when your spells hit." """
        entry = self._does.get(item)
        return f"{item} {entry[0]}." if isinstance(entry, list) and entry and isinstance(entry[0], str) else ""

    def _needs(self, item: str) -> str:
        entry = self._does.get(item)
        return entry[1] if isinstance(entry, list) and len(entry) > 1 else ""

    def share(self, me: str, item: str) -> int:
        """In how many of 100 games players of this hero buy it. -1 when there is no data on the hero."""
        entry = (self._bought.get(me) or {}).get(item)
        if entry is None:
            return 0 if me in self._bought else -1
        return entry[0] if isinstance(entry, list) and entry and isinstance(entry[0], int) else -1

    def _minute(self, me: str, item: str) -> int:
        entry = (self._bought.get(me) or {}).get(item)
        return entry[1] if isinstance(entry, list) and len(entry) > 1 and isinstance(entry[1], int) else 0

    def _sold_to(self, me: str, item: str) -> str:
        """His own sales book: "I sell it to one Apollo in eight." """
        share, name = self.share(me, item), me.removeprefix("The ")
        if share < 0:
            return ""
        if share >= 90:
            return f"Nearly every {name} takes it."
        if share >= 55:
            return f"{COUNT[round(share / 10)].capitalize()} in ten take it on {name}."
        if share >= 45:
            return f"About half of them take it on {name}."
        if share >= RARE:
            return f"I sell it to one {name} in {COUNT[max(2, round(100 / share))]}."
        return f"Hardly any {name} takes it."

    def _spends(self, me: str, kind: str) -> int:
        found = re.search(rf"(\d+)% {kind}", agent.GAME_DATA.get("heroes", {}).get(me, {}).get("profile", ""))
        return int(found.group(1)) if found else 100

    def _wrong_shelf(self, me: str, item: str) -> str:
        """Why this item does nothing for this hero, "" when it could."""
        needs, share = self._needs(item), self.share(me, item)
        if not me or share >= RARE:
            return ""
        if needs == "gun" and self._spends(me, "Weapon") < OFF_TYPE:
            return "It's a gun item. You don't live off your gun."
        if needs == "spell" and self._spends(me, "Spirit") < OFF_TYPE:
            return "It's for spells. You live off your gun."
        if needs == "melee":
            return "It's for brawlers. You don't live off your fists."
        return ""

    def _answers(self, foe: str) -> list[str]:
        return agent._split_items(agent.GAME_DATA.get("heroes", {}).get(foe, {}).get("answers", ""))

    def _stage(self, me: str, item: str) -> str:
        return next((stage for stage, items in _build(me).items() if item in items), "")

    def _rival(self, me: str, item: str, owned, clock) -> str:
        """What he would rather sell you: the next buy, or in the hideout the build's item for that money."""
        ahead = self._next(me, owned, clock)
        if clock is not None:
            return ahead
        cost, minute = item_price(item), self._minute(me, item)
        same = [x for items in _build(me).values() for x in items if x not in owned and x != item and item_price(x) == cost]
        return min(same, key=lambda x: abs(self._minute(me, x) - minute), default=ahead)

    @staticmethod
    def _priced(item: str) -> str:
        cost = item_price(item)
        return f"{item} ({cost})" if cost else item

    # --- Judging ---

    def judge(self, item: str, me: str, foes: list[str], owned=(), clock=None, asked_foe: str = "") -> Verdict:
        """One item, for this hero, right now."""
        does, sold = self.does(item), self._sold_to(me, item)
        if me not in agent.GAME_DATA.get("heroes", {}):
            return Verdict(does or f"{self._priced(item)}.", "Tell me who's buying and I'll tell you if it fits.", item, "", does)
        rival = self._rival(me, item, owned, clock)
        rival = "" if rival == item else rival
        instead = f" {self._priced(rival)} first." if rival else ""
        share, stage = self.share(me, item), self._stage(me, item)

        def _say(order: str, aside: str = sold, why: str = "") -> Verdict:
            return Verdict(order, aside, item, rival, why or " ".join(x for x in (does, sold) if x))

        if item in owned:
            nxt = self._next(me, owned, clock)
            return _say("You've already got it." + (f" Next is {self._priced(nxt)}." if nxt else ""), does)
        order = {} if asked_foe else self._order(clock)
        if item == order.get("item"):
            who = " and ".join(order["why"])
            return _say(f"Yes. {self._priced(item)}{f' for {who}' if who else ', right now'}.", "" if order["source"] == "yours" else sold)
        if order and item == order["instead"]:
            return _say(f"Yes, after {self._priced(rival)}. That one's for {' and '.join(order['why'])}.", "")
        for foe in [asked_foe] if asked_foe else foes:
            if item in self._answers(foe) and share >= 1 and fight_calls.suits(me, item):
                known = dict(fight_calls.DATA.get("heroes", {}).get(foe, {}).get("items", []))
                line = known.get(item, "")
                line = line if line and "for" not in line.split() else f"It's an answer to {foe}."
                soon = clock is not None and clock < EARLY_S and item_price(item) > 1600
                return _say(f"{'Yes, later' if soon else 'Yes'}. {line}", sold if share >= RARE else does, f"{does} That's trouble for {foe}.")
        wrong = self._wrong_shelf(me, item)
        if asked_foe and not stage:
            best = next((x for x in self._answers(asked_foe) if x not in owned and self.share(me, x) >= 3), "")
            if best and best != item:
                return Verdict(f"Not for {asked_foe}. {self._priced(best)}.", self.does(best), best, item, self.does(best))
        if stage:
            now = _stage_of(clock)
            if clock is None:
                when = {"Lane": "Early", "Mid": "Mid game", "Late": "Late"}[stage]
                return _say(f"Yes. {when}, it's in your build.")
            if STAGES.index(stage) > STAGES.index(now) and rival:
                return _say(f"Yes, but later.{instead}")
            return _say(f"Yes. {self._priced(item)}, " + (f"right after {rival}." if rival else "right now."))
        if wrong:
            return _say(f"No.{instead}" if instead else "No. Leave it on the shelf.", wrong, f"{wrong} {sold}")
        cue = agent.SITUATION_CUES.get(item, "")
        if cue and share >= 3:
            return _say(f"{cue} Then yes." + (f" If not, {self._priced(rival)}." if rival else ""))
        if share >= GOOD:
            return _say(f"It's a good one on you.{instead}")
        more = f" {self._priced(rival)} does more for you." if rival else ""
        if share >= RARE:
            return _say(f"No.{more}" if more else "Only if you've nothing better to buy.")
        return _say(f"Skip it.{more}")

    def compare(self, items: list[str], me: str, foes: list[str], owned=(), clock=None) -> Verdict:
        """"Healbane or Trophy Collector?" """
        minute = (clock or 0) / 60

        def _worth(item: str) -> float:
            worth = self.share(me, item) + 100 * bool(self._stage(me, item))
            worth += 40 * any(item in self._answers(foe) for foe in foes) * (self.share(me, item) >= 3)
            if clock is not None and self._minute(me, item) > minute + 8:
                worth -= 120  # good, but not yet
            return worth - 1000 * (item in owned)

        best, *rest = sorted(items, key=_worth, reverse=True)
        other = rest[0]
        if me not in agent.GAME_DATA.get("heroes", {}):
            return Verdict("Depends who's asking.", "Pick your hero and I'll tell you.", best, other,
                           f"{self.does(best)} {self.does(other)}")
        if best in owned:
            return self.judge(best, me, foes, owned, clock)
        have = f"You've got {other}. " if other in owned else ""
        later = " The other one later." if not have and self._stage(me, other) else ""
        order = f"{have}{self._priced(best)}.{later}"
        why = f"{self.does(best)} {self._sold_to(me, best)}"
        wrong = "" if have else self._wrong_shelf(me, other)
        wrong = f"{other}? {wrong}" if wrong else ""  # it is about the one he turned down
        return Verdict(order, wrong or (self._sold_to(me, best) if self.share(me, best) >= RARE else "") or self.does(best), best, other, why)

    def against(self, low: str, me: str, owned, clock) -> Verdict | None:
        """"They heal too much": the answer players of your hero really buy, at a price that fits the clock."""
        if me not in self._bought:
            return None
        for words, items in NEEDS:
            if not re.search(words, low):
                continue
            can = [x for x in items if x in self.items and x not in owned and self.share(me, x) >= 3
                   and (clock is None or clock >= EARLY_S or item_price(x) <= 1600)]
            if can:
                # The first real pick on the list fits the complaint best.
                best = next((x for x in can if self.share(me, x) >= 10), None) or max(can, key=lambda x: self.share(me, x))
                return Verdict(f"Get {self._priced(best)}.", self.does(best), best, "", f"{self.does(best)} {self._sold_to(me, best)}")
        return None

    def answer(self, text: str, me: str, foes: list[str], owned=(), clock=None) -> Verdict | None:
        """His verdict when the words are about an item, else None. Remembers what it was about."""
        low = _plain(text)
        if self._bought.get(me) is None and me in agent.GAME_DATA.get("heroes", {}):
            return None  # no sales book, no opinion
        found = self._answer(low, text, me, foes, owned, clock)
        if found and found.item:
            self.talked_about(found.item, found.rival, found.why, asked=True)
        return found

    def _answer(self, low: str, text: str, me: str, foes: list[str], owned, clock) -> Verdict | None:
        words = low.replace("?", " ").split()
        items, about = self.named(text), self.topic()
        if _SUFFERS.search(low):
            items = []  # "I keep getting silenced" is no order for a Silencer
        named = [name for name in agent._parse_hero_names(text)[0] if name != me]
        if not items and about:
            if len(words) <= 5 and _WHY.search(low) and not re.search(r"\b(?:you|your|are|i|me|my)\b(?! sure)", low):
                _, rival, why, _ = self._topic
                return Verdict(why or self.does(about), "", about, rival, f"{self.does(rival)} {self._sold_to(me, rival)}" if rival else why)
            if len(words) <= 10 and _THAT.search(low) and _ABOUT_IT.search(low):
                items = [about]
            elif named and len(words) <= 5 and self._asked and re.match(r"(?:and|even|but) (?:against|versus|vs)\b", low):
                items = [about]  # "and against Haze?"
        if not items:
            asks = "?" in low or re.match(r"(?:what|which|how|should|can|any|got|give|help)\b", low)
            if not named and _AGAINST.search(low) and (asks or re.search(r"\b(?:need|keep\w*|too|so much|a lot|nonstop|always|constantly|won't|can't)\b", low)):
                return self.against(low, me, owned, clock)
            return None
        if len(items) == 1 and _BOUGHT.search(low) and "?" not in low:
            nxt = self._next(me, owned, clock)
            if nxt == items[0]:  # you just told him, so what comes after it
                nxt = next_buy(me, {*owned, items[0]}, clock)[0]
            return Verdict(f"Good. Next is {self._priced(nxt)}." if nxt else "Good. That's money well spent.", self.does(items[0]), items[0], nxt, self.does(items[0]))
        # "Haze has Metal Skin" is intel. "Should I get Metal Skin against Haze" is a question.
        rest = [w for w in words if w not in " ".join(items).lower()]
        if _TOLD.search(low) and not _MINE.search(low) and "?" not in low and not re.match(r"(?:is|are|should|would|what|why|does|do)\b", low):
            return None
        if not (_WEIGH.search(low) or len(rest) <= 2):
            return None
        if _COST.search(low):
            return Verdict(f"{items[0]}? {item_price(items[0])} Souls.", self.does(items[0]), items[0], "", self._sold_to(me, items[0]))
        if len(items) >= 2:
            return self.compare(items[:4], me, named or foes, owned, clock)
        if _EFFECT.search(low):
            return Verdict(self.does(items[0]) or self._priced(items[0]), self._sold_to(me, items[0]), items[0], "", self._sold_to(me, items[0]))
        return self.judge(items[0], me, foes, owned, clock, named[0] if named else "")


# --- His own words ---

THINK_S = 20            # he has given up on the model by then
LOAD_S = 45             # the first answer waits for the model to load
FRESH_S = 25 * 60       # it stays loaded this long after an answer
KEEP = "30m"
CHECK_S = 60            # how long he trusts his last look for Ollama
WAKE_S = 15             # how long Ollama gets to start
RESTART_S = 120         # and how long he waits before he tries that again
SAY_WORDS = 30
KEPT = 3                # exchanges he remembers
THINKING = ("Hm.", "Let me think on that.", "Hold that thought.", "Give me a second.")
STILL_THINKING = ("Still thinking. Good answers take a minute.", "One moment. It's at the back of the shelf.")
_NUMBERS = re.compile(r"\b(?:dozen|hundred|thousand|million|percent|gold|dollars?|bucks|coins?)\b", re.IGNORECASE)
_ADVICE = re.compile(
    r"\b(?:cooldowns?|ultimates?|ults?|damage|stuns?|abilit\w+|respawn|levels?|lanes?|jungle|mid ?boss|rejuv\w*|walkers?|guardians?|buffs?|spirit power|"
    r"bullet|resist\w*|lifesteal|cards?|decks?)\b", re.IGNORECASE)
_BROKEN = re.compile(r"\b(?:as an ai|language model|assistant|i can(?:'t|not) (?:help|assist|provide|create|fulfill|continue|engage)|roleplay|role-play|"
                     r"fictional|video game|the user|the customer)\b", re.IGNORECASE)
_KNOWN_WORDS = set("""i i'm i'll i've i'd ok okay god broadway deadlock broker brokerman souls soul heat ledger patron patrons ritual
    rift urn boss mid mr mrs miss sir ma'am madam your my the a""".split())


# Lore he must not make things up about. He may use them when you or his facts did.
_LORE = re.compile(
    r"\b(?:ixian?s?|oathkeeper|hathorne|archmother|hidden king|osic|sandman|fairfax\w*|baxter|maelstrom|eclipse|venators?|djinn\w*|"
    r"astral gates?|cadence|requiem|arroyo|jezebel\w*|chateau|lost whisper|amber hand|sapphire flame|deadlock|the adversary|the deep|blackmore|hotdog|itemshopman)\b",
    re.IGNORECASE)
# Asked about himself he sticks to what is known: no made-up wife, street or friend. "Do you know..." is not about him.
_ABOUT_HIM = re.compile(r"\b(?:you|your|you're|yourself)\b(?! (?:know|tell|say|think|help|hear|heard|explain|name|recommend))|\byour brother\b", re.IGNORECASE)
# Nor does he make up an ex or a boss for a hero, or a president for their world.
_ABOUT_YOU = re.compile(r"\b(?:i|i'm|my|me|mine|we|our|us|president|mayor|governor|king|queen|government)\b", re.IGNORECASE)
_WANTS_TO_KNOW = re.compile(
    r"(?:(?:hey|so|and|but|ok|okay|well|broker|do you know|can you tell me|tell me) )*(?:what\S*|who\S*|where\S*|when\S*|which|why|how|is|are|was|were|did|does|do|can|name|explain|recommend)\b",
    re.IGNORECASE)
_EVERYDAY_NAMES = set("""monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september
    october november december christmas halloween easter thanksgiving new york manhattan brooklyn bronx queens harlem city street avenue
    america american english italian french irish chinese mexican german russian greek i'd god jesus lord hell heaven knicks yankees mother""".split())
_REFUSED = re.compile(r"\bi (?:can(?:'t|not)|won't|am unable to|'m not able to) (?:help|assist|provide|create|fulfill|continue|engage|discuss|answer)\b|\b(?:language model|as an ai)\b", re.IGNORECASE)
_HARD_ADVICE = re.compile(r"\b(?:cooldowns?|ultimates?|respawn|mid ?boss|rejuv\w*|walkers?|spirit power|spirit resist\w*|bullet resist\w*|lifesteal)\b", re.IGNORECASE)
_COMMAND = re.compile(
    r"(?:(?:so|ok|okay|hey|well|and|please) )*(?:what (?:do|should|can|must) (?:i|we) do(?: now| next| here| first)?|what now|now what|what'?s next|whats next|what next|next|next buy|"
    r"help|help me|any help|give me help|any tips?|tips?|got any tips|any advice|how do (?:i|we) (?:play|win)(?: this| it| now| here| him| her| them)?|who do i play|what do i play|counter|counters|any counters?)"
)
_MATCH_TALK = re.compile(
    r"\b(?:buy|items?|counter\w*|enem(?:y|ies)|heroe?s?|laning|my lane|against|versus|vs|spirit|weapon|vitality|"
    r"build(?! (?:a|an|the|some|my own) )|win (?:this|the|my|a) (?:game|match|fight|lane|round)|play (?:safe|aggressive\w*|passive\w*|around|from behind)|(?:their|the other) team|first item)\b")


def is_lore(text: str) -> bool:
    return bool(_LORE.search(text))


def is_chat(text: str) -> bool:
    """A question to him, not about what to buy or do: "do you ever get lonely?", "help me with my homework" """
    from broker_manners import is_about_the_match
    # "Where can I buy a sandwich" and "how do I build a house" are not about your build.
    text = re.sub(r"\b(?:buy|build|get) (?:a|an|some|the|my own) (?!(?:gun|spirit|item|counter|build|tank|good|better|first|next)\b)\w+", " it", str(text), flags=re.IGNORECASE)
    low = _plain(text)
    return not (is_about_the_match(text) or _COMMAND.fullmatch(low) or _MATCH_TALK.search(low))


def find_ollama() -> str:
    """The installed ollama program, "" when there is none. Only real install folders and PATH, never this folder."""
    places = [
        Path(base) / sub / "ollama.exe"
        for base, sub in ((os.environ.get("LOCALAPPDATA"), "Programs/Ollama"), (os.environ.get("ProgramFiles"), "Ollama")) if base
    ]
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        if folder and Path(folder).is_absolute():
            places.append(Path(folder) / ("ollama.exe" if os.name == "nt" else "ollama"))
    for place in places:
        try:
            if place.is_file() and place.parent.resolve() != Path(__file__).resolve().parent:
                return str(place)
        except OSError:
            continue
    return ""


class Tongue:
    """
    state: "" not looked yet, "ready", "waking" (he is starting Ollama), "asleep" (installed, but it does not
    answer), "no_model" (Ollama runs without a model he can use), "missing" (no Ollama on this PC).
    """

    def __init__(self, model: str = ""):
        self.model = model or agent.OLLAMA_MODEL
        self.state = ""
        self._fixed = bool(model)
        self._looked, self._looking = 0.0, threading.Lock()
        self._server: subprocess.Popen | None = None  # only one he started himself
        self._started = 0.0
        self._used = False
        self._loaded = 0.0      # when the model last answered
        self._turn = 0
        self.said: deque = deque(maxlen=KEPT)  # (you, him, when)

    # --- Is there a model? ---

    def _ask_who_is_there(self) -> bool:
        """True when Ollama answered. Sets the state and which model he uses."""
        try:
            with urllib.request.urlopen(agent.OLLAMA_URL.replace("/api/chat", "/api/tags"), timeout=5) as reply:
                found = json.loads(reply.read().decode("utf-8"))
        except Exception:
            return False
        models = found.get("models") if isinstance(found, dict) else None
        if self._fixed:
            names = [str(m.get("name", "")) for m in models or [] if isinstance(m, dict)]
            name = next((n for n in names if n in (self.model, f"{self.model}:latest")), "")
        else:
            name = agent.choose_model(models)
        if name:
            self.model = name
            agent.use_model(name)
        self.state = "ready" if name else "no_model"
        return True

    def _wake(self, start: bool, wait: float):
        """Blocks. Looks for Ollama, and with start=True starts it when it is installed but not running."""
        with self._looking:
            if self.state == "ready" and time.monotonic() - self._looked < 5:
                return  # somebody else just did this
            try:
                if self._ask_who_is_there():
                    return
                program = find_ollama()
                if not program:
                    self.state = "missing"
                    return
                self.state = "asleep"
                if not start or time.monotonic() - self._started < RESTART_S and self._started:
                    return
                self.state, self._started = "waking", time.monotonic()
                self._server = self._start(program)
                while time.monotonic() - self._started < wait:
                    if self._ask_who_is_there():
                        return
                    if self._server.poll() is not None:
                        break  # it gave up, or another one was just starting
                    time.sleep(0.3)
                if not self._ask_who_is_there():
                    self.state = "asleep"
                    print("[mind] Ollama is installed but did not start.", flush=True)
            except Exception as e:
                self.state = "asleep"
                print(f"[mind] Ollama could not be started: {e!r}", flush=True)
            finally:
                self._looked = time.monotonic()

    @staticmethod
    def _start(program: str) -> subprocess.Popen:
        """Without a window, and only reachable from this PC."""
        address = agent.OLLAMA_URL.split("//", 1)[1].split("/", 1)[0].replace("localhost", "127.0.0.1")
        return subprocess.Popen(
            [program, "serve"], env={**os.environ, "OLLAMA_HOST": address}, cwd=str(Path(program).parent),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    def look(self, start: bool = False):
        """On its own thread: on Windows a closed door takes seconds to say so."""
        if not self._looking.locked():
            self._looked = self._looked or time.monotonic()
            threading.Thread(target=self._wake, args=(start, WAKE_S), daemon=True).start()

    def ready(self) -> bool:
        """What the last look found. Looks again in the background when that is a while ago."""
        if not self._looked or time.monotonic() - self._looked > CHECK_S:
            self.look()
        return self.state == "ready"

    def may_come(self) -> bool:
        """Worth waiting for: ready, or it can be started."""
        if self.ready() or self.state in ("", "waking"):
            return True
        return self.state == "asleep" and (not self._started or time.monotonic() - self._started > RESTART_S)

    def warm(self):
        """You are in the hideout: loads the model now, so his first answer is quick."""
        def _load():
            self._wake(True, WAKE_S)
            if self.state != "ready" or self._used:
                return
            self._used = True
            turn = self._turn
            try:
                self._ask({"model": self.model, "messages": [], "keep_alive": KEEP}, LOAD_S)
                self._loaded = time.monotonic()
            except Exception as e:
                print(f"[mind] The local model did not load: {e!r}", flush=True)
            if turn != self._turn and not self._used:  # a match began meanwhile
                self._used = True
                self.rest()

        threading.Thread(target=_load, daemon=True).start()

    def close(self):
        """The overlay closes: an Ollama he started himself goes too, one that was there stays."""
        server, self._server = self._server, None
        if server is None or server.poll() is not None:
            return
        try:
            if self._used:  # its helper with the model has to go first
                self._ask({"model": self.model, "messages": [], "keep_alive": 0}, 3)
        except Exception:
            pass
        try:
            server.terminate()
        except OSError:
            pass

    def woken(self):
        """Something else had the model loaded, so rest() has memory to give back."""
        self._used = True

    def rest(self):
        """A match starts: gives the memory the model takes back to the game."""
        self._turn += 1  # an answer still on its way is too late
        if not self._used:
            return
        self._used = False

        def _unload():
            try:
                self._ask({"model": self.model, "messages": [], "keep_alive": 0}, 10)
            except Exception:
                pass

        threading.Thread(target=_unload, daemon=True).start()

    # --- Talking ---

    def remember(self, you: str, him: str):
        self.said.append((you, him, time.monotonic()))

    def recent(self) -> list[tuple[str, str]]:
        return [(you, him) for you, him, at in self.said if time.monotonic() - at < 600]

    @staticmethod
    def _ask(payload: dict, timeout: float) -> str:
        request = urllib.request.Request(
            agent.OLLAMA_URL, data=json.dumps(agent.without_thinking(payload)).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            content = json.loads(reply.read().decode("utf-8")).get("message", {}).get("content", "")
        return content if isinstance(content, str) else ""

    @staticmethod
    def persona(me: str, call: str, tone: str, facts: list[str], loose: bool = False) -> str:
        who = f"The customer in front of you is {me}, from Deadlock." if me else "You don't know this customer yet."
        if call:
            who += f' You call them "{call}".'
        if tone:
            who += f" How you treat them: {tone}"
        known = "\n".join(f"- {fact}" for fact in facts if fact)
        start = (
            "You are the Broker, a smug, dry, streetwise fence. You run a hidden shop off Broadway in New York, in the world of "
            "Deadlock, where magic, spirits and monsters are everyday life. You deal in goods nobody asks questions about. "
            "You distrust cops, and you think your brother's curiosity shop is for tourists.\n"
            f"{who}\n"
            + (f"What you know, and may use when it fits:\n{known}\n" if known else "")
        )
        if loose:
            return start + (
                "They can say anything at all to you: news, food, love, sums, history, nonsense. Give a real answer to exactly what they "
                "said, in one or two short sentences, 22 words at most. Plain facts that everybody knows you may state. Have an opinion. "
                "Be dry and funny, like a person across a counter: no lists, no stage directions, no quotation marks.\n"
                "Don't dodge, and don't turn it into a sale. Never make up facts about Deadlock's people, items, prices or fights. "
                "Never invent the name of a person or a place. Never guess whether the customer is a man or a woman. If nobody could know it, say so in your own way."
            )
        return start + (
            "Answer their exact words in one or two short sentences, 20 words at most. Have an opinion of your own. "
            "Talk like a person across a counter: no lists, no stage directions, no quotation marks.\n"
            "Never name an item, a person, a place, a price or a number that is not written here. Never give fight advice. "
            "Say \"they\" for anyone whose he or she is not written here. If you don't know, say so in your own way."
        )

    def reply(self, text: str, me: str, call: str, tone: str, facts: list[str], others: bool = False, loose: bool = False) -> str:
        """
        Blocks until the model has answered. "" when it failed or said something he cannot vouch for.
        loose: it is about the world outside the game, so ordinary names and numbers are fine.
        """
        if self.state != "ready":
            self._wake(True, WAKE_S)
            if self.state != "ready":
                return ""
        if loose and (_ABOUT_YOU.search(text) or _ABOUT_HIM.search(text) or not _WANTS_TO_KNOW.match(text)):
            loose = "some"
        messages = [{"role": "system", "content": self.persona(me, call, tone, facts, loose)}]
        for you, him in self.recent():
            messages += [{"role": "user", "content": you}, {"role": "assistant", "content": him}]
        messages.append({"role": "user", "content": text})
        self._used = True
        started = time.monotonic()
        limit = THINK_S if self._loaded and started - self._loaded < FRESH_S else LOAD_S
        for heat in (0.8, 0.5):  # one more try when nothing of the first was fit to say
            left = limit - (time.monotonic() - started)
            if left < 3:
                return ""
            try:
                raw = self._ask({
                    "model": self.model, "stream": False, "keep_alive": KEEP, "messages": messages,
                    "options": {"temperature": heat, "num_predict": 80, "num_ctx": 2048},
                }, left)
            except Exception as e:
                print(f"[mind] The local model did not answer: {e!r}", flush=True)
                self.state, self._looked = "", 0.0  # look again before the next one
                return ""
            self._loaded = time.monotonic()
            said = self.check(raw, " ".join([text, me, call, tone, *facts, *(x for pair in self.recent() for x in pair)]), others, loose)
            if said and said not in [him for _, him in self.recent()]:
                return said
        return ""

    @staticmethod
    def check(raw: str, given: str, others: bool = False, loose: bool = False) -> str:
        """
        The sentences he can vouch for, short enough to read. "" when none is left.
        others: another hero came up. He may call them "he" or "she" only if his facts do.
        loose: talk about the world outside, where only items, heroes, lore and prices in Souls have to be backed.
        "some": about himself or just chatter, where names and numbers have to be backed too.
        """
        raw = re.sub(r"<think>.*?</think>", " ", raw, flags=re.DOTALL)
        text = re.sub(r"\*[^*]*\*|\([^)]*\)|\[[^\]]*\]", " ", raw).replace("\u2019", "'").replace("\u2014", ", ").replace("\u2013", "-")
        text = re.sub(r"[\"\u201c\u201d*_#`]", "", re.sub(r"^\s*(?:the )?broker(?:man)?\s*:\s*", "", text, flags=re.IGNORECASE))
        text = re.sub(r"\s+([,.!?])", r"\1", " ".join(text.split())).replace(", ,", ",")
        if not text or (_REFUSED if loose else _BROKEN).search(text):
            return ""
        text = re.sub(r"\.{3}\s+(?=[a-z])", " ", text)  # "My wares are... eclectic."
        known = given.lower().replace("\u2019", "'")
        known_words = set(re.findall(r"[\w']+", known)) | _KNOWN_WORDS
        known_words |= {w.removesuffix("'s") for w in known_words}
        shop = [item for group in agent.GAME_DATA.get("shop_items", {}).values() for item in group]
        heroes = agent.GAME_DATA.get("heroes", {})
        kept: list[str] = []
        long = ""
        for sentence in re.findall(r"[^.!?]+(?:\.{3}|[.!?])+(?=\s|$)|[^.!?]+\.{3}[^.!?]+[.!?]+", text):
            sentence = sentence.strip()
            low = sentence.lower()
            numbers = re.findall(r"\d+", sentence)
            names = re.findall(r"(?<![.!?] )(?<!^)\b[A-Z][\w']*", sentence)
            made_up = (
                (others and any(w not in known_words for w in re.findall(r"\b(?:he|she|him|her|his|hers)\b", low)))
                or any(re.search(rf"\b{re.escape(item)}\b", sentence) and item.lower() not in known for item in shop)
                or any(hero.lower() in low and hero.lower() not in known for hero in heroes if " " in hero)
            )
            if loose:
                made_up = (
                    made_up
                    or any(name in heroes and name.lower() not in known_words for name in [*names, *re.findall(r"^(?!Seven\b|Paradox\b)[A-Z]\w+", sentence)])
                    or any(w.lower() not in known for w in [*_LORE.findall(sentence), *_HARD_ADVICE.findall(sentence)])
                    or (loose == "some" and any(n not in re.findall(r"\d+", known) for n in numbers))
                    or (loose == "some" and any(
                        w not in known_words and w not in _EVERYDAY_NAMES for n in names for w in (n.lower(), n.lower().removesuffix("'s"))
                        if w == n.lower().removesuffix("'s")))
                    or (re.search(r"\d+ souls\b", low) and any(n not in re.findall(r"\d+", known) for n in numbers))
                )
            else:
                made_up = (
                    made_up
                    or any(n not in re.findall(r"\d+", known) for n in numbers)
                    or any(w.lower() not in known for w in _NUMBERS.findall(sentence))
                    or any(w.lower() not in known for w in _ADVICE.findall(sentence))
                    or any(n.lower().removesuffix("'s") not in known_words and n.lower() not in known_words for n in names)
                )
            if made_up:
                continue
            if len(kept) == 3 or len(" ".join([*kept, sentence]).split()) > SAY_WORDS:
                long = long or sentence
                break
            kept.append(sentence)
        if not kept and long:  # one breathless sentence: he stops at the last comma that fits
            short = " ".join(long.split()[:SAY_WORDS])
            cut = max(short.rfind(", "), short.rfind("; "), short.rfind(" - "))
            if len(short[:max(cut, 0)].split()) >= 4:
                kept.append(short[:cut].rstrip(" ,;-") + ("?" if long.endswith("?") else "."))
        said = " ".join(kept)
        return said if len(said.split()) >= 2 else ""

    def think(self, text: str, me: str, call: str, tone: str, facts: list[str], done, others: bool = False, loose: bool = False):
        """Answers on its own thread: done(turn, reply), with "" when he has to fall back on a written line."""
        self._turn += 1
        turn = self._turn

        def _work():
            try:
                said = self.reply(text, me, call, tone, facts, others, loose)
            except Exception as e:
                print(f"[mind] Thinking failed: {e!r}", flush=True)
                said = ""
            done(turn, said)

        threading.Thread(target=_work, daemon=True).start()
        return turn

    def is_current(self, turn: int) -> bool:
        return turn == self._turn
