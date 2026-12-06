"""s00, the cold open: a locked-off phone video across the tracks of an underground station.

A black billboard hangs on the far wall. An express train whips through for two seconds, filling the frame with
motion-blurred stainless steel and lit windows. When it has gone the same billboard shows Clack. The camera
then pushes across the tracks until the billboard's screen fills the frame exactly, which is the first frame
of Open (the Remotion title sequence, motion/src/Open.tsx).

Before the train (s00i, the pre-roll): the creator's ident (assets/ident.mov, 2.79 s) plays on the same billboard,
station frames -32..16; its fade to black ends eight frames before the nose comes in. Its white frames light the hall.

Run:  blender-python station.py [preview=1] [frames=1,40,80,120] [spp=16] [res=1920x804]
      blender-python station.py pre=1 [range=1-49]       (s00i: output frame k is station frame k - 33)
World: x along the track (the train runs +x, left to right on screen), y away from the camera, z up,
z = 0 is the platform floor. Every random choice is seeded, so ranges rendered on different machines cut together.
"""
import sys, os, math, random
import bpy, bmesh, addon_utils
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from prod.common import (coll, link, box, quad, principled, emission, pbr, screen_material, look_at, ASSETS, ROOT)
from prod.carriage import thin_glass

FPS = 24
N = 120                      # 5.0 s
SPP = 16

# ---------------------------------------------------------------- layout (metres)
CAM_Z = 1.45                 # a phone held at chest height
LENS = 28.0
TAN = 18.0 / LENS            # half the horizontal field of view, as a tangent (36 mm sensor)
NEAR_WALL, EDGE_NEAR = -2.6, 3.0
TRACK_Y = 4.55
EDGE_FAR, WALL = 6.1, 9.6
COL_NEAR, COL_FAR = 1.9, 7.0
CEIL = 3.35
RAIL_Z, PIT_Z = -1.1, -1.35
X0, X1 = -75.0, 75.0         # the station box; tunnel beyond

# the billboard: a 2.39:1 screen, the same picture as the film frame, so the push ends on it exactly
BB_W = 4.5
BB_H = BB_W / (1920 / 804)
BB_Z = CAM_Z
BB_Y = WALL - 0.075          # screen surface

# ---------------------------------------------------------------- the train
V = 37.0                     # m/s (133 km/h): an express that does not stop here
CARS, CAR_L, GAP = 4, 17.0, 0.6
TRAIN_L = CARS * CAR_L + (CARS - 1) * GAP
HALF_W = 1.5                 # body half-width: sides at y = 3.05 and 6.05
T_NOSE = 1.0                 # the nose enters the frame (left edge, at the train's near side)
X_ENTER = -(TRACK_Y - HALF_W) * TAN
T_LOGO = 2.7                 # the billboard switches during the last car: only its windows flicker the logo
F_PUSH0, F_PUSH1 = 97, 120   # the push into the billboard
PUSH_END_V = 0.4             # end speed of the push, as a fraction of its mean (Open carries it on)

OUT = os.path.join(ROOT, "renders", "s00")

# the pre-roll: the ident on the billboard (16:9, cropped to the screen's 2.39:1: its type sits inside rows 190-865)
IDENT = os.path.join(ASSETS, "ident.mov")
IDENT_DIR = os.path.join(ASSETS, "ident")          # its 67 frames as PNG, made from IDENT when missing
IDENT_AT = -42                                     # the station frame that shows the ident's frame 0
PRE_A, PRE_B = -32, 16                             # rendered with the ident: its frames 10..58 (59 on is black)
OUT_PRE = os.path.join(ROOT, "renders", "s00i")     # output frame k = station frame PRE_A + k - 1
IDENT_STRENGTH = 3.6                               # as the logo: its white frames light the hall
GREEN_WHITE = (0.84, 1.0, 0.86)     # cool-white fluorescent with the green spike of old tubes


def nose_x(f):
    return X_ENTER + V * ((f - 1) / FPS - T_NOSE)


def interp(kind):
    bpy.context.preferences.edit.keyframe_new_interpolation_type = kind


def fcurves(id_data):
    """Every F-curve on an ID's action (Blender 5 keeps them in layers / strips / channel bags)."""
    ad = id_data.animation_data
    if not ad or not ad.action: return []
    a = ad.action
    if getattr(a, "layers", None):
        return [fc for ly in a.layers for st in ly.strips for cb in st.channelbags for fc in cb.fcurves]
    return list(a.fcurves)


def set_interp(id_data, kind):
    for fc in fcurves(id_data):
        for k in fc.keyframe_points: k.interpolation = kind
        fc.extrapolation = "LINEAR" if kind == "LINEAR" else "CONSTANT"


# ====================================================================== mesh builder
class MB:
    """Quads with per-face material slots and UVs in metres (u along x)."""
    def __init__(self):
        self.v, self.f, self.m, self.uv = [], [], [], []

    def quad(self, pts, mat, uvs=None):
        i = len(self.v)
        self.v += [tuple(p) for p in pts]
        self.f.append((i, i + 1, i + 2, i + 3)); self.m.append(mat)
        self.uv.append(uvs or [(0, 0), (1, 0), (1, 1), (0, 1)])

    def side(self, y, x0, x1, z0, z1, mat, normal=-1):
        """Quad in the plane y, facing -y (normal=-1) or +y. UV = (x, z)."""
        if normal < 0:
            pts = [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)]; uv = [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]
        else:
            pts = [(x1, y, z0), (x0, y, z0), (x0, y, z1), (x1, y, z1)]; uv = [(x1, z0), (x0, z0), (x0, z1), (x1, z1)]
        self.quad(pts, mat, uv)

    def end(self, x, y0, y1, z0, z1, mat, normal=1):
        """Quad in the plane x, facing +x (normal=1) or -x. UV = (y, z)."""
        if normal > 0:
            pts = [(x, y0, z0), (x, y1, z0), (x, y1, z1), (x, y0, z1)]
        else:
            pts = [(x, y1, z0), (x, y0, z0), (x, y0, z1), (x, y1, z1)]
        self.quad(pts, mat, [(p[1], p[2]) for p in pts])

    def flat(self, z, x0, x1, y0, y1, mat, normal=1):
        """Horizontal quad, facing up (normal=1) or down. UV = (x, y)."""
        if normal > 0:
            pts = [(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)]
        else:
            pts = [(x0, y1, z), (x1, y1, z), (x1, y0, z), (x0, y0, z)]
        self.quad(pts, mat, [(p[0], p[1]) for p in pts])

    def box(self, x0, x1, y0, y1, z0, z1, mat):
        self.side(y0, x0, x1, z0, z1, mat, -1); self.side(y1, x0, x1, z0, z1, mat, 1)
        self.end(x0, y0, y1, z0, z1, mat, -1); self.end(x1, y0, y1, z0, z1, mat, 1)
        self.flat(z0, x0, x1, y0, y1, mat, -1); self.flat(z1, x0, x1, y0, y1, mat, 1)

    def build(self, name, mats, c, parent=None):
        me = bpy.data.meshes.new(name)
        me.from_pydata(self.v, [], self.f)
        uvl = me.uv_layers.new(name="UVMap")
        for poly, uvs, mi in zip(me.polygons, self.uv, self.m):
            poly.material_index = mi
            for li, uv in zip(poly.loop_indices, uvs):
                uvl.data[li].uv = uv
        for m in mats: me.materials.append(m)
        ob = link(bpy.data.objects.new(name, me), c)
        if parent: ob.parent = parent
        return ob


def sphere(name, r, loc, mat, c, scale=(1, 1, 1)):
    bm = bmesh.new(); bmesh.ops.create_uvsphere(bm, u_segments=14, v_segments=9, radius=r)
    for v in bm.verts: v.co = Vector((v.co.x * scale[0], v.co.y * scale[1], v.co.z * scale[2])) + Vector(loc)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    for p in me.polygons: p.use_smooth = True
    me.materials.append(mat)
    return link(bpy.data.objects.new(name, me), c)


def cylinder(name, r, z0, z1, mat, c, seg=16, at=(0, 0), r2=None):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r, radius2=r if r2 is None else r2, depth=z1 - z0)
    bmesh.ops.translate(bm, verts=bm.verts, vec=(at[0], at[1], (z0 + z1) / 2))
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    for p in me.polygons: p.use_smooth = True
    me.materials.append(mat)
    return link(bpy.data.objects.new(name, me), c)


# ====================================================================== materials
def tile_material(name):
    """Glazed square tiles with dark grout: stack bond, a dark base band and a trim course near the top."""
    m = bpy.data.materials.new(name)
    nt = m.node_tree; Nn = nt.nodes; L = nt.links
    p = Nn["Principled BSDF"]
    tc = Nn.new("ShaderNodeTexCoord")
    sep = Nn.new("ShaderNodeSeparateXYZ"); L.new(tc.outputs["Object"], sep.inputs[0])
    # walls are planes of constant y: the tile grid runs in (x, z)
    comb = Nn.new("ShaderNodeCombineXYZ")
    L.new(sep.outputs["X"], comb.inputs["X"]); L.new(sep.outputs["Z"], comb.inputs["Y"])
    br = Nn.new("ShaderNodeTexBrick")
    br.offset = 0.0; br.squash = 1.0
    br.inputs["Scale"].default_value = 1.0
    br.inputs["Brick Width"].default_value = 0.2; br.inputs["Row Height"].default_value = 0.2
    br.inputs["Mortar Size"].default_value = 0.0045; br.inputs["Mortar Smooth"].default_value = 0.35
    br.inputs["Bias"].default_value = 0.0
    br.inputs["Color1"].default_value = (0.52, 0.54, 0.47, 1)
    br.inputs["Color2"].default_value = (0.40, 0.43, 0.37, 1)
    br.inputs["Mortar"].default_value = (0.10, 0.10, 0.09, 1)
    L.new(comb.outputs[0], br.inputs["Vector"])

    def band(lo, hi):
        a = Nn.new("ShaderNodeMath"); a.operation = "GREATER_THAN"; a.inputs[1].default_value = lo
        b = Nn.new("ShaderNodeMath"); b.operation = "LESS_THAN"; b.inputs[1].default_value = hi
        L.new(sep.outputs["Z"], a.inputs[0]); L.new(sep.outputs["Z"], b.inputs[0])
        mm = Nn.new("ShaderNodeMath"); mm.operation = "MULTIPLY"
        L.new(a.outputs[0], mm.inputs[0]); L.new(b.outputs[0], mm.inputs[1])
        return mm.outputs[0]

    def mix_rgb(fac, a, b_color):
        mx = Nn.new("ShaderNodeMix"); mx.data_type = "RGBA"
        L.new(fac, mx.inputs["Factor"]); L.new(a, mx.inputs["A"]); mx.inputs["B"].default_value = (*b_color, 1)
        return mx.outputs["Result"]

    # dark base course (to 0.4 m) and a dark green trim course (2.6-2.8 m), grout kept dark in both
    mortar = br.outputs["Fac"]
    col = mix_rgb(band(-1.0, 0.4), br.outputs["Color"], (0.035, 0.042, 0.038))
    col = mix_rgb(band(2.6, 2.8), col, (0.022, 0.050, 0.036))
    mx = Nn.new("ShaderNodeMix"); mx.data_type = "RGBA"
    L.new(mortar, mx.inputs["Factor"]); L.new(col, mx.inputs["A"]); mx.inputs["B"].default_value = (0.07, 0.07, 0.065, 1)
    col = mx.outputs["Result"]
    # grime: patchy, heavier toward the floor
    nz = Nn.new("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value = 0.9; nz.inputs["Detail"].default_value = 8
    nz.inputs["Roughness"].default_value = 0.6
    L.new(tc.outputs["Object"], nz.inputs["Vector"])
    ramp = Nn.new("ShaderNodeMapRange"); ramp.inputs["From Min"].default_value = 0.35; ramp.inputs["From Max"].default_value = 0.75
    ramp.inputs["To Min"].default_value = 0.6; ramp.inputs["To Max"].default_value = 1.0
    L.new(nz.outputs["Fac"], ramp.inputs["Value"])
    low = Nn.new("ShaderNodeMapRange"); low.inputs["From Min"].default_value = 0.0; low.inputs["From Max"].default_value = 1.4
    low.inputs["To Min"].default_value = 0.62; low.inputs["To Max"].default_value = 1.0
    L.new(sep.outputs["Z"], low.inputs["Value"])
    g = Nn.new("ShaderNodeMath"); g.operation = "MULTIPLY"
    L.new(ramp.outputs[0], g.inputs[0]); L.new(low.outputs[0], g.inputs[1])
    dirt = Nn.new("ShaderNodeMix"); dirt.data_type = "RGBA"; dirt.blend_type = "MULTIPLY"
    dirt.inputs["Factor"].default_value = 1.0
    gc = Nn.new("ShaderNodeCombineColor")
    for k in ("Red", "Green", "Blue"): L.new(g.outputs[0], gc.inputs[k])
    L.new(col, dirt.inputs["A"]); L.new(gc.outputs[0], dirt.inputs["B"])
    L.new(dirt.outputs["Result"], p.inputs["Base Color"])
    # glaze: glossy tiles with a little per-tile variation, matte grout
    bw = Nn.new("ShaderNodeRGBToBW"); L.new(br.outputs["Color"], bw.inputs[0])
    rr = Nn.new("ShaderNodeMapRange"); rr.inputs["From Min"].default_value = 0.2; rr.inputs["From Max"].default_value = 0.7
    rr.inputs["To Min"].default_value = 0.10; rr.inputs["To Max"].default_value = 0.26
    L.new(bw.outputs[0], rr.inputs["Value"])
    rm = Nn.new("ShaderNodeMix"); rm.data_type = "FLOAT"
    L.new(mortar, rm.inputs["Factor"]); L.new(rr.outputs[0], rm.inputs["A"]); rm.inputs["B"].default_value = 0.9
    L.new(rm.outputs["Result"], p.inputs["Roughness"])
    p.inputs["Specular IOR Level"].default_value = 0.55
    # relief: recessed grout plus a slight waviness in the glaze (breaks up the reflections of the tubes)
    inv = Nn.new("ShaderNodeMath"); inv.operation = "SUBTRACT"; inv.inputs[0].default_value = 1.0
    L.new(mortar, inv.inputs[1])
    bump = Nn.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.5; bump.inputs["Distance"].default_value = 0.002
    L.new(inv.outputs[0], bump.inputs["Height"])
    wav = Nn.new("ShaderNodeTexNoise"); wav.inputs["Scale"].default_value = 7.0; wav.inputs["Detail"].default_value = 2
    L.new(tc.outputs["Object"], wav.inputs["Vector"])
    b2 = Nn.new("ShaderNodeBump"); b2.inputs["Strength"].default_value = 0.08; b2.inputs["Distance"].default_value = 0.004
    L.new(wav.outputs["Fac"], b2.inputs["Height"]); L.new(b2.outputs["Normal"], bump.inputs["Normal"])
    L.new(bump.outputs["Normal"], p.inputs["Normal"])
    return m


def corrugated_steel(name, period=0.05, rough=0.3, color=(0.48, 0.49, 0.47)):
    """Fluted stainless side panel: flutes run along the car (UV v is height)."""
    m = principled(name, color, rough, metal=1.0)
    nt = m.node_tree; Nn = nt.nodes; L = nt.links; p = Nn["Principled BSDF"]
    uv = Nn.new("ShaderNodeUVMap"); uv.uv_map = "UVMap"
    sep = Nn.new("ShaderNodeSeparateXYZ"); L.new(uv.outputs["UV"], sep.inputs[0])
    mul = Nn.new("ShaderNodeMath"); mul.operation = "MULTIPLY"; mul.inputs[1].default_value = 2 * math.pi / period
    L.new(sep.outputs["Y"], mul.inputs[0])
    sn = Nn.new("ShaderNodeMath"); sn.operation = "SINE"; L.new(mul.outputs[0], sn.inputs[0])
    b = Nn.new("ShaderNodeBump"); b.inputs["Strength"].default_value = 0.6; b.inputs["Distance"].default_value = 0.004
    L.new(sn.outputs[0], b.inputs["Height"]); L.new(b.outputs["Normal"], p.inputs["Normal"])
    return m


def brushed_steel(name, color=(0.42, 0.43, 0.42), rough=0.34):
    m = principled(name, color, rough, metal=1.0)
    nt = m.node_tree; Nn = nt.nodes; L = nt.links; p = Nn["Principled BSDF"]
    tc = Nn.new("ShaderNodeTexCoord")
    mp = Nn.new("ShaderNodeMapping"); mp.inputs["Scale"].default_value = (1.5, 250.0, 1.0)
    L.new(tc.outputs["UV"], mp.inputs["Vector"])
    nz = Nn.new("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value = 3.0; nz.inputs["Detail"].default_value = 4
    L.new(mp.outputs[0], nz.inputs["Vector"])
    mr = Nn.new("ShaderNodeMapRange"); mr.inputs["To Min"].default_value = rough - 0.08; mr.inputs["To Max"].default_value = rough + 0.08
    L.new(nz.outputs["Fac"], mr.inputs["Value"]); L.new(mr.outputs[0], p.inputs["Roughness"])
    return m


# ====================================================================== the station
class Station:
    def __init__(self):
        addon_utils.enable("cycles", default_set=True)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        interp("LINEAR")
        self.s = bpy.context.scene
        w = bpy.data.worlds.new("dark"); self.s.world = w
        w.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.0
        self.c = coll("station")
        self.rng = random.Random(41)
        self._materials()
        self._architecture()
        self._fixtures()
        self._billboard()
        cam_data = bpy.data.cameras.new("cam"); cam_data.sensor_width = 36; cam_data.lens = LENS
        cam_data.clip_start = 0.05; cam_data.clip_end = 400
        self.cam = link(bpy.data.objects.new("cam", cam_data), self.s.collection)
        self.s.camera = self.cam

    def _materials(self):
        self.tile = tile_material("tile")
        self.floor = pbr("platform_floor", "concrete_floor_worn_001", tint=(0.30, 0.32, 0.29), scale=0.45,
                         rough_mul=0.55, normal_strength=0.6)
        self.edge_face = pbr("platform_face", "concrete_panels", tint=(0.10, 0.10, 0.095), scale=0.5, normal_strength=0.8)
        self.yellow = principled("tactile_yellow", (0.62, 0.42, 0.03), 0.55, spec=0.4)
        nt = self.yellow.node_tree; Nn = nt.nodes; L = nt.links
        tc = Nn.new("ShaderNodeTexCoord")
        vo = Nn.new("ShaderNodeTexVoronoi"); vo.inputs["Scale"].default_value = 16.0
        vo.feature = "F1"; vo.distance = "EUCLIDEAN"; vo.inputs["Randomness"].default_value = 0.0
        L.new(tc.outputs["Object"], vo.inputs["Vector"])
        cr = Nn.new("ShaderNodeMapRange"); cr.inputs["From Min"].default_value = 0.35; cr.inputs["From Max"].default_value = 0.2
        L.new(vo.outputs["Distance"], cr.inputs["Value"])
        b = Nn.new("ShaderNodeBump"); b.inputs["Strength"].default_value = 0.6; b.inputs["Distance"].default_value = 0.004
        L.new(cr.outputs[0], b.inputs["Height"]); L.new(b.outputs["Normal"], Nn["Principled BSDF"].inputs["Normal"])
        self.ceiling = principled("ceiling", (0.045, 0.05, 0.046), 0.75)
        self.paint = principled("column_paint", (0.018, 0.026, 0.022), 0.42, spec=0.45)
        self.ballast = pbr("ballast", "gravel_stones", tint=(0.18, 0.17, 0.16), scale=0.8)
        self.rail = principled("rail", (0.35, 0.33, 0.31), 0.35, metal=1.0)
        self.housing = principled("fixture_housing", (0.05, 0.055, 0.05), 0.5, metal=0.6)
        self.tube = emission("tube", GREEN_WHITE, 9.0)
        self.bezel = principled("bezel", (0.012, 0.012, 0.013), 0.32, metal=0.8)

    def _architecture(self):
        c, mb = self.c, MB()
        # platforms (top, edge face, under-edge shadow) and the track bed
        mb.flat(0.0, X0, X1, EDGE_FAR + 0.6, WALL, 0)
        mb.flat(0.0, X0, X1, NEAR_WALL, EDGE_NEAR - 0.6, 0)
        mb.flat(0.002, X0, X1, EDGE_FAR, EDGE_FAR + 0.6, 1)
        mb.flat(0.002, X0, X1, EDGE_NEAR - 0.6, EDGE_NEAR, 1)
        mb.side(EDGE_FAR, X0, X1, PIT_Z, 0.0, 2, normal=-1)
        mb.side(EDGE_NEAR, X0, X1, PIT_Z, 0.0, 2, normal=1)
        mb.flat(PIT_Z, X0 - 300, X1 + 300, EDGE_NEAR, EDGE_FAR, 3)
        floors = mb.build("platforms", [self.floor, self.yellow, self.edge_face, self.ballast], c)
        # rails and sleepers (only ever seen through the gaps between cars)
        for dy in (-0.7175, 0.7175):
            box("rail", X0 - 300, X1 + 300, TRACK_Y + dy - 0.035, TRACK_Y + dy + 0.035, RAIL_Z - 0.16, RAIL_Z, self.rail, c)
        # walls, ceiling, the tunnel mouths at both ends
        mb = MB()
        mb.side(WALL, X0, X1, 0.0, CEIL, 0, normal=-1)
        mb.side(NEAR_WALL, X0, X1, 0.0, CEIL, 0, normal=1)
        mb.flat(CEIL, X0, X1, NEAR_WALL, WALL, 1, normal=-1)
        for x, n in ((X0, 1), (X1, -1)):
            mb.end(x, NEAR_WALL, EDGE_NEAR, 0.0, CEIL, 0, normal=n)
            mb.end(x, EDGE_FAR, WALL, 0.0, CEIL, 0, normal=n)
            mb.end(x, EDGE_NEAR, EDGE_FAR, 2.9, CEIL, 2, normal=n)
        # the tunnels: dark concrete tubes the train comes out of and goes into
        for xa, xb in ((X0 - 300, X0), (X1, X1 + 300)):
            mb.side(EDGE_NEAR - 0.1, xa, xb, PIT_Z, 2.9, 2, normal=1)
            mb.side(EDGE_FAR + 0.1, xa, xb, PIT_Z, 2.9, 2, normal=-1)
            mb.flat(2.9, xa, xb, EDGE_NEAR - 0.1, EDGE_FAR + 0.1, 2, normal=-1)
        mb.build("walls", [self.tile, self.ceiling, self.edge_face], c)
        # columns (I-section, painted) and the girders they carry
        pitch = 7.8
        for y in (COL_NEAR, COL_FAR):
            for k in range(-9, 10):
                x = 3.9 + k * pitch if k >= 0 else -3.9 + (k + 1) * pitch
                if x < X0 + 2 or x > X1 - 2: continue
                box("col_web", x - 0.03, x + 0.03, y - 0.14, y + 0.14, 0.0, CEIL, self.paint, c)
                for s in (-1, 1):
                    box("col_flange", x - 0.16, x + 0.16, y + s * 0.15 - 0.016, y + s * 0.15 + 0.016, 0.0, CEIL, self.paint, c, bevel=0.004)
                box("col_foot", x - 0.2, x + 0.2, y - 0.2, y + 0.2, 0.0, 0.12, self.paint, c, bevel=0.01)
            box("girder", X0, X1, y - 0.16, y + 0.16, CEIL - 0.42, CEIL, self.paint, c)

    def _fixtures(self):
        """Rows of fluorescent fixtures under the ceiling. Lamps (real light) near the frame, glowing
        tubes alone further out, where they only show in reflections."""
        c = coll("fixtures", self.c)
        L, pitch, z = 1.24, 1.82, CEIL - 0.06
        self.lamps = []
        mb = MB()
        for y in (-1.5, 0.9, 7.75, 8.95):
            for k in range(-36, 37):
                x = 0.45 + k * pitch
                if not (X0 + 1 < x < X1 - 1): continue
                mb.box(x - L / 2 - 0.02, x + L / 2 + 0.02, y - 0.09, y + 0.09, z - 0.07, z + 0.06, 0)
                mb.flat(z - 0.072, x - L / 2, x + L / 2, y - 0.065, y + 0.065, 1, -1)
                if abs(x) < 26 and y > 5:              # the camera's side stays in shadow: the train
                                                       # side then shows only the tubes' reflections
                    ld = bpy.data.lights.new("fluoro", "AREA"); ld.shape = "RECTANGLE"
                    ld.size, ld.size_y = L, 0.13
                    ld.energy = 24.0; ld.color = GREEN_WHITE
                    ld.cycles.max_bounces = 4
                    lo = link(bpy.data.objects.new("fluoro", ld), c)
                    lo.location = (x, y, z - 0.08)
                    self.lamps.append(lo)
        mb.build("fixtures", [self.housing, self.tube], c)

    def _billboard(self):
        c = coll("billboard", self.c)
        bw, bh, d = BB_W + 0.12, BB_H + 0.12, 0.085
        box("bb_bezel", -bw / 2, bw / 2, WALL - d, WALL, BB_Z - bh / 2, BB_Z + bh / 2, self.bezel, c, bevel=0.012)
        self.screen = screen_material("bb_screen", os.path.join(ASSETS, "billboard_clack.png"), 0.0)
        quad("bb_screen", (0, BB_Y - 0.012, BB_Z), (1, 0, 0), (0, 0, 1), BB_W, BB_H, self.screen, c)
        g = next(n for n in self.screen.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        g.inputs["Roughness"].default_value = 0.14; g.inputs["Specular IOR Level"].default_value = 0.16
        e = next(n for n in self.screen.node_tree.nodes if n.type == "EMISSION")
        interp("CONSTANT")
        f_on = int(round(1 + T_LOGO * FPS))
        for fr, v in ((1, 0.0), (f_on, 3.6)):
            e.inputs["Strength"].default_value = v
            e.inputs["Strength"].keyframe_insert("default_value", frame=fr)
        set_interp(self.screen.node_tree, "CONSTANT")
        interp("LINEAR")


# ====================================================================== the train
class Train:
    """CARS stainless cars, nose at train-local x = 0, cars trailing toward -x. One empty moves it all."""
    DOORS = (0.13, 0.38, 0.62, 0.87)           # door centres, as fractions of the car length
    DOOR_HW, WIN_Z0, WIN_Z1 = 0.65, 0.88, 1.78
    Z_LO, Z_EAVE, Z_ROOF = -0.6, 2.45, 2.62

    def __init__(self, parent_c):
        self.c = coll("train", parent_c)
        self.rig = link(bpy.data.objects.new("train", None), self.c)
        self.rng = random.Random(77)
        self.mats = [corrugated_steel("flutes"), brushed_steel("steel"), thin_glass("train_glass", (0.66, 0.72, 0.68), 1.4),
                     principled("gasket", (0.012, 0.012, 0.012), 0.6), brushed_steel("door_steel", (0.38, 0.39, 0.38), 0.36),
                     principled("lining", (0.46, 0.44, 0.38), 0.5), principled("car_floor", (0.10, 0.10, 0.10), 0.7),
                     principled("ceiling_panel", (0.75, 0.75, 0.72), 0.5), emission("car_light", (1.0, 0.96, 0.88), 16.0),
                     principled("seat", (0.20, 0.14, 0.085), 0.4, spec=0.5), principled("under", (0.02, 0.02, 0.02), 0.7)]
        self.bellows = principled("bellows", (0.035, 0.035, 0.033), 0.55)
        self.hair = [principled(f"hair{k}", c, 0.55) for k, c in enumerate([(0.015, 0.012, 0.010), (0.06, 0.035, 0.02), (0.20, 0.17, 0.13)])]
        self.ads = [principled(f"ad{k}", c, 0.3, spec=0.5) for k, c in enumerate(
            [(0.55, 0.10, 0.06), (0.08, 0.20, 0.42), (0.75, 0.62, 0.20), (0.12, 0.35, 0.22), (0.62, 0.60, 0.55), (0.05, 0.05, 0.06)])]
        self.cloth = [principled(f"cloth{k}", c, 0.8, sheen=0.3) for k, c in enumerate(
            [(0.03, 0.03, 0.035), (0.08, 0.06, 0.05), (0.02, 0.04, 0.07), (0.12, 0.11, 0.10), (0.20, 0.05, 0.04), (0.05, 0.07, 0.05)])]
        self.skin = [principled(f"skin{k}", c, 0.5, sss=0.1) for k, c in enumerate([(0.55, 0.38, 0.28), (0.30, 0.19, 0.12), (0.62, 0.46, 0.36)])]
        for i in range(CARS):
            x1 = -i * (CAR_L + GAP)
            self._car(i, x1 - CAR_L, x1)
            if i < CARS - 1:
                box("bellows", x1 - CAR_L - GAP - 0.01, x1 - CAR_L + 0.01, TRACK_Y - 0.45, TRACK_Y + 0.45, 0.0, 2.15,
                    self.bellows, self.c).parent = self.rig
        self._ends()

    # one side of a car: window band, doors, flutes below, letterboard above
    def _side(self, mb, y, x0, x1, normal, lining_y=None):
        L = x1 - x0
        doors = [x0 + f * L for f in self.DOORS]
        wins = []
        cuts = [x0 + 0.35] + sum(([d - self.DOOR_HW, d + self.DOOR_HW] for d in doors), []) + [x1 - 0.35]
        for a, b in zip(cuts[0::2], cuts[1::2]):
            n = max(1, round((b - a - 0.25) / 1.45))
            w = (b - a - 0.25 * (n + 1)) / n
            for k in range(n):
                wa = a + 0.25 + k * (w + 0.25)
                wins.append((wa, wa + w))
        dwins = sum(([(d - 0.56, d - 0.1), (d + 0.1, d + 0.56)] for d in doors), [])
        xs = sorted(set([x0, x1] + [v for w in wins + dwins for v in w] + [d + s * self.DOOR_HW for d in doors for s in (-1, 1)]))
        zs = [self.Z_LO, 0.0, self.WIN_Z0, 1.0, self.WIN_Z1, 1.85, 1.95, self.Z_EAVE]
        inset = 0.025 * (1 if normal < 0 else -1)          # glass sits in from the skin
        for xa, xb in zip(xs, xs[1:]):
            xm = (xa + xb) / 2
            for za, zb in zip(zs, zs[1:]):
                zm = (za + zb) / 2
                in_door = any(abs(xm - d) < self.DOOR_HW for d in doors)
                if in_door and 0.0 < zm < 1.95:
                    glass = any(a < xm < b for a, b in dwins) and 1.0 < zm < 1.85
                    mat = 2 if glass else 4
                elif any(a < xm < b for a, b in wins) and self.WIN_Z0 < zm < self.WIN_Z1:
                    mat = 2
                else:
                    mat = 0 if zm < self.WIN_Z0 else 1
                mb.side(y + (inset if mat == 2 else 0.0), xa, xb, za, zb, mat, normal)
                if lining_y is not None and mat != 2 and 0.0 < zm < 2.3:
                    mb.side(lining_y, xa, xb, za, min(zb, 2.3), 5, -normal)
        # rubber gaskets round the windows, door seams
        g, out = 0.022, 0.002 * normal
        for a, b in wins:
            mb.side(y + out, a - g, b + g, self.WIN_Z0 - g, self.WIN_Z0, 3, normal)
            mb.side(y + out, a - g, b + g, self.WIN_Z1, self.WIN_Z1 + g, 3, normal)
            mb.side(y + out, a - g, a, self.WIN_Z0, self.WIN_Z1, 3, normal)
            mb.side(y + out, b, b + g, self.WIN_Z0, self.WIN_Z1, 3, normal)
        for d in doors:
            for xc in (d - self.DOOR_HW, d, d + self.DOOR_HW):
                mb.side(y + out, xc - 0.008, xc + 0.008, 0.0, 1.95, 3, normal)
            mb.side(y + out, d - self.DOOR_HW, d + self.DOOR_HW, 1.95, 1.968, 3, normal)
        return doors

    def _car(self, i, x0, x1):
        mb = MB()
        yn, yf = TRACK_Y - HALF_W, TRACK_Y + HALF_W
        doors = self._side(mb, yn, x0, x1, -1)
        self._side(mb, yf, x0, x1, 1, lining_y=yf - 0.07)
        # roof, floor, ceiling with two light strips, underframe
        mb.flat(self.Z_EAVE, x0, x1, yn, yf, 1, 1)
        mb.flat(self.Z_ROOF, x0 + 0.2, x1 - 0.2, yn + 0.25, yf - 0.25, 1, 1)
        mb.flat(0.0, x0, x1, yn, yf, 6, 1)
        mb.flat(2.3, x0, x1, yn, yf, 7, -1)
        for dy in (-0.55, 0.55):
            mb.flat(2.295, x0 + 0.4, x1 - 0.4, TRACK_Y + dy - 0.09, TRACK_Y + dy + 0.09, 8, -1)
        mb.flat(self.Z_LO, x0, x1, yn, yf, 10, -1)
        # car ends (with the end-door window)
        for x, n in ((x0, -1), (x1, 1)):
            mb.end(x, yn, yf, self.Z_LO, self.Z_EAVE, 1, n)
        ob = mb.build(f"car{i}", self.mats, self.c, self.rig)
        # interior: benches between the doors, poles, people
        seat, pole_m = self.mats[9], self.mats[1]
        edges = [x0 + 0.4] + sum(([d - self.DOOR_HW - 0.1, d + self.DOOR_HW + 0.1] for d in doors), []) + [x1 - 0.4]
        for a, b in zip(edges[0::2], edges[1::2]):
            for s in (-1, 1):
                yw = TRACK_Y + s * (HALF_W - 0.08)
                ys = TRACK_Y + s * (HALF_W - 0.52)
                box("bench", a, b, min(yw, ys), max(yw, ys), 0.42, 0.47, seat, self.c).parent = self.rig
                box("bench_back", a, b, yw - 0.06 if s > 0 else yw, yw if s > 0 else yw + 0.06, 0.47, 0.95, seat, self.c).parent = self.rig
        for d in doors:
            cylinder("pole", 0.019, 0.0, 2.3, pole_m, self.c, at=(d, TRACK_Y)).parent = self.rig
        for s in (-1, 1):
            box("grab_rail", x0 + 0.5, x1 - 0.5, TRACK_Y + s * 0.6 - 0.015, TRACK_Y + s * 0.6 + 0.015, 1.93, 1.96, pole_m, self.c).parent = self.rig
        self._people(x0, x1, doors)
        # light: one long panel per car
        ld = bpy.data.lights.new("car_light", "AREA"); ld.shape = "RECTANGLE"
        ld.size, ld.size_y = CAR_L - 1.2, 1.4; ld.energy = 800.0; ld.color = (1.0, 0.95, 0.86)
        lo = link(bpy.data.objects.new("car_light", ld), self.c)
        lo.location = ((x0 + x1) / 2, TRACK_Y, 2.26); lo.parent = self.rig

    def _people(self, x0, x1, doors):
        r, cloth, skin = self.rng, self.cloth, self.skin
        spots = []
        for d in doors:                                  # standing near the doors
            for _ in range(r.randint(0, 2)):
                spots.append((d + r.uniform(-0.8, 0.8), TRACK_Y + r.uniform(-0.9, 0.9), False))
        for _ in range(r.randint(3, 6)):                 # seated on the benches
            x = r.uniform(x0 + 1, x1 - 1)
            if any(abs(x - d) < self.DOOR_HW + 0.3 for d in doors): continue
            spots.append((x, TRACK_Y + r.choice((-1, 1)) * (HALF_W - 0.38), True))
        for x, y, sit in spots:
            self._person(x, y, sit, r.choice(cloth), r.choice(cloth), r.choice(skin), r.choice(self.hair), r.uniform(0.92, 1.06))
        # ad cards above the far windows (colour in the blurred streak)
        xa = x0 + 0.5
        while xa < x1 - 1.0:
            w = r.uniform(0.7, 1.1)
            if not any(abs(xa + w / 2 - d) < self.DOOR_HW + 0.3 for d in doors):
                m = self.ads[r.randrange(len(self.ads))]
                q = quad("ad", (xa + w / 2, TRACK_Y + HALF_W - 0.075, 2.03), (1, 0, 0), (0, 0, 1), w - 0.04, 0.3, m, self.c)
                q.parent = self.rig
            xa += w

    def _person(self, x, y, sit, top, bottom, skin, hair, k):
        """A rider, roughly: legs, a tapered torso with shoulders, neck, head, hair. Only ever seen blurred."""
        parts = []
        if sit:
            leg_y = TRACK_Y + (y - TRACK_Y) * 0.55
            parts.append(box("legs", x - 0.17, x + 0.17, min(y, leg_y), max(y, leg_y), 0.0, 0.56, bottom, self.c))
            z0, z1 = 0.47, 1.04
        else:
            parts.append(cylinder("legs", 0.15, 0.0, 0.86 * k, bottom, self.c, 12, (x, y), r2=0.17))
            z0, z1 = 0.86 * k, 1.45 * k
        parts.append(cylinder("torso", 0.17, z0, z1, top, self.c, 14, (x, y), r2=0.21))
        sh = sphere("shoulders", 0.21, (x, y, z1), top, self.c, (1.0, 0.75, 0.38)); parts.append(sh)
        parts.append(cylinder("neck", 0.055, z1, z1 + 0.12, skin, self.c, 10, (x, y)))
        parts.append(sphere("head", 0.105, (x, y, z1 + 0.22), skin, self.c, (0.9, 1.0, 1.12)))
        parts.append(sphere("hair", 0.108, (x - 0.01, y, z1 + 0.25), hair, self.c, (0.95, 1.04, 1.0)))
        for o in parts: o.parent = self.rig

    def _ends(self):
        """Cab front with headlights at the nose (x = 0), tail lamps at the back."""
        yn, yf = TRACK_Y - HALF_W, TRACK_Y + HALF_W
        glass = principled("cab_glass", (0.004, 0.005, 0.005), 0.04, spec=0.6)
        head = emission("headlight", (1.0, 0.95, 0.85), 80.0)
        tail = emission("taillight", (1.0, 0.05, 0.02), 40.0)
        for x, n, lamp_m, col, energy, rot in ((0.0, 1, head, (1.0, 0.93, 0.80), 14000.0, -math.pi / 2),
                                               (-TRAIN_L, -1, tail, (1.0, 0.06, 0.02), 140.0, math.pi / 2)):
            mb = MB()
            mb.end(x + n * 0.003, TRACK_Y - 1.0, TRACK_Y - 0.15, 1.0, 1.95, 0, n)     # cab windows
            mb.end(x + n * 0.003, TRACK_Y + 0.15, TRACK_Y + 0.85, 0.95, 1.95, 0, n)
            for s in (-1, 1):
                yc = TRACK_Y + s * 1.12
                mb.end(x + n * 0.004, yc - 0.1, yc + 0.1, 2.1, 2.3, 1, n)
                mb.end(x + n * 0.004, yc - 0.08, yc + 0.08, 0.3, 0.46, 1, n)
            mb.build("cab", [glass, lamp_m], self.c, self.rig)
            for s in (-1, 1):
                ld = bpy.data.lights.new("lamp", "SPOT"); ld.energy = energy; ld.color = col
                ld.spot_size = math.radians(70); ld.spot_blend = 0.7; ld.shadow_soft_size = 0.08
                lo = link(bpy.data.objects.new("lamp", ld), self.c)
                lo.location = (x + n * 0.15, TRACK_Y + s * 1.12, 2.2); lo.rotation_euler = (0, rot, 0); lo.parent = self.rig

    def animate(self):
        interp("LINEAR")
        for fr in (PRE_A - 30, N + 30):
            self.rig.location = (nose_x(fr), 0, 0)
            self.rig.keyframe_insert("location", frame=fr)
        set_interp(self.rig, "LINEAR")


# ====================================================================== the shot
def push_y(f):
    """Camera y: locked off, then a push that ends with the screen filling the frame."""
    y_end = BB_Y - 0.012 - (BB_W / 2) / TAN
    if f <= F_PUSH0: return 0.0
    s = (f - F_PUSH0) / (F_PUSH1 - F_PUSH0)
    v1 = PUSH_END_V
    if s > 1.0:                                   # carry on past the end at the end speed (motion blur)
        return y_end + y_end * v1 * (s - 1.0)
    return y_end * ((-2 * s ** 3 + 3 * s ** 2) + v1 * (s ** 3 - s ** 2))


def ident_frames():
    """The ident's frames, cropped to 1920x804, as assets/ident/0001.png .. 0067.png (frame i is file i + 1)."""
    if len([f for f in os.listdir(IDENT_DIR) if f.endswith(".png")] if os.path.isdir(IDENT_DIR) else []) < 67:
        import subprocess
        os.makedirs(IDENT_DIR, exist_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", IDENT, "-vf", "crop=1920:804:0:138", "-pix_fmt", "rgb24",
                        "-start_number", "1", os.path.join(IDENT_DIR, "%04d.png")], check=True)
    return [os.path.join(IDENT_DIR, f"{i + 1:04d}.png") for i in range(67)]


def show_ident(st, fr, files):
    """Put the ident frame for station frame fr on the billboard (black before and after it)."""
    i = min(max(fr - IDENT_AT, 0), len(files) - 1)
    t = st.screen.node_tree.nodes[st.screen["tex"]]
    t.image = bpy.data.images.load(files[i], check_existing=True)


def build(pre=False):
    st = Station()
    if pre:                                       # the screen shows the ident, not the logo (frames < 17 only)
        st.screen.node_tree.animation_data_clear()
        e = next(n for n in st.screen.node_tree.nodes if n.type == "EMISSION")
        e.inputs["Strength"].default_value = IDENT_STRENGTH
    tr = Train(st.c)
    tr.animate()
    cam = st.cam
    interp("LINEAR")
    for fr in [1] + list(range(F_PUSH0, F_PUSH1 + 2)):
        cam.location = (0.0, push_y(fr), CAM_Z)
        cam.rotation_euler = (math.pi / 2, 0, 0)          # level, looking +y
        cam.keyframe_insert("location", frame=fr); cam.keyframe_insert("rotation_euler", frame=fr)
    set_interp(cam, "LINEAR")
    s = st.s
    s.frame_start, s.frame_end = 1, N
    return st, tr


def render_settings(s, spp, res, preview):
    r = s.render; cy = s.cycles
    r.engine = "CYCLES"; cy.device = "CPU"
    cy.samples = spp; cy.use_adaptive_sampling = True; cy.adaptive_threshold = 0.04 if preview else 0.025
    cy.use_denoising = True; cy.denoiser = "OPENIMAGEDENOISE"; cy.denoising_prefilter = "ACCURATE"
    cy.max_bounces = 6; cy.diffuse_bounces = 2; cy.glossy_bounces = 3; cy.transmission_bounces = 6
    cy.transparent_max_bounces = 12; cy.volume_bounces = 0
    cy.caustics_reflective = False; cy.caustics_refractive = False; cy.blur_glossy = 1.0
    cy.use_light_tree = True
    r.use_persistent_data = True
    r.resolution_x, r.resolution_y = res; r.resolution_percentage = 100
    r.fps = FPS
    r.use_motion_blur = not preview or os.environ.get("MBLUR") == "1"
    r.motion_blur_shutter = 0.5
    r.image_settings.file_format = "PNG"; r.image_settings.color_depth = "16"
    r.image_settings.color_mode = "RGB"          # as the transfer videos come back: a sequence must not change format
    s.view_settings.view_transform = "AgX"; s.view_settings.look = "AgX - Base Contrast"
    r.film_transparent = False


if __name__ == "__main__":
    args = dict(a.split("=", 1) for a in sys.argv[1:] if "=" in a)
    preview = args.get("preview") == "1"
    pre = args.get("pre") == "1"
    st, tr = build(pre)
    res = tuple(int(v) for v in args.get("res", "960x402" if preview else "1920x804").split("x"))
    render_settings(st.s, int(args.get("spp", 8 if preview else SPP)), res, preview)
    if args.get("save"): bpy.ops.wm.save_as_mainfile(filepath=args["save"])
    if pre:                                      # s00i: one still per frame, the ident's frame swapped in each time
        files = ident_frames()
        d = args.get("out", OUT_PRE)
        os.makedirs(d, exist_ok=True)
        if preview: ks = [int(x) for x in args.get("frames", "12").split(",")]
        else:
            a, b = (int(x) for x in args.get("range", f"1-{PRE_B - PRE_A + 1}").split("-")); ks = range(a, b + 1)
        for k in ks:
            path = os.path.join(d, f"{k:04d}.png")
            if os.path.exists(path) and os.path.getsize(path) > 0: continue
            fr = PRE_A + k - 1
            st.s.frame_set(fr)
            show_ident(st, fr, files)
            st.s.render.filepath = path
            bpy.ops.render.render(write_still=True)
    elif preview:
        d = args.get("out", "/tmp/claude-0/s/457203548333/scratchpad/pv")
        os.makedirs(d, exist_ok=True)
        for fr in [int(x) for x in args.get("frames", "1").split(",")]:
            st.s.frame_set(fr)
            st.s.render.filepath = os.path.join(d, f"s00_{fr:04d}.png")
            bpy.ops.render.render(write_still=True)
    else:
        os.makedirs(OUT, exist_ok=True)
        st.s.render.filepath = os.path.join(OUT, "####")
        st.s.render.use_overwrite = False; st.s.render.use_placeholder = True
        a, b = (int(x) for x in args.get("range", f"1-{N}").split("-"))
        st.s.frame_start, st.s.frame_end = a, b
        bpy.ops.render.render(animation=True)
