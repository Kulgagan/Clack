"""s03 insert: a macro of the laptop's menu bar as the Wi-Fi arcs empty.

Takes the true Retina pixels shot by `node screens/seq.js clip wifi 9.25 18` and builds the look of a lens
pressed close to an LCD: every screen pixel becomes three RGB sub-pixel stripes with dark gaps, the black
bezel sits above the menu bar, the focal plane is tilted (sharp at the icon, soft to the sides), bright
sub-pixels bloom, and the camera pushes in slowly. Writes renders/s03w/0001.png... at 1920x804.
"""
import os, sys, glob
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "screens", "seq", "wifi")
OUT = os.path.join(HERE, "..", "renders", "s03w")
F = 12                      # output pixels per screen pixel on the canvas
W, H = 1920, 804


def lin(a): return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
def srgb(a): a = np.clip(a, 0, 1); return np.where(a <= 0.0031308, a * 12.92, 1.055 * a ** (1 / 2.4) - 0.055)


def box(a, r, axis):
    if r < 1: return a
    pad = [(0, 0)] * a.ndim; pad[axis] = (r + 1, r)
    c = np.cumsum(np.pad(a, pad, mode="edge"), axis=axis, dtype=np.float64)
    hi = np.take(c, np.arange(2 * r + 1, c.shape[axis]), axis=axis)
    lo = np.take(c, np.arange(0, c.shape[axis] - 2 * r - 1), axis=axis)
    return ((hi - lo) / (2 * r + 1)).astype(np.float32)


def blur(a, sigma):
    """Gaussian-ish: three box passes per axis."""
    r = int(round(np.sqrt(12 * sigma * sigma / 3 + 1) / 2 - 0.5)) if sigma > 0.6 else 0
    for _ in range(3):
        a = box(box(a, r, 0), r, 1)
    return a


def subpixel_mask(h, w):
    """RGB stripes, 1 px gaps between stripes, a dark row between pixel rows; softened like optics do."""
    m = np.zeros((F, F, 3), np.float32)
    for c in range(3):
        m[1:F - 1, c * 4 + 1:c * 4 + 4, c] = 1.0
    m = np.tile(m, (h, w, 1))
    return blur(m, 0.9) * 3.0


def main():
    files = sorted(glob.glob(os.path.join(SRC, "*.png")))
    os.makedirs(OUT, exist_ok=True)
    first = np.asarray(Image.open(files[0]).convert("RGB"))
    sh, sw = first.shape[:2]
    ch = int(round(sw / 2.39))                       # canvas rows in screen pixels (bezel padded on top)
    pad = ch - sh
    mask = subpixel_mask(ch, sw)
    yy, xx = np.mgrid[0:ch * F, 0:sw * F].astype(np.float32)
    cx, cy = sw * F / 2, ch * F / 2
    # tilted focal plane: sharp in a band through the icon, soft toward the sides
    d = np.abs(xx - cx) / (sw * F)
    wsoft = np.clip((d - 0.10) / 0.32, 0, 1) ** 1.3
    bezel = np.zeros((ch * F, sw * F), bool); bezel[:pad * F] = True
    # matte bezel: near-black with a faint diagonal sheen of the carriage light
    sheen = 0.0012 + 0.0035 * np.exp(-((xx - 0.3 * sw * F) / (0.5 * sw * F)) ** 2) * (yy < pad * F)
    n = len(files)
    for i, f in enumerate(files):
        im = np.asarray(Image.open(f).convert("RGB")).astype(np.float32) / 255.0
        canvas = np.zeros((ch, sw, 3), np.float32); canvas[pad:] = lin(im)
        up = np.repeat(np.repeat(canvas, F, 0), F, 1) * mask
        up[bezel] = sheen[bezel][:, None]
        sharp = blur(up, 1.1)
        soft = blur(up, 7.0)
        img = sharp * (1 - wsoft[..., None]) + soft * wsoft[..., None]
        # bloom from the lit sub-pixels, plus a soft halo
        hi = np.clip(img - 0.55, 0, None)
        img = img + 0.30 * blur(hi, 10) + 0.18 * blur(hi, 40)
        # exposure: an LCD this close reads a touch hot
        img *= 0.9
        # slow push-in toward the icon with a little handheld drift
        t = i / max(n - 1, 1)
        z = 1.0 + 0.055 * (3 * t * t - 2 * t * t * t)
        jx = 6.0 * np.sin(2.1 * i / 24 * 6.28 + 0.4); jy = 3.0 * np.sin(1.3 * i / 24 * 6.28 + 1.1)
        cw = (sw * F) / z * 0.985; chh = cw * H / W
        x0 = cx - cw / 2 + jx; y0 = cy - chh / 2 + jy
        pim = Image.fromarray((srgb(img) * 255 + 0.5).astype(np.uint8))
        pim = pim.resize((W, H), Image.LANCZOS, box=(x0, y0, x0 + cw, y0 + chh))
        pim.save(os.path.join(OUT, f"{i + 1:04d}.png"))
    print("wrote", n, "frames to", OUT)


if __name__ == "__main__":
    main()
