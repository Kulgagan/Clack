"""Balance the stems from sound.py and master: audio/mix_stems/*.wav -> audio/mix.wav (-16 LUFS, -1.5 dBTP).

Balance (measured, not heard): the moving train sits under the voices, the rain leads in the s01 close-up,
the control+option press is the loudest close sound before the voices, the sting punctuates the card.
"""
import os, subprocess, json, re
import numpy as np
import soundfile as sf

HERE = os.path.dirname(os.path.abspath(__file__))
A = os.path.join(HERE, "..", "audio")
S = {n: sf.read(os.path.join(A, "mix_stems", n + ".wav"), dtype="float32")[0]
     for n in ("train", "tunnel", "rain", "room", "foley", "passenger", "clack", "sting")}
SR = 48000
N = S["train"].shape[0]
t = np.arange(N) / SR
db = lambda x: 10 ** (x / 20)


def env(times, gains_db):
    return db(np.interp(t, times, gains_db))[:, None].astype(np.float32)


mix = (S["train"] * db(-3.5)
       + S["tunnel"]
       + S["rain"] * env([0, 3.7, 4.2, 50], [6.0, 6.0, 2.0, 2.0])     # s01: the rain on the glass is the shot
       + S["room"]
       + S["foley"] * env([0, 11.6, 11.8, 12.3, 12.5, 25.1, 25.3, 25.7, 25.9, 50], [0, 0, 4, 4, 0, 0, 3, 3, 0, 0])
       + S["passenger"] + S["clack"]
       + S["sting"] * db(3.0))
raw = os.path.join(A, "mix_bal.wav")
sf.write(raw, mix, SR, subtype="FLOAT")

# two-pass loudnorm, linear where the peaks allow it
LIM = "alimiter=limit=0.355:attack=1:release=80:level=0"     # catch the clack/sting/whump peaks first (-9 dB)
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
