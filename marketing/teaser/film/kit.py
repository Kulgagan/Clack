"""Blender helpers: materials, slabs, letters, and three-key motion baking for true motion blur."""
import math
import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector
import geo

HERE = __file__.rsplit('/', 1)[0]
WALL = Matrix.Rotation(math.pi / 2, 4, 'X')          # local x right, y up, z out of the wall (toward -Y)


def srgb(h):
    h = h.lstrip('#')
    return np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)])


def lin(h):
    v = srgb(h) if isinstance(h, str) else np.asarray(h, float)
    return np.where(v <= .04045, v / 12.92, ((v + .055) / 1.055) ** 2.4)


def _oklab(v):
    l, m, s = np.cbrt([.4122214708 * v[0] + .5363325363 * v[1] + .0514459929 * v[2],
                       .2119034982 * v[0] + .6806995451 * v[1] + .1073969566 * v[2],
                       .0883024619 * v[0] + .2817188376 * v[1] + .6299787005 * v[2]])
    return np.array([.2104542553 * l + .793617785 * m - .0040720468 * s,
                     1.9779984951 * l - 2.428592205 * m + .4505937099 * s,
                     .0259040371 * l + .7827717662 * m - .808675766 * s])


def _unlab(o):
    l, m, s = (o[0] + .3963377774 * o[1] + .2158037573 * o[2]) ** 3, (o[0] - .1055613458 * o[1] - .0638541728 * o[2]) ** 3, (o[0] - .0894841775 * o[1] - 1.291485548 * o[2]) ** 3
    return np.clip([4.0767416621 * l - 3.3077115913 * m + .2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - .3413193965 * s, -.0041960863 * l - .7034186147 * m + 1.707614701 * s], 0, None)


def mixc(a, b, k):
    """Mix two hex colours in OKLab; linear RGB out."""
    A, B = (lin(x) if isinstance(x, str) else np.asarray(x) for x in (a, b))
    return _unlab(_oklab(A) * (1 - k) + _oklab(B) * k)


def mixh(a, b, k):
    """Mix around the hue wheel (OKLCH, always the same way round: warm, rose, violet, blue, green, gold), so a colour never goes grey on its way."""
    p, q = _oklab(lin(a)), _oklab(lin(b)); c0, c1 = np.hypot(*p[1:]), np.hypot(*q[1:]); h0, h1 = np.arctan2(p[2], p[1]), np.arctan2(q[2], q[1])
    h = h0 - ((h0 - h1) % (2 * np.pi)) * k if a != b else h0; c = c0 + (c1 - c0) * k; return _unlab(np.array([p[0] + (q[0] - p[0]) * k, c * np.cos(h), c * np.sin(h)]))


class Mat:
    """A tiny node-graph builder, so a material reads as one expression."""
    def __init__(s, name):
        s.m = bpy.data.materials.new(name); s.m.use_nodes = True
        s.t = s.m.node_tree; s.t.nodes.clear(); s.out = s.t.nodes.new('ShaderNodeOutputMaterial'); s.v = {}

    def n(s, kind, **kw):
        x = s.t.nodes.new('ShaderNode' + kind)
        for k, v in kw.items(): setattr(x, k, v)
        return x

    def put(s, sock, v):
        if isinstance(v, bpy.types.NodeSocket): s.t.links.new(v, sock)
        elif isinstance(v, str): sock.default_value = (*lin(v), 1)
        elif hasattr(v, '__len__') and len(v) == 3 and sock.type == 'RGBA': sock.default_value = (*v, 1)
        else: sock.default_value = v

    def math(s, op, *a, clamp=False):
        x = s.n('Math', operation=op, use_clamp=clamp)
        for i, v in enumerate(a): s.put(x.inputs[i], v)
        return x.outputs[0]

    def smooth(s, v, a, b):
        x = s.n('MapRange', interpolation_type='SMOOTHSTEP')
        for i, q in enumerate((v, a, b)): s.put(x.inputs[i], q)
        return x.outputs[0]

    def mix(s, f, a, b):
        x = s.n('Mix', data_type='RGBA'); s.put(x.inputs[0], f); s.put(x.inputs[6], a); s.put(x.inputs[7], b); return x.outputs[2]

    def scale(s, col, k):
        x = s.n('VectorMath', operation='SCALE'); s.put(x.inputs[0], col); s.put(x.inputs[3], k); return x.outputs[0]

    def add(s, a, b):
        x = s.n('VectorMath', operation='ADD'); s.put(x.inputs[0], a); s.put(x.inputs[1], b); return x.outputs[0]

    def val(s, name, v=0.):
        x = s.n('Value'); x.outputs[0].default_value = v; s.v[name] = x.outputs[0]; return x.outputs[0]

    def rgb(s, name, v='#ffffff'):
        x = s.n('RGB'); x.outputs[0].default_value = (*lin(v), 1); s.v[name] = x.outputs[0]; return x.outputs[0]

    def xyz(s):
        x = s.n('SeparateXYZ'); s.t.links.new(s.n('TexCoord').outputs['Object'], x.inputs[0]); return x.outputs

    def set(s, **kw):
        for k, v in kw.items(): s.v[k].default_value = (*v, 1) if hasattr(v, '__len__') else v

    def bsdf(s, col, rough=.4, **kw):
        p = s.n('BsdfPrincipled'); s.put(p.inputs['Base Color'], col); s.put(p.inputs['Roughness'], rough)
        for k, v in kw.items(): s.put(p.inputs[k.replace('_', ' ')], v)
        return p.outputs[0]

    def done(s, sh):
        s.t.links.new(sh, s.out.inputs[0]); return s.m


# ---- meshes --------------------------------------------------------------------------------------
def new_mesh(name, v, f, mat=None, smooth=True, coll=None):
    m = bpy.data.meshes.new(name); m.from_pydata(np.asarray(v).tolist(), [], [list(q) for q in f]); m.update()
    if smooth: m.polygons.foreach_set('use_smooth', [True] * len(m.polygons))
    if mat: m.materials.append(mat)
    o = bpy.data.objects.new(name, m); (coll or bpy.context.scene.collection).objects.link(o)
    o.rotation_mode = 'QUATERNION'; return o


def slab_geo(w, h, d, r, b, n=12, k=6):
    """A rounded slab centred on 0, its front face at z = 0 and its back at z = -d. b = edge radius."""
    b = min(b, d / 2 * .98, r * .98); ang = np.linspace(0, np.pi / 2, n)
    c = [(w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 1), (-w / 2 + r, -h / 2 + r, 2), (w / 2 - r, -h / 2 + r, 3)]
    rings = [(b * (1 - math.sin(q)), -b * (1 - math.cos(q))) for q in np.linspace(0, math.pi / 2, k)]
    rings += [(b * (1 - math.sin(q)), -d + b * (1 - math.cos(q))) for q in np.linspace(math.pi / 2, 0, k)]
    v = []
    for ins, z in rings:
        for x, y, q in c:
            a = ang + q * np.pi / 2
            v += [(x + (r - ins) * math.cos(t), y + (r - ins) * math.sin(t), z) for t in a]
    m = 4 * n; f = [list(range(m))]
    for j in range(len(rings) - 1):
        for i in range(m): f.append([j * m + i, (j + 1) * m + i, (j + 1) * m + (i + 1) % m, j * m + (i + 1) % m])
    f.append(list(range((len(rings) - 1) * m, len(rings) * m))[::-1])
    return np.array(v), f


def slab(name, w, h, d, r, b, mat, **kw):
    v, f = slab_geo(w, h, d, r, b, **kw); o = new_mesh(name, v, f, mat)
    s = [True] * len(f); s[0] = s[-1] = False; o.data.polygons.foreach_set('use_smooth', s); return o


def torus_geo(R, r, a=160, b=24):
    v = [((R + r * math.cos(q)) * math.cos(p), (R + r * math.cos(q)) * math.sin(p), r * math.sin(q)) for p in np.linspace(0, 2 * np.pi, a, endpoint=False) for q in np.linspace(0, 2 * np.pi, b, endpoint=False)]
    f = [[i * b + j, ((i + 1) % a) * b + j, ((i + 1) % a) * b + (j + 1) % b, i * b + (j + 1) % b] for i in range(a) for j in range(b)]
    return v, f


def tube_geo(path, r, b=20, cap=6):
    """A round-ended tube along a 2D/3D polyline (z = 0 plane)."""
    P = np.array([(*p, 0) if len(p) == 2 else p for p in path], float); T = np.gradient(P, axis=0); T /= np.linalg.norm(T, axis=1)[:, None]
    up = np.array([0, 0, 1.]); rows = []
    for q in np.linspace(0, math.pi / 2, cap, endpoint=False): rows.append((P[0] - T[0] * r * math.cos(q), T[0], r * math.sin(q)))
    rows += [(p, t, r) for p, t in zip(P, T)]
    for q in np.linspace(math.pi / 2, 0, cap, endpoint=False)[1:]: rows.append((P[-1] + T[-1] * r * math.cos(q), T[-1], r * math.sin(q)))
    rows.append((P[-1] + T[-1] * r, T[-1], 1e-4)); rows[0] = (rows[0][0], T[0], 1e-4)
    v = []
    for p, t, rr in rows:
        s = np.cross(t, up); v += [p + rr * (math.cos(a) * s + math.sin(a) * up) for a in np.linspace(0, 2 * np.pi, b, endpoint=False)]
    f = [[i * b + j, i * b + (j + 1) % b, (i + 1) * b + (j + 1) % b, (i + 1) * b + j] for i in range(len(rows) - 1) for j in range(b)]
    return np.array(v), f


# ---- type ----------------------------------------------------------------------------------------
_F = {}


def shape(text, font):
    """HarfBuzz positions (kerning included): [(char, x)], width; em = 1."""
    import uharfbuzz as hb
    if font not in _F: _F[font] = hb.Font(hb.Face(hb.Blob.from_file_path(font)))
    fnt = _F[font]; buf = hb.Buffer(); buf.add_str(text); buf.guess_segment_properties(); hb.shape(fnt, buf, {'kern': True, 'liga': False})
    x, out, u = 0, [], fnt.face.upem
    for i, p in zip(buf.glyph_infos, buf.glyph_positions): out.append((text[i.cluster], (x + p.x_offset) / u)); x += p.x_advance
    return out, x / u


_B, _G = {}, {}


def glyph(ch, font, size, ext, bev):
    k = (ch, font, size, ext, bev)
    if k not in _G:
        if font not in _B: _B[font] = bpy.data.fonts.load(font)
        c = bpy.data.curves.new('g', 'FONT'); c.font = _B[font]; c.body = ch; c.size = 1.; c.resolution_u = 10
        o = bpy.data.objects.new('g', c); bpy.context.scene.collection.objects.link(o)
        # Blender scales type by the font's ascender+descender; measure once against the em
        c.extrude = 0; bpy.context.view_layer.update()
        c.size = size * _em(font); c.extrude = ext / 2; c.bevel_depth = bev; c.bevel_resolution = 2; c.offset = -bev
        bpy.context.view_layer.update()
        m = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get()))
        m.transform(Matrix.Translation((0, 0, -ext / 2 - bev)))          # front face at z = 0
        m.materials.clear()
        m.polygons.foreach_set('use_smooth', [False] * len(m.polygons)); bpy.data.objects.remove(o); _G[k] = m
    return _G[k]


def _em(font):
    from fontTools.ttLib import TTFont
    f = TTFont(font); h = f['hhea']; return 1.0 * _emfix.get(font, 1.0)


_emfix = {}


def calibrate(font):
    """Find the size that makes 1 em equal 1 unit, by measuring an H."""
    from fontTools.ttLib import TTFont
    from fontTools.pens.boundsPen import BoundsPen
    f = TTFont(font); gs = f.getGlyphSet(); bp = BoundsPen(gs); gs[f.getBestCmap()[ord('H')]].draw(bp); want = bp.bounds[3] / f['head'].unitsPerEm
    _B[font] = bpy.data.fonts.load(font); c = bpy.data.curves.new('g', 'FONT'); c.font = _B[font]; c.body = 'H'; c.size = 1
    o = bpy.data.objects.new('g', c); bpy.context.scene.collection.objects.link(o); bpy.context.view_layer.update()
    got = max(v[1] for v in o.bound_box); bpy.data.objects.remove(o); _emfix[font] = want / got


class Word:
    """Letters as separate solids. .place(M, x, y, lift(i)) sets them on any surface frame."""
    def __init__(s, text, font, size, mat, ext=.12, bev=.010, align='c', track=0.):
        if font not in _emfix: calibrate(font)
        g, w = shape(text, font); n = len(text); w = w * size + track * (n - 1); off = {'c': -w / 2, 'l': 0, 'r': -w}[align]
        s.w, s.x, s.o, s.ext = w, [], [], ext + 2 * bev
        for i, (ch, x) in enumerate(g):
            if ch == ' ': continue
            me = glyph(ch, font, size, ext, bev); o = bpy.data.objects.new('L_' + ch, me); bpy.context.scene.collection.objects.link(o)
            o.rotation_mode = 'QUATERNION'
            if not me.materials: me.materials.append(mat)
            o.material_slots[0].link = 'OBJECT'; o.material_slots[0].material = mat
            s.x.append(x * size + track * i + off); s.o.append(o)
        s.n = len(s.o)


# ---- baking: pose at three moments of the shutter, linear between them ----------------------------
class Baker:
    def __init__(s): s.objs = {}

    def begin(s): s.now = {}

    def put(s, o, M, col=None):
        s.now[o] = (M, col)

    def hide(s, o): s.now[o] = None

    def bake(s, poses, frames, everything):
        """poses: list of dicts (object -> (matrix, colour) or None), one for each time in frames."""
        mid = poses[len(poses) // 2]
        for o in everything:
            show = mid.get(o) is not None
            o.hide_render = not show
            o.animation_data_clear()
            if not show: continue
            if mid[o][1] is not None: o.color = mid[o][1]
            dec = [(p.get(o) or mid[o])[0].decompose() for p in poses]
            if all((d[0] - dec[0][0]).length < 1e-6 and abs(d[1].dot(dec[0][1])) > 1 - 1e-9 and (d[2] - dec[0][2]).length < 1e-6 for d in dec):
                o.location, o.rotation_quaternion, o.scale = dec[0]; continue
            q0 = dec[0][1]
            for (l, q, sc), f in zip(dec, frames):
                if q.dot(q0) < 0: q = -q
                q0 = q; o.location, o.rotation_quaternion, o.scale = l, q, sc
                for ch in ('location', 'rotation_quaternion', 'scale'): o.keyframe_insert(ch, frame=f)
