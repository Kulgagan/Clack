"""Signal Lost: the sound mix, 51.79 s (the film), 48 kHz stereo -> audio/mix_raw.wav (and audio/mix_stems/*.wav).

Every sound follows what the picture does. The carriage scenes are made on the story's clock (the shots' times in
blender/prod/shots.py, 50 s), then laid onto the cut: film 8.4-12.0 s is story 5.15-8.75 (s02b, pre-lapped under
the titles), 12.0-36.0 is story 8.0-32.0 (s03-s06), 36.0-39.0 is 32.0-35.0 (s07), 39.0-43.5 is 37.0-41.5 (s08).
The station, the exterior, the titles and the overlays are made on the edit clock ("film" below), whose 0 is s00's
first frame; the film starts 1.375 s before it (the pre-roll, PRE in post/assemble.py), so the film's stems start
there too, at ft = -F0.

  ident     the creator ident on the station's billboard, played by the screen into the hall (assets/ident.mov)
  reveal    Clack on the billboard: a big breaker thrown (two CC0 recordings, audio/sfx/), echoing off the hall's ends
  station   the opening: a tiled hall, its tubes buzzing, and an express through it at 37 m/s: a line source
            whose roar, rail hiss and doppler-shifted motors follow the train in blender/prod/station.py, the
            pressure wave at the nose, wind in the car gaps, every axle over the rail joints, the wake; held
            in the tunnel (inaudible) while the ident plays, rising out of it, from the left, as the ident ends
  rumble    structure-borne low end, ~v^1.1, heavier in the tunnel
  roar      wheel/rail noise, ~v^1.6, +9 dB and reverberant in the tunnel
  joints    the da-dum of each bogie's two axles over 25 m rail joints (near bogie loud, far bogie soft)
  motor     traction inverter whine, pitch with speed, level with |acceleration|
  brakes    squeal and friction as it stops; settle clunk; air brake hiss
  tunnel    pressure whump going in, opening-up rush coming out, drips while stood in the dark
  exterior  s09, outside at night: rain, the express rising in the bore, the tunnel boom as its nose comes out,
            the pass as a line source 57 m away (blender/prod/portal.py) with doppler, the axles over the joints,
            the pantograph's arcs, the signal's relay, the wake; the rain dies away under the black as the score
            carries "Offline." into the clack
  rain      ticks and hiss on the glass outside the tunnel
  room      the carriage HVAC, always there, the only thing left while the train is stuck
  foley     control+option and fn+control presses and releases (key-press.mp3)
  voices    the passenger (Kokoro af_nicole, soft, as on a quiet train) and Clack (Kokoro af_heart, as
            shipped in the app), with a little carriage room
  fx        the push into the screen, the titles' whips, the No signal glitch, the key hints' ticks
  sting     the logo sting, its onset on the cursor's clack into the wordmark

Run with a Python that has numpy + soundfile (e.g. /opt/kokoro/venv/bin/python post/sound.py).
"""
import io, os, subprocess
import numpy as np
import soundfile as sf

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
SFX = os.path.join(ROOT, "..", "launch-video", "assets", "sfx")
VO = os.path.join(ROOT, "audio", "vo")
SR, DUR = 48000, 50.0
N = int(SR * DUR)
t = np.arange(N) / SR
rng = np.random.default_rng(1234)

# ------------------------------------------------------------------ the picture's timeline
T_PORTAL, T_EXIT = 8.58, 33.2                  # into the tunnel (s03 frame 14), out of it (s07 t = 1.2 s)
INSERT = (9.25, 10.0)                          # the Wi-Fi macro insert
VO1, VO2 = 16.45, 21.75                        # Clack's two answers (anim.html SENT)
ASK_AT, UM_AT, TELL_AT, UH_AT, STUCK_AT = 13.10, 25.52, 26.30, 27.92, 28.30   # passenger clips
PRESS1, RELEASE1, PRESS2, RELEASE2 = 11.93, 15.78, 25.40, 29.42

v = np.interp(t, [0, 3.6, 4.4, 8.0, 8.5, 9.0, 10.0, 12.2, 29.9, 30.6, 31.3, 32.0, 37.0, 38.0, 50],
                 [9, 9.2, 11, 11.5, 14, 14, 6.5, 0, 0, 1.2, 3.8, 8.0, 14.0, 13.0, 13.0])
pos = np.cumsum(v) / SR
acc = np.gradient(v) * SR
tun = np.interp(t, [0, T_PORTAL - 0.03, T_PORTAL + 0.12, T_EXIT - 0.2, T_EXIT + 0.35, DUR], [0, 0, 1, 1, 0, 0])
out_air = 1 - tun


# ------------------------------------------------------------------ dsp helpers
def db(x): return 10 ** (x / 20)


def spectrum_filter(x, lo=None, hi=None, order=2, tilt=None):
    """Zero-phase Butterworth-magnitude band filter in the frequency domain (whole signal at once)."""
    n = x.shape[0]
    X = np.fft.rfft(x, axis=0)
    f = np.fft.rfftfreq(n, 1 / SR); f[0] = 1e-3
    H = np.ones_like(f)
    if lo: H *= 1 / np.sqrt(1 + (lo / f) ** (2 * order))
    if hi: H *= 1 / np.sqrt(1 + (f / hi) ** (2 * order))
    if tilt is not None: H *= (f / 1000.0) ** tilt
    if x.ndim == 2: H = H[:, None]
    return np.fft.irfft(X * H, n=n, axis=0).astype(np.float32)


def noise(n=N, color="white", seed=None):
    g = np.random.default_rng(seed)
    w = g.standard_normal(n).astype(np.float32)
    if color == "white": return w
    return spectrum_filter(w, tilt={"pink": -0.5, "brown": -1.0}[color], lo=15, order=1)


def stereo_noise(color, width=0.6, seed=0):
    a, b, c = noise(color=color, seed=seed), noise(color=color, seed=seed + 1), noise(color=color, seed=seed + 2)
    return np.stack([c * (1 - width) + a * width, c * (1 - width) + b * width], 1)


def norm_rms(x, target_db):
    r = np.sqrt(np.mean(x ** 2)) + 1e-12
    return x * (db(target_db) / r)


def reverb(x, decay=1.2, wet=0.3, hi=6000, predelay=0.012, seed=7):
    """Convolution with a decaying-noise impulse response (stereo-decorrelated), mixed wet/dry."""
    n_ir = int(SR * decay * 1.6)
    tt = np.arange(n_ir) / SR
    g = np.random.default_rng(seed)
    ir = g.standard_normal((n_ir, 2)).astype(np.float32) * np.exp(-6.9 * tt / decay)[:, None]
    ir = spectrum_filter(ir, lo=120, hi=hi, order=1)
    ir = np.concatenate([np.zeros((int(SR * predelay), 2), np.float32), ir])
    ir /= np.sqrt(np.sum(ir ** 2, axis=0, keepdims=True))
    xs = x if x.ndim == 2 else np.stack([x, x], 1)
    m = xs.shape[0] + ir.shape[0] - 1
    nf = 1 << (m - 1).bit_length()
    y = np.fft.irfft(np.fft.rfft(xs, nf, axis=0) * np.fft.rfft(ir, nf, axis=0), nf, axis=0)[:xs.shape[0]]
    return (xs * (1 - wet) + y.astype(np.float32) * wet).astype(np.float32)


def load(path, sr=SR):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "2", "-ar", str(sr), "-f", "wav", "-"],
                         capture_output=True, check=True).stdout
    s, _ = sf.read(io.BytesIO(raw), dtype="float32")
    return s


def place(bus, clip, at, gain_db=0.0, pan=0.0):
    i = int(round(at * SR))
    if clip.ndim == 1: clip = np.stack([clip, clip], 1)
    j0, j1 = max(i, 0), min(i + clip.shape[0], bus.shape[0])
    if j1 <= j0: return
    c = clip[j0 - i:j1 - i] * db(gain_db)
    bus[j0:j1, 0] += c[:, 0] * np.sqrt(0.5 * (1 - pan)) * np.sqrt(2)
    bus[j0:j1, 1] += c[:, 1] * np.sqrt(0.5 * (1 + pan)) * np.sqrt(2)


def burst(dur, f0, f1, decay, noise_amt=0.0, noise_band=(800, 4000), seed=None):
    """A short percussive event: a decaying sine sweep plus optional band noise."""
    n = int(SR * dur); tt = np.arange(n) / SR
    f = f0 * (f1 / f0) ** (tt / dur)
    ph = 2 * np.pi * np.cumsum(f) / SR
    e = np.exp(-tt / decay) * np.minimum(1, tt / 0.002)
    y = np.sin(ph) * e
    if noise_amt:
        nz = spectrum_filter(np.random.default_rng(seed).standard_normal(n).astype(np.float32), *noise_band)
        y = y + noise_amt * nz / (np.abs(nz).max() + 1e-9) * np.exp(-tt / (decay * 0.35))
    return y.astype(np.float32)


stems = {}

# ------------------------------------------------------------------ the train
speed = np.clip(v / 12.0, 0, None)
rumble = stereo_noise("brown", 0.35, seed=10)
rumble = spectrum_filter(rumble, lo=22, hi=150, order=2)
wheel = 1 + 0.12 * np.sin(2 * np.pi * np.cumsum(v / 2.64) / SR)        # wheel rotation (0.84 m wheels)
rumble = norm_rms(rumble, -22) * (speed ** 1.1 * (1 + 0.55 * tun) * wheel)[:, None]

roar = stereo_noise("pink", 0.7, seed=20)
roar_open = spectrum_filter(roar, lo=220, hi=2600, order=2)
roar_tun = spectrum_filter(roar, lo=160, hi=4200, order=1)
roar = norm_rms(roar_open, -31) * (speed ** 1.6 * out_air)[:, None] + \
       norm_rms(roar_tun, -23) * (speed ** 1.6 * tun)[:, None]
roar = roar + reverb(roar * tun[:, None], decay=1.6, wet=1.0, hi=3500) * 0.35   # the tunnel walls ring

joints = np.zeros((N, 2), np.float32)
L_JOINT, AXLES = 25.0, ((2.0, 1.0), (4.5, 0.9), (19.5, 0.32), (22.0, 0.28))
for off, amp in AXLES:
    k = np.floor((pos - off) / L_JOINT)
    hits = np.nonzero(np.diff(k) > 0)[0]
    for h in hits:
        sp = v[h] / 12.0
        if sp < 0.03: continue
        thump = burst(0.25, 85, 55, 0.045, noise_amt=0.9, noise_band=(900, 5000), seed=int(h))
        place(joints, thump, h / SR, gain_db=20 * np.log10(amp * sp ** 1.0 + 1e-9) - 13 + rng.normal(0, 1.2),
              pan=rng.uniform(-0.2, 0.2))
joints = spectrum_filter(joints, lo=40, hi=7000) * (1 + 0.4 * tun)[:, None]

# traction motor: an inverter whine that climbs with speed, as loud as the train is pulling or braking
a_s = np.convolve(np.abs(acc), np.ones(SR // 5) / (SR // 5), mode="same")
mot_amp = np.clip(a_s / 2.5, 0, 1) * (v > 0.3)
fm = 90 + 52 * v
ph = 2 * np.pi * np.cumsum(fm) / SR
motor = (np.sin(ph) + 0.45 * np.sin(2 * ph + 0.3) + 0.2 * np.sin(3.02 * ph)).astype(np.float32)
motor = np.stack([motor, motor], 1) * (db(-36) * mot_amp)[:, None]

# brakes: squeal on the way down (gone just before the key clack), the settle, the air
brk = np.zeros((N, 2), np.float32)
sq_env = np.interp(t, [10.6, 11.35, 11.62, 11.86], [0, 1, 0.85, 0])
sq_f = 2650 + 18 * np.sin(2 * np.pi * 5.5 * t) - 60 * np.clip(t - 11.0, 0, 1)
sq_ph = 2 * np.pi * np.cumsum(sq_f) / SR
sq = (np.sin(sq_ph) + 0.25 * np.sin(1.5 * sq_ph)) * sq_env * db(-35)
brk += np.stack([sq, sq * 0.9], 1).astype(np.float32)
fric = norm_rms(spectrum_filter(noise(seed=31), lo=900, hi=4000), -42) * np.interp(t, [9.2, 10.0, 11.6, 12.15], [0, 1, 0.8, 0])
brk += np.stack([fric, fric], 1)
place(brk, burst(0.5, 62, 40, 0.11, noise_amt=0.4, noise_band=(150, 900), seed=5), 12.24, gain_db=-17)
air = spectrum_filter(noise(int(SR * 2.0), seed=33), lo=2200, hi=9000)
air *= np.exp(-np.arange(air.size) / SR / 0.45) * np.minimum(1, np.arange(air.size) / (0.03 * SR))
place(brk, air / np.abs(air).max(), 12.62, gain_db=-31, pan=-0.3)
# leaving: the brakes let go, a clunk through the floor
place(brk, burst(0.4, 70, 45, 0.09, noise_amt=0.5, noise_band=(150, 1200), seed=6), 29.95, gain_db=-20)
place(brk, air[: int(SR * 1.2)] / np.abs(air).max(), 30.05, gain_db=-34, pan=0.3)

# the tunnel: in with a pressure whump, out with an opening rush; drips while stood in the dark
tunfx = np.zeros((N, 2), np.float32)
whump = burst(0.9, 42, 26, 0.28, noise_amt=0.55, noise_band=(80, 1200), seed=8)
place(tunfx, reverb(whump, decay=1.8, wet=0.45, hi=2500), T_PORTAL - 0.02, gain_db=-9)
rush = spectrum_filter(noise(int(SR * 2.4), seed=41), lo=200, hi=5000)
rt = np.arange(rush.size) / SR
rush *= np.interp(rt, [0, 0.55, 0.62, 2.4], [0, 1, 0.9, 0]) ** 2
place(tunfx, rush / np.abs(rush).max(), T_EXIT - 0.6, gain_db=-24)
drips = np.zeros((N, 2), np.float32)
tt_ = 13.4
while tt_ < 29.6:
    if not any(abs(tt_ - k) < 0.35 for k in (PRESS1, RELEASE1, PRESS2, RELEASE2)):
        d = burst(0.12, rng.uniform(1500, 2300), rng.uniform(700, 1000), 0.03)
        place(drips, d, tt_, gain_db=rng.uniform(-44, -38), pan=rng.uniform(-0.8, 0.8))
    tt_ += rng.uniform(1.1, 3.0)
drips = spectrum_filter(reverb(drips, decay=2.6, wet=0.7, hi=3000), hi=3800)
tunfx += drips

# rain: outside only; the hero in the s01 close-up, muffled a little by the glass once we are inside
rain = np.zeros((N, 2), np.float32)
n_ticks = rng.poisson(95 * DUR)
for tk in rng.uniform(0, DUR, n_ticks):
    n = int(SR * 0.012)
    e = np.exp(-np.arange(n) / (SR * rng.uniform(0.002, 0.005)))
    clip = (rng.standard_normal(n) * e).astype(np.float32)
    place(rain, clip, tk, gain_db=rng.normal(-34, 4), pan=rng.uniform(-0.9, 0.9))
for tk in rng.uniform(0, DUR, rng.poisson(14 * DUR)):          # heavier drops on the roof
    place(rain, burst(0.06, rng.uniform(380, 700), 250, 0.012, noise_amt=0.8, noise_band=(250, 1500)),
          tk, gain_db=rng.normal(-36, 3), pan=rng.uniform(-0.5, 0.5))
rain = spectrum_filter(rain, lo=300, hi=9000)
hiss = norm_rms(spectrum_filter(stereo_noise("pink", 0.9, seed=50), lo=1500, hi=8500), -40)
rain_env = out_air * np.interp(t, [0, 3.7, 4.2, DUR], [1.6, 1.6, 1.0, 1.0])
rain = (rain + hiss) * rain_env[:, None]

# the carriage room: HVAC, a little mains hum
room = norm_rms(spectrum_filter(stereo_noise("pink", 0.5, seed=60), lo=40, hi=650), -47)
hum = (np.sin(2 * np.pi * 100 * t) * 0.6 + np.sin(2 * np.pi * 150 * t) * 0.25).astype(np.float32)
room += np.stack([hum, hum], 1) * db(-58)

# the Wi-Fi insert: the world sucks out to the icon, and comes back with the brakes
duck = np.interp(t, [INSERT[0] - 0.02, INSERT[0] + 0.03, INSERT[1] - 0.04, INSERT[1] + 0.02], [1, 0, 0, 1])
duck[t < INSERT[0] - 0.02] = 1; duck[t > INSERT[1] + 0.02] = 1
def suck(x):
    low = spectrum_filter(x, hi=420, order=2)
    return x * duck[:, None] + low * (1 - duck)[:, None] * db(-4)

train = suck(rumble + roar + joints + motor) + brk
stems.update(train=train, tunnel=suck(tunfx), rain=suck(rain), room=room)

# ------------------------------------------------------------------ foley: the keys
keys = np.zeros((N, 2), np.float32)
kp = load(os.path.join(SFX, "key-press.mp3"))
kp_light = spectrum_filter(kp, lo=1400)
def pitched(x, r):
    idx = np.arange(0, x.shape[0] - 1, r)
    return np.stack([np.interp(idx, np.arange(x.shape[0]), x[:, c]) for c in range(2)], 1).astype(np.float32)
place(keys, kp, PRESS1 - 0.06, gain_db=-7, pan=-0.15)                      # control
place(keys, pitched(kp, 1.07), PRESS1 - 0.06 + 0.024, gain_db=-10, pan=-0.1)  # option
place(keys, kp_light, RELEASE1 - 0.05, gain_db=-17, pan=-0.15)
place(keys, pitched(kp_light, 1.07), RELEASE1 - 0.05 + 0.018, gain_db=-19, pan=-0.1)
place(keys, pitched(kp, 0.96), PRESS2 - 0.06, gain_db=-10, pan=-0.2)       # fn
place(keys, kp, PRESS2 - 0.06 + 0.03, gain_db=-12, pan=-0.15)              # control
place(keys, kp_light, RELEASE2 - 0.05, gain_db=-19, pan=-0.2)
keys = reverb(keys, decay=0.35, wet=0.12, hi=8000, seed=3)
stems["foley"] = keys

# ------------------------------------------------------------------ voices
def voice(name, hp, hi, wet, target=-21.0):
    s = load(os.path.join(VO, name + ".wav"))
    s = spectrum_filter(s, lo=hp, hi=hi, order=2)
    act = np.abs(s[:, 0]) > db(-40) * np.abs(s).max()
    r = np.sqrt(np.mean(s[act] ** 2)) + 1e-9
    s = s * (db(target) / r)
    return reverb(s, decay=0.42, wet=wet, hi=7000, predelay=0.006, seed=11)

vox = np.zeros((N, 2), np.float32)
for name, at in (("user_ask", ASK_AT), ("user_um", UM_AT), ("user_tell", TELL_AT), ("user_uh", UH_AT),
                 ("user_stuck", STUCK_AT)):
    place(vox, voice(name, 95, 10500, 0.12, target=-22.5), at)
clack = np.zeros((N, 2), np.float32)
place(clack, voice("clack_1", 165, 14000, 0.10), VO1)                       # from the laptop's speakers
place(clack, voice("clack_2", 165, 14000, 0.10), VO2)
stems.update(passenger=vox, clack=clack)

# under the voices the train bed steps back a little (it is standing still by then anyway)
speech = np.convolve((np.abs(vox[:, 0]) + np.abs(clack[:, 0]) > db(-45)).astype(np.float32),
                     np.ones(int(SR * 0.25)) / (SR * 0.25), mode="same")
bed_gain = 1 - 0.35 * np.clip(speech * 3, 0, 1)

for k in ("train", "tunnel", "rain", "room"):
    stems[k] = stems[k] * bed_gain[:, None]

# ================================================================== the film's clock (the edit's)
FDUR = 1210 / 24                               # edit frames 1..1210 (s00's first to the card's last)
F0 = 33 / 24                                   # and the pre-roll before them: the film runs from ft = -F0
FN = int(round(SR * (FDUR + F0)))
ft = np.arange(FN) / SR - F0


def fplace(bus, clip, at, **kw):
    """place() on a film bus, at an edit-clock time."""
    place(bus, clip, at + F0, **kw)
T9 = 1044 / 24                                 # the cut outside (s09), beat 3 of bar 21
T_CARD = 1142 / 24                             # the end card, from black; the cursor clacks in on bar 24, beat 2
T_CLACK = 48.45
T_SHUT0, T_SHUT1 = 46.9, 48.3                  # the rain dies away under the black, gone just before the clack
SEGS = [(8.4, 12.0, 5.15), (12.0, 36.0, 8.0), (36.0, 39.0, 32.0), (39.0, T9, 37.0)]   # (film from, to, story at)
XF = 0.02


def to_film(x):
    """Story-clock sound onto the cut: each segment taken from the story, spliced with short equal-power fades."""
    out = np.zeros((FN, 2), np.float32)
    nx = int(XF * SR)
    for k, (fa, fb, sa) in enumerate(SEGS):
        a = fa - (XF / 2 if k else 0.0); b = fb + (XF / 2 if k < len(SEGS) - 1 else 0.0)
        i0, n = int(round((a + F0) * SR)), int(round((b - a) * SR))
        s0 = int(round((sa + a - fa) * SR))
        seg = x[s0:s0 + n].copy(); n = seg.shape[0]
        w = np.ones(n, np.float32)
        if k: w[:nx] = np.sin(0.5 * np.pi * np.arange(nx) / nx)
        if k < len(SEGS) - 1: w[-nx:] = np.cos(0.5 * np.pi * np.arange(nx) / nx)
        out[i0:i0 + n] += seg * w[:, None]
    return out


film = {k: to_film(x) for k, x in stems.items()}
pre = np.clip((ft - 8.4) / 0.6, 0, 1) ** 2                         # the carriage swells in under the screens' flight
cut = np.clip((T9 - ft) / 0.02, 0, 1)                              # and stops dead on the cut outside
for k in ("train", "tunnel", "rain", "room"):
    film[k] *= (pre * cut)[:, None]


def fnoise(color, seed, n=FN, width=0.7):
    a, b, c = noise(n, color, seed), noise(n, color, seed + 1), noise(n, color, seed + 2)
    return np.stack([c * (1 - width) + a * width, c * (1 - width) + b * width], 1)


def pan_gains(p):
    p = np.clip(p, -1, 1)
    return np.stack([np.sqrt(0.5 * (1 - p)), np.sqrt(0.5 * (1 + p))], 1).astype(np.float32) * np.sqrt(2)


# ------------------------------------------------------------------ the station: an express through a tiled hall
V_ST, T_NOSE, L_TR = 37.0, 1.0, 4 * 17.0 + 3 * 0.6         # blender/prod/station.py: V, T_NOSE, CARS*CAR_L + gaps
X_ENTER = -(4.55 - 1.5) * 18.0 / 28.0                      # the nose enters the frame here at T_NOSE
R_RAIL = np.hypot(4.55, 1.45 + 1.1)                         # camera to the near rail
C_SOUND = 343.0
nose = X_ENTER + V_ST * (ft - T_NOSE)
tail = nose - L_TR
# the train as a line source along the rail: intensity (sum of 1/d^2) and its direction (weighted sin of bearing)
I_line = (np.arctan(nose / R_RAIL) - np.arctan(tail / R_RAIL)) / R_RAIL
I_n = I_line / (np.pi / R_RAIL)
bearing = (1 / np.hypot(tail, R_RAIL) - 1 / np.hypot(nose, R_RAIL)) / (I_line + 1e-9)
T_NOSE0 = T_NOSE - X_ENTER / V_ST                             # nose passes the camera
T_TAIL0 = T_NOSE0 + L_TR / V_ST                               # and the tail
ST_END = 6.0
st_on = ft < ST_END
sta = np.zeros((FN, 2), np.float32)
g_pan = pan_gains(bearing * 0.85)
low = norm_rms(spectrum_filter(fnoise("brown", 300), lo=24, hi=190), -16)       # through the floor
high = norm_rms(spectrum_filter(fnoise("pink", 310), lo=280, hi=6500, order=1), -19)   # wheel and rail
sta += low * (np.sqrt(I_n) * (1 + 0.15 * np.sin(2 * np.pi * 9.3 * ft)))[:, None] * g_pan
sta += high * (I_n ** 0.8)[:, None] * g_pan
# the rails sing ahead of the train
sing = norm_rms(spectrum_filter(fnoise("white", 320), lo=3800, hi=9000), -36)
sta += sing * (np.exp(np.minimum(nose, 0) / 24.0) * (ft < T_NOSE0 + 0.2))[:, None] * pan_gains(np.full(FN, -0.5))
# traction motors, doppler-shifted: rising while it comes, falling away after the tail
dop = 1 / (1 + V_ST * bearing / C_SOUND)
for f0, a0 in ((1180, 1.0), (2360, 0.35), (787, 0.5)):
    ph = 2 * np.pi * np.cumsum(f0 * dop) / SR
    tone = np.sin(ph + 0.4 * np.sin(2 * np.pi * 31 * ft)).astype(np.float32)
    sta += (tone * db(-33) * a0 * np.sqrt(I_n))[:, None] * g_pan
# the pressure wave as the nose arrives, wind while it passes, a rush of air in each car gap, the wake
fplace(sta, burst(0.8, 58, 30, 0.16, noise_amt=0.7, noise_band=(90, 900), seed=301), T_NOSE0 - 0.03, gain_db=-8)
wind_env = np.clip((ft - T_NOSE0 + 0.04) / 0.08, 0, 1) * np.where(ft < T_TAIL0, 1.0, np.exp(-(ft - T_TAIL0) / 0.45))
wind = norm_rms(spectrum_filter(fnoise("pink", 330, width=0.95), lo=180, hi=3200), -20)
sta += wind * wind_env[:, None]
for k in range(3):
    tg = T_NOSE0 + (17.0 + 0.3 + 17.6 * k) / V_ST
    gap = spectrum_filter(noise(int(SR * 0.22), "pink", 340 + k), lo=500, hi=2600)
    gap *= np.sin(np.pi * np.arange(gap.size) / gap.size) ** 2
    fplace(sta, gap / np.abs(gap).max(), tg - 0.11, gain_db=-17, pan=rng.uniform(-0.2, 0.2))
# every axle over the rail joints (16 axles; joints every 25 m, the nearest just left of the lens)
for c in range(4):
    for ax in (1.6, 4.1, 12.9, 15.4):
        s_ax = 17.6 * c + ax
        for xj in (-54.0, -29.0, -4.0, 21.0, 46.0, 71.0):
            tj = T_NOSE + (xj - X_ENTER + s_ax) / V_ST
            if not (0 <= tj < ST_END): continue
            d = np.hypot(xj, R_RAIL)
            hit = burst(0.14, 150, 85, 0.022, noise_amt=1.3, noise_band=(700, 6500), seed=int(1000 * tj))
            fplace(sta, hit, tj, gain_db=20 * np.log10(np.hypot(-4.0, R_RAIL) / d) - 12 + rng.normal(0, 1.0),
                  pan=0.85 * xj / d)
# before the edit: the first axles over the joints at the hall's far end (their own random gains)
rng0 = np.random.default_rng(1235)
for c in range(4):
    for ax in (1.6, 4.1, 12.9, 15.4):
        s_ax = 17.6 * c + ax
        for xj in (-54.0, -29.0):
            tj = T_NOSE + (xj - X_ENTER + s_ax) / V_ST
            if not (-F0 <= tj < 0): continue
            d = np.hypot(xj, R_RAIL)
            hit = burst(0.14, 150, 85, 0.022, noise_amt=1.3, noise_band=(700, 6500), seed=int(1000 * tj) % 2 ** 31)
            fplace(sta, hit, tj, gain_db=20 * np.log10(np.hypot(-4.0, R_RAIL) / d) - 12 + rng0.normal(0, 1.0),
                   pan=0.85 * xj / d)
# the approach: while the ident plays the express is still in the tunnel, held back to nothing; it comes up out of
# it under the ident's last second (the name's hit at 0.29 s, black at 0.63 s), full by 0.4 s, then the hall has it
# as above. Its bore, from the tunnel mouth on the left: a low rumble that rises with it, there from about -0.4 s and
# about 5 LU under the ident by its end, handing over to the line source as the nose comes in.
u_ap = np.clip((ft + 1.1) / 1.5, 0, 1)
approach = db(-44 * (1 - u_ap * u_ap * (3 - 2 * u_ap)))
sta *= approach[:, None]
bore0 = norm_rms(spectrum_filter(fnoise("brown", 370), lo=24, hi=260), -15)
bore0 += norm_rms(spectrum_filter(fnoise("pink", 371), lo=180, hi=1200), -26)
m0 = np.clip((ft + 0.85) / 0.95, 0, 1) ** 2 * np.clip((1.05 - ft) / 0.5, 0, 1)
bore0 = reverb(bore0 * (m0 * db(-9) * (1 + 0.2 * np.sin(2 * np.pi * 6.3 * ft)))[:, None], decay=1.7, wet=0.5, hi=1600,
               seed=372)
sta += bore0 * pan_gains(np.full(FN, -0.75))
# the hall: white tile, a long bright ring
sta = reverb(sta, decay=2.1, wet=0.32, hi=6500, predelay=0.018, seed=303)
# the hall itself: air, the tubes' 120 Hz buzz, a ventilation drone
hall = norm_rms(spectrum_filter(fnoise("pink", 350), lo=35, hi=520), -47)
buzz = sum(a * np.sin(2 * np.pi * f * ft + p) for f, a, p in ((120, 1.0, 0), (240, 0.5, 1.1), (360, 0.3, 2.0), (480, 0.15, 0.4)))
buzz = (buzz * (1 + 0.25 * np.sin(2 * np.pi * 0.7 * ft))).astype(np.float32)
hall += np.stack([buzz, buzz * 0.9], 1) * db(-57)
# the screen comes on behind the last car: a relay, then its own hum under the reveal
fplace(hall, burst(0.06, 900, 600, 0.008, noise_amt=0.6, noise_band=(1500, 6000), seed=360), 66 / 24.0, gain_db=-30)
scr = np.sin(2 * np.pi * 100 * ft) + 0.4 * np.sin(2 * np.pi * 300 * ft)
hall += np.stack([scr, scr], 1).astype(np.float32) * (db(-55) * np.clip((ft - 2.75) / 0.4, 0, 1))[:, None]
station = (sta + hall) * np.clip((5.05 - ft) / 0.5, 0, 1)[:, None]          # (post/remix.py fades the film in)
film["station"] = station

# ------------------------------------------------------------------ the reveal: the screen's power thrown, echoing down the hall
# Two CC0 recordings from freesound.org (audio/sfx/README.md): EchoCinematics' "Kill Switch (Large Breaker Switch)",
# two semitones down for weight, and jessepash's "Switch.Big.Power" (a 50 A breaker in a concrete shop) for its metal
# snap and the transformer buzz after it. Onset on bar -1 (3.0 s), with the score's reveal hit, as the express's
# tail clears the screen (Clack first flickers through its last windows at 2.71 s). The hall's two ends, 77 m either
# side, send it back a beat later (the round trip, 0.45 s) and again and again, from alternate ends, each duller;
# the white tile rings under it all. It dies away under the push, into the titles.
T_REVEAL, BEAT_S = 3.0, 0.45
SFXD = os.path.join(ROOT, "audio", "sfx")


def onset(x, frac=0.25):
    """The first sample at frac of the peak, less 3 ms."""
    m = np.abs(x).max(1) if x.ndim == 2 else np.abs(x)
    return max(0, int(np.argmax(m > frac * m.max())) - int(0.003 * SR))


ks = load(os.path.join(SFXD, "freesound-131599-kill-switch-large-breaker.mp3"))
ks = pitched(ks, 2 ** (-2 / 12))
ks = ks[onset(ks):]
ks /= np.abs(ks).max()
sp = load(os.path.join(SFXD, "freesound-139970-switch-big-power.mp3"))
sp = sp[onset(sp):][:int(SR * 3.2)]
sp *= np.clip((3.2 - np.arange(sp.shape[0]) / SR) / 1.8, 0, 1)[:, None]          # the buzz fades
sp = spectrum_filter(sp, lo=110, order=1)
sp /= np.abs(sp).max()
n_dry = max(ks.shape[0], sp.shape[0])
dry = np.zeros((n_dry, 2), np.float32)
dry[:ks.shape[0]] += ks
dry[:sp.shape[0]] += sp * db(-5)
rv = np.zeros((n_dry + int(SR * 3.0), 2), np.float32)
rv[:n_dry] += dry
for k, (g, hi, pan) in enumerate(((-6, 5200, -0.45), (-10.5, 3600, 0.45), (-15, 2500, -0.45), (-20, 1700, 0.45)), 1):
    e = reverb(spectrum_filter(dry, lo=140, hi=hi), decay=0.35, wet=0.55, hi=hi, predelay=0.004, seed=380 + k)
    place(rv, e, k * BEAT_S, gain_db=g, pan=pan)
rv = reverb(rv, decay=3.0, wet=0.4, hi=6500, predelay=0.02, seed=385)
reveal = np.zeros((FN, 2), np.float32)
fplace(reveal, rv, T_REVEAL)
reveal *= (0.5 + 0.5 * np.cos(np.pi * np.clip((ft - 4.6) / 0.8, 0, 1)))[:, None]
film["reveal"] = reveal

# ------------------------------------------------------------------ the ident: played by the billboard into the hall
# blender/prod/station.py: its frame i is on the screen at station frame i - 42, edit time (i - 43) / 24; the film
# starts on its frame 10 (its sound starts on 19). The screen's speakers: a little band-limited, in the tiled hall.
IDENT_T = -43 / 24
idv = spectrum_filter(load(os.path.join(ROOT, "blender", "assets", "ident.mov")), lo=70, hi=12000, order=1)
idv = reverb(idv, decay=2.1, wet=0.22, hi=6500, predelay=0.03, seed=304)
ident = np.zeros((FN, 2), np.float32)
fplace(ident, idv, IDENT_T)
film["ident"] = ident


# ------------------------------------------------------------------ fx: the push, the titles, the overlays
def whoosh(dur, peak, f_lo=250, f_hi=4500, pan0=0.0, pan1=0.0, seed=0, tail=0.18):
    """Air past the lens: band noise whose centre climbs to the peak and falls after, panned across."""
    n = int(SR * dur); tt = np.arange(n) / SR
    e = np.where(tt < peak, (tt / peak) ** 2.4, np.exp(-(tt - peak) / tail))
    nz = noise(n, "pink", seed)
    out = np.zeros(n, np.float32)
    bands = 10
    for i in range(bands):
        c = f_lo * (f_hi / f_lo) ** (i / (bands - 1))
        w = np.clip(1 - np.abs(e * (bands - 1) - i), 0, 1)
        out += spectrum_filter(nz, c / 1.7, c * 1.7) * w
    out *= e / (np.abs(out).max() + 1e-9)
    return out[:, None] * pan_gains(np.interp(tt, [0, peak, dur], [pan0, 0.5 * (pan0 + pan1), pan1]))


def glitch(dur, seed):
    """Digital failure: hard-gated buzz, bit-crushed noise, dropouts, in 12-50 ms slices."""
    g = np.random.default_rng(seed); n = int(SR * dur); out = np.zeros(n, np.float32); i = 0
    while i < n:
        L = int(SR * g.uniform(0.012, 0.05)); tt = np.arange(L) / SR; kind = g.choice(3, p=[0.4, 0.38, 0.22])
        if kind == 0:
            f = g.uniform(55, 190); x = np.sign(np.sin(2 * np.pi * f * tt)) * 0.6
        elif kind == 1:
            x = g.standard_normal(L); hold = g.integers(4, 24); x = np.repeat(x[::hold], hold)[:L] * 0.5
        else:
            x = np.zeros(L)
        out[i:i + L] = x[:n - i]; i += L
    return spectrum_filter(out, lo=60, hi=9000)


fx = np.zeros((FN, 2), np.float32)
ws = load(os.path.join(SFX, "whoosh-short.mp3"))
ck = load(os.path.join(SFX, "click-soft.mp3"))
fplace(fx, whoosh(1.15, 1.0, 200, 5200, seed=401, tail=0.06), 5.0 - 1.0, gain_db=-13)            # the push into the screen
for at, g, p in ((6.12, -14, 0.4), (7.03, -14, -0.3), (7.80, -20, 0.5)):                       # the titles' whips
    fplace(fx, ws, at - 0.164, gain_db=g, pan=p)
fplace(fx, whoosh(0.85, 0.66, 160, 4200, pan0=-0.2, pan1=0.1, seed=402, tail=0.08), 8.30, gain_db=-12)   # the screens fly in
gl = glitch(0.13, 410); fplace(fx, gl, 329 / 24.0, gain_db=-21)                                   # No signal: in,
fl = glitch(0.38, 411) * np.interp(np.arange(int(SR * 0.38)), [0, int(SR * 0.38)], [0.25, 0.4]).astype(np.float32)
fplace(fx, fl, 329 / 24.0 + 0.13, gain_db=-28)                                                     # flickering,
fplace(fx, glitch(0.22, 412), (329 + 12) / 24.0, gain_db=-20)                                      # out
for a0 in (374, 698):                                                                             # the keycaps pop in
    for k in (3.0, 5.5):
        fplace(fx, ck, (a0 + k) / 24.0 - 0.05, gain_db=-22, pan=-0.6)
for at, g in ((39.9, -22), (40.80, -15), (42.60, -15)):                                           # the Drop's whips
    fplace(fx, ws, at - 0.164, gain_db=g, pan=0.3)
film["fx"] = fx

# ------------------------------------------------------------------ s09: outside, the express out of a tunnel
# blender/prod/portal.py: the camera 57.5 m from the track; the portal at x = -12.5 (left of centre); a 3-car train
# (52.2 m) at 50 m/s whose nose comes out 0.9 s into the shot (44.4 s, bar 22) and whose tail leaves the frame at
# 46.11 s; pantograph arcs on frames 41, 42 and 50; the signal drops to red on frame 52. Sound is laid to picture
# (no 0.17 s travel delay), with the doppler shift of a moving line source.
V9, T_OUT9, XP9, L9, R9 = 50.0, 0.9, -12.5, 52.2, 57.5
u9 = ft - T9
on9 = (ft >= T9) & (ft < T_SHUT1)
nose9 = XP9 + V9 * (u9 - T_OUT9)
tail9 = nose9 - L9
ext = np.zeros((FN, 2), np.float32)
a9, b9 = np.maximum(tail9, XP9), np.maximum(nose9, XP9)          # the part out in the open radiates freely
I9 = (np.arctan(b9 / R9) - np.arctan(a9 / R9)) / R9
I9n = I9 / (2 * np.arctan(L9 / 2 / R9) / R9)
brg9 = np.where(I9 > 1e-7, (1 / np.hypot(a9, R9) - 1 / np.hypot(b9, R9)) / (I9 + 1e-12), XP9 / np.hypot(XP9, R9))
g9 = pan_gains(brg9 * 0.9)
# the bore: heard through the portal, rising as the nose comes up it, gone once the tail is out
inside = np.clip(XP9 - nose9, 0, None)
mouth = np.exp(-inside / 22.0) * np.where(tail9 < XP9, 1.0, np.exp(-(tail9 - XP9) / 12.0))
mouth *= np.clip(u9 / 0.25, 0, 1)
bore = norm_rms(spectrum_filter(fnoise("brown", 500), lo=26, hi=420), -15)
bore += norm_rms(spectrum_filter(fnoise("pink", 501), lo=200, hi=1600), -24)
bore = reverb(bore * (mouth * (1 + 0.2 * np.sin(2 * np.pi * 7.1 * ft)))[:, None], decay=1.6, wet=0.45, hi=1800, seed=502)
ext += bore * pan_gains(np.full(FN, 0.9 * XP9 / np.hypot(XP9, R9)))
# the tunnel boom as the nose comes out (the pressure wave it pushed up the bore), and the burst of air
fplace(ext, burst(1.4, 46, 24, 0.32, noise_amt=0.7, noise_band=(50, 500), seed=503), T9 + T_OUT9 - 0.02, gain_db=-5, pan=-0.2)
fplace(ext, whoosh(1.1, 0.12, 180, 3800, pan0=-0.3, pan1=0.2, seed=504, tail=0.35), T9 + T_OUT9 - 0.12, gain_db=-14)
# in the open: rumble through the ground, wheel and rail roar, traction motors (doppler), air along the cars
rum9 = norm_rms(spectrum_filter(fnoise("brown", 510), lo=22, hi=180), -14)
roar9 = norm_rms(spectrum_filter(fnoise("pink", 511), lo=260, hi=6200, order=1), -17)
air9 = norm_rms(spectrum_filter(fnoise("pink", 512, width=0.95), lo=160, hi=2800), -21)
ext += rum9 * (np.sqrt(I9n) * (1 + 0.18 * np.sin(2 * np.pi * 11.3 * ft)))[:, None] * g9
ext += roar9 * (I9n ** 0.8)[:, None] * g9
ext += air9 * I9n[:, None] * g9
dop9 = 1 / (1 + V9 * brg9 / C_SOUND)
for f0, a0 in ((1240, 1.0), (2480, 0.3), (826, 0.55)):
    ph = 2 * np.pi * np.cumsum(f0 * dop9) / SR
    tone = np.sin(ph + 0.5 * np.sin(2 * np.pi * 37 * ft)).astype(np.float32)
    ext += (tone * db(-31) * a0 * np.sqrt(I9n))[:, None] * g9
# every axle over the rail joints in the open (joints every 25 m; 12 axles)
for c in range(3):
    for ax in (1.6, 4.1, 12.9, 15.4):
        s_ax = 17.6 * c + ax
        for xj in np.arange(XP9 + 6.0, 80.0, 25.0):
            tj = T9 + T_OUT9 + (xj - XP9 + s_ax) / V9
            if not (T9 <= tj < T_SHUT1): continue
            d = np.hypot(xj, R9)
            hit = burst(0.16, 130, 75, 0.03, noise_amt=1.2, noise_band=(500, 5200), seed=int(1000 * tj))
            fplace(ext, hit, tj, gain_db=20 * np.log10(R9 / d) - 13 + rng.normal(0, 1.0), pan=0.9 * xj / d)
# the pantograph arcs: a snap, a crackle and a breath of mains buzz, from the middle car (centre frame)
for f, g in ((41, -12), (42, -20), (50, -15)):
    ta = T9 + (f - 1) / 24
    n = int(SR * 0.22); tt = np.arange(n) / SR
    crack = spectrum_filter(rng.standard_normal(n).astype(np.float32), lo=1800, hi=12000)
    crack *= (np.exp(-tt / 0.018) + 0.35 * (rng.random(n) < 0.02) * np.exp(-tt / 0.08)).astype(np.float32)
    buzz9 = (np.sign(np.sin(2 * np.pi * 100 * tt)) * np.exp(-tt / 0.05) * 0.25).astype(np.float32)
    snap = crack / (np.abs(crack).max() + 1e-9) + buzz9 + 0.6 * burst(0.22, 90, 50, 0.04)
    fplace(ext, reverb(snap, decay=1.1, wet=0.35, hi=7000, seed=f), ta, gain_db=g, pan=rng.uniform(-0.1, 0.1))
# the signal drops to red: a relay clunk at the post
fplace(ext, burst(0.09, 420, 260, 0.012, noise_amt=0.8, noise_band=(600, 3000), seed=520), T9 + 51 / 24, gain_db=-31, pan=-0.05)
# the wake: turbulent air going away to the right after the tail
T_TAIL9 = T9 + T_OUT9 + (L9 + 21.0) / V9
wake = norm_rms(spectrum_filter(fnoise("pink", 521, width=0.9), lo=120, hi=2400), -22)
ext += wake * (np.clip((ft - T_TAIL9 + 0.5) / 0.5, 0, 1) * np.exp(-np.clip(ft - T_TAIL9, 0, None) / 0.7))[:, None] \
    * pan_gains(np.full(FN, 0.55))
# rain on the embankment, the grass, the ditch: steady hiss and close drops; wind low under it
rain9 = norm_rms(spectrum_filter(fnoise("pink", 530, width=0.9), lo=600, hi=9500), -33)
rain9 += norm_rms(spectrum_filter(fnoise("white", 531, width=0.95), lo=3500, hi=11000), -40)
drops9 = np.zeros((FN, 2), np.float32)
for tk in rng.uniform(T9, T_SHUT1, rng.poisson(160 * (T_SHUT1 - T9))):
    n = int(SR * 0.014)
    e = np.exp(-np.arange(n) / (SR * rng.uniform(0.0015, 0.004)))
    fplace(drops9, (rng.standard_normal(n) * e).astype(np.float32), tk, gain_db=rng.normal(-37, 4), pan=rng.uniform(-1, 1))
rain9 += spectrum_filter(drops9, lo=500, hi=10000)
rain9 += norm_rms(spectrum_filter(fnoise("brown", 532), lo=25, hi=220), -42)
ext += rain9
ext = ext * on9[:, None]
ext *= (np.clip((ft - T9) / 0.01, 0, 1) * (0.5 + 0.5 * np.cos(np.pi * np.clip((ft - T_SHUT0) / (T_SHUT1 - T_SHUT0), 0, 1))))[:, None]
film["exterior"] = ext

# ------------------------------------------------------------------ the sting on the card
sting = np.zeros((FN, 2), np.float32)
fplace(sting, load(os.path.join(SFX, "logo-sting.wav")), T_CLACK - 1.46, gain_db=-4)               # onset on the clack
film["sting"] = sting

mix = np.zeros((FN, 2), np.float32)
for x in film.values():
    mix += x
peak = np.abs(mix).max()
print("pre-master peak dBFS", round(20 * np.log10(peak), 2))
os.makedirs(os.path.join(ROOT, "audio", "mix_stems"), exist_ok=True)
for k, x in film.items():
    sf.write(os.path.join(ROOT, "audio", "mix_stems", k + ".wav"), x, SR, subtype="FLOAT")
sf.write(os.path.join(ROOT, "audio", "mix_raw.wav"), mix, SR, subtype="FLOAT")
print("wrote audio/mix_raw.wav and", len(film), "stems")
