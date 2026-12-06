"""The eight 3D shots of "Signal Lost": journey, passenger, hands, camera, per shot.

Run:  blender-python shots.py shot=s05 [preview=1] [frames=1,60,120] [spp=16] [res=1920x804]
Scene frame 1 of every shot is its first frame; the screen sequence (screens/seq/main, T = 4.0 s at 0001.jpg)
is offset so the laptop shows film time T = start + (frame - 1) / 24.

Story beats the 3D follows: the train runs through the city in the rain (1-2), dives into a tunnel (3), slows
and stops there (4-6: "the train's stuck"), then rolls out into sodium light (7) and on through the city (8).
"""
import sys, os, math, random
import bpy
from mathutils import Vector, Matrix, Euler

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from prod.scene import Scene, LAPTOP_AT, HIP, SCREENS
from prod.exterior import PORTAL, EXIT, LAMP_STEP, rain, animate_sliders
from prod.laptop import H as LAP_H
from prod.common import ROOT, look_at

FPS = 24
SEQ_T0 = 4.0
SEQ_N = 672
#            start (s), frames, motion blur
# name: (start s, frames, motion blur, final samples). Samples are per shot: OIDN at 8 spp matches 16 spp on the
# bright screen-lit close-ups (checked on s05 f200); the dark, motion-blurred shots keep more. s01's bokeh is
# ~200 px soft already, so motion blur there only doubled the cost.
SHOTS = {"s01": (0.0, 96, False, 12), "s02": (4.0, 96, False, 10), "s03": (8.0, 30, True, 12),
         "s04": (10.0, 72, False, 10), "s05": (13.0, 288, False, 8), "s06": (25.0, 168, False, 8),
         "s07": (32.0, 120, True, 12), "s08": (37.0, 168, True, 12),
         "s02b": (5.75, 72, False, 10)}
OUT = os.path.join(ROOT, "renders")
TP = LAPTOP_AT + Vector((-0.0555, 0.0, LAP_H))          # trackpad centre (world)


def screen_center(lap):
    bpy.context.view_layer.update()
    return lap.hinge.matrix_world @ lap.screen_center_local


def dim_facades(k):
    """Lit office windows far out of focus merge into a flat wash: thin them out for the wide shots."""
    for m in bpy.data.materials:
        if m.name.startswith("facade"):
            for n in m.node_tree.nodes:
                if n.type == "MATH" and n.operation == "MULTIPLY" and not n.inputs[1].is_linked and n.inputs[1].default_value > 0.1:
                    n.inputs[1].default_value *= k
                if n.type == "MATH" and n.operation == "LESS_THAN" and not n.inputs[1].is_linked and n.inputs[1].default_value < 0.5:
                    n.inputs[1].default_value *= 0.5


def interp(kind):
    bpy.context.preferences.edit.keyframe_new_interpolation_type = kind


class Shot:
    def __init__(self, name, rain_on=True):
        self.name = name
        self.T0, self.N, self.mblur, self.spp = SHOTS[name]
        self.sc = sc = Scene(screen=self._screen_path(), sequence_frames=self._seq_frames(), rain_on=rain_on)
        if self._seq_frames():
            node = sc.screen_mat.node_tree.nodes[sc.screen_mat["tex"]]
            node.image_user.frame_offset = int(round((self.T0 - SEQ_T0) * FPS))
            node.image_user.frame_start = 1
        self.p, self.lap, self.ext, self.car = sc.person, sc.lap, sc.ext, sc.car
        # every finger IK exists from the start (off), so its influence is keyed on every pose key
        for S, fi in ((".L", 4), (".L", 5), (".R", 2), (".R", 3)):
            self.p.ik(S, fi, Vector((0, 0, 0))); self.p.ik_off(S, fi)
        self.win = self.car.windows[(-1, 0)]
        self.wx = self.win["center"].x
        s = sc.s
        s.frame_start, s.frame_end = 1, self.N
        interp("LINEAR")

    # the laptop shows the screen sequence while the film time is inside it, else the last frame
    def _screen_path(self):
        if self.T0 + self.N / FPS <= SEQ_T0: return os.path.join("seq", "main", "0001.jpg")
        if self.T0 >= SEQ_T0 + SEQ_N / FPS: return os.path.join("seq", "main", f"{SEQ_N:04d}.jpg")
        return os.path.join("seq", "main", "0001.jpg")

    def _seq_frames(self):
        if self.T0 + self.N / FPS <= SEQ_T0 or self.T0 >= SEQ_T0 + SEQ_N / FPS: return 0
        return self.N

    def t(self, f):            # film time of scene frame f
        return self.T0 + (f - 1) / FPS

    def f(self, T):            # scene frame of film time T
        return 1 + (T - self.T0) * FPS

    # ------------------------------------------------------------------ journey
    def journey(self, s_of_t, step=4):
        """Key the exterior position s(t) (t in shot seconds) every `step` frames, linear in between."""
        for fr in list(range(1, self.N + 1, step)) + [self.N + 1]:
            self.ext.at(fr, s_of_t((fr - 1) / FPS))

    # ------------------------------------------------------------------ camera with a breath of handheld
    def cam(self, keys, shake=0.0012, seed=5):
        """keys: [(frame, loc, at, lens, fstop, focus_point)], eased. A parent empty adds slow handheld drift."""
        interp("BEZIER")
        for fr, loc, at, lens, fstop, focus in keys:
            self.sc.camera(loc, at, lens, fstop, focus, frame=fr)
        rig = bpy.data.objects.new("handheld", None)
        self.sc.s.collection.objects.link(rig)
        cam = self.sc.cam
        mw = cam.matrix_world.copy()
        cam.parent = rig
        cam.matrix_parent_inverse = rig.matrix_world.inverted()
        r = random.Random(seed)
        for fr in range(-12, self.N + 24, 12):
            rig.location = (r.gauss(0, shake), r.gauss(0, shake), r.gauss(0, shake * 0.7))
            rig.rotation_euler = (r.gauss(0, shake * 0.35), r.gauss(0, shake * 0.35), r.gauss(0, shake * 0.25))
            rig.keyframe_insert("location", frame=fr); rig.keyframe_insert("rotation_euler", frame=fr)
        interp("LINEAR")

    # ------------------------------------------------------------------ passenger
    def pose_key(self, fr):
        interp("BEZIER"); self.p.key(fr); interp("LINEAR")

    def seated(self, breath=True):
        self.sc.sit(lean=14, pitch=24)

    def left_mod(self, keys=("ctrl", "opt"), press=0.0):
        """Left hand on the bottom-left modifiers: pinky on keys[0], ring on keys[1]; press pushes the caps (m)."""
        p, lap = self.p, self.lap
        k0, k1 = lap.key_world(keys[0]), lap.key_world(keys[1])
        mid = (k0 + k1) / 2
        p.arm(".L", mid + Vector((-0.100, -0.016, 0.030)), (1, -0.06, -0.16), (0.04, -0.12, -1), Vector((-0.8, -0.6, 0.85)))
        p.ik(".L", 5, k0 + Vector((-0.003, 0.0, 0.0060 - press)))
        p.ik(".L", 4, k1 + Vector((-0.002, 0.0, 0.0060 - press)))
        p.ik_off(".L", 5, False); p.ik_off(".L", 4, False)
        p.curl(".L", 3, 16, 26, 14, 0); p.curl(".L", 2, 12, 20, 12, 4); p.curl(".L", 1, 8, 12, 8)
        for k in keys: lap.set_press(k, press)

    def left_home(self):
        p = self.p
        p.ik_off(".L", 5); p.ik_off(".L", 4)
        F = self.lap.key_world("r2_F")
        p.arm(".L", F + Vector((-0.095, 0.010, 0.042)), (1, -0.12, -0.22), (0, -0.25, -1), Vector((-0.8, -0.7, 0.85)))
        p.relax(".L", 0.9)

    def right_home(self):
        self.p.ik_off(".R", 2); self.p.ik_off(".R", 3)
        J = self.lap.key_world("r2_J")
        self.p.arm(".R", J + Vector((-0.095, -0.010, 0.042)), (1, 0.12, -0.22), (0, 0.25, -1), Vector((-0.8, -1.45, 0.85)))
        self.p.relax(".R", 0.9)

    def right_pad(self, dx=0.0, lift=0.0):
        """Right hand on the trackpad: index and middle on the glass (two-finger scroll), ring and pinky tucked."""
        p = self.p
        base = TP + Vector((-0.012 + dx, -0.022, 0.0))
        p.arm(".R", base + Vector((-0.080, -0.006, 0.040 + lift)), (1, 0.18, -0.30), (0, 0.22, -1), Vector((-0.8, -1.45, 0.85)))
        p.ik(".R", 2, base + Vector((0.012, 0.010, 0.0060 + lift)))
        p.ik(".R", 3, base + Vector((0.014, -0.010, 0.0060 + lift)))
        p.ik_off(".R", 2, False); p.ik_off(".R", 3, False)
        p.curl(".R", 4, 48, 66, 36, -4); p.curl(".R", 5, 54, 66, 34, -9); p.curl(".R", 1, 14, 18, 10)

    # ------------------------------------------------------------------ render
    def output(self, spp=16, res=(1920, 804), preview=False):
        sc = self.sc
        sc.render_settings(samples=spp, res=res)
        cy = sc.s.cycles
        cy.adaptive_threshold = 0.04 if preview else 0.03
        cy.denoising_prefilter = "ACCURATE"
        sc.s.render.use_motion_blur = self.mblur and not preview
        d = os.path.join(OUT, self.name)
        os.makedirs(d, exist_ok=True)
        sc.s.render.filepath = os.path.join(d, "####")
        sc.s.render.image_settings.file_format = "PNG"; sc.s.render.image_settings.color_depth = "16"
        # resumable: skip frames already on disk, claim a frame with a placeholder while it renders
        sc.s.render.use_overwrite = False; sc.s.render.use_placeholder = True


# ====================================================================== the shots
def s01():
    """ECU: rain on the window, the city sliding by as bokeh. Nobody in frame."""
    sh = Shot("s01")
    for ob in sh.p.parts + [sh.p.rig]: ob.hide_render = True
    g = sh.win["center"]
    tgt = Vector((g.x - 0.03, sh.win["glass_out_y"], g.z + 0.10))
    rain(sh.win, sh.sc.rain_c, seed=19, n=1800, sliders=0, region=(tgt.x, tgt.z, 0.34, 0.20), name="beads_ecu", small=True)
    animate_sliders(sh.sc.sliders, 1, sh.N, g.z - 0.4)
    sh.journey(lambda t: 150 + 9.0 * t)
    sh.ext.bokeh_field(100, 320, 700)
    sh.ext.city_glow(-150.0, 560.0, strength=0.85)          # what the drops refract: sky glow, lit streets
    sh.car.set_lights(0.4)
    eye0 = Vector((g.x + 0.07, g.y + 0.30, g.z + 0.08))
    eye1 = Vector((g.x + 0.04, g.y + 0.27, g.z + 0.085))
    sh.cam([(1, eye0, tgt, 70, 4.0, tgt), (sh.N, eye1, tgt + Vector((-0.01, 0, 0)), 70, 4.0, tgt)], shake=0.0006)
    return sh


def s02():
    """Push in on the laptop, the hands and the coffee; a two-finger flick scrolls to the diagram."""
    sh = Shot("s02")
    sh.journey(lambda t: 230 + 11.0 * t)
    sh.car.set_lights(0.4)
    sh.seated()
    sh.left_home(); sh.right_pad(0.0); sh.pose_key(1)
    sh.pose_key(sh.f(4.62))
    sh.right_pad(0.028); sh.pose_key(sh.f(4.95))                    # the flick (fingers travel up the pad)
    sh.right_pad(0.030, lift=0.006); sh.pose_key(sh.f(5.12))
    sh.right_pad(0.004, lift=0.002); sh.pose_key(sh.f(5.7))
    sh.right_pad(0.0); sh.pose_key(sh.N)
    at0, at1 = Vector((-0.17, -1.04, 0.84)), Vector((-0.15, -1.06, 0.86))
    sh.cam([(1, Vector((-0.56, -0.50, 1.10)), Vector((-0.12, -1.06, 0.80)), 32, 2.8, LAPTOP_AT + Vector((0.0, 0.0, 0.05))),
            (sh.N, Vector((-0.45, -0.62, 1.05)), Vector((-0.11, -1.07, 0.82)), 35, 2.8, LAPTOP_AT + Vector((0.02, 0.0, 0.08)))])
    return sh


def s02b():
    """Out of the screen. Frame 1 is square on the laptop's screen, the screen's width filling the frame (Open, the
    Remotion titles, lands on exactly this picture). The camera eases back and rises over the passenger's right
    shoulder, orbiting the screen, until it rests behind the seat: hood, laptop, coffee, rain on the window."""
    sh = Shot("s02b")
    sh.journey(lambda t: 230 + 11.0 * (t + sh.T0 - 4.0))           # carries on s02's run through the city
    sh.car.set_lights(0.4)
    sh.seated()
    sh.left_home(); sh.right_pad(0.004, lift=0.002); sh.pose_key(1)
    sh.right_pad(0.0); sh.pose_key(sh.f(6.3)); sh.pose_key(sh.f(7.0))
    sh.right_home(); sh.pose_key(sh.f(7.6)); sh.pose_key(sh.N)
    bpy.context.view_layer.update()
    C = screen_center(sh.lap)
    hm = sh.lap.hinge.matrix_world.to_3x3()
    n = (hm @ Vector((-1, 0, 0))).normalized()                    # the screen faces the passenger
    lens0, lens1 = 35.0, 32.0
    d0 = 0.985 * (sh.lap.screen_size[0] / 2) / (18.0 / lens0)
    P = [C + n * d0,                                                # square on, the screen filling the width
         C + n * 0.62 + Vector((0.0, 0.30, 0.30)),                  # back and up, toward the aisle
         Vector((-0.80, -0.60, 1.50)),                              # over the right shoulder
         Vector((-1.12, -0.50, 1.52))]                              # behind the seat
    T1 = C + Vector((0.02, -0.10, 0.02))                            # end: the screen a touch right of centre, window beyond

    def bez(u):
        a = 1 - u
        return P[0] * a ** 3 + P[1] * 3 * a * a * u + P[2] * 3 * a * u * u + P[3] * u ** 3

    def ease(x, v1=0.25):                                           # from rest, to a slow drift at the end
        return (-2 * x ** 3 + 3 * x ** 2) + v1 * (x ** 3 - x ** 2)

    keys = []
    for fr in range(1, sh.N + 2):
        u = ease(min(1.0, (fr - 1) / (sh.N - 1)))
        if fr > sh.N: u = 1.0 + 0.25 / (sh.N - 1)
        at = C.lerp(T1, u)
        keys.append((fr, bez(min(u, 1.0)) if u <= 1.0 else P[3] + (P[3] - bez(0.99)) * 0.25, at,
                     lens0 + (lens1 - lens0) * u, 2.8, at))
    sh.cam(keys, shake=0.0004, seed=12)
    return sh


def s03():
    """From behind, across the aisle: the window's city light is cut off as the train dives into the tunnel."""
    sh = Shot("s03")
    s_in = PORTAL - sh.wx
    sh.journey(lambda t: s_in + 20.0 * (t - 13 / FPS), step=2)
    sh.car.set_lights(0.4)
    sh.seated(); sh.left_home(); sh.right_home(); sh.pose_key(1)
    sh.cam([(1, Vector((-1.55, 0.30, 1.45)), Vector((-0.20, -1.25, 0.98)), 35, 2.8, LAPTOP_AT),
            (sh.N, Vector((-1.50, 0.24, 1.44)), Vector((-0.20, -1.26, 0.98)), 35, 2.8, LAPTOP_AT)])
    return sh


def stop_s(sh, k=10):
    """Where the train stops: a tunnel lamp on the hero side a little ahead of the window."""
    return PORTAL + 8 + LAMP_STEP * k - (sh.wx + 1.1)


def s04():
    """Macro: the train slows to a stop; the left hand slides to the corner and presses control + option."""
    sh = Shot("s04")
    s_stop, T_stop, v0 = stop_s(sh), 2.2, 6.0
    sh.journey(lambda t: s_stop - v0 * max(T_stop - t, 0) ** 2 / (2 * T_stop), step=2)
    sh.car.set_lights(0.16)
    sh.seated(); sh.right_home()
    sh.left_home(); sh.pose_key(1); sh.pose_key(sh.f(10.9))
    sh.left_mod(press=0.0); sh.pose_key(sh.f(11.55))
    sh.left_mod(press=0.0); sh.pose_key(sh.f(11.92))
    sh.left_mod(press=0.0011); sh.pose_key(sh.f(12.02))
    sh.pose_key(sh.N)
    _key_caps(sh, ("ctrl", "opt"), [(1, 0), (sh.f(11.92), 0), (sh.f(12.02), 0.0011), (sh.N, 0.0011)])
    k = (sh.lap.key_world("ctrl") + sh.lap.key_world("opt")) / 2
    sh.cam([(1, k + Vector((-0.075, 0.150, 0.100)), k + Vector((0.0, -0.018, 0.0)), 50, 2.8, k + Vector((0, 0, 0.004))),
            (sh.N, k + Vector((-0.064, 0.128, 0.088)), k + Vector((0.0, -0.014, 0.0)), 50, 2.8, k + Vector((0, 0, 0.004)))],
           shake=0.0003)
    return sh


def _key_caps(sh, names, keys):
    interp("BEZIER")
    for n in names:
        ob = sh.lap.keys[n]["ob"]
        for fr, amt in keys:
            sh.lap.set_press(n, amt); ob.keyframe_insert("location", index=2, frame=fr)
    interp("LINEAR")


def s05():
    """Rack focus from the held keys to the screen; the question, the buddy's flights, the answer."""
    sh = Shot("s05")
    s_stop = stop_s(sh)
    sh.journey(lambda t: s_stop, step=sh.N)
    sh.car.set_lights(0.16)
    sh.seated(); sh.right_home()
    sh.left_mod(press=0.0011); sh.pose_key(1); sh.pose_key(sh.f(15.72))
    sh.left_mod(press=0.0); sh.pose_key(sh.f(15.84))
    sh.left_home(); sh.pose_key(sh.f(16.5)); sh.pose_key(sh.N)
    _key_caps(sh, ("ctrl", "opt"), [(1, 0.0011), (sh.f(15.72), 0.0011), (sh.f(15.82), 0.0), (sh.N, 0.0)])
    k = (sh.lap.key_world("ctrl") + sh.lap.key_world("opt")) / 2
    scr = screen_center(sh.lap)
    # from the aisle side at keyboard height: the held keys sharp in the foreground, the screen soft behind;
    # rack to the screen as the question is asked, then arc a little toward it while Clack answers
    n = Vector((-0.927, 0.0, 0.375))                      # screen normal (lid open 112 degrees)
    def orbit(theta, d, dz):
        t = math.radians(theta)
        return scr + Vector((-math.cos(t) * 0.93 * d, math.sin(t) * d, dz))
    e0, e1, e2 = orbit(41, 0.40, 0.0), orbit(37, 0.385, 0.012), orbit(31, 0.37, 0.03)
    a0 = scr.lerp(k, 0.42) + Vector((0, 0, 0.012))
    a1 = scr + Vector((0, 0.0, -0.032))
    a2 = scr + Vector((0, 0.0, -0.028))
    sh.cam([(1, e0, a0, 28, 2.0, k + Vector((0, 0, 0.008))),
            (int(sh.f(13.9)), e0 + Vector((0.002, -0.001, 0)), a0, 28, 2.0, k + Vector((0, 0, 0.008))),
            (int(sh.f(15.2)), e1, a1, 31, 3.2, scr + Vector((0, 0, -0.03))),
            (sh.N, e2, a2, 34, 4.0, scr + Vector((0, 0, -0.03)))], shake=0.0005)
    return sh


def s06():
    """Over the right shoulder: fn + control, a mumbled message, clean words land in Notes."""
    sh = Shot("s06")
    sh.journey(lambda t: stop_s(sh), step=sh.N)
    sh.car.set_lights(0.16)
    sh.seated(); sh.right_home()
    sh.left_home(); sh.pose_key(1)
    sh.left_mod(("fn", "ctrl"), 0.0); sh.pose_key(sh.f(25.36))
    sh.left_mod(("fn", "ctrl"), 0.0011); sh.pose_key(sh.f(25.46)); sh.pose_key(sh.f(29.38))
    sh.left_mod(("fn", "ctrl"), 0.0); sh.pose_key(sh.f(29.5))
    sh.left_home(); sh.pose_key(sh.f(30.2)); sh.pose_key(sh.N)
    _key_caps(sh, ("fn", "ctrl"), [(1, 0), (sh.f(25.36), 0), (sh.f(25.46), 0.0011), (sh.f(29.38), 0.0011), (sh.f(29.48), 0), (sh.N, 0)])
    scr = screen_center(sh.lap)
    sh.cam([(1, Vector((-0.98, -0.68, 1.48)), scr + Vector((0, 0.0, -0.01)), 45, 3.2, scr),
            (sh.N, Vector((-0.90, -0.71, 1.45)), scr + Vector((0, 0.0, -0.01)), 47, 3.2, scr)])
    return sh


def s07():
    """Wide from behind across the aisle: the train rolls out of the tunnel and sodium light sweeps through."""
    sh = Shot("s07")
    s_exit = EXIT - sh.wx
    sh.journey(lambda t: s_exit + 8.0 * (t - 1.2) + 0.6 * (t * t - 1.44), step=2)
    sh.ext.passing_lights(EXIT + 9, EXIT + 120, step=21.0)
    sh.car.set_lights(0.16)
    dim_facades(0.3)
    sh.seated(); sh.left_home(); sh.right_home(); sh.pose_key(1)
    sh.cam([(1, Vector((-2.7, 0.15, 1.62)), Vector((-0.45, -0.95, 0.95)), 26, 4.0, Vector((-0.6, -1.0, 1.0))),
            (sh.N, Vector((-2.55, 0.10, 1.60)), Vector((-0.45, -0.97, 0.95)), 26, 4.0, Vector((-0.6, -1.0, 1.0)))])
    return sh


def s08():
    """A slow drift behind the seats while the city passes in the rain (the supers sit over this)."""
    sh = Shot("s08")
    sh.journey(lambda t: EXIT + 140 + 13.0 * t)
    sh.ext.bokeh_field(EXIT + 120, EXIT + 360, 600, seed=23)
    sh.ext.passing_lights(EXIT + 150, EXIT + 380, step=34.0, y=-5.0, z=3.2, energy=2600, seed=8, tilt=70,
                          colors=((1.0, 0.45, 0.12), (1.0, 0.45, 0.12), (0.78, 0.86, 1.0)))
    dim_facades(0.3)
    sh.car.set_lights(0.22)
    sh.seated(); sh.left_home(); sh.right_home(); sh.pose_key(1)
    # from the aisle, low behind the passenger: the hood against the rain and the passing lights
    foc = Vector((-0.62, -1.02, 1.22))
    sh.cam([(1, Vector((-1.20, -0.55, 1.50)), Vector((0.12, -1.50, 1.24)), 30, 2.8, foc),
            (sh.N, Vector((-1.12, -0.60, 1.49)), Vector((0.16, -1.52, 1.24)), 30, 2.8, foc)])
    return sh


BUILD = {"s01": s01, "s02": s02, "s02b": s02b, "s03": s03, "s04": s04, "s05": s05, "s06": s06, "s07": s07, "s08": s08}

if __name__ == "__main__":
    args = dict(a.split("=", 1) for a in sys.argv[1:] if "=" in a)
    name = args["shot"]
    sh = BUILD[name]()
    preview = args.get("preview") == "1"
    res = tuple(int(v) for v in args.get("res", "960x402" if preview else "1920x804").split("x"))
    sh.output(spp=int(args.get("spp", 8 if preview else sh.spp)), res=res, preview=preview)
    if args.get("save"): bpy.ops.wm.save_as_mainfile(filepath=args["save"])
    if preview:
        d = args.get("out", "/tmp/claude-0/s/457203548333/scratchpad/pv")
        os.makedirs(d, exist_ok=True)
        for fr in [int(x) for x in args.get("frames", "1").split(",")]:
            sh.sc.s.frame_set(fr)
            sh.sc.s.render.filepath = os.path.join(d, f"{name}_{fr:04d}.png")
            bpy.ops.render.render(write_still=True)
    else:
        a, b = (int(x) for x in args.get("range", f"1-{sh.N}").split("-"))
        sh.sc.s.frame_start, sh.sc.s.frame_end = a, b
        bpy.ops.render.render(animation=True)
