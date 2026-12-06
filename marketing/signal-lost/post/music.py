"""Signal Lost: the score. A hybrid action cue written to the cut -> audio/music.wav (50.42 s, 48 kHz stereo).

133 1/3 BPM in D minor, on a grid that puts the logo's reveal, the tunnel exit (37.2 s), the express bursting out
of the tunnel (44.4 s) and "Offline." (46.2 s) on downbeats: bar n = 4.8 + 1.8 n s. Times are on the edit clock,
whose 0 is s00's first frame (the film starts 1.375 s before it, on the ident; post/remix.py holds the score silent
through that). The music tells the story with the picture:

  0.0   the station: a low drone under the passing train
  3.0   the train has gone and the screen says Clack: a reveal hit (bar -1), then a tick and a riser under the push
  4.8   the titles: the groove, a hit as each line lands ("It answers." "And points." "Anywhere.")
  8.4   in the carriage: back to a tick, a pulse and the ostinato, creeping up
  12.58 into the tunnel: a braam and a boom
  13.25 the Wi-Fi dies (the insert): the whole score tape-stops into silence. Signal lost.
  14.0  stranded: a low drone, nothing else
  16.05 control+option: Clack wakes, on device. A heartbeat pulse and a muted pluck
  19.2  Clack answers: warm chords lift (Bb F Gm Dm Bb C), kept low under the voices
  30.0  dictation: the tick comes back, quiet urgency
  33.6  the train moves: two bars of build (toms, the ostinato opening, a riser) and a breath
  37.2  out of the tunnel: the drop. Drums, a 3-3-3-3-2-2 ostinato, stabs, a rising line
  39.0  a hit under the titles: "No Wi-Fi." "No cloud." "...your Mac." and "Free." "Private." on beats 1 and 2
        of the last bar
  43.5  the cut outside (beat 3): the groove drops out; a snare roll, a riser and a reversed cymbal over the rain
  44.4  the express bursts out of the tunnel: the drop again, on D, for the one bar it takes to cross the frame
  46.2  "Offline.": a last hit as the letters punch out of the black; it rings out over a low D-A drone that holds
        through the black and swells (the filter opening, a reversed cymbal, the clack's chord reversed) into
  48.45 the cursor clacking into the wordmark: the last hit, the drone's open fifth resolving to D major, ringing out

Every sound is synthesised here (band-limited additive oscillators, membrane drums, convolution reverb).
"""
import os
import numpy as np
import soundfile as sf

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "audio")
SR, DUR = 48000, 1210 / 24
N = int(SR * DUR)
BEAT = 0.45
S16 = BEAT / 4
def bar(n): return 4.8 + 1.8 * n
rng = np.random.default_rng(77)

def db(x): return 10 ** (x / 20)
def hz(m): return 440.0 * 2 ** ((m - 69) / 12)
NOTE = {n: i for i, n in enumerate(["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"])}
def m(name, octave): return 12 * (octave + 1) + NOTE[name]


# ------------------------------------------------------------------ dsp
def spectrum_filter(x, lo=None, hi=None, order=2, peak=None):
    n = x.shape[0]
    X = np.fft.rfft(x, axis=0)
    f = np.fft.rfftfreq(n, 1 / SR); f[0] = 1e-3
    H = np.ones_like(f)
    if lo: H *= 1 / np.sqrt(1 + (lo / f) ** (2 * order))
    if hi: H *= 1 / np.sqrt(1 + (f / hi) ** (2 * order))
    if peak:                                          # (centre, gain dB, width octaves)
        c, g, w = peak
        H *= 1 + (db(g) - 1) * np.exp(-0.5 * (np.log2(f / c) / w) ** 2)
    if x.ndim == 2: H = H[:, None]
    return np.fft.irfft(X * H, n=n, axis=0).astype(np.float32)


def reverb(x, decay=2.5, hi=5000, predelay=0.02, seed=3):
    """Wet-only convolution reverb, stereo-decorrelated."""
    n_ir = int(SR * decay * 1.5)
    tt = np.arange(n_ir) / SR
    g = np.random.default_rng(seed)
    ir = g.standard_normal((n_ir, 2)).astype(np.float32) * np.exp(-6.9 * tt / decay)[:, None]
    ir = spectrum_filter(ir, lo=150, hi=hi, order=1)
    ir = np.concatenate([np.zeros((int(SR * predelay), 2), np.float32), ir])
    ir /= np.sqrt(np.sum(ir ** 2, axis=0, keepdims=True))
    xs = x if x.ndim == 2 else np.stack([x, x], 1)
    L = xs.shape[0] + ir.shape[0] - 1
    nf = 1 << (L - 1).bit_length()
    y = np.fft.irfft(np.fft.rfft(xs, nf, axis=0) * np.fft.rfft(ir, nf, axis=0), nf, axis=0)[:xs.shape[0]]
    return y.astype(np.float32)


def place(bus, clip, at, gain_db=0.0, pan=0.0):
    i = int(round(at * SR))
    if clip.ndim == 1:
        clip = np.stack([clip * np.sqrt(1 - pan), clip * np.sqrt(1 + pan)], 1)
    j0, j1 = max(i, 0), min(i + clip.shape[0], bus.shape[0])
    if j1 > j0: bus[j0:j1] += clip[j0 - i:j1 - i] * db(gain_db)


def env_adsr(n, a=0.005, d=0.1, s=0.6, r=0.1, hold=None):
    """Attack/decay/sustain then release over the last r seconds (hold = note length before release)."""
    t = np.arange(n) / SR
    hold = (n / SR - r) if hold is None else hold
    e = np.where(t < a, t / max(a, 1e-4), s + (1 - s) * np.exp(-(t - a) / max(d, 1e-4)))
    rel = np.clip(1 - (t - hold) / max(r, 1e-4), 0, 1)
    return (e * np.where(t > hold, rel, 1)).astype(np.float32)


def osc(freq, n, fc, kind="saw", order=2, detune_cents=0.0, phase=None, fmax=16000):
    """Band-limited additive oscillator with a time-varying low-pass (fc: scalar or array of length n)."""
    f0 = freq * 2 ** (detune_cents / 1200)
    t = np.arange(n) / SR
    fc = np.broadcast_to(np.asarray(fc, np.float32), (n,))
    K = min(int(min(fmax, 3.5 * float(fc.max())) / f0), 160)
    out = np.zeros(n, np.float32)
    ph0 = rng.uniform(0, 2 * np.pi) if phase is None else phase
    for k in range(1, max(K, 1) + 1):
        if kind == "square" and k % 2 == 0: continue
        if kind == "tri" and k % 2 == 0: continue
        a = (1.0 / k) if kind != "tri" else (1.0 / (k * k))
        g = a / np.sqrt(1 + (k * f0 / fc) ** (2 * order))
        out += g * np.sin(2 * np.pi * k * f0 * t + ph0 * k)
    return out


def unison(freq, n, fc, voices=3, spread=10.0, kind="saw", width=0.8):
    """Detuned stack, spread across the stereo field."""
    L = np.zeros(n, np.float32); R = np.zeros(n, np.float32)
    for v in range(voices):
        d = (v - (voices - 1) / 2) / max((voices - 1) / 2, 1) * spread
        p = (v - (voices - 1) / 2) / max((voices - 1) / 2, 1) * width
        s = osc(freq, n, fc, kind=kind, detune_cents=d)
        L += s * np.sqrt((1 - p) / 2); R += s * np.sqrt((1 + p) / 2)
    return np.stack([L, R], 1) / voices


# ------------------------------------------------------------------ instruments
def kick(gain=1.0):
    n = int(SR * 0.6); t = np.arange(n) / SR
    f = 45 + 110 * np.exp(-t / 0.035)
    body = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.22)
    click = rng.standard_normal(n) * np.exp(-t / 0.003) * 0.3
    return ((body + click) * gain).astype(np.float32)


def taiko(pitch=1.0):
    n = int(SR * 1.2); t = np.arange(n) / SR
    f = (58 + 70 * np.exp(-t / 0.05)) * pitch
    body = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.35)
    skin = spectrum_filter(rng.standard_normal(n).astype(np.float32), 120, 900) * np.exp(-t / 0.08) * 0.5
    return np.tanh(1.6 * (body + skin)).astype(np.float32)


def tom(pitch=1.0):
    n = int(SR * 0.7); t = np.arange(n) / SR
    f = (95 + 60 * np.exp(-t / 0.04)) * pitch
    body = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.18)
    skin = spectrum_filter(rng.standard_normal(n).astype(np.float32), 200, 2500) * np.exp(-t / 0.03) * 0.35
    return (body + skin).astype(np.float32)


def snare():
    n = int(SR * 0.5); t = np.arange(n) / SR
    tone = np.sin(2 * np.pi * 185 * t) * np.exp(-t / 0.05) * 0.6
    nz = spectrum_filter(rng.standard_normal(n).astype(np.float32), 900, 7500) * np.exp(-t / 0.11)
    return (tone + nz * 0.9).astype(np.float32)


def hat(open_=False):
    n = int(SR * (0.25 if open_ else 0.06)); t = np.arange(n) / SR
    nz = spectrum_filter(rng.standard_normal(n).astype(np.float32), 7000, 15000)
    return (nz * np.exp(-t / (0.08 if open_ else 0.014))).astype(np.float32)


def boom(dur=3.0):
    """Trailer impact: a sub drop with a cracked transient."""
    n = int(SR * dur); t = np.arange(n) / SR
    f = 30 + 90 * np.exp(-t / 0.09)
    sub = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.9)
    crack = spectrum_filter(rng.standard_normal(n).astype(np.float32), 300, 6000) * np.exp(-t / 0.05)
    return np.tanh(1.4 * (sub + 0.5 * crack)).astype(np.float32)


def braam(notes, dur=2.6, peak_fc=1800, attack=0.05, release=1.2):
    """The brassy low cluster of a trailer hit: detuned saws through an opening-closing filter, saturated."""
    n = int(SR * dur); t = np.arange(n) / SR
    fc = 160 + (peak_fc - 160) * (1 - np.exp(-t / 0.06)) * np.exp(-t / 0.9)
    out = np.zeros((n, 2), np.float32)
    for mm in notes:
        out += unison(hz(mm), n, fc, voices=5, spread=14)
    e = env_adsr(n, a=attack, d=0.8, s=0.55, r=release)
    out = np.tanh(2.2 * out * e[:, None]) * 0.6
    return spectrum_filter(out, lo=28, peak=(650, 5, 0.7))


def bass_note(mm, length, fc, accent=1.0):
    n = int(SR * (length + 0.06))
    fce = fc * (0.55 + 0.9 * accent * np.exp(-np.arange(n) / SR / 0.05))
    s = osc(hz(mm), n, fce, kind="saw") * 0.7 + osc(hz(mm - 12), n, fc * 0.6, kind="square") * 0.5
    return (np.tanh(1.5 * s) * env_adsr(n, a=0.003, d=0.08, s=0.55, r=0.05, hold=length) * accent).astype(np.float32)


def stac_note(mm, length, fc, accent=1.0):
    """Staccato 'strings' ostinato voice."""
    n = int(SR * (length + 0.08))
    return unison(hz(mm), n, fc * (0.6 + 0.6 * accent), voices=3, spread=9, width=0.6) * \
        (env_adsr(n, a=0.004, d=0.06, s=0.35, r=0.06, hold=length * 0.7) * accent)[:, None]


def pluck(mm, fc=2200):
    n = int(SR * 0.9); t = np.arange(n) / SR
    s = osc(hz(mm), n, 300 + fc * np.exp(-t / 0.08), kind="tri") * np.exp(-t / 0.35)
    return s.astype(np.float32)


def pad(chord, dur, fc=1100, attack=0.9):
    n = int(SR * (dur + 1.2))
    out = np.zeros((n, 2), np.float32)
    for mm in chord:
        out += unison(hz(mm), n, fc, voices=3, spread=12, width=0.9)
    return out * env_adsr(n, a=attack, d=1.0, s=0.9, r=1.2, hold=dur)[:, None] / len(chord)


def riser(dur):
    n = int(SR * dur); t = np.arange(n) / SR; u = t / dur
    nz = rng.standard_normal((n, 2)).astype(np.float32)
    out = np.zeros((n, 2), np.float32)
    segs = 16
    for i in range(segs):                         # band-pass sweeping upward, crossfaded in segments
        c = 250 * (40 ** (i / (segs - 1)))
        band = spectrum_filter(nz, c / 1.6, c * 1.6)
        w = np.clip(1 - np.abs(u * (segs - 1) - i), 0, 1)
        out += band * w[:, None]
    f = 110 * 2 ** (3 * u ** 1.6)                 # and a pitch climbing three octaves
    tone = np.sin(2 * np.pi * np.cumsum(f) / SR) * 0.35
    out += np.stack([tone, tone], 1)
    return (out * (u ** 2.2)[:, None]).astype(np.float32)




def revcym(dur):
    """A reversed cymbal: bright noise swelling into the next downbeat."""
    n = int(SR * dur); u = np.arange(n) / n
    nz = spectrum_filter(rng.standard_normal((n, 2)).astype(np.float32), 2500, 14000)
    return (nz * (u ** 3)[:, None]).astype(np.float32)


# ------------------------------------------------------------------ the cue
dry = np.zeros((N, 2), np.float32)        # tight elements
wet = np.zeros((N, 2), np.float32)        # sent to the big hall
intro = np.zeros((N, 2), np.float32)      # everything up to the tape stop (0 .. 13.65 s)
end_hit = np.zeros((N, 2), np.float32)    # the last hit on the card

D, F, A = m("D", 2), m("F", 2), m("A", 2)
GROUP = [3, 3, 3, 3, 2, 2]                # the 16th-note accent grouping
ACC = np.zeros(16); i0 = 0
for g in GROUP: ACC[i0] = 1; i0 += g
T_TUNNEL, T0, T1 = 12.58, 13.25, 13.65    # into the tunnel; the tape stop

# 0. the station: a drone under the train; the reveal hit when it has gone; a tick and a riser under the push
drone_n = int(SR * 13.6); tdr = np.arange(drone_n) / SR
drone = (np.sin(2 * np.pi * hz(m("D", 1)) * tdr) + 0.4 * np.sin(2 * np.pi * hz(m("A", 1)) * tdr * 1.0015))
drone *= np.clip((tdr - 0.3) / 2.5, 0, 1) * 0.11
place(intro, drone.astype(np.float32), 0.0)
place(intro, revcym(0.8), bar(-1) - 0.8, gain_db=-24)
place(intro, boom(3.0), bar(-1), gain_db=-7)
place(intro, braam([m("D", 1), m("A", 1), D, F], dur=2.6, peak_fc=1300, attack=0.02, release=1.6), bar(-1), gain_db=-9)
for n16 in range(16):                                           # the push: a tick, then the pulse on the last beats
    tt = bar(-1) + n16 * S16
    place(intro, hat(), tt, gain_db=-34 + 8 * n16 / 15 + (3 if n16 % 4 == 2 else 0), pan=0.35)
    if n16 >= 8 and n16 % 2 == 0:
        place(intro, bass_note(D, S16 * 1.6, 300 + 500 * (n16 - 8) / 8, accent=0.8), tt, gain_db=-18 + 3 * (n16 - 8) / 8)
place(intro, riser(1.2), bar(0) - 1.2, gain_db=-17)

# T. the titles: the groove, two bars, with a hit as each line lands
for b in (0, 1):
    t0 = bar(b)
    root = "D" if b == 0 else "Bb"
    tones = {"D": ["D", "F", "A"], "Bb": ["Bb", "D", "F"]}[root]
    bn = m("D", 2) if root == "D" else m("Bb", 1)
    for n16 in range(16):
        tt = t0 + n16 * S16
        place(intro, bass_note(bn + (12 if n16 in (3, 9, 14) else 0), S16 * 0.85, 1100, accent=0.6 + 0.4 * ACC[n16]), tt,
              gain_db=-12)
        sn = 12 * 5 + NOTE[tones[[0, 2, 1][n16 % 3]]]
        place(intro, stac_note(sn, S16, 2400, accent=0.5 + 0.5 * ACC[n16]), tt, gain_db=-19)
        place(intro, hat(open_=(n16 % 4 == 2)), tt, gain_db=-26 + (4 if n16 % 4 == 2 else 0), pan=0.35)
        if n16 in (0, 6, 10): place(intro, kick(0.9), tt, gain_db=-7)
        if n16 in (4, 12): place(intro, snare(), tt, gain_db=-13)
    st = [12 * 3 + NOTE[t_] for t_ in tones] + [bn]
    place(intro, braam(st, dur=0.9, peak_fc=2200, attack=0.008, release=0.5), t0, gain_db=-14)
TITLE = [(bar(0) + 3 * BEAT, 0.0), (bar(1) + BEAT, 0.0), (bar(1) + 3 * BEAT, 3.0)]   # It answers. / And points. / Anywhere.
for k, (h, up) in enumerate(TITLE):
    place(intro, taiko(1.0 + 0.06 * k), h, gain_db=-9 + up); place(wet, taiko(1.0 + 0.06 * k), h, gain_db=-14 + up)
    place(intro, braam([m("D", 2), m("A", 2), m("D", 3)], dur=0.9, peak_fc=2600, attack=0.006, release=0.45), h,
          gain_db=-14 + up)
place(intro, boom(2.4), TITLE[-1][0], gain_db=-8)                  # "Anywhere." lands hardest
place(intro, pluck(m("A", 5), fc=4000), bar(1) + 2 * BEAT, gain_db=-17, pan=0.2)   # the point: a bright ping
place(intro, pluck(m("D", 6), fc=4000), bar(1) + 2 * BEAT + S16, gain_db=-21, pan=0.3)

# A. in the carriage: a tick, a pulse and the ostinato creeping up to the tunnel
for n16 in range(int((T_TUNNEL - bar(2)) / S16) + 1):
    tt = bar(2) + n16 * S16
    if tt >= T0 + 0.05: continue
    prog = np.clip((tt - bar(2)) / (T_TUNNEL - bar(2)), 0, 1)
    place(intro, hat(), tt, gain_db=-30 + 7 * prog + (3 if n16 % 4 == 2 else 0), pan=0.35)
    if n16 % 2 == 0:
        place(intro, bass_note(D, S16 * 1.6, 300 + 700 * prog, accent=0.8 + 0.2 * (n16 % 8 == 0)), tt, gain_db=-16 + 4 * prog)
    if tt >= bar(2) + 0.6:
        k = n16 % 16
        tone = [m("D", 4), m("A", 3), m("F", 4)][k % 3]
        place(intro, stac_note(tone, S16, 900 + 1800 * prog, accent=0.55 + 0.45 * ACC[k]), tt, gain_db=-22 + 6 * prog)

# B. into the tunnel: braam + boom
place(intro, braam([m("D", 1), m("A", 1), D, F], dur=2.4), T_TUNNEL, gain_db=-4)
place(intro, boom(2.5), T_TUNNEL, gain_db=-5)

# C. the Wi-Fi dies: tape stop over 0.4 s into silence
t = np.arange(N) / SR
u = np.clip((t - T0) / (T1 - T0), 0, 1)
speed = (1 - u) ** 1.7
pos = np.where(t < T0, t, T0 + np.cumsum(np.where(t >= T0, speed, 0)) / SR)
ia = (pos * SR).clip(0, N - 1)
stopped = np.stack([np.interp(ia, np.arange(N), intro[:, c]) for c in range(2)], 1).astype(np.float32)
stopped *= np.clip((T1 - t) / 0.02, 0, 1)[:, None]          # silent from T1, without a click
wet += stopped * 0.35
dry += stopped

# D. stranded: a low drone
dn = int(SR * 2.4); td = np.arange(dn) / SR
dr2 = np.sin(2 * np.pi * hz(m("D", 1)) * td) + 0.5 * np.sin(2 * np.pi * hz(m("D", 1)) * 1.006 * td)
dr2 *= np.sin(np.pi * np.clip(td / 2.4, 0, 1)) ** 2 * 0.10
place(dry, dr2.astype(np.float32), 13.85)

# E-G. Clack wakes on device: a heartbeat and a muted pluck; chords lift as it answers; the tick returns
T_WAKE = 16.05
CHORDS = {8: ("Bb", ["Bb", "D", "F", "C"]), 9: ("F", ["F", "A", "C", "G"]), 10: ("G", ["G", "Bb", "D", "A"]),
          11: ("D", ["D", "F", "A", "E"]), 12: ("Bb", ["Bb", "D", "F", "C"]), 13: ("C", ["C", "E", "G", "D"]),
          14: ("D", ["D", "F", "A", "E"]), 15: ("Bb", ["Bb", "D", "F", "C"])}
for b in range(6, 16):
    t0 = bar(b)
    for p16 in ((4, 6, 8, 10) if b == 6 else (0, 2, 8, 10)):  # lub-dub, twice a bar, from the clack
        tt = t0 + p16 * S16
        if tt < T_WAKE: continue
        place(dry, kick(0.55 if p16 in (0, 8) else 0.35), tt, gain_db=-12)
    root, tones = CHORDS.get(b, ("D", ["D", "F", "A", "E"]))
    pl = [m(tones[0], 3), m(tones[1], 3), m(tones[2], 3), m(tones[3], 4)]
    for e8 in range(8):
        tt = t0 + e8 * 2 * S16
        if tt < T_WAKE: continue
        place(dry, pluck(pl[[0, 2, 1, 3, 2, 0, 3, 1][e8]]), tt, gain_db=-26 + (2 if e8 == 0 else 0), pan=-0.3 + 0.6 * (e8 % 2))
    if b >= 8:
        chord = [m(tones[0], 3), m(tones[1], 3), m(tones[2], 3), m(tones[0], 2)]
        place(wet, pad(chord, 1.8, fc=900 + 60 * (b - 8)), t0, gain_db=-20)
        place(dry, pad(chord, 1.8, fc=900 + 60 * (b - 8)), t0, gain_db=-22)
    if b >= 14:                                                # dictation: the tick comes back
        for n16 in range(16):
            place(dry, hat(), t0 + n16 * S16, gain_db=-31 + (3 if n16 % 4 == 2 else 0) + 2 * (b - 14), pan=0.35)

# H. the train moves: two bars of build, then a breath
for b in (16, 17):
    t0 = bar(b)
    hits = [0, 4, 8, 12] if b == 16 else [0, 2, 4, 6, 8, 9, 10, 11, 12, 13, 14, 15]
    for p16 in hits:
        lvl = -14 + 7 * ((b - 16) * 16 + p16) / 32
        place(wet, tom(1.0 + 0.15 * (p16 % 3 == 0)), t0 + p16 * S16, gain_db=lvl - 4)
        place(dry, tom(1.0 + 0.15 * (p16 % 3 == 0)), t0 + p16 * S16, gain_db=lvl)
    for n16 in range(16):
        tt = t0 + n16 * S16
        if b == 17 and n16 == 15: continue                     # the breath before the drop
        prog = ((b - 16) * 16 + n16) / 32
        place(dry, bass_note(m("D", 2), S16 * 0.9, 300 + 1500 * prog, accent=0.6 + 0.4 * ACC[n16]), tt, gain_db=-12 + 4 * prog)
        place(dry, hat(), tt, gain_db=-27 + 6 * prog, pan=0.35)
    if b == 17:
        for n16 in range(12, 15):
            place(dry, snare(), t0 + n16 * S16, gain_db=-14 + 2 * (n16 - 12))
place(wet, riser(bar(18) - bar(16) - S16), bar(16), gain_db=-15)
place(dry, kick(1.0), bar(16), gain_db=-6)

# I. out of the tunnel: the drop, four bars; the cut outside on beat 3 of the fourth; one more bar for the express
ROOTS = {18: "D", 19: "Bb", 20: "F", 21: "C", 22: "D"}
QUAL = {"D": ["D", "F", "A"], "Bb": ["Bb", "D", "F"], "F": ["F", "A", "C"], "C": ["C", "E", "G"]}
LINE = {19: m("A", 4), 20: m("C", 5), 21: m("D", 5), 22: m("F", 5)}         # the rising line
for b in range(18, 23):
    t0 = bar(b)
    root = ROOTS[b]
    tones = QUAL[root]
    for n16 in range(16):
        tt = t0 + n16 * S16
        if b == 21 and n16 == 3: continue                     # a sixteenth of air before "Private."
        if b == 21 and n16 >= 8: continue                     # the cut outside: the groove drops out
        if b == 22 and n16 >= 14: continue                    # an eighth of nothing before "Offline."
        oct_ = 2 if NOTE[root] <= NOTE["D"] else 1
        bn = 12 * (oct_ + 1) + NOTE[root]
        place(dry, bass_note(bn + (12 if n16 in (3, 9, 14) else 0), S16 * 0.85, 1500, accent=0.65 + 0.35 * ACC[n16]), tt,
              gain_db=-10)
        sn = 12 * 5 + NOTE[tones[[0, 2, 1][n16 % 3]]]
        place(dry, stac_note(sn, S16, 3200, accent=0.55 + 0.45 * ACC[n16]), tt, gain_db=-17, pan=0.0)
        place(dry, hat(open_=(n16 % 4 == 2)), tt, gain_db=-24 + (4 if n16 % 4 == 2 else 0), pan=0.35)
        if n16 in (0, 6, 10): place(dry, kick(1.0), tt, gain_db=-6)
        if n16 in (0, 8):
            place(dry, taiko(1.0), tt, gain_db=-10); place(wet, taiko(1.0), tt, gain_db=-12)
        if n16 in (4, 12):
            place(dry, snare(), tt, gain_db=-10); place(wet, snare(), tt, gain_db=-11)
    st = [12 * 3 + NOTE[tones[0]], 12 * 3 + NOTE[tones[1]], 12 * 3 + NOTE[tones[2]], 12 * 2 + NOTE[tones[0]]]
    place(dry, braam(st, dur=0.9, peak_fc=2600, attack=0.008, release=0.5), t0, gain_db=-12)
    if b in LINE:
        ln = int(SR * (1.9 if b < 21 else 0.86 if b == 21 else 1.7))
        lead = unison(hz(LINE[b]), ln, 2400, voices=4, spread=8, width=0.7) * env_adsr(ln, a=0.12, d=0.6, s=0.8, r=0.3)[:, None]
        lead += unison(hz(LINE[b] - 12), ln, 1600, voices=3, spread=8) * env_adsr(ln, a=0.12, d=0.6, s=0.8, r=0.3)[:, None] * 0.6
        place(dry, lead, t0, gain_db=-16); place(wet, lead, t0, gain_db=-14)
# the drop itself (and again as the express comes out), and a hit under each title
for t in (bar(18), bar(22)):
    place(dry, braam([m("D", 1), m("A", 1), D, F, A], dur=2.2 if t < bar(22) else 1.7), t, gain_db=-4)
    place(dry, boom(2.5), t, gain_db=-3); place(wet, boom(2.5), t, gain_db=-8)
place(wet, taiko(0.8), bar(22), gain_db=-6)
HITS = [(bar(19), -8, 1.6), (bar(19) + 2 * BEAT, -10, 1.6),                  # No Wi-Fi. / No cloud.
        (bar(20) + 2 * BEAT, -9, 1.6),                                       # ...your Mac.
        (bar(21), -8, 0.4), (bar(21) + BEAT, -4.5, 0.4),                     # Free. Private.
        (bar(23), -3, 2.0)]                                                  # Offline.
for h, g, ln in HITS:                                    # (short booms on the beats so each one is heard)
    place(dry, boom(ln), h, gain_db=g); place(wet, boom(ln), h, gain_db=g - 4)
    st_len = 1.0 if ln >= 1 else 0.34                    # the quick ones are gone before the next beat
    place(dry, braam([m("D", 2), m("A", 2), m("D", 3)], dur=st_len, peak_fc=2800, attack=0.006, release=st_len / 2), h,
          gain_db=g - 4)
# outside, waiting for it: a snare roll in sixteenths, a riser and a reversed cymbal into the express (44.4)
for n16 in range(8, 16):
    place(dry, snare(), bar(21) + n16 * S16, gain_db=-22 + 1.8 * (n16 - 8))
place(wet, riser(1.8), bar(21), gain_db=-15)
place(wet, revcym(2 * BEAT), bar(22) - 2 * BEAT, gain_db=-14)

# ------------------------------------------------------------------ mixdown
mix = dry + reverb(wet, decay=2.8, hi=5500, predelay=0.025)       # ("Offline." rings out: no gap before the card)
tt = np.arange(N) / SR

# J. the cursor clacks into the wordmark on bar 24, beat 2 (the card starts at 47.58): D major, ringing out
T_CARD = 1142 / 24
T_CLACK = bar(24) + BEAT
fin = braam([m("D", 1), m("A", 1), m("D", 2), m("Gb", 2), m("A", 2), m("D", 3)], dur=4.0, peak_fc=2200, attack=0.01, release=3.0)

# K. from "Offline." to the clack without a gap: a low open fifth (D-A, no third) enters under the hit and holds
# through the black, then swells over the last 1.15 s, its filter opening, into the clack, which brings the major
# third. A reversed cymbal and the clack's own chord, reverberated and reversed, swell into the same instant.
T_OFF = bar(23)
SWELL = 1.15
bridge = np.zeros((N, 2), np.float32)
nb = int(SR * (T_CLACK - T_OFF + 0.06)); tb = np.arange(nb) / SR
u = np.clip((tb - (T_CLACK - T_OFF - SWELL)) / SWELL, 0, 1)
fcb = 360 + 2400 * u ** 2.2
drone = np.zeros((nb, 2), np.float32)
for mm, g in ((m("D", 2), 1.0), (m("A", 2), 0.7), (m("D", 3), 0.5), (m("A", 3), 0.25)):
    drone += unison(hz(mm), nb, fcb, voices=3, spread=9, width=0.9) * g
lvl = db(-25 + 18 * u ** 1.6) * (1 - np.exp(-tb / 0.35))
lvl[tb > T_CLACK - T_OFF] *= np.clip(1 - (tb[tb > T_CLACK - T_OFF] - (T_CLACK - T_OFF)) / 0.05, 0, 1)   # the clack takes over
drone *= lvl[:, None]
drone[:, 0] += np.sin(2 * np.pi * hz(m("D", 1)) * tb).astype(np.float32) * lvl * 0.5   # and a sub D under it
drone[:, 1] += np.sin(2 * np.pi * hz(m("D", 1)) * tb).astype(np.float32) * lvl * 0.5
place(bridge, drone, T_OFF)
place(bridge, revcym(1.0), T_CLACK - 1.0, gain_db=-12)
seed_ = np.zeros((int(SR * 1.6), 2), np.float32); seed_[:int(SR * 0.3)] = fin[:int(SR * 0.3)]
rev = reverb(seed_, decay=1.8, hi=5000)[::-1].copy()                # the clack's chord, swelling backwards
place(bridge, rev / (np.abs(rev).max() + 1e-9), T_CLACK - rev.shape[0] / SR, gain_db=-10)
mix += bridge + reverb(bridge, decay=2.2, hi=4500) * 0.35

place(end_hit, fin, T_CLACK, gain_db=-3)
place(end_hit, boom(3.6), T_CLACK, gain_db=-2)
shine = np.zeros((int(SR * 3.6), 2), np.float32)
for mm in (m("D", 5), m("A", 5), m("Gb", 6)):
    shine += unison(hz(mm), shine.shape[0], 6000, voices=3, spread=6, kind="tri") * \
        env_adsr(shine.shape[0], a=0.02, d=1.5, s=0.3, r=1.8)[:, None]
place(end_hit, shine, T_CLACK, gain_db=-22)
end_hit = end_hit + reverb(end_hit, decay=3.2, hi=6000) * 0.6
mix += end_hit
mix *= np.clip((DUR - tt) / 1.0, 0, 1)[:, None]

peak = np.abs(mix).max()
mix = mix / peak * db(-1.0)
sf.write(os.path.join(OUT, "music.wav"), mix, SR, subtype="FLOAT")
print("wrote audio/music.wav; peak normalised from", round(20 * np.log10(peak), 1), "dBFS")
