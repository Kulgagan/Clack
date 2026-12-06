"""Measure the film with ffmpeg, against what the edit says should be there -> renders/report/.

  python3 post/analyze.py                          # signal-lost.mp4
  python3 post/analyze.py signal-lost-preview.mp4
  python3 post/analyze.py signal-lost-web.mp4 --ref signal-lost.mp4   # + SSIM / PSNR against the master
  python3 post/analyze.py seams s00 40,80          # a shot rendered in chunks: do the chunks cut together?

One video pass over the picture area (the letterbox cropped off): signalstats (levels, saturation per frame),
scdet (scene changes), blackdetect, freezedetect. One audio pass: ebur128 (momentary / short-term loudness,
integrated, LRA, true peak) and silencedetect, plus an onset curve (spectral flux) from the decoded mix.
Then checked against post/assemble.py's edit: every cut where a cut should be, no cut where the picture is meant
to be seamless (station -> titles, titles -> s02b); a sound onset on each hit the score and the sound were
written to; silence where the film goes silent. Writes report.md, levels.png (picture and loudness over time),
spectrum.png, waveform.png and contact.png (one frame a second).
"""
import os, sys, re, json, subprocess
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from assemble import EDIT, HEAD, START, ROOT, R, W, H, BAR

OUT = os.path.join(R, "report")
FPS = 24


def edit_cuts():
    """Film times (s) where one source hands over to the next, with the pair's names."""
    out, f = [], -START
    for (a, n), (b, _) in zip(EDIT, EDIT[1:]):
        f += n if isinstance(n, int) else len(n)
        out.append((f / FPS, a, b))
    return out


SEAMLESS = {("s00i", "s00"), ("s00", "open"), ("open", "s02b"),           # built to cut together invisibly
            ("s09", "card")}                          # "Offline." closes to black; the card opens on black
# sound written to picture: (edit time s, what) -- an onset should be there (film time = edit time - HEAD / FPS)
HITS = [(0.815 - 43 / 24, "the ident: KB (its first hit, 0.815 s into ident.mov)"), (1.0, "the express's nose enters the frame"), (3.0, "reveal: the breaker and the score's hit (bar -1)"), (6.15, "It answers."),
        (7.05, "And points."), (7.95, "Anywhere."), (12.58, "into the tunnel: braam"), (15.93, "control+option press"),
        (37.2, "the drop"), (39.0, "No Wi-Fi."), (39.9, "No cloud."), (41.7, "...your Mac."), (42.6, "Free."),
        (43.05, "Private."), (44.4, "the express bursts out of the tunnel"), (46.2, "Offline."),
        (48.45, "the cursor clacks into the wordmark")]
SILENT = []                                                 # (the tape stop silences the score only)
# no silence allowed: the score carries "Offline." through the black into the clack
CONTINUOUS = [(46.2, 48.45, '"Offline." through the black into the clack')]
HITS = [(t - HEAD / FPS, w) for t, w in HITS]
SILENT = [(a - HEAD / FPS, b - HEAD / FPS, w) for a, b, w in SILENT]
CONTINUOUS = [(a - HEAD / FPS, b - HEAD / FPS, w) for a, b, w in CONTINUOUS]


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def meta_lines(text):
    """ffmpeg metadata=print output -> [{key: value, 't': pts_time}] per frame."""
    frames, cur = [], None
    for line in text.splitlines():
        if line.startswith("frame:"):
            cur = {"t": float(re.search(r"pts_time:(\S+)", line).group(1))}; frames.append(cur)
        elif "=" in line and cur is not None:
            k, v = line.split("=", 1)
            try: cur[k.strip()] = float(v)
            except ValueError: pass
    return frames


def probe(path):
    j = json.loads(run(["ffprobe", "-v", "error", "-count_frames", "-show_entries",
                        "stream=codec_type,codec_name,width,height,r_frame_rate,nb_read_frames,pix_fmt,sample_rate,channels,bit_rate,"
                        "color_range,color_space,color_primaries,color_transfer"
                        ":format=duration,bit_rate,size", "-of", "json", path]).stdout)
    return j


def video_pass(path):
    vf = (f"crop={W}:{H}:0:{BAR},signalstats=stat=brng,scdet=threshold=6,blackdetect=d=0.08:pix_th=0.06,"
          "freezedetect=n=-55dB:d=0.75,metadata=print:file=-")
    p = run(["ffmpeg", "-hide_banner", "-v", "info", "-i", path, "-an", "-vf", vf, "-f", "null", "-"])
    frames = meta_lines(p.stdout)
    black = [(float(a), float(b)) for a, b in re.findall(r"black_start:(\S+) black_end:(\S+)", p.stderr)]
    fs = re.findall(r"freeze_start: (\S+)", p.stderr); fe = re.findall(r"freeze_end: (\S+)", p.stderr)
    freeze = [(float(a), float(fe[i]) if i < len(fe) else None) for i, a in enumerate(fs)]
    return frames, black, freeze


def audio_pass(path):
    p = run(["ffmpeg", "-hide_banner", "-v", "info", "-i", path, "-vn", "-af",
             "ebur128=peak=true:metadata=1,silencedetect=n=-50dB:d=0.25,ametadata=print:file=-", "-f", "null", "-"])
    lo = meta_lines(p.stdout)
    summ = p.stderr[p.stderr.rfind("Summary:"):]
    get = lambda k: float(re.search(k + r":\s+(-?[\d.]+)", summ).group(1))
    summary = dict(I=get("I"), LRA=get("LRA"), TP=get("Peak"))
    ss = [float(x) for x in re.findall(r"silence_start: (\S+)", p.stderr)]
    se = [float(x) for x in re.findall(r"silence_end: (\S+)", p.stderr)]
    sil = [(a, se[i] if i < len(se) else None) for i, a in enumerate(ss)]
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "24000", "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return lo, summary, sil, np.frombuffer(raw, np.float32)


def onset_curve(x, sr=24000, hop=120):
    """Spectral flux (positive change in log magnitude), every 5 ms; returns (times, flux)."""
    n = 1024
    fr = np.lib.stride_tricks.sliding_window_view(np.pad(x, (n // 2, n // 2)), n)[::hop] * np.hanning(n)
    mag = np.log1p(30 * np.abs(np.fft.rfft(fr, axis=1)))
    flux = np.maximum(np.diff(mag, axis=0, prepend=mag[:1]), 0).sum(1)
    flux = flux / (np.median(flux) + 1e-9)
    return np.arange(len(flux)) * hop / sr, flux


IDENT = os.path.join(ROOT, "blender", "assets", "ident.mov")
IDENT_AT = -43 / FPS - HEAD / FPS                  # film time of the ident's first sample (its frame 0)


def ident_lag(pcm, sr=24000):
    """The ident's sound in the film against its own file: the lag (ms) of the best match of their 10 ms energy
    envelopes over its hits (film 0.3-2.2 s), and the correlation there."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", IDENT, "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    ref = np.frombuffer(raw, np.float32)
    hop = sr // 100
    envf = lambda x: np.log10(np.sqrt(np.convolve(x ** 2, np.ones(hop) / hop, "same")[::hop // 4]) + 1e-5)
    a0, a1 = 0.3, 2.2
    fil = envf(pcm[int(a0 * sr):int(a1 * sr)])
    best = None
    for lag_ms in range(-100, 101, 2):
        r0 = a0 - IDENT_AT + lag_ms / 1000
        seg = ref[int(r0 * sr):int(r0 * sr) + int((a1 - a0) * sr)]
        if len(seg) < int((a1 - a0) * sr): continue
        c = np.corrcoef(fil, envf(seg))[0, 1]
        if best is None or c > best[1]: best = (-lag_ms, c)
    return best


def check_hits(t, flux, pcm, sr=24000):
    """For each hit: the strongest onset within 90 ms (its offset), and the level jump into it (dB, 80 ms after
    against the 130 ms before, full band or above 200 Hz, whichever is more), which says whether the hit lands over what was already playing."""
    rows = []
    X = np.fft.rfft(pcm); fr = np.fft.rfftfreq(len(pcm), 1 / sr)
    hp = np.fft.irfft(X / np.sqrt(1 + (200 / np.maximum(fr, 1e-3)) ** 4), len(pcm))   # above the rumble
    rms = lambda x, a0, a1: np.sqrt(np.mean(x[max(0, int(a0 * sr)):int(a1 * sr)] ** 2) + 1e-12)
    jump = lambda x, on: 20 * np.log10(rms(x, on, on + 0.08) / rms(x, on - 0.15, on - 0.02))
    for at, what in HITS:
        w = (t > at - 0.09) & (t < at + 0.09)
        i = np.argmax(np.where(w, flux, -1))
        on = t[i]
        rows.append((at, what, (on - at) * 1000, max(jump(pcm, on), jump(hp, on))))   # in the lows or the highs
    return rows


def plot(frames, lo, flux_t, flux, dur, path):
    Wp, Hp = 2400, 1000
    im = Image.new("RGB", (Wp, Hp), (12, 12, 14)); d = ImageDraw.Draw(im)
    X = lambda tt: int(70 + (Wp - 90) * tt / dur)
    def lane(y0, y1, vals, lo_, hi_, col, ts, width=1):
        vals = [lo_ if v != v else v for v in vals]                       # NaN (silence) -> the floor
        ys = [int(y1 - (y1 - y0) * (min(max(v, lo_), hi_) - lo_) / (hi_ - lo_)) for v in vals]
        d.line(list(zip([X(x) for x in ts], ys)), fill=col, width=width)
    for c, a, b in edit_cuts():
        col = (70, 120, 70) if (a, b) in SEAMLESS else (70, 70, 85)
        d.line([(X(c), 10), (X(c), Hp - 10)], fill=col); d.text((X(c) + 3, 12), b, fill=(160, 160, 170))
    ts = [f["t"] for f in frames]
    d.text((6, 40), "luma", fill=(200, 200, 200))
    for k, col in (("YMAX", (90, 90, 100)), ("YMIN", (90, 90, 100)), ("YAVG", (235, 235, 235))):
        lane(40, 300, [f.get("lavfi.signalstats." + k, 0) for f in frames], 0, 255, col, ts, 2 if k == "YAVG" else 1)
    d.text((6, 320), "sat", fill=(120, 220, 140))
    lane(320, 440, [f.get("lavfi.signalstats.SATAVG", 0) for f in frames], 0, 40, (120, 220, 140), ts, 2)
    d.text((6, 460), "scene", fill=(255, 180, 80))
    lane(460, 580, [f.get("lavfi.scd.score", 0) for f in frames], 0, 40, (255, 180, 80), ts)
    d.text((6, 600), "LUFS", fill=(255, 90, 90))
    tl = [f["t"] for f in lo]
    for y in (-10, -20, -30, -40, -50):
        yy = int(860 - 260 * (y + 60) / 55); d.line([(70, yy), (Wp - 20, yy)], fill=(35, 35, 40)); d.text((30, yy - 6), str(y), fill=(110, 110, 110))
    lane(600, 860, [f.get("lavfi.r128.M", -70) for f in lo], -60, -5, (130, 60, 60), tl)
    lane(600, 860, [f.get("lavfi.r128.S", -70) for f in lo], -60, -5, (255, 90, 90), tl, 2)
    d.text((6, 880), "onset", fill=(120, 170, 255))
    lane(880, 990, list(np.minimum(flux, 12)), 0, 12, (120, 170, 255), list(flux_t))
    for at, _ in HITS: d.line([(X(at), 975), (X(at), 990)], fill=(255, 255, 255), width=2)
    im.save(path)


def report(path, ref=None):
    os.makedirs(OUT, exist_ok=True)
    j = probe(path)
    v = next(s for s in j["streams"] if s["codec_type"] == "video")
    a = next((s for s in j["streams"] if s["codec_type"] == "audio"), None)
    dur = float(j["format"]["duration"])
    expect_frames = sum(n if isinstance(n, int) else len(n) for _, n in EDIT) - START
    frames, black, freeze = video_pass(path)
    lo, loud, sil, pcm = audio_pass(path)
    ft, flux = onset_curve(pcm)
    L = [f"# Signal Lost: measured ({os.path.basename(path)})", ""]
    L += ["## File", f"- {v['codec_name']} {v['width']}x{v['height']} {v['pix_fmt']} {v['r_frame_rate']} fps, "
          f"{v['nb_read_frames']} frames (the edit has {expect_frames}), {dur:.2f} s, "
          f"{int(j['format']['bit_rate']) / 1e6:.1f} Mb/s, {int(j['format']['size']) / 1e6:.1f} MB"]
    if a: L += [f"- {a['codec_name']} {a['sample_rate']} Hz {a['channels']} ch"]
    ok = lambda c: "ok" if c else "CHECK"
    L += ["", "## Loudness (EBU R128)",
          f"- integrated {loud['I']:.1f} LUFS (target -16: {ok(abs(loud['I'] + 16) <= 1)}), LRA {loud['LRA']:.1f} LU, "
          f"true peak {loud['TP']:.1f} dBTP (ceiling -1.0: {ok(loud['TP'] <= -1.0)})"]
    L += ["", "## Silences (below -50 dB for 0.25 s or more)"]
    L += [f"- {s:.2f} - {e:.2f} s" if e else f"- from {s:.2f} s" for s, e in sil] or ["- none"]
    for a0, a1, what in SILENT:
        quiet = any(s <= a0 + 0.15 and (e or dur) >= a1 - 0.15 for s, e in sil)
        L += [f"- expected silent {a0:.2f}-{a1:.2f} s ({what}): {ok(quiet)}"]
    for a0, a1, what in CONTINUOUS:
        gaps = [(s, e) for s, e in sil if s < a1 and (e or dur) > a0]
        L += [f"- expected no silence {a0:.2f}-{a1:.2f} s ({what}): {ok(not gaps)}"]
    L += ["", "## Cuts (scdet) against the edit"]
    sc = [(f["t"], f.get("lavfi.scd.score", 0)) for f in frames]
    scores = np.array([s for _, s in sc]); times = np.array([t for t, _ in sc])
    for c, a_, b_ in edit_cuts():
        w = np.abs(times - c) < 1.5 / FPS
        s = float(scores[w].max()) if w.any() else 0.0
        if (a_, b_) in SEAMLESS:
            L += [f"- {c:6.2f} s {a_} -> {b_}: meant to be seamless, scene score {s:.1f} ({ok(s < 6)})"]
        else:
            L += [f"- {c:6.2f} s {a_} -> {b_}: cut, scene score {s:.1f} ({ok(s >= 6)})"]
    cut_t = [c for c, _, _ in edit_cuts()]
    extra = [(t, s) for t, s in sc if s >= 12 and min(abs(t - c) for c in cut_t) > 1.5 / FPS]
    L += [f"- other big changes (score >= 12, not at a cut; whips, flashes, titles): " +
          (", ".join(f"{t:.2f} s ({s:.0f})" for t, s in extra) if extra else "none")]
    L += ["", "## Black and frozen picture"]
    L += [f"- black {s:.2f}-{e:.2f} s" for s, e in black] or ["- no black stretches"]
    L += [f"- frozen from {s:.2f} s" + (f" to {e:.2f} s" if e else "") for s, e in freeze] or ["- nothing frozen"]
    L += ["", "## Levels (picture area)"]
    ymin = min(f.get("lavfi.signalstats.YMIN", 255) for f in frames)
    ymax = max(f.get("lavfi.signalstats.YMAX", 0) for f in frames)
    brng = np.array([f.get("lavfi.signalstats.BRNG", 0) for f in frames])
    L += [f"- luma extremes over the film: {ymin:.0f}-{ymax:.0f} (single pixels; limited range is 16-235); pixels out "
          f"of broadcast range: mean {100 * brng.mean():.3f}%, worst frame {100 * brng.max():.3f}% "
          f"({ok(brng.max() < 0.01)})",
          f"- colour tags: range {v.get('color_range', '?')}, matrix {v.get('color_space', '?')}, primaries "
          f"{v.get('color_primaries', '?')}, transfer {v.get('color_transfer', '?')} "
          f"({ok(v.get('color_space') == 'bt709' and v.get('color_range') == 'tv')})"]
    fno, rows = -START, []
    for name, n in EDIT:
        k = n if isinstance(n, int) else len(n)
        seg = frames[max(fno, 0):fno + k]; fno += k
        if not seg: continue
        g = lambda key: np.array([f.get("lavfi.signalstats." + key, 0) for f in seg])
        rows.append(f"| {name} | {g('YAVG').mean():.0f} | {g('YLOW').mean():.0f} | {g('YHIGH').mean():.0f} | "
                    f"{g('SATAVG').mean():.1f} | {g('HUEMED').mean():.0f} |")
    L += ["", "| shot | mean luma | 10th pct | 90th pct | mean saturation | median hue (deg) |",
          "|---|---|---|---|---|---|"] + rows
    L += ["", "## Sync: a sound onset on each hit (strongest onset within 90 ms; level jump into it)",
          "| at (s) | what | onset offset (ms) | level jump (dB) |", "|---|---|---|---|"]
    for at, what, off, jump in check_hits(ft, flux, pcm):
        L += [f"| {at:.2f} | {what} | {off:+.0f}{'' if abs(off) <= 42 else '  CHECK'} | {jump:+.1f}{'' if jump >= 3 else '  CHECK'} |"]
    lag, c = ident_lag(pcm)
    L += [f"- the ident's sound against ident.mov (its whole envelope over its hits): {lag:+d} ms, correlation {c:.2f} "
          f"({ok(abs(lag) <= 21 and c > 0.8)})"]
    if ref:
        p = run(["ffmpeg", "-hide_banner", "-i", path, "-i", ref, "-lavfi",
                 f"[0:v]crop={W}:{H}:0:{BAR}[a0];[1:v]crop={W}:{H}:0:{BAR}[b0];[a0]split[a1][a2];[b0]split[b1][b2];"
                 "[a1][b1]ssim;[a2][b2]psnr", "-f", "null", "-"])
        ssim = re.search(r"SSIM .*All:(\S+)", p.stderr); psnr = re.search(r"PSNR .*average:(\S+)", p.stderr)
        L += ["", f"## Against {os.path.basename(ref)}", f"- SSIM {ssim.group(1) if ssim else '?'}, "
              f"PSNR {psnr.group(1) if psnr else '?'} dB (picture area)"]
    # pictures
    plot(frames, lo, ft, flux, dur, os.path.join(OUT, "levels.png"))
    run(["ffmpeg", "-v", "error", "-y", "-i", path, "-lavfi",
         "showspectrumpic=s=2048x600:legend=1:scale=log:fscale=log:stop=16000", os.path.join(OUT, "spectrum.png")])
    run(["ffmpeg", "-v", "error", "-y", "-i", path, "-lavfi",
         "showwavespic=s=2400x300:split_channels=1:colors=0xe0c060|0x60a0e0", os.path.join(OUT, "waveform.png")])
    run(["ffmpeg", "-v", "error", "-y", "-i", path, "-vf",
         f"crop={W}:{H}:0:{BAR},select='not(mod(n\\,24))',scale=384:-1,"
         "drawtext=text='%{pts\\:hms}':x=6:y=6:fontsize=16:fontcolor=white:box=1:boxcolor=black@0.5,tile=5x10",
         "-frames:v", "1", "-fps_mode", "vfr", os.path.join(OUT, "contact.png")])
    md = "\n".join(L) + "\n"
    open(os.path.join(OUT, "report.md"), "w").write(md)
    print(md)
    print("wrote", OUT)


def seams(shot, bounds):
    """SSIM between each pair of consecutive frames of renders/<shot>; a chunk boundary should look like its
    neighbours (a dip there means the chunks differ: a different seed, sample count or scene state)."""
    d = os.path.join(R, shot)
    n = len([f for f in os.listdir(d) if f.endswith(".png")])
    p = run(["ffmpeg", "-hide_banner", "-framerate", "24", "-start_number", "1", "-i", os.path.join(d, "%04d.png"),
             "-framerate", "24", "-start_number", "2", "-i", os.path.join(d, "%04d.png"),
             "-lavfi", "[0:v][1:v]ssim=stats_file=-", "-frames:v", str(n - 1), "-f", "null", "-"])
    s = np.array([float(x) for x in re.findall(r"All:(\S+)", p.stdout)])[:n - 1]
    print(f"{shot}: {len(s)} consecutive pairs, SSIM median {np.median(s):.4f}, min {s.min():.4f} at {s.argmin() + 1}/{s.argmin() + 2}")
    for b in bounds:
        i = b - 1                                          # pair (b, b+1)
        nb = np.r_[s[max(0, i - 4):i], s[i + 1:i + 5]]
        flag = "ok" if s[i] >= nb.min() - 0.01 else "CHECK"
        print(f"  frames {b}/{b + 1}: SSIM {s[i]:.4f}; neighbours {nb.min():.4f}-{nb.max():.4f}  {flag}")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:]]
    if args and args[0] == "seams":
        seams(args[1], [int(x) for x in args[2].split(",")])
    else:
        ref = args[args.index("--ref") + 1] if "--ref" in args else None
        pos = [a for i, a in enumerate(args) if not a.startswith("--") and (i == 0 or args[i - 1] != "--ref")]
        report(os.path.join(ROOT, pos[0]) if pos else os.path.join(ROOT, "signal-lost.mp4"),
               os.path.join(ROOT, ref) if ref else None)
