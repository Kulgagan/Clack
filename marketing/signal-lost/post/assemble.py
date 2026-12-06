"""Cut, grade and encode Signal Lost: renders + insert + supers + end card + audio/mix.wav -> signal-lost.mp4.

  python3 post/assemble.py                 # final: 1920x1080 (2.39:1 letterboxed), H.264, AAC
  python3 post/assemble.py --draft         # half size, placeholders for shots not rendered yet
  python3 post/assemble.py --frames 400,620 --stills   # graded stills of film frames, for checking

The look, on the display-referred AgX renders: per-shot exposure/warmth, halation (red-orange glow
around hot lights, as film's base reflects them), a soft bloom, a gentle vignette, and luminance-weighted
grain made at half resolution so it clumps like film grain. The supers go on before the halation and grain.
"""
import os, sys, subprocess, math
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
R = os.path.join(ROOT, "renders")
SEQ = os.path.join(ROOT, "screens", "seq")
W, H, BAR = 1920, 804, 138

# the edit: (source, frames). 1200 frames = 50 s at 24 fps
EDIT = [("s01", 96), ("s02", 96), ("s03", 30), ("s03w", 18), ("s04", 72), ("s05", 288), ("s06", 168),
        ("s07", 120), ("s08", 168), ("card", 144)]
SUPERS_ON = "s08"
# per-shot grade: exposure in stops, warmth (+ warmer), lift of the deepest blacks
GRADE = {
    "s01": dict(exp=0.15, warm=0.00), "s02": dict(exp=0.20, warm=0.02), "s03": dict(exp=0.15, warm=0.0),
    "s03w": dict(exp=0.0, warm=0.0), "s04": dict(exp=0.15, warm=0.02), "s05": dict(exp=0.05, warm=0.02),
    "s06": dict(exp=0.20, warm=0.02), "s07": dict(exp=0.35, warm=0.03), "s08": dict(exp=0.30, warm=0.02),
    "card": dict(exp=0.0, warm=0.0, hal=0.3),          # large white type: keep the glow to a breath
}


def src_path(name, i):
    if name == "card": return os.path.join(SEQ, "endcard", f"{i:04d}.png")
    return os.path.join(R, name, f"{i:04d}.png")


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


def grade(img, name, fno, sup=None):
    g = GRADE.get(name, {})
    x = lin(img[..., :3])
    x = x * (2 ** g.get("exp", 0.0))
    wm = g.get("warm", 0.0)
    x = x * np.array([1 + wm, 1 + wm * 0.25, 1 - wm], np.float32)
    if sup is not None:                                    # titles sit in the picture, under the film effects
        a = sup[..., 3:4]
        x = x * (1 - a) + lin(sup[..., :3]) * a
    # halation + bloom from the hot parts of the frame
    lum = x @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    hot = np.clip(lum - 0.55, 0, None)[..., None] * np.clip(x, 0, None) / (lum[..., None] + 1e-4)
    hal = blur(hot, 7) * 0.55 + blur(hot, 22) * 0.45
    k = g.get("hal", 1.0)
    x = x + k * (hal * np.array([0.30, 0.10, 0.035], np.float32) + blur(hot, 45) * 0.05)
    x = x * VIG
    out = srgb(x)
    # grain: half-res gaussian, upsampled (clumps), strongest in the mids, a touch of colour
    rs = np.random.default_rng(1000 + fno)
    gn = rs.standard_normal((H // 2, W // 2, 3)).astype(np.float32)
    gn[..., 1] = gn[..., 1] * 0.7 + gn[..., 0] * 0.3; gn[..., 2] = gn[..., 2] * 0.7 + gn[..., 0] * 0.3
    gn = np.asarray(Image.fromarray(((gn * 0.25 + 0.5).clip(0, 1) * 255).astype(np.uint8)).resize((W, H), Image.BILINEAR),
                    np.float32) / 255.0 - 0.5
    l = out.mean(axis=2, keepdims=True)
    amt = 0.022 * (0.35 + 4 * l * (1 - l))
    return np.clip(out + gn * 4 * amt, 0, 1)


def main():
    draft = "--draft" in sys.argv
    stills = "--stills" in sys.argv
    pick = None
    if "--frames" in sys.argv:
        pick = [int(v) for v in sys.argv[sys.argv.index("--frames") + 1].split(",")]
    out_w, out_h = (960, 540) if draft else (1920, 1080)
    film = os.path.join(ROOT, "signal-lost-draft.mp4" if draft else "signal-lost.mp4")
    enc = None
    if not stills:
        enc = subprocess.Popen(
            ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{out_w}x{out_h}", "-r", "24",
             "-i", "-", "-i", os.path.join(ROOT, "audio", "mix.wav"),
             "-c:v", "libx264", "-preset", "medium" if draft else "slow", "-crf", "23" if draft else "14",
             "-tune", "film", "-pix_fmt", "yuv420p", "-profile:v", "high", "-color_primaries", "bt709",
             "-color_trc", "bt709", "-colorspace", "bt709", "-c:a", "aac", "-b:a", "320k", "-shortest",
             "-movflags", "+faststart", film], stdin=subprocess.PIPE)
    fno = 0
    for name, n in EDIT:
        for i in range(1, n + 1):
            fno += 1
            if pick and fno not in pick:
                continue
            p = src_path(name, i)
            if os.path.exists(p) and os.path.getsize(p) > 0:
                img = read16(p)
                if name == "card": img = img[BAR:BAR + H]
            else:
                img = placeholder(name, i, draft)
            sup = None
            if name == SUPERS_ON:
                sp = os.path.join(SEQ, "supers", f"{i:04d}.png")
                if os.path.exists(sp): sup = read16(sp)
            frame = grade(img, name, fno, sup)
            full = np.zeros((1080, 1920, 3), np.float32); full[BAR:BAR + H] = frame
            pim = Image.fromarray((full * 255 + 0.5).astype(np.uint8))
            if draft: pim = pim.resize((out_w, out_h), Image.LANCZOS)
            if stills:
                os.makedirs(os.path.join(ROOT, "renders", "stills"), exist_ok=True)
                pim.save(os.path.join(ROOT, "renders", "stills", f"f{fno:04d}_{name}.png"))
            else:
                enc.stdin.write(pim.tobytes())
        print(name, "done", flush=True)
    if enc:
        enc.stdin.close(); enc.wait()
        print("wrote", film)


if __name__ == "__main__":
    main()
