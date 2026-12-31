"""His voice: one round bubble a word, made in code (numpy only). line(text) gives floats at 48 kHz."""
import numpy as np

RATE = 48000
PITCH, LENGTH_S = 470, 0.150
STEPS = [0, 4, 2, 5, 0, 3, -1, 2]              # half tones, so no two words in a row sound the same
BENDS = {"?": 6, "!": 3, ".": -4}              # a question climbs, a full stop sinks


def _ease(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def _boop(f0, d, bend):
    """Nearly a pure tone that pops open and sinks, or climbs for a question."""
    n = int(RATE * d)
    s = np.arange(n) / RATE
    u = s / d
    f = f0 * 2 ** ((bend * u - 7 * np.exp(-s / .012)) / 12)
    p = 2 * np.pi * np.cumsum(f) / RATE
    y = np.sin(p) + .22 * np.sin(2 * p) * np.exp(-s / .04) + .06 * np.sin(3 * p) * np.exp(-s / .02)
    return y * _ease(s / .006) * np.exp(-s / (d * .55)) * _ease((d - s) / .03)


def _room(y, wet=.16):
    """A small warm room, so it is not dry."""
    rng = np.random.default_rng(1)
    t = np.arange(int(RATE * .28)) / RATE
    h = np.convolve(rng.normal(size=len(t)) * np.exp(-t / .06), np.hanning(24) / 12, "same")
    h /= np.sqrt((h ** 2).sum())
    m = 2 ** int(np.ceil(np.log2(len(y) + len(h))))  # a power of two is quick
    return y + wet * np.fft.irfft(np.fft.rfft(y, m) * np.fft.rfft(h, m), m)[:len(y)]


def line(text, longest=2.9):
    words, beats, total = text.split(), [], 0.0
    for i, word in enumerate(words):
        end = word[-1]
        step = STEPS[i % len(STEPS)] - (3 if i == len(words) - 1 and end == "." else 0)
        d = LENGTH_S * (1.45 if end in BENDS else 1) * (1 + .04 * min(6, len(word) - 1))
        beats.append((total, d, step, BENDS.get(end, 0)))
        total += d * 1.12 + .035 + (.13 if end in BENDS else .05 if end == "," else 0)
    if not beats:
        return np.zeros(0)
    squeeze = min(1, longest / total)
    rng = np.random.default_rng(len(text))
    y = np.zeros(int(RATE * (total * squeeze + .45)))
    for t, d, step, bend in beats:
        a = _boop(PITCH * 2 ** ((step + rng.normal() * .25) / 12), d, bend * .8)
        i = int(t * squeeze * RATE)
        a = a[:len(y) - i]
        y[i:i + len(a)] += a
    y = _room(y)
    loud = np.sqrt((y[np.abs(y) > .01] ** 2).mean())
    return np.tanh(y / loud * .16 / .9) * .9
