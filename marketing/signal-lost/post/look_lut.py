"""Bake the film's look (post/assemble.py look(), strength 1) into a 3D LUT: post/look.cube (33^3, sRGB in/out).

The look is a per-pixel colour transform on display-referred sRGB, so the LUT is exact up to interpolation.
Use it to preview the grade with ffmpeg, or in an editor / NLE on other material:

  python3 post/look_lut.py
  ffmpeg -i in.mp4 -vf lut3d=file=post/look.cube:interp=tetrahedral out.mp4
"""
import os, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from assemble import look

N = 33
v = np.linspace(0, 1, N, dtype=np.float32)
b, g, r = np.meshgrid(v, v, v, indexing="ij")                 # .cube order: red changes fastest
rgb = np.stack([r, g, b], -1).reshape(-1, 3)
out = np.clip(look(rgb[None], 1.0)[0], 0, 1)
path = os.path.join(HERE, "look.cube")
with open(path, "w") as f:
    f.write('TITLE "Signal Lost: fluorescent green"\n')
    f.write("# made by post/look_lut.py from post/assemble.py look(); sRGB in, sRGB out\n")
    f.write(f"LUT_3D_SIZE {N}\nDOMAIN_MIN 0.0 0.0 0.0\nDOMAIN_MAX 1.0 1.0 1.0\n")
    for p in out: f.write(f"{p[0]:.6f} {p[1]:.6f} {p[2]:.6f}\n")
print("wrote", path)
