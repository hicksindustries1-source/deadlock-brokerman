"""
His boops: a few short ones when he speaks up, gets paid, is let down, or opens his shop.

The sound itself is made in broker_meep.py, which only has to offer RATE and line(text). This file decides when,
how loud and how short, and plays it on a thread of its own so nothing on screen waits for it. Volume 0 is silence.
"""
import re
import threading
import time

import broker_switches

LOBBY_WORDS, MATCH_WORDS = 6, 1      # in a match you have footsteps to listen for
LOUDEST, IN_MATCH = 0.7, 0.6         # of full scale, and how much of that is left in a match
MATCH_GAP_S = 1.5                    # never a string of them while you play
TOO_LATE_S = 1.0
SETTLE_MS = 70                       # a trade changes his mood and brings a card at once: that is one sound
NOISES = {"glad": "Oh yes!", "angry": "Hey. No.", "open": "Hey!", "close": "Bye."}


def few_words(text: str, most: int) -> str:
    """The first words of what he says, ending the way his line ends: "?" goes up, "." goes down."""
    words = re.findall(r"[^\W_][\w'-]*[.?!]?", str(text))
    if not words:
        return ""
    last = str(text).strip()[-1:]
    kept = [w.rstrip(".?!") for w in words[:most]]
    return " ".join(kept) + (last if last in "?!" else ".")


def make_wav(text: str, loud: float) -> bytes:
    import io
    import wave

    import numpy as np

    import broker_meep

    y = np.asarray(broker_meep.line(text), dtype=float)
    peak = float(np.abs(y).max()) if y.size else 0.0
    if not peak or not np.isfinite(peak):
        return b""
    heard = np.flatnonzero(np.abs(y) > peak * 0.002)
    y = np.concatenate([np.zeros(int(broker_meep.RATE * 0.03)), y[: heard[-1] + 1] / peak * min(1.0, loud)])  # sound cards wake up late
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(broker_meep.RATE)
        file.writeframes((y * 32767).astype("<i2").tobytes())
    return out.getvalue()


def _play(wav: bytes):
    """Blocks until it has been heard. Goes to the player's usual speakers."""
    try:
        import winsound
    except ImportError:
        return
    winsound.PlaySound(wav, winsound.SND_MEMORY | winsound.SND_NODEFAULT)


class Voice:
    def __init__(self):
        self._next: tuple = ()           # (text, loudness, asked at): only the newest waits
        self._wake = threading.Condition()
        self._thread = None
        self._last, self._told = 0.0, False

    def say(self, text: str, in_match: bool = False):
        """UI thread. Returns at once."""
        volume = broker_switches.volume()
        now = time.monotonic()
        if not volume or (in_match and now - self._last < MATCH_GAP_S):
            return
        text = few_words(text, MATCH_WORDS if in_match else LOBBY_WORDS)
        if not text:
            return
        self._last = now
        loud = LOUDEST * (volume / 100) ** 1.6 * (IN_MATCH if in_match else 1.0)
        with self._wake:
            self._next = (text, loud, now)
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, daemon=True, name="meeps")
                self._thread.start()
            self._wake.notify()

    def _run(self):
        while True:
            with self._wake:
                while not self._next:
                    self._wake.wait()
                (text, loud, asked), self._next = self._next, ()
            if time.monotonic() - asked > TOO_LATE_S or not broker_switches.volume():
                continue
            try:
                wav = make_wav(text, loud)
                if wav:
                    _play(wav)
            except Exception as e:  # no speakers, or another program holds them: he stays quiet
                if not self._told:
                    self._told = True
                    print(f"[sound] Could not play his voice: {e!r}", flush=True)


VOICE = Voice()
