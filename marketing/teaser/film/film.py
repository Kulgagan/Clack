"""Clack teaser v5: one continuous shot, ray traced in Blender (Cycles) from Python.

  python film.py --still 1.5 --w 540 --spp 16 --out x.png
  python film.py --range 0 540 --w 1080 --spp 10 --out frames/     (skips frames that exist)

One rule holds the film together: everything lives on a luminous surface. Type and controls rise out
of it and sink back into it, and in the end that surface turns out to be the screen of your Mac.
"""
import argparse, math, os, sys, time
import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo
from kit import *
import beats as B

HERE = os.path.dirname(os.path.abspath(__file__))
SERIF, SERIF6, SERIF4 = (f'{HERE}/assets/fonts/STIX-{w}.ttf' for w in (500, 600, 400))
T, RX, RY, RZ = Matrix.Translation, *[(lambda ax: (lambda a: Matrix.Rotation(a, 4, ax)))(ax) for ax in 'XYZ']
SC = lambda s: Matrix.Diagonal((s, s, s, 1)) if not hasattr(s, '__len__') else Matrix.Diagonal((*s, 1))
rad = math.radians


# ---- two formats, one film -----------------------------------------------------------------------
# FORMAT=wide recomposes every scene for 16:9 (things sit side by side instead of stacked). The clock,
# the set, the light and the sound are shared.
WIDE = os.environ.get('FORMAT') == 'wide'
def by(tall, wide): return wide if WIDE else tall


# ---- curves of motion ----------------------------------------------------------------------------
def u_(t, a, b): return min(1., max(0., (t - a) / (b - a)))
def io(t, a, b):                                                  # S-curve: slow, fast, slow (quintic)
    x = u_(t, a, b); return x * x * x * (x * (6 * x - 15) + 10)
def io2(t, a, b, k=3.2):                                          # sharper S, long tail
    x = u_(t, a, b); return x ** k / (x ** k + (1 - x) ** (k * 1.12)) if 0 < x < 1 else float(x >= 1)
def out(t, a, b, p=4): return 1 - (1 - u_(t, a, b)) ** p
def inn(t, a, b, p=3): return u_(t, a, b) ** p
def spring(t, t0, f=2.6, z=.55):                                  # 0 to 1 with a soft overshoot
    x = t - t0
    if x <= 0: return 0.
    w = 2 * math.pi * f; d = w * math.sqrt(1 - z * z); return 1 - math.exp(-z * w * x) * (math.cos(d * x) + z * w / d * math.sin(d * x))
def kick(t, t0, f=3., z=.35):                                     # a push that rings out
    x = t - t0; return 0. if x <= 0 else math.exp(-z * 2 * math.pi * f * x) * math.sin(2 * math.pi * f * x)
def bump(t, a, b): x = u_(t, a, b); return math.sin(math.pi * x) ** 2 if 0 < x < 1 else 0.
def lerp(a, b, k): return a + (b - a) * k


# ---- palettes: the light always takes the buddy's colour ------------------------------------------
#          wall top   wall bottom  buddy a    buddy b    glow
STONE = ('#F3F0EB', '#D8D3CE', '#FF4A22', '#FFA21F', '#FFD9C0')
EMBER = ('#FFF1E4', '#FFA583', '#FF4A22', '#FFA21F', '#FFE9D8')
IRIS  = ('#F6F4FF', '#A9B1FF', '#5B54FF', '#35A7FF', '#C9CCFF')
MINT  = ('#F4FFF7', '#9DEBCB', '#06B987', '#93DC3C', '#C2F8DC')
DUSK  = ('#5A4B93', '#F4959A', '#FF5A36', '#FFB23E', '#FF9470')
THEMES = [(0, STONE, None), (B.HOOK, EMBER, 'hook'), (B.LAND[0] - .22, IRIS, 'card'), (B.ZERO, MINT, 'zero'), (B.OFF + .04, DUSK, 'knob')]
INK = lin('#17161C')

ROWS = [('Chatbot', '$20'), ('Dictation', '$15'), ('AI tutor', '$25'), ('Notetaker', '$18'), ('AI writer', '$12'), ('AI search', '$20'), ('Coding', '$19'),
        ('Research', '$200'), ('Images', '$10'), ('AI inbox', '$15'), ('Study aid', '$8'), ('AI agent', '$200'), ('Clack', '$0'), ('Voice AI', '$30')]
NR = len(ROWS) - 1; DA = 2 * math.pi / NR; RR = 1.98
SPIN_ROWS = 23
RW, RHH, RPAD = by(2.86, 4.5), .80, by(.22, .34)


def roll(t):
    """Which row is at the front: two readable steps, then the flick, and a long, ticking slow-down."""
    p = -1.6 * (1 - out(t, B.FLIP + .1, B.FLIP + .95, 3))
    p += spring(t, B.STEP1, 2.4, .7) + spring(t, B.STEP2, 2.4, .7)
    x = u_(t, B.FLICK, B.ZERO)
    a = .22                                                       # share of the spin spent speeding up
    v0 = 1 / (a / 2 + (1 - a) / 2.3)                              # area under the speed curve = 1
    e = v0 * x * x / (2 * a) if x < a else v0 * (a / 2 + (1 - a) / 2.3 * (1 - ((1 - x) / (1 - a)) ** 2.3))
    p += SPIN_ROWS * e
    return p + .16 * kick(t, B.ZERO - .03, 2.6, .3)


# ---- the buddy's flight --------------------------------------------------------------------------
# (start, end, where, bulge, curve): each leg is an S-curve that may start before the last one ends,
# so it never stops dead between two places
P0 = Vector(by((2.1, 2.9, 9.3), (2.35, 1.75, 7.2)))
RING = Vector(by((0, -.42, 2.0), (1.85, .0, 2.0)))
CO = Vector(by((0, 0, 0), (1.80, .33, 0)))                        # where the block of cards sits
CARD = {k: (x + CO.x, y + CO.y, w, h) for k, (x, y, w, h) in {'A': (0, .86, 2.9, .92), 'B': (-.765, -.33, 1.37, 1.30), 'C': (.765, -.33, 1.37, 1.30), 'D': (0, -1.52, 2.9, .92)}.items()}
KNOB_Y, ARC_Y = by((-.62, .38), (-.84, .14))
LEGS = [
    (B.ENTER, B.HOOK + .02, RING + Vector((.0, .10, .1)), Vector((-1.15, -.85, 0)), 'inn'),
    (B.HOOK - .06, B.HOOK + .52, Vector(by((-.50, .22, 1.35), (1.45, .52, 1.35))), Vector((.45, -.40, -.5)), 'out'),
    (B.HOOK + .40, B.ASK + .30, Vector(by((-.48, .02, 1.5), (1.48, .36, 1.5))), Vector((-.1, .18, .3)), 'io'),
    (B.LAND[0] - .16, B.CLICK[0], CO + Vector((.70, .80, .62)), Vector((.5, .75, .9)), 'io'),
    (B.CLICK[0] + .02, B.CLICK[0] + .17, CO + Vector((1.10, .80, .62)), Vector((0, 0, 0)), 'io'),
    (B.CLICK[0] + .20, B.CLICK[1], CO + Vector((-.86, -.42, .55)), Vector((.35, .10, .7)), 'io'),
    (B.CLICK[1] + .06, B.CLICK[1] + .34, CO + Vector((-.28, -.42, .55)), Vector((0, -.05, .05)), 'io'),
    (B.CLICK[1] + .30, B.CLICK[2] - .02, CO + Vector((.70, -.16, .5)), Vector((.0, .45, .6)), 'io'),
    (B.CLICK[2] + .34, B.CLICK[3], CO + Vector((-.12, -1.70, .55)), Vector((.8, -.35, .7)), 'io'),
    (B.CLICK[3] + .06, B.CLICK[3] + .36, CO + Vector((.74, -1.70, .55)), Vector((0, .04, .05)), 'io'),
    (B.CLICK[3] + .42, B.FLIP + .5, Vector(by((.40, 2.18, 1.35), (2.46, 1.00, 1.35))), Vector(by((.5, .1, .8), (.25, .1, .8))), 'io'),
    (B.FLICK - .30, B.FLICK - .04, Vector(by((.52, 2.42, 1.6), (2.50, 1.30, 1.6))), Vector((0, .1, .2)), 'io'),
    (B.FLICK - .05, B.FLICK + .22, Vector(by((.66, -1.15, 1.7), (2.46, -.40, 1.7))), Vector(by((.35, 0, .5), (-.1, 0, .4))), 'io2'),
    (B.FLICK + .16, B.FLICK + 1.0, Vector(by((.42, -1.42, 1.6), (2.36, -.54, 1.6))), Vector(by((.1, -.3, .3), (.1, -.2, .3))), 'out'),
    (B.ZERO - .36, B.ZERO + .30, Vector(by((-.02, -.72, 1.75), (.10, -.60, 1.75))), Vector(by((.3, -.5, .7), (.5, -.3, .7))), 'io'),
    (B.MORPH - .05, B.OFF - .20, Vector(by((.66, -1.34, 1.35), (1.30, -.62, 1.35))), Vector(by((.3, -.35, .5), (.2, -.25, .5))), 'io'),
    (B.OFF - .12, B.OFF + .16, Vector((-.02, KNOB_Y - .04, 1.0)), Vector((0, -.04, 0)), 'io2'),
    (B.OFFLINE - .16, B.OFFLINE + .10, Vector(by((-1.5, .92, 1.2), (-3.3, .55, 1.2))), Vector((-.4, -.3, .5)), 'io'),
    (B.OFFLINE + .02, B.OFFLINE + .66, Vector(by((.50, -1.36, 1.85), (1.75, -.42, 1.5))), Vector(by((1.35, .75, .3), (.9, .95, .4))), 'io'),
    (B.PULL[0], B.PULL[1] - .1, Vector((6.6, -2.3, 1.5)), Vector((-1.5, -1.5, 2.5)), 'io'),
]


def bpos(t):
    p = P0.copy(); q = P0
    for a, b, to, arc, kind in LEGS:
        e = {'io': io, 'io2': io2, 'inn': lambda t, a, b: inn(t, a, b, 1.9), 'out': lambda t, a, b: out(t, a, b, 3)}[kind](t, a, b)
        if e: p += (to - q) * e + arc * (4 * e * (1 - e))
        q = to
    w = .035 * io(t, B.HOOK, B.ASK)                               # it is never quite still
    return p + Vector((w * math.sin(t * 2.1), w * 1.3 * math.sin(t * 2.7 + 1), w * math.sin(t * 1.7 + 2)))


def bscale(t): return by(1, lerp(.86, 1, io(t, *B.PULL))) * lerp(1.22, .92, io(t, B.LAND[0] - .2, B.CLICK[0])) * lerp(1, 1.12, io(t, B.FLIP, B.STEP1)) * lerp(1, 3.0, io(t, *B.PULL))


def bpose(t):
    """Tip matrix on the wall frame: it banks into its own motion, and wiggles about its tip."""
    h = 1 / 30; v = (bpos(t + h) - bpos(t - h)) / (2 * h) / lerp(1, 5, io(t, *B.PULL))
    lim = lambda x, m: m * math.tanh(x / m)
    rl = lim(-.055 * v.x + .03 * v.y, .7); yw = lim(.10 * v.x, .9); pt = lim(-.09 * v.y + .04 * v.z, .8)
    for t0, k in ((B.HOOK + .5, .30), (B.ZERO + .28, .36), (B.CLICK[3] + .40, .22)): rl += k * kick(t, t0, 3.2, .16)
    pk = 0
    for c in (*B.CLICK, B.ZERO + .2): pk += bump(t, c - .09, c + .12)
    rl += rad(6) * math.sin(t * 1.9) * .5 + rad(-7) + rl * 0; yw += rad(-16) + rad(5) * math.sin(t * 1.3); pt += rad(-8) - .30 * pk
    spin = 2 * math.pi * io(t, B.HOOK - .42, B.HOOK + .36)        # one barrel roll through the wheel
    p = bpos(t) - Vector((0, 0, .30 * pk)); s = bscale(t) * (1 + .05 * bump(t, B.ZERO + .2, B.ZERO + .6))
    return T(p) @ RY(yw + spin) @ RX(pt) @ RZ(rl) @ SC(s)


HALO_L = T((-.05, .28, .0)) @ RZ(rad(20)) @ RX(rad(-66))          # where the logo wears it
def halo_pose(t):
    follow = bpose(t - .055) @ HALO_L @ T((0, 0, .02 * math.sin(t * 2.4))) @ SC(.315)
    w = io(t, B.HOOK + .02, B.HOOK + .58)
    if w >= 1: return follow
    ring = ring_pose(t)
    a, b = ring.decompose(), follow.decompose(); q = b[1] if a[1].dot(b[1]) > 0 else -b[1]
    return Matrix.LocRotScale(a[0].lerp(b[0], w) + Vector((0, .25, .5)) * (4 * w * (1 - w)), a[1].slerp(q, w), a[2].lerp(b[2], w))


def ring_pose(t):
    k = out(t, -.4, .5, 3)
    return T(RING) @ RX(rad(-10) + .5 * io(t, B.HOOK - .1, B.HOOK + .3)) @ RY(rad(12) * math.sin(t * .9)) @ SC(by(.66, .80) * lerp(.93, 1, k))


# ---- camera: a sum of overlapping S-curves, so one move is always becoming the next ---------------
def camera(t):
    """eye, target, vertical field of view (degrees), focus point"""
    g = lambda a, b: io(t, a, b)
    ex, ey, ez = .42 - .42 * g(0, 2.2), .55 - .45 * g(0, 2.1), 11.0 + .8 * g(.2, 2.2)
    tx, ty, tz = .0, .22 - .22 * g(1.1, 2.4), 1.0
    ez += .45 * g(2.7, 3.4); ex += .9 * g(2.7, 3.5) - 1.7 * g(3.6, 5.0) + .8 * g(5.2, 6.2)
    ey += -.15 * g(2.7, 3.4) - .55 * g(4.2, 5.0) + .55 * g(5.4, 6.3); ty += .10 * g(2.8, 3.4) - .22 * g(4.1, 5.0) + .12 * g(5.4, 6.2)
    ez += -.25 * g(B.FLICK - .3, B.FLICK + .5) + .10 * g(B.FLICK + .5, B.ZERO + .1) + .10 * g(B.MORPH - .2, B.OFF - .1)
    ex += -.85 * g(B.FLICK, B.FLICK + 1.0) + .85 * g(B.ZERO - .7, B.ZERO + .4); ey += .8 * g(B.FLICK, B.FLICK + .9) - .8 * g(B.ZERO - .8, B.ZERO + .4)
    ex += .55 * g(B.MORPH, B.OFF) - 1.0 * g(B.OFF, B.OFFLINE + .9); ty += .16 * g(B.MORPH - .1, B.OFF)
    ez += .25 * math.sin(t * .8) * .3
    if WIDE: ez -= 2.2; ex *= .7; ey *= .45; ty = .4 * ty - .02
    eye = WALL @ Vector((ex, ey, ez)); tgt = WALL @ Vector((tx, ty, tz)); fov0 = fov = by(30., 27.)
    foc = WALL @ Vector((0, 0, .34 + .55 * g(B.HOOK - .25, B.HOOK + .3) - .30 * g(B.CLICK[0] - .5, B.CLICK[0]) + .55 * g(B.FLIP, B.STEP1)))
    p = g(*B.PULL); c = io(t, B.CLOSE[0] - .35, B.CLOSE[1] + .55)
    if p > 0:
        # out of the screen (log zoom, so it feels like one steady pull), then up and over the lid
        d0 = (eye - tgt).length; far, top = by((69., 63.), (39.5, 39.5))
        d = math.exp(lerp(math.log(d0), math.log(far), p)); d = lerp(d, top, c) * lerp(1, .955, out(t, B.CLACK + .2, B.END + 1, 2))
        dirn = (eye - tgt).normalized()
        el = lerp(math.asin(max(-1, min(1, dirn.z))), rad(17), p); el = lerp(el, rad(63), c); az = lerp(math.atan2(dirn.x, -dirn.y), rad(-8) * (1 - c), p)
        tgt = tgt.lerp(Vector((.7, -4.2, -2.3)), p).lerp(Vector((0, by(-11.2, -11.9), HZ)), c); fov = lerp(fov0, 36, p)
        eye = tgt + d * Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)))
        foc = foc.lerp(Vector((0, 0, 0)), p).lerp(Vector((0, -6.7, HZ + .4)), c)
    return eye, tgt, fov, foc


# ---- the Mac -------------------------------------------------------------------------------------
DW, DH = 20., 12.5                                                # its display: the wall we lived on
HZ = -(DH / 2 + .55)                                              # height of the hinge
def lid_angle(t):
    x = u_(t, *B.CLOSE); return rad(90) * (x ** 2.3) - rad(14) * io(t, B.PULL[0] + .2, B.PULL[1]) * (1 - x ** 2.3) - rad(1.6) * bump(t, B.CLACK, B.CLACK + .16)
def flatten(M, k, sy=1.):
    """Flatten something onto the screen (k = 1 as it is, 0 flat): what stands up settles before the lid folds."""
    if k >= 1: return M
    l, q, c = M.decompose(); flat = Matrix.Rotation(q.to_euler().z, 3, 'Z').to_quaternion(); flat = flat if q.dot(flat) > 0 else -flat
    return Matrix.LocRotScale(Vector((l.x, l.y, l.z * k)), q.slerp(flat, 1 - k), Vector((c.x, c.y * lerp(sy, 1, k), c.z * k)))
def lid(t): return T((0, 0, HZ)) @ RX(lid_angle(t)) @ T((0, 0, -HZ))
LIDTOP = T((0, -(DH / 2 + .55), HZ + .34))
TABLE_Z = HZ - .78


# ==================================================================================================
class Film:
    def __init__(s, w, spp):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.preferences.edit.keyframe_new_interpolation_type = 'LINEAR'
        sc = s.sc = bpy.context.scene; r = sc.render; c = sc.cycles
        r.engine = 'CYCLES'; c.device = 'CPU'; c.samples = spp; c.use_adaptive_sampling = spp > 8; c.adaptive_threshold = .06; c.adaptive_min_samples = 6
        c.use_denoising = True; c.denoiser = 'OPENIMAGEDENOISE'; c.denoising_prefilter = 'FAST'; c.denoising_input_passes = 'RGB_ALBEDO_NORMAL'
        c.max_bounces = 6; c.diffuse_bounces = 1; c.glossy_bounces = 2; c.transmission_bounces = 5; c.transparent_max_bounces = 4
        c.caustics_reflective = c.caustics_refractive = False; c.sample_clamp_indirect = 3; c.sample_clamp_direct = 12; c.use_light_tree = False; c.use_animated_seed = True
        r.use_motion_blur = True; r.motion_blur_shutter = .6; r.use_persistent_data = True
        r.resolution_x, r.resolution_y, r.resolution_percentage, r.fps = w, by(w * 16 // 9, w * 9 // 16), 100, B.FPS
        r.image_settings.file_format = 'PNG'; r.image_settings.color_depth = '16'
        sc.view_settings.view_transform = 'Khronos PBR Neutral'; sc.view_settings.look = 'None'
        s.bk = Baker(); s.world(); s.materials(); s.build(); s.lights()
        cam = bpy.data.cameras.new('cam'); s.cam = bpy.data.objects.new('cam', cam); sc.collection.objects.link(s.cam); sc.camera = s.cam; s.cam.rotation_mode = 'QUATERNION'
        cam.sensor_fit = 'VERTICAL'; cam.sensor_height = 24; cam.dof.use_dof = True; cam.clip_end = 500; cam.dof.aperture_blades = 0
        s.all = [o for o in sc.objects if o.type == 'MESH'] + [s.cam]

    # -- light --------------------------------------------------------------------------------------
    def world(s):
        w = bpy.data.worlds.new('w'); s.sc.world = w; w.use_nodes = True; n = w.node_tree; N, L = n.nodes.new, n.links.new
        env = N('ShaderNodeTexEnvironment'); env.image = bpy.data.images.load(f'{HERE}/assets/studio_small_09.hdr')
        mp, tc, bg = N('ShaderNodeMapping'), N('ShaderNodeTexCoord'), n.nodes['Background']
        L(tc.outputs['Generated'], mp.inputs[0]); L(mp.outputs[0], env.inputs[0]); mp.inputs['Rotation'].default_value = (0, 0, rad(200)); L(env.outputs[0], bg.inputs[0]); s.bg = bg.inputs[1]
        w.cycles.sampling_method = 'MANUAL'; w.cycles.sample_map_resolution = 256

    def lights(s):
        def area(size, sy=None):
            l = bpy.data.lights.new('l', 'AREA'); l.shape = 'RECTANGLE'; l.size = size; l.size_y = sy or size; o = bpy.data.objects.new('l', l); s.sc.collection.objects.link(o); o.visible_camera = False; return o
        s.key, s.side, s.room, s.room2 = area(5, 5), area(1.6, 6), area(46, 46), area(14, 60)

    def aim(s, o, loc, tgt, e, col='#ffffff'):
        o.location = loc; o.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler(); o.data.energy = e; o.data.color = tuple(lin(col) if isinstance(col, str) else col); o.hide_render = e < 1e-3

    # -- surfaces -----------------------------------------------------------------------------------
    def materials(s):
        # the wall: a soft two-tone gradient that can be flooded by the next colour, lit by the buddy
        m = s.wall_m = Mat('wall'); x, y, _ = m.xyz()
        wob = m.math('ADD', m.math('MULTIPLY', m.math('SINE', m.math('ADD', m.math('MULTIPLY', x, .55), m.val('ph'))), .55), m.math('MULTIPLY', m.math('SINE', m.math('ADD', m.math('MULTIPLY', x, 1.1), m.math('MULTIPLY', m.v['ph'], -1.4))), .22))
        yy = m.math('ADD', y, m.math('MULTIPLY', wob, m.val('wob', 1))); g = m.smooth(yy, m.val('g0', -3), m.val('g1', 2.4))
        old, new = m.mix(g, m.rgb('b0'), m.rgb('a0')), m.mix(g, m.rgb('b1'), m.rgb('a1'))
        dx, dy = m.math('SUBTRACT', x, m.val('fx')), m.math('SUBTRACT', y, m.val('fy')); dist = m.math('SQRT', m.math('ADD', m.math('MULTIPLY', dx, dx), m.math('MULTIPLY', dy, dy)))
        k = m.smooth(m.math('ADD', dist, m.math('MULTIPLY', wob, .25)), m.val('r1', 1), m.val('r0', 0)); col = m.mix(k, old, new)
        q = m.math('DIVIDE', m.math('SUBTRACT', m.math('ADD', dist, m.math('MULTIPLY', wob, .25)), m.val('rr')), .75); col = m.mix(m.math('MULTIPLY', m.math('EXPONENT', m.math('MULTIPLY', m.math('MULTIPLY', q, q), -1)), m.val('fk')), col, m.rgb('fc', '#ffffff'))
        gx, gy = m.math('SUBTRACT', x, m.val('gx')), m.math('SUBTRACT', y, m.val('gy')); d2 = m.math('ADD', m.math('MULTIPLY', gx, gx), m.math('MULTIPLY', gy, gy))
        glow = m.math('MULTIPLY', m.math('EXPONENT', m.math('MULTIPLY', d2, m.val('gs', -.6))), m.val('gk', 0)); col = m.mix(glow, col, m.rgb('gc'))
        s.wall_mat = m.done(s._add(m, m.bsdf(m.scale(col, m.val('dif', .55)), .5, Specular_IOR_Level=.25), m.scale(col, m.val('emi', .55))))

        # the buddy: tinted glass, two colours from tip to tail, lit from inside
        m = s.buddy_m = Mat('buddy'); x, y, z = m.xyz(); d = m.smooth(m.math('SUBTRACT', x, y), .15, 1.20); s.glass(m, d)
        s.buddy_mat = m.m
        m = Mat('arrow'); x, y, z = m.xyz(); c = m.mix(m.smooth(m.math('SUBTRACT', x, y), .10, 1.45), '#FF4A24', '#FFAE35'); s.arrow_mat = m.done(m.bsdf(c, .14, IOR=1.4, Transmission_Weight=.15, Coat_Weight=1., Coat_Roughness=.02, Emission_Color=c, Emission_Strength=.22))
        m = s.halo_m = Mat('halo'); x, y, z = m.xyz(); ang = m.math('DIVIDE', m.math('ARCTAN2', y, x), 2 * math.pi)
        head = m.math('FRACT', m.math('ADD', ang, m.val('phase'))); tail = m.math('POWER', head, 3.2)
        s.glass(m, m.math('ABSOLUTE', m.math('SUBTRACT', m.math('MULTIPLY', m.math('FRACT', m.math('ADD', ang, .3)), 2), 1)), extra=m.math('MULTIPLY', tail, m.val('spin', 0)), base=.35); s.halo_mat = m.m

        oc = lambda m: m.n('ObjectInfo').outputs
        m = Mat('ink'); o = oc(m); s.ink = m.done(m.bsdf(o['Color'], .5, Specular_IOR_Level=.22, Emission_Color=o['Color'], Emission_Strength=m.val('e', .0))); s.ink_m = m
        m = Mat('soft'); o = oc(m); s.soft = m.done(m.bsdf(o['Color'], .32, Coat_Weight=.7, Coat_Roughness=.08, Emission_Color=o['Color'], Emission_Strength=m.val('e', .22))); s.soft_m = m
        m = Mat('lit'); o = oc(m); s.lit = m.done(m.bsdf(o['Color'], .22, Coat_Weight=1., Coat_Roughness=.05, Emission_Color=o['Color'], Emission_Strength=m.val('e', .55))); s.lit_m = m

        m = Mat('hero'); o = oc(m); _, y, _ = m.xyz(); c = m.mix(m.smooth(y, -.5, .5), o['Color'], m.rgb('tint', '#46DB9C')); s.hero_m = m; s.hero_mat = m.done(m.bsdf(c, .24, Coat_Weight=1., Coat_Roughness=.05, Emission_Color=c, Emission_Strength=.30))

        # cards: real interface art; "after" replaces "before" along a moving edge
        s.card_m = {}
        for key, tex, (w, h) in (('A', ('a0', 'a1'), (2.9, .92)), ('B', ('b0', 'b1'), (1.37, 1.30)), ('C', ('c0', 'c0'), (1.37, 1.30)), ('D', ('d0', 'd1'), (2.9, .92))):
            m = Mat('card' + key); x, y, z = m.xyz(); cb = m.n('CombineXYZ'); uu = m.math('ADD', m.math('DIVIDE', x, w), .5)
            m.put(cb.inputs[0], uu); m.put(cb.inputs[1], m.math('ADD', m.math('DIVIDE', y, h), .5)); im = []
            for q in tex: i = m.n('TexImage', extension='EXTEND', interpolation='Cubic'); i.image = bpy.data.images.load(f'{HERE}/assets/tex/{q}.png'); m.put(i.inputs[0], cb.outputs[0]); im.append(i.outputs[0])
            f = m.smooth(uu, m.val('f1', -.01), m.val('f0', -.02)); c = m.mix(f, *im)
            m.done(m.bsdf(c, .3, Coat_Weight=.6, Coat_Roughness=.06, Emission_Color=c, Emission_Strength=.28)); s.card_m[key] = m

        m = s.metal_m = Mat('metal'); pos = m.n('NewGeometry').outputs['Position']; sp = m.n('SeparateXYZ'); m.put(sp.inputs[0], pos); band = s.glare(m, sp)
        s.metal = m.done(m.bsdf(m.rgb('c', '#FBF7F2'), .34, Metallic=.22, Coat_Weight=.25, Coat_Roughness=.25, Emission_Color='#fff6ea', Emission_Strength=m.math('ADD', m.val('e', .0), m.math('MULTIPLY', band, m.val('gk', 0)))))
        m = s.logo_m = Mat('logoink'); pos = m.n('NewGeometry').outputs['Position']; sp = m.n('SeparateXYZ'); m.put(sp.inputs[0], pos); band = s.glare(m, sp)
        s.logoink = m.done(m.bsdf('#141318', .4, Specular_IOR_Level=.3, Emission_Color='#ffd9c2', Emission_Strength=m.math('MULTIPLY', band, m.val('gk', 0))))
        m = Mat('key'); s.keym = m.done(m.bsdf('#2A2830', .45)); m = Mat('bezel'); s.bezel = m.done(m.bsdf('#121117', .18, Coat_Weight=1.))
        # the table, with the light that leaks from under the lid
        m = s.table_m = Mat('table'); pos = m.n('NewGeometry').outputs['Position']; sp = m.n('SeparateXYZ'); m.put(sp.inputs[0], pos)
        qx = m.math('MAXIMUM', m.math('SUBTRACT', m.math('ABSOLUTE', sp.outputs[0]), 9.9), 0); qy = m.math('MAXIMUM', m.math('SUBTRACT', m.math('ABSOLUTE', m.math('ADD', sp.outputs[1], 6.8)), 6.2), 0)
        dd = m.math('SQRT', m.math('ADD', m.math('MULTIPLY', qx, qx), m.math('MULTIPLY', qy, qy))); gl = m.math('MULTIPLY', m.math('EXPONENT', m.math('MULTIPLY', dd, -.42)), m.val('gk', 0))
        c = m.mix(m.smooth(sp.outputs[1], m.val('y0', -34), m.val('y1', 8)), m.rgb('b', '#FFC7AC'), m.rgb('a', '#FFF3E8'))
        c = m.mix(gl, c, m.rgb('gc', '#FF7A4A')); s.table = m.done(s._add(m, m.bsdf(m.scale(c, m.val('dif', .6)), .55, Specular_IOR_Level=.2), m.scale(c, m.val('emi', .4))))
        m = s.seam_m = Mat('seam'); s.seam = m.done(m.bsdf('#FF7A4A', .5, Emission_Color=m.rgb('c', '#FF8A55'), Emission_Strength=m.val('e', 6)))

    def _add(s, m, sh, emi):
        e = m.n('Emission'); m.put(e.inputs[0], emi); a = m.n('AddShader'); m.t.links.new(sh, a.inputs[0]); m.t.links.new(e.outputs[0], a.inputs[1]); return a.outputs[0]

    def glare(s, m, sp):
        q = m.math('SUBTRACT', m.math('ADD', sp.outputs[0], m.math('MULTIPLY', sp.outputs[1], .45)), m.val('p', -99))
        return m.math('ADD', m.math('EXPONENT', m.math('MULTIPLY', m.math('MULTIPLY', q, q), -.55)), m.math('MULTIPLY', m.math('EXPONENT', m.math('MULTIPLY', m.math('MULTIPLY', q, q), -.06)), .28))

    def glass(s, m, d, extra=None, base=.42):
        c = m.mix(d, m.rgb('a'), m.rgb('b')); lw = m.n('LayerWeight'); lw.inputs[0].default_value = .4
        core = m.math('MULTIPLY', m.math('POWER', m.math('SUBTRACT', 1, lw.outputs['Facing']), 1.6), m.val('core', base)); light = m.mix(.10, c, '#ffffff')
        e = m.math('ADD', core, extra) if extra is not None else core
        ec = m.mix(m.math('MULTIPLY', extra, .8, clamp=True), light, '#fff4e2') if extra is not None else light
        return m.done(m.bsdf(m.mix(m.math('POWER', lw.outputs['Facing'], 1.5), c, m.mix(.55, c, '#ffffff')), .05, IOR=1.42, Transmission_Weight=.78, Coat_Weight=1., Coat_Roughness=.015, Coat_IOR=1.6, Emission_Color=ec, Emission_Strength=e))

    # -- things -------------------------------------------------------------------------------------
    def build(s):
        v, f = slab_geo(DW, DH, .02, .35, .004); s.wall = new_mesh('wall', v, f, s.wall_mat, smooth=False)
        v, f = geo.puff(geo.outline('app'), depth=.185, res=170); v = geo.relax(v, f); s.buddy = new_mesh('buddy', v, f, s.buddy_mat)
        s.halo = new_mesh('halo', *torus_geo(1., .105), s.halo_mat); s.halo2 = new_mesh('halo2', *torus_geo(1., .125), s.arrow_mat)
        s.caps = []
        a, b = np.meshgrid(np.linspace(0, np.pi, 15), np.linspace(0, 2 * np.pi, 24, endpoint=False), indexing='ij'); v = np.stack([np.sin(a) * np.cos(b), np.sin(a) * np.sin(b), np.cos(a)], -1).reshape(-1, 3)
        f = [[i * 24 + j, (i + 1) * 24 + j, (i + 1) * 24 + (j + 1) % 24, i * 24 + (j + 1) % 24] for i in range(14) for j in range(24)]; s.beads = [new_mesh(f'bead{i}', v, f, s.lit) for i in range(34)]
        v, f = tube_geo([(x, 0) for x in np.linspace(-.5, .5, 8)], 1.); s.capv = np.array(v)
        for i in range(12): s.caps.append(new_mesh(f'cap{i}', v, f, s.soft))
        W = lambda txt, size, **k: Word(txt, k.pop('font', SERIF), size, k.pop('mat', s.ink), **k)
        s.w_stuck = W('Stuck?', by(.98, 1.18), ext=.16); s.w_ask = W('Just ask.', by(.80, .92), ext=.14)
        s.w_off = [W('Works', .92, ext=.15), W('offline.', .92, ext=.15)]
        s.w_mac = [W('Nothing leaves', 2.5, ext=.34, bev=.02), W('your Mac.', 2.5, ext=.34, bev=.02)]
        s.w_soon = W('Coming soon to macOS', 1.8, ext=.12, bev=.012); s.w_words = [W(q, 1.62, ext=.12, bev=.012) for q in ('Local.', 'Private.', 'Offline.')]
        # cards
        s.cards = {}
        for k, (x, y, w, h) in CARD.items(): s.cards[k] = slab('card' + k, w, h, .15, .20, .045, s.card_m[k].m)
        s.trk = slab('track', .62, .345, .05, .1724, .02, s.lit); s.knob = slab('knob', .285, .285, .10, .1424, .045, s.soft)
        q = np.linspace(rad(118), rad(118 + 372), 90); s.circ_p = np.stack([.36 * np.cos(q) * (1 + .0006 * np.arange(90)), .27 * np.sin(q) * (1 + .0012 * np.arange(90))], 1); s.circ_v, cf = tube_geo(s.circ_p, .026); s.circ = new_mesh('circle', s.circ_v, cf, s.lit)
        # price drum
        s.rows = []
        for i, (n, p) in enumerate(ROWS):
            hero = i == NR - 1; sl = slab(f'row{i}', RW, RHH, .17, .22, .05, s.hero_mat if hero else s.soft)
            if hero: s.hero = sl
            nm = W(n, by(.46, .54) if hero else by(.30, .38), align='l', ext=.02, bev=.004, font=SERIF6 if hero else SERIF, mat=s.lit if hero else s.ink); pr = W(p, by(.62, .70) if hero else by(.36, .44), align='r', ext=.02, bev=.004, font=SERIF6, mat=s.lit if hero else s.ink)
            mo = None if hero else W('/mo', by(.155, .19), align='r', ext=.02, bev=.004)
            s.rows.append((sl, nm, pr, mo))
        s.bigknob = slab('bigknob', .80, .80, .24, .399, .11, s.soft)
        s.arcs = [new_mesh('dot', *tube_geo([(-.004, 0), (.004, 0)], .125, 28, 12), s.lit)]
        for r in (.42, .78, 1.14): s.arcs.append(new_mesh('arc', *tube_geo([(r * math.sin(a), r * math.cos(a)) for a in np.linspace(rad(-44), rad(44), 40)], .105, 26, 10), s.lit))
        # the Mac
        s.lidback = slab('lid', DW + .95, DH + 1.05, .30, .62, .10, s.metal); s.bez = slab('bezel', DW + .78, DH + .88, .02, .55, .008, s.bezel)
        s.base = slab('base', DW + .95, DH + 1.05, .56, .62, .16, s.metal); s.pad = slab('pad', 7.2, 4.0, .02, .25, .008, s.metal)
        kv, kf, n0 = [], [], 0; kw = (DW - 2.0) / 14
        for r in range(6):
            cells = [(c, 1) for c in range(14)] if r < 5 else [(0, 1), (1, 1), (2, 1), (3, 1.3), (4.3, 5), (9.3, 1.3), (10.6, 1), (11.6, 1.2), (12.8, 1.2)]
            for c, w in cells:
                v, f = slab_geo(kw * w - .14, .92 if r else .55, .10, .14, .03, 4, 3); v = v + np.array([-(DW - 2.0) / 2 + kw * (c + w / 2), 5.0 - r * 1.06 - (0 if r else .16), 0]); kv.append(v); kf += [[i + n0 for i in q] for q in f]; n0 += len(v)
        s.keys = new_mesh('keys', np.concatenate(kv), kf, s.keym); s.well = slab('well', DW - 1.7, 6.6, .02, .3, .008, s.bezel)
        s.notch = slab('notch', 2.6, .5, .12, .12, .05, s.keym)
        s.seamo = slab('seam', DW + .86, DH + .96, .07, .58, .03, s.seam)
        pr = [(-160, TABLE_Z)] + [(30 + 40 * math.sin(a), TABLE_Z + 40 - 40 * math.cos(a)) for a in np.linspace(0, math.pi / 2, 30)] + [(70, 200)]
        v = [(x, y, z) for y, z in pr for x in (-200, 200)]; s.cyc = new_mesh('cyc', v, [[2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2] for i in range(len(pr) - 1)], s.table)
        # logo, laid out from assets/Logo with wordmark@2x.png
        v, f = geo.puff(geo.outline('logo'), depth=.10, res=170); v = geo.relax(v, f); s.larrow = new_mesh('larrow', v, f, s.arrow_mat)
        _, wd = shape('Clack', SERIF); s.lpx = 17.2 / 1596; s.lsize = 1118 * s.lpx / (wd * .985); s.w_logo = W('Clack', s.lsize, ext=.20, bev=.02, align='l', mat=s.logoink)

    # -- everything's place at time t ----------------------------------------------------------------
    def pose(s, t):
        P = {}; put = lambda o, M, col=None: P.__setitem__(o, (M, None if col is None else (*col, 1)))
        F = lid(t) @ WALL if t > B.PULL[0] else WALL                 # the frame everything lives on
        mac = t > B.PULL[0] - .05; put(s.wall, F); flat = lerp(1, .07, io(t, B.CLOSE[0] - .16, B.CLOSE[0] + .34))
        # the thing that makes type physical: letters push out of the surface, one after another
        def word(w, x, y, on, off, h, col, frame=F, st=.032, sink=None, f=2.4, k=1.):
            for i, (o, lx) in enumerate(zip(w.o, w.x)):
                up = spring(t, on + st * i, f, .62) if on is not None else 1.; dn = inn(t, off + st * .7 * i, off + st * .7 * i + .24, 2.2) if off else 0
                z = lerp(-.02, h, up) - (h + .02) * dn
                if up > 1e-3 and dn < 1: put(o, frame @ T((x + lx, y, z * k)) @ RX(rad(-38) * (1 - min(up, 1)) + rad(24) * dn) @ SC((1, 1, k)), col)
        # ---- 1. stuck
        if t < B.STUCK_OUT + .7: word(s.w_stuck, *by((-.03, .98), (-1.58, -.38)), None, B.STUCK_OUT, .30, INK, st=.045)
        fuse = io(t, B.HOOK - .02, B.HOOK + .26); weld = u_(t, B.HOOK + .12, B.HOOK + .25) ** 1.4
        if t < B.HOOK + .26:
            R = halo_pose(t); n = sum(t >= x for x in B.TICKS); el = t - max([x for x in B.TICKS if x <= t], default=-1)
            for i, o in enumerate(s.caps):
                a = math.pi / 2 - i * math.pi / 6; age = (n - i) % 12; g = max(0., 1 - age / 9.); g = g * g
                if age == 0: g = min(1., el / .05)
                L = lerp(lerp(.40, .52, fuse), .715, weld); rr = lerp(.115, .105, fuse); M = R @ RZ(a) @ T((lerp(.80, 1., fuse), 0, 0)) @ RZ(fuse * math.pi / 2) @ SC((1, 1, 1))
                M = M @ SC((L * 1.0, rr, rr)); base = mixc('#D6D1CB', '#4A4650', g); put(o, M, mixc(mixc(base, '#FF8A4E', fuse), '#FFA652', weld))
                s._caplen(o, L, rr, weld)
        else: put(s.halo, F @ flatten(halo_pose(t), flat, .42)) if t < B.CLACK else None
        if t < B.HOOK + .26:
            for o in s.caps: P[o] = (F @ P[o][0], P[o][1])
        if t > B.ENTER - .1 and t < B.CLACK: put(s.buddy, F @ flatten(bpose(t), flat))
        # ---- 2. just ask
        ask_out = B.ASK_OUT - by(0, .17)                              # in 16:9 the drum needs its place
        if B.ASK - .1 < t < ask_out + .8: word(s.w_ask, *by((0, lerp(1.12, 1.72, io(t, B.LAND[0] - .45, B.LAND[0] + .15))), (-1.93, -.30)), B.ASK, ask_out, .30, INK)
        if B.LAND[0] - .5 < t < B.FLIP + .8:
            FLY = by({'A': ((-2.6, 2.4, 6.5), (-1.2, .9, .5)), 'B': ((-3.0, -1.8, 6.0), (.8, 1.2, -.7)), 'C': ((3.0, .6, 6.5), (-.9, -1.3, .6)), 'D': ((1.2, -3.6, 6.0), (1.3, -.5, .5))},
                     {'A': ((5.2, 2.6, 4.6), (-1.2, -.9, -.5)), 'B': ((.2, -3.4, 4.4), (1.0, .8, .6)), 'C': ((5.6, .4, 4.6), (-.6, -1.3, .6)), 'D': ((3.2, -3.6, 4.4), (1.3, -.5, .5))})
            for i, (k, (x, y, w, h)) in enumerate(CARD.items()):
                a, b = B.LAND[i] - .44, B.LAND[i]; e = io2(t, a, b, 2.4); fo, ro = FLY[k]
                if t < a: continue
                press = .07 * kick(t, B.CLICK[i] - .02, 3.4, .4) + .10 * kick(t, B.LAND[i] - .01, 3.2, .4)
                z = .26 - press; p = Vector(fo).lerp(Vector((x, y, z)), e) + Vector((0, 0, .7)) * (4 * e * (1 - e)) * .4
                M = T(p) @ RZ(ro[2] * (1 - e)) @ RY(ro[1] * (1 - e) + .02 * kick(t, B.CLICK[i], 3.4, .3)) @ RX(ro[0] * (1 - e))
                fl = io(t, B.FLIP + .05 * {'A': 0, 'B': 1, 'C': 1.6, 'D': 2.4}[k], B.FLIP + .42 + .05 * {'A': 0, 'B': 1, 'C': 1.6, 'D': 2.4}[k])
                if fl >= 1: continue
                M = T((0, -.55 * fl, -1.5 * fl ** 2)) @ M @ RX(rad(105) * fl); M = F @ M; put(s.cards[k], M)
                if k == 'A':
                    on = spring(t, B.CLICK[0] + .02, 2.6, .62); c = mixc('#D9DBE8', '#7D79FF', min(1, max(0, on)))
                    put(s.trk, M @ T((1.02, 0, .045)), c); put(s.knob, M @ T((1.02 + lerp(-.138, .138, on), 0, .13)), lin('#ffffff'))
                if k == 'C' and t > B.CLICK[2] - .02: put(s.circ, M @ T((.27, -.115, .02)), lin('#FF5A36'))
        # ---- 3. free: the drum turns up out of the wall
        if B.FLIP + .05 < t < B.MORPH + 1.2 or t >= B.MORPH and t < B.PULL[0] + .5:
            pos = roll(t); rise = io(t, B.FLIP + .06, B.FLIP + .80); gone = io(t, B.ZERO + .16, B.ZERO + .72); mo = io(t, B.MORPH - .02, B.MORPH + .42)
            away = 1 - inn(t, B.PULL[0], B.PULL[0] + .30, 1.9)            # the switch shrinks away as the camera leaves
            for j, (sl, nm, pr, m_) in enumerate(s.rows):
                i = min(j, NR - 1); early = t < B.FLICK + .45
                if j == NR - 1 and early or j == NR and not early: continue
                ph = ((i - pos) * DA + math.pi) % (2 * math.pi) - math.pi; hero = j == NR - 1
                if hero and t > B.ZERO - .02: ph = -(pos - (2 + SPIN_ROWS)) * DA
                zc = -1.05 - 1.25 * (1 - rise) - (0 if hero else 2.4 * gone)
                if RR * math.cos(ph) + zc < -.25: continue
                near = math.exp(-(ph / .30) ** 2); lift = (.30 * gone if hero else 0) - (.20 * mo if hero else 0)
                M = F @ T((0, RR * math.sin(ph) * lerp(1, 1.0, gone), zc + RR * math.cos(ph) + lift)) @ RX(-ph) @ SC(1 + .035 * near + (.02 * spring(t, B.ZERO + .02, 2.4, .5) if hero else 0))
                if hero and away < .01: continue
                if hero: M = M @ T((0, 0, -1.7 * inn(t, B.PULL[0], B.PULL[0] + .4, 2))) @ SC(away)
                if hero:
                    if t > B.MORPH: s._pill(mo); M = F @ T((0, lerp(0, KNOB_Y, mo), 0)) @ WALL.inverted() @ (T((0, 0, 0)) @ WALL) @ F.inverted() @ M
                    offk = io(t, B.OFF - .02, B.OFF + .16); put(sl, M, mixc(mixc('#06A67A', '#06A67A', mo), '#8F82BE', offk))
                else: put(sl, M, lin('#FFFFFF'))
                fold = lambda n: inn(t, B.MORPH - .06 + .014 * n, B.MORPH + .10 + .014 * n, 1.8) if hero else 0.   # the price folds into the card, letter by letter
                cw = lerp(RW, 1.84, mo) if hero else RW
                if fold(9) < 1:
                    c = lin('#ffffff') if hero else mixc('#9A9BA8', '#17161C', near); pop = 1 + (.16 * bump(t, B.ZERO - .02, B.ZERO + .30) if hero else 0)
                    for n, (o, x) in enumerate(zip(nm.o, nm.x)):
                        if (d := fold(n)) < 1: put(o, M @ T((-cw / 2 + RPAD + x, by(-.10, -.13) if not hero else by(-.15, -.18), .028 - .10 * d)) @ RX(rad(-26) * d), c)
                    rx = cw / 2 - RPAD - (0 if hero else by(.272, .335))
                    for n, (o, x) in enumerate(zip(pr.o, pr.x), len(nm.o)):
                        if (d := fold(n)) < 1: put(o, M @ T((rx + x, by(-.115, -.145) if not hero else by(-.205, -.235), .028 - .10 * d)) @ RX(rad(-26) * d), c)
                    if m_:
                        for o, x in zip(m_.o, m_.x): put(o, M @ T((RW / 2 - RPAD + x, by(-.115, -.145), .028)), mixc('#B9BAC6', '#6E6F7C', near))
        # it celebrates the way it does in the app: a little burst of beads, slowed by the air, then gone
        for t0, (cx, cy, cz), ids, sp, cols in ((B.HOOK + .27, (RING.x, RING.y, 1.7), range(0, 10), 3.4, ('#FF5A2A', '#FFB23E')), (B.ZERO - .02, (0, 0, .95), range(10, 34), 5.2, ('#07B488', '#9BE04A', '#46DB9C'))):
            x = t - t0
            if not 0 < x < 1.05: continue
            for i in ids:
                q = np.random.default_rng(40 + i); a = 2 * math.pi * (i + q.uniform(-.3, .3)) / len(ids) * 1.0; v0 = sp * q.uniform(.65, 1.2); d = (1 - math.exp(-3.4 * x)) / 3.4
                e = (by(1.25, 2.1), .30) if t0 > 5 else (.55, .55); px, py = cx + math.cos(a) * (e[0] + v0 * by(.62, .9) * d), cy + math.sin(a) * (e[1] + v0 * d) - .9 * x * x; pz = cz + q.uniform(-.2, 1.) * v0 * .5 * d
                k = min(1, x / .06) * (1 - u_(x, .30, .75 + .25 * q.random())) ** 1.4 * q.uniform(.035, .082)
                if k > .002: put(s.beads[i], F @ T((px, py, pz)) @ SC(k), lin(cols[i % len(cols)]))
        # ---- 4. offline: the $0 row is now the Wi-Fi switch
        if B.MORPH < t < B.PULL[0] + .5:
            away = 1 - inn(t, B.PULL[0], B.PULL[0] + .30, 1.9); up = lerp(spring(t, B.MORPH + .20, 2.4, .6), 1, io(t, B.MORPH + .26, B.MORPH + .60)); dn = 1.7 * inn(t, B.PULL[0], B.PULL[0] + .4, 2); off = io2(t, B.OFF - .10, B.OFF + .13, 2.6)
            mo = io(t, B.MORPH - .02, B.MORPH + .42); zt = -1.05 + RR + .30 - .20 * mo
            if up > .01 and away > .01: put(s.bigknob, F @ T((away * lerp(.46, -.46, off) - .02 * kick(t, B.OFF + .12, 3.2, .3), lerp(0, KNOB_Y, mo), zt + .02 + .10 * up - dn)) @ SC(away * up), lin('#FFFFFF'))
            for i, o in enumerate(s.arcs):
                u = spring(t, B.WIFI[i], 2.5, .55); dr = inn(t, B.DROP[3 - i], B.DROP[3 - i] + .26, 2.4) if i else inn(t, B.DROP[2] + .1, B.DROP[2] + .36, 2.4)
                if u > .01 and dr < 1: put(o, F @ T((0, ARC_Y, lerp(-.2, .34, u) - .62 * dr)), mixc('#0DB387', '#8F82BE', io(t, B.OFF, B.OFF + .2)))
            c = mixc('#17161C', '#FFF3EA', io(t, B.OFF, B.OFF + .5))
            gap = .24; half = (s.w_off[0].w + gap + s.w_off[1].w) / 2; xs = by((0, 0), (s.w_off[0].w / 2 - half, half - s.w_off[1].w / 2))
            for w, x, y, d in zip(s.w_off, xs, by((.98, .10), (.16, .16)), (0, .20)): word(w, x, y, B.OFFLINE + d, B.PULL[0] - .07 + (by(.08, .15) if d else 0), .34, c, st=.04)
        # ---- 5. private: it was your Mac all along
        if mac:
            put(s.bez, F @ T((0, 0, -.022))); put(s.lidback, F @ T((0, 0, -.044))); yb = -(DH / 2 + .55) + .02
            b = T((0, yb, HZ - .10)); put(s.base, b); put(s.well, b @ T((0, 2.55, .012))); put(s.keys, b @ T((0, -.05, .10))); put(s.pad, b @ T((0, -3.75, .012))); put(s.notch, b @ T((0, -(DH + 1.05) / 2 - .02, -.12)) @ RX(rad(90)) @ SC((1, .35, 1))); put(s.cyc, Matrix.Identity(4))
            if t < B.CLACK:
                for w, y, d in zip(s.w_mac, (1.15, -1.75), (0, .22)): word(w, -.4, y, B.MAC + d, None, .55, lin('#FFF6EE'), st=.030, k=flat)
        # ---- 6. the logo rises out of the lid
        if t >= B.CLACK - .004: put(s.seamo, LIDTOP @ T((0, 0, -.345)))
        if t >= B.CLACK - .02:
            k = s.lpx; X0, Y0 = -(402 + 1998) / 2, 615.; L = LIDTOP
            a = spring(t, B.LOGO, 2.2, .55)
            if a > .01: put(s.larrow, L @ T(((532 + X0) * k, (Y0 - 490) * k, lerp(-.30, .16, a))) @ SC(321 * k))
            h = spring(t, B.LOGO + .10, 1.9, .5)
            if h > .01: put(s.halo2, L @ T(((503 + X0) * k, (Y0 - 411) * k - .28 + .25 * (1 - h), lerp(-1.1, .86, h) + .05 * math.sin(3 * t))) @ RZ(rad(24)) @ RX(rad(-39)) @ SC(98 * k * lerp(.6, 1, h)))
            for i, (o, x) in enumerate(zip(s.w_logo.o, s.w_logo.x)):
                a = spring(t, B.LETTERS[i], 2.4, .58)
                if a > .01: put(o, L @ T(((872 + X0) * k + x, (Y0 - 841) * k, lerp(-.02, .20, a))) @ RX(rad(-30) * (1 - min(1, a))))
            TB = T((0, 0, TABLE_Z)); word(s.w_soon, 0, -18.0, B.SOON, None, .13, INK, frame=TB, st=.014)
            gap = .7; tot = sum(w.w for w in s.w_words) + 2 * gap; x = -tot / 2
            for w, t0, c in zip(s.w_words, B.WORDS, ('#BE2C08', '#BE2C08', '#BE2C08')): word(w, x + w.w / 2, -21.4, t0, None, .13, lin(c), frame=TB, st=.012, f=2.8); x += w.w + gap
        eye, tgt, fov, foc = camera(t); put(s.cam, Matrix.Translation(eye) @ (tgt - eye).to_track_quat('-Z', 'Y').to_matrix().to_4x4())
        return P

    def _caplen(s, o, L, r, bend=0.):
        """Keep the capsule's round ends round while it stretches, and bend it onto the ring."""
        v = s.capv.copy(); core = np.clip(v[:, 0], -.5, .5); v[:, 0] = core * (1 - 2 * r / L * .9) + (v[:, 0] - core) * r / L; v[:, 1] += bend * (v[:, 0] * L) ** 2 / 2 / r; o.data.vertices.foreach_set('co', v.ravel()); o.data.update()

    def _pill(s, k):
        v, _ = slab_geo(lerp(RW, 1.84, k), lerp(RHH, .92, k), .17, lerp(.22, .459, k), .05); s.hero.data.vertices.foreach_set('co', v.ravel()); s.hero.data.update()

    # -- light and colour at time t -------------------------------------------------------------------
    def shade(s, t):
        i = max(k for k, (a, *_r) in enumerate(THEMES) if t >= a or k == 0); t0, new, how = THEMES[i]; old = THEMES[i - 1][1] if i else new
        k = io(t, t0, t0 + .55) if i else 1.; bp = bpos(t); w = s.wall_m
        at = {'hook': RING.xy, 'card': (CO.x, CO.y + .9), 'zero': (by(.6, 1.6), 0), 'knob': (0, KNOB_Y), None: (0, 0)}[how]
        r = by(7.2, 9.4) * out(t, t0, t0 + .95, 2.2) if i else 9; pull = io(t, *B.PULL)
        w.set(a0=lin(old[0]), b0=lin(old[1]), a1=lin(new[0]), b1=lin(new[1]), fx=at[0], fy=at[1], r0=r - 1.0 if i else 90, r1=r + .1 if i else 99, ph=t * .7, g0=lerp(by(-3.1, -2.5), -6.6, pull), g1=lerp(by(2.3, 1.9), 5.2, pull), wob=lerp(1, 2, pull))
        x = u_(t, t0, t0 + .95); w.set(rr=r - .3 if i else 99, fk=(.85 if i else 0) * (1 - x) ** .8 * min(1, x / .08), fc=mixc(new[4], '#ffffff', .45))
        if i and r > by(6.9, 9.1): w.set(r0=90, r1=99)
        gc = mixc(old[4], new[4], k); talk = sum(bump(t, a, a + .30) * h for a, h in ((2.20, .7), (2.40, 1.), (2.62, .8), (2.78, .55))); dusk = io(t, B.OFF, B.OFF + .6)
        w.set(gx=bp.x + .3 * bscale(t), gy=bp.y - .35 * bscale(t), gs=-lerp(lerp(.75, .42, dusk), .085, pull), gc=gc, gk=io(t, B.HOOK - .1, B.HOOK + .4) * (.55 + .4 * talk + .30 * dusk))
        ba, bb = mixh(old[2], new[2], k), mixh(old[3], new[3], k)
        busy = lerp(0, 1, io(t, B.LISTEN[0], B.LISTEN[0] + .2)) * (1 - io(t, B.FLIP, B.FLIP + .3)) + io(t, B.FLICK, B.FLICK + .2) * (1 - io(t, B.ZERO, B.ZERO + .3)) + dusk
        core = .40 + .5 * talk + .30 * dusk + .25 * bump(t, B.ZERO, B.ZERO + .6); fin = io(t, B.LOGO, B.LOGO + .5); s.buddy_m.set(a=ba, b=bb, core=core + .15 * fin)
        s.halo_m.set(a=bb, b=mixc(bb, '#ffffff', .25), core=.45, phase=-t * 1.15, spin=1.5 * min(1, busy) * (1 - .5 * fin))
        # exposure of the set: bright day, then dusk (the buddy is the light), then a warm morning on the lid
        day, morn = 1 - dusk, io(t, B.CLACK - .05, B.CLACK + .8)
        w.set(dif=lerp(.5, .42, dusk), emi=lerp(.46, .62, dusk)); s.bg.default_value = lerp(lerp(.55, .22, dusk), .55, morn)
        s.ink_m.set(e=.55 * dusk); s.soft_m.set(e=lerp(.24, .10, dusk)); s.lit_m.set(e=lerp(.55, .30, morn))
        room = pull; s.aim(s.key, WALL @ Vector((-4.2, 5.2, 7.2)), WALL @ Vector((0, 0, 0)), lerp(820, 210, dusk) * (1 - room), '#fff6ee' if dusk < .5 else '#cdbcff')
        s.aim(s.side, WALL @ Vector((5.2, -.5, 3.4)), WALL @ Vector((0, 0, .6)), lerp(210, 120, dusk) * (1 - room), gc)
        s.room.data.size = lerp(46, 26, morn); s.room.data.size_y = lerp(46, 26, morn); s.aim(s.room, (-34, lerp(-34, 14, morn), 46), (0, -7, HZ), lerp(26000, 82000, morn) * room, mixc('#d9ccff', '#fff3e6', morn)); s.aim(s.room2, (46, -10, 24), (0, -7, HZ), lerp(9000, 30000, morn) * room, '#ffc9ae')
        s.table_m.set(a=mixc('#B9A6DE', '#FFE6D2', morn), b=mixc('#F3A9A6', '#FFB08C', morn), gk=.75 * io(t, B.CLOSE[0], B.CLOSE[1]) * lerp(1, .30, morn), dif=lerp(.55, .62, morn), emi=lerp(.38, .34, morn))
        s.seam_m.set(e=lerp(7, 3.2, morn) * lerp(.15, 1, u_(t, B.CLACK - .03, B.CLACK + .05))); gp = lerp(-19, 15, io(t, *B.GLARE))
        for m, kk in ((s.metal_m, .9), (s.logo_m, .85)): m.set(p=gp, gk=kk * bump(t, B.GLARE[0] - .1, B.GLARE[1] + .1) ** .5)
        s.hero_m.set(tint=mixc('#46DB9C', '#B9A9EA', io(t, B.OFF - .02, B.OFF + .16)))
        # interface states
        cm = s.card_m; x = out(t, B.CLICK[0] + .03, B.CLICK[0] + .42, 2.2); cm['A'].set(f0=lerp(1.35, -.3, x), f1=lerp(1.0, -.65, x))
        for key, a, b, lo, hi in (('B', B.CLICK[1], B.CLICK[1] + .36, .20, .98), ('D', B.CLICK[3], B.CLICK[3] + .34, .362, .935)):
            q = lerp(lo, hi, u_(t, a, b)); cm[key].set(f1=q + .004, f0=q - .004)
        n = len(s.circ_p); kk = max(2, int(n * io(t, B.CLICK[2], B.CLICK[2] + .34))); v = s.circ_v.reshape(-1, 20, 3).copy(); cut = min(len(v) - 1, kk + 5); v[cut:] = v[cut].mean(0); s.circ.data.vertices.foreach_set('co', v.ravel()); s.circ.data.update()
        eye, tgt, fov, foc = camera(t); c = s.cam.data; c.lens = 12 / math.tan(rad(fov) / 2); fd = (foc - eye).length; c.dof.focus_distance = fd
        c.dof.aperture_fstop = lerp(by(1, 1.5) * lerp(.50, .85, io(t, B.HOOK, B.HOOK + .5)), by(.45, .75), pull)

    def frame(s, f, path):
        t = f / B.FPS; s.sc.frame_set(f); h = s.sc.render.motion_blur_shutter / 2
        poses = [s.pose(t + d / B.FPS) for d in (-h, h, 0)]                      # the middle one last: shapes stay as they are now
        s.bk.bake([poses[0], poses[2], poses[1]], (f - h, f, f + h), s.all); s.shade(t); s.sc.render.filepath = path; bpy.ops.render.render(write_still=True)


if __name__ == '__main__':
    a = argparse.ArgumentParser(); a.add_argument('--still', type=float, nargs='*'); a.add_argument('--range', type=int, nargs='+'); a.add_argument('--w', type=int, default=540); a.add_argument('--spp', type=int, default=12); a.add_argument('--out', default='out'); a.add_argument('--noblur', action='store_true'); a.add_argument('--fps', type=int, default=30); a.add_argument('--step', type=int, default=1)
    a = a.parse_args(); B.FPS = a.fps; t0 = time.time(); film = Film(a.w, a.spp); print(f'built in {time.time() - t0:.1f}s', flush=True)
    if a.noblur: film.sc.render.use_motion_blur = False
    fr = [round(x * B.FPS) for x in a.still] if a.still else range(a.range[0], a.range[1], a.step); os.makedirs(a.out, exist_ok=True)
    for f in fr:
        p = f'{a.out}/{f:04d}.png'
        if a.range and os.path.exists(p): continue
        t0 = time.time(); film.frame(f, p); print(f'frame {f} {time.time() - t0:.1f}s', flush=True)
