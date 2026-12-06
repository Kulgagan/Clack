"""Cut, grade and encode Signal Lost: renders + title sequences + overlays + end card + audio/mix.wav -> signal-lost.mp4.

  python3 post/assemble.py                 # final: 1920x1080 (2.39:1 letterboxed), H.264, AAC
  python3 post/assemble.py --draft         # half size, placeholders for shots not rendered yet
  python3 post/assemble.py --frames 400,620 --stills   # graded stills of film frames, for checking

The look, on the display-referred AgX renders and the Remotion screens alike: per-shot exposure/warmth,
halation (red-orange glow around hot lights, as film's base reflects them), a soft bloom, a gentle vignette,
then the film's colour: the green cast of a fluorescent-lit station (a little desaturated, teal-green
shadows, green mids, cream highlights, a soft S-curve) and luminance-weighted grain made at half resolution
so it clumps like film grain. Overlays (RGBA, from motion/) go into the picture before the halation and grain.
"""
import os, sys, subprocess, math
from multiprocessing import Pool
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
R = os.path.join(ROOT, "renders")
SEQ = os.path.join(ROOT, "screens", "seq")
W, H, BAR = 1920, 804, 138

# the edit: (source, frames) with frames either a count (1..n) or a list of source frames. Times below are on the
# edit clock, which the music, the sound and the overlays keep: edit frame 1 (0.0 s) is s00's first frame. Before it
# comes the pre-roll, PRE frames of s00i (the station before the train, the creator ident on its billboard: station
# frames -32..0), and the film starts HEAD frames into the edit, here before it: film time = edit time - HEAD / 24.
# START frames of the concatenated sources are trimmed off the front (none now). 1210 + 33 = 1243 frames, 51.79 s.
PRE = 33
HEAD = -PRE
START = HEAD + PRE
EDIT = [("s00i", 49),                                   # -0:01.38 station, the ident on the billboard (s00 -32..16)
        ("s00", list(range(17, 121))),                  # 0:00.67 the train, the logo, the push
        ("open", 96),                                   # 0:05.0 titles (Remotion), into the laptop screen
        ("s02b", 72),                                   # 0:09.0 pull back from the screen into the carriage
        ("s03", 30), ("s03w", 18),                      # 0:12.0 tunnel, Wi-Fi dies
        ("s04", 72), ("s05", 288), ("s06", 168),        # 0:14.0 ask, answer, dictate
        ("s07", 72), ("s08", 108),                      # 0:36.0 out of the tunnel, the city under the Drop titles
        ("s09", 98),                                    # 0:43.5 outside: the express out of a tunnel, side-on, then "Offline."
        ("card", 68)]                                   # 0:47.58 the end card (clack on 48.45)
# overlays: (sequence in screens/seq, first edit frame (1-based), frames)
OVERLAYS = [("NoSignal", 330, 18), ("KeysAsk", 375, 54), ("KeysDictate", 699, 60), ("Drop", 937, 108),
            ("Offline", 1110, 33)]
# per-shot grade: exposure in stops, warmth (+ warmer), halation amount, strength of the film's look
GRADE = {
    "s00": dict(exp=0.10, warm=0.00, look=1.15), "s00i": dict(exp=0.10, warm=0.00, look=1.15),
    "s02b": dict(exp=0.20, warm=0.02), "s03": dict(exp=0.15, warm=0.0),
    "s03w": dict(exp=0.0, warm=0.0), "s04": dict(exp=0.15, warm=0.02), "s05": dict(exp=0.05, warm=0.02),
    "s06": dict(exp=0.20, warm=0.02), "s07": dict(exp=0.35, warm=0.03), "s08": dict(exp=0.30, warm=0.02),
    "s09": dict(exp=0.25, warm=0.0),
    "card": dict(exp=0.0, warm=0.0, hal=0.3, look=0.45),   # large white type: keep the glow to a breath
}
TITLES = dict(exp=0.0, warm=0.0, hal=0.45, look=1.0)
LOOK = dict(sat=0.84, shadow=(-0.006, 0.016, 0.010), mid=(-0.018, 0.016, -0.014), high=(0.004, 0.0, -0.030),
            curve=0.10)


def gparams(name, i):
    """The grade of one frame. The titles open on the station's last frame and land on s02b's first, so
    their grade starts as s00's, ends as s02b's, and is the titles' own in between."""
    keys = ("exp", "warm", "hal", "look")
    dflt = dict(exp=0.0, warm=0.0, hal=1.0, look=1.0)
    get = lambda g: {k: g.get(k, dflt[k]) for k in keys}
    if name != "open": return get(GRADE.get(name, {}))
    a, t, b = get(GRADE["s00"]), get(TITLES), get(GRADE["s02b"])
    u = min(1.0, max(0.0, (i - 8) / 6.0))              # plate gone by frame 8: ease to the titles' grade
    v = min(1.0, max(0.0, (i - 81) / 6.0))             # the screens fly in from 79; the plate lands on 96
    return {k: (a[k] * (1 - u) + t[k] * u) * (1 - v) + b[k] * v for k in keys}


def src_path(name, i):
    if name == "card": return os.path.join(SEQ, "endcard", f"{i:04d}.png")
    if name == "open": return os.path.join(SEQ, "Open", f"{i:04d}.png")
    return os.path.join(R, name, f"{i:04d}.png")


def timeline():
    """[(film frame, source, source frame)] for the whole cut (film frame = edit frame - HEAD)."""
    out, e = [], -PRE
    for name, n in EDIT:
        for i in (range(1, n + 1) if isinstance(n, int) else n):
            e += 1
            if e > HEAD: out.append((e - HEAD, name, i))
    return out


def overlay_path(fno):
    e = fno + HEAD
    for seq, a, n in OVERLAYS:
        if a <= e < a + n:
            return os.path.join(SEQ, seq, f"{e - a + 1:04d}.png")
    return None


def read16(path):
    """Any PNG (8/16-bit, RGB/RGBA) -> float32 RGB(A) in 0..1, keeping 16-bit precision (via ffmpeg)."""
    probe = Image.open(path)
    alpha = probe.mode in ("RGBA", "LA") or "transparency" in probe.info
    w, h = probe.size
    fmt = "rgba64le" if alpha else "rgb48le"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "rawvideo", "-pix_fmt", fmt, "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint16).reshape(h, w, 4 if alpha else 3).astype(np.float32) / 65535.0


def placeholder(name, i, draft):
    im = Image.new("RGB", (W, H), (14, 14, 16))
    d = ImageDraw.Draw(im)
    d.text((40, 30), f"{name}  frame {i}  (not rendered yet)", fill=(120, 120, 128))
    return np.asarray(im).astype(np.float32) / 255.0


def box(a, r, axis):
    if r < 1: return a
    pad = [(0, 0)] * a.ndim; pad[axis] = (r + 1, r)
    c = np.cumsum(np.pad(a, pad, mode="edge"), axis=axis, dtype=np.float32)
    n = a.shape[axis]
    return (np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis) - np.take(c, np.arange(0, n), axis=axis)) / (2 * r + 1)


def blur(a, sigma):
    r = max(1, int(round(math.sqrt(12 * sigma * sigma / 3 + 1) / 2 - 0.5)))
    for _ in range(3): a = box(box(a, r, 0), r, 1)
    return a


def lin(a): return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
def srgb(a): a = np.clip(a, 0, 1); return np.where(a <= 0.0031308, a * 12.92, 1.055 * np.power(a, 1 / 2.4) - 0.055)


yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
VIG = (1 - 0.30 * (((xx - W / 2) / (W / 2)) ** 2 * 0.75 + ((yy - H / 2) / (H / 2)) ** 2 * 0.55) ** 1.4)[..., None]


LUMA = np.array([0.2126, 0.7152, 0.0722], np.float32)


def look(s, k):
    """The film's colour, on display-referred sRGB 0..1: the green of fluorescent tubes on white tile."""
    if k <= 0: return s
    l = (s @ LUMA)[..., None]
    s = l + (s - l) * (1 - (1 - LOOK["sat"]) * k)
    ws, wm, wh = (1 - l) ** 3, 4 * l * (1 - l), l ** 3
    s = s + k * (ws * np.array(LOOK["shadow"], np.float32) + wm * np.array(LOOK["mid"], np.float32)
                 + wh * np.array(LOOK["high"], np.float32))
    s = np.clip(s, 0, 1)
    return s + k * LOOK["curve"] * (s * s * (3 - 2 * s) - s)


def over(x, ov):
    """An RGBA overlay into linear x, blended in sRGB as the browser that drew it would (a 62% scrim darkens
    as designed); light above 1.0 under it is kept, attenuated, for the halation."""
    a = ov[..., 3:4]
    hi = np.clip(x - 1, 0, None)
    return lin(srgb(x) * (1 - a) + ov[..., :3] * a) + hi * (1 - a)


def grade(img, name, i, fno, ov=None):
    g = gparams(name, i)
    x = lin(img[..., :3])
    x = x * (2 ** g["exp"])
    wm = g["warm"]
    x = x * np.array([1 + wm, 1 + wm * 0.25, 1 - wm], np.float32)
    if ov is not None:                                     # titles sit in the picture, under the film effects
        x = over(x, ov)
    # halation + bloom from the hot parts of the frame
    lum = x @ LUMA
    hot = np.clip(lum - 0.55, 0, None)[..., None] * np.clip(x, 0, None) / (lum[..., None] + 1e-4)
    hal = blur(hot, 7) * 0.55 + blur(hot, 22) * 0.45
    x = x + g["hal"] * (hal * np.array([0.30, 0.10, 0.035], np.float32) + blur(hot, 45) * 0.05)
    x = x * VIG
    out = look(srgb(x), g["look"])
    # grain: half-res gaussian, upsampled (clumps), strongest in the mids, a touch of colour
    rs = np.random.default_rng(1000 + fno)
    gn = rs.standard_normal((H // 2, W // 2, 3)).astype(np.float32)
    gn[..., 1] = gn[..., 1] * 0.7 + gn[..., 0] * 0.3; gn[..., 2] = gn[..., 2] * 0.7 + gn[..., 0] * 0.3
    gn = np.asarray(Image.fromarray(((gn * 0.25 + 0.5).clip(0, 1) * 255).astype(np.uint8)).resize((W, H), Image.BILINEAR),
                    np.float32) / 255.0 - 0.5
    l = out.mean(axis=2, keepdims=True)
    amt = 0.022 * (0.35 + 4 * l * (1 - l))
    return np.clip(out + gn * 4 * amt, 0, 1)


def render_frame(job):
    """One film frame -> 1920x1080 RGB bytes (or the size asked for)."""
    fno, name, i, out_w, out_h, draft = job
    p = src_path(name, i)
    if os.path.exists(p) and os.path.getsize(p) > 0:
        img = read16(p)
        if name == "card": img = img[BAR:BAR + H]
    else:
        img = placeholder(name, i, draft)
    op = overlay_path(fno)
    ov = read16(op) if op and os.path.exists(op) else None
    frame = grade(img, name, i, fno, ov)
    full = np.zeros((1080, 1920, 3), np.float32); full[BAR:BAR + H] = frame
    pim = Image.fromarray((full * 255 + 0.5).astype(np.uint8))
    if (out_w, out_h) != (1920, 1080): pim = pim.resize((out_w, out_h), Image.LANCZOS)
    return fno, name, pim.tobytes()


def main():
    draft = "--draft" in sys.argv
    stills = "--stills" in sys.argv
    pick = None
    if "--frames" in sys.argv:
        pick = {int(v) for v in sys.argv[sys.argv.index("--frames") + 1].split(",")}
    out_w, out_h = (960, 540) if draft else (1920, 1080)
    film = os.path.join(ROOT, "signal-lost-draft.mp4" if draft else "signal-lost.mp4")
    tl = timeline()
    print(f"{len(tl)} frames, {len(tl) / 24:.2f} s", flush=True)
    enc = None
    if not stills:
        enc = subprocess.Popen(
            ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{out_w}x{out_h}", "-r", "24",
             "-i", "-", "-i", os.path.join(ROOT, "audio", "mix.wav"),
             "-vf", "scale=out_color_matrix=bt709:out_range=tv",      # convert with the matrix it is tagged with
             "-c:v", "libx264", "-preset", "medium" if draft else "slow", "-crf", "23" if draft else "14",
             "-tune", "film", "-pix_fmt", "yuv420p", "-profile:v", "high", "-color_primaries", "bt709",
             "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv", "-c:a", "aac", "-b:a", "320k", "-shortest",
             "-movflags", "+faststart", film], stdin=subprocess.PIPE)
    jobs = [(fno, name, i, out_w, out_h, draft) for fno, name, i in tl if not pick or fno in pick]
    last = None
    with Pool(int(os.environ.get("JOBS", os.cpu_count() or 2))) as pool:
        for fno, name, data in pool.imap(render_frame, jobs, chunksize=2):
            if stills:
                os.makedirs(os.path.join(R, "stills"), exist_ok=True)
                Image.frombytes("RGB", (out_w, out_h), data).save(os.path.join(R, "stills", f"f{fno:04d}_{name}.png"))
            else:
                enc.stdin.write(data)
            if name != last and last is not None: print(last, "done", flush=True)
            last = name
    print(last, "done", flush=True)
    if enc:
        enc.stdin.close(); enc.wait()
        print("wrote", film)


if __name__ == "__main__":
    main()
