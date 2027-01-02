"""
The cursed deals: sixteen of them, four on his shelf every week. No Qt and no network in here.

Which four, and with which numbers, follows from the calendar alone: no server, no update, and everybody has the same
ones. All sixteen come by once before any comes back, then with other numbers. A deal that runs when the week ends
runs on as it was signed.

They only live in Standard matches. In Ranked nobody may gain or lose anything by playing for a deal instead of for
the team, so there they sleep (broker_goods.Goods.settle).
"""
import random
from datetime import date
from typing import NamedTuple


class Pact(NamedTuple):
    name: str
    matches: int       # how long it lasts at most, 0: until it is decided
    says: str
    terms: dict = {}   # what changes from week to week -> what it can be


PACTS = {
    "bent_penny": Pact("Bent penny", 1, "Heads or tails. Nobody's seen it land."),         # all your Souls on one match
    "hollow_bell": Pact("Hollow bell", 3, "It rings when you stop talking."),             # free dirt, against what there is between you two
    "blood_ink": Pact("Blood ink", 3, "Sign here. Don't ask whose."),                     # four times the Souls, or a debt
    "dead_watch": Pact("Dead man's watch", 5, "Still running. He isn't."),                # his whole shelf at half price, or he takes it back
    "ferry_coin": Pact("Ferryman's coin", 4, "He waits. Not long.", {"start": (150, 200, 250)}),                        # double it, or take it and go
    "bone_dice": Pact("Bone dice", 3, "Somebody's knuckles. Lucky ones.", {"miss": (20, 25, 30)}),                     # every contract pay is rolled for
    "wax_mask": Pact("Wax mask", 5, "It fits everybody. That's the trouble.", {"matches": (4, 5, 6), "pays": (500, 600, 700)}),  # be somebody else for a night
    "glass_eye": Pact("Glass eye", 2, "It follows you. They all do.", {"matches": (2, 3), "names": (5, 6), "pays": (400, 500, 600)}),  # the whole other team named, and the contract delivered
    "shark_tooth": Pact("Shark's tooth", 4, "I lend. It bites.", {"matches": (4, 5), "lends": (1000, 1500, 2000)}),    # Souls now, more back later
    "black_candle": Pact("Black candle", 3, "It burns when you die.", {"wax": (900, 1050, 1200), "burns": (40, 45, 50)}),  # a pot that melts with every death
    "crooked_ladder": Pact("Crooked ladder", 3, "Every rung's higher than the last.", {"first": (150, 200, 250)}),     # paid on every rung, and it all goes when you fall
    "sealed_letter": Pact("Sealed letter", 3, "Don't open it. I'll know.", {"pays": (200, 250, 300), "fine": (400, 500)}),  # an order you read when it is too late
    "frayed_rope": Pact("Frayed rope", 0, "You on one end. Guess who's on the other.", {"pays": (600, 700, 800)}),  # a tug of war, as long as it takes
    "two_calf": Pact("Two-headed calf", 3, "One head's quiet. The other isn't.", {"matches": (2, 3), "pays": (700, 800, 900)}),  # two contracts in one match
    "moth_purse": Pact("Moth purse", 4, "Holds everything. Keeps nothing.", {"leaks": (20, 25)}),                      # three times the Souls, with a hole in it
    "pawn_ticket": Pact("Pawn ticket", 5, "Your best thing. My drawer.", {"matches": (5, 6)}),                         # Souls for your dearest thing, if you can win it back
}
A_WEEK = 4
WEEK_ONE = date(2027, 1, 4).toordinal()  # a Monday. Its four are the first of a round through all sixteen
BOOST = {"blood_ink": 300, "moth_purse": 200}  # percent more on everything you earn, past any purse
BELL_NEWS = 3        # pieces of news, every match
WORK_DUE = 3         # contracts to deliver for the watch and the pawn ticket
INTEREST = 120       # percent of what the shark lent
COIN_WAITS = 2       # wins before you may take the coin's pot
ROPE_START, ROPE_TOP = 3, 6
LETTERS_DUE = 2      # letters to guess right, of three
CATCHES = {
    "order": "I pick your contract, a new one every match.",
    "news": "Three pieces of news every match.",
    "face": "The same hero every match.",
    "shut": "No dirt and no bets until it's over.",
    "win": "Win at least one.",
}


def week_of(day: date) -> int:
    return (day.toordinal() - WEEK_ONE) // 7


def days_left(day: date) -> int:
    """Until the next four come, 1 to 7."""
    return 7 - (day.toordinal() - WEEK_ONE) % 7


def _round(n: int) -> list[str]:
    return random.Random(f"curses {n}").sample(sorted(PACTS), len(PACTS))


def four(week: int) -> list[str]:
    """This week's deals."""
    deck = _round(week // (len(PACTS) // A_WEEK))
    last = _round(week // (len(PACTS) // A_WEEK) - 1)[-A_WEEK:]
    for i in range(A_WEEK):  # a new round must not open with what has just been there. The end of a round is never touched
        if deck[i] in last:
            j = next(j for j in range(A_WEEK, len(deck) - A_WEEK) if deck[j] not in last)
            deck[i], deck[j] = deck[j], deck[i]
    at = week % (len(PACTS) // A_WEEK) * A_WEEK
    return deck[at:at + A_WEEK]


def terms_of(key: str, week: int) -> dict:
    """The numbers of a deal in that week."""
    rng = random.Random(f"terms {key} {week}")
    return {name: rng.choice(values) for name, values in PACTS[key].terms.items()}


def face_of(week: int, heroes) -> str:
    """Whose face the wax mask shows that week."""
    return random.Random(f"mask {week}").choice(sorted(heroes))


def lasts(pact: dict) -> int:
    return pact["terms"].get("matches", PACTS[pact["key"]].matches)


def letter_of(match_id: str, orders) -> str:
    """What was in the envelope for that match."""
    return random.Random(f"letter {match_id}").choice(sorted(orders))


def _matches(n: int) -> str:
    return f"{n} match{'es' * (n != 1)}"


def deal(key: str, terms: dict, souls: int, catch: str, face: str, thing: str, price: int) -> str:
    """The whole deal in his words: what you win, and what it costs. thing, price: the dearest thing you own."""
    t, name = terms, PACTS[key].name
    n = t.get("matches", PACTS[key].matches)
    return f"{name}. " + {
        "bent_penny": lambda: f"All your Souls on your next match. Win it, and {souls} becomes {2 * souls}. Lose it, and those {souls} are mine.",
        "hollow_bell": lambda: f"All my dirt is free for {_matches(n)}. Bring me {BELL_NEWS} pieces of news in each. Do it, and you're family. Miss one, and it's bad blood.",
        "blood_ink": lambda: f"Deliver {n} contracts in a row: {BOOST[key]}% more Souls on everything, past your cap. {catch} Fail once, and {souls} becomes {souls - stake(key, t, souls)}.",
        "dead_watch": lambda: f"My whole shelf at half price, every lock open. Deliver {WORK_DUE} contracts in {_matches(n)}. Fail, and I take it all back, with the best thing you own.",
        "ferry_coin": lambda: f"Win, and there's {t['start']} on the boat. Every win doubles it, up to {t['start'] * 2 ** (n - 1)}. From the second on, take it whenever you like. Lose the first, and you pay me {t['start']}. Lose later, and only the boat goes down.",
        "bone_dice": lambda: f"{_matches(n)}. I roll for each one. Deliver, and your contract pays one to six times over. Miss, and you pay me {t['miss']} a pip.",
        "wax_mask": lambda: f"This week it's {face}. Deliver one contract as {face} in {_matches(n)}, and the paper's yours for nothing. Own it already? {t['pays']} Souls. Fail, and you pay me {price} for the wax.",
        "glass_eye": lambda: f"Bring me news on {t['names']} different names in one match, and deliver your contract in it. You get {_matches(n)} to try. {t['pays']} Souls. Fail, and I give them yours: Heat 4.",
        "shark_tooth": lambda: f"{t['lends']} Souls, right now. In {_matches(n)} I want {t['lends'] * INTEREST // 100} back. Can't pay? Then I take what you bought with it, and you still owe me.",
        "black_candle": lambda: f"{t['wax']} Souls of wax. Every time you die, {t['burns']} melts. What's left after {_matches(n)} is yours. Burns out early, and you pay me {t['wax'] // 2}.",
        "crooked_ladder": lambda: f"Three matches, three rungs. Win or deliver: {t['first']}. Deliver: {t['first'] * 2} more. Deliver and win: {t['first'] * 4} more. Slip, and I want it all back, and {t['first']} more.",
        "sealed_letter": lambda: f"There's an order in it, a new one every match. You read it afterwards. Guess right, {t['pays']} each. Fewer than {LETTERS_DUE} right of {n}, and it's {t['fine']} for me.",
        "frayed_rope": lambda: f"A contract pulls it your way, a great one twice. A miss pulls it mine. Three pulls ahead, and it's {t['pays']} for you. Three behind, and it's {t['pays']} for me.",
        "two_calf": lambda: f"Quiet and loud in the same match: die less than most, kill more than most. You get {_matches(n)}. {t['pays']} Souls. Fail, and it's {stake(key, t, souls)} for me.",
        "moth_purse": lambda: f"{_matches(n)}. Everything pays {BOOST[key]}% more, and no cap. But after every match {t['leaks']}% of all your Souls are gone. {souls} of them, now. Spend fast.",
        "pawn_ticket": lambda: f"I keep your {thing}, you get {price} Souls now. Deliver {WORK_DUE} contracts in {_matches(n)}, and it's yours again, and the Souls too. Fail, and I keep it and want my {price} back.",
    }[key]()


def risk(key: str, terms: dict, souls: int, bond: int, floor: int, thing: str, price: int) -> str:
    """Only what a failure costs: said between the two clicks that sign it."""
    loss = stake(key, terms, souls, price)
    return {
        "bent_penny": f"Lose, and {souls} Souls are gone.",
        "hollow_bell": f"Miss one, and {bond} trust between us becomes {floor}.",
        "blood_ink": f"Fail, or miss the catch, and you're at {souls - loss}.",
        "dead_watch": f"Fail, and your {thing} goes too.",
        "ferry_coin": f"Lose the first, and you pay me {loss}.",
        "bone_dice": f"Three sixes and three misses, and that's {terms.get('miss', 0) * 18} for me.",
        "glass_eye": "Fail, and it's Heat 4.",
        "shark_tooth": f"It's {loss} I want back, not {terms.get('lends')}.",
        "crooked_ladder": f"Fall from the top rung, and it's {terms.get('first', 0) * 4} for me.",
        "moth_purse": f"{terms.get('leaks')}% of everything you have, every match.",
        "pawn_ticket": f"Fail, and your {thing} is gone, with {price} Souls.",
    }.get(key, f"Fail, and it's {loss} Souls for me.")


def stake(key: str, terms: dict, souls: int, price: int = 0, least: int = 500) -> int:
    """The Souls a failure costs, fixed when you sign. 1: it costs something else. Empty hands do not make a deal free."""
    return {
        "blood_ink": lambda: BOOST[key] * max(souls, least) // 100,
        "bent_penny": lambda: souls,
        "ferry_coin": lambda: terms["start"],
        "wax_mask": lambda: price,
        "shark_tooth": lambda: terms["lends"] * INTEREST // 100,
        "black_candle": lambda: terms["wax"] // 2,
        "crooked_ladder": lambda: terms["first"],
        "sealed_letter": lambda: terms["fine"],
        "frayed_rope": lambda: terms["pays"],
        "two_calf": lambda: max(souls, least) // 2,
        "pawn_ticket": lambda: price,
    }.get(key, lambda: 1)()


def status(pact: dict, work: str, thing: str) -> str:
    """Where you stand with the one you signed. work: what he asks of you every match."""
    key, t, kept = pact["key"], pact["terms"], pact["kept"]
    left = lasts(pact) - pact["played"]
    face = f" As {pact['hero']}." if "face" in pact["catch"] and pact["hero"] else ""
    return f"{PACTS[key].name}: " + {
        "bent_penny": lambda: f"win your next match. {pact['loss']} Souls are on it.",
        "hollow_bell": lambda: f"{pact['played']} of {lasts(pact)}. Dirt's free. Three pieces of news every match, or it rings.",
        "blood_ink": lambda: f"{kept} of {lasts(pact)}. {work}{face} " + " ".join(CATCHES[x] for x in pact["catch"] if x != "face" or not face),
        "dead_watch": lambda: f"{kept} of {WORK_DUE} contracts, {_matches(left)} left. Everything's half price. {work}",
        "ferry_coin": lambda: f"{pact['pot']} on the boat. {'Take it, or win and double it.' if kept >= COIN_WAITS else 'Win the next one.'}" if kept else f"win, and there's {t['start']} on the boat.",
        "bone_dice": lambda: f"{_matches(left)} left. Deliver, and the dice pay you. {work}",
        "wax_mask": lambda: f"one contract as {pact['hero']}, {_matches(left)} left. {work}",
        "glass_eye": lambda: f"news on {t['names']} different names and the contract, in one match. {_matches(left)} left. {work}",
        "shark_tooth": lambda: f"{pact['loss']} Souls in {_matches(left)}. Have them ready.",
        "black_candle": lambda: f"{pact['pot']} of wax, {_matches(left)} left. Don't die.",
        "crooked_ladder": lambda: ("first rung: win or deliver.", "second rung: deliver.", "last rung: deliver, and win.")[min(2, kept)] + f" {work}",
        "sealed_letter": lambda: f"{kept} right, {_matches(left)} left. Be good at everything.",
        "frayed_rope": lambda: f"{abs(pact['pot'] - ROPE_START)} {'ahead' if pact['pot'] >= ROPE_START else 'behind'}. Three decides it. {work}",
        "two_calf": lambda: f"quiet and loud in one match, {_matches(left)} left.",
        "moth_purse": lambda: f"{_matches(left)} left. Spend before it leaks.",
        "pawn_ticket": lambda: f"{kept} of {WORK_DUE} contracts for your {thing}, {_matches(left)} left. {work}",
    }[key]().strip()


class Seen(NamedTuple):
    """What he knows about a finished Standard match."""
    match_id: str
    hero: str
    won: bool
    level: int         # your contract: 0 missed, 1 good, 2 great
    levels: dict       # every kind of contract -> the same
    deaths: int
    news: int
    names: int         # different heroes you brought news about
    pay: int           # what the contract paid
    names_of: dict     # kind of contract -> its name


def judge(pact: dict, seen: Seen) -> tuple[str, str, int]:
    """Counts one match. ("" still running, "lifted", "broken", "due"; what he says; Souls that change hands right now)."""
    key, t = pact["key"], pact["terms"]
    pact["played"] += 1
    left = lasts(pact) - pact["played"]
    did = seen.level > 0
    if key == "bent_penny":
        return ("lifted", "Heads.", 0) if seen.won else ("broken", "Tails.", 0)
    if key == "hollow_bell":
        if seen.news < BELL_NEWS:
            return "broken", "It went quiet, and the bell rang.", 0
        return ("", f"{pact['played']} of {lasts(pact)} on the bell.", 0) if left > 0 else ("lifted", "", 0)
    if key == "blood_ink":
        return _judge_ink(pact, seen, left <= 0)
    if key in ("dead_watch", "pawn_ticket"):
        pact["kept"] += did
        if pact["kept"] >= WORK_DUE:
            return "lifted", "", 0
        if pact["kept"] + left < WORK_DUE:
            return "broken", "Time's up.", 0
        return "", f"{pact['kept']} of {WORK_DUE} on the {'watch' if key == 'dead_watch' else 'ticket'}, {_matches(left)} left.", 0
    if key == "ferry_coin":
        if not seen.won:
            pact["loss"] = 0 if pact["kept"] else t["start"]
            return "broken", "The boat went down.", 0
        pact["kept"] += 1
        pact["pot"] = pact["pot"] * 2 or t["start"]
        return ("", f"{pact['pot']} on the boat.", 0) if left > 0 else ("lifted", "That's the other shore.", 0)
    if key == "bone_dice":
        roll = random.Random(f"dice {seen.match_id}").randint(1, 6)
        souls = seen.pay * (roll - 1) if did else -t["miss"] * roll
        return "" if left > 0 else "lifted", f"I rolled a {roll}. {f'You pay me {-souls}.' if souls < 0 else f'That is {souls} more.' if souls else 'Nothing extra.'}", souls
    if key == "wax_mask":
        if did and seen.hero == pact["hero"]:
            return "lifted", f"Nobody could tell you from {pact['hero']}.", 0
        return ("", f"{_matches(left)} left to be {pact['hero']}.", 0) if left > 0 else ("broken", "The wax melted.", 0)
    if key == "glass_eye":
        if seen.names >= t["names"] and did:
            return "lifted", f"{seen.names} names. It saw them all.", 0
        return ("", f"{min(seen.names, t['names'])} of {t['names']} names{', but no contract' * (seen.names >= t['names'])}. {_matches(left)} left.", 0) if left > 0 else ("broken", "It looked at you instead.", 0)
    if key == "shark_tooth":
        return ("", f"{_matches(left)}, then I want {pact['loss']}.", 0) if left > 0 else ("due", "Payday.", 0)
    if key == "black_candle":
        pact["pot"] = max(0, pact["pot"] - seen.deaths * t["burns"])
        if not pact["pot"]:
            return "broken", "It burned out.", 0
        return "" if left > 0 else "lifted", f"{pact['pot']} of wax left.", 0
    if key == "crooked_ladder":
        rung = pact["kept"]
        if not (did or seen.won, did, did and seen.won)[rung]:
            pact["loss"] = pact["paid"] + t["first"]
            return "broken", "You slipped.", 0
        souls = t["first"] * 2 ** rung
        pact["kept"], pact["paid"] = rung + 1, pact["paid"] + souls
        return "" if left > 0 else "lifted", f"Rung {rung + 1}: {souls}.", souls
    if key == "sealed_letter":
        order = letter_of(seen.match_id, seen.levels)
        is_right = seen.levels[order] > 0
        pact["kept"] += is_right
        says, souls = f"The letter said {seen.names_of[order].lower()}. {'You knew.' if is_right else 'You did not.'}", t["pays"] * is_right
        return "" if left > 0 else "lifted" if pact["kept"] >= LETTERS_DUE else "broken", says, souls
    if key == "frayed_rope":
        pact["pot"] += seen.level if did else -1
        if pact["pot"] >= ROPE_TOP:
            return "lifted", "He let go.", 0
        by = pact["pot"] - ROPE_START
        return ("", f"{abs(by)} {'ahead' if by >= 0 else 'behind'} on the rope.", 0) if pact["pot"] > 0 else ("broken", "That's the last of the rope.", 0)
    if key == "two_calf":
        if seen.levels["quiet"] > 0 and seen.levels["loud"] > 0:
            return "lifted", "Both heads are happy.", 0
        return ("", f"Not both heads. {_matches(left)} left.", 0) if left > 0 else ("broken", "Neither head's happy.", 0)
    return "" if left > 0 else "lifted", "", 0  # the moth purse: it only leaks


def _judge_ink(pact: dict, seen: Seen, is_last: bool) -> tuple[str, str, int]:
    pact["won"] = bool(pact.get("won")) or seen.won
    pact["hero"] = pact["hero"] or seen.hero
    catch = pact["catch"]
    says = (
        "" if not seen.level else "I said three pieces of news." if "news" in catch and seen.news < 3
        else f"I said {pact['hero']} every match." if "face" in catch and seen.hero != pact["hero"]
        else "I said win one." if "win" in catch and is_last and not pact["won"] else ""
    )
    if not seen.level or says:
        return "broken", says, 0
    pact["kept"] += 1
    return ("lifted", "", 0) if pact["kept"] >= PACTS["blood_ink"].matches else ("", f"{pact['kept']} of {PACTS['blood_ink'].matches}.", 0)
