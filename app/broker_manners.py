"""
How the Brokerman treats the hero who just walked into his shop. Every line is in broker_manners.json.

Answers talk that is not a question for advice and not intel: "I fight for Ixia", "you old crook", "good
evening". improvise() has an answer for anything else, off the top of his head, when the local model is not
there. Pure lookups, so it is instant and works offline. A missing file means he says what he said before.
"""
import json
import random
import re
import time
from difflib import SequenceMatcher
from pathlib import Path

MANNERS_FILE = Path(__file__).resolve().parent / "broker_manners.json"
MAX_WORDS = 14
ALIKE = 0.8           # how close a misheard lore name has to be
ANYONE = "Any"        # his manners towards a hero he does not know

# What you are doing when you talk to him in character. The first that fits wins.
_MOODS = (
    ("rude", r"\bshut up\b|\bidiots?\b|\bfools?\b|\bthie(?:f|ves)\b|\bcrooks?\b|\bliars?\b|\bswindl\w*|\bcheat(?:er|s|ing)?\b|\bscum\w*|"
             r"\bfrauds?\b|\bcowards?\b|\bstupid\b|\bugly\b|\bpathetic\b|\bhow dare\b|\bout of my way\b|\b(?:hate|damn|screw|curse) you\b|"
             r"\b(?:kill|hurt|gut|burn|rob|end|arrest|crush|break|stab|shoot) (?:you|your)\b|\bsleaz\w*|\bget lost\b"),
    ("bye", r"^(?:bye|goodbye|good bye|farewell|so long|good ?night|see you|see ya|later|i must go|i have to go|i'?m (?:off|leaving)|until (?:next|we))\b"),
    ("thanks", r"\bthanks?\b|\bthank you\b|\bgrateful\b|\bappreciate\b|\bmuch obliged\b"),
    ("won", r"\b(?:i|we)(?:'?ve)? (?:just )?won\b|\bvictory is (?:ours|mine)\b"),
    ("lost", r"\b(?:i|we)(?:'?ve)? (?:just )?lost\b(?! (?:my|our|a|the|all|some) (?!(?:last )?(?:game|match|lane|round|fight|bout|duel)))|\bdefeated (?:me|us)\b"),
    ("who", r"\bwho (?:am i|are you|do you think)\b|\bdo you (?:know|remember|recogni[sz]e) (?:who|me|my)\b|\bremember me\b|\bmy name(?:'?s| is)\b|\bcall me\b"),
    ("business", r"\bwares\b|\bfor sale\b|\bbusiness\b|\bmerchandise\b|\bshopping\b|\bpurchase\b|\bwhat (?:do|have|are) you (?:have|sell|selling|got)\b|"
                 r"\bshow me (?:what|your|the)\b|\byour (?:finest|best)\b|\btrade\b|\bhere to buy\b|\bbuy something\b|\bneed (?:a|some|something|new) ?\w*$|\bgoods\b"),
    ("cause", r"\bfight\w*|\bbattles?\b|\bwar\b|\bcrush\b|\bdestroy\b|\bdefeat\b|\bconquer\b|\bslay\b|\bready\b|\britual\b|\bglory\b|\bvictory\b|\bfor my\b|"
              r"\brevenge\b|\bvengeance\b|\bblood\b|\bwin\b|\bkill (?:them|him|her|every\w*)\b|\bhunt(?:ing)?\b|\blet'?s go\b"),
    ("hello", r"^(?:hello|hi|hey|yo|greetings|salutations|howdy|good (?:evening|morning|day|afternoon)|evening|well met)\b|\bshopkeep\w*|\bhow are you\b|\bbroker\w*"),
)
_MOODS = tuple((mood, re.compile(words)) for mood, words in _MOODS)
_WHO = dict(_MOODS)["who"]
# About the match, not to him: he needs a name for these.
_TACTICS = re.compile(
    r"\b(?:dying|died|dives?|diving|lanes?|items?|build|farm\w*|push\w*|gank\w*|ults?|ulted|ultimate|counter\w*|keeps?|guardians?|walkers?|"
    r"shrines?|urn|rift|rejuv\w*|mid ?boss|jungle|cooldowns?|bought|souls|heat|heal(?:ing)?|parry|level|tier|behind|rotat\w*|roam\w*|flank\w*|missing|fed)\b"
)
_TO_HIM = re.compile(r"\b(?:i|i'?m|i'?ll|i'?ve|i'?d|me|my|mine|we|our|ours|you|you'?re|your|yours)\b")
_FEELING = re.compile(
    r"\bdo you (?:like|know|trust|hate|miss|remember)\b|\b(?:hate|love|miss|despise|adore|loathe|trust|forgive|avenge|marry|married|betray\w*)\b|\bfriends? (?:of|with)\b|"
    r"\bi(?:'?ll| will| shall| must|'?m going to|'?m gonna| am going to| want to| have to) (?:\w+ )?(?:kill|end|crush|destroy|bury|beat|defeat|hunt|stop|find|save|protect)\b"
)
_SUM = re.compile(r"^(?:(?:what'?s|what is|how much is|hey|broker|so|and|ok|calculate|solve|what) )*(\d{1,6}) ?(plus|times|multiplied by|minus|divided by|x|[-+*/]) ?(\d{1,6}) ?=?\??$")
_DO = {
    "plus": lambda a, b: a + b, "+": lambda a, b: a + b, "minus": lambda a, b: a - b, "-": lambda a, b: a - b,
    "times": lambda a, b: a * b, "multiplied by": lambda a, b: a * b, "x": lambda a, b: a * b, "*": lambda a, b: a * b,
    "divided by": lambda a, b: a / b if b else None, "/": lambda a, b: a / b if b else None,
}
_KINDS = (
    ("or", r"^(?!.*\bwhat\b).*\b\w+ or \w+"),
    ("why", r"^(?:but |and |so )?(?:why|how come)\b"),
    ("how_much", r"^(?:but |and |so )?how (?:much|many|tall|big|long|far|heavy|fast|rich|strong|often|deep|high|wide)\b"),
    ("how", r"^(?:but |and |so )?how\b"),
    ("who", r"^(?:but |and |so )?(?:who|whose)\b"),
    ("when", r"^(?:but |and |so )?when\b"),
    ("where", r"^(?:but |and |so )?where\b"),
    ("which", r"^(?:but |and |so )?which\b"),
    ("what", r"^(?:but |and |so )?what\b"),
    ("yesno", r"^(?:but |and |so )?(?:is|are|am|was|were|do|does|did|can|could|will|would|should|have|has|had|ever|isn't|aren't|don't|doesn't|didn't|won't|can't)\b"),
)
_ASKS = re.compile(r"^(?:what|how|should|where|which|when|any|got any|give|help|vs|versus|against)\b")


def plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s']", " ", str(text).lower().replace("\u2019", "'")).split())


def read_file() -> dict:
    """{"heroes": ..., "names": ...}, both empty when the file is missing or odd."""
    try:
        data = json.loads(MANNERS_FILE.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError, RecursionError) as e:
        print(f"[manners] broker_manners.json could not be read: {e!r}", flush=True)
        data = {}
    data = data if isinstance(data, dict) else {}
    return {part: data[part] if isinstance(data.get(part), dict) else {} for part in ("heroes", "names", "anything", "plans")}


def _lines(found) -> list[str]:
    if not isinstance(found, list):
        return []
    return [x.strip() for x in found if isinstance(x, str) and x.strip() and len(x.split()) <= MAX_WORDS]


def is_about_the_match(text: str) -> bool:
    return bool(_TACTICS.search(plain(text)))


def is_feeling(text: str) -> bool:
    """"I hate Pocket" is not intel on Pocket, and "I'll end Haze" is not a question about Haze."""
    low = plain(text)
    return bool(_FEELING.search(low)) and not _ASKS.search(low) and not _TACTICS.search(low)


class Manners:
    def __init__(self):
        data = read_file()
        self._heroes, self._names, self._any = data["heroes"], data["names"], data["anything"]
        self._plans = data["plans"]
        self._topics: list[tuple[int, re.Pattern, list[str], bool]] = []
        for number, entry in enumerate(found if isinstance(found := self._any.get("topics"), list) else []):
            try:
                self._topics.append((number, re.compile(entry[0]), _lines(entry[1]), "weak" in entry[2:]))
            except (re.error, TypeError, IndexError, KeyError) as e:
                print(f"[manners] Topic {number} in broker_manners.json is not right: {e!r}", flush=True)
        self._last: dict[str, str] = {}

    def _of(self, me: str) -> dict:
        found = self._heroes.get(me) or self._heroes.get(ANYONE)
        return found if isinstance(found, dict) else {}

    def call(self, me: str) -> str:
        """What he calls you, "" when he does not know you."""
        name = self._of(me).get("call") if me in self._heroes else ""
        return name.strip() if isinstance(name, str) and len(name.split()) <= 3 else ""

    def tone(self, me: str) -> str:
        """How he treats this hero, in one line."""
        tone = self._of(me).get("tone")
        return tone.strip() if isinstance(tone, str) else ""

    def knows(self, me: str) -> list[str]:
        """What he has to say about this hero's own story: every line there was checked against the game's lore."""
        about = self._of(me).get("about") if me in self._heroes else None
        entries = [e for e in about if isinstance(e, list) and len(e) == 2] if isinstance(about, list) else []
        return [line for entry in entries for line in _lines(entry[1])[:1]]

    def _pick(self, key: str, lines: list[str]) -> str:
        fresh = [x for x in lines if x != self._last.get(key)] or lines
        self._last[key] = random.choice(fresh) if fresh else ""
        return self._last[key]

    def line(self, me: str, mood: str) -> str:
        """One of his lines for this hero, never the same one twice in a row. "" when there is none."""
        return self._pick(f"{me}/{mood}", _lines(self._of(me).get(mood)))

    def names(self, me: str) -> list[str]:
        """Places and people from this hero's story, to listen for."""
        found = self._of(me).get("names") if me in self._heroes else None
        return [x for x in found if isinstance(x, str)] if isinstance(found, list) else []

    def mend(self, me: str, text: str) -> str:
        """"i fight for ixio" -> "i fight for Ixia", for the names in this hero's own story."""
        for name in self.names(me):
            for heard in _lines(self._names.get(name)) + [name.lower()]:
                text = re.sub(rf"\b{re.escape(heard)}\b", name, text, flags=re.IGNORECASE)
        return text

    def on_plan(self, plan: str) -> str:
        """What he says to "going to farm". Every line is true at any point of a match."""
        return self._pick(f"plan/{plan}", _lines(self._plans.get(plan))) or "Go on, then."

    # --- Anything else ---

    def news(self, how_many: int = 1) -> list[str]:
        """The word in New York, from the game's own newspaper."""
        found = _lines(self._any.get("news"))
        return random.sample(found, min(how_many, len(found)))

    def asks_for_news(self, text: str) -> bool:
        """The first topic is the news."""
        return bool(self._topics and self._topics[0][1].search(plain(text)))

    def is_about_something(self, text: str) -> bool:
        """He has a line for the subject itself. The weak ones ("should I", "kill") are also words of a match."""
        low = plain(text)
        return any(not weak and words.search(low) for _, words, _, weak in self._topics)

    @staticmethod
    def exact(text: str) -> str:
        """Sums, the clock and the date: a model may get these wrong. "" for anything else."""
        low = plain(text)
        found = _SUM.search(" ".join(str(text).lower().split()))
        if found:
            total = _DO[found.group(2)](int(found.group(1)), int(found.group(3)))
            if total is not None:
                return f"{total:g}. I count for a living." if abs(total) < 1e6 else f"{total:.0f}. I count for a living."
        if re.search(r"\bwhat time is it\b|\bwhat(?:'?s| is) the time\b(?! of)|^what time$|\b(?:got|have) the time\b", low):
            return f"{int(time.strftime('%I'))}:{time.strftime('%M %p')}. Late enough to be up to something."
        if re.search(r"\bwhat(?:'?s| is) (?:the |today'?s )?date\b(?! of)|\bwhat day is (?:it|today)\b|\bwhat(?:'?s| is) today$", low):
            return f"{time.strftime('%A, %B')} {int(time.strftime('%d'))}. I date nothing. Dates are evidence."
        return ""

    def improvise(self, text: str, sure: bool = False) -> str:
        """
        An answer to anything at all, off the top of his head: some seventy subjects, then by the kind of
        question. sure=True: "" when it is about nothing he has a line for.
        """
        low = plain(text)
        if self.exact(text):
            return self.exact(text)
        if self.asks_for_news(text):
            line = self._pick("news", _lines(self._any.get("news")))
            if line:
                return line
        for number, words, lines, _ in self._topics:
            if lines and words.search(low):
                return self._pick(f"topic/{number}", lines)
        if sure:
            return ""
        kind = next((kind for kind, words in _KINDS if re.search(words, low)), "what" if "?" in str(text) else "")
        asks = self._any.get("asks")
        lines = _lines(asks.get(kind)) if kind and isinstance(asks, dict) else []
        if not lines:
            kind = "short" if len(low.split()) < 3 else "says"
            lines = _lines(self._any.get(kind))
        return self._pick(f"any/{kind}", lines) or "You've got me there. That's rare."

    def _topic(self, me: str, low: str) -> str:
        words, named = set(low.replace("'s", "").split()), {x.lower() for x in self.names(me)}
        for who in (me, ANYONE):
            about = self._heroes.get(who)
            about = about.get("about") if isinstance(about, dict) else None
            for number, entry in enumerate(about if isinstance(about, list) else []):
                if not (isinstance(entry, list) and len(entry) == 2 and isinstance(entry[0], list)):
                    continue
                for key in entry[0]:
                    if not isinstance(key, str):
                        continue
                    close = who == me and key in named and any(
                        len(w) > 5 and SequenceMatcher(None, w, key).ratio() >= ALIKE for w in words
                    )
                    if key in words or close or (" " in key and re.search(rf"\b{re.escape(key)}\b", low)):
                        line = self._pick(f"{who}/about/{number}", _lines(entry[1]))
                        if line:
                            return line
        return ""

    def answer(self, me: str, text: str, sure: bool = False) -> str:
        """
        His answer to something said in character, "" when it does not sound like that.
        sure=True: only when you ask who he takes you for, or named something from this hero's story.
        """
        low = plain(self.mend(me, text))
        if sure and _WHO.search(low):
            return self.line(me, "who")
        if sure and not any(name.lower() in low.replace("'s", "").split() for name in self.names(me)):
            return ""
        line = self._topic(me, low)
        if line or sure or _TACTICS.search(low):
            return line
        mood = next((mood for mood, words in _MOODS if words.search(low)), "")
        asks = "?" in text or any(re.search(words, low) for _, words in _KINDS)
        if mood in ("cause", "won", "lost") and asks:  # "who would win, a bear or a shark?" is no battle cry
            return self.improvise(text, sure=True) or self.line(me, mood)
        if not mood and _TO_HIM.search(low):
            # "Do you like pizza" gets pizza. "As you wish" is for the words that are about nothing else.
            return self.improvise(text, sure=not asks) or self.line(me, "talk")
        return self.line(me, mood) if mood else ""
