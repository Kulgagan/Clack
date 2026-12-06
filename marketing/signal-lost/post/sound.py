"""Signal Lost: the sound mix, 50 s, 48 kHz stereo -> audio/mix.wav (and audio/mix_stems/*.wav).

No music bed: the film is carried by the train itself, and every sound follows what the picture does.
The train's speed v(t) and the tunnel come from the shots (blender/prod/shots.py journeys); the voices and
key clacks sit on the times the screen animation uses (screens/anim.html TL, ASK, RAW, SENT).

  rumble    structure-borne low end, ~v^1.1, heavier in the tunnel
  roar      wheel/rail noise, ~v^1.6, +9 dB and reverberant in the tunnel
  joints    the da-dum of each bogie's two axles over 25 m rail joints (near bogie loud, far bogie soft)
  motor     traction inverter whine, pitch with speed, level with |acceleration|
  brakes    squeal and friction as it stops; settle clunk; air brake hiss
  tunnel    pressure whump going in, opening-up rush coming out, drips while stood in the dark
  rain      ticks and hiss on the glass outside the tunnel (the hero in s01)
  room      the carriage HVAC, always there, the only thing left while the train is stuck
  foley     control+option and fn+control presses and releases (key-press.mp3)
  voices    the passenger (Kokoro af_nicole, soft, as on a quiet train) and Clack (Kokoro af_heart, as
            shipped in the app), with a little carriage room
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
CUT_CARD = 44.0                                # end card; the cursor clacks in 1.43 s later
CARD_HIT = CUT_CARD + 1.43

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
    j0, j1 = max(i, 0), min(i + clip.shape[0], N)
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

# ------------------------------------------------------------------ the cut to the card, the sting
cut = np.interp(t, [CUT_CARD - 0.06, CUT_CARD], [1, 0])
cut[t < CUT_CARD - 0.06] = 1
sting = np.zeros((N, 2), np.float32)
st = load(os.path.join(SFX, "logo-sting.wav"))
place(sting, st, CARD_HIT - 1.46, gain_db=-4)                               # sting onset on the clack
stems["sting"] = sting

mix = np.zeros((N, 2), np.float32)
for k in ("train", "tunnel", "rain", "room"):
    stems[k] = stems[k] * (bed_gain * cut)[:, None]
for k, x in stems.items():
    mix += x
# fade in from nothing under the first frame
mix *= np.minimum(1, t / 0.35)[:, None] ** 2
peak = np.abs(mix).max()
print("pre-master peak dBFS", round(20 * np.log10(peak), 2))
os.makedirs(os.path.join(ROOT, "audio", "mix_stems"), exist_ok=True)
for k, x in stems.items():
    sf.write(os.path.join(ROOT, "audio", "mix_stems", k + ".wav"), x, SR, subtype="FLOAT")
sf.write(os.path.join(ROOT, "audio", "mix_raw.wav"), mix, SR, subtype="FLOAT")
print("wrote audio/mix_raw.wav")
