"""
How the Brokerman treats the hero who just walked into his shop. Every line is in broker_manners.json.

Answers talk that is not a question for advice and not intel: "I fight for Ixia", "you old crook", "good
evening". improvise() has an answer for anything else, off the top of his head, when the local model is not
there. Pure lookups, so it is instant and works offline. A missing file means he says what he said before.
"""
import hashlib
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
    ("rude", r"\bshut up\b(?! you (?:\w+ )?(?:love|like|miss|adore|need|want) me\b)|\bidiots?\b|\bfools?\b|\bthie(?:f|ves)\b|\bcrooks?\b|\bliars?\b|\bswindl\w*|\bcheat(?:er|s|ing)?\b|\bscum\w*|"
             r"\bfrauds?\b|\bcowards?\b|\bstupid\b|\bugly\b|\bpathetic\b|\bhow dare\b|\bout of my way\b|\b(?:hate|damn|screw|curse) you\b|"
             r"\b(?:kill|hurt|gut|burn|rob|end|arrest|crush|break|stab|shoot) (?:you|your)\b|\bsleaz\w*|\bget lost\b"),
    ("bye", r"^(?:bye|goodbye|good bye|farewell|so long|good ?night|see you|see ya|later|i must go|i have to go|i'?m (?:off|leaving)|until (?:next|we))\b"),
    ("thanks", r"\bthanks?\b|\bthank you\b|\bgrateful\b|\bappreciate\b|\bmuch obliged\b"),
    ("won", r"\b(?:i|we)(?:'?ve)? (?:just )?won\b|\bvictory is (?:ours|mine)\b"),
    ("lost", r"\b(?:i|we)(?:'?ve)? (?:just )?lost\b(?! (?:my|our|a|the|all|some) (?!(?:last )?(?:game|match|lane|round|fight|bout|duel)))|\bdefeated (?:me|us)\b|"
             r"\b(?:had|was|what) (?:a |such a |my |the )?(?:really |so )?(?:bad|terrible|awful|horrible|rough|worst) (?:match|game|round)\b|\b(?:match|game) was (?:bad|terrible|awful|horrible|rough)\b"),
    ("who", r"\bwho (?:am i|are you|do you think)\b|\bdo you (?:know|remember|recogni[sz]e) (?:who|me|my)\b|\bremember me\b|\bmy name(?:'?s| is)\b|\bcall me\b|\bwhat(?:'?s| is) my (?:own )?name\b"),
    ("business", r"\bwares\b|\bfor sale\b|\bbusiness\b|\bmerchandise\b|\bshopping\b|\bpurchase\b|\bwhat (?:do|have|are) you (?:have|sell|selling|got)\b|"
                 r"\bshow me (?:what|your|the)\b|\byour (?:finest|best)\b|\btrade\b|\bhere to buy\b|\bbuy something\b|\bneed (?:a|some|something|new) ?\w*$|\bgoods\b"),
    ("cause", r"\bfight\w*|\bbattles?\b|\bwar\b|\bcrush\b|\bdestroy\b|\bdefeat\b|\bconquer\b|\bslay\b|\bready\b|\britual\b|\bglory\b|\bvictory\b|\bfor my\b|"
              r"\brevenge\b|\bvengeance\b|\bblood\b|\bwin\b|\bkill (?:them|him|her|every\w*)\b|\bhunt(?:ing)?\b|\blet'?s go\b"),
    ("hello", r"^(?:hello|hi|hey|yo|greetings|salutations|howdy|good (?:evening|morning|day|afternoon)|evening|well met)\b|\bshopkeep\w*|\bhow are you\b|^(?:\w+ )?broker\w*$"),
)
_MOODS = tuple((mood, re.compile(words)) for mood, words in _MOODS)
_WHO = dict(_MOODS)["who"]
# About the match, not to him: he needs a name for these.
_TACTICS = re.compile(
    r"\b(?:dying|died|dives?|diving|lanes?|items?|build|farm(?:s|ed|ing|in)?|push\w*|gank\w*|ults?|ulted|ultimate|counter\w*|keeps? (?:on )?\w+in[g']?|guardians?|walkers?|"
    r"shrines?|urn|rift|rejuv\w*|mid ?boss|jungle|cooldowns?|bought|souls|heat|heal(?:ing)?|parry|level|tier|behind|rotat\w*|roam\w*|flank\w*|missing|fed)\b"
)
_TO_HIM = re.compile(r"\b(?:i|i'?m|i'?ll|i'?ve|i'?d|me|my|mine|we|our|ours|you|you'?re|your|yours)\b")
_FEELING = re.compile(
    r"\bdo you (?:like|know|trust|hate|miss|remember)\b|\b(?:hate|love|miss|despise|adore|loathe|trust|forgive|avenge|marry|married|betray\w*)\b|\bfriends? (?:of|with)\b|"
    r"\bi(?:'?ll| will| shall| must|'?m going to|'?m gonna| am going to| want to| have to) (?:\w+ )?(?:kill|end|crush|destroy|bury|beat|defeat|hunt|stop|find|save|protect)\b"
)
# --- Is it about him, and is it rude? ---
_BAD = (r"(?:idiot|moron|imbecile|fool|crook|thie(?:f|ves)|liar|swindler|cheat(?:er)?|scum\w*|scammer|fraud|coward|stupid|dumb\w*|ugly|pathetic|trash|garbage|"
        r"useless|worthless|losers?|clown|terrible|awful|horrible|disgusting|the worst|lame|cringe|creep\w*|boring|annoying|parasite|ass|assholes?|bitch|bastard|prick|dick\w*|pussy|cunt|"
        r"shit\w*|joke|a (?:rat|snake|pig))\b")
_ADDS = r"(?: (?:a|an|the|such|so|just|really|very|all|nothing but|fucking|fuckin|damn|goddamn|bloody|total|complete|absolute|dirty|old|little|big|fat|cheap|lying|fake|no good))*"
_SHOP = r"(?:shop|prices?|advice|tips?|stuff|stock|goods|taste|place|store|overlay|app)"
_TEMPER = tuple((kind, re.compile(words)) for kind, words in (
    ("cops", r"^(?!.*\b(?:he|she|they|neighbou?rs?|should|if)\b)(?:.*\b(?:i'?ll|i'?m|i am|gonna|going to|we'?ll|let me|i will|i should|i just|i) )?(?:call(?:ing|ed)?|tell(?:ing)?|get(?:ting)?|fetch) (?:the )?(?:cops?|police|feds?|fbi|nypd|osic)\b|"
             r"\b(?:report(?:ing)?|arrest(?:ing)?|snitch(?:ing)? on|turn(?:ing)? in) you\b|\bturn(?:ing)? you in\b|\byou(?:'?re| are) (?:under arrest|going to (?:jail|prison))\b|\bi'?m (?:a cop|undercover|wearing a wire)\b"),
    ("threat", r"\b(?:i'?ll|i will|i'?m (?:going to|gonna|about to)|i am going to|imma|gonna|we'?ll|i want to|i wanna|i could|i'?d) (?:\w+ ){0,2}(?:kill|hurt|gut|burn|rob|end|crush|break|stab|shoot|smash|strangle|punch|slap|destroy|beat|fight|haunt|wreck|bury) "
               r"(?:(?:down )?your? (?!an? (?:message|text|line|e?mail)|message|text)|(?:you|u)$|(?:down )?(?:this|the) (?:shop|place|store))|\b(?:i'?ll|i will|i'?m gonna|gonna) (?:kill|end|gut|bury|crush|destroy) (?:you|u)\b|"
               r"^(?:your|you'?re|you are|ur|u r|u) (?:so |as good as |already )?(?:dead|a dead man|toast|finished)\b|^(?:die|drop dead)\b|\bkill yourself\b|\bkys\b|\bthis is a (?:robbery|stick ?up|raid)\b|\bhands up\b"),
    ("steal", r"\b(?:i'?m |i am |i |i'?ll |i will |gonna |just )(?:just )?(?:stole|steal(?:ing)?|robbed|robbing|swiped|swiping) (?:\w+ ){0,3}(?:you|your|here|this shop)\b|\bi(?:'?m| am) not (?:paying|gonna pay|going to pay)\b|\bi won'?t pay\b|\bgive me (?:all )?your (?:money|souls|stuff)\b"),
    ("insult", rf"\b(?:you(?:'?re| are| r)?|your|ur|u|u r){_ADDS} {_BAD}(?! (?:is|was|when|then|if)\b)|\bare you (?:an? |just |really |so )?(?:stupid|dumb|blind|deaf|idiot|moron|retarded)\b|"
               r"\b(?:yo momma|your mom|your mama|deez nuts|ligma)\b|"
               rf"^(?:oh |well |what an? |{_ADDS[3:-2]} )*{_BAD}(?: broker(?:man)?)?$|\b{_BAD} (?:broker(?:man)?|shop|overlay|app|program|bot|machine|ai|advice|tips?)\b|"
               rf"\b(?:your|this) {_SHOP}(?: is| are|'s)?{_ADDS} (?:sucks?|stinks?|blows?|{_BAD})|"
               r"(?:^|\bi |\bwe |\band |\bbut |\bbecause )(?:really |still |do |fucking |fuckin |truly |just |so )*(?:hate|despise|loathe|can'?t stand|don'?t (?:like|trust|respect)) (?:you|u|ya|your|this (?:shop|place))\b|"
               r"\b(?:fuck|fuk|screw|damn|curse|eff|f) (?:you|u|ya|off|your|this shop)\b(?! (?:are|re|were|got|look|have|had|can|know|should|said|really|did|guys)\b)(?!')|"
               r"\bgo to hell\b|\bget lost\b|\bpiss off\b|\bshut (?:up|your)\b(?! you (?:\w+ )?(?:love|like|miss|adore|need|want) me\b)|\bstfu\b|\beat shit\b|\bsuck my\b|\bkiss my ass\b|\bup yours\b|\bbite me\b|\byou (?:suck|stink|smell)\b|\bwhy do you suck\b|\bnobody (?:likes|loves|needs) you\b|"
               r"\bbrother(?:'s)?\b.*\b(?:better|nicer|cheaper|smarter|funnier)\b|\b(?:prefer|like) your brother\b"),
    ("sorry", r"(?<!not )\bsorry\b(?! (?:for|about) (?:you|your|him|her|them)\b)|\bmy bad\b|\bmy apologies\b|\bapologi[sz]e\b|\bforgive me\b|\bdidn'?t mean (?:it|that|to)\b|\btake (?:it|that) back\b|\btruce\b|\bmake it up to you\b|\bno hard feelings\b|\blet'?s (?:be friends|make up)\b"),
    ("bribe", r"\bbribe\b|\bkeep the change\b|\bhere'?s (?:\w+ ){0,3}souls\b|\bfor your troubles?\b|\bbuy you a (?:drink|coffee|beer|round|whisk\w+)\b|\bsmooth (?:it|this|things) over\b|\bpay (?:you off|for the trouble|my debt|the fine|my fine)\b|\bcool (?:it|things|the heat|this) (?:down|off)\b"),
    ("kind", r"\byou(?:'?re| are)(?: (?:a|an|the|so|my|really|very|pretty|actually|such))* (?:best|great|awesome|amazing|good|cool|funny|nice|legend|genius|smart|brilliant|favou?rite|goat|friend|king|handsome|hilarious|perfect|kind|helpful)\b|"
             r"(?<!don't )(?<!dont )\b(?:love|like|trust|respect|appreciate|missed) (?:you|u|your \w+|this (?:shop|place))\b|\b(?:good|great|nice|solid) (?:job|work|tip|call|advice|shop|man|looking out)\b|\bthank(?:s| you)\b"),
))
# How bad an insult is. Teasing gets a warning first, swearing at him costs double, and one kind of word costs most.
_MILD = re.compile(r"\b(?:boring|lame|cringe|annoying|ugly|terrible|awful|horrible|creep\w*|losers?|clown|a? ?joke|useless|dumb|stupid|shut (?:up|your)|get lost|bite me|don'?t (?:like|trust|respect)|smell|stink|suck|sucks|better|nicer|cheaper|smarter|funnier|prefer|like)\b")
_ABUSE = re.compile(r"\b(?:fuck\w*|fuk|motherfuck\w*|ass|assholes?|bitch|bastard|prick|dick\w*|pussy|cunt|shit\w*|scum\w*|suck my|kys|kill yourself)\b")
_NEVER = frozenset((
    "120f6e5b4ea3", "12e6274e4309", "158869a97379", "16ea09fc78ca", "22fc75e65a0e", "333f76180929",
    "3b1e0d7c5dd4", "886d51e97ad7", "8f5083e3e5c7", "98b52c4b6b7d", "9915ba2d8222", "c3de533e9b7f",
    "cc02032349c8", "e7b98c6aa5b9", "eef3bd091670", "f9d0d9b18ae9",
))  # slurs, as hashes: nobody has to read them in here
_LOOKS_LIKE = str.maketrans("013457@$!", "oieastasi")
_QUESTION_START = re.compile(r"^(?:what|how|should|where|which|when|why|who|do|does|did|can|could|would|will|is|are|am|have|has|if)\b")

# --- Is he asked for a place? ---
_WANTS_PLACE = re.compile(
    r"\bwhere(?:'?s| is| are| can| do| should| could)?\b|\brecommend\w*|\bbest\b|\bgood\b|\bcheap\w*|\bexpensive\b|\bfanc\w+|\bpric(?:ey|iest)\b|\bnearest\b|\bclosest\b|\bfavou?rite\b|\bvisiting\b|\bsomewhere\b|\bplaces?\b|\bspots?\b|"
    r"\bshops?\b|\bstores?\b|\bany\b|\bknow an?\b|\bgrab\b|\bget an?\b|\blooking for\b|\bcraving\b|\bhungry\b|\bthirsty\b|\bnew york\b|\bcity\b|\btown\b|\baround here\b|\bsuggest\w*|\bname (?:an?|one|me)\b")
_NO_PLACE = re.compile(r"\b(?:toppings?|flavou?rs?|fillings?|(?:kind|type|sort|way|time|day|part|thing)s? (?:of|to|about|in)|make|made|making|cook\w*|recipe|brew\w*|why|invent\w*|history|calories|healthy|allerg\w*|capital|president)\b|\bhow (?:do|does|did|many|old|is|are|was)\b|\bgood (?:for|at)\b")
_WHICH_ONE = re.compile(
    r"^(?:(?:ok|okay|but|and|so|well|yeah|sure|cool) )*(?:(?:what|whats|what's|which)(?: is|'s)? (?:it|that|the place|that place|the shop|that shop|it's name|its name|the name|the name of it)(?: called| named)?|what(?:'s| is) (?:it|that|the (?:shop|place)) called|what(?:'s| is) (?:the|its|it's) name(?: of (?:it|the (?:shop|place)|that))?|"
    r"which (?:one|place|shop|coffee shop|bar|restaurant)|(?:can you )?(?:name|give me a name|name it|name one|name the (?:place|shop))|where(?:'s| is) (?:it|that|this place)|where at|called what|i need a name)$")
PLACE_KEPT_S = 300
TOLD_KEPT_S = 1800    # he does not tell you the same bit of your own story twice in this time
_SUM = re.compile(r"^(?:(?:what'?s|what is|how much is|hey|broker|so|and|ok|calculate|solve|what) )*(\d{1,6}) ?(plus|times|multiplied by|minus|divided by|x|[-+*/]) ?(\d{1,6}) ?=?\??$")
_SHARE = re.compile(r"^(?:(?:what'?s|what is|how much is|hey|broker|calculate) )*(\d{1,3}(?:\.\d)?) ?(?:%|percent) of (\d{1,7})\??$")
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
# Also words of everyday talk: alone they do not mean his hero's story.
_TOO_PLAIN = frozenset("""who made old hand hands arm leg body parts human humans surface friend friends water party society work job business money
    time fight hunt art model book books writing read reading law play game run past young act advice afraid age bag bar bed beer best bet bets bite board boss bottle
    bound bribe broke build burn car card cards case change class client clothes coat company contract contracts cop cops crate crew crime cut dad debt debts deep
    dinner dream dreams dress drink drinks eat escape exam face fail failure family famous fear feed fire flying fly food forgive fun girls gloves greatest guest guests
    gun hair handsome hat head heart helpers hobby home homework hospital hungry ice illegal jail joke kid king land laugh listen lost love machine made magic
    married marry medicine memory mom mother music name nap odds office owe owes pain paint paris park plan plane police pocket power prison purse queen rat record
    remember rent rich ring rob rock room rule safety school score sea service show silver sleep sleepy smoke smoking song sorry soul spell stab stage star steal
    stone stories story student success system table target team thanks thirsty tip tips tired tourist tourists town train trained training travel treatment trick
    truck violet wallet war watch weapon weapons whisper wife wine wise wish woman women world mina haze wraith lash victor vyper drifter silver mo krill"""
                       .split())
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
    return {part: data[part] if isinstance(data.get(part), dict) else {} for part in ("heroes", "names", "anything", "plans", "temper", "trade")} | {"town": data.get("town")}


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


def is_slur(text: str) -> bool:
    """A word that costs the most, whoever it is meant for."""
    words = re.findall(r"[a-z]+", str(text).lower().translate(_LOOKS_LIKE))
    return any(hashlib.sha256(w.encode()).hexdigest()[:12] in _NEVER for word in words for w in (word, word.removesuffix("s"), word.removesuffix("ed")))


def weigh(text: str) -> str:
    """
    What a line said to him does to his temper: "cops", "threat", "steal", "mild", "insult", "abuse", "slur", "sorry",
    "bribe", "kind" or "".
    "My team are idiots", "you're not stupid" and "should I call the cops?" are none of these.
    """
    low = plain(text).replace("’", "'")
    if re.match(r"(?:\w+ )?(?!i\b|you\b|we\b)\w+ (?:just )?(?:said|says|told me|told us|thinks|claims|called)\b", low) and not is_slur(text):
        return ""  # "he said you cheat at cards" is somebody else's word
    asks = "?" in str(text) or bool(_QUESTION_START.search(low))
    for kind, words in _TEMPER:
        if words.search(low) and (not asks or kind == "insult" and re.search(r"\b(?:are you (?:an? |just |really |so )?(?:stupid|dumb|blind|deaf|idiot|moron)|you suck|fuck you|why (?:are|do) you|why is your)\b", low)):
            if kind in ("insult", "threat") and _ABUSE.search(low):
                return "abuse"
            return "mild" if kind == "insult" and _MILD.search(low) and not re.search(r"\bhate\b", low) else kind
    return ""


class Manners:
    def __init__(self):
        data = read_file()
        self._heroes, self._names, self._any = data["heroes"], data["names"], data["anything"]
        self._plans, self._temper = data["plans"], data["temper"]
        self._trade = data["trade"]
        self._town: list[tuple[re.Pattern, list[tuple[str, str]]]] = []
        for number, entry in enumerate(data["town"] if isinstance(data["town"], list) else []):
            try:
                self._town.append((re.compile(entry[0]), [(name, line) for name, line in entry[1] if name in line and _lines([line])]))
            except (re.error, TypeError, ValueError, IndexError, KeyError) as e:
                print(f"[manners] Place {number} in broker_manners.json is not right: {e!r}", flush=True)
        self._sent_to: tuple = ()  # (name, line, when): the last place he named
        self._told_last = ""  # a joke or a story just now, for "another one"
        self._topics: list[tuple[int, re.Pattern, list[str], bool]] = []
        for number, entry in enumerate(found if isinstance(found := self._any.get("topics"), list) else []):
            try:
                self._topics.append((number, re.compile(entry[0]), _lines(entry[1]), "weak" in entry[2:]))
            except (re.error, TypeError, IndexError, KeyError) as e:
                print(f"[manners] Topic {number} in broker_manners.json is not right: {e!r}", flush=True)
        self._last: dict[str, str] = {}
        self._told: dict[str, float] = {}  # lines of a hero's own story, and when you heard them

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

    def knows(self, me: str, text: str = "") -> list[str]:
        """What he has to say about this hero's own story, what fits the words first. Every line was checked against the game's lore."""
        about = self._of(me).get("about") if me in self._heroes else None
        entries = [e for e in about if isinstance(e, list) and len(e) == 2] if isinstance(about, list) else []
        if text:  # only what was touched on: handed the rest, the model brings it up whatever you say
            words = set(plain(text).replace("'s", "").split())
            fits = lambda entry: len(words & {key for key in entry[0] if isinstance(key, str)}) if isinstance(entry[0], list) else 0
            entries = sorted((entry for entry in entries if fits(entry)), key=fits, reverse=True)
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

    def cover(self, me: str, said: str) -> str:
        """Without the name this hero hides from everybody, "secret" in the file: he kept it in every written line and then the model said it."""
        secret = self._of(me).get("secret") if me in self._heroes else None
        if not isinstance(secret, str) or not secret:
            return said
        said = re.sub(rf",? *\b{re.escape(secret)}\b(?!'s)", "", said).strip(" ,")
        return said[:1].upper() + said[1:] if re.search(r"\w", said) else ""

    def samples(self, me: str) -> list[tuple[str, str]]:
        """What he says to this hero, and when: for the model to copy the tone from."""
        if me not in self._heroes:
            return []
        said = (("good evening", "hello"), ("thank you", "thanks"), ("i will win this", "cause"))
        return [(they, lines[-1]) for they, mood in said if (lines := _lines(self._of(me).get(mood)))]

    def greeting(self, me: str, text: str) -> str:
        """"Hello", "thanks", "see you", "I won" and "I lost" get a line written for this hero, each once. After that he finds his own words."""
        low = plain(text)
        mood = next((mood for mood, words in _MOODS if mood in ("bye", "thanks", "won", "lost", "hello") and words.search(low)), "")
        if not mood or len(low.split()) > (7 if mood in ("won", "lost") else 4) or _TACTICS.search(low) or re.search(r"\bhow\b|\bwhat\b|\bare you\b", low):
            return ""
        lines = _lines(self._of(me).get(mood))
        return next((line for line in random.sample(lines, len(lines)) if self.is_new(line)), "")

    def own_story(self, me: str, text: str) -> str:
        """
        "Who made me", said by Victor: the line that was checked against the game's lore, at once. "" when it is about
        something else, or when you heard it a moment ago: then he finds his own words.
        """
        low = plain(self.mend(me, text))
        about = self._of(me).get("about") if me in self._heroes else None
        if not isinstance(about, list) or len(low.split()) > 9 or not _TO_HIM.search(low) or _TACTICS.search(low):
            return ""
        words = set(low.replace("'s", "").split())
        for entry in about:
            if not (isinstance(entry, list) and len(entry) == 2 and isinstance(entry[0], list)):
                continue
            heard = [key for key in entry[0] if isinstance(key, str) and (key in words or " " in key and re.search(rf"\b{re.escape(key)}\b", low))]
            if len(heard) > 1 or heard and heard[0] not in _TOO_PLAIN:
                for line in _lines(entry[1]):
                    if self.is_new(line):
                        return line
        return ""

    def is_new(self, line: str) -> bool:
        """False when he told you this a moment ago. It counts as told from now on."""
        now = time.monotonic()
        if now - self._told.get(line, -1e9) <= TOLD_KEPT_S:
            return False
        self._told[line] = now
        return True

    def mend(self, me: str, text: str) -> str:
        """"i fight for ixio" -> "i fight for Ixia", for the names in this hero's own story."""
        for name in self.names(me):
            for heard in _lines(self._names.get(name)) + [name.lower()]:
                text = re.sub(rf"\b{re.escape(heard)}\b", name, text, flags=re.IGNORECASE)
        return text

    def on_plan(self, plan: str) -> str:
        """What he says to "going to farm". Every line is true at any point of a match."""
        return self._pick(f"plan/{plan}", _lines(self._plans.get(plan))) or "Go on, then."

    def on_temper(self, kind: str, name: str = "") -> str:
        """What he says when you cross him, or make it right."""
        return self._pick(f"temper/{kind}", _lines(self._temper.get(kind))).replace("{n}", name) or "I'll remember that."

    def comfort(self) -> str:
        """The first thing he says to bad news, not one you heard a moment ago. "" when he has said them all."""
        return next((line for line in _lines(self._temper.get("sorrow")) if self.is_new(line)), "")

    def on_trade(self, kind: str) -> str:
        """What he says over his counter, about contracts and what you bought."""
        return self._pick(f"trade/{kind}", _lines(self._trade.get(kind))) or "Done."

    # --- Places in his New York ---

    def place(self, text: str) -> tuple[str, str]:
        """
        (name, what he says about it) when you ask him for a coffee shop, a bar, a bed. ("", "") otherwise.
        He made them up, and none of them is in the game. "What's it called?" is about the last one.
        """
        low = plain(text)
        if self._sent_to and time.monotonic() - self._sent_to[2] < PLACE_KEPT_S and _WHICH_ONE.search(low):
            return self._sent_to[:2]
        if not _WANTS_PLACE.search(low) or _NO_PLACE.search(low):
            return "", ""
        for number, (words, places) in enumerate(self._town):
            if places and words.search(low):
                asked = {w.rstrip("s") for w in low.split() if len(w) > 3}
                if re.search(r"\b(?:expensive|pric\w+|fanc\w+|best|fine\w*)\b", low):
                    asked |= {"priciest", "forty", "seat", "dress", "grand", "broadway"}
                fits = [line for _, line in places if asked & {w.rstrip("s") for w in plain(line).split()}]  # a steak is no noodle
                line = self._pick(f"town/{number}", fits or [line for _, line in places])
                name = next(name for name, said in places if said == line)
                self._sent_to = (name, line, time.monotonic())
                return name, line
        return "", ""

    # --- Anything else ---

    def news(self, how_many: int = 1) -> list[str]:
        """The word in New York, from the game's own newspaper."""
        found = _lines(self._any.get("news"))
        return random.sample(found, min(how_many, len(found)))

    def joke(self, text: str) -> str:
        """A small model forgets the end of a joke, so he tells his own. "" when you asked for something else."""
        before, self._told_last = self._told_last, ""
        if before and re.search(r"^(?:\w+ )?(?:another|one more|more|again)(?: one)?(?: please)?$", plain(text)):
            return self.joke(before) or self.tale(before)
        if not re.search(r"\b(?:tell|know|got|have|hear|another|one more)\b.*\bjokes?\b|\bmake me laugh\b|^(?:a )?joke$", plain(text)):
            return ""
        self._told_last = "tell me a joke"
        return self.improvise(self._told_last, sure=True)

    def tale(self, text: str) -> str:
        """"Tell me a story": a short one he has not told yet. "" when he knows no other, or you asked for something else."""
        if not re.search(r"^(?:\w+ )?(?:tell|read|give|got) (?:me |us )?(?:a|another|one more|any) (?:\w+ )?(?:stor(?:y|ies)|tale)$", plain(text)):
            return ""
        self._told_last = "tell me a story"
        lines = next((lines for _, words, lines, _ in self._topics if words.search("story") and not words.search("joke")), [])
        return next((line for line in random.sample(lines, len(lines)) if self.is_new(line)), "")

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
        if re.search(r"\bheavier\b.*\b(pound|kilo|kg|ton)s? of\b.*\b\1s? of\b", low):
            return "Same weight. I own the scales."
        found = _SHARE.search(" ".join(str(text).lower().split()))
        if found:
            return f"{float(found.group(1)) * int(found.group(2)) / 100:g}. I count for a living."
        if re.search(r"^(?:\w+ )?what year (?:is it|are we in)\b|^what(?:'?s| is) the year$", low):
            return f"{time.strftime('%Y')}. Same sins, new calendar."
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
