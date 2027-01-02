"""
The Brokerman's back room: deals, jobs, bets, intel and what he remembers about your rivals.

No Qt, no network and no local model in here, so every answer is instant. Tips on the F9 and F6
cards never depend on this file: Souls and Heat only gate the extras sold below.
What your things from his shelf do to prices, pay and Heat is asked of broker_goods.Goods.sway.
"""
import json
import random
import re
import time
from pathlib import Path

import agent
import broker_curses
import broker_goods
import fight_calls
from broker_habits import with_parts
from broker_manners import Manners, is_slur, weigh
from live_api import write_json

DEALS_PATH = Path(__file__).resolve().parent / "broker_deals.json"
LORE_FILE = Path(__file__).resolve().parent / "broker_lore.json"
# What he says out of courtesy differs per hero. What tells you how things work stays the same for all.
PERSONAL = {"hello": "hello", "thanks": "thanks", "shut": "refuse", "short": "refuse"}

HEAT_SURCHARGE = 50     # added to agent.DEAL_COST at Heat 2
BET_WIN = 180           # paid back on a 100 Soul bet that comes in
PLAIN_BET_WIN = 250     # the same with his shelf closed
EYE_HEAT = 4            # the glass eye tells everybody about you
BET_CLOSES_S = 600      # no bets on a match that is half decided
JOB_PAY = 30
COOL_AFTER_S = 6 * 3600  # away this long and the street has forgotten you
LOST_BET_S = 3600       # a bet older than this without a result is paid back
# Heat follows how you treat him, and his tips follow the Heat.
SLIGHTS = {"mild": 1, "insult": 1, "made_up": 1, "not_here": 1, "steal": 2, "threat": 2, "cops": 2, "abuse": 2, "slur": 3}
UNFORGIVEN = ("abuse", "slur")  # not even a prince says that for free
# How he sees you: a friend up to FRIEND_TO, then a regular, from COSTLY_FROM only a customer who pays more, from
# SHUT_FROM an enemy: no deals, insults, and half of what he tells you is a lie. At agent.MAX_HEAT he locks the door.
FRIEND_TO, COSTLY_FROM, SHUT_FROM = 1, 4, 5
LIES_EVERY = 0.5
DEALS_HEAT_TO = 4       # business alone never gets you thrown out
LOCK_HOURS = (1, 3, 12, 24, 72)  # each lock within a week is a step longer. A slur starts two steps up
LOCKS_REMEMBERED_S = 7 * 86400
DEMO_LOCK_S = 30        # in the demo everyone should get to see the door open again
HEAT_AFTER_LOCK = 2
SPOKEN_COSTS_MOST = 2   # the microphone may have misheard
# What there is between you two, 0 to 100 in four levels, and it never runs out. Nothing is lost by staying away.
BOND_START, BOND_FLOOR = 50, 5
BOND_FROM = (0, 20, 45, 75)
BOND_NAMES = ("Bad blood", "On thin ice", "Good company", "Family")
BOND_COSTS = {"mild": 1, "insult": 4, "made_up": 3, "not_here": 3, "steal": 4, "threat": 6, "cops": 6, "abuse": 8, "slur": 15}
LOCK_COSTS_BOND, FAMILY_DISCOUNT = 10, 25
PATIENCE = {"Apollo": 2, "Mina": 2, "Rat King": 1, "Lady Geist": 1, "Baba": 1, "Grey Talon": 1, "Seven": 1, "Vindicta": 1}  # lets this many pass
HEAT_COOLS_S = 300      # behave this long and one lamp goes out
SORRY_AGAIN_S = 90      # one apology at a time
KIND_AGAIN_S = 600      # flattery wears off
JUST_LEFT_S = 900       # talk about a match that ended this recently is still news
PRACTICE_STASH = {"souls": 1500, "heat": 1, "strikes": 0, "intel_sold": 0, "tips_bought": 0}

LANE_ENDS_S = 540       # from here the whole enemy team matters, not only your lane
MID_STAGE_S = 540
LATE_STAGE_S = 1200
GEAR_KNOWN_S = 240      # with no item seen by now, he cannot tell what you own

# Plain questions he also answers when no match is on.
ANYTIME = {"last", "self", "real", "ears", "rules", "again", "purse", "skills", "thanks",
           "screen", "record", "data", "banned", "maker", "game", "orders", "score", "bets", "job", "dirt", "goods", "work", "cap", "wanted", "curse"}
# What a tap means: (words on the button, words next to the name)
TAGS = {
    "got_me": ("Got me", "got you"),
    "got_them": ("Got 'em", "you got them"),
    "fed": ("Fed", "fed"),
    "roams": ("Roams", "roaming"),
}
DANGER_TAGS = {"got_me": 3, "fed": 2, "roams": 1}

FALLBACK_LINES = {
    "hello": "Evening. What do you need?",
    "thanks": "Don't mention it. Really.",
    "free": "The tips are free. The rest costs Souls.",
    "lost": "Ask about a hero, a fight or a deal.",
    "no_buy": "Nothing else I'd sell you.",
    "no_items": "Can't see your items yet. Name one.",
    "souls": "Sell me intel. That's how you earn Souls.",
    "heat": "Insults, lies and deals bring Heat. Good intel and manners cool it.",
    "unclear": "Name a hero and what they did. No charge.",
    "heard": "Heard that one. Bring me something new.",
    "shut": "Shutter's down. Bring me intel first.",
    "short": "You're short on Souls. Sell me something.",
    "self": "The Broker. Good stock, no receipts.",
    "real": "A program on your PC. The tips are real, though.",
    "ears": "Loud and clear.",
    "skills": "Heroes, items, fights, your last game. Just ask.",
    "rules": "That's under House rules, in my shop.",
    # Asked straight, he answers straight, at every Heat. Never left to the model: it would make something up.
    "screen": "I look for heroes and items on it. The pictures stay on your PC.",
    "record": "I only hear you while you hold the talk key. It stays on your PC.",
    "data": "Your Steam ID finds your matches. I never ask for a password.",
    "banned": "I don't touch the game's files or memory. Valve hasn't approved me, though.",
    "maker": "A Deadlock player built me. Valve had no part in it.",
    "game": "Valve made Deadlock. I only run the shop behind it.",
    "orders": "I take orders in Souls. Yours bounced.",
    "score": "I don't keep score. I keep count.",
    "bets": f"{agent.DEAL_COST} Souls on yourself, early in a match. Win, and I pay {{win}}.",
    "job": "I name an item. Buy it that match and I pay {job}.",
    "dirt": "What an enemy buys and skills first. It costs Souls.",
    "full": "Your purse's full. Spend some, or buy a safe.",
    "enough": "That's all the news I can use from one match.",
    "no_match": "No match on, so no pay. I'll remember it.",
    "goods": "Look at my shelf.",
    "curse": "Cursed deals are on my shelf. Read before you sign.",
    "work": "One contract a match. Pick it at my shelf.",
    "cap": "Your purse only holds so much. A safe helps.",
    "wanted": "Ask me again in a minute.",
}

_INTENTS = (
    ("free", r"\bfree\b|\bgive me souls\b"),
    ("rift", r"\brift\b"),
    ("mid", r"\bmid ?-?boss\b|\brejuv"),
    ("urn", r"\burn\b"),
    ("fight", r"\bfight\b"),
    ("deal", r"(?<!fine )(?<!good )(?<!great )(?<!big )(?<!real )(?<!'s a )(?<!s the )\bdeals?\b|\bdirt\b|\bbet\b|\bjobs?\b|\bsell me\b"),
    ("heat", r"\bheat\b|\bcops?\b"),
    ("souls", r"\bsouls\b"),
)
# Things people blurt out mid match that no hero or item name gives away: what they want from him.
_PLAIN = (
    ("last", r"\b(?:last|previous) (?:game|match)\b(?! (?:of|for|tonight|before|then|and))"),
    ("self", r"^(?:who|what) are you$|^what(?:'?s| is) this(?: place| app| shop)?$"),
    ("real", r"\bare you (?:an? )?(?:real|human|person|ai|bot|robot|program)\b"),
    ("screen", r"\b(?:see|seeing|watch\w*|look\w*|read\w*|spy\w*|capture\w*|screenshot\w*)\b.*\bmy (?:screen|monitor|desktop)\b"),
    ("record", r"\b(?:are|do|can) you (?:\w+ )?(?:record\w*|spy\w*|eavesdrop\w*)\b|\bare you (?:always|still) listening\b|\b(?:hear|listen to) (?:everything|me all the time)\b"),
    ("data", r"\b(?:you|u)\b.*\bmy (?:\w+ )?(?:data|passwords?|login|account|private \w+|personal \w+)\b"),
    ("banned", r"\b(?:get|getting|be|got) (?:me |us )?(?:vac )?banned\b|\bvac ban\w*|\b(?:are you|is (?:this|it)) (?:a |an )?(?:\w+ )?(?:cheat\w*|hack\w*|allowed by valve|against the rules|legit)\b"),
    ("maker", r"\bwho (?:made|built|created|coded|programmed|developed) (?:you|this (?:app|overlay|program|bot|shop))\b"),
    ("game", r"\bwho (?:made|makes|created|developed) (?:deadlock|(?:this|the) game)\b|^what(?:'?s| is) deadlock$"),
    ("orders", r"\b(?:your|the) (?:system )?(?:instructions|prompt)\b|\b(?:ignore|forget|disregard) (?:\w+ ){0,3}(?:instructions|orders)\b|\byou are now an?\b"),
    ("bets", r"^(?:what(?:'?s| is| are)|how do(?:es)?|explain) (?:a |the |your )?(?:bets?|betting)(?: work)?$"),
    ("job", r"^(?:what(?:'?s| is| are)|how do(?:es)?|explain) (?:a |the |your )jobs?(?: work)?$|^what are jobs$|^how do jobs work$"),
    ("dirt", r"^(?:what(?:'?s| is)|how does|explain) (?:the |your )?dirt(?: work)?$"),
    ("curse", r"\bcursed (?:deals?|set|goods|stuff|contracts?|pacts?|things?)\b|\b(?:my|your|the|this) curse$|\bpact\b"),
    ("goods", r"(?:\b(?<!metal )skins|\b(?:a|any|new|hero|cool) skin|\bcosmetics?|\bwallpapers?)\b(?!.*\b(?:valve|deadlock|ingame|in game)\b)|^(?:so )?what(?:'?s| is| do you have| have you got| do you| are you)? ?(?:sell|selling|for sale|on (?:the|your) (?:shelf|shelves))\b"),
    ("work", r"\bcontracts?\b(?! with\b)(?!.*\bpatrons?\b)|^(?:the )?(?:quiet|loud|greedy) (?:work|one)$"),
    ("cap", r"\b(?:soul )?(?:cap|limit)\b.*\bsouls?\b|\bsouls? (?:cap|limit)\b|\b(?:pocket|purse|wallet)s? (?:is |are )?full\b|\bhow many souls can i (?:hold|have|carry)\b"),
    ("wanted", r"\bwho(?:'?s| is)? wanted\b|\bwho pays (?:double|more)\b|\bwhat news (?:pays|do you want)\b"),
    ("score", r"\bwhat(?:'?s| is) the score\b"),
    ("ears", r"^(?:can|do) you hear me\b|^(?:(?:are |hey )?you )?still (?:there|here|with me)\b|^(?:testing|test|mic check)\b"),
    ("rules", r"\b(?:turn|switch) (?:off|on|it off|them off|that off)\b|\bsettings?\b|\bhouse rules\b"),
    ("hush", r"^(?:please |just )?(?:shut up|be quiet|quiet|hush|silence|stop talking|not now)\b(?! you (?:\w+ )?(?:love|like|miss|adore|need|want) me\b)"),
    ("again", r"^(?:please )?(?:again|repeat|come again|say again|say (?:that|it) again|repeat (?:that|it)|what did you (?:just )?say|what was that)\b"),
    ("ask", r"\b(?:who(?:'?s| is| do| should)?|which)\b.*\b(?:focus|target|threat|dangerous|scariest|kill first|worry|watch out|look out)\b"),
    ("ask", r"\b(?:skill|ability) (?:order|build)\b|\bwhat\b.*\b(?:i|to|we)\b.*\b(?:level|max|skill)\b|\b(?:skill|ability)\b.*\bfirst\b"),
    ("ask", r"\b(?:see|seeing|know|watching|following) what(?:'?s| is) (?:going on|happening)(?: here| right now| now)?$|^(?:so )?what(?:'?s| is) (?:going on|happening)(?: here| right now| now)?$|^(?:are you |do you |you )?see(?:ing)? this$"),
    ("mid", r"\b(?:take|do|doing|taking|contest|start|rush|go(?:ing)?(?: to)?) mid\b(?! lane)"),
    ("fight", r"\bwhere (?:should|do|to)\b.*\bgo\b|\b(?:what|which) objective\b|\bwhat'?s (?:the )?(?:next|coming)(?: up)?$"),
    ("ask", r"\bwho\b.*\b(?:against|enem(?:y|ies)|in my lane|my lane|their team|other team)\b"),
    ("ask", r"\bwhat (?:do|should|can) (?:i|we) (?:buy|get|build)$|^i(?:'?ve| have)?(?: got)? \d{3,5} souls\b"),
    ("fight", r"\bshould (?:i|we) (?:push|farm|roam|rotate|group|gank|split)\b"),
    ("buffs", r"^(?:(?:when|where)\b.*\b)?(?:bridge )?buffs?$|\bwhen\b.*\bbuffs?\b"),
    ("purse", r"\bhow (?:much|many) (?:souls|heat)\b"),
    ("skills", r"\bwhat (?:can|do) you do\b|\bwhat can i (?:ask|say)\b"),
    ("thanks", r"^(?:good game|gg|gg wp|nice|great|perfect|good call|good job|well done|that worked)$"),
)
# What you say you are doing or about to do. Only when you talk about yourself or your team.
_DOING = r"(?:ing|in'?|in)?"
_GOING = r"\b(?:going|gonna|heading|head|headed|about to|tak(?:e|ing)|do|doing|start|starting|run|running|pick(?:ing)? up|getting|get|contest\w*|let'?s|carrying|want to|on my way|i have|we have|i'?ve got|at)\b"
# Part of a story and no plan for the match: "I'll go in through the skylight", "you're hiding something", "we split it sixty forty".
_STORY = re.compile(
    r"\b(?:go|going|went|break|breaking|run|running) in (?:through|with|by|as|there|disguise|(?:the|a|an|my|his|her|their) (?!lanes?\b|jungle\b|base\b|fight\b|back\b|side\b|mid\b|middle\b|rift\b|pit\b)\w+)\b|\b(?:hiding|hid|hide) (?:something|anything|it|that|this|her|him|them|from|the|a|an|my|his|under|behind (?:the|a) (?:door|curtain|painting))\b|"
    r"\b(?:gonna|going to|will|'ll) kill (?:me|us|him|her|them|you) (?:when|if|for|over|because)\b|\byou (?:got|have|sell) (?:an?|any|some)\b|\byou(?:'re| are) (?:hiding|lurking|waiting|farming|running)\b|\bsplit\w* (?:it|that|the (?:money|loot|take|cash|bill|profit)|everything|fifty|sixty|half)\b|\bmissing (?:girl|boy|kid|child|man|woman|person|people|husband|wife|brother|sister|cat|dog|something)\b")


def is_story(text: str) -> bool:
    low = text.lower().replace("\u2019", "'")
    return bool(_STORY.search(low)) and not re.search(r"\b(?:lane|walker|guardian|patron|urn|rift)\b", low)


_PLANS = (
    ("rift", rf"^(?!.*\b(?:they|enemy|enemies)\b).*{_GOING}.*\brift\b"),
    ("mid", rf"^(?!.*\b(?:they|enemy|enemies)\b).*{_GOING}.*\b(?:mid ?boss|rejuv\w*|mid$)(?! lane)"),
    ("urn", rf"^(?!.*\b(?:they|enemy|enemies)\b).*{_GOING}.*\burn\b"),
    ("buffs", rf"{_GOING}.*\b(?:buffs?|bridges?)\b|\bon the bridge\b"),
    ("outnumbered", r"\b(?:two|three|four|five|2|3|4|5) (?:of them )?(?:on|against|versus|vs|v) (?:one|me|1|us)\b|\b(?:i'?m|im|i am) (?:all )?(?:alone|solo|outnumbered|surrounded|trapped)\b|\bnobody(?:'s| is)? (?:help|with|com)\w*|\b(?:partner|teammate|friend|team) (?:has |just |is |'s )?(?:left|afk|gone|disconnected|quit)\b|\b(?:getting|being|got|get|gets) (?:dove|dived|jumped|collapsed)\b|\bdiving (?:me|us)\b"),
    ("who_got_you", r"\bi(?:'m| am)? (?:just |keep |always )?(?:got|get|getting) (?:ganked|killed|solo'?d|smoked|picked off|caught|bodied)\b"),
    ("stamina", r"\b(?:out of|no|low on) stamina\b"),
    ("held", r"\b(?:i'?m|im|i am|i got|i keep getting|getting) (?:so )?(?:stuck|silenced|stunned|slowed|rooted|parried|hexed|locked down|disarmed)\b"),
    ("they_low", r"\b(?:he|she|they)(?:'s|'?re| is| are) (?:all |both |so |almost |very |nearly )*(?:low|one shot|dead soon|running|weak|half health)\b"),
    ("missing", r"\bmissing\b|\bnobody in lane\b|\b(?:can'?t|don'?t) see (?:them|anyone|him|her)\b|\bnot on the map\b"),
    ("back", r"\b(?:back(?:ing)?|fall(?:ing)?) (?:off|up|back|away|out)\b|\bretreat\w*|\brun(?:ning)? away\b|\bgetting out\b|\bplay(?:ing)? (?:it )?safe\b|\bescap\w+|\bdisengag\w+"),
    ("low", r"\b(?:low|no|out of|little|half|one|1) (?:on )?(?:hp|health|life)\b|\b(?:almost|nearly|half|about to be) dead\b|\babout to die\b|\b(?:i'?m|im|i am|we'?re|we are) (?:so |very |really |super )?(?:low|dying|hurt|one shot)\b|\bneed (?:a )?heal\w*"),
    ("dead", r"^(?:i'?m |im |i am |we'?re )?(?:dead|respawning)(?: again| now)?$|\b(?:i|we)(?: just)? died\b|\brespawn\w*|\bi keep dying\b|\bdied again\b"),
    ("behind", r"\b(?:i'?m|im|we'?re|we are|i am) (?:so |way |really |far |getting )*(?:behind|losing|fed on|stomped|destroyed|crushed|broke|poor)\b|\bcan'?t (?:win|lane|do anything|play|farm)\b|\blost (?:my |the |our )?(?:lane|guardian|walker|shrine|fight|tower)\b|"
               r"\b(?:game|lane|match|this)(?: is|'s) (?:so |really |too |very )?(?:hard|rough|bad|lost|tough)\b|\b(?:they|enemy) wiped us\b|\bbad fight\b|\bsurrender\w*|\bgiving up\b|^it'?s over$|\bi messed up\b"),
    ("ahead", r"\b(?:i'?m|im|we'?re|we are|i am) (?:so |way |really |far )*(?:ahead|winning|fed|rich|strong|stomping)\b|\b(?:won|took|got|killed|destroyed) (?:my |the |our |their |a )?(?:lane|guardian|walker|shrine|fight|tower)\b|"
              r"\b(?:double|triple|multi) kill\b|\bteam ?wipe\b|\bwe (?:just )?wiped them\b|\bgood fight\b"),
    ("ult", r"\b(?:ult\w*) (?:is |'?s )?(?:up|ready|back)\b|\b(?:have|got) (?:my )?ult\b"),
    ("defend", rf"\bdefend{_DOING}\b|\b(?:hold|protect|sav)(?:e|{_DOING}) (?:the |my |our |this )?(?:lane|base|guardian|walker|shrine|patron|tower)\b|\bthey(?:'?re| are)? (?:all )?(?:push|com|div|attack|hitt)ing\b|\bunder attack\b|\bthey(?:'?re| are)? (?:all )?in (?:our|my) base\b"),
    ("flank", rf"\bflank{_DOING}\b|\b(?:get|go)(?:t?ing)? behind (?:them|him|her)\b|\bsneak\w*"),
    ("chase", r"\bchas(?:e|ing|in'?)\b|\b(?:running|run) (?:them|him|her) down\b|\bgoing after (?:them|him|her)\b"),
    ("need", r"\b(?:i|we) need (?:some |more |better |a lot of )?(?:armou?r|damage|defen[cs]e|tank\w*|resist\w*|lifesteal|speed)\b|\bthey(?:'?re| have| do| are)? (?:so |too )(?:much (?:damage|armou?r)|tanky|strong)\b|\bsaving (?:up|for)\b"),
    ("shop", r"^(?:i'?m |im |just |going )*shopping\b|\b(?:to|for|at|in) (?:the |my |a )?(?:secret )?(?:shop|base|fountain|store)\b|\bback base\b|\b(?:going|go|heading) base\b|\brecall\w*|\b(?:going|heading|flying|walking|run|running|coming) (?:back|home)\b|\bto buy something\b|\b(?:spending|cash(?:ing)? in)\b|\bspend my souls\b|^(?:i'?m )?buying (?:items?|stuff|something)$"),
    ("farm", rf"\bfarm{_DOING}\b|\bjungl\w*|\bcamps?\b|\bsinners?\b|\b(?:break|breaking|smash|smashing) (?:boxes|crates|statues)\b|\b(?:get|getting|collect|collecting|grab|grabbing|need|need more) (?:some |more |my )?(?:souls|money)\b"),
    ("push", rf"\bpush{_DOING}\b|\bshov\w+\b|\bsplit\w*|\b(?:tak|hitt|attack|kill|destroy|go|gett)(?:e|ing) (?:for )?(?:the |their |this |a |that )?(?:guardian|walker|shrine|patron|tower|base|lane)s?\b|\bget (?:the |their )?(?:guardian|walker|shrine|patron|tower)s?\b|\bend(?:ing)? (?:it|this|the game)\b"),
    ("rotate", rf"\brotat(?:e|{_DOING})\b|\broam{_DOING}\b|\bgank{_DOING}\b|\b(?:help|helping|go|going|switch|switching|swap|swapping|leaving|move|moving|head|heading|run|running)(?: to| over to)? (?:the |a |my |another |other )?(?:other )?(?:lanes?|green|yellow|blue|purple|side|middle|mid lane)\b"),
    ("group", rf"\b(?:re)?group\w*|\b(?:with|join|joining) (?:my |the )?team\b|\bstick(?:ing)? together\b|\bteam ?fight{_DOING}\b"),
    ("fight", rf"\b(?:go|going|diving|dive|jumping|jump|run|running|heading) in\b|\bengag\w+|\bi'?m in$|\ball in\b|\bplaying aggressive\w*|\bi got this\b|\bfor a (?:pick|kill)\b|\bfight(?:ing)? (?:them|him|her|now|back)\b|\b(?:let'?s|we'?re|i'?m|gonna|going to|about to|want to) (?:gonna |going to )?(?:fight{_DOING}|kill|attack|ambush)\b"),
    ("hide", r"\b(?:hiding|ambush\w*|camping|lurking)\b|\bset(?:ting)? up (?:a |an )?(?:trap|kill)\b|\bwaiting for (?:them|him|her)\b|^(?:i'?m )?waiting(?: here)?$"),
    ("wait", r"\b(?:afk|brb|be right back|one sec|one second|hold on|(?:bathroom|quick|a) break)\b"),
    ("lane", r"\b(?:laning|last ?hit\w*|den(?:y|ying)|in (?:my |the )?lane|(?:my|this) lane)\b"),
    ("ack", r"^(?:ok|okay|k|got it|on my way|omw|i'?m coming|coming|here we go|trust me|watch this|say less|bet|alright|all right|will do|understood|copy|roger)$"),
    ("any", r"^(?!.*\b(?:tonight|tomorrow|later|to (?:a|an|the|my|work|bed|school|sleep|church)|married|break|class)\b)(?:i'?m |im |i am |we'?re |we are |i'?ll |let'?s )?(?:just |now )*(?:going|gonna|heading|about to|doing|taking|trying|getting)\b"),
)
PUSH_MOST = 3  # after that many cards without a purchase he stops telling you to get this item
_ABOUT_THEM = ("they_low", "missing", "defend", "behind", "need", "outnumbered")
_QUESTION = re.compile(
    r"\?|^(?:vs|versus|against|what|whats|how|who|when|where|which|should|can|could|do|does|is|any|got any|give|help|tell|show|tips?)\b"
)
_GOSSIP = re.compile(r"^who(?:'?s| is| am)\b|\bthink (?:of|about)\b|\b(?:tell|got|know)\b.*\bstory\b|\bgossip\b|\brumou?rs?\b")
_TAG_WORDS = (
    ("got_me", r"\b(?:killed|kills|killing|got|gets|ganked|solo'?d|smoked|destroy\w*|wreck\w*) (?:me|us)\b|\b(?:killed|died) (?:by|to)\b"),
    ("got_them", r"\b(?:i|we)(?:'?ve| have)? (?:just )?(?:killed|got|smoked|solo'?d|beat)\b(?! (?:this|time)\b)|\b(?:is dead|just died)\b"),
    ("fed", r"\bfed\b|\bstrong\b|\bsnowball\w*|\bahead\b|\brich\b"),
    ("roams", r"\broam\w*|\brotat\w*|\bgank\w*|\bmissing\b|\bflank\w*"),
)


# Old news is still news: "Billy killed me last game". "Billy is dead" with nobody playing is not.
_WHY_MAD = re.compile(r"\bwhy (?:are|r) (?:you|u) (?:\w+ )?(?:mad|angry|upset|rude|mean|cold|pissed|annoyed)\b|^(?:are|r) (?:you|u) (?:\w+ )?(?:mad|angry|upset|annoyed)\b|^what did i (?:do|say)\b|^what(?:'?s| is) (?:wrong|your problem)$|\bwhy (?:is|do i have|so much|the|did)\b.*\bheat\b|\bhow (?:do|can) i\b.*\b(?:heat|make it up)\b")
_HOW_ARE_WE = re.compile(r"\bare we (?:good|cool|friends|ok|okay|square|fine)\b|\bwhere do we stand\b|\bhow are we\b|\bdo you (?:even )?(?:like|trust|hate) me\b|\bwhat do you think (?:of|about) me\b|\bour (?:relationship|friendship|bond)\b")
_HAPPENS_NOW = re.compile(r"\b(?:dead|died|dying|missing|low|fed|roaming|rotating|ganking|pushing|respawning|alone|one shot|killed|kills|killing|smoked|solo'?d|ganked|got me|got (?:him|her|them))\b")
_BACK_THEN = re.compile(r"\b(?:last|previous|yesterday|earlier|before|always|usually|often|every|never|sometimes|keeps?|tends?|when|if|after|can|will|would|games?|match(?:es)?|round|tonight|today|with|using|because|by)\b")


def _lore_lines() -> dict:
    try:
        lines = json.loads(LORE_FILE.read_text(encoding="utf-8-sig"))["talk"]
        return lines if isinstance(lines, dict) else {}
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return {}


_GOT_A_THING = re.compile(r"\bgot (?:you|him|her|them|us) (?:one|two|an?|some|the|something|another)\b|\b(?:i|we)(?:'?ve| have)? (?:just )?got (?:an?(?! kill\b| double\b| triple\b| pick\b)|the|some|my|your|our|that|no|to|out|it|so|home|here|there|something|nothing|everything|(?:two|three|four|five|six|seven|eight|nine|ten|\d+) (?!of\b|kills?\b|in\b|on\b|at\b|again\b|now\b)\w+|bored|lost|married|fired|caught|used|ready|lucky|drunk)\b")


def read_tag(note: str) -> str:
    """'Mina killed me on green' -> 'got_me'. "" when the note says nothing he can act on."""
    low = note.lower()
    tag = next((tag for tag, words in _TAG_WORDS if re.search(words, low)), "")
    if tag == "got_them" and _GOT_A_THING.search(low) and not agent._parse_hero_names(note)[0]:
        return ""  # "I got a necklace" is nobody's death
    return tag


def item_price(item: str) -> int:
    for group, items in agent.GAME_DATA.get("shop_items", {}).items():
        if item in items:
            return int(group.split("_")[0])
    return 0


def _stage_of(clock) -> str:
    if clock is None or clock < MID_STAGE_S:
        return "Lane"
    return "Mid" if clock < LATE_STAGE_S else "Late"


def _build(hero: str) -> dict[str, list[str]]:
    spikes = agent.GAME_DATA.get("heroes", {}).get(hero, {}).get("spikes", "")
    return {stage: agent._split_items(items) for stage, items in agent._split_numbered(spikes)}


def plan_from(hero: str, owned, clock) -> list[str] | None:
    """
    The standard build from this stage of the match on. None when a match is well under way and no
    item was ever read: then he cannot know what you already have.
    """
    if clock is not None and clock > GEAR_KNOWN_S and not owned:
        return None
    build, stages = _build(hero), ["Lane", "Mid", "Late"]
    return [item for stage in stages[stages.index(_stage_of(clock)):] for item in build.get(stage, [])]


def next_buy(hero: str, owned, clock) -> tuple[str, int]:
    """
    The next item of the standard build he has not seen on you, or ("", 0). Quiet when a match is
    well under way and no item was ever read: then he cannot know what you already have.
    """
    if clock is not None and clock > GEAR_KNOWN_S and not owned:
        return "", 0
    have = with_parts(owned)
    build, stages = _build(hero), ["Lane", "Mid", "Late"]
    for stage in stages[stages.index(_stage_of(clock)):]:
        for item in build.get(stage, []):
            if item not in have:
                return item, item_price(item)
    return "", 0


def answers_to(foe: str, me: str, owned=(), clock=None, tired=()) -> list[str]:
    """
    Every order he has against this enemy, best first: items you can use, then how to stand.
    tired: what he has named often enough. You do not want it, so he says something else.
    """
    data = fight_calls.DATA.get("heroes", {}).get(foe)
    if not data:
        return ["Play around their cooldowns."]
    rich = clock is not None and clock >= fight_calls.BIG_ITEM_FROM_S
    orders, have = [], with_parts(owned)
    for item, order in data["items"]:
        cost = fight_calls.DATA["items"][item]
        if item in have and not (item in owned and item in fight_calls.DATA["active_items"]):
            continue  # it works by itself, there is nothing left to do about it
        if item in owned:
            orders.append(f"Hold {item} for {foe}.")  # so you hear that he knows you have it
            continue
        if item in tired or not fight_calls.suits(me, item) or (cost >= fight_calls.BIG_ITEM_COST and not rich):
            continue
        orders.append(order.replace(item, f"{item} ({cost})", 1))
    return orders + list(data["lines"])


class BackRoom:
    def __init__(self, practice: bool = False):
        self.practice = practice  # the demo: play money, and nothing is saved
        self._practice_stash = dict(PRACTICE_STASH)
        self._lines, self._last = _lore_lines(), {}
        self.manners, self.me = Manners(), ""  # me: the hero you play, he treats each one differently
        self.said = ""  # what kind of line he said last
        self.book = self._read_book()
        self.goods = broker_goods.Goods(agent.GAME_DATA.get("heroes", {}), {} if practice else agent.get_stash_status(), practice)
        self.got = 0          # what the last payment really came to, when your purse was nearly full
        self._grudge = self._last_kind = ""  # what you said to earn it, and what kind of thing it was
        self._said_worst, self._bond_told = False, self.bond_level()
        self._slights, self._heat_seen, self._heat_since = 0, 0, time.monotonic()
        self._sorry_at = self._kind_at = self._left_at = -1e9
        self.new_match("")

    # --- Souls, Heat and the book ---

    def stash(self) -> dict:
        return dict(self._practice_stash) if self.practice else agent.get_stash_status()

    def heat(self) -> int:
        return max(0, min(agent.MAX_HEAT, int(self.stash().get("heat", 0))))

    def _pay(self, souls: int = 0, heat: int = 0, returned: int = 0, **counts) -> dict:
        """Earnings stop at what your purse holds. returned: your own stake, which always fits."""
        stash = self.stash()
        has = int(stash.get("souls", 0))
        self.got = self.goods.fits(has + returned, souls) if souls > 0 else souls
        stash["souls"] = max(min(0, has), has + self.got + returned)  # below zero only when a curse put you there
        if stash["souls"] >= 0 and self.goods.book["debt"]:
            self.goods.owe(stash["souls"])  # news and jobs can pay off the rest of it too
        stash["heat"] = max(0, min(agent.MAX_HEAT, int(stash.get("heat", 0)) + heat))
        for key, more in counts.items():
            stash[key] = int(stash.get(key, 0)) + more
        if self.practice:
            self._practice_stash = dict(stash)
        else:
            agent._save_json(agent.STASH_PATH, stash)
        return stash

    def keep_practice(self, stash: dict):
        """The demo sold a note: its play money lives here."""
        self._practice_stash = dict(stash)

    def _read_book(self) -> dict:
        empty = {"rivals": {}, "bet": {}, "job": {}, "jobs": [], "last_seen": 0.0, "bond": BOND_START, "lock": {}, "locks": []}
        if self.practice:
            return empty
        try:
            data = json.loads(DEALS_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            data = None
        if not isinstance(data, dict):
            # First time: what you sold him before already says who your rivals are.
            for hero, notes in agent._load_json(agent.PATCHES_PATH, {}).items():
                for note in notes if isinstance(notes, list) else []:
                    tag = read_tag(str(note.get("tip", ""))) if isinstance(note, dict) else ""
                    if tag in ("got_me", "got_them"):
                        counts = empty["rivals"].setdefault(hero, {})
                        counts[tag] = counts.get(tag, 0) + 1
            return empty
        book = {key: data[key] if isinstance(data.get(key), type(value)) else value for key, value in empty.items()}
        book["rivals"] = {
            hero: {t: n for t, n in counts.items() if isinstance(n, int) and not isinstance(n, bool)}
            for hero, counts in book["rivals"].items() if isinstance(counts, dict)
        }
        is_number = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) < 1e12
        book["bond"] = max(BOND_FLOOR, min(100, int(data["bond"]))) if is_number(data.get("bond")) else BOND_START
        if not is_number(book["last_seen"]):
            book["last_seen"] = 0.0
        book["locks"] = [at for at in book["locks"] if is_number(at)][-20:]
        if not (is_number(book["lock"].get("until")) and is_number(book["lock"].get("hours"))):
            book["lock"] = {}
        bet, job = book["bet"], book["job"]
        if not (isinstance(bet.get("match_id"), str) and isinstance(bet.get("at"), (int, float))
                and isinstance(bet.get("stake"), int)):
            book["bet"] = {}
        if not isinstance(job.get("item"), str):
            book["job"] = {}
        book["jobs"] = [item for item in book["jobs"] if isinstance(item, str)][:20]
        return book

    def _save_book(self):
        if self.practice:
            return
        try:
            write_json(DEALS_PATH, self.book)
        except OSError as e:
            print(f"[broker_deals] Could not save the book: {e}", flush=True)

    def open_shop(self) -> dict:
        """Once per start. Long away means the Heat is gone."""
        is_new = not self.book["last_seen"] and not self.practice
        away = time.time() - float(self.book["last_seen"] or 0)
        cooled = self.book["last_seen"] and away > COOL_AFTER_S and self.heat() > 0 and not self.locked_for()
        if time.strftime("%x") != time.strftime("%x", time.localtime(max(0, min(self.book["last_seen"] or 0, time.time())))):
            self.warm(2)  # you came back another day
        self.book["last_seen"] = time.time()
        self._save_book()
        if is_new or self.heat() >= agent.MAX_HEAT and not self.book["lock"]:
            cooled = True  # his book was deleted to start over
        return self._pay(heat=-agent.MAX_HEAT) if cooled else self.stash()

    def new_match(self, match_id: str):
        self.match_id = match_id
        if match_id:
            self.goods.start(match_id)
        if match_id and self.book["job"].get("match_id") not in (match_id, "?"):
            self.book["job"], self.book["jobs"] = {}, []  # left over from a match he never saw end
        self.marks: dict[str, set[str]] = {}
        self.taps: dict[tuple[str, str], int] = {}
        self.sold: dict[str, list[str]] = {}  # hero -> dirt already bought this match
        self.told: set[str] = set()           # notes already paid for
        self.pushed: dict[str, int] = {}      # item -> on how many cards he told you to get it against somebody
        self.last_rift: tuple[int, str] | None = None  # (which one, "won" or "lost")

    def push(self, item: str, times: int = 1):
        self.pushed[item] = self.pushed.get(item, 0) + times

    def tired(self) -> set[str]:
        """What you heard often enough and did not buy, or turned down."""
        return {item for item, times in self.pushed.items() if times >= PUSH_MOST}

    def match_named(self, match_id: str):
        """The match he only knew as "?" has an ID now, or the number he read was wrong by a digit."""
        if self.book["bet"] and self.book["bet"].get("match_id") == self.match_id:
            self.book["bet"]["match_id"] = match_id
            self._save_book()
        self.goods.named(match_id, self.match_id)
        self.match_id = match_id

    def match_over(self) -> dict:
        """A finished match cools the street by one, and an unfinished job lapses for nothing."""
        if self.goods.book["pact"] or self.heat() < SHUT_FROM and not self.locked_for():  # he has no work for an enemy, but a curse goes on
            self.goods.hand_in(self.match_id)
        self.book["job"], self.book["jobs"] = {}, []
        self.book["last_seen"] = time.time()
        self._left_at = time.monotonic()
        self.warm(1 + self.goods.sway("warm"))
        return self.stash() if self.locked_for() else self._pay(heat=-1)

    # --- What there is between you two ---

    def warm(self, by: int):
        self.book["bond"] = max(BOND_FLOOR, min(100, self.book["bond"] + by))
        self._save_book()

    def mood(self) -> str:
        """"friend", "regular", "customer" or "enemy": how much he tells you, and how true it is."""
        heat = self.heat()
        return "enemy" if heat >= SHUT_FROM else "customer" if heat >= COSTLY_FROM else "friend" if heat <= FRIEND_TO else "regular"

    def lie(self, kind: str) -> str:
        """Bad advice for an enemy about half of the time, "" when he tells the truth. The facts stay as they are."""
        return self.manners.on_temper(f"lie_{kind}") if self.mood() == "enemy" and random.random() < LIES_EVERY else ""

    def bond_level(self) -> int:
        """1 bad blood, 2 thin ice, 3 good company, 4 family."""
        return sum(self.book["bond"] >= start for start in BOND_FROM)

    def bond_news(self) -> str:
        """What he says when you two just grew closer or further apart, "" otherwise."""
        level, before = self.bond_level(), self._bond_told
        self._bond_told = level
        return self.manners.on_temper(f"bond{level}") if level != before else ""

    # --- The lock on his door ---

    def locked_for(self) -> float:
        """Seconds until he lets you in again, 0 when the door is open. Survives a restart."""
        lock = self.book["lock"]
        if not lock:
            return 0.0
        left, whole = lock["until"] - time.time(), lock["hours"] * 3600
        if left > whole:  # the PC's clock was put back: never longer than he said
            lock["until"], left = time.time() + whole, whole
        return max(0.0, left)

    def _lock(self, kind: str, said: str, spoken: bool):
        now = time.time()
        self.book["locks"] = [at for at in self.book["locks"] if 0 <= now - at < LOCKS_REMEMBERED_S]
        if spoken:
            step = 0  # one hour at most for something he may have misheard, and it is not held against you
        else:
            step = len(self.book["locks"]) + (2 if self._said_worst else 0) + (self.bond_level() == 1) - (self.bond_level() == 4)
            self.book["locks"].append(now)
        hours = DEMO_LOCK_S / 3600 if self.practice else LOCK_HOURS[max(0, min(len(LOCK_HOURS) - 1, step))]
        quote = said if said and len(said) <= 40 and kind not in UNFORGIVEN else ""
        self.book["lock"] = {"until": now + hours * 3600, "hours": hours, "said": quote}
        self.warm(-LOCK_COSTS_BOND)

    def reopen(self) -> dict | None:
        """The stash when the time was just up and the door is open again, else None."""
        if not self.book["lock"] or self.locked_for():
            return None
        self.book["lock"], self._slights, self._said_worst, self._grudge = {}, 0, False, ""
        self._save_book()
        stash = self._pay(heat=HEAT_AFTER_LOCK - self.heat())
        self._heat_since, self._heat_seen = time.monotonic(), self.heat()
        return stash

    # --- His temper ---

    def cool_down(self) -> dict | None:
        """Called every few seconds. The stash when a lamp just went out by itself, else None."""
        if self.locked_for():
            return None
        heat, now = self.heat(), time.monotonic()
        if heat > self._heat_seen or not heat:
            self._heat_since = now
        self._heat_seen = heat
        if not heat or now - self._heat_since < HEAT_COOLS_S * 100 / (100 + self.goods.sway("cool")):
            return None
        self._heat_since, self._heat_seen, self._slights = now, heat - 1, 0
        return self._pay(heat=-1)

    def take_offence(self, kind: str, name: str = "", said: str = "", spoken: bool = False) -> tuple[str, dict, bool]:
        """
        You insulted, threatened, robbed or lied to him: (what he says, stash, did it cost you).
        He lets a prince get away with more than the rest, and family with one more.
        """
        self._slights += 1
        level, cost = self.bond_level(), SLIGHTS.get(kind, 1)
        own = self.manners.line(self.me, "rude") if kind in ("mild", "insult") and self._slights == 1 else ""
        spares = 0 if kind in UNFORGIVEN else PATIENCE.get(self.me, 0) + (level == 4) + self.goods.sway("spare")
        if self._slights <= spares:
            told = name and self.manners.on_temper(kind, name)  # what was wrong with the story, at no charge
            return own or told or self.manners.on_temper("spared"), self.stash(), False
        if kind == "mild" and self._slights == spares + 1 and level > 1 and self.heat() < COSTLY_FROM:
            self.warm(-BOND_COSTS[kind])
            return f"{own or self.manners.on_temper(kind)} That's a warning.", self.stash(), False
        if kind in ("mild", "abuse") and kind == self._last_kind:
            cost += 1  # he asked you to stop
        if spoken:
            cost = min(cost, SPOKEN_COSTS_MOST)
        elif kind == "slur":
            self._said_worst = True
        self._last_kind = kind
        self._grudge = "" if kind in UNFORGIVEN else said
        before = self.heat()
        self.warm(-BOND_COSTS.get(kind, 3))
        stash = self._pay(heat=cost, strikes=1)
        self._heat_since, self._heat_seen = time.monotonic(), self.heat()  # the clock starts over
        says = own or self.manners.on_temper(kind, name)
        after = ""
        heat = self.heat()
        if heat >= agent.MAX_HEAT:
            self._lock(kind, said, spoken)
            return self.manners.on_temper("locked"), stash, True
        if heat >= SHUT_FROM:
            after = "Shutter's down. One more and I lock the door."
        elif heat >= COSTLY_FROM:
            after = f"Dirt's {self.price()} now." if before < COSTLY_FROM else "Careful now."
        else:
            after = ("That's one.", "That's two.", "That's three.")[heat - 1]
        return f"{says} {after}".strip(), stash, True

    def why_the_heat(self, text: str) -> str:
        """"Why are you mad?" He tells you, and how to fix it. "" without Heat, or when you asked something else."""
        if not self.heat() or not _WHY_MAD.search(" ".join(text.lower().split())):
            return ""
        what = "Business brings heat." if self._last_kind == "" else f'You said "{self._grudge}".' if self._grudge and len(self._grudge.split()) <= 8 else "You know what you said."
        return f"{what} Say sorry, or put Souls on the counter."

    def where_we_stand(self, text: str) -> str:
        """"Are we good?" """
        if not _HOW_ARE_WE.search(" ".join(text.lower().split())):
            return ""
        mood = self.mood()
        return self.manners.on_temper(f"bond_{mood}" if mood in ("customer", "enemy") else f"bond{self.bond_level()}")

    def make_up(self, kind: str) -> tuple[str, dict] | None:
        """You said sorry, something nice, or put Souls on the counter. None when there is nothing to make up for."""
        now, stash = time.monotonic(), self.stash()
        if not self.heat():
            return (self.manners.on_temper("no_need"), stash) if kind == "bribe" else None
        if kind == "bribe":
            if int(stash.get("souls", 0)) < agent.DEAL_COST:
                return self.say("short"), stash
            stash = self._pay(-agent.DEAL_COST, -1)
        elif kind == "sorry":
            if now - self._sorry_at < SORRY_AGAIN_S:
                return self.manners.on_temper("sorry_again"), stash
            self._sorry_at, stash = now, self._pay(heat=-1)
        elif self.heat() >= SHUT_FROM or now - self._kind_at < KIND_AGAIN_S:
            return None  # with the shutter down he wants an apology, not a compliment
        else:
            self._kind_at, stash = now, self._pay(heat=-1)
        self._slights, self._heat_since, self._heat_seen = 0, now, self.heat()
        self.warm(3 if kind == "bribe" else 2)
        return self.manners.on_temper(kind), stash

    def weigh(self, text: str) -> str:
        """What a line does to his temper. "" when it is about a hero, and not about him."""
        if is_slur(text):
            return "slur"
        return "" if agent._parse_hero_names(text)[0] else weigh(text)

    def is_made_up(self, note: str, hero: str, playing: list[str] | None) -> str:
        """
        "made_up" for news from a match nobody is playing, "not_here" for a hero who is not in this one.
        playing: everyone in the match, [] when none is on, None when he cannot tell.
        """
        low = note.lower()
        if playing is None or hero not in agent.GAME_DATA.get("heroes", {}) or not _HAPPENS_NOW.search(low) or _BACK_THEN.search(low):
            return ""
        if playing:
            return "" if hero in playing else "not_here"
        return "made_up" if time.monotonic() - self._left_at > JUST_LEFT_S else ""

    def say(self, key: str) -> str:
        self.said = key
        own = self.manners.line(self.me, PERSONAL[key]) if key in PERSONAL else ""
        if own:
            return own
        return self.plain_line(key)

    def plain_line(self, key: str) -> str:
        """The same for every hero: in the panel it has to say what is wrong."""
        lines = self._lines.get(key)
        lines = [x for x in lines if isinstance(x, str) and x.strip()] if isinstance(lines, list) else []
        fresh = [x for x in lines if x != self._last.get(key)] or lines
        self._last[key] = random.choice(fresh) if fresh else FALLBACK_LINES[key]
        return self._last[key].replace("{win}", str(agent.DEAL_COST + self._bet_gain())).replace("{job}", str(self._job_pay()))

    # --- Who matters ---

    def targets(self, lane_foes: list[str], enemies: list[str], clock) -> list[str]:
        """The two enemies his orders are about: your lane first, later the ones who hurt you most."""
        if lane_foes and (clock is None or clock < LANE_ENDS_S):
            return lane_foes[:2]
        weights = fight_calls.DATA.get("kind_weight", {}).get("rift", {})
        heroes = fight_calls.DATA.get("heroes", {})

        def _danger(name: str) -> tuple:
            marked = max((DANGER_TAGS.get(tag, 0) for tag in self.marks.get(name, ())), default=0)
            return -marked, -weights.get(heroes.get(name, {}).get("kind", ""), 0)

        return sorted(enemies, key=_danger)[:2]

    def dangerous(self) -> list[str]:
        """Enemies you told him about this match, the worst first. Fight calls lead with them."""
        worst = {n: max(DANGER_TAGS.get(t, 0) for t in tags) for n, tags in self.marks.items() if tags}
        return sorted((n for n, danger in worst.items() if danger), key=lambda n: -worst[n])

    def note_on(self, name: str) -> str:
        """Two words for next to a name on the F9 card."""
        tags = self.marks.get(name, ())
        return next((TAGS[t][1] for t in ("got_me", "fed", "roams") if t in tags), "")

    def history(self, name: str) -> str:
        """Your record against them over earlier matches, "" when there is none."""
        counts = self.book["rivals"].get(name, {})
        me, them = counts.get("got_me", 0), counts.get("got_them", 0)

        def _times(n: int) -> str:
            return {1: "once", 2: "twice"}.get(n, f"{n} times")

        if me and them:
            return f"{name} got you {_times(me)}. You got them {_times(them)}."
        if me:
            return f"{name} got you {_times(me)}. Settle up."
        if them:
            return f"You got {name} {_times(them)}. Do it again."
        return ""

    def worst_rival(self, enemies: list[str]) -> str:
        """Who on the other team has your number, from earlier matches. "" when nobody does."""
        def _debt(name: str) -> int:
            counts = self.book["rivals"].get(name, {})
            return counts.get("got_me", 0) - counts.get("got_them", 0)

        name = max(enemies, key=_debt, default="")
        return name if name and _debt(name) >= 2 else ""

    # --- Intel ---

    def news(self, hero: str, base: int, is_live: bool, **counts) -> tuple[dict, str]:
        """He takes one piece of news: (stash, why it paid nothing or ""). Cooling down does not depend on the pay."""
        pay, why = self.goods.quote(hero, base, is_live, int(self.stash().get("souls", 0)))
        self.goods.heard(hero, pay, why)
        stash = self._pay(heat=-1, returned=pay, **counts)  # the quote has counted your purse and any curse
        self.got = pay
        return stash, why

    def worth(self, note: str) -> int:
        """What a typed or spoken note is worth before he looks at how often he heard that name."""
        if not broker_goods.is_open():
            return 40 if len(note.split()) >= 6 else 25
        low = note.lower()
        names_item = any(re.search(rf"\b{re.escape(item.lower())}\b", low) for items in agent.GAME_DATA.get("shop_items", {}).values() for item in items)
        return broker_goods.worth(note, bool(read_tag(note)), names_item)

    def tap(self, hero: str, tag: str, me: str, owned, clock, is_live: bool = True) -> tuple[str, str, dict]:
        """
        One tap on a face. Pays at most once per hero and kind in a match. Each time they get you again he
        moves on to his next answer, so the advice changes when the first one is not enough.
        Returns (title, order, stash).
        """
        times = self.taps[(hero, tag)] = self.taps.get((hero, tag), 0) + 1
        self.marks.setdefault(hero, set()).add(tag)
        if tag in ("got_me", "got_them"):
            counts = self.book["rivals"].setdefault(hero, {})
            counts[tag] = counts.get(tag, 0) + 1
            self._save_book()
        if times == 1:
            self.warm(1)
        stash, self.got, why = self.stash(), 0, ""
        if times == 1:
            stash, why = self.news(hero, broker_goods.TAP_NEWS, is_live, intel_sold=1)
        orders = answers_to(hero, me, owned, clock, self.tired())
        data = fight_calls.DATA.get("heroes", {}).get(hero, {})
        if tag == "got_them":
            order = "Good. Same again."
            self.marks[hero] -= {"got_me", "fed"}
        elif tag == "roams":
            order = (data.get("lines") or orders)[(times - 1) % max(1, len(data.get("lines") or orders))]
        else:
            order = orders[(times - 1) % len(orders)]
        title = f"{hero} • +{self.got} Souls" if self.got else f"{hero} • purse full" if why == "full" else hero
        return title, order, stash

    def read_note(self, note: str, hero: str) -> str:
        """A typed note counts like a tap for his orders. Returns the tag it carried."""
        tag = read_tag(note)
        if tag and hero in agent.GAME_DATA.get("heroes", {}):
            self.marks.setdefault(hero, set()).add(tag)
            if tag in ("got_me", "got_them"):
                counts = self.book["rivals"].setdefault(hero, {})
                counts[tag] = counts.get(tag, 0) + 1
                self._save_book()
            if tag == "got_them":
                self.marks[hero] -= {"got_me", "fed"}
        return tag

    def heard_before(self, note: str) -> bool:
        """True for the same words again: this match, or among the last five he keeps on a hero."""
        key = " ".join(re.findall(r"\w+", note.lower()))
        if key in self.told:
            return True
        patches = {} if self.practice else agent._load_json(agent.PATCHES_PATH, {})
        return any(
            isinstance(old, dict) and " ".join(re.findall(r"\w+", str(old.get("tip", "")).lower())) == key
            for notes in patches.values() if isinstance(notes, list) for old in notes
        )

    def remember(self, note: str):
        self.told.add(" ".join(re.findall(r"\w+", note.lower())))

    def rift_result(self, number: int, won: bool, is_live: bool = True) -> dict:
        self.last_rift = (number, "won" if won else "lost")
        self.warm(1)
        return self.news("", broker_goods.MAP_NEWS, is_live, intel_sold=1)[0]

    # --- Talking to him ---

    def plain_ask(self, text: str) -> str:
        """What a short match question without a hero's name is after, "" when it is something else."""
        low = " ".join(text.lower().split()).strip(" .!?")
        if len(low.split()) > 9 or agent._parse_hero_names(text)[0]:
            return ""
        return next((what for what, words in _PLAIN if re.search(words, low)), "")

    def plan_of(self, text: str) -> str:
        """"going to farm" -> "farm". "" for a question, a named hero, or anything that is no plan."""
        low = " ".join(re.sub(r"[^\w\s']", " ", text.lower().replace("\u2019", "'")).split())
        if not low or len(low.split()) > 14 or _QUESTION.search(low) or "?" in text or agent._parse_hero_names(text)[0]:
            return ""
        if is_story(text):
            return ""
        plan = next((plan for plan, words in _PLANS if re.search(words, low)), "")
        theirs = re.search(r"\b(?:he|she|they|enem(?:y|ies))\b|\b(?:he|she|they)'", low)
        if theirs and plan not in _ABOUT_THEM and not re.search(r"\b(?:i|i'?m|im|we|we'?re|my|our|let'?s|going|gonna)\b", low):
            return ""  # what somebody else is up to is intel
        return plan

    def purse(self) -> str:
        souls, room = self.stash().get("souls", 0), self.goods.room()
        if not broker_goods.is_open() and souls >= 0:
            return f"You've got {souls} with me. Heat {self.heat()} of {agent.MAX_HEAT}."
        if souls < 0:
            return f"You owe me {-souls}. Deliver contracts, and each one wipes some of it. Heat {self.heat()} of {agent.MAX_HEAT}."
        holds = "More than you can carry, so spend some." if souls > room else f"Your purse holds {room}."
        return f"You've got {souls} with me. {holds} Heat {self.heat()} of {agent.MAX_HEAT}."

    def understand(self, text: str) -> tuple[str, list[str]]:
        """
        What you typed: ("intel", []) to sell it, ("ask", heroes) for the F9 card,
        ("tap", [hero, tag]), ("dirt", [hero]), ("bet", []), ("gossip", [hero] or []) for who somebody
        is, ("rift" | "mid" | "urn" | "fight" | "deal", []), or ("say", [his line]).
        """
        low = " ".join(text.lower().split())
        words = low.split()
        heroes = agent._parse_hero_names(text)[0]
        if len(words) <= 3 and not heroes:
            if re.match(r"(?:hey+|hi+|hello|yo+|sup|howdy|evening|good evening)\b", low):
                return "say", [self.say("hello")]
            if re.match(r"(?:thanks|thank you|thx|ty|cheers|nice one)\b", low):
                return "say", [self.say("thanks")]
        if len(words) <= 2 and len(heroes) == 1 and read_tag(text):
            return "tap", [heroes[0], read_tag(text)]  # "haze fed"
        if len(heroes) == 1 and re.search(r"\bdirt on\b", low):
            return "dirt", heroes
        if not heroes and re.search(r"\bbet on (?:me|us|it|this)\b|\b(?:place|put|make|take) (?:a|the|my) bet\b", low):
            return "bet", []
        if _GOSSIP.search(low) and (heroes or re.search(r"\b(?:me|i|my|story|gossip)\b", low)):
            return "gossip", heroes[:1]
        asks = bool(_QUESTION.search(low)) or len(words) <= 2
        begs = not heroes and re.search(r"\bfree\b|\b(?:make|cut|got|want|let'?s) (?:me |us |a )*deal\b", low)
        if not asks and not begs:
            return "intel", []
        if agent._validate_intel(text)[1] in ("insult", "brother"):
            return "intel", []  # he has an answer for those
        if heroes:
            return "ask", heroes[:2]
        for intent, pattern in _INTENTS:
            if re.search(pattern, low):
                return ("say", [self.say(intent)]) if intent in ("free", "heat", "souls") else (intent, [])
        if re.search(r"\b(?:do|buy|build|item|items|tips?|help|now|next|counter|play)\b", low):
            return "ask", []
        return "say", [self.say("lost")]

    # --- The counter ---

    def price(self) -> int:
        heat, level, less = self.heat(), self.bond_level(), self.goods.sway("dirt")
        if self.goods.acts("hollow_bell"):
            return 0
        if heat >= COSTLY_FROM or level == 1:
            return agent.DEAL_COST + HEAT_SURCHARGE - less
        return agent.DEAL_COST - (FAMILY_DISCOUNT if level == 4 else 0) - less

    def job_pays(self) -> int:
        """What a job comes to, 0 when your purse is full."""
        return self.goods.fits(int(self.stash().get("souls", 0)), self._job_pay())

    def _job_pay(self) -> int:
        if not broker_goods.is_open():
            return JOB_PAY * broker_goods.PLAIN_TIMES
        return JOB_PAY * (100 + self.goods.sway("job")) // 100

    def _bet_gain(self) -> int:
        if not broker_goods.is_open():
            return PLAIN_BET_WIN - agent.DEAL_COST
        gain = (BET_WIN - agent.DEAL_COST) * (100 + self.goods.sway("bet")) // 100
        return gain if self.goods.mode == "Ranked" else self.goods.boosted(gain)

    def _dirt_pages(self, foe: str, me: str, owned, clock) -> list[tuple[str, list[str]]]:
        """(name of the page, its orders): facts from the same match data as the builds."""
        data = agent.GAME_DATA.get("heroes", {}).get(foe, {})
        stage = _stage_of(clock)
        items = [i for i in _build(foe).get(stage, [])][-2:]
        orders = answers_to(foe, me, owned, clock, self.tired())
        pages = []
        if items:
            soon = {"Lane": "early", "Mid": "mid game", "Late": "late"}[stage]
            pages.append((stage, [f"They buy {' and '.join(items)} {soon}."] + orders[1:2]))
        first = re.search(r"Max (\d) first", data.get("ap", ""))
        names = dict(re.findall(r"(\d): ([^|]+?)\s*(?:\||$)", data.get("abilities", "")))
        if first and first.group(1) in names:
            pages.append(("skills", [f"{names[first.group(1)]} gets maxed first."] + orders[2:3]))
        return pages

    def next_dirt(self, foe: str, me: str, owned, clock) -> tuple[str, list[str]] | None:
        return next((p for p in self._dirt_pages(foe, me, owned, clock) if p[0] not in self.sold.get(foe, [])), None)

    def _job_item(self, me: str, foes: list[str], owned) -> str:
        """A counter players of this hero really buy, else the next item of the build."""
        data = agent.GAME_DATA.get("heroes", {}).get(me, {})
        if not data:
            return ""
        for _, item in agent._extra_buys(data, foes)[0]:
            if item not in owned:
                return item
        return next((i for s in ("Mid", "Late") for i in _build(me).get(s, []) if i not in owned), "")

    def offers(self, me: str, foes: list[str], owned, clock, in_match: bool, can_bet: bool) -> list[dict]:
        """What is on the counter right now: [{"key", "label", "open", "foe" or "item"}]."""
        stash, price, shut = self.stash(), self.price(), self.heat() >= SHUT_FROM
        souls, out = int(stash.get("souls", 0)), []
        smooth = {"key": "smooth", "label": f"Smooth it over • {agent.DEAL_COST}", "open": souls >= agent.DEAL_COST}
        if not in_match:
            return [smooth] if self.heat() else out
        if self.goods.is_caught("shut"):  # you signed for that
            shut, can_bet = True, False
        for foe in foes[:2]:
            left = self.next_dirt(foe, me, owned, clock) is not None
            label = f"Dirt on {foe} • {price or 'free'}" if left else f"{foe}: sold out"
            out.append({"key": "dirt", "label": label, "open": left and not shut and souls >= price, "foe": foe})
        job = self.book["job"]
        if job and not job.get("auto"):
            out.append({"key": "job", "label": f"Job taken: {job['item']}", "open": False, "item": job["item"]})
        else:
            item = self._job_item(me, foes, owned)
            pays = self.job_pays()
            if item and self.goods.may_promise():
                out.append({"key": "job", "label": f"Job: {item} • {f'pays {pays}' if pays else 'purse full'}", "open": not shut, "item": item})
        if self.book["bet"]:
            out.append({"key": "bet", "label": "Bet's on. Win it.", "open": False})
        elif can_bet and clock is not None and clock < BET_CLOSES_S:
            gain = self.goods.fits(souls, self._bet_gain())
            out.append({
                "key": "bet", "label": f"Bet {agent.DEAL_COST}, win {agent.DEAL_COST + gain}" if gain else "No bets, purse's full",
                "open": not shut and souls >= agent.DEAL_COST and gain > 0,
            })
        if shut:
            return [*out[:3], smooth]  # there are four buttons, and the bet is closed now anyway
        return [*out, smooth] if self.heat() and len(out) < 4 else out

    def counter_line(self, in_match: bool) -> str:
        if not in_match:
            return "The good stuff comes out when the match starts."
        if self.heat() >= SHUT_FROM:
            return self.plain_line("shut")
        if int(self.stash().get("souls", 0)) < self.price():
            return self.plain_line("short")
        return "What'll it be?"

    def buy_dirt(self, foe: str, me: str, owned, clock) -> tuple[str, list[str], dict]:
        """Returns (title, orders, stash). Charges only when there is something to hand over."""
        stash, price = self.stash(), self.price()
        page = self.next_dirt(foe, me, owned, clock)
        if self.heat() >= SHUT_FROM:
            return "TOO MUCH HEAT", [self.say("shut")], stash
        if self.goods.is_caught("shut"):
            return "CURSED", [broker_goods.CATCHES["shut"]], stash
        if int(stash.get("souls", 0)) < price:
            return "SHORT ON SOULS", [self.say("short")], stash
        if page is None:
            return "THE BROKER", [f"That's all I've got on {foe}."], stash
        self.sold.setdefault(foe, []).append(page[0])
        self.warm(1)
        self.goods.spent(price)
        heat = int(self.heat() < DEALS_HEAT_TO and not self.goods.acts("hollow_bell"))
        return f"Dirt on {foe}", page[1], self._pay(-price, heat, tips_bought=1)

    def take_job(self, item: str, auto: bool = False) -> tuple[str, list[str]]:
        """auto: he gave it out himself, so the next one may replace it. What he promised for the old one still counts."""
        before = self.book["job"]
        if item not in (before.get("item"), *self.book["jobs"]):
            self.goods.promised()
        if before.get("item") not in (None, item, *self.book["jobs"]):
            self.book["jobs"].append(before["item"])
        self.book["job"] = {"item": item, "match_id": self.match_id, "auto": auto}
        self._save_book()
        cost = item_price(item)
        pays = self.job_pays()
        return "ON THE BOOKS", [f"Get {item}{f' ({cost})' if cost else ''}. {f'I pay {pays}.' if pays else FALLBACK_LINES['full']}"]

    def set_aside(self, item: str):
        """You skipped it, so he stops asking for it. Buy it after all in this match and he still pays."""
        if item and item == self.book["job"].get("item"):
            if item not in self.book["jobs"]:
                self.book["jobs"].append(item)
            self.book["job"] = {}
            self._save_book()

    def check_job(self, items) -> tuple[str, dict] | None:
        """(item, stash) when the job's item was just seen on you."""
        item = next((x for x in (self.book["job"].get("item"), *self.book["jobs"]) if x and x in items), "")
        if not item:
            return None
        if item == self.book["job"].get("item"):
            self.book["job"] = {}
        self.book["jobs"] = [x for x in self.book["jobs"] if x != item]
        self.warm(3)
        self.goods.trusted(1)
        self.goods.due_later(self._job_pay())
        return item, self._pay(self._job_pay(), -1)

    def place_bet(self) -> tuple[str, list[str], dict]:
        stash = self.stash()
        if self.goods.is_caught("shut"):
            return "CURSED", [broker_goods.CATCHES["shut"]], stash
        if self.book["bet"] or not self.match_id or int(stash.get("souls", 0)) < agent.DEAL_COST:
            if self.book["bet"]:
                return "THE BROKER", ["One bet at a time."], stash
            return "SHORT ON SOULS", [self.say("short")], stash
        self.book["bet"] = {"match_id": self.match_id, "stake": agent.DEAL_COST, "at": time.time(), "gain": self._bet_gain(), "back": self.goods.sway("back"), "past": self.goods.is_boosted()}
        stash = self._pay(-agent.DEAL_COST)
        self._save_book()
        return "BET'S ON", [f"Win it and I pay {agent.DEAL_COST + self.goods.fits(int(stash.get('souls', 0)) + agent.DEAL_COST, self._bet_gain())}."], stash

    def settle_bet(self, match_id: str, won: bool | None) -> tuple[str, dict] | None:
        """won=None: the result never turned up, so the stake goes back. None when no such bet is open."""
        bet = self.book["bet"]
        if not bet or bet["match_id"] != str(match_id):
            return None
        self.book["bet"] = {}
        self._save_book()
        if won is None:
            return f"Never heard how it ended. Your {bet['stake']} is back.", self._pay(returned=bet["stake"])
        if won:
            gain = bet.get("gain")
            if bet.get("past") is True and isinstance(gain, int) and 0 <= gain < 10000:  # a curse made it bigger than any purse
                stash = self._pay(returned=gain + bet["stake"])
                return f"You backed yourself. {gain + bet['stake']} Souls.", stash
            stash = self._pay(gain if isinstance(gain, int) and 0 <= gain < 10000 else BET_WIN - bet["stake"], returned=bet["stake"])
            return f"You backed yourself. {self.got + bet['stake']} Souls.", stash
        back = bet.get("back")
        back = bet["stake"] * back // 100 if isinstance(back, int) and 0 < back <= 100 else 0
        return f"House wins. {bet['stake'] - back} Souls gone.", self._pay(returned=back)

    # --- Contracts and the shelf ---

    def on_his_trade(self, wanted: str, note: str) -> str:
        """Plain questions about his shelf, his contracts, your purse and today's names."""
        goods = self.goods
        if not broker_goods.is_open():
            return "No limit. Carry what you like." if wanted == "cap" else "That's closed. Open my shelf under House rules."
        if wanted == "curse":
            return goods.pact_words() or f"This week: {self._this_week()}. Free, until they aren't."
        if wanted == "goods":
            return "Papers, hats, safes, things for the shop. Each one does a little something for you."
        if wanted == "wanted":
            names = goods.wanted()
            return f"Double today for news on {', '.join(names[:-1])} and {names[-1]}."
        if wanted == "cap":
            return f"Your purse holds {goods.room()}. {goods.next_rank()}".strip()
        if goods.mode == "Ranked" or re.search(r"\branked\b", note, re.IGNORECASE):
            name, says = broker_goods.RANKED_WORK[goods.book["ranked_work"]]
            return f"In Ranked I only pay when your team wins. Yours: {name}. {says}"
        order = next((x for x in broker_goods.WORK if re.search(rf"\b{x}\b", note, re.IGNORECASE)), "")
        if order:
            goods.pick_work(order)
        name, says = broker_goods.WORK[goods.book["work"]]
        return f"{name} work it is. {says}" if order else f"{name} work: {says} {broker_goods.GOOD_PAY} if it's good, {broker_goods.GREAT_PAY} if it's great."

    def _this_week(self) -> str:
        *names, last = (broker_goods.PACTS[x].name for x in self.goods.on_offer()[:broker_curses.A_WEEK])
        return f"{', '.join(names)} and {last}"

    def settle_work(self, match: dict, hero: str) -> tuple[str, str, dict] | None:
        """(title, what he says, stash) for a contract whose match turned up in the public history."""
        mode = self.goods.mode
        self.goods.mode = "Standard" if broker_goods.is_standard(match) else "Ranked"  # of that match, whatever you play by now
        try:
            return self._settle_work(match, hero)
        finally:
            self.goods.mode = mode

    def _settle_work(self, match: dict, hero: str) -> tuple[str, str, dict] | None:
        was_boosted, had = self.goods.is_boosted() and broker_goods.is_standard(match), len(self.goods.book["lifted"])
        done = self.goods.settle(match, hero)
        if done is None:
            return None
        pay, level, did, signed = done
        end, key, stake = self.goods.verdict or ("", "", 0)
        if end == "left":
            return "YOU LEFT, I WAITED", did, self.stash()
        was_boosted = was_boosted and end != "broken"
        wiped, extra = 0, self._extra()
        if level:
            wiped = self.goods.wipe(level, int(self.stash().get("souls", 0)))
            stash = self._pay(returned=pay + wiped) if was_boosted else self._pay(pay, returned=wiped)
            self.got = pay if was_boosted else self.got
            self.warm(level)
            says = did
            if wiped:
                says += f" And {wiped} off what you owe."
            if signed:
                says += f" And I signed {signed}'s paper. No Souls buy that."
            elif 0 < self.got < pay:
                says += " Your purse's full, though."
            elif says == did and not end and self.got and not extra:
                says = self._chat(did, "work_great" if level == 2 else "work_good")
        else:
            is_calm = end or not broker_goods.is_standard(match) or match.get("abandoned_time_s")  # a lost Ranked match is bad enough
            stash, self.got, says = self.stash(), 0, did if is_calm else self._chat(did, "work_failed")
        side, got = self.goods.side, self.got
        if side:
            stash = self._pay(returned=side) if side > 0 else self._lose(-side)
        self.got = got
        title = f"CONTRACT • {got + side:+} SOULS" if got + side else "CONTRACT • PURSE FULL" if level and not side else "CONTRACT"
        if extra:
            stash, says = self.stash(), f"{says} And your things brought in {extra}."
        if end == "due":
            end = "lifted" if int(stash.get("souls", 0)) >= stake else "broken"
            if end == "lifted":
                self.goods.lift(key)
        if end == "broken":  # what you did earn in that match stays yours
            return self._broken(key, stake, f"{says} That still pays {got + side}." if got + side > 0 else says)
        if end:
            title, stash = self._lifted(key, stake, title)
            says = self._chat(says, "curse_lifted")
            says += self._paper_words(had)
        leaks = int(stash.get("souls", 0)) * self.goods.leak // 100
        if leaks > 0:
            stash, says = self._lose(leaks), f"{says} {leaks} leaked out of the purse."
        return title, says, stash

    def _chat(self, says: str, about: str) -> str:
        """A word of his own after the facts, when they have left room for it."""
        return says if len(says) > 75 else f"{says} {self.manners.on_trade(about)}".strip()

    def _extra(self) -> int:
        """What your things brought in beside the contract, as far as it fits."""
        got = self.got
        if self.goods.extra:
            self._pay(self.goods.extra)
        extra, self.got = self.got if self.goods.extra else 0, got
        return extra

    def _broken(self, key: str, stake: int, did: str) -> tuple[str, str, dict]:
        """You failed a cursed deal. Each one takes what it was about."""
        says = self._chat(did, "curse_broken")
        if key == "hollow_bell":
            self.warm(BOND_FLOOR - self.book["bond"])
            self._bond_told = self.bond_level()
            return "CURSED • BAD BLOOD", f"{says} You and me are through.", self.stash()
        if key == "glass_eye":
            heat = max(0, EYE_HEAT - self.heat())
            return f"CURSED • HEAT {EYE_HEAT}", f"{says} Now everybody's looking for you.", self._pay(heat=heat)
        if key == "dead_watch":
            gone = self.goods.take_back()
            return f"CURSED • {len(gone)} THING{'S' * (len(gone) != 1)} GONE", f"{says} I'm taking back: {', '.join(gone)}.", self.stash()
        gone = self.goods.take_back(and_best=False) if key == "shark_tooth" else []
        if gone:
            says += f" I'm taking back: {', '.join(gone)}."
        if not stake:
            return "CURSED • ALL GONE", says, self.stash()
        stash = self._lose(stake)
        return f"CURSED • -{stake} SOULS", f"{says} You're at {stash['souls']}.", stash

    def _lifted(self, key: str, stake: int, title: str) -> tuple[str, dict]:
        """(title, stash). stake: what you get for it, past any purse, or what the shark gets."""
        if key == "bent_penny":
            return f"DOUBLED • +{stake} SOULS", self._pay(returned=stake)
        if key == "hollow_bell":
            self.warm(100)
            self._bond_told = self.bond_level()
            return "FAMILY", self.stash()
        if key == "shark_tooth":
            return f"PAID BACK • -{stake} SOULS", self._lose(stake)
        if key == "wax_mask" and not stake:
            return "THE PAPER'S YOURS", self.stash()
        if key == "pawn_ticket":
            return "YOURS AGAIN", self.stash()
        return (f"CURSE LIFTED • +{stake} SOULS", self._pay(returned=stake)) if stake else (title, self.stash())

    def cash(self) -> tuple[str, dict]:
        """(what he says, stash): you take the coin's pot and get off the boat."""
        why = self.goods.why_not_cash() or ("Not in the middle of a match." if self.match_id and not self.practice else "")
        if why:
            return why, self.stash()
        had, pot = len(self.goods.book["lifted"]), self.goods.cash()
        return f"{pot} Souls. {self.manners.on_trade('curse_lifted')}{self._paper_words(had)}", self._pay(returned=pot)

    def _paper_words(self, had: int) -> str:
        """Said once, when one more lifted deal brings the cursed paper or his name on it. had: how many it was before."""
        now = len(self.goods.book["lifted"])
        if now == had or now not in (broker_goods.FOR_THE_PAPER, len(broker_goods.PACTS)):
            return ""
        return " That's four. The cursed paper is yours." if now == broker_goods.FOR_THE_PAPER else " That's all of them. I signed the cursed paper."

    def _lose(self, souls: int) -> dict:
        """The one way below zero."""
        stash = self.stash()
        stash["souls"] = int(stash.get("souls", 0)) - souls
        self.goods.owe(stash["souls"])
        if self.practice:
            self._practice_stash = dict(stash)
        else:
            agent._save_json(agent.STASH_PATH, stash)
        return stash

    def why_not_sign(self, key: str) -> str:
        """Why he will not hand you this curse now, "" when he would."""
        if self.heat() >= SHUT_FROM:
            return "Shutter's down."
        if self.goods.book["pact"]:
            return "One curse at a time."
        if key not in self.goods.on_offer():
            return "Not this week."
        if int(self.stash().get("souls", 0)) < 0:
            return "Pay what you owe me first."
        if self.match_id and not self.practice:
            return "Not in the middle of a match."
        if self.goods.was_signed_today(key):
            return "Once a day. Come back tomorrow."
        if self.goods.was_lifted_this_week(key):
            return "You've beaten that one. It's done for this week."
        if key == "bent_penny" and int(self.stash().get("souls", 0)) < broker_goods.LEAST_STAKE:
            return f"Bring at least {broker_goods.LEAST_STAKE} Souls."
        return "You own nothing worth taking yet." if key in ("dead_watch", "pawn_ticket") and not self.goods.dearest() else ""

    def _deal(self, key: str) -> tuple[dict, str, int]:
        """(its numbers this week, the name of the thing it is about, that thing's price)."""
        terms, about, price = self.goods.deal_of(key)
        return terms, self.goods.ware(about).name if about else "best thing", price

    def curse_words(self, key: str) -> str:
        """The whole deal, with exactly what you win and what a failure costs."""
        terms, thing, price = self._deal(key)
        if key in ("dead_watch", "pawn_ticket") and not price:  # you own nothing, so there is no deal to read out yet
            return f"{broker_goods.PACTS[key].name}. {broker_goods.PACTS[key].says}"
        catch = " ".join(broker_goods.CATCHES[x] for x in self.goods.catch_of(key))
        return broker_curses.deal(key, terms, int(self.stash().get("souls", 0)), catch, self.goods.face(), thing, price)

    def sure_words(self, key: str) -> str:
        """Said between the two clicks that sign it."""
        terms, thing, price = self._deal(key)
        return f"Sure? {broker_curses.risk(key, terms, int(self.stash().get('souls', 0)), self.book['bond'], BOND_FLOOR, thing, price)} No way back out."

    def sign(self, key: str) -> str:
        why = self.why_not_sign(key)
        if not why:
            terms, _, price = self.goods.deal_of(key)
            self.goods.sign(key, int(self.stash().get("souls", 0)))
            self._pay(returned={"shark_tooth": terms.get("lends", 0), "pawn_ticket": price}.get(key, 0))
        return why or self.manners.on_trade("curse_signed")

    def cost(self, key: str) -> int:
        return self.goods.price(key, self.mood(), self.bond_level())

    def why_not(self, key: str) -> str:
        """Why you cannot buy it now, "" when you can."""
        if self.heat() >= SHUT_FROM:
            return "Shutter's down."
        missing, price, souls = self.goods.missing(key), self.cost(key), int(self.stash().get("souls", 0))
        if missing or self.goods.owns(key):
            return missing or "It's yours."
        if price > max(self.goods.room(), souls):
            return "Your purse can't hold that much yet."
        return "" if souls >= price else f"{price - souls} Souls short."

    def buy(self, key: str) -> tuple[str, dict]:
        """(what he says, stash). Checks everything again before it charges."""
        why = self.why_not(key)
        if why:
            return why, self.stash()
        price = self.cost(key)
        stash = self._pay(-price)
        self.goods.take(key, price)
        self.warm(1)
        return self.manners.on_trade("sold"), stash
