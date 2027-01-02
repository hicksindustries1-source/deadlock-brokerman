"""
What you two talked about. The talk of this match is kept whole, and older ones in short, in broker_talks.json.
That file never gets larger than BYTES_MOST: the oldest talk goes first. It stays on this PC and never ships with the app.

A new talk begins when you walk in as another hero, in the next match, or after GAP_S of silence.
"""
import json
import math
import re
import threading
import time
from pathlib import Path

from live_api import write_json

TALKS_FILE = Path(__file__).resolve().parent / "broker_talks.json"
BYTES_MOST = 64 * 1024
GAP_S = 3 * 3600        # silence this long ends a talk
LINES_MOST = 300        # of the talk that is on. A long match has about 60
TALKS_MOST = 12         # older talks
LINES_OLD = 24          # lines he keeps of each of those, the telling ones
SAVE_AFTER_S = 4        # several lines in a row are one write

# "You", "him" and how he sounded: the first letter of a broker_mind.MANNER
Line = tuple[str, str, str]

_ASKS = re.compile(
    r"\b(?:remember|recall|remind me|last (?:time|game|match|night)|earlier|a while ago|(?:i|we|you) (?:\w+ )?(?:told|said|mentioned|promised|talked|spoke)|"
    r"(?:did|have) (?:i|we|you) (?:\w+ )?(?:say|said|tell|told|talk|talked|mention|promise|call)|what(?:'s| is| was) my|what(?:'s| is| was) (?:his|her|their|its) name|who am i|where (?:were|was) (?:we|i)|what were we|forg[eo]t)\b", re.IGNORECASE)
_A_NAME = re.compile(r"\bwhat(?:'s| is| was|s| were) (?:my|his|her|their|its|the) (?:[\w']+ )?names?\b|\bwhat (?:did|do) (?:i|we|you) (?:call|name)\b|\b(?:his|her|their|its) name again\b|\b(?:remember|recall|know) (?:my|his|her|their|its|the) (?:[\w']+ )?names?\b", re.IGNORECASE)
_WHOSE_NAME = re.compile(r"\b(?:my|his|her|their|our|the) ([a-z]+)'?s? names?\b", re.IGNORECASE)
_MY_NAME = re.compile(r"\bmy (?:real |full |own )?name(?:'s| is| was)\b|\bcall me\b|\bi(?:'m| am) (?:called|named)\b", re.IGNORECASE)
_NAMES = re.compile(r"\bnames?(?:'s| is| was|d)\b|\bcalled\b|\bcall (?:me|him|her|it|them)\b|\bnamed\b", re.IGNORECASE)
_QUESTION = re.compile(r"\?|^(?:(?:so|and|but|hey|ok|okay|well|then|broker|wait) )*(?:who|what|where|when|how|which|why|whose|do|does|did|is|are|was|were|can|will)\b", re.IGNORECASE)
_ABOUT_ME = re.compile(r"\b(?:i|i'm|my|i've|call me|name(?:'s| is)?|our|we're|we are)\b", re.IGNORECASE)
# What kind of answer a question wants: "where is it" is better served by "under the bed" than by "I love that hat"
_WANTS = ((re.compile(r"\bwhere\b", re.IGNORECASE), re.compile(r"\b(?:in|on|under|behind|at|near|inside|beside|by|street|upstairs|downstairs)\b", re.IGNORECASE)),
          (re.compile(r"\bhow (?:many|much)\b", re.IGNORECASE), re.compile(r"\d|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozen|hundred|thousand|million|half)\b", re.IGNORECASE)),
          (re.compile(r"\bwhat colou?r\b", re.IGNORECASE), re.compile(r"\b(?:red|blue|green|yellow|black|white|gr[ae]y|brown|purple|pink|orange|gold(?:en)?|silver)\b", re.IGNORECASE)),
          (re.compile(r"\bwhen\b", re.IGNORECASE), re.compile(r"\b(?:\w+day|dawn|noon|midnight|night|morning|evening|tomorrow|tonight|week|month|year|o'?clock|ago)\b", re.IGNORECASE)),
          (re.compile(r"\bwhat(?:'s| is| was) in(?:side)?\b", re.IGNORECASE), re.compile(r"\b(?:inside|in it|full of|there(?:'s| is| was| were))\b", re.IGNORECASE)),
          (re.compile(r"\b(?:my name|who am i)\b", re.IGNORECASE), re.compile(r"\b(?:my name|call me|i am an?|i'm an?)\b", re.IGNORECASE)))
_GOES_ON = re.compile(r"^(?:and )?(?:it|its|it's|he|his|he's|she|her|she's|they|inside)\b", re.IGNORECASE)
_SMALL_WORDS = set("""a an the and or but if so then than that this these those there here it its it's he she they them his her their him you your you're yours i i'm im
    me my mine we us our ours be is are was were been being am do does did done don't dont didn't have has had haven't will would can could can't cant should shall may might must
    to of in on at by for from with without into onto over under up down out off about as not no yes yeah yep nope ok okay oh ah uh um hmm well just like really very
    too also now when where what what's who who's why how which while because cause some any all every much many more most less few one ones thing things something anything
    nothing everything stuff get gets got getting go goes going gone went come comes came make makes made take takes took say says said tell tells told talk know knows knew think
    thinks thought want wants wanted need needs look looks see saw seen good bad right left back still again ever never always maybe kind sort lot little bit man kid guy guys
    broker brokerman hey hello hi thanks thank please let lets let's gonna wanna gotta remember earlier last time before did didn't name called call ain't i've i'll i'd he's she's they're we're""".split())


def words_of(text: str) -> set[str]:
    """The words that say what a line is about, with "knives" and "knife" counted as one."""
    found = set()
    for word in re.findall(r"[a-z0-9']+", text.lower().replace("\u2019", "'")):
        word = word.removesuffix("'s")
        if word in _SMALL_WORDS or len(word) < 3:
            continue
        word = word[:-3] + "y" if word.endswith("ies") and len(word) > 4 else word[:-1] if word.endswith("s") and not word.endswith("ss") else word
        word = next((word[:-len(end)] for end in ("ing", "ed", "er") if word.endswith(end) and len(word) - len(end) >= 3), word)
        word = word.removesuffix("e")
        word = word[:-1] + "f" if word.endswith("v") else word
        found.add(word)
    return found


def asks_back(text: str) -> bool:
    """ "Do you remember what I told you?", "what's my dog's name" """
    return bool(_ASKS.search(text.replace("\u2019", "'")))


def asks_a_name(text: str) -> bool:
    return bool(_A_NAME.search(text.replace("\u2019", "'")))


def _when(at: float) -> str:
    days = (time.time() - at) / 86400
    if time.strftime("%j %Y", time.localtime(at)) == time.strftime("%j %Y"):
        return "Earlier today"
    return f"Last {time.strftime('%A', time.localtime(at))}" if days < 7 else "A while ago"


def _new(hero: str = "", match: str = "") -> dict:
    return {"hero": hero, "match": match, "at": time.time(), "lines": []}


def _good_talk(talk) -> dict | None:
    if not isinstance(talk, dict) or not isinstance(talk.get("lines"), list) or type(talk.get("at")) not in (int, float) or not math.isfinite(talk["at"]):
        return None
    lines = [tuple(str(x)[:600] for x in line) for line in talk["lines"][-LINES_MOST:] if isinstance(line, list) and len(line) == 3]
    return {"hero": str(talk.get("hero", ""))[:40], "match": str(talk.get("match", ""))[:40], "at": min(float(talk["at"]), time.time()), "lines": lines}


class Talks:
    """practice: nothing is read or saved, for the demo."""

    def __init__(self, practice: bool = False):
        self.practice = practice
        self.now, self.before = _new(), []
        self.since = 0              # the first of his lines in this talk that still fits how he sounds
        self.is_out = True           # you were out of a match since the last line
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None
        self.keeps = lambda: True   # the House rule, set by overlay.py
        if not practice:
            self._load()

    def _load(self):
        try:
            saved = json.loads(TALKS_FILE.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, RecursionError):
            return
        if not isinstance(saved, dict):
            return
        before = saved.get("before")
        self.before = [talk for x in (before if isinstance(before, list) else []) if (talk := _good_talk(x)) and talk["lines"]][-TALKS_MOST:]
        self.now = _good_talk(saved.get("now")) or self.now

    # --- Which talk is this? ---

    def meet(self, hero: str, match: str = "") -> bool:
        """Who stands in front of him, and in which match. True when that is the start of another talk, or the return to an older one."""
        now = self.now
        other_hero = bool(hero and now["hero"] and hero != now["hero"])
        next_match = bool(match and now["match"] and match != now["match"] and self.is_out)
        self.is_out = not match
        if not (other_hero or next_match or now["lines"] and time.time() - now["at"] > GAP_S):
            now["hero"], now["match"] = hero or now["hero"], match or now["match"]
            return False
        if now["lines"]:
            self.before = [*self.before, {**now, "lines": self._telling(now["lines"])}][-TALKS_MOST:]
        again = next((x for x in reversed(self.before) if x["hero"] == hero and time.time() - x["at"] < GAP_S and (
            not match or not x["match"] or match == x["match"])), None) if other_hero else None
        if again:  # you only looked at another hero in the hideout
            self.before.remove(again)
        self.now = again or _new(hero, match)
        self.now["match"] = match or self.now["match"]
        self.since = 0
        self._save_soon()
        return True

    @staticmethod
    def _telling(lines: list[Line]) -> list[Line]:
        """The lines worth keeping of a talk that is over: what you said about yourself, and whole sentences before "lol"."""
        if len(lines) <= LINES_OLD:
            return list(lines)
        worth = lambda i: (2 * bool(_ABOUT_ME.search(lines[i][0])) + min(len(words_of(lines[i][0])), 5), i)
        return [lines[i] for i in sorted(sorted(range(len(lines)), key=worth, reverse=True)[:LINES_OLD])]

    def add(self, you: str, him: str, manner: str = "friend"):
        self.now["lines"].append((you[:600], him[:600], manner[:1]))
        self.now["at"] = time.time()
        extra = len(self.now["lines"]) - LINES_MOST
        if extra > 0:
            del self.now["lines"][:extra]
            self.since = max(0, self.since - extra)
        self._save_soon()

    def forget(self):
        self.now, self.before, self.since = _new(self.now["hero"], self.now["match"]), [], 0
        self.save()

    # --- What he still knows of it ---

    def _find(self, text: str, fresh: int, manner: str, most: int) -> tuple[list, list[int]]:
        """Everything he may look through, and where in it the lines are that fit."""
        asks, about, is_question = asks_back(text), words_of(text), bool(_QUESTION.search(text))
        if not (asks or about or is_question):
            return [], []
        lines = self.now["lines"]
        if asks or is_question or not fresh:
            fresh = 0  # a small model finds a thing from ten lines ago far better when it is put in front of him
        pool = [("Earlier in this talk", self.now["hero"], line) for line in lines[:max(0, len(lines) - fresh)]]
        if self.keeps():
            pool = [(f"{_when(talk['at'])}{', as ' + talk['hero'] if talk['hero'] and talk['hero'] != self.now['hero'] else ''}", talk["hero"], line)
                    for talk in self.before for line in talk["lines"]] + pool
        pool = [x for x in pool if x[2][0] and not _QUESTION.search(x[2][0]) and not re.match(r"you (?:got|have|sell|want|know|like|remember)\b", x[2][0], re.IGNORECASE)]  # what you asked is nothing you told him
        if not pool:
            return [], []
        bags = [words_of(line[0]) | (words_of(line[1]) if line[2] == manner[:1] else set()) for _, _, line in pool]
        often: dict[str, int] = {}
        for bag in bags:
            for word in bag:
                often[word] = often.get(word, 0) + 1
        found = []
        for i, bag in enumerate(bags):
            rare = [word for word in bag & about if asks or is_question or often[word] <= max(3, len(pool) // 12)]
            score = sum(1 / often[word] for word in rare)
            if score and (asks or is_question or len(rare) > 1 or len(max(rare, key=len)) > 4):
                line = pool[i][2][0]
                wants = sum(0.6 for question, answer in _WANTS if question.search(text) and answer.search(line))
                same = 0.3 * len({w for w in re.findall(r"[a-z']{4,}", text.lower()) if w in _SMALL_WORDS} & set(re.findall(r"[a-z']{4,}", line.lower())) - {"what", "that", "this", "with", "from", "have"})  # "who took it"
                found.append((score + wants + same + (0.5 if _ABOUT_ME.search(line) else 0), i))
        wants = [answer for question, answer in _WANTS if question.search(text)]
        if wants and found and not any(x.search(pool[i][2][0]) for x in wants for _, i in found):  # "I lost my umbrella", "red silk with a silver handle"
            found += [(score + 0.6, j) for score, i in found for j in range(i + 1, min(i + 4, len(pool))) if wants[0].search(pool[j][2][0])][:1]
        has = re.search(r"\bwho (has|got|took|stole|made|sent|gave) (it|him|her|them|that|this)\b", text, re.IGNORECASE)
        if not found and has:  # "a cab driver has it"
            found = [(i, i) for i in range(len(pool)) if re.search(rf"\b{has[1]} (?:it|him|her|them|that|this)\b", pool[i][2][0], re.IGNORECASE)][-1:]
        whose = _WHOSE_NAME.search(text.replace("\u2019", "'"))
        if whose:  # "my sister Delilah is missing" has her name in it, "I should see my sister" has not
            named = re.compile(rf"\b{re.escape(whose[1])},? (?!(?:is|was|has|had|said|says|who|and|but|or|in|on|at|to|needs?|wants?|again|lives?|works?|will|would|can|took|for|with|from|now|today|went|got|gets|did|does|thinks?|likes?|loves?|hates?|knows?)\b)[a-z']+|\b(?:called|named|name(?:'s| is| was)) ", re.IGNORECASE)
            found = [(score + 2 * bool(named.search(pool[i][2][0])), i) for score, i in found]
        if found and _A_NAME.search(text):  # "my butler disagrees", "his name is Percival"
            found += [(score + 3, j) for score, i in found for j in range(i + 1, min(i + 3, len(pool))) if _NAMES.search(pool[j][2][0]) and re.match(r"(?:and |but |i )?(?:his|her|its|their|he|she|it|they|call(?:ed)?|named?)\b", pool[j][2][0], re.IGNORECASE) and j not in {k for _, k in found}]
        if not found and _A_NAME.search(text):  # "what was his name again": the last one you gave
            found = [(i, i) for i in range(len(pool)) if _NAMES.search(pool[i][2][0]) and not _MY_NAME.search(pool[i][2][0])][-1:]
        if re.search(r"\bmy (?:own )?name\b", text, re.IGNORECASE) and not whose:  # "her name is Delilah" is not yours
            found = [(i, i) for i in range(len(pool)) if _MY_NAME.search(pool[i][2][0])][-1:]
        if whose and most == 1 and not any(named.search(pool[i][2][0]) for _, i in found):
            found = []
        if re.search(r"\bwho am i\b", text, re.IGNORECASE):
            found = [(i, i) for i in range(len(pool)) if _WANTS[-1][1].search(pool[i][2][0])]
        if not found and asks and (most > 1 or re.search(r"\bwhat (?:did )?(?:i|we) (?:just )?(?:told|tell|said|say|talked?)\b", text, re.IGNORECASE)):  # "remember what I told you?": the lines that say the most about you
            found = [(len(bags[i]), i) for i in range(len(pool)) if _ABOUT_ME.search(pool[i][2][0]) and len(bags[i]) > 1]
        best = sorted(i for _, i in sorted(found, reverse=True)[:most if asks else 1])
        if is_question and most > 1:  # "there was a note in it", "it said help me": a story goes on in the next line
            best = sorted({*best, *(i + 1 for i in best if i + 1 < len(pool) and pool[i + 1][0] == pool[i][0])})
        return pool, best

    def recall(self, text: str, fresh: int, manner: str = "friend", most: int = 3) -> list[str]:
        """
        What was said before the last `fresh` lines, which he has in front of him anyway, and fits what you say now.
        His own words come back only when he still sounds the same: a warm line would spoil a cold answer.
        """
        pool, best = self._find(text, fresh, manner, most)
        return [f"{when} they said: \"{line[0].rstrip('.')}\"." + (f" You answered: \"{line[1]}\"" if line[1] and line[2] == manner[:1] else "")
                for when, _, line in (pool[i] for i in best)]

    def told(self, text: str) -> str:
        """The one thing you said that fits best, short enough for a card."""
        pool, best = self._find(text, 0, "-", 1)
        if not best:
            return ""
        line, i = pool[best[0]][2][0].rstrip("."), best[0] + 1
        if not asks_a_name(text) and i < len(pool) and pool[i][0] == pool[i - 1][0] and _GOES_ON.search(pool[i][2][0]):  # "There was a note in it. It said help me"
            line += ". " + pool[i][2][0][:1].upper() + pool[i][2][0][1:].rstrip(".")
        words = line.split()
        return " ".join(words[:22]) + ("..." if len(words) > 22 else "")

    # --- The file ---

    def _save_soon(self):
        if self.practice or not self.keeps():
            return
        with self._lock:
            if self._timer is None:
                self._timer = threading.Timer(SAVE_AFTER_S, self.save)
                self._timer.daemon = True
                self._timer.start()

    def save(self):
        """Safe from any thread. Without the sad things you told him: those are not for a file."""
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            if self.practice or not (self.keeps() or not self.now["lines"] and not self.before):
                return  # switched off, unless there is something to wipe
            try:
                strip = lambda talk: {**talk, "lines": [list(x) for x in list(talk["lines"]) if x[2] != "g"]}
                now, before = strip(self.now), [x for x in map(strip, list(self.before)) if x["lines"]]
                while len(json.dumps({"now": now, "before": before}, indent=2).encode()) > BYTES_MOST:
                    if before:
                        before.pop(0)
                    else:
                        now["lines"] = now["lines"][len(now["lines"]) // 4 + 1:]
                write_json(TALKS_FILE, {"now": now, "before": before})
            except OSError as e:
                print(f"[talks] Could not save what you two said: {e!r}", flush=True)
