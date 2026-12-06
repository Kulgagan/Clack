#!/usr/bin/env python3
"""Where the "Offline." knockout's letters land against the centre of the picture.

    python3 post/check_centre.py [frame]          (default: frame 12, after the settle, before the slow grow matters)

Reads screens/seq/Offline/<frame>.png (RGBA, 1920x804): the letters are the holes in the black, so their ink box is
the bounding box of the pixels whose alpha is well below the black's. Prints the box, its centre and the offset from
(960, 402); tune KO_DX / KO_DY in motion/src/Overlays.tsx by minus that offset if it is more than half a pixel.
The grow is about the centre, so a centred box stays centred at every frame.
"""
import os, sys
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
frame = int(sys.argv[1]) if len(sys.argv) > 1 else 12
im = np.asarray(Image.open(os.path.join(HERE, "..", "screens", "seq", "Offline", f"{frame:04d}.png")).convert("RGBA"))
a = im[..., 3].astype(float) / 255
H, W = a.shape
black = np.median(a[:40, :40])                        # the black's alpha in a corner
holes = a < black - 0.35                              # through the letters (the veil keeps a little alpha)
ys, xs = np.nonzero(holes)
x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
print(f"frame {frame}: black alpha {black:.2f}; ink box x {x0}..{x1} y {y0}..{y1} ({x1 - x0}x{y1 - y0})")
print(f"centre ({cx:.1f}, {cy:.1f}); offset from ({W / 2:.0f}, {H / 2:.0f}): dx {cx - W / 2:+.1f} dy {cy - H / 2:+.1f}")
