"""The film's sound: real recordings (all CC0, from Freesound), cut to the same clock as the picture.

  python sound.py out.wav        needs samples/*.mp3 (credits in samples/credits.json) and ffmpeg

Every contact is built the way a foley artist would: a transient you can feel, a body, and weight
underneath, all in one shared room. No music, no chimes. The one bright sound is the shimmer under the
glare on the logo. Low notes share one root (F), so the hits belong together.
"""
import json, os, subprocess, sys
import numpy as np
from scipy import signal
import beats as B
from film import roll, NR, SPIN_ROWS, by

HERE = os.path.dirname(os.path.abspath(__file__)); SR = 48000; TAIL = 1.6
N = lambda d: int(round(d * SR)); db = lambda x: 10 ** (x / 20); rng = np.random.default_rng(5)
# where things stand on the stage: in 16:9 the wheel and the cards are on the right, the words on the left
WHEEL, WORDS_L, CARDS, SPREAD = by(0, .34), by(0, -.34), by(0, .32), by(1, 1.25)
F1 = 43.65                                                        # the root all the weight is tuned to


# ---- tools ---------------------------------------------------------------------------------------
def filt(x, kind, f, o=2): return signal.sosfilt(signal.butter(o, np.array(f) / (SR / 2) if hasattr(f, '__len__') else f / (SR / 2), kind, output='sos'), x)
def lp(x, f, o=2): return filt(x, 'low', f, o)
def hp(x, f, o=2): return filt(x, 'high', f, o)
def fade(x, a=.001, b=.01):
    x = x.copy(); n, m = min(N(a), len(x) // 2), min(N(b), len(x) // 2)
    if n: x[:n] *= np.linspace(0, 1, n)
    if m: x[-m:] *= np.linspace(1, 0, m) ** 1.5
    return x


_c = {}
def raw(i):
    if i not in _c:
        r = subprocess.run(['ffmpeg', '-v', 'error', '-i', f'{HERE}/samples/{i}.mp3', '-f', 'f32le', '-ac', '1', '-ar', str(SR), '-'], capture_output=True).stdout
        x = np.frombuffer(r, np.float32).astype(float); _c[i] = x / np.abs(x).max()
    return _c[i]


def hit(i, pitch=1., dur=None, at=0., hpf=30, lpf=None, tau=None):
    """A recorded hit, trimmed to its attack (from `at` seconds on), re-pitched like tape."""
    x = raw(i)[N(at):]; e = np.abs(x); k = int(np.argmax(e > .18 * e[:N(1.5)].max())); x = x[max(0, k - N(.002)):]
    if pitch != 1: x = np.interp(np.arange(0, len(x) - 1, pitch), np.arange(len(x)), x)
    if dur: x = x[:N(dur)]
    if hpf: x = hp(x, hpf)
    if lpf: x = lp(x, lpf)
    if tau: x = x * np.exp(-np.arange(len(x)) / SR / tau)
    return fade(x / (np.abs(x).max() + 1e-9), .0005, .015)


def whoosh(i, pitch=1., dur=None, lpf=None, hpf=60):
    """A recorded pass-by; returns it with the time of its loudest moment, so it can peak on the picture."""
    x = raw(i)
    if pitch != 1: x = np.interp(np.arange(0, len(x) - 1, pitch), np.arange(len(x)), x)
    x = hp(x, hpf); x = lp(x, lpf) if lpf else x; e = lp(np.abs(x), 12); k = int(e.argmax())
    if dur: a, b = max(0, k - N(dur * .55)), min(len(x), k + N(dur * .45)); x, k = x[a:b], k - a
    return fade(x / (np.abs(x).max() + 1e-9), .04, .08), k / SR


def weight(f=F1, d=.5, tau=.16, drop=1.7, click=.012):
    """What you feel more than hear: a sine that falls onto its note, gently saturated."""
    t = np.arange(N(d)) / SR; f_ = f * (1 + (drop - 1) * np.exp(-t / .028)); y = np.sin(2 * np.pi * np.cumsum(f_) / SR) * np.exp(-t / tau); return fade(np.tanh(1.5 * y) / np.tanh(1.5), .002, .05)


def air(d, f0, f1, shape, q=1.):
    """Moving air: noise through a band that glides from f0 to f1."""
    n = N(d); w = rng.standard_normal(n + 512); u = np.linspace(0, 1, n); fc = f0 * (f1 / f0) ** u; out = np.zeros(n); norm = np.zeros(n)
    for b in np.geomspace(90, 11000, 16):
        g = np.exp(-.5 * (np.log(fc / b) / (.55 / q)) ** 2); out += filt(w, 'band', (b / 1.25, min(b * 1.25, SR * .49)), 2)[512:] * g; norm += g
    y = out / (norm + 1e-9) * shape(u); return y / (np.abs(y).max() + 1e-9)


class Bus:
    def __init__(s): s.x = np.zeros((N(B.END + TAIL + 1), 2))
    def add(s, t, y, g=0., pan=0., width=0.):
        k = N(t); y = np.asarray(y); st = y if y.ndim == 2 else None
        if st is None:
            a = (np.clip(pan, -1, 1) + 1) * np.pi / 4; l, r = y * np.cos(a) * 1.414, y * np.sin(a) * 1.414
            if width: d = N(.009 * width); r = np.concatenate([np.zeros(d), r])[:len(l)] if d else r
            st = np.stack([l, r], 1)
        if k < 0: st, k = st[-k:], 0
        m = min(len(st), len(s.x) - k)
        if m > 0: s.x[k:k + m] += st[:m] * db(g)


dry, room, hall = Bus(), Bus(), Bus()
def put(t, y, g=0., pan=0., rm=-14., hl=None, width=0.):
    pan *= SPREAD; dry.add(t, y, g, pan, width); room.add(t, y, g + rm, pan * .6)
    if hl is not None: hall.add(t, y, g + hl, pan * .4)


def wh(t, i, g, pan=(0, 0), rm=-12., hl=None, **k):
    y, pk = whoosh(i, **k); u = np.linspace(0, 1, len(y)); a = (np.clip(pan[0] + (pan[1] - pan[0]) * u, -1, 1) + 1) * np.pi / 4; st = np.stack([y * np.cos(a), y * np.sin(a)], 1) * 1.414
    dry.add(t - pk, st, g); room.add(t - pk, st, g + rm)
    if hl is not None: hall.add(t - pk, st, g + hl)


KEYS = ['570754', '766639', '378085']
def key(t, k, g=-20., pan=0., pitch=1., rm=-15., low=0.):
    """One key going down: this is what a letter rising out of the surface sounds like."""
    put(t, hit(KEYS[k % 3], pitch * (1 + .035 * ((k * 7) % 5 - 2)), .16, lpf=6500), g, pan, rm)
    put(t, hit('742356', 1.55 * pitch * (1 + .02 * ((k * 3) % 5 - 2)), .12, lpf=2600, tau=.035), g + low - 3, pan, rm)


# ==================================================================================================
def score():
    # -- the room itself, so silence never sounds like a dropout
    n = N(B.END + TAIL); t = np.arange(n) / SR
    bed = lp(rng.standard_normal((2, n)), 420).T; bed /= np.abs(bed).max(); dk = np.clip((t - B.OFF) / .4, 0, 1) * (1 - np.clip((t - B.CLACK) / .3, 0, 1)); dry.add(0, bed * (1 - .55 * dk)[:, None] * np.minimum(1, np.minimum(t / .05, (B.END + .1 - t).clip(0) / .5))[:, None], -45)

    # 1. stuck: a tired wheel. The last two ticks are lower and further apart: it is giving up
    for i, q in enumerate(B.TICKS):
        tired = [1, 1, 1, 1, 1, .84, .70][i]
        put(q, hit('742356', 2.0 * tired, .10, tau=.030, lpf=3800), -14 if i < 5 else -12.5, WHEEL + .12 * (-1) ** i, -15); put(q, hit('570754', 1.25 * tired, .08, lpf=5200), -21, WHEEL + .12 * (-1) ** i, -14)
    wh(B.HOOK - .47, '701104', -17, (.8, by(-.7, .1)), pitch=1.25, dur=1.1); wh(B.HOOK - .45, '427823', -14, (.7, by(-.8, .1)), pitch=.85); wh(B.HOOK - .05, '830856', -11, (by(-.5, .1), by(.3, .45)), pitch=.9)
    # the wheel closes up into a ring: twelve ticks running together, then it snaps shut
    for i in range(12): put(B.HOOK + .02 + .24 * (i / 12) ** .8, hit('566176', .8 + .035 * i, .05, lpf=7500), -27 + i * .5, WHEEL + by(1, .5) * (-.5 + i / 12), -13)
    f = B.HOOK + .27; put(f, hit('878235', 1.12, .3), -8, WHEEL * .8, -14); put(f, hit('539854', .72, .2, lpf=4200), -21, WHEEL, -12); put(f, weight(F1 * 1.5, .5, .15), -11, 0, -30)
    put(B.HOOK, air(1.0, 240, 1500, lambda u: np.sin(np.pi * u ** .55) ** 2), -25, 0, -10, -10)
    for i in range(6): put(B.STUCK_OUT + .0315 * i + .16, hit('882265', 1.25 - .06 * i, .16, lpf=1500), -22, WORDS_L + by(1, .6) * (-.5 + i * .2), -12)

    # 2. just ask: the letters are typed up out of the surface
    for i in range(8): key(B.ASK + .06 + .032 * i, i, -17 if i < 7 else -13, WORDS_L + by(1, .6) * (-.4 + i * .11))
    for a, g in ((2.20, -21), (2.40, -18), (2.62, -20), (2.78, -23)): put(a + .02, weight(F1 * 3, .30, .09, 1.1), g, 0, -20); put(a, air(.3, 300, 620, lambda u: np.sin(np.pi * u) ** 2), g - 10, 0, -10, -12)
    for i, (a, c) in enumerate(zip(B.LAND, B.CLICK)):
        a -= .066; p = 1 + .06 * i; side = by((-.45, -.45, .5, .25), (.6, .15, .75, .5))[i]
        wh(a - .13, '427823', -20, (side * 1.6, side * .4), pitch=1.25 + .08 * i, dur=.5)
        put(a - .012, hit('484906', 1.25 * p, .34, tau=.10), -13, side * .5, -13); put(a - .012, hit('878235', .95 * p, .25), -13.5, side * .5, -15); put(a - .012, weight(F1 * 1.5, .3, .09), -15, 0, None if 0 else -30)
    # flips the switch / types / draws the circle / writes the reply
    c = B.CLICK; put(c[0] + .01, hit('278205', .92, .2), -13, by(.4, .62), -14); put(c[0] + .09, hit('742356', 1.35, .15, tau=.05), -13, by(.45, .62), -15)
    for i in range(8): key(c[1] + .02 + .043 * i, i + 2, -21, by(-.35, .12) + .03 * i, 1.12)
    x = raw('321137')[N(.06):N(.74)]; x = signal.resample(x, N(.36)); put(c[2], fade(hp(x, 700) / np.abs(x).max(), .02, .05), -15, by(.35, .57), -13); put(c[2] + .33, hit('742356', 1.5, .12, tau=.04), -17, by(.4, .57), -14)
    for i in range(9): key(c[3] + .01 + .035 * i, i, -21, CARDS + .04 * i, 1.18)
    put(c[3] + .38, hit('882265', 1.35, .2, lpf=2400), -13, by(.35, .57), -12); wh(c[3] + .44, '878248', -23, (.2, .7))

    # 3. free: the cards roll over; a drum turns up out of the wall and finds its detents
    for i in range(3): wh(B.FLIP + .16 + .07 * i, '427823', -21, (-.3, .3), pitch=1.5 - .12 * i, dur=.32); put(B.FLIP + .10 + .08 * i, hit('484906', 1.7 - .15 * i, .16, tau=.05), -19, -.3 + .3 * i, -12)
    put(B.FLIP + .1, air(.95, 90, 260, lambda u: np.sin(np.pi * u ** .8) ** 2), -19, 0, -12, -14)
    # every row that passes the front is one tick of the wheel: read the times straight off the picture
    T = np.arange(B.FLIP, B.ZERO + .02, 1 / 2400); R = np.array([roll(q) for q in T]); last = np.floor(R[0] + .5)
    for q, r in zip(T, R):
        k = np.floor(r + .5)
        if k > last:
            v = (roll(q + .002) - roll(q - .002)) / .004; slow = 1 / (1 + (v / 6) ** 2); p = .95 + .45 * min(1, v / 20); pan = .25 * np.sin(k * 1.7)
            g = -15 + 5 * slow - 2.5 * min(1, v / 20)
            put(q, hit('139001', p, .045, at=.30, hpf=900, lpf=9000), g - 7, pan, -16); put(q, hit('742356', 1.25 * p, .11, tau=.028 + .02 * slow), g, pan, -15)
            if slow > .35: put(q, weight(F1 * 2, .2, .05), g - 2, 0, -30)
        last = max(last, k)
    for q in (B.STEP1 + .20, B.STEP2 + .20): put(q, hit('878235', .92, .25), -12, 0, -14); put(q, hit('742356', .85, .18, tau=.05), -13, .1, -14); put(q, weight(F1 * 1.5, .3, .08), -15, 0, -30)
    wh(B.FLICK + .08, '830856', -9, (.4, .5), pitch=1.2); wh(B.FLICK + .10, '427823', -13, (.5, .2), pitch=1.0)
    d = B.ZERO - B.FLICK; u = np.linspace(0, 1, N(d)); sp = np.gradient(np.array([roll(B.FLICK + q * d) for q in np.linspace(0, 1, 400)])); sp = np.interp(u, np.linspace(0, 1, 400), sp / sp.max()).clip(0)
    y = air(d, 500, 500, lambda u: 1.) * sp ** 1.6 + .5 * air(d, 1900, 1900, lambda u: 1.) * sp ** 3; put(B.FLICK, y / np.abs(y).max(), -23, 0, -9, -14)
    # it lands on Clack
    z = B.ZERO - .087; put(z - .34, air(.36, 260, 2400, lambda u: u ** 3.2), -21, 0, -12)
    put(z, hit('144942', .80, .5), -6.5, 0, -12, -16); put(z, hit('878235', .72, .5), -7, 0, -14); put(z, hit('484906', .82, .6, tau=.16), -8, 0, -11, -15); put(z, weight(F1, .9, .21, 2.0), -6.5, 0, -30)
    put(z + .03, air(1.3, 1600, 320, lambda u: np.minimum(1, u / .06) * np.exp(-u * 4.2)), -23, 0, -8, -7)
    for k, (o, g) in enumerate(((.33, -17), (.47, -20))): put(B.ZERO + o, hit('742356', 1.7 + .2 * k, .10, tau=.03), g, .2, -13)

    r_ = np.random.default_rng(3)                                 # the beads: a dry little scatter, wood not bells
    for t0, n, g in ((B.HOOK + .30, 9, -25), (B.ZERO, 20, -22)):
        for k in range(n): q = .02 + r_.exponential(.13); put(t0 + min(q, .6), hit('742356', r_.uniform(2.3, 3.6), .05, tau=.014), g - 14 * min(q, .6), r_.uniform(-.8, .8), -10, -14)

    # 4. offline: the row slides into a switch, the signal pops up, then goes out one bar at a time
    put(B.MORPH, fade(hp(signal.resample(raw('826147'), N(.40)), 200), .03, .06) * .9, -17, 0, -13); put(B.MORPH + .40, hit('570754', .9, .15), -16, .2, -14); put(B.MORPH + .40, hit('742356', 1.1, .15, tau=.05), -13, .2, -15)
    for i, q in enumerate(B.WIFI): put(q + .03, hit('882265', .92 + .13 * i, .2, lpf=1900), -17 + .6 * i, 0, -12)
    o = B.OFF + .062; put(o - .16, air(.16, 500, 1500, lambda u: u ** 2), -28, .2, -14); put(o, hit('404049', .85, .4), -10, 0, -13, -20); put(o, hit('440499', .75, .25), -14, 0, -13); put(o, hit('144942', .92, .4), -10, 0, -13); put(o, weight(F1 * 1.5, .5, .14, 1.9), -9, 0, -30)
    for i, q in enumerate(B.DROP): put(q + .13, hit('878235', .80 - .13 * i, .4, lpf=1500), -12 + i, 0, -11, -14); put(q + .13, weight(F1 * (1.5, 1.335, 1)[i], .45, .10 + .03 * i, 1.3), -14 + i, 0, -30)
    put(o + .04, air(1.3, 2600, 140, lambda u: np.minimum(1, u / .04) * (1 - u) ** 1.6), -24, 0, -9, -8)
    for i in range(5): key(B.OFFLINE + .05 + .040 * i, i, -19, -.35 + .14 * i, .86, -13, 0)
    for i in range(8): key(B.OFFLINE + .25 + .040 * i, i + 1, -19 if i < 7 else -14, -.42 + .11 * i, .86, -13, 0)

    # 5. private: one long pull back; it gets quieter, and the room gets bigger
    a, b = B.PULL; wh(a + .62, '558826', -19, (0, 0), -10, -9, dur=2.2, lpf=2400, hpf=40); wh(a + .60, '701104', -21, (-.3, .3), pitch=.7, hl=-8)
    put(a + .1, air(1.6, 1300, 130, lambda u: np.sin(np.pi * u ** .6) ** 1.6), -25, 0, -9, -8)
    for i in range(13): put(B.MAC + .06 + .030 * i, hit(KEYS[i % 3], .72, .16, lpf=3600), -25, -.6 + .09 * i, -11, -13); put(B.MAC + .06 + .030 * i, hit('742356', .95, .15, tau=.04), -24, -.6 + .09 * i, -12, -14)
    for i in range(8): put(B.MAC + .28 + .030 * i, hit(KEYS[i % 3], .72, .16, lpf=3600), -25, -.4 + .1 * i, -11, -13); put(B.MAC + .28 + .030 * i, hit('742356', .92, .15, tau=.04), -24 if i < 7 else -15, -.4 + .1 * i, -12, -14)
    # the lid comes down ... clack
    c = B.CLACK - .012; put(B.CLOSE[0], air(.69, 170, 900, lambda u: u ** 2.4 * (1 - np.clip((u - .96) / .04, 0, 1))), -16, 0, -10, -12)
    put(c, hit('419952', 1.0, .8), -3.5, 0, -13, -18); put(c, hit('320456', 1.12, .8, hpf=60), -4, 0, -12, -15); put(c, hit('707336', 1.05, .30, hpf=250, lpf=7000), -8, 0, -11, -15)
    put(c, hit('539854', .62, .22, lpf=5200), -11, 0, -11, -14); put(c + .021, hit('144942', 1.18, .35), -8, 0, -11, -14); put(c, weight(F1, .9, .22, 2.1), -6, 0, -30)

    # 6. the logo comes up through the lid
    q = B.LOGO + .07; put(q, hit('878235', .95, .35), -11, -.25, -12, -14); put(q, weight(F1 * 1.5, .4, .11), -14, 0, -30); put(q + .12, hit('882265', 1.3, .2, lpf=2600), -18, -.3, -11, -12)
    for i, q in enumerate(B.LETTERS): p = 1 + .045 * i; put(q + .06, hit('144942', 1.32 * p, .22), -13 + .6 * i, -.2 + .14 * i, -12, -16); put(q + .06, hit(KEYS[i % 3], .95 * p, .16, lpf=6800), -17, -.2 + .14 * i, -13)
    put(B.LETTERS[-1] + .06, weight(F1 * 1.5, .5, .15), -12, 0, -30)
    shimmer(B.GLARE[0] + .02)
    for i in range(17): key(B.SOON + .08 + .0142 * i, i, -25 + 2 * (i == 16), -.4 + .05 * i, 1.12, -13, -2)
    for i, q in enumerate(B.WORDS):                               # Local. Private. Offline. Each a little heavier
        q += .08; p = (-.3, 0, .3)[i]; put(q, hit('144942', 1.0 - .07 * i, .4), -10 + 1.2 * i, p, -12, -16); put(q, hit('570754', .85, .16), -15, p, -13); put(q, hit('878235', .92 - .1 * i, .4), -11 + 1.2 * i, p * .5, -13)
        put(q, weight(F1 * (1.5, 1.335, 1)[i], .5 + .5 * (i == 2), .12 + .05 * i, 1.8), -11.5 + 1.8 * i, 0, -30)


def shimmer(t0, d=.8):
    """v1's glare: two sines gliding up, crossing left to right with the light, then a little glitter."""
    t = np.arange(N(d)) / SR; u = t / d; f = 2600 * 3.2 ** u; ph = 2 * np.pi * np.cumsum(f) / SR; y = np.sin(ph) * np.sin(np.pi * u) ** 2 + .6 * np.sin(1.5 * ph) * np.sin(np.pi * u) ** 3
    a = (u * 1.4 - .7 + 1) * np.pi / 4; st = np.stack([y * np.cos(a), y * np.sin(a)], 1); dry.add(t0, st, -31); hall.add(t0, st, -36)
    r = np.random.default_rng(1298)
    for _ in range(14):
        o = min(.66, r.exponential(.25)); f = np.exp(r.uniform(np.log(5000), np.log(9600))); q = np.arange(N(.07)) / SR; b = np.sin(2 * np.pi * f * q) * np.exp(-q / r.uniform(.012, .035)) * r.uniform(.35, 1) * np.exp(-o / .42); p = r.uniform(-.8, .8); dry.add(t0 + .1 + o, b, -26, p); hall.add(t0 + .1 + o, b, -33, p)


def atmosphere():
    """The air of the place: breath tuned to F and C, no melody and no beat. It opens when the buddy
    arrives, goes low and close at dusk, and is shut away with the lid."""
    n = N(B.END + TAIL); t = np.arange(n) / SR; r = np.random.default_rng(11); lo, hi = np.zeros((n, 2)), np.zeros((n, 2))
    for k, f in enumerate((87.3, 130.8, 174.6, 261.6, 349.2, 523.3, 698.5, 1046.5)):
        for c in range(2):
            b, a = signal.iirpeak(f * (1 + .0012 * (c - .5)), 46, SR); y = signal.lfilter(b, a, r.standard_normal(n)); y /= np.sqrt((y ** 2).mean())
            y *= .62 + .38 * np.sin(2 * np.pi * t * r.uniform(.11, .27) + r.uniform(0, 6.28)); (lo if k < 4 else hi)[:, c] += y * (1, .8, .9, .55, .55, .42, .30, .20)[k]
    for c in range(2): hi[:, c] += .5 * lp(hp(r.standard_normal(n), 1500), 5200) * .5
    pts = lambda *q: np.interp(t, *zip(*q)); h = B.HOOK
    L = pts((0, .22), (h, .28), (h + .6, .8), (B.LAND[0], .9), (B.FLICK, .8), (B.ZERO, .55), (B.ZERO + .4, .95), (B.OFF, .8), (B.OFF + .4, 1.15), (B.PULL[1], 1.2), (B.CLOSE[0], 1.4), (B.CLACK - .02, .9), (B.CLACK + .01, .0), (B.LOGO, .0), (B.LOGO + .7, .9), (B.END - .7, .8), (B.END, 0), (99, 0))
    H = pts((0, .04), (h, .06), (h + .5, .75), (B.LAND[0], .95), (B.FLICK, .9), (B.ZERO + .3, 1.1), (B.OFF, .9), (B.OFF + .35, .14), (B.PULL[0], .16), (B.PULL[1], .7), (B.CLOSE[0], .75), (B.CLACK - .05, .02), (B.CLACK, 0), (B.LOGO, 0), (B.LOGO + .8, .9), (B.END - .8, .7), (B.END, 0), (99, 0))
    return (lo * L[:, None] * .5 + hi * H[:, None] * .5) * db(-33)


def ir(d, bright, pre, seed):
    """A room from noise: early reflections, then a tail whose highs die first."""
    r = np.random.default_rng(seed); n = N(d); t = np.arange(n) / SR; out = []
    for c in range(2):
        w = r.standard_normal(n); y = lp(w, bright) * np.exp(-6.9 * t / d) + .5 * lp(r.standard_normal(n), bright / 4) * np.exp(-4.6 * t / d); y *= np.minimum(1, t / .008)
        for _ in range(9): k = N(r.uniform(.004, .045)); y[k:k + 24] += r.choice([-1, 1]) * r.uniform(2, 5) * np.hanning(24)
        y = hp(y, 130); out.append(np.concatenate([np.zeros(N(pre)), y / np.sqrt((y ** 2).sum())]))
    return np.stack(out, 1)


def master(lufs=-14., ceil=-1.):
    import pyloudnorm as pyln
    from scipy.ndimage import minimum_filter1d, uniform_filter1d
    x = dry.x.copy(); L = len(x); at = atmosphere(); x[:len(at)] += at
    for bus, (d, br, pre, sd) in ((room, (.38, 6500, .004, 1)), (hall, (1.7, 4200, .018, 2))):
        h = ir(d, br, pre, sd); x += np.stack([signal.fftconvolve(bus.x[:, c], h[:, c])[:L] for c in (0, 1)], 1) * 2.2
    x = np.stack([hp(x[:, c], 27) for c in (0, 1)], 1); m = lp(x.mean(1), 110); x = np.stack([x[:, c] - lp(x[:, c], 110) + m for c in (0, 1)], 1)   # weight in the middle
    x = np.stack([x[:, c] + .42 * hp(x[:, c], 1500, 1) for c in (0, 1)], 1)                # presence, for small speakers
    x = x[:N(B.END)]; e = np.sqrt(np.maximum(lp((x ** 2).mean(1), 14), 0) + 1e-12); over = np.maximum(0, 20 * np.log10(e) + 20); x *= db(-over * .35)[:, None]
    meter = pyln.Meter(SR); c = db(ceil)
    for _ in range(4):
        x = x * db(lufs - meter.integrated_loudness(x)); x = np.where(np.abs(x) > .7, np.sign(x) * (.7 + .55 * np.tanh((np.abs(x) - .7) / .55)), x)
        for _ in range(3):
            pk = np.abs(signal.resample_poly(x, 4, 1, axis=0)).max(1).reshape(-1, 4).max(1); g = np.minimum(1, c / (pk + 1e-12)); g = uniform_filter1d(minimum_filter1d(g, N(.006)), N(.003)); a = np.exp(-1 / (SR * .07)); red = np.maximum(1 - g, signal.lfilter([1 - a], [1, -a], 1 - g)); x = x * (1 - red)[:, None]
    k = N(.25); x[-k:] *= np.linspace(1, 0, k)[:, None] ** 1.5; x[:N(.002)] *= np.linspace(0, 1, N(.002))[:, None]
    print(f'{meter.integrated_loudness(x):.1f} LUFS, true peak {20 * np.log10(np.abs(signal.resample_poly(x, 4, 1, axis=0)).max()):.2f} dBTP, {len(x) / SR:.2f} s'); return x


if __name__ == '__main__':
    import soundfile as sf
    score(); sf.write(sys.argv[1] if len(sys.argv) > 1 else 'sound.wav', master(), SR, subtype='PCM_24')
