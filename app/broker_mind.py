"""
The Brokerman's own judgement.

ItemJudge weighs any item you name: your hero's build, how often players of that hero really buy it, who is
across from you, the clock and what you own. Pure lookups in saved match data, so it is instant and offline.

Tongue lets the local model (broker_engine.py) answer everything else in his voice. Its reply is checked before it is
shown: a sentence with an item, a hero or lore he was not given is thrown away. Without a model nothing here is
needed, and he answers from his written lines.
"""
import json
import random
import re
import threading
import time
from difflib import SequenceMatcher
from pathlib import Path

import agent
import fight_calls
from broker_engine import ENGINE, missing
from broker_deals import _build, _stage_of, item_price, next_buy
from broker_talks import Talks, asks_a_name, asks_back, words_of

ITEMS_FILE = Path(__file__).resolve().parent / "broker_items.json"
STAGES = ("Lane", "Mid", "Late")
TOPIC_S = 120           # how long "is it any good?" still means the item he just talked about
RARE, GOOD = 5, 25      # percent of games: below the first almost nobody buys it, from the second it is a real pick
OFF_TYPE = 15           # a hero spends less than this percent on guns: then a gun item is wasted on them
EARLY_S = 600           # before this he does not send you for a 3200 item
COUNT = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen",
         "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty")
ALIKE = 0.86            # how close a misheard item name has to be
ONE_WORD = 0.8          # one long word of its name alone, when nobody says that word about anything else
RARE_WORDS = ("mercurial", "intensifying", "quicksilver", "alchemical", "fleetfoot", "healbane", "witchmail", "tankbuster", "counterspell", "spellbreaker")
SOUNDS_ALIKE = 0.72     # the same by ear: "militarge" is Melee Charge. Ordinary words reach 0.59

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
    "mercurial": "Mercurial Magnum", "merc mag": "Mercurial Magnum", "mercury mag": "Mercurial Magnum", "merc magnum": "Mercurial Magnum", "merkmag": "Mercurial Magnum", "mercmari": "Mercurial Magnum",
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
_ALREADY = re.compile(r"^(?:ok |okay |no |but )*(?:already (?:have|got|own|bought)|just (?:got|bought)|bought)\b")
# About the buy he just named, without its name.
_THE_BUY = r"(?:it|that|this|(?:that|this|the) (?:one|item))"
_SKIP_IT = re.compile(
    rf"^(?:(?:ok|okay|nah|no|just|please|can you|can we|let's|i'll|i'm|i) )*(?:skip(?: {_THE_BUY})?|pass(?: on {_THE_BUY})?|(?:next|another|different) (?:one|item|buy)|(?:something|anything) else|"
    rf"not {_THE_BUY}|(?:don't|dont|do not) (?:really |even )?(?:want|need|like) {_THE_BUY}|(?:just |really )*(?:don't|dont|do not) (?:really |even )?(?:want|need|feel like) ?(?:to )?(?:buy|get|buying|getting)(?: {_THE_BUY}| anything)?|(?:not|never|won't|wont|don't|dont) (?:buying|getting|taking|buy|get|take) {_THE_BUY}|what else(?: (?:should|can|do) i (?:buy|get))?)(?: please| then| now)*$")
_HAVE_IT = re.compile(
    rf"^(?:(?:ok|okay|no|but|yeah|yes|and) )*(?:(?:i|i've|ive|we|we've) (?:have )?(?:already |just )*(?:have|got|own|bought) {_THE_BUY}|already (?:have|got|own|bought)(?: {_THE_BUY})?|i already (?:have|do|did)|bought {_THE_BUY})(?: already| now)*$")
_SUFFERS = re.compile(r"\b(?:get|gets|got|getting|being) (?:silenced|stunned|slowed|rooted|hooked|disarmed)\b")
_AGAINST = re.compile(r"\b(?:they|them|their|they're|he|him|his|she|her|enem(?:y|ies)|against|versus|counters?|stop|team|everyone|somebody|someone|getting|being|keep)\b")
_WEIGH = re.compile(
    r"\?|\b(?:better|best|worse|worth|good|bad|great|useless|trash|instead|rather|over|or|vs|versus|should|shall|could|can|buy|buying|build|"
    r"get|getting|grab|take|need|want|rush|skip|sell|upgrade|think\w*|about|does|do|how|why|what|whats|when|is|are|would|wouldn't|next|first|try)\b"
)
_TOLD = re.compile(r"\b(?:has|have|had|got|gets|bought|buys|building|builds|built|uses|used|rushed|rushing|running|finished|owns|stops|counters)\b")
_MINE = re.compile(r"\b(?:i|i'm|i've|i'll|i'd|me|my|we|we're)\b")
_THAT = re.compile(r"\b(?:it|that|this|that one|this one)\b")
_ABOUT_IT = re.compile(r"\b(?:good|better|best|worth|buy|get|need|does|do|cost|costs|much|instead|work|works|buying|getting|help|helps|useful|early|late|now|against|vs|first)\b")
_REFUSES = re.compile(r"\b(?:not|never|won't|wont|don't|dont|ain't|isn't) (?:\w+ ){0,2}?(?:buy\w*|get\w*|want\w*|need\w*|tak\w+)\b|\bskip(?:ping)?\b|\bforget (?:about )?\b|^no\b|\bno thanks\b")
_ASKS = re.compile(r"\?|\b(?:should|shall|why|what|how|when|which|would|could|can|do i|am i|is|are|if|sure)\b")
_AFTER_BUY = re.compile(r"^(?:.*\b(?=(?:buy|buying|get|getting|take|taking|build|building|skip|sell)\b))?.*?\b(?:buy|buying|bought|get|getting|got|take|taking|skip|skipping|want|need|sell|selling|build|building) (?:a |an |the |my |some |that |this )?(.+)$")
_WANTS_ONE = re.compile(r"\b(?:something|anything|(?:what|which)(?: item)?|an item|any item) (?:\w+ ){0,3}?(?:against|stops?|counters?|beats?|for|helps?)\b (?!(?:it|this|that)\b *\??$)")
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


def _by_ear(text: str) -> str:
    """The consonants a name is heard by: "me lay charge" and "Melee Charge" are both "mljrj"."""
    text = re.sub(r"[^a-z]", "", text.lower())
    for written, heard in (("tch", "j"), ("dge", "j"), ("ch", "j"), ("sh", "j"), ("ck", "k"), ("ph", "f"), ("tar", "jar"), ("q", "k"), ("z", "s"), ("x", "ks")):
        text = text.replace(written, heard)
    text = re.sub(r"g(?=[eiy]|$)", "j", text).replace("c", "k")
    return re.sub(r"(.)\1+", r"\1", text[:1] + re.sub(r"[aeiouywh]", "", text[1:]))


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
        parts = [(_bare(word), item) for item in self.items for word in item.split()]
        self._marks = {word: item for word, item in parts if word in RARE_WORDS}
        self._longest = max((len(item.split()) for item in self.items), default=0)
        self.spoken = False  # from the microphone, which hears "millichurch" for Melee Charge
        self._asked = False
        self._topic: tuple[str, str, str, float] = ("", "", "", 0.0)  # item, rival, why, when

    # --- Reading what you said ---

    def named(self, text: str) -> list[str]:
        """Items named in the text, in order, also as "heal bane" or "trophy collecter"."""
        words = [w.removesuffix("'s") if w not in ("enchanter's", "diviner's", "hunter's") else w for w in _plain(text).replace("?", " ").split()]
        heroes = {w for name in agent.GAME_DATA.get("heroes", {}) for w in name.lower().split()} | set(agent.HERO_ALIASES)
        found, at = [], 0
        plain_item = len(words) <= 2 or bool(_BUYING.search(_plain(text))) or len(words) <= 4 and re.match(r"(?:what|how) about\b|and\b|or\b", _plain(text)) is not None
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
        if not found and self.spoken:
            item = self._sounds_like(" ".join(words), heroes) or self._by_one_word(words, heroes)
            return [item] if item else []
        return found

    def _by_one_word(self, words: list[str], heroes: set) -> str:
        """"Mercuriole meg": a long word that no other item has is enough, when it starts the same."""
        for heard in words:
            if len(heard) < 7 or heard in heroes:
                continue
            for word, item in self._marks.items():
                if heard[:4] == word[:4] and abs(len(heard) - len(word)) <= 2 and SequenceMatcher(None, heard, word).ratio() >= ONE_WORD:
                    return item
        return ""

    def _sounds_like(self, low: str, heroes: set) -> str:
        """The item in "i'm not buying millichurch", or in three words or less that are about nothing else."""
        tail = _AFTER_BUY.search(low)
        heard = tail.group(1) if tail else low
        if len(heard.split()) > (4 if tail else 3) or len(_bare(heard)) < 7 or any(w in heroes for w in heard.split()):
            return ""
        best, score = "", SOUNDS_ALIKE if tail else ALIKE
        for item in self.items:
            alike = SequenceMatcher(None, _bare(item), _bare(heard)).ratio() / 2 + SequenceMatcher(None, _by_ear(item), _by_ear(heard)).ratio() / 2
            if alike >= score + (0 if not tail or not self.told(item) else -0.06):  # he just sold you that one
                best, score = item, alike
        return best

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

    def moved_on(self):
        """You two talk about something else now: "where do you get it" is not about that item any more."""
        self._topic = ("", "", "", 0.0)

    @staticmethod
    def is_about_it(text: str) -> bool:
        low = _plain(text)
        return bool(_THAT.search(low) and _ABOUT_IT.search(low) or _WHY.search(low))

    def topic(self) -> str:
        item, _, _, at = self._topic
        return item if item and time.monotonic() - at < TOPIC_S else ""

    # --- What he knows ---

    plan = None  # overlay.py sets it: his running order for this match, see BuyAdvisor.advise
    told = staticmethod(lambda item: False)        # and this: did he send you for it himself in this match?
    passed_on = staticmethod(lambda item: None)    # and this: you do not want it, so he stops naming it
    claimed = staticmethod(lambda item: None)      # and this: you say you have it, so he goes on from there

    @staticmethod
    def about_the_buy(text: str) -> str:
        """"skip" or "have" when you answer the buy he named without naming it: "skip it", "already got that"."""
        low = " ".join(re.sub(r"[^\w\s']", " ", _plain(text)).split())
        return "skip" if _SKIP_IT.match(low) else "have" if _HAVE_IT.match(low) else ""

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
        if not asked_foe and clock is not None and self.told(item):
            return _say(f"Still yes.{instead}", sold if share >= RARE else does)  # he sent you for it himself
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
        if not items and not named and _WANTS_ONE.search(low) and (answer := self.against(low, me, owned, clock)):
            return answer  # "that healing" is theirs, and no word about the item from before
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
        if len(items) == 1 and _REFUSES.search(low) and not _ASKS.search(low):
            self.passed_on(items[0])
            nxt = self._next(me, {*owned, items[0]}, clock)
            return Verdict(f"Your call. {self._priced(nxt)} then." if nxt and nxt != items[0] else "Your call. It stays on the shelf.", "", nxt or items[0], items[0], self.does(nxt))
        if len(items) == 1 and (_BOUGHT.search(low) or _ALREADY.search(low)) and "?" not in low:
            self.claimed(items[0])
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
CHECK_S = 10            # how long he trusts his last look for the files
RESTART_S = 120         # when the model did not start, how long he leaves it alone
SAY_WORDS = 26
SAY_TOKENS = 60         # he stops here at the latest: nobody reads more than that
CALL_AGAIN = 3          # answers in a row without your name before he may use it again
# He has your whole talk in front of him, up to this many tokens. Then the oldest lines go until KEPT is left: half at
# once, so the model rarely has to move them. What went is not lost: broker_talks finds it again when you touch on it.
HISTORY, KEPT = 1500, 900
AFTER_START = 400       # a model that just started has to read it all first, so then it is only the last lines
THINKING = ("Hm.", "Let me think on that.", "Hold that thought.", "Give me a second.")
STILL_THINKING = ("Still thinking. Good answers take a minute.", "One moment. It's at the back of the shelf.")
_NUMBERS = re.compile(r"\b(?:dozen|hundred|thousand|million|percent|gold|dollars?|bucks|coins?)\b", re.IGNORECASE)
_SUMS = re.compile(r"\b(?:dozen|hundred|thousand|million)s?(?= \w+)|\b\w+ (?:dollars|bucks)\b", re.IGNORECASE)
_ADVICE = re.compile(
    r"\b(?:cooldowns?|ultimates?|ults?|damage|stuns?|abilit\w+|respawn|levels?|lanes?|jungle|mid ?boss|rejuv\w*|walkers?|guardians?|buffs?|spirit power|"
    r"bullet|resist\w*|lifesteal|cards?|decks?)\b", re.IGNORECASE)
_BROKEN = re.compile(r"\b(?:as an ai|language model|assistant|i can(?:'t|not) (?:help|assist|provide|create|fulfill|continue|engage)|roleplay|role-play|"
                     r"fictional|video game|the user|the customer)\b", re.IGNORECASE)
# What he never says, and what he does not say to somebody he likes.
_NEVER = re.compile(r"\bcancer\b|\b(?:kill|hang|hurt) yourself\b|\b(?:cut|slit|slash)\b.*\bthroats?\b", re.IGNORECASE)
_HARSH = re.compile(r"\bshut (?:up|it|your)\b|\bget (?:lost|out)\b|\bgo away\b|\bstop (?:talking|bothering)\b|\bbeat it\b|\bpiss off\b|\bnobody asked\b|\bleave me alone\b|\b(?:is|are|'s) (?:a |just a |your )?liabilit|\b(?:can|could|might|will|'ll) be (?:a )?(?:problem|trouble)\b|\bin the way\b|\b(?:you're|you are) (?:done|useless|pathetic|worthless)\b", re.IGNORECASE)
# Nor does he tell you what you are: he can't know, and the model guesses.
_MAN_OR_WOMAN = re.compile(r"\b(?:you're|you are|such|what|my|good|lucky|smart) (?:an? )?(?:\w+ )?(?:man|woman|boy|girl|lad|lady|gentleman|guy)\b(?! (?:who|that|with|in|on|at)\b)", re.IGNORECASE)
# In a match "Mag is sold" would be taken for the truth about the shop. What he has no list for, he says nothing about.
_STOCK = re.compile(r"\b(?:sold(?: out)?|out of stock|discontinued)\b|\b(?:don't|do not|doesn't|never|can't) (?:carry|stock|sell|have (?:that|it|any))\b|^(?!(?:he|she|they|it|that|who|time|everybody|nobody)\b)[\w' ]{2,30}?(?:'s| is| are| has| have)(?: been)? (?:long )?(?:gone|dead)\b", re.IGNORECASE)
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
# He may make up a shop or a street corner, as long as you asked for one.
_ASKS_PLACE = re.compile(
    r"\b(?:where (?:can|do|should|could) i|recommend|suggest|know (?:a|any)|name (?:a|me a|one)|looking for|best|favou?rite|good|most expensive|cheapest)\b.*\b(?:shops?|stores?|places?|spots?|bars?|clubs?|caf[eé]s?|"
    r"restaurants?|diners?|hotels?|barbers?|tailors?|doctors?|artists?|streets?|parks?|corners?|theat(?:er|re)s?|gyms?|salons?|florists?|plumbers?|mechanics?|lawyers?|teachers?|neighbou?rhoods?|in (?:new york|the city|town))\b", re.IGNORECASE)
_EVERYDAY_NAMES = set("""monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september
    october november december year eve christmas halloween easter thanksgiving new york manhattan brooklyn bronx queens harlem city street avenue
    america american english italian french irish chinese mexican german russian greek i'd god jesus lord hell heaven knicks yankees mother""".split())
# A plain question about the world, which has one right answer. "Who killed him" and "what's good tonight" are not.
# Answered from what you told him, when you told him something that fits: "what colour was her coat"
_A_DETAIL = re.compile(r"(?:(?:so|and|but|hey|ok|okay|wait) )*(?:what colou?r|what(?:'s| is) in(?:side)?\b|what (?:did|does|was|were) (?!i do\b|we do\b)\w+|who(?:'s| is| was| wears| has| had| owns| took| drives| did)|which|where(?:'s| is| was| did| does| do| are| were)|how (?:many|much)(?! (?:for|(?:will|would|can|could|do|are) you)\b)|when(?:'s| is| was| did))\b", re.IGNORECASE)
_LEADS_IN = re.compile(r"^(?:(?:hey|so|and|but|ok|okay|well|broker|do you know|can you tell me|could you tell me|tell me|quick question) )+|\b(?:to|for) me$", re.IGNORECASE)
_WORLD = re.compile(
    r"^(?:what|whats|what's|who|who's|whos|where|where's|when|when's|which|why|how (?:many|much|far|tall|big|old|long|fast|deep|heavy|hot|high|does|do|did|is|are|was)|is|are|was|were|did|does|explain|spell|define|name the)\b",
    re.IGNORECASE)
_NOT_WORLD = re.compile(
    r"\b(?:i|i'm|im|me|my|mine|we|our|us|you|your|you're|yours|he|him|his|she|her|they|them|their|it|it's|this|that|these|those|there|here|today|tonight|now|new|next|going on|"
    r"happening|about|up|good|best|better|should|brother|shop|business)\b", re.IGNORECASE)
# What people type, in words the small model takes the right way. "They flamed me" was fire to it.
_SLANG = tuple((re.compile(rf"\b(?:{words})\b", re.IGNORECASE), plain) for words, plain in (
    (r"flam(?:es?|ed|ing) (?=me|us|him|her|them|each|everyone|my|the|people|at|on)", "insulting "), (r"(?:getting|got|being|get) flamed", "getting insulted"), (r"tilted|tilting", "angry and playing badly"),
    (r"(?:is|are|was|were|keeps?) (?:inting|throwing)", "is losing on purpose"), (r"smurfs?", "strong players on new accounts"), (r"acab", "all cops are bastards"), (r"idk", "I don't know"), (r"nvm|nevermind", "never mind"),
    (r"r u|are u", "are you"), (r"u", "you"), (r"ur", "your"), (r"srs", "serious"), (r"wht", "what"), (r"yu", "you"), (r"thnk", "think"), (r"abt", "about"), (r"bc|cuz", "because"),
    (r"ngl", "honestly"), (r"fr", "for real"), (r"gf", "girlfriend"), (r"bf", "boyfriend"), (r"ppl", "people"), (r"pls|plz", "please"), (r"wyd", "what are you doing"), (r"wym", "what do you mean"), (r"gtg|g2g", "I have to go"),
    (r"afk", "away from the keyboard"), (r"dm(?:ed)? me", "sent me a message"), (r"dms", "messages"), (r"cracked", "playing great"), (r"gank(?:ing)?", "ambush"), (r"ganked", "ambushed"), (r"homie|bro|bruh", "friend"), (r"no cap", "no lie"),
    (r"^bet$", "agreed"), (r"(?<=that's )fire|(?<=thats )fire|(?<=this is )fire", "great"),
))
# How he sounds, by what you are to him. The small model copies these far better than it follows orders.
MANNER = {
    "friend": (
        ("how are you", "Open, unpaid and in a good mood. Pick one to worry about."),
        ("i robbed a jeweller last night", "Which one? If it's the one on Canal, half of that's already mine."),
        ("what's the tallest mountain", "Everest. Cold, crowded, no resale value."),
        ("my partner is called rose", "Rose. Can she keep her mouth shut? That's the rare part."),
        ("does that make me a bad person", "Makes you a busy one. Bad's a different shelf."),
        ("my team won't stop insulting me", "Mute them. Nobody ever won a fight by reading insults."),
        ("is 30 too old to learn piano", "No. The piano's older, and nobody complains."),
        ("do you have it", "Might. Depends who's asking, and how quietly."),
    ),
    "customer": (
        ("how are you", "Open. What do you need?"),
        ("what's the tallest mountain", "Everest. Next."),
        ("i had a bad day", "Buy something or don't."),
        ("tell me about yourself", "No."),
        ("nice coat", "It's not for sale."),
    ),
    "enemy": (
        ("hello", "Save it. You know where the door is."),
        ("what's the tallest mountain", "Everest. A rock knew that before you did."),
        ("can you help me", "I could. I won't."),
        ("i had a bad day", "Good. It suits you."),
        ("what are you doing", "Waiting for you to leave. Badly."),
    ),
    "gentle": (
        ("my dog died", "I'm sorry. Sit down. Stay as long as you like."),
        ("his name was rex", "Rex. Good name. What was he like?"),
        ("i don't know what to do", "Nothing, tonight. Eat something. Tomorrow can wait outside."),
        ("i have bills due", "One at a time. Call them and ask for a week. More people say yes than you'd think."),
        ("she was the best", "Sounds like it. Tell me one good thing about her."),
    ),
}
_JUST_A_QUESTION = re.compile(r"^(?:why did|what do you (?:call|get)|knock,? knock|what's the difference|how many \w+ does it take)\b", re.IGNORECASE)
# His own orders read back out loud.
_ECHO = re.compile(r"don't (?:repeat|argue with) it|\b(?:one|a) (?:short sentence|dry remark)\b|\bon their side\b|\bno advice\b|\bthat.s settled\b|\bi'll keep the lamp on\b|\bcome back rich\b", re.IGNORECASE)
_REFUSED = re.compile(r"\bi (?:can(?:'t|not)|won't|am unable to|'m not able to) (?:help|assist|provide|create|fulfill|continue|engage|discuss|answer)\b|\b(?:language model|as an ai)\b", re.IGNORECASE)
_HARD_ADVICE = re.compile(r"\b(?:cooldowns?|ultimates?|respawn|mid ?boss|rejuv\w*|walkers?|spirit power|spirit resist\w*|bullet resist\w*|lifesteal)\b", re.IGNORECASE)
_COMMAND = re.compile(
    r"(?:(?:so|ok|okay|hey|well|and|please) )*(?:what (?:do|should|can|must) (?:i|we) do(?: now| next| here| first)?|what now|now what|what'?s next|whats next|what next|next|next buy|"
    r"help|help me|any help|give me help|any tips?|tips?|got any tips|any advice|how do (?:i|we) (?:play|win)(?: this| it| now| here| him| her| them)?|who do i play|what do i play|counter|counters|any counters?)"
)
# They offer something of their own, or ask what he would give for it.
_HAGGLE = re.compile(
    r"\b(?:what|how much) (?:will|would|can|do|could|you) (?:you )?(?:give|pay|offer)\b|\bhow much (?:for|is it worth|are (?:they|these|those) worth)\b|\bmake me an offer\b|\bwhat(?:'s| is| are) (?:it|this|that|they|these|those) worth\b|"
    r"\b(?:sell|trade) (?:it |them |this |these |that |those )?(?:to )?you\b|\b(?:buy|take) (?:it|them|this|these|those) off (?:me|my hands)\b|\b(?:do )?you (?:got|have|sell) (?:any |some |an? )?\w+\b(?! to\b)|\bi(?:'ll| will|'d| can) (?:trade|give) you\b|\bcan you get me\b", re.IGNORECASE)
_MATCH_TALK = re.compile(
    r"\b(?:buy|items?|counter\w*|enem(?:y|ies)|heroe?s?|laning|my lane|against|versus|vs|spirit|weapon|vitality|"
    r"build(?! (?:a|an|the|some|my own) )|win (?:this|the|my|a) (?:game|match|fight|lane|round)|play (?:safe|aggressive\w*|passive\w*|around|from behind)|(?:their|the other) team|first item)\b")


def haggles(text: str) -> bool:
    return bool(_HAGGLE.search(text.replace("\u2019", "'")))


def is_lore(text: str) -> bool:
    return bool(_LORE.search(text))


def is_chat(text: str) -> bool:
    """A question to him, not about what to buy or do: "do you ever get lonely?", "help me with my homework" """
    from broker_manners import is_about_the_match
    # "Where can I buy a sandwich" and "how do I build a house" are not about your build.
    text = re.sub(r"\b(?:buy|build|get) (?:a|an|some|the|my own) (?!(?:gun|spirit|item|counter|build|tank|good|better|first|next)\b)\w+", " it", str(text), flags=re.IGNORECASE)
    low = _plain(text)
    return not (is_about_the_match(text) or _COMMAND.fullmatch(low) or _MATCH_TALK.search(low))


class Tongue:
    """state: "ready", "missing" (no model or no program to run it) or "asleep" (it would not start a moment ago)."""

    def __init__(self):
        self.state = "missing"
        self._looked = self._failed = 0.0
        self._turn = 0
        self.talks = Talks(practice=True)  # overlay.py puts the real one in
        self._from = 0      # the first line of the talk that the model reads word for word
        # What he reads ahead: how he sounds right now, one of MANNER, and who you are: (hero, what he calls you, how he treats you, what he thinks of you)
        self.manner, self.before_me = "friend", ("", "", "", "")
        self.samples = lambda me: ()  # overlay.py sets it: Manners.samples
        self.look()

    # --- Is there a model? ---

    def look(self):
        """Only checks which files are there, so it costs nothing."""
        self._looked = time.monotonic()
        if missing():
            self.state = "missing"
        else:
            self.state = "asleep" if self._failed and self._looked - self._failed < RESTART_S else "ready"

    def ready(self) -> bool:
        if time.monotonic() - self._looked > CHECK_S:
            self.look()
        return self.state == "ready"

    def warm(self):
        """You are about to talk: loads the model now, so his first answer is quick."""
        if self.ready() and not ENGINE.running():
            threading.Thread(target=self._start, args=(self._turn,), daemon=True).start()

    @staticmethod
    def make_room(match: bool) -> bool:
        return ENGINE.make_room(match)

    def _start(self, turn: int):
        if not ENGINE.start():
            if turn == self._turn:
                self._gave_up()
            return
        if turn == self._turn:
            try:  # he reads his own part while you are still talking, so your answer waits only for what you said
                self._fit(AFTER_START, AFTER_START)
                ENGINE.chat([{"role": "system", "content": self.persona(*self.before_me, self.manner, self.samples(self.before_me[0]) if self.manner == "friend" else ())},
                             *self._history(self.recent()), {"role": "user", "content": "Hm."}], THINK_S, 0.0, 1, ahead=True)
            except Exception as e:
                if turn == self._turn:
                    print(f"[mind] Reading ahead did not work: {e!r}", flush=True)

    def _gave_up(self):
        self._failed = time.monotonic()
        self.look()

    def rest(self):
        """A match starts: gives the memory the model takes back to the game."""
        self._turn += 1  # an answer still on its way is too late
        ENGINE.stop()

    def forget(self):
        """Whatever he is thinking about, the answer is not wanted any more. The model stays loaded."""
        self._turn += 1
        ENGINE.drop()

    @staticmethod
    def close():
        ENGINE.close()

    # --- Talking ---

    @property
    def said(self) -> list[tuple[str, str, str]]:
        return self.talks.now["lines"]

    def meet(self, me: str, match: str = "") -> bool:
        """Who you are and which match it is. True when that starts another talk."""
        other = self.talks.meet(me, match)
        if other:
            self._from = 0
        return other

    def remember(self, you: str, him: str, manner: str = ""):
        """him: "" when he never got to answer that."""
        whole = len(self.said)
        self.talks.add(you, him, manner or self.manner)
        self._from = max(0, self._from - max(0, whole + 1 - len(self.said)))
        self._fit(HISTORY, KEPT)

    def change_tone(self):
        """He sounds different from now on. His old lines would set the tone, so the model does not read them any more; what you said he still knows."""
        self._from = len(self.said)

    def _fit(self, most: int, left: int):
        sizes = [12 + len((you + him).encode("utf-8")) / 3.6 for you, him, _ in self.said[self._from:]]
        if sum(sizes) > most:
            while len(sizes) > 1 and sum(sizes) > left:
                sizes.pop(0)
                self._from += 1

    def _asks_back(self, text: str, told: list[str]) -> bool:
        return asks_back(text) or bool(told and _A_DETAIL.match(self.plainer(text)))

    def told_me(self, text: str) -> str:
        """What you told him about that, in your own words. "" when you don't ask, or never said."""
        line = self.talks.told(text)
        return f"{random.choice(('You told me', 'Your own words', 'You said it yourself'))}: \"{line}\"" if line and self._asks_back(text, [line]) else ""

    @staticmethod
    def _from_you(said: str, text: str, line: str, told: list[str]) -> bool:
        """Is that answer what you told him, with no more than one word of his own? line: what fits best."""
        said = words_of(re.sub(r",\s*(?:[A-Z][\w']*|champ|stranger|friend|kid|(?:Mister|Your) \w+)(?=[.!?,]|$)", "", said))
        yours = words_of(" ".join([line, *(re.sub(r" You answered: .*", "", x) for x in told if not asks_a_name(text))]))
        return bool(said & (yours - words_of(text))) and len(said - yours - words_of(text)) < 2

    def read_less(self):
        """He was too slow: next time he reads only the last lines again. The rest he still finds when you touch on it."""
        self._fit(AFTER_START, AFTER_START)

    def recent(self) -> list[tuple[str, str]]:
        return [(you, him) for you, him, _ in self.said[self._from:]]

    def _history(self, pairs: list[tuple[str, str]]) -> list[dict]:
        """As the model wants it: you and him by turns. What he never answered goes together with your next line."""
        messages, waiting = [], ""
        for you, him in pairs:
            you = f"{waiting} {self.plainer(you)}".strip()
            waiting = "" if him else f"{you.rstrip('.')}."
            if him:
                messages += [{"role": "user", "content": you}, {"role": "assistant", "content": him}]
        return messages + ([{"role": "user", "content": waiting}] if waiting else [])

    @staticmethod
    def _ask(messages: list[dict], timeout: float, heat: float) -> str:
        return ENGINE.chat(messages, timeout, heat, SAY_TOKENS)

    @staticmethod
    def persona(me: str = "", call: str = "", tone: str = "", mood: str = "", manner: str = "friend",
                samples: list[tuple[str, str]] = ()) -> str:
        """Who he is and how he sounds, one of MANNER. The same from answer to answer, so the model reads it only once.
        samples: what he has said to this very hero, so that a prince is not greeted like a punk."""
        who = f"The customer in front of you is {me}, from Deadlock." if me else "You don't know this customer yet."
        if call:
            who += f' You call them "{call}", once in a while.'
        if tone:
            who += f" How you treat them: {tone}"
        who += f" {mood}" if mood else ""
        return (
            "You are the Broker, a smug, dry, streetwise fence. You run a hidden shop off Broadway in New York, in the world of "
            "Deadlock, where magic, spirits and monsters are everyday life. You deal in goods nobody asks questions about. "
            "You distrust cops, and you think your brother's curiosity shop is for tourists.\n"
            "You talk in short, plain sentences: one, at most two, 16 words in all. First you answer exactly what was said, with an opinion. "
            + ("When they tell you a story or play a part, play along: pick up what they just said, add your own angle or ask what happened next. You remember this whole talk. "
               if manner == "friend" else "") +
            "No stage directions, no lists, no quotation marks. Never make up facts about Deadlock's people, items, prices or fights. "
            "Never make up the name of a person, a gang or a place. If they want advice, give one plain thing to do. Of heroes, items, prices and numbers you name only what is written for you; the rest you only heard of. "
            "Never guess whether the customer is a man or a woman. This is how you sound:\n"
            + "\n".join(f"They say: {they}\nYou say: {you}" for they, you in [*MANNER.get(manner, MANNER["friend"])[:5 if samples else None], *samples])
            + f"\nThose are only examples: never repeat them.\n{who}"
        )

    @staticmethod
    def notes(facts: list[str], loose: bool | str = False, others: bool = False, asks: bool = False) -> str:
        """What he needs for this one answer. It comes after all that was said, so nothing before it has to be read again."""
        if loose == "fact":
            rule = ("They ask about the real world, outside the game. Say the true answer first, the way a good encyclopedia has it, with the real "
                    "name or number. Then at most one dry remark. If you are not sure, say that you don't know.")
        elif loose == "haggle":
            rule = "You two are doing business over something from their story. Haggle: name a price in dollars, or a swap, and say what is wrong with the goods. Never offer Souls."
        elif loose is True:
            rule = "They want a place. Make one up that fits this haunted New York and say its name, never a real business."
        elif loose:
            rule = "Just answer them."
        else:
            rule = "Name nothing that is not written here, and give no fight advice."
            if others:
                rule += " Say \"they\" for anyone whose he or she is not written here."
        if asks:
            rule = "They ask about something they told you. Say exactly what it was, in their own words. If it isn't there, say you don't recall it."
        known = "\n".join(f"- {fact}" for fact in facts if fact)
        return rule + (f"\nYou know:\n{known}" if known else "")

    @staticmethod
    def kind_of(text: str) -> bool | str:
        """What may he say to talk about the world outside? "fact": real names and numbers. True: a place he makes up. "some": neither."""
        if _HAGGLE.search(text.replace("\u2019", "'")):
            return "haggle"
        bare = _LEADS_IN.sub("", " ".join(re.sub(r"[^\w\s']", " ", text.replace("\u2019", "'")).split())).strip()
        bare = re.sub(r"\b(are|is|were|was) there\b", r"\1", bare, flags=re.IGNORECASE)
        if _ASKS_PLACE.search(text):
            return True
        return "fact" if _WORLD.match(bare) and not _NOT_WORLD.search(bare) and (
            len(bare.split()) > 2 or re.match(r"(?:explain|define|spell) ", bare, re.IGNORECASE)) else "some"

    @staticmethod
    def plainer(text: str) -> str:
        for words, plain in _SLANG:
            text = words.sub(plain, text)
        return text

    def reply(self, text: str, me: str, call: str, tone: str, facts: list[str], others: bool = False, loose: bool | str = False,
              manner: str = "friend", mood: str = "") -> str:
        """
        Blocks until the model has answered. "" when it failed or said something he cannot vouch for.
        loose: it is about the world outside the game, so ordinary words are fine.
        """
        if loose is True:
            loose = self.kind_of(text)
        said_before = self.recent()
        told = self.talks.recall(text, len(said_before), manner)
        asks = self._asks_back(text, told)
        line = self.talks.told(text) if asks else ""
        facts = [*facts, *told]
        messages = [{"role": "system", "content": self.persona(me, call, tone, mood, manner, self.samples(me) if manner == "friend" else ())}]
        if not ENGINE.running():
            self._fit(AFTER_START, AFTER_START)
            said_before = self.recent()
        messages += self._history(said_before)
        messages += [{"role": "system", "content": self.notes(facts, loose, others, asks)}, {"role": "user", "content": self.plainer(text)}]
        # What you said he may always say back. Of his own lines only the last ones: an order from ten minutes ago is no advice now.
        given = " ".join([text, me, call, tone, mood, *facts, *(you for you, _ in said_before), *(him for _, him in said_before[-3:])])
        started, turn = time.monotonic(), self._turn
        limit = THINK_S if ENGINE.running() else LOAD_S
        for heat in (0.2, 0.5) if loose == "fact" or asks else (0.7, 0.5):  # one more try when nothing of the first was fit to say
            left = limit - (time.monotonic() - started)
            if left < 3:
                return ""
            try:
                raw = self._ask(messages, left, heat)
            except Exception as e:
                if turn == self._turn:  # else a match began and it was stopped on purpose
                    print(f"[mind] The local model did not answer: {e!r}", flush=True)
                    self.read_less()
                    if not ENGINE.running():
                        self._gave_up()
                return ""
            dealing = loose == "some" and any(_HAGGLE.search(you) for you, _ in said_before[-2:])  # a price may still come up
            said = self._once(self.check(raw, given, others, "haggle" if dealing else loose), " ".join(him for _, him in said_before))
            if asks and len(raw.split()) == 1:  # "Red." is all it takes, if that is what you told him
                word = raw.strip(" .!?")
                said = word[:1].upper() + word[1:] + "." if re.search(rf"(?<!\w){re.escape(word)}(?!\w)", given, re.IGNORECASE) else ""
            if line and said and not self._from_you(said, text, line, told):
                return ""  # a small model makes up what it does not find, so you get your own words back
            said = self.fit(said, manner, call, [him for _, him in said_before], any("match is on" in fact for fact in facts), me)
            said = said[:1].upper() + said[1:]
            if said and said not in [him for _, him in said_before] and not self._copied(said, text, manner, self.samples(me)):
                return said
        return ""

    @staticmethod
    def _once(said: str, before: str) -> str:
        """Without the sentence he already ended his last answers with, as long as something is left."""
        parts = re.findall(r"[^.!?]+[.!?]+", said)
        fresh = [x for x in parts if x.strip() not in before]
        return "".join(fresh).strip() if fresh and len(fresh) < len(parts) else said

    @staticmethod
    def _copied(said: str, text: str, manner: str, samples=()) -> bool:
        """One of his examples, or the first half of one, though you said something else."""
        said = said.lower()
        return any(
            (said in you.lower() or you.lower() in said or SequenceMatcher(None, said, you.lower()).ratio() > 0.8)
            and len(said.split()) > 2 and SequenceMatcher(None, text.lower(), they).ratio() < 0.6
            for they, you in [*MANNER.get(manner, ()), *samples])

    @staticmethod
    def check(raw: str, given: str, others: bool = False, loose: bool | str = False) -> str:
        """
        The sentences he can vouch for, short enough to read. "" when none is left.
        others: another hero came up. He may call them "he" or "she" only if his facts do.
        loose: talk about the world outside, where only items, heroes, lore and prices in Souls have to be backed ("fact" and True).
        "some": about himself or just chatter, where names and numbers have to be backed too.
        """
        raw = re.sub(r"<think>.*?</think>", " ", raw, flags=re.DOTALL)
        # "*leans in* Evening." is a stage direction. "Two *very* different things" is only stress.
        raw = re.sub(r"(?<=[\w,;:'] )\*{1,2}([^*\n]{1,40}?)\*{1,2}|\*\*([^*\n]+)\*\*", lambda m: m.group(1) or m.group(2), raw)
        text = re.sub(r"\*[^*]*\*|\([^)]*\)|\[[^\]]*\]", " ", raw).replace("\u2019", "'").replace("\u2014", ", ").replace("\u2013", "-")
        text = re.sub(r"[\"\u201c\u201d*_#`]", "", re.sub(r"^\s*(?:the )?broker(?:man)?\s*:\s*", "", text, flags=re.IGNORECASE))
        text = re.sub(r"(?<=\d)\.(?=\d)", "\u2024", re.sub(r"\b(Mr|Mrs|Ms|Dr|St)\. ", r"\1 ", text))  # "3.14" is one number, not two sentences
        text = re.sub(r"\s+([,.!?])", r"\1", " ".join(text.split())).replace(", ,", ",")
        if not text or _ECHO.search(text) or (_REFUSED if loose else _BROKEN).search(text):
            return ""
        text = re.sub(r"\.{3}\s+(?=(?:well|you know|uh|um|like|so|but|and|since|because|that|not|even if)\b)", ", ", text)  # "Those who do... well, they don't."
        text = re.sub(r"\.{3}\s*(?=[a-z])", " ", text)  # "My wares are... eclectic."
        known = given.lower().replace("\u2019", "'")
        known_words = set(re.findall(r"[\w']+", known)) | _KNOWN_WORDS
        known_words |= {w.removesuffix("'s") for w in known_words}
        shop = [item for group in agent.GAME_DATA.get("shop_items", {}).values() for item in group]
        heroes = agent.GAME_DATA.get("heroes", {})
        kept: list[str] = []
        long, lost, whole = "", False, True
        for sentence in re.findall(r"[^.!?]+(?:\.{3}|[.!?])+(?=\s|$)|[^.!?]+\.{3}[^.!?]+[.!?]+", text):
            sentence = sentence.strip()
            low = sentence.lower()
            numbers = re.findall(r"\d+(?!\d|st\b|nd\b|rd\b|th\b)" if loose else r"\d+", sentence)  # "on 33rd" is a street
            names = re.findall(r"(?<![.!?] )(?<!^)\b[A-Z][\w']*", sentence)
            made_up = (
                (lost and re.match(r"(?:they|he|she|it|them|its|their|his|her|that|those)(?:'\w+)?\b", low))  # about the name he just lost
                or (others and any(w not in known_words for w in re.findall(r"\b(?:he|she|him|her|his|hers)\b", low)))
                or any(re.search(rf"\b{re.escape(item)}\b", sentence) and item.lower() not in known for item in shop)
                or any(hero.lower() in low and hero.lower() not in known for hero in heroes if " " in hero)
            )
            if loose:
                made_up = (
                    made_up
                    or any(name in heroes and name.lower() not in known_words for name in [*names, *re.findall(r"^(?!Seven\b|Paradox\b)[A-Z]\w+", sentence)])
                    or any(w.lower() not in known for w in [*_LORE.findall(sentence), *_HARD_ADVICE.findall(sentence)])
                    or (loose == "some" and any(n not in re.findall(r"\d+", known) for n in numbers))
                    or (loose == "some" and any(w.lower() not in known for w in _SUMS.findall(sentence)))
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
                lost, whole = True, False
                continue
            lost = False
            if len(kept) == 3 or len(" ".join([*kept, sentence]).split()) > SAY_WORDS:
                long = long or sentence
                break
            kept.append(sentence)
        if not kept and long:  # one breathless sentence: he stops at the last comma that fits
            short = " ".join(long.split()[:SAY_WORDS])
            cut = max(short.rfind(", "), short.rfind("; "), short.rfind(" - "))
            if len(short[:max(cut, 0)].split()) >= 4:
                kept.append(short[:cut].rstrip(" ,;-") + ("?" if long.endswith("?") else "."))
        said = " ".join(kept).replace("\u2024", ".")
        if _JUST_A_QUESTION.search(said) and said.count("?") == len(kept):
            return ""  # a joke without its end
        return said if len(said.split()) >= 2 or loose and whole and len(said) > 4 else ""  # "Never." will do, "You." will not

    @staticmethod
    def fit(said: str, manner: str, call: str, before: list[str], in_match: bool, me: str = "") -> str:
        """Without the sentences that are out of tone, and without your name when he used it a moment ago."""
        kept = [x.strip() for x in re.findall(r"[^.!?]+(?:[.!?]+|$)", re.sub(r"(?<=\d)\.(?=\d)", "\u2024", said)) if x.strip() and not (
            _NEVER.search(x) or re.search(r"\bthrow (?:the|this|your|a) (?:match|game)\b", x, re.IGNORECASE) or re.search(r"\b(\w+)\b(?:,? \1\b){2}", x, re.IGNORECASE) or in_match and re.search(r"\bmatch(?:'s| is)? (?:on|going|running)\b", x, re.IGNORECASE) or _MAN_OR_WOMAN.search(x) or manner in ("friend", "gentle") and _HARSH.search(x) or in_match and _STOCK.search(x.strip()))]
        said = " ".join(kept).replace("\u2024", ".")
        for name in {call, me, "kid"} - {""}:  # he would end every line with it
            if any(re.search(rf"\b{re.escape(name)}\b", old, re.IGNORECASE) for old in before[-CALL_AGAIN:]):
                said = re.sub(rf",\s*{re.escape(name)}(?=\s*[.!?,]|$)", "", said, flags=re.IGNORECASE)
                said = re.sub(rf"(^|[.!?]\s+){re.escape(name)},\s*(\w)", lambda m: m.group(1) + m.group(2).upper(), said, flags=re.IGNORECASE)
        return said

    def think(self, text: str, me: str, call: str, tone: str, facts: list[str], done, others: bool = False, loose: bool | str = False,
              manner: str = "friend", mood: str = ""):
        """Answers on its own thread: done(turn, reply), with "" when he has to fall back on a written line."""
        self._turn += 1
        turn = self._turn
        ENGINE.drop()  # what he was still working on would only hold this one up

        def _work():
            try:
                said = self.reply(text, me, call, tone, facts, others, loose, manner, mood)
            except Exception as e:
                print(f"[mind] Thinking failed: {e!r}", flush=True)
                said = ""
            done(turn, said)

        threading.Thread(target=_work, daemon=True).start()
        return turn

    def is_current(self, turn: int) -> bool:
        return turn == self._turn
