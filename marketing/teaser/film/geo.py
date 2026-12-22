"""Shapes for the film: the buddy's arrow (from BuddyCursorView.swift) and the logo's arrow, puffed
into a soft solid. The puff solves Poisson's equation inside the outline, so the body swells like
blown glass: thick in the middle, a round edge everywhere."""
import numpy as np

APP = [(0, 0), (18, 7), (9, 9), (7, 18)]                      # the app's arrow, y down, tip at 0,0
# the logo's arrow, traced from assets/Logo with wordmark@2x.png (px), then scaled so the tip is 0,0
LOGO_PX = [(532, 490), (764, 723), (669, 723), (713, 823), (656, 848), (609, 746), (532, 811)]


def round_poly(pts, r, n=14):
    """Fillet every corner of a closed polygon with radius r (shrunk where an edge is short)."""
    P = [np.array(p, float) for p in pts]
    out = []
    for i, p in enumerate(P):
        a, b = P[i - 1], P[(i + 1) % len(P)]
        u, v = (a - p), (b - p)
        lu, lv = np.linalg.norm(u), np.linalg.norm(v)
        u, v = u / lu, v / lv
        ang = np.arccos(np.clip(u @ v, -1, 1))
        t = min(r / np.tan(ang / 2), .45 * lu, .45 * lv)
        rr = t * np.tan(ang / 2)
        c = p + (u + v) / np.linalg.norm(u + v) * rr / np.sin(ang / 2)
        s, e = p + u * t - c, p + v * t - c
        a0, a1 = np.arctan2(s[1], s[0]), np.arctan2(e[1], e[0])
        d = (a1 - a0 + np.pi) % (2 * np.pi) - np.pi
        for k in range(n + 1):
            q = a0 + d * k / n
            out.append(c + rr * np.array([np.cos(q), np.sin(q)]))
    return np.array(out)


def outline(kind='app', r=None):
    if kind == 'app':
        p = np.array(APP, float) / 18
        r = .075 if r is None else r
    else:
        p = np.array(LOGO_PX, float) - np.array(LOGO_PX[0], float)
        p = p / 321.
        r = .03 if r is None else r
    q = round_poly(p, r)
    q[:, 1] *= -1                                             # y up
    return q


def puff(poly, depth=.17, res=150, pad=.14, power=.5, flat=0.):
    """Outline to a closed, smooth, puffed mesh: (verts, faces). depth = half thickness."""
    from matplotlib.path import Path
    from skimage import measure
    from scipy.ndimage import distance_transform_edt, zoom
    from scipy.sparse import coo_matrix
    from scipy.sparse.linalg import spsolve
    lo, hi = poly.min(0) - pad, poly.max(0) + pad
    h = (hi - lo).max() / res
    nx, ny = int((hi[0] - lo[0]) / h) + 1, int((hi[1] - lo[1]) / h) + 1
    X, Y = np.meshgrid(lo[0] + h * np.arange(nx), lo[1] + h * np.arange(ny), indexing='ij')
    # signed distance, exact to the polyline
    seg = np.stack([poly, np.roll(poly, -1, 0)], 1)
    P = np.stack([X.ravel(), Y.ravel()], 1)
    d = np.full(len(P), 1e9)
    for a, b in seg:
        ab = b - a; L = ab @ ab
        if L < 1e-14: continue
        t = np.clip(((P - a) @ ab) / L, 0, 1)
        d = np.minimum(d, np.hypot(*(P - a - t[:, None] * ab).T))
    ins = Path(poly).contains_points(P)
    sd = np.where(ins, d, -d).reshape(nx, ny)
    I = ins.reshape(nx, ny)
    idx = -np.ones((nx, ny), int); idx[I] = np.arange(I.sum())
    ii, jj = np.nonzero(I)
    n = len(ii); rows, cols, vals = [np.arange(n)], [np.arange(n)], [np.full(n, 4.)]
    for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        k = idx[ii + di, jj + dj]; m = k >= 0
        rows.append(np.arange(n)[m]); cols.append(k[m]); vals.append(np.full(m.sum(), -1.))
    A = coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols)))).tocsr()
    u = spsolve(A, np.full(n, h * h))
    U = np.zeros((nx, ny)); U[I] = u
    g = np.gradient(U, h)
    slope = np.hypot(*g)[I & (sd < 2.2 * h)].mean()
    U = np.where(I, U, sd * slope)                            # carry the slope outside, so the edge is clean
    U = U / U.max()
    if flat: U = np.where(U > 0, np.tanh(U * flat) / np.tanh(flat), U * flat / np.tanh(flat))
    Z = np.linspace(-1.12, 1.12, 61)
    F = U[..., None] - np.abs(Z)[None, None] ** (1 / power)
    v, f, _, _ = measure.marching_cubes(F, 0, spacing=(h, h, Z[1] - Z[0]))
    v[:, 0] += lo[0]; v[:, 1] += lo[1]; v[:, 2] = (v[:, 2] - 1.12) * depth
    return v, f[:, ::-1]


def relax(v, f, n=14):
    """Taubin smoothing: takes the grid's ripple off the surface without shrinking it."""
    from scipy.sparse import coo_matrix, diags
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]); e = np.concatenate([e, e[:, ::-1]])
    A = coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(len(v),) * 2).tocsr(); A.data[:] = 1; W = diags(1 / np.asarray(A.sum(1)).ravel()) @ A
    for i in range(n):
        for k in (.55, -.57): v = v + k * (W @ v - v)
    return v
