#!/usr/bin/env python3
"""sfx.py: every sound in the Clack teaser, synthesised from scratch and placed from audio/cues.json.

    python3 audio/sfx.py            # -> audio/teaser-sfx.wav (48 kHz, 24-bit, mastered)

No samples, no music. Design rules (see README "Sound"):
  * Every visual event has a sound within a frame of it (synchresis: sound welded to picture is what
    makes motion feel physical). Whooshes are not placed by hand: they are driven by the camera's and
    the buddy's measured speed, and panned by where the motion is on screen.
  * Hard, dry and percussive: taps, knocks, thumps, clicks and key-clacks; no bells, chords or ringing
    tones (the one exception, kept from v1 on request, is the shimmer under the glare on the logo). Staggered reveals rise in the pitch of their taps (anticipation); payoffs land as weight
    (a knock over a low thump), not as a chime.
  * Close and clean for a light, soft-coloured picture: fast but never harsh (nothing above ~10 kHz,
    1-2 ms attacks instead of digital clicks).
  * The sonic logo: "Clack" types itself in five key-clacks, the last landing on a low thump; then
    "Local. Private. Offline." lands on three hard hits.
"""
import json
import os
import sys

import numpy as np
import soundfile as sf
from scipy import signal

SR = 48000
TAIL = 2.5  # seconds rendered past the end, then wrapped onto the start (the reel loops)
LUFS = -14.0  # Instagram normalises to about -14 LUFS; arriving there means no turn-down, no surprises
CEILING = -1.0  # dBTP
HERE = os.path.dirname(os.path.abspath(__file__))
R = np.random.default_rng(20261218)

# ---- notes (D major pentatonic) ---------------------------------------------------------------------
A4 = 440.0
def note(semitones_from_a4):
    return A4 * 2 ** (semitones_from_a4 / 12)
D5, E5, Fs5, A5, B5 = note(5), note(7), note(9), note(12), note(14)
D6, E6, Fs6, A6, B6 = D5 * 2, E5 * 2, Fs5 * 2, A5 * 2, B5 * 2
D7, E7, Fs7, A7 = D6 * 2, E6 * 2, Fs6 * 2, A6 * 2
D4, A3 = D5 / 2, note(-12)

# ---- basics -------------------------------------------------------------------------------------------
def N(d):
    return max(1, int(round(d * SR)))


def T(d):
    return np.arange(N(d)) / SR


def db(x):
    return 10 ** (x / 20)


def sos_filter(x, kind, f, order=2, q=None):
    nyq = SR / 2
    if kind == 'bp':
        lo, hi = f
        sos = signal.butter(order, [max(20, lo) / nyq, min(hi, nyq * 0.98) / nyq], 'bandpass', output='sos')
    elif kind == 'lp':
        sos = signal.butter(order, min(f, nyq * 0.98) / nyq, 'lowpass', output='sos')
    else:
        sos = signal.butter(order, max(10, f) / nyq, 'highpass', output='sos')
    return signal.sosfilt(sos, x)


def bp(x, fc, q=2.0, order=2):
    bw = fc / q
    return sos_filter(x, 'bp', (fc - bw / 2, fc + bw / 2), order)


def lp(x, f, order=2):
    return sos_filter(x, 'lp', f, order)


def hp(x, f, order=2):
    return sos_filter(x, 'hp', f, order)


def white(d):
    return R.standard_normal(N(d))


def pink(d):
    n = N(d)
    X = np.fft.rfft(R.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / SR)
    f[0] = f[1]
    y = np.fft.irfft(X / np.sqrt(f), n)
    return y / (np.std(y) + 1e-12)


def env_ad(d, a, tau, shape=1.0):
    """Attack (raised cosine) then exponential decay."""
    t = T(d)
    att = np.where(t < a, 0.5 - 0.5 * np.cos(np.pi * np.clip(t / max(a, 1e-6), 0, 1)), 1.0)
    dec = np.exp(-np.maximum(0, t - a) / tau) ** shape
    return att * dec


def fade_out(x, d=0.01):
    n = min(len(x), N(d))
    x = x.copy()
    x[-n:] *= np.linspace(1, 0, n) ** 2
    return x


def osc(freq, d, phase=0.0):
    """Sine with a frequency that may be an array (glide)."""
    f = np.broadcast_to(np.asarray(freq, dtype=float), (N(d),))
    return np.sin(2 * np.pi * np.cumsum(f) / SR + phase)


def glide(f0, f1, d, curve=3.0):
    k = np.linspace(0, 1, N(d))
    return f0 * (f1 / f0) ** (1 - (1 - k) ** curve)


def plus(*xs):
    """Sum sounds of different lengths."""
    n = max(len(x) for x in xs)
    y = np.zeros(n)
    for x in xs:
        y[: len(x)] += x
    return y


def norm(x, peak=1.0):
    m = np.max(np.abs(x)) + 1e-12
    return x * (peak / m)


# ---- the mix bus --------------------------------------------------------------------------------------
class Bus:
    def __init__(self, dur):
        self.L = np.zeros(N(dur))
        self.R = np.zeros(N(dur))

    def add(self, t0, x, gain_db=0.0, pan=0.0, width=0.0):
        """Place a mono (or stereo pair) sound at t0 seconds; equal-power pan -1..1; width adds a
        small inter-channel delay so the sound opens out a little."""
        g = db(gain_db)
        if isinstance(x, tuple):
            l, r = x
        else:
            pan = float(np.clip(pan, -1, 1))
            a = (pan + 1) * np.pi / 4
            l, r = x * np.cos(a), x * np.sin(a)
            if width > 0:
                dly = N(0.0004 + 0.0012 * width)
                r = np.concatenate([np.zeros(dly), r])[: len(r)] if pan <= 0 else r
                l = np.concatenate([np.zeros(dly), l])[: len(l)] if pan > 0 else l
        i0 = int(round(t0 * SR))
        if i0 < 0:
            l, r = l[-i0:], r[-i0:]
            i0 = 0
        n = min(len(l), len(self.L) - i0)
        if n <= 0:
            return
        self.L[i0 : i0 + n] += g * l[:n]
        self.R[i0 : i0 + n] += g * r[:n]


# ---- instruments ----------------------------------------------------------------------------------------
def pop(f0, d=0.12, rise=1.5, tau=0.035, click=0.25):
    """A bubble: a sine that pitches up as it opens, with a hint of a transient."""
    f = glide(f0 / rise, f0, d, curve=6)
    y = osc(f, d) * env_ad(d, 0.002, tau)
    y += click * bp(white(d), 3500, 1.5) * env_ad(d, 0.0005, 0.003)
    return fade_out(y)


def tick(f_body=1700, d=0.04, bright=1.0, tau=0.007):
    """A detent / a soft UI tick: a short filtered burst over a tiny resonant body."""
    y = bright * bp(white(d), 4200, 1.3) * env_ad(d, 0.0004, 0.0018)
    y += 0.55 * np.sin(2 * np.pi * f_body * T(d)) * env_ad(d, 0.0008, tau)
    y += 0.3 * np.sin(2 * np.pi * f_body * 0.42 * T(d)) * env_ad(d, 0.001, tau * 1.8)
    return fade_out(y)


def mouse_click(d=0.12, up=False):
    s = 1.08 if up else 1.0
    y = bp(white(d), 4600 * s, 1.6) * env_ad(d, 0.0003, 0.0016)
    y += 0.5 * np.sin(2 * np.pi * 2450 * s * T(d)) * env_ad(d, 0.0005, 0.006)
    y += 0.32 * np.sin(2 * np.pi * 3650 * s * T(d)) * env_ad(d, 0.0005, 0.004)
    y += 0.38 * np.sin(2 * np.pi * 390 * s * T(d)) * env_ad(d, 0.0008, 0.012)
    y += 0.3 * np.sin(2 * np.pi * 115 * T(d)) * env_ad(d, 0.0015, 0.016)
    return fade_out(y * (0.6 if up else 1.0))


def key_clack(weight=1.0, d=0.22, seed_shift=0.0):
    """A mechanical key bottoming out: a deep 'thock', the case 'clack', a crisp top click, and the
    spring's faint ping. weight scales the low end (a space bar is heavy, a letter is light)."""
    j = 1 + R.uniform(-0.05, 0.05) + seed_shift
    y = 0.9 * weight * np.sin(2 * np.pi * 175 * j * T(d)) * env_ad(d, 0.0015, 0.038)
    y += 0.55 * weight * np.sin(2 * np.pi * 330 * j * T(d)) * env_ad(d, 0.001, 0.028)
    y += 0.5 * bp(white(d), 1250 * j, 2.2) * env_ad(d, 0.0006, 0.014)
    y += 0.45 * bp(white(d), 3200 * j, 1.8) * env_ad(d, 0.0003, 0.005)
    y += 0.22 * bp(white(d), 6200, 2.0) * env_ad(d, 0.0002, 0.0022)
    y += 0.05 * np.sin(2 * np.pi * 3900 * j * T(d)) * env_ad(d, 0.002, 0.05)
    return fade_out(lp(y, 9000))


def thump(f0=62, d=0.5, tau=0.16, drop=1.6, sat=1.4):
    """Soft weight: a low sine that drops in pitch, lightly saturated so phones hear it too."""
    f = glide(f0 * drop, f0, d, curve=8)
    y = osc(f, d) * env_ad(d, 0.003, tau)
    y = np.tanh(sat * y) / np.tanh(sat)
    return fade_out(y)


def tap(body=1100, d=0.14, tau=0.028, bright=0.8, knock=0.45):
    """A hard, dry tap: a knuckle or a pen on a desk. A sharp transient, a short woody body that stops
    rather than rings, and a little low knock under it."""
    y = bright * bp(white(d), 3200, 1.1) * env_ad(d, 0.0003, 0.0014)
    y += 0.9 * np.sin(2 * np.pi * body * T(d)) * env_ad(d, 0.0006, tau)
    y += 0.3 * np.sin(2 * np.pi * body * 1.58 * T(d)) * env_ad(d, 0.0005, tau * 0.5)
    y += knock * osc(glide(body * 0.3, body * 0.18, d, 7), d) * env_ad(d, 0.001, 0.03)
    y = np.tanh(1.5 * y) / np.tanh(1.5)
    return fade_out(lp(y, 9000))


def knock(f0=150, d=0.32, tau=0.06, weight=1.0):
    """A punchy low-mid hit (a fist on a wooden table): a pitch-dropping body and a dull transient."""
    y = weight * osc(glide(f0 * 1.9, f0, d, 9), d) * env_ad(d, 0.0015, tau)
    y += 0.45 * osc(glide(f0 * 3.8, f0 * 2.2, d, 9), d) * env_ad(d, 0.001, tau * 0.4)
    y += 0.5 * lp(white(d), 1900) * env_ad(d, 0.0004, 0.006)
    return fade_out(np.tanh(1.7 * y) / np.tanh(1.7))


def crackle(d=0.4, n=14, density_tau=0.12, lo=2200, hi=7000, seed=None):
    """Percussive confetti: tiny dry noise bursts scattered in time and space. Returns a stereo pair."""
    rr = np.random.default_rng(seed) if seed is not None else R
    L = np.zeros(N(d) + N(0.05))
    Rr = np.zeros_like(L)
    for _ in range(n):
        t0 = min(d * 0.95, rr.exponential(density_tau))
        bd = 0.02
        f = np.exp(rr.uniform(np.log(lo), np.log(hi)))
        b = bp(white(bd), f, 2.5) * env_ad(bd, 0.0002, rr.uniform(0.0008, 0.0025))
        b *= rr.uniform(0.4, 1.0) * np.exp(-t0 / (d * 0.6))
        pn = rr.uniform(-0.8, 0.8)
        a = (pn + 1) * np.pi / 4
        i = N(t0)
        L[i : i + len(b)] += b * np.cos(a)
        Rr[i : i + len(b)] += b * np.sin(a)
    return L, Rr


def sparkle(d=0.45, n=16, fmin=3200, fmax=8800, density_tau=0.18, seed=None):
    """Glitter: tiny high blips scattered in time, thinning out. Returns a stereo pair. (Used only by the
    end card's glint, the one bright, shimmering sound kept from v1.)"""
    rr = np.random.default_rng(seed) if seed is not None else R
    L = np.zeros(N(d) + N(0.1))
    Rr = np.zeros_like(L)
    for _ in range(n):
        t0 = min(d * 0.95, rr.exponential(density_tau))
        f = np.exp(rr.uniform(np.log(fmin), np.log(fmax)))
        bd = 0.07
        b = np.sin(2 * np.pi * f * T(bd)) * env_ad(bd, 0.001, rr.uniform(0.012, 0.035))
        b *= rr.uniform(0.35, 1.0) * np.exp(-t0 / (d * 0.6))
        p = rr.uniform(-0.8, 0.8)
        a = (p + 1) * np.pi / 4
        i = N(t0)
        L[i : i + len(b)] += b * np.cos(a)
        Rr[i : i + len(b)] += b * np.sin(a)
    return L, Rr


def swoosh(d=0.18, f0=1200, f1=3200, tau=None, peak=0.5):
    """A small hand-placed air swish (looks, flips, little gestures)."""
    t = np.linspace(0, 1, N(d))
    e = np.sin(np.pi * np.clip(t / peak, 0, 1) * 0.5) ** 2 * np.where(t > peak, np.exp(-(t - peak) * 6), 1)
    x = pink(d)
    lo = tv_band(x, glide(f0, f1, d, 2))
    return fade_out(lo * e)


def tv_band(x, fc, q=1.4, bands=None):
    """A band-pass whose centre follows fc (array, Hz): the noise is split into fixed log-spaced bands
    and each sample weights the bands around fc. Smooth at any speed (no filter re-tuning clicks)."""
    if bands is None:
        bands = np.geomspace(160, 9000, 14)
    out = np.zeros_like(x)
    lf = np.log(np.clip(fc, 60, 12000))
    lb = np.log(bands)
    width = np.log(2) / q * 1.2
    wsum = np.zeros_like(x)
    for i, b in enumerate(bands):
        y = bp(x, b, 1.6)
        w = np.exp(-0.5 * ((lf - lb[i]) / width) ** 2)
        out += y * w
        wsum += w
    return out / (wsum + 1e-6)


# ---- reverb -------------------------------------------------------------------------------------------------
def make_ir(d=1.4, pre=0.012):
    """A small bright room, stereo-decorrelated: early reflections, then a band-wise decaying tail."""
    n = N(d)
    out = []
    for ch in range(2):
        rr = np.random.default_rng(100 + ch)
        tail = np.zeros(n)
        for (lo, hi, rt) in [(60, 300, 0.7), (300, 1200, 0.62), (1200, 4000, 0.45), (4000, 10000, 0.28)]:
            b = sos_filter(rr.standard_normal(n), 'bp', (lo, hi), 2)
            tail += b * np.exp(-np.arange(n) / SR / (rt / 6.9))
        tail *= np.clip(np.arange(n) / N(0.03), 0, 1)
        er = np.zeros(n)
        for k in range(9):
            er[N(pre + rr.uniform(0.004, 0.045))] += rr.uniform(0.2, 0.6) * rr.choice([-1, 1])
        ir = np.concatenate([np.zeros(N(pre)), (0.5 * er + 0.25 * tail / np.std(tail))])[:n]
        out.append(ir / np.sqrt(np.sum(ir ** 2)))
    return out


def make_dark_ir(d=1.4, seed=0):
    """A big dark space for the impact's tail: long, low, no early reflections to speak of."""
    n = N(d)
    out = []
    for ch in range(2):
        rr = np.random.default_rng(300 + seed + ch)
        x = rr.standard_normal(n)
        tail = bp(x, 520, 0.7) * np.exp(-np.arange(n) / SR / (0.95 / 6.9))
        tail += 0.35 * lp(x, 220, 2) * np.exp(-np.arange(n) / SR / (0.7 / 6.9))
        tail *= np.clip(np.arange(n) / N(0.02), 0, 1)
        out.append(tail / np.sqrt(np.sum(tail ** 2)))
    return out


def impact_hit(size=1.0, seed=0):
    """The impact frame's sound: the same family as the thumps and knocks, deeper and bigger, built like
    a film hit. Returns (pre, hit): pre is a breath in that ends exactly on the hit (place it at t minus
    its length); hit starts on the frame. Layers, front to back:
      crack  a 1.5 ms bright edge, so the hit is felt on the frame it lands
      punch  a fist: a low-mid that drops from 260 to 90 Hz in 40 ms
      sub    the weight: 118 Hz falling to 40 Hz, saturated so phone speakers still hear its harmonics
      body   a short band of low noise, the thud of mass
      whump  dark air pushed out by the hit
    The dark tail is a send (see make_dark_ir)."""
    rr = np.random.default_rng(700 + seed)
    # the breath in: noise whose band and level rise into the hit, a sub swelling under it, cut dead on
    # the frame (the silence-to-hit contrast is most of what makes it land)
    dp = 0.14 + 0.08 * size
    u = T(dp) / dp
    pre = tv_band(rr.standard_normal(N(dp)), 300 + 3200 * u ** 2.4, q=1.0)
    pre = norm(pre) * u ** 3.4
    pre += 0.55 * osc(glide(52, 96, dp, 1.5), dp) * u ** 4
    d = 0.7 + 0.9 * size
    crack = norm(hp(rr.standard_normal(N(d)), 2000) * env_ad(d, 0.0002, 0.0015))
    crack += 0.5 * norm(bp(rr.standard_normal(N(d)), 4300, 1.4) * env_ad(d, 0.0003, 0.004))
    punch = osc(glide(300, 96, d, 14), d) * env_ad(d, 0.0008, 0.045 + 0.02 * size)
    sub = osc(glide(124, 47, d, 6), d) * env_ad(d, 0.002, 0.08 + 0.1 * size)
    sub = np.tanh(2.8 * sub) / np.tanh(2.8)
    slam = norm(bp(rr.standard_normal(N(d)), 420, 0.9) * env_ad(d, 0.0006, 0.022))
    body = norm(bp(rr.standard_normal(N(d)), 190, 1.1) * env_ad(d, 0.001, 0.05))
    whump = norm(lp(rr.standard_normal(N(d)), 900) * env_ad(d, 0.003, 0.07 + 0.04 * size))
    y = 0.5 * crack + 1.0 * punch + 0.75 * sub + 0.55 * slam + 0.4 * body + 0.35 * whump
    y = hp(np.tanh(1.6 * y) / np.tanh(1.6), 32)
    # a little width on the air only: the low end stays centred
    wl = 0.18 * whump
    l = fade_out(y + wl, 0.03)
    r = fade_out(y - wl, 0.03)
    return pre, (l, r)


# ---- the score of effects ---------------------------------------------------------------------------------
def build(cues):
    film = cues['film']
    rate = cues['rate']
    tail = TAIL
    dry = Bus(film + tail)
    wet = Bus(film + tail)  # send to the room
    hit = Bus(film + tail)  # the impact hits: not ducked, their own dark space
    hitwet = Bus(film + tail)
    # the duck: everything else steps back for a hit, after its first transient has gone through
    duck = np.zeros(N(film + tail))
    CX = cues.get('w', 1920) / 2

    def place(t, x, g=0.0, pan=0.0, send=-14.0, width=0.0):
        dry.add(t, x, g, pan, width)
        if send is not None:
            wet.add(t, x, g + send, pan, width)

    cur = np.array(cues['cursor'])  # x, y, k at 240 Hz
    cam = np.array(cues['camera'])
    zoom = np.array(cues['zoom'])
    stage = np.array(cues['stage'])

    def at(arr, t):
        i = int(np.clip(round(t * rate), 0, len(arr) - 1))
        return arr[i]

    def panx(x):
        return float(np.clip((x - CX) / CX, -1, 1)) * 0.7

    def cursor_pan(t):
        return panx(at(cur, t)[0])

    # ---- motion-driven air: camera, buddy, zoom and stage --------------------------------------------
    film_n = N(film)
    tt = np.arange(film_n) / SR

    def resample(curve):
        src_t = np.arange(len(curve)) / rate
        return np.interp(tt, src_t, curve)

    def speed_of(xy):
        v = np.gradient(xy, axis=0) * rate
        return np.hypot(v[:, 0], v[:, 1]), v

    cam_speed, cam_v = speed_of(cam)
    cur_speed, cur_v = speed_of(cur[:, :2])
    # the screen-space speed of things in the zoom and the stage: log-rate of scale, times a size
    zoom_rate = np.abs(np.gradient(np.log(zoom))) * rate * 900
    stage_rate = np.abs(np.gradient(np.log(stage))) * rate * 900

    def air_layer(speed, vx, ref, gain, bright=1.0, seed=0, panning=None):
        s = resample(np.clip(speed / ref, 0, 1.6))
        s = lp(s, 18)  # smooth the envelope
        amp = np.clip(s, 0, None) ** 1.35
        fc = 260 + 3400 * np.clip(s, 0, 1.4) ** 1.2 * bright
        x = pink(film)
        y = tv_band(x, fc, q=1.2)
        # a breathy tonal edge, the "whistle" of air past something
        whistle = 0.12 * np.sin(2 * np.pi * np.cumsum(fc * 0.5) / SR) * amp
        y = (y * amp + whistle)
        p = resample(np.clip(vx / (ref * 1.2), -1, 1)) * 0.75 if panning is None else resample(panning)
        a = (p + 1) * np.pi / 4
        return y * np.cos(a), y * np.sin(a), gain

    # camera whips (pans move the world; the air moves the other way across the speakers)
    l, r, g = air_layer(cam_speed, -cam_v[:, 0], 5200, -6.5, bright=1.0)
    dry.add(0, (l, r), g)
    wet.add(0, (l, r), g - 16)
    # the buddy's flights: lighter, brighter, panned where it is
    l, r, g = air_layer(cur_speed, cur_v[:, 0], 5200, -10.5, bright=1.25, panning=np.clip((cur[:, 0] - CX) / CX, -1, 1) * 0.7)
    dry.add(0, (l, r), g)
    wet.add(0, (l, r), g - 14)
    # the dive through the 0, the pull back, the push past the Mac
    l, r, g = air_layer(zoom_rate, np.zeros_like(zoom_rate), 5200, -7.5, bright=0.8, panning=np.zeros_like(zoom_rate))
    dry.add(0, (l, r), g)
    l, r, g = air_layer(stage_rate, np.zeros_like(stage_rate), 2600, -9.0, bright=0.7, panning=np.zeros_like(stage_rate))
    dry.add(0, (l, r), g)
    wet.add(0, (l, r), g - 12)

    # the price wheel spinning: air from the rows' measured speed (rows/s x 140 px)
    if 'wheel' in cues:
        whl = np.array(cues['wheel'])
        wheel_speed = np.abs(np.gradient(whl)) * rate * 140
        l, r, g = air_layer(wheel_speed, np.zeros_like(wheel_speed), 6000, -9.5, bright=1.1, panning=np.zeros_like(wheel_speed))
        dry.add(0, (l, r), g)
        wet.add(0, (l, r), g - 16)

    # a barely-there room tone, so the silences are air, not nothing
    bed = lp(pink(film), 1600) * 0.02
    # no fade at either end: the reel loops, and the bed runs straight through the seam
    dry.add(0, bed * (1 + 0.3 * np.sin(2 * np.pi * 0.23 * tt)), -6, 0.0)

    # ---- the events ------------------------------------------------------------------------------------------
    # Hard, dry and percussive: taps, knocks, thumps and clicks. No bells, chords or ringing tones.
    TILE_X = [600, 836, 1110, 1350, 318, 1622, 470, 1480]
    TILE_BODY = [1150, 1400, 1300, 1550, 980, 1200, 900, 1280]
    for e in cues['events']:
        t = e['t']
        k = e['type']
        if k == 'open':
            # the first frame already sounds: an airy bloom with a little weight under it
            place(0, swoosh(0.7, 700, 3600, peak=0.22), -9, 0, -10, 0.6)
            place(0, thump(70, 0.45, 0.12, drop=1.3), -16, 0, None)
        elif k == 'tile':
            i = e['i']
            place(t + 0.18, tap(TILE_BODY[i], 0.1, 0.018, 0.6, 0.3), -25, panx(e.get('x', TILE_X[i])) * 1.2, -16)
        elif k == 'letter':
            i = e['i']
            place(t, tick(1400 + 90 * (i % 6), 0.04, 0.7, 0.006), -24, (i - 2.5) * 0.06, -16)
        elif k == 'denied':
            for j, f in enumerate([233.08, 207.65]):
                y = np.sin(2 * np.pi * f * T(0.2)) * env_ad(0.2, 0.002, 0.05)
                y += 0.4 * np.sin(2 * np.pi * f * 2.71 * T(0.2)) * env_ad(0.2, 0.001, 0.02)
                y += 0.3 * bp(white(0.2), 900, 2) * env_ad(0.2, 0.0005, 0.006)
                place(t + 0.012 + j * 0.075, fade_out(y), -15, (-1) ** j * 0.18, -14)
        elif k == 'rise':
            y = swoosh(0.75, 300, 2400, peak=0.6)
            place(max(0.0, t + 0.05), fade_out(y), -12, 0, -10)
        elif k == 'halo':
            p = cursor_pan(t + 0.1)
            place(t + 0.03, tap(1650, 0.14, 0.024, 1.0, 0.5), -14, p, -14)
            place(t + 0.03, knock(190, 0.25, 0.05, 0.7), -20, p, None)
            place(t + 0.04, crackle(0.22, 6, 0.06), -24, p, -16)
        elif k == 'look':
            d = e['dir']
            f0, f1 = {-1: (1500, 2400), 1: (2200, 4200), 0: (1800, 2600)}[d]
            place(t, swoosh(0.12, f0, f1, peak=0.3), -19, 0.3 * d, -16)
            place(t + 0.05, tick(1900 + 400 * d, 0.03, 0.4, 0.004), -27, 0.3 * d, None)
        elif k == 'dot':
            i = e['i']
            place(t, tap([950, 1150, 1350][i], 0.1, 0.016, 0.5, 0.25), -21, cursor_pan(t) + 0.08 * (i - 1), -18)
        elif k == 'busy':
            d = e['until'] - t
            place(t, crackle(d, int(d * 14), d * 2.0, 3000, 8000), -33, 0, -18)
        elif k == 'word':
            place(t, tap(1050 - 120 * e['i'], 0.14, 0.03, 0.6, 0.5), -21, 0, -14)
            place(t - 0.03, swoosh(0.2, 1200, 2800, peak=0.4), -27, 0, None)
        elif k == 'capWord':
            place(t, tap(980 - 60 * e['i'], 0.12, 0.026, 0.5, 0.45), -24, (e['i'] - 1.5) * 0.12, -14)
        elif k == 'click':
            p = cursor_pan(t)
            place(t - 0.004, mouse_click(), -12, p, -18)
            place(t + 0.072, mouse_click(up=True), -14, p, -18)
        elif k == 'toggle':
            p = cursor_pan(t)
            y = osc(glide(520, 940, 0.12, 4), 0.12) * env_ad(0.12, 0.003, 0.03)
            place(t + 0.02, y, -21, p, -14)
            place(t + 0.11, tap(1250, 0.1, 0.02, 0.7, 0.3), -20, p, -16)
            place(t + 0.02, thump(140, 0.15, 0.03, drop=1.2), -21, p, None)
        elif k == 'toggleOff':
            p = cursor_pan(t)
            y = osc(glide(900, 470, 0.12, 4), 0.12) * env_ad(0.12, 0.003, 0.03)
            place(t + 0.02, y, -21, p, -14)
            place(t + 0.1, knock(140, 0.25, 0.045, 0.8), -17, p, None)
        elif k == 'type':
            heavy = 1.4 if e['ch'] == ' ' else 0.75
            place(t, key_clack(heavy, 0.12), -17 + R.uniform(-1.5, 1.0), cursor_pan(t) - 0.1, -18)
        elif k == 'grab':
            p = cursor_pan(t)
            place(t - 0.004, mouse_click(), -13, p, -18)
            place(t + 0.01, swoosh(0.22, 800, 2200, peak=0.5), -20, p, None)
        elif k == 'drop':
            p = cursor_pan(t)
            place(t, mouse_click(up=True), -14, p, -18)
            y = osc(glide(340, 150, 0.22, 2), 0.22) * env_ad(0.22, 0.003, 0.06)
            place(t + 0.02, y, -17, p, -12)
            place(t + 0.02, thump(95, 0.3, 0.07, drop=1.4), -17, p, None)
            place(t + 0.1, tap(900, 0.12, 0.025, 0.5, 0.5), -21, p, -16)
        elif k == 'bar':
            i = e['i']
            place(t, tap(720 + 140 * i, 0.1, 0.02, 0.5, 0.3), -25, (i - 2) * 0.12, -16)
        elif k == 'scribble':
            d = e['dur']
            x = white(d + 0.05)
            grain = lp(np.abs(R.standard_normal(len(x))), 70)
            grain = grain / (np.max(grain) + 1e-9)
            y = bp(x, 2600, 1.2) * (0.35 + 0.65 * grain)
            y *= np.sin(np.pi * np.clip(np.arange(len(x)) / N(d), 0, 1)) ** 0.6
            place(t, fade_out(lp(y, 7000)), -19, cursor_pan(t + d / 2), -14)
        elif k == 'celebrate':
            if e['big']:
                continue  # the $0 has its own, bigger payoff
            p = cursor_pan(t)
            place(t, crackle(0.35, 12, 0.09), -17, p, -14)
            place(t + 0.005, tap(1300, 0.12, 0.022, 0.9, 0.5), -17, p, -16)
            place(t, knock(165, 0.25, 0.05, 0.8), -21, p, None)
        elif k == 'captionOut':
            place(t, swoosh(0.22, 1800, 3400, peak=0.35), -26, 0, None)
        elif k == 'detent':
            i = e['i']
            big = i == 3
            place(t, tick(1550 + 60 * i, 0.06, 1.0, 0.009 if not big else 0.014), -14 if not big else -12, 0.05, -16)
            place(t, thump(160 + 10 * i, 0.12, 0.025, drop=1.1, sat=1.0), -24, 0, None)
            place(t - 0.12, swoosh(0.2, 900 + 150 * i, 2400 + 200 * i, peak=0.55), -21, 0.05, -14)
        elif k == 'spinTick':
            # a ratchet click per row crossing the centre: quicker and brighter as the wheel speeds up
            v = abs(e['v'])
            place(t, tick(1150 + 12 * min(v, 70), 0.04, 0.9, 0.005), -18 + min(3.5, v / 20), 0.08, -18)
        elif k == 'spinUp':
            pass  # the wheel's air layer carries it
        elif k == 'roll':
            i, n = e['i'], e['n']
            u = i / max(1, n - 1)
            if e['v'] == 0:
                continue
            place(t, tick(1300 * (1 + 0.55 * u), 0.04, 0.9, 0.006), -17 - 3 * (1 - u), 0.13, -16)
        elif k == 'zero':
            p = 0.13
            # the payoff: a hard hit with real weight: a knock, a low thump, a crack on top, and confetti
            place(t, knock(118, 0.45, 0.09, 1.0), -9, p, -16)
            place(t, thump(54, 0.8, 0.2, drop=1.6, sat=1.6), -10, 0, None)
            place(t - 0.002, tap(1700, 0.14, 0.022, 1.0, 0.4), -13, p, -14)
            puff = lp(pink(0.45), 2200) * env_ad(0.45, 0.003, 0.08)
            place(t, puff, -19, p, -10, 0.8)
            place(t + 0.02, crackle(0.6, 26, 0.16), -14, p, -12)
        elif k == 'dive':
            d = e['dur']
            # a warp: noise and a tone that rise exponentially with the zoom, released as we pass through
            u = T(d) / d
            amp = np.exp(4 * (u - 1)) * np.clip(u / 0.1, 0, 1)
            y = tv_band(pink(d), 300 * (24 ** u), q=1.3) * amp
            y += 0.25 * osc(D4 * (8 ** u), d) * amp
            place(t, fade_out(y, 0.004), -9, 0.1, -10, 0.6)
            rel = lp(pink(0.7), 2600) * env_ad(0.7, 0.002, 0.18)
            place(t + d - 0.01, rel, -14, 0, -6, 0.8)
            place(t + d - 0.01, thump(52, 0.6, 0.18, drop=1.8), -13, 0, None)
        elif k == 'cardUp':
            place(t, swoosh(0.24, 600, 2000, peak=0.5), -20, 0, None)
            place(t + 0.12, knock(170, 0.22, 0.04, 0.6), -24, 0, -18)
        elif k == 'arcDrop':
            i = e['i']
            place(t + 0.03, tap([1300, 1020, 780][i], 0.12, 0.024, 0.7, 0.5), -17, 0.0, -14)
            if i == 2:
                place(t + 0.08, thump(90, 0.3, 0.06, drop=1.3), -20, 0, None)
        elif k == 'slash':
            place(t, swoosh(0.16, 2000, 5200, peak=0.6), -20, -0.15, None)
            place(t + 0.12, tap(2100, 0.1, 0.014, 1.0, 0.2), -18, -0.15, -16)
        elif k == 'bubble':
            side = e['side']
            p = 0.3 * side
            place(t - 0.02, swoosh(0.16, 900, 2400, peak=0.4), -24, p, None)
            place(t + 0.04, tap(1100 if side > 0 else 880, 0.12, 0.024, 0.7, 0.45), -19, p, -14)
        elif k == 'line':
            place(t, tick(1700 + 120 * e['i'], 0.04, 0.4, 0.005), -26, -0.2, -16)
        elif k == 'check':
            place(t, tick(2600, 0.05, 0.5, 0.01), -21, -0.1, -12)
        elif k == 'pullBack':
            # carried by the stage's own air, plus the laptop settling
            place(t + e['dur'] - 0.05, thump(80, 0.35, 0.08, drop=1.2), -19, 0, -16)
            place(t + e['dur'] - 0.05, knock(130, 0.25, 0.05, 0.6), -24, 0, None)
        elif k == 'cloudUp':
            place(t, swoosh(0.3, 500, 1700, peak=0.5), -21, 0.45, None)
            place(t + 0.14, knock(200, 0.2, 0.035, 0.5), -25, 0.45, -18)
        elif k == 'snip':
            # scissors: two short hard bites 24 ms apart, and the cut line springing back
            for j, b in enumerate([2700, 3200]):
                place(t + j * 0.024, tap(b, 0.07, 0.008, 1.0, 0.15), -14 - 2 * j, 0.35, -18)
            place(t + 0.03, swoosh(0.18, 2400, 900, peak=0.2), -22, 0.35, None)
        elif k == 'cloudAway':
            d = max(0.3, e['dur'])
            place(t, swoosh(d, 1600, 500, peak=0.3), -24, 0.55, -14)
        elif k == 'watcher':
            place(t, swoosh(0.3, 400, 1400, peak=0.5), -22, 0, None)
            place(t + 0.12, knock(95, 0.3, 0.07, 0.6), -22, 0, -18)
        elif k == 'chipUp':
            i = e['i']
            place(t + 0.04, tap([1050, 1200, 1350, 1500][i], 0.1, 0.02, 0.6, 0.3), -22, [-0.35, -0.12, 0.12, 0.35][i], -16)
            place(t, swoosh(0.2, 800, 2600, peak=0.5), -28, [-0.35, -0.12, 0.12, 0.35][i], None)
        elif k == 'dome':
            # the shield snaps up: a low thump, a rising push of air, a hard edge
            place(t, thump(74, 0.5, 0.12, drop=1.5), -14, 0, None)
            place(t - 0.05, swoosh(0.3, 300, 1500, peak=0.6), -18, 0, -14, 0.6)
            place(t + 0.05, knock(160, 0.25, 0.04, 0.6), -20, 0, -16)
        elif k == 'bounce':
            p = panx(e['x'])
            place(t, tap(1500 + 110 * e['i'], 0.12, 0.018, 1.0, 0.6), -15, p, -16)
            place(t, knock(210, 0.18, 0.03, 0.5), -23, p, None)
        elif k == 'catch':
            d = 0.28
            u = T(d) / d
            y = tv_band(pink(d), 3000 * (0.15 ** u), q=1.2) * (u ** 2.2)
            place(t, fade_out(y, 0.004), -14, 0, -12)
            place(t + d, thump(120, 0.2, 0.04, drop=1.3), -19, 0, None)
            place(t + d, tap(800, 0.1, 0.022, 0.5, 0.5), -22, 0, None)
        elif k == 'blink':
            place(t + 0.08, tap(1900, 0.06, 0.01, 0.6, 0.1), -27, 0, None)
        elif k == 'lockUp':
            place(t, swoosh(0.25, 500, 1800, peak=0.45), -19, 0, None)
            place(t + 0.08, thump(110, 0.3, 0.07, drop=1.2), -23, 0, None)
        elif k == 'lock':
            # the latch: two metal transients 28 ms apart over a body thunk
            def metal(scale):
                d = 0.25
                y = np.zeros(N(d))
                for f, a, tau in [(2150, 1.0, 0.03), (3420, 0.7, 0.022), (5120, 0.45, 0.016), (7650, 0.25, 0.01)]:
                    y += a * np.sin(2 * np.pi * f * scale * T(d)) * env_ad(d, 0.0003, tau)
                y += 0.6 * bp(white(d), 4000, 1.2) * env_ad(d, 0.0002, 0.002)
                return fade_out(y)
            place(t - 0.01, metal(1.0), -16, 0, -12)
            place(t + 0.018, metal(0.92), -14, 0, -12)
            place(t + 0.018, knock(150, 0.3, 0.06, 1.0), -12, 0, -18)
            place(t + 0.018, thump(55, 0.6, 0.15, drop=1.5), -15, 0, None)
            place(t + 0.03, crackle(0.4, 12, 0.1), -20, 0, -14)
        elif k == 'unlock':
            place(t + 0.02, tap(2400, 0.08, 0.012, 1.0, 0.2), -18, 0, -16)
        elif k == 'launch':
            # the launch: a rising whirl over the flight's own air
            d = e['dur']
            u = T(d) / d
            whirl = tv_band(pink(d), 700 + 3000 * np.sin(np.pi * u) ** 1.5, q=1.6)
            whirl *= np.sin(np.pi * u) ** 1.4 * (1 + 0.45 * np.sin(2 * np.pi * 3.2 * u))
            l = whirl * (0.6 + 0.4 * np.cos(np.pi * u))
            r = whirl * (0.6 + 0.4 * np.sin(np.pi * u))
            place(t + 0.02, (l, r), -12, 0, -12)
        elif k == 'land':
            # the arrival, the weight of the mark: a big key thock, a low bloom, a puff of air
            place(t - 0.003, key_clack(1.8, 0.3), -9, -0.3, -12)
            place(t, thump(48, 1.1, 0.3, drop=1.7, sat=1.6), -9, 0, None)
            puff = lp(pink(0.5), 1800) * env_ad(0.5, 0.004, 0.09)
            place(t, puff, -19, -0.2, -10, 0.8)
        elif k == 'key':
            i = e['i']
            p = -0.35 + i * 0.16
            place(t - 0.002, key_clack(1.0 + 0.15 * i, 0.2, seed_shift=0.02 * i), -10, p, -14)
            place(t, knock(170 + 12 * i, 0.2, 0.035, 0.6), -22, p, None)
            if e['last']:
                place(t + 0.02, thump(62, 1.0, 0.26, drop=1.4, sat=1.5), -13, 0, None)
                place(t + 0.02, knock(120, 0.4, 0.08, 1.0), -16, 0, -16)
                place(t + 0.03, crackle(0.5, 16, 0.12), -21, 0.1, -14)
        elif k == 'tagWord':
            i = e['i']
            place(t, tap(950 + 60 * i, 0.1, 0.022, 0.4, 0.35), -27, (i - 1.5) * 0.15, -14)
        elif k == 'glint':
            # the glare across the mark: v1's rising shimmer, two sines gliding up and panning left to
            # right with the glare, then a little glitter
            d = 0.8
            u = T(d) / d
            f = 2600 * (3.2 ** u)
            y = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * u) ** 2
            y += 0.6 * np.sin(2 * np.pi * np.cumsum(f * 1.5) / SR) * np.sin(np.pi * u) ** 3
            l = y * np.cos((u * 1.4 - 0.7 + 1) * np.pi / 4)
            r = y * np.sin((u * 1.4 - 0.7 + 1) * np.pi / 4)
            place(t, (l, r), -31, 0, -6)
            place(t + 0.1, sparkle(0.7, 14, 5000, 9600, 0.25, seed=1298), -26, 0.1, -8)
        elif k == 'triad':
            # Local. Private. Offline. each lands on a hard hit, the last the heaviest
            i = e['i']
            p = [-0.28, 0.0, 0.28][i]
            place(t, knock(150 - 8 * i, 0.32, 0.06 + 0.01 * i, 1.0), -12 + i, p, -16)
            place(t, tap(1350 + 120 * i, 0.12, 0.02, 1.0, 0.5), -15, p, -16)
            place(t, thump(64 - 4 * i, 0.5 + 0.2 * i, 0.12 + 0.04 * i, drop=1.5, sat=1.5), -16 + 2 * i, 0, None)
            if i == 2:
                place(t + 0.02, crackle(0.4, 12, 0.1), -22, 0.2, -14)
        elif k == 'impact':
            size = e['size']
            pre, (l, r) = impact_hit(size, seed=int(t * 100))
            g = -9.5 + 10 * np.log10(size)
            hit.add(t - len(pre) / SR, pre, g - 8, 0, 0.5)
            hit.add(t, (l, r), g)
            hitwet.add(t, (l, r), g - 13)
            # the duck: a small dip as it breathes in, then (after 12 ms, so the scene's own transient
            # stays) everything else drops ~7 dB and comes back over ~0.4 s
            n = len(duck)
            i0 = int((t - len(pre) / SR) * SR)
            i1 = int(t * SR)
            if i1 > i0:
                ramp = np.linspace(0, 1, i1 - i0) ** 2
                duck[max(0, i0) : i1] = np.minimum(duck[max(0, i0) : i1], -2.5 * size * ramp[-(i1 - max(0, i0)) :])
            j0 = i1 + N(0.012)
            m = min(n - j0, N(0.9))
            if m > 0:
                k_ = np.arange(m) / SR
                env = -6.0 * size * np.minimum(1, k_ / 0.006) * np.exp(-np.maximum(0, k_ - 0.006) / 0.14)
                duck[i1:j0] = np.minimum(duck[i1:j0], -2.5 * size)
                duck[j0 : j0 + m] = np.minimum(duck[j0 : j0 + m], env)
        elif k == 'loopOut':
            # the seam: the end card is pulled away and the first frame rushes back in. A breath in that
            # rises to the cut; the reel's first sound answers it on the other side of the loop
            d = e['dur'] + 0.06
            u = T(d) / d
            y = tv_band(pink(d), 500 + 5200 * u ** 2.2, q=1.1) * u ** 2.6
            y += 0.4 * osc(glide(60, 130, d, 1.4), d) * u ** 3.5
            l = y * (0.75 + 0.25 * np.cos(np.pi * u))
            r = y * (0.75 + 0.25 * np.sin(np.pi * u))
            place(t - 0.06, (l, r), -15, 0, -14)
    return dry, wet, hit, hitwet, duck


# ---- master ---------------------------------------------------------------------------------------------------
def master(dry, wet, hit, hitwet, duck, film):
    irL, irR = make_ir()
    L = dry.L + signal.fftconvolve(wet.L, irL)[: len(dry.L)] * 1.0
    Rr = dry.R + signal.fftconvolve(wet.R, irR)[: len(dry.R)] * 1.0
    g = db(lp(duck, 60))  # smooth the duck a little so it never clicks
    L *= g
    Rr *= g
    dL, dR = make_dark_ir()
    L += hit.L + 0.8 * signal.fftconvolve(hitwet.L, dL)[: len(L)]
    Rr += hit.R + 0.8 * signal.fftconvolve(hitwet.R, dR)[: len(Rr)]
    x = np.stack([L, Rr], 1)
    x = hp(x.T, 28, 2).T
    # the reel loops: whatever rings on past the last frame wraps round onto the start
    n = N(film)
    tail = x[n:]
    x = x[:n].copy()
    x[: len(tail)] += tail[: n]
    # gentle glue: a slow RMS compressor, 2:1 above -22 dBFS
    lvl = np.sqrt(np.maximum(lp(np.mean(x ** 2, 1), 12), 0) + 1e-12)
    over = np.maximum(0, 20 * np.log10(lvl + 1e-12) + 22)
    g = db(-over * 0.5)
    x = x * g[:, None]
    # loudness to LUFS, then a look-ahead peak limiter at CEILING dBTP (4x oversampled check); the
    # limiter takes a little loudness off, so measure again and repeat once
    from scipy.ndimage import minimum_filter1d, uniform_filter1d
    import pyloudnorm as pyln
    meter = pyln.Meter(SR)
    ceiling = db(CEILING)

    def limit(x):
        for _ in range(3):
            up = signal.resample_poly(x, 4, 1, axis=0)
            peak = np.max(np.abs(up), 1).reshape(-1, 4).max(1)[: len(x)]
            need = np.minimum(1, ceiling / (peak + 1e-12))
            # look-ahead: hold the needed gain from 3 ms before each peak, ease in, release over 80 ms
            need = minimum_filter1d(need, N(0.006))
            need = uniform_filter1d(need, N(0.003))
            a = np.exp(-1 / (SR * 0.08))
            red = 1 - need
            red = np.maximum(red, signal.lfilter([1 - a], [1, -a], red))
            x = x * (1 - red)[:, None]
        return x

    for _ in range(3):
        x = limit(x * db(LUFS - meter.integrated_loudness(x)))
        if abs(meter.integrated_loudness(x) - LUFS) < 0.15:
            break
    n = len(x)
    x[-N(0.002):] *= np.linspace(1, 0, N(0.002))[:, None]
    x[: N(0.002)] *= np.linspace(0, 1, N(0.002))[:, None]
    return x


def main():
    cues = json.load(open(os.path.join(HERE, 'cues.json')))
    dry, wet, hit, hitwet, duck = build(cues)
    x = master(dry, wet, hit, hitwet, duck, cues['film'])
    out = os.path.join(HERE, 'teaser-sfx.wav')
    sf.write(out, x, SR, subtype='PCM_24')
    try:
        import pyloudnorm as pyln
        print('wrote', out, '%.2f s' % (len(x) / SR), 'LUFS %.1f' % pyln.Meter(SR).integrated_loudness(x),
              'peak dBFS %.2f' % (20 * np.log10(np.max(np.abs(x)) + 1e-12)))
    except Exception:
        print('wrote', out)


if __name__ == '__main__':
    main()
