"""
When the Brokerman speaks without being asked. No Qt, no files and no network in here: overlay.py
passes in what it knows and gets back one thing to say, or nothing.
"""
OPENING_S = 120     # up to here the first word is the whole lane, later it is one order
GAP_S = 120         # between two things he says by himself
GEAR_SETTLES_S = 2  # after a purchase he waits this long, in case you are still buying
GEAR_QUIET_S = 2    # then he names the next buy at once, this soon after his last card
QUIET_S = 20        # and never this close after anything else he had on screen
BEFORE_CALL_S = 25  # keeps clear of the timers and fight calls
GEAR_CALL_S = 6     # a next buy right after a purchase only waits for a call this close
AFTER_CALL_S = 15
SAME_BUY_S = 480    # before he repeats a buy you have not made
LANE_ENDS_S = 540   # from here every enemy counts, not only your lane


class AutoPilot:
    def __init__(self, busy_times):
        self._busy = tuple(busy_times)
        self.new_match()

    def new_match(self):
        self._opened = False
        self._last: float | None = None
        self._turn = "foe"
        self._new_gear = False
        self._gear_at: float | None = None  # when he first knew of your newest item
        self._told: dict[str, int] = {}   # enemy -> how many orders he gave about them
        self._buy = ("", 0.0)             # the last buy he named, and when

    def new_gear(self, now: float | None = None):
        """An item was seen on you for the first time."""
        self._new_gear, self._gear_at = True, now

    def has_new_gear(self) -> bool:
        return self._new_gear

    def named(self, item: str, now: float):
        """He just named this buy because you asked for the next one."""
        self._new_gear, self._last = False, now
        self._buy, self._turn = (item, now), "foe"

    def _call_is_near(self, clock, before: float = BEFORE_CALL_S, after: float = AFTER_CALL_S) -> bool:
        return clock is not None and any(-before <= clock - at <= after for at in self._busy)

    def _pick_foe(self, clock, targets: list[str], marked: list[str], enemies: list[str]) -> str:
        """Whoever he has said least about. An enemy you complained about counts as one less."""
        late = clock is not None and clock >= LANE_ENDS_S
        pool = list(dict.fromkeys(marked + targets + (enemies if late else [])))
        return min(pool, key=lambda name: self._told.get(name, 0) - (name in marked), default="")

    def next_word(self, now: float, clock, quiet_s: float, targets, marked, enemies, buy: str,
                  with_card: bool = True, with_tips: bool = True):
        """
        ("open", "", 0), ("foe", name, which order), ("buy", item, 0) or None. now is any steady clock
        in seconds; clock is the match clock, or None while it is unknown.
        """
        if self._new_gear and self._gear_at is None:
            self._gear_at = now
        if self._new_gear and buy and (self._opened or not targets):
            if now - self._gear_at < GEAR_SETTLES_S or quiet_s < GEAR_QUIET_S or self._call_is_near(clock, GEAR_CALL_S, 0):
                return None
            self.named(buy, now)
            return "buy", buy, 0
        if self._call_is_near(clock):
            return None
        if quiet_s < QUIET_S:
            return None
        if not self._opened and targets:
            self._opened = True
            if with_card and (clock is None or clock < OPENING_S):
                self._last = now
                self._told.update({name: 1 for name in targets[:2]})
                self._buy = (buy, now)
                return "open", "", 0
        if self._last is not None:
            if now - self._last < GAP_S:
                return None
        can_buy = bool(buy) and (buy != self._buy[0] or now - self._buy[1] >= SAME_BUY_S)
        foe = self._pick_foe(clock, targets, marked, enemies) if with_tips else ""
        if can_buy and (self._turn == "buy" or not foe):
            word = ("buy", buy, 0)
            self._buy, self._turn = (buy, now), "foe"
        elif foe:
            word = ("foe", foe, self._told.get(foe, 0))
            self._told[foe] = self._told.get(foe, 0) + 1
            self._turn = "buy"
        else:
            return None
        self._last = now
        return word
