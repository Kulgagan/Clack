"""Balance the stems from sound.py with the score from music.py, and master:
audio/mix_stems/*.wav + audio/music.wav -> audio/mix.wav (-16 LUFS, -1.5 dBTP).

Balance (measured, not heard): the express through the station is the opening's whole sound and the score
waits under it until the reveal; the score leads the titles; the moving train sits under the voices; the
control+option press is the loudest close sound before the voices. The score ducks under every word
(keyed from the voice stems), and leads from the tunnel exit with the train bed pulled back under it.
On the card the sting keeps only its rush and impact; its ringing tail (not in D) gives way to the score's hit.
Outside (s09) the express and the score's second drop share the bar. The stems start with the film, 1.375 s before
the edit clock's 0 (the pre-roll, PRE in post/assemble.py: the ident on the station's billboard); the score, made
from the edit's 0, waits silent through it. mix.wav runs on the film's clock, 51.79 s.
"""
import os, subprocess, json, re
import numpy as np
import soundfile as sf

HERE = os.path.dirname(os.path.abspath(__file__))
A = os.path.join(HERE, "..", "audio")
S = {n: sf.read(os.path.join(A, "mix_stems", n + ".wav"), dtype="float32")[0]
     for n in ("ident", "station", "reveal", "train", "tunnel", "rain", "room", "foley", "passenger", "clack", "fx", "exterior", "sting")}
SR = 48000
N = S["train"].shape[0]
F0 = 33 / 24                                 # the pre-roll: the film starts this long before the edit clock's 0
t = np.arange(N) / SR - F0                   # edit-clock times, as below
db = lambda x: 10 ** (x / 20)


def env(times, gains_db):
    return db(np.interp(t, times, gains_db))[:, None].astype(np.float32)


MUSIC = sf.read(os.path.join(A, "music.wav"), dtype="float32")[0]
MUSIC = np.concatenate([np.zeros((int(round(F0 * SR)), 2), np.float32), MUSIC])[:N]


def ducker(voice, depth_db, thresh_db=-45, look=0.10, hold=0.30, smooth=0.12):
    """Gain that dips by depth_db wherever the voice is active: lookahead and hold, then smoothed."""
    e = np.sqrt(np.convolve((voice ** 2).mean(1), np.ones(2400) / 2400, "same"))
    c = np.concatenate([[0], np.cumsum(e > db(thresh_db))])
    i = np.arange(N)
    act = (c[np.minimum(i + int(look * SR), N)] - c[np.maximum(i - int(hold * SR), 0)]) > 0
    a = act.astype(np.float64); w = int(smooth * SR)
    for _ in range(2):
        cs = np.concatenate([[0], np.cumsum(a)]); a = (cs[np.minimum(i + w // 2, N)] - cs[np.maximum(i - w // 2, 0)]) / w
    return db(depth_db * a)[:, None].astype(np.float32)


T_CLACK, END = 48.45, N / SR - F0
IDENT_DB = -2.0                              # the ident ~4 LU under the express's pass
REVEAL_DB = -2.0                             # Clack's breaker: as loud as the pass; its echoes 4-6 dB over the bed
music = (MUSIC * env([0, 2.9, 3.0, 4.6, 4.8, 8.4, 9.0, 12.4, 12.6, 13.4, 13.8, 36.6, 37.2, 43.4, 43.5, 44.35, 44.4, END],
                      [-6.0, -6.0, -1.0, -3.0, -1.5, -1.5, -3.0, -3.0, -5.0, -5.0, -3.0, -3.0, -1.5, -1.5, -3.0, -3.0, -1.5, -1.5])
         * ducker(S["passenger"] + S["clack"], -5.0))
sting = S["sting"] * env([0, T_CLACK + 0.52, T_CLACK + 0.97, END], [0, 0, -60, -60])

mix = (S["ident"] * db(IDENT_DB)                                            # the screen, before the train
       + S["reveal"] * db(REVEAL_DB)                                          # the screen's power, echoing
       + S["station"] * env([0, 2.95, 3.08, 3.6, END], [0, 0, -9, -6, -6])  # the tail clears: room for the reveal
       + S["train"] * db(-3.5) * env([0, 37.4, 38.4, END], [0, 0, -6, -6])   # the drop: the score takes over
       + S["tunnel"]
       + S["rain"] * db(2.0)
       + S["room"]
       + S["foley"] * env([0, 15.6, 15.8, 16.3, 16.5, 29.1, 29.3, 29.7, 29.9, END], [0, 0, 4, 4, 0, 0, 3, 3, 0, 0])
       + S["passenger"] + S["clack"]
       + S["fx"]
       + S["exterior"] * env([0, 44.3, 44.45, 46.1, 46.2, END], [0, 0, -2, -2, -7, -7])   # the express; under "Offline."
       + sting * db(3.0)
       + music)
# the film is the whole of it (1243 frames); a short fade-in so the cold open does not click
FILM = 1243 / 24
mix = mix[:int(round(FILM * SR))]
assert mix.shape[0] == int(round(FILM * SR))
mix[:int(0.06 * SR)] *= np.linspace(0, 1, int(0.06 * SR), dtype=np.float32)[:, None]
raw = os.path.join(A, "mix_bal.wav")
sf.write(raw, mix, SR, subtype="FLOAT")

# two-pass loudnorm, linear where the peaks allow it
LIM = "alimiter=limit=0.42:attack=1:release=80:level=0"     # catch the clack/sting/whump peaks first (-7.5 dB)
p1 = subprocess.run(["ffmpeg", "-hide_banner", "-i", raw, "-af", LIM + ",loudnorm=I=-16:TP=-1.5:LRA=18:print_format=json",
                     "-f", "null", "-"], capture_output=True, text=True).stderr
m = json.loads(re.search(r"\{[^{}]*\}", p1[p1.rfind("[Parsed_loudnorm"):], re.S).group(0))
print("measured", {k: m[k] for k in ("input_i", "input_tp", "input_lra")})
af = (LIM + ",loudnorm=I=-16:TP=-1.5:LRA=18:linear=true:"
      f"measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:"
      f"measured_thresh={m['input_thresh']}:offset={m['target_offset']}:print_format=json")
p2 = subprocess.run(["ffmpeg", "-hide_banner", "-y", "-i", raw, "-af", af, "-ar", "48000", "-c:a", "pcm_s24le",
                     os.path.join(A, "mix.wav")], capture_output=True, text=True).stderr
m2 = json.loads(re.search(r"\{[^{}]*\}", p2[p2.rfind("[Parsed_loudnorm"):], re.S).group(0))
print("output", {k: m2[k] for k in ("output_i", "output_tp", "output_lra", "normalization_type")})
