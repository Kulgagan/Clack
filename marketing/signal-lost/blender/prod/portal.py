"""s09, the last shot: the express bursts out of a tunnel, seen square-on from across a field at night, in rain.

A locked-off long-lens view across the line. On the left a wooded hill, the track coming out of it through a
skewed concrete portal with one green-white floodlight; on the right the line runs along an embankment with
catenary masts, and beyond it a valley and a town's lights under low cloud. For 0.9 s the mouth is dark while
the headlights' glow builds inside the bore; then the express (the station's train, three cars, 50 m/s) tears
out and across the frame and is gone by 2.62 s. After it the scene is rain, the floodlight and the town: that is
what shows through the letters of "Offline." (motion/src/Overlays.tsx), centred over this shot.

Run:  blender-python portal.py [preview=1] [frames=1,24,40,70] [spp=24] [res=1920x804] [range=1-98]
World: x along the track (the train runs +x, left to right), y away from the camera, z up; the train's floor
is z = 0 (rail head -1.1), as in station.py. Every random choice is seeded.
"""
import sys, os, math, random
import bpy, bmesh
import numpy as np
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from prod.common import coll, link, box, principled, emission, pbr, ROOT
from prod import station
from prod.station import MB, interp, set_interp, render_settings
from prod.exterior import merged_spheres, sphere_template

FPS = 24
N = 98                       # 4.08 s: edit 43.50 -> 47.58 s
SPP = 32

# ---------------------------------------------------------------- the view
CAM = Vector((0.0, -62.0, 0.55))
LENS = 50.0
TAN = 18.0 / LENS            # half the horizontal field of view (36 mm sensor)
FOCUS = 62.0

# ---------------------------------------------------------------- the line
RAIL_Z, BALLAST_Z, FIELD_Z = -1.1, -1.32, -4.3
XP = -12.5                   # the portal (where the headwall meets the track centre line)
SKEW = math.radians(38)      # the headwall is turned this much toward the camera (a skewed portal)
BORE_W, SPRING_Z = 5.8, 2.3  # arch: springing line, radius = BORE_W / 2
CROWN_Z = SPRING_Z + BORE_W / 2
HEAD_TOP = 7.8
FACE_N = (math.cos(SKEW), -math.sin(SKEW))     # the headwall's outward normal in plan (+x, toward us)


def face_d(X, Y):
    """Signed distance in plan from the headwall's face (+ in front of it, - inside the hill)."""
    return (X - XP) * FACE_N[0] + Y * FACE_N[1]

# ---------------------------------------------------------------- the train
V = 50.0                     # m/s (180 km/h)
CARS = 3
T_OUT = 0.9                  # the nose leaves the portal (s09 time; edit 44.40 s, the downbeat of bar 22)
GREEN_WHITE = (0.80, 1.0, 0.84)

OUT = os.path.join(ROOT, "renders", "s09")


def nose_x(f):
    return XP + V * ((f - 1) / FPS - T_OUT)


def smooth(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def mesh(name, verts, faces, mat, c, smooth_shade=True):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    if smooth_shade:
        for p in me.polygons: p.use_smooth = True
    if mat is not None: me.materials.append(mat)
    return link(bpy.data.objects.new(name, me), c)


def grid_mesh(name, xs, ys, zfun, mat, c):
    X, Y = np.meshgrid(xs, ys, indexing="xy")
    Z = zfun(X, Y)
    nx, ny = len(xs), len(ys)
    verts = np.stack([X, Y, Z], -1).reshape(-1, 3).tolist()
    faces = [(j * nx + i, j * nx + i + 1, (j + 1) * nx + i + 1, (j + 1) * nx + i) for j in range(ny - 1) for i in range(nx - 1)]
    return mesh(name, verts, faces, mat, c)


# ====================================================================== materials
def wet(m, rough=0.12, amount=0.75, scale=0.35):
    """Patchy wetness: lower the roughness and darken the albedo where a noise says water lies."""
    nt = m.node_tree; Nn = nt.nodes; L = nt.links; p = Nn["Principled BSDF"]
    tc = Nn.new("ShaderNodeTexCoord")
    nz = Nn.new("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value = scale; nz.inputs["Detail"].default_value = 6
    L.new(tc.outputs["Object"], nz.inputs["Vector"])
    mr = Nn.new("ShaderNodeMapRange"); mr.inputs["From Min"].default_value = 0.42; mr.inputs["From Max"].default_value = 0.62
    L.new(nz.outputs["Fac"], mr.inputs["Value"])
    k = Nn.new("ShaderNodeMath"); k.operation = "MULTIPLY"; k.inputs[1].default_value = amount
    L.new(mr.outputs[0], k.inputs[0])
    old = p.inputs["Roughness"].links[0].from_socket if p.inputs["Roughness"].links else None
    mix = Nn.new("ShaderNodeMix"); mix.data_type = "FLOAT"
    L.new(k.outputs[0], mix.inputs["Factor"])
    if old: L.new(old, mix.inputs["A"])
    else: mix.inputs["A"].default_value = p.inputs["Roughness"].default_value
    mix.inputs["B"].default_value = rough
    L.new(mix.outputs["Result"], p.inputs["Roughness"])
    return m


def sky_material():
    """Low cloud lit from below by a town: dark overhead, a sodium-green glow toward the horizon on the right."""
    m = bpy.data.materials.new("sky"); m.cycles.emission_sampling = "NONE"
    nt = m.node_tree; Nn = nt.nodes; L = nt.links; Nn.clear()
    out = Nn.new("ShaderNodeOutputMaterial"); em = Nn.new("ShaderNodeEmission")
    tc = Nn.new("ShaderNodeTexCoord")
    sep = Nn.new("ShaderNodeSeparateXYZ"); L.new(tc.outputs["Object"], sep.inputs[0])   # unit-ish dome coords
    # elevation: z / radius
    el = Nn.new("ShaderNodeMath"); el.operation = "DIVIDE"; el.inputs[1].default_value = 4000.0
    L.new(sep.outputs["Z"], el.inputs[0])
    grad = Nn.new("ShaderNodeValToRGB"); L.new(el.outputs[0], grad.inputs[0])
    cr = grad.color_ramp; cr.interpolation = "EASE"
    cr.elements[0].position = 0.0; cr.elements[0].color = (0.060, 0.058, 0.046, 1)
    cr.elements[1].position = 0.30; cr.elements[1].color = (0.010, 0.011, 0.012, 1)
    cr.elements.new(0.06).color = (0.034, 0.033, 0.028, 1)
    # the town's glow: brighter toward +x (screen right) near the horizon
    az = Nn.new("ShaderNodeMath"); az.operation = "DIVIDE"; az.inputs[1].default_value = 4000.0
    L.new(sep.outputs["X"], az.inputs[0])
    tw = Nn.new("ShaderNodeMapRange"); tw.inputs["From Min"].default_value = -0.4; tw.inputs["From Max"].default_value = 0.7
    tw.inputs["To Min"].default_value = 0.55; tw.inputs["To Max"].default_value = 1.6
    L.new(az.outputs[0], tw.inputs["Value"])
    low = Nn.new("ShaderNodeMapRange"); low.inputs["From Min"].default_value = 0.0; low.inputs["From Max"].default_value = 0.12
    low.inputs["To Min"].default_value = 1.0; low.inputs["To Max"].default_value = 0.0
    L.new(el.outputs[0], low.inputs["Value"])
    glow = Nn.new("ShaderNodeMath"); glow.operation = "MULTIPLY"; L.new(tw.outputs[0], glow.inputs[0]); L.new(low.outputs[0], glow.inputs[1])
    one = Nn.new("ShaderNodeMath"); one.operation = "ADD"; one.inputs[1].default_value = 1.0; L.new(glow.outputs[0], one.inputs[0])
    # cloud: stretched noise, darker gaps
    mp = Nn.new("ShaderNodeMapping"); mp.inputs["Scale"].default_value = (0.0011, 0.0011, 0.0045)
    L.new(tc.outputs["Object"], mp.inputs["Vector"])
    nz = Nn.new("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value = 2.2; nz.inputs["Detail"].default_value = 8
    nz.inputs["Roughness"].default_value = 0.62; L.new(mp.outputs[0], nz.inputs["Vector"])
    cl = Nn.new("ShaderNodeMapRange"); cl.inputs["From Min"].default_value = 0.38; cl.inputs["From Max"].default_value = 0.68
    cl.inputs["To Min"].default_value = 0.45; cl.inputs["To Max"].default_value = 1.25
    L.new(nz.outputs["Fac"], cl.inputs["Value"])
    k = Nn.new("ShaderNodeMath"); k.operation = "MULTIPLY"; L.new(cl.outputs[0], k.inputs[0]); L.new(one.outputs[0], k.inputs[1])
    col = Nn.new("ShaderNodeMix"); col.data_type = "RGBA"; col.blend_type = "MULTIPLY"; col.inputs["Factor"].default_value = 1.0
    L.new(grad.outputs["Color"], col.inputs["A"])
    cc = Nn.new("ShaderNodeCombineColor")
    for s in ("Red", "Green", "Blue"): L.new(k.outputs[0], cc.inputs[s])
    L.new(cc.outputs[0], col.inputs["B"])
    L.new(col.outputs["Result"], em.inputs["Color"]); em.inputs["Strength"].default_value = 1.0
    L.new(em.outputs[0], out.inputs[0])
    return m


def foliage_material(name, color=(0.010, 0.013, 0.010)):
    m = principled(name, color, 0.85, sheen=0.2)
    nt = m.node_tree; Nn = nt.nodes; L = nt.links; p = Nn["Principled BSDF"]
    tc = Nn.new("ShaderNodeTexCoord")
    nz = Nn.new("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value = 2.5; nz.inputs["Detail"].default_value = 4
    L.new(tc.outputs["Object"], nz.inputs["Vector"])
    b = Nn.new("ShaderNodeBump"); b.inputs["Strength"].default_value = 0.8; b.inputs["Distance"].default_value = 0.3
    L.new(nz.outputs["Fac"], b.inputs["Height"]); L.new(b.outputs["Normal"], p.inputs["Normal"])
    return m


def rain_material():
    """Raindrops: invisible in the dark, bright where a lamp behind them shines through (translucent) or
    glints off them (glossy). Motion blur draws the streak."""
    m = bpy.data.materials.new("rain")
    nt = m.node_tree; Nn = nt.nodes; L = nt.links; Nn.clear()
    out = Nn.new("ShaderNodeOutputMaterial")
    tl = Nn.new("ShaderNodeBsdfTranslucent"); tl.inputs["Color"].default_value = (0.95, 0.97, 0.96, 1)
    gl = Nn.new("ShaderNodeBsdfGlossy"); gl.inputs["Roughness"].default_value = 0.15
    mx = Nn.new("ShaderNodeMixShader"); mx.inputs[0].default_value = 0.3
    L.new(tl.outputs[0], mx.inputs[1]); L.new(gl.outputs[0], mx.inputs[2])
    tr = Nn.new("ShaderNodeBsdfTransparent")
    mx2 = Nn.new("ShaderNodeMixShader"); mx2.inputs[0].default_value = 0.75
    L.new(tr.outputs[0], mx2.inputs[1]); L.new(mx.outputs[0], mx2.inputs[2])
    L.new(mx2.outputs[0], out.inputs[0])
    return m


# ====================================================================== the world
class World:
    def __init__(self):
        self.s = bpy.context.scene
        w = bpy.data.worlds.new("night"); self.s.world = w
        bg = w.node_tree.nodes["Background"]
        bg.inputs["Color"].default_value = (0.020, 0.022, 0.020, 1); bg.inputs["Strength"].default_value = 0.35
        self.c = coll("portal")
        self.rng = random.Random(909)
        self._materials()
        self._sky()
        self._ground()
        self._hill()
        self._portal()
        self._bore()
        self._track()
        self._catenary()
        self._far()
        self._trees()
        self._lamps()

    def _materials(self):
        self.conc = pbr("portal_concrete", "concrete_panels", tint=(0.42, 0.43, 0.40), scale=0.22, rough_mul=0.6,
                        rough_add=0.25, normal_strength=1.0)
        wet(self.conc, rough=0.18, amount=0.55, scale=0.08)
        self.soot = pbr("bore_concrete", "concrete_floor_worn_001", tint=(0.16, 0.16, 0.15), scale=0.25, normal_strength=0.8)
        self.ballast = pbr("ballast", "gravel_stones", tint=(0.20, 0.19, 0.18), scale=0.9, normal_strength=1.0)
        wet(self.ballast, rough=0.16, amount=0.6, scale=0.6)
        self.grass = foliage_material("grass", (0.0045, 0.006, 0.004))
        self.grass.node_tree.nodes["Principled BSDF"].inputs["Sheen Weight"].default_value = 0.0
        self.grass.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = 0.18
        wet(self.grass, rough=0.45, amount=0.25, scale=0.05)
        self.soil = pbr("soil", "concrete_floor_worn_001", tint=(0.05, 0.048, 0.04), scale=0.3, normal_strength=1.2)
        wet(self.soil, rough=0.08, amount=0.85, scale=0.07)
        self.sleeper = principled("sleeper", (0.10, 0.095, 0.09), 0.7)
        self.rail = principled("rail", (0.50, 0.50, 0.50), 0.16, metal=1.0)
        self.steel = principled("mast", (0.07, 0.075, 0.07), 0.5, metal=0.7)
        self.wire = principled("wire", (0.35, 0.28, 0.20), 0.3, metal=1.0)
        self.foliage = foliage_material("trees")
        self.water = principled("ditch_water", (0.01, 0.012, 0.011), 0.03, spec=0.6)
        nt = self.water.node_tree; Nn = nt.nodes; L = nt.links
        tc = Nn.new("ShaderNodeTexCoord"); nz = Nn.new("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value = 9.0
        nz.inputs["Detail"].default_value = 3
        L.new(tc.outputs["Object"], nz.inputs["Vector"])
        b = Nn.new("ShaderNodeBump"); b.inputs["Strength"].default_value = 0.12; b.inputs["Distance"].default_value = 0.02
        L.new(nz.outputs["Fac"], b.inputs["Height"]); L.new(b.outputs["Normal"], Nn["Principled BSDF"].inputs["Normal"])

    def _sky(self):
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=48, v_segments=24, radius=4000.0)
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z < -300], context="VERTS")
        for f in bm.faces: f.normal_flip()
        me = bpy.data.meshes.new("sky"); bm.to_mesh(me); bm.free()
        me.materials.append(sky_material())
        ob = link(bpy.data.objects.new("sky", me), self.c)
        ob.visible_diffuse = False; ob.visible_glossy = True; ob.visible_shadow = False; ob.visible_volume_scatter = False

    def _ground(self):
        """Track bed on a low embankment; a field toward the camera with a wet ditch at the foot of the bank."""
        c = self.c
        def field(X, Y):
            z = FIELD_Z + 0.25 * np.sin(X * 0.05) * np.cos(Y * 0.07)
            # embankment: flat top 3.4 m wide at the ballast, 1:1.6 slopes down to the field
            d = np.abs(Y)
            emb = BALLAST_Z - np.clip(d - 2.2, 0, None) / 1.6
            z = np.maximum(z, emb)
            # the ditch on the camera side, at the bank's foot
            z = z - 0.35 * np.exp(-((Y + 8.6) / 1.1) ** 2)
            # beyond the line the land falls away toward the valley
            z = z - np.clip(Y - 14, 0, None) * 0.12
            return np.maximum(z, -40.0)
        xs = np.concatenate([np.linspace(-120, -40, 30), np.linspace(-39, 60, 200), np.linspace(61, 200, 40)])
        ys = np.concatenate([np.linspace(-95, -30, 40), np.linspace(-29.5, 20, 160), np.linspace(21, 340, 60)])
        g = grid_mesh("ground", xs, ys, field, None, c)
        # materials by height: ballast on top, soil on the slopes, grass on the field
        g.data.materials.append(self.grass); g.data.materials.append(self.soil); g.data.materials.append(self.ballast)
        for p in g.data.polygons:
            z = p.center.z; y = abs(p.center.y)
            p.material_index = 2 if (y < 2.4 and z > BALLAST_Z - 0.2) else (1 if z > FIELD_Z + 0.35 or abs(p.center.y + 8.6) < 0.9 else 0)
        # standing water in the ditch
        box("ditch", -120, 200, -9.3, -7.9, FIELD_Z - 0.28, FIELD_Z - 0.26, self.water, c)

    def _hill(self):
        """The wooded hill the line tunnels through, highest to the left. Its grid is laid along the headwall
        (u along the face, v into the hill) so the ground stops exactly at the face where the wall stands."""
        ph = np.random.default_rng(5).uniform(0, 6.28, 8)
        ux = np.array([math.cos(-math.pi / 2 - SKEW), math.sin(-math.pi / 2 - SKEW)])     # along the face
        inward = -np.array(FACE_N)
        HALF = 9.3                                                       # half the wall's length along its face

        def height(X, Y, U, Vb):
            b = np.clip(Vb, 0, None)
            z = HEAD_TOP - 0.4 + 40.0 * (1 - np.exp(-b / 55.0))
            z = z + 0.06 * np.clip(Y, 0, 160)                            # it climbs away from the camera
            z = z - 0.30 * np.clip(-Y - 7.0, 0, None) ** 1.1             # and falls toward the field on our side
            nz = sum(a * np.sin(X * f1 + Y * f2 + p) for a, f1, f2, p in
                     zip((2.2, 1.4, 0.8, 0.5), (0.031, 0.067, 0.13, 0.27), (0.024, 0.051, 0.11, 0.21), ph))
            z = z + nz * np.clip(b / 10.0, 0, 1)
            # past the wall's ends the face line is no wall: the hill falls away naturally (and on the far
            # side it ends at a toe line near the portal, not along the skew out across the valley)
            beyond = np.clip(np.abs(U) - HALF, 0, None)
            wob = 2.5 * np.sin(Y * 0.09 + 1.0) + 1.5 * np.sin(Y * 0.23 + 2.0) + 0.8 * np.sin(Y * 0.61)
            toe = np.clip(X - XP - 1.0 + 0.30 * np.clip(Y - 4.0, 0, None) + wob * np.clip((Y - 4.0) / 10, 0, 1), 0, None)
            z = z - np.where(U < 0, 2.0 * toe, 0.0) - 0.15 * beyond
            front = np.clip(-Vb, 0, None)                                # in front of the face
            cliff = np.where(np.abs(U) < HALF, 40.0 * np.clip(front / 0.05, 0, 1), 1.1 * front)
            return np.maximum(z - cliff, FIELD_Z - 3)

        us = np.concatenate([np.linspace(-220, -12, 70), np.linspace(-11.5, 11.5, 47), np.linspace(12, 120, 40)])
        vs = np.array([-40, -24, -14, -8, -4, -2, -1, -0.5, -0.05, 0.0, 0.4, 1.2, 2.5, 4.5, 7, 10, 14, 19, 25, 32, 40,
                       50, 62, 76, 92, 110, 130, 155, 185, 220, 260, 300, 340])
        U, Vb = np.meshgrid(us, vs, indexing="xy")
        X = XP + U * ux[0] + Vb * inward[0]
        Y = U * ux[1] + Vb * inward[1]
        Z = height(X, Y, U, Vb)
        nu, nv = len(us), len(vs)
        verts = np.stack([X, Y, Z], -1).reshape(-1, 3).tolist()
        # no ground in front of the wall (the wall stands there, with the bore through it)
        faces = [(j * nu + i, (j + 1) * nu + i, (j + 1) * nu + i + 1, j * nu + i + 1) for j in range(nv - 1) for i in range(nu - 1)
                 if not (vs[j] < 0 and abs(us[i] + us[i + 1]) / 2 < HALF + 0.3)]
        mesh("hill", verts, faces, self.grass, self.c)

        def h_xy(x, y):                                                  # for placing trees
            x = np.asarray(x, float); y = np.asarray(y, float)
            rel = np.stack([x - XP, y], -1)
            return height(x, y, rel @ ux, rel @ inward)
        self.hill_h = h_xy

    def _portal(self):
        """A skewed concrete headwall with an arch ring and coping; the bore cut through it."""
        c = coll("portal_wall", self.c)
        bm = bmesh.new()
        # headwall slab in its own frame: u along the face, v through it (+v into the hill), z up
        Wd, T = 19.0, 1.4
        bmesh.ops.create_cube(bm, size=1.0)
        for v in bm.verts:
            v.co = Vector((v.co.x * Wd, v.co.y * T - T / 2, FIELD_Z - 1 + (v.co.z + 0.5) * (HEAD_TOP - FIELD_Z + 1)))
        me = bpy.data.meshes.new("headwall"); bm.to_mesh(me); bm.free()
        wall = link(bpy.data.objects.new("headwall", me), c)
        me.materials.append(self.conc)
        # the face plane passes through (XP, 0); its normal points +x turned toward the camera
        wall.rotation_euler = (0, 0, -math.pi / 2 - SKEW)
        wall.location = (XP, 0, 0)
        # the bore: an arch prism along x, cut through the wall by a boolean
        prof = [(-BORE_W / 2, BALLAST_Z - 0.4), (BORE_W / 2, BALLAST_Z - 0.4)]
        for i in range(25):
            a = math.pi * i / 24
            prof.append((BORE_W / 2 * math.cos(a), SPRING_Z + BORE_W / 2 * math.sin(a)))
        prof.append((-BORE_W / 2, BALLAST_Z - 0.4))
        prof = prof[:-1]
        bm = bmesh.new()
        vs = [bm.verts.new((XP - 30, y, z)) for y, z in prof]
        f = bm.faces.new(vs)
        ext = bmesh.ops.extrude_face_region(bm, geom=[f])
        bmesh.ops.translate(bm, verts=[e for e in ext["geom"] if isinstance(e, bmesh.types.BMVert)], vec=(60, 0, 0))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        me = bpy.data.meshes.new("bore_cut"); bm.to_mesh(me); bm.free()
        cut = link(bpy.data.objects.new("bore_cut", me), c)
        cut.hide_render = True; cut.hide_viewport = True
        mod = wall.modifiers.new("bore", "BOOLEAN"); mod.object = cut; mod.operation = "DIFFERENCE"; mod.solver = "EXACT"
        # the arch ring (a band proud of the face) and the coping along the top
        ring = []
        for i in range(33):
            a = math.pi * i / 32
            ring.append((a, (BORE_W / 2 + 0.0) * math.cos(a), SPRING_Z + (BORE_W / 2) * math.sin(a)))
        ux = Vector((math.cos(-math.pi / 2 - SKEW), math.sin(-math.pi / 2 - SKEW), 0))      # along the face
        nrm = Vector((ux.y, -ux.x, 0))                                                     # out of the face
        if nrm.x < 0: nrm = -nrm
        def face_point(y, z, out):
            # the point on the face plane above the track line at lateral offset y (track y), height z
            # the face line in plan: P = (XP,0) + s*ux; pick s so that P.y = y
            s = y / ux.y
            return Vector((XP + s * ux.x, y, z)) + nrm * out
        verts, faces = [], []
        for k, (a, y, z) in enumerate(ring):
            for (dr, out) in ((0.0, 0.0), (0.0, 0.22), (0.55, 0.22), (0.55, 0.0)):
                yy = (BORE_W / 2 + dr) * math.cos(a); zz = SPRING_Z + (BORE_W / 2 + dr) * math.sin(a)
                verts.append(tuple(face_point(yy, zz, out)))
        for k in range(len(ring) - 1):
            for q in range(3):
                a0, a1 = k * 4 + q, k * 4 + q + 1
                faces.append((a0, a1, a1 + 4, a0 + 4))
        mesh("arch_ring", verts, faces, self.conc, c, smooth_shade=False)
        # piers below the springing (the ring continues straight down)
        for s in (-1, 1):
            y0 = s * BORE_W / 2; y1 = s * (BORE_W / 2 + 0.55)
            pts = [face_point(min(y0, y1), BALLAST_Z, 0), face_point(max(y0, y1), BALLAST_Z, 0)]
            p0, p1 = pts
            bm = bmesh.new()
            vv = [bm.verts.new(p0), bm.verts.new(p1), bm.verts.new(p1 + Vector((0, 0, SPRING_Z - BALLAST_Z))),
                  bm.verts.new(p0 + Vector((0, 0, SPRING_Z - BALLAST_Z)))]
            ff = bm.faces.new(vv)
            ext = bmesh.ops.extrude_face_region(bm, geom=[ff])
            bmesh.ops.translate(bm, verts=[e for e in ext["geom"] if isinstance(e, bmesh.types.BMVert)], vec=nrm * 0.22)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            me = bpy.data.meshes.new("pier"); bm.to_mesh(me); bm.free()
            ob = link(bpy.data.objects.new("pier", me), c); me.materials.append(self.conc)
        # coping: a slab along the top of the wall, proud of it
        cp = box("coping", -Wd / 2 - 0.2, Wd / 2 + 0.2, -T - 0.25, 0.25, HEAD_TOP, HEAD_TOP + 0.45, self.conc, c)
        cp.rotation_euler = wall.rotation_euler; cp.location = wall.location
        # dark streaks of water down the face below the coping are in the texture's grime; add a drip edge shadow
        self.face_point, self.face_nrm, self.face_u = face_point, nrm, ux

    def _bore(self):
        """Inside the tunnel: walls and vault the headlights light up before the train comes out."""
        c = coll("bore", self.c)
        x0, x1 = XP - 260, XP + 4
        mb = MB()
        r = BORE_W / 2
        prof = [(-r, BALLAST_Z)] + [(r * math.cos(math.pi - math.pi * i / 20), SPRING_Z + r * math.sin(math.pi - math.pi * i / 20)) for i in range(21)] + [(r, BALLAST_Z)]
        prof = [(-r, BALLAST_Z), (-r, SPRING_Z)] + [(r * math.cos(math.pi - math.pi * i / 48), SPRING_Z + r * math.sin(math.pi - math.pi * i / 48)) for i in range(1, 48)] + [(r, SPRING_Z), (r, BALLAST_Z)]
        xf = lambda y: XP + y * FACE_N[1] / -FACE_N[0] - 0.05          # the face line in plan, x at lateral y
        for (ya, za), (yb, zb) in zip(prof, prof[1:]):
            mb.quad([(x0, ya, za), (xf(ya), ya, za), (xf(yb), yb, zb), (x0, yb, zb)], 0,
                    [(x0, za + ya), (xf(ya), za + ya), (xf(yb), zb + yb), (x0, zb + yb)])
        bo = mb.build("bore", [self.soot], c)
        for pg in bo.data.polygons: pg.use_smooth = True
        # lamps along the bore, dim
        tube = emission("bore_tube", GREEN_WHITE, 6.0)
        x = XP - 18
        while x > x0 + 10:
            box("bore_lamp", x - 0.5, x + 0.5, r - 0.12, r - 0.04, 1.6, 1.68, tube, c)
            x -= 22.0

    def _track(self):
        c = self.c
        x0, x1 = XP - 260, 260
        mb = MB()
        x = x0
        while x < x1:
            mb.box(x - 0.13, x + 0.13, -1.3, 1.3, BALLAST_Z - 0.05, RAIL_Z - 0.17, 0)
            x += 0.62
        mb.build("sleepers", [self.sleeper], c)
        for dy in (-0.7175, 0.7175):
            box("rail", x0, x1, dy - 0.036, dy + 0.036, RAIL_Z - 0.17, RAIL_Z, self.rail, c)

    def _catenary(self):
        """Masts on the far side every 55 m, cantilevers, the messenger and contact wires (in the bore too)."""
        c = coll("catenary", self.c)
        self.contact_z = RAIL_Z + 5.25
        x = XP + 16.0
        masts = []
        while x < 260:
            masts.append(x); x += 55.0
        for x in masts:
            zb = BALLAST_Z - 0.3
            box("mast_web", x - 0.05, x + 0.05, 3.3, 3.62, zb, RAIL_Z + 7.6, self.steel, c)
            for s in (-1, 1):
                box("mast_flange", x - 0.16, x + 0.16, 3.46 + s * 0.15 - 0.02, 3.46 + s * 0.15 + 0.02, zb, RAIL_Z + 7.6, self.steel, c)
            box("cantilever", x - 0.04, x + 0.04, -0.4, 3.4, RAIL_Z + 6.85, RAIL_Z + 6.93, self.steel, c)
            box("register", x - 0.03, x + 0.03, -0.3, 3.4, self.contact_z + 0.25, self.contact_z + 0.29, self.steel, c)
            box("dropper_post", x - 0.03, x + 0.03, -0.32, -0.26, self.contact_z, RAIL_Z + 6.93, self.steel, c)
        for z, rr, xa in ((self.contact_z, 0.008, XP - 260), (RAIL_Z + 6.75, 0.007, XP + 3)):
            box("wire", xa, 260, -0.2 - rr, -0.2 + rr, z - rr, z + rr, self.wire, c)
        # far-side lineside cabinets and a fence along the foot of the bank (catches the light)
        x = XP + 5
        while x < 260:
            box("fence_post", x - 0.04, x + 0.04, -11.2, -11.12, FIELD_Z - 0.2, FIELD_Z + 1.2, self.sleeper, c)
            x += 3.0
        for zf in (FIELD_Z + 0.55, FIELD_Z + 1.05):
            box("fence_wire", XP + 5, 260, -11.17, -11.15, zf, zf + 0.012, self.wire, c)

    def _far(self):
        """The valley beyond, hidden by the embankment; its far side rises to a ridge, a town spread up the slopes."""
        c = coll("far", self.c)
        r = random.Random(17)
        ph = np.random.default_rng(8).uniform(0, 6.28, 6)
        def land(X, Y):
            z = -40.0 + np.clip(Y - 600, 0, None) * 0.045
            z = z + sum(a * np.sin(X * f + p) * np.cos(Y * f * 0.7 + 1.3 * p) for a, f, p in
                        zip((20.0, 9.0, 4.0), (0.0016, 0.0041, 0.011), ph))
            z = z + np.clip(Y - 1800, 0, None) / 2000 * (14 * np.sin(X * 0.0093 + 0.4) + 7 * np.sin(X * 0.021 + 1.9)
                                                         + 3 * np.sin(X * 0.055))
            return z + np.clip(Y - 2400, 0, None) * (0.06 + 0.03 * np.sin(X * 0.0011 + 0.7))
        self.land = land
        xs = np.linspace(-3500, 4500, 600)
        ys = np.concatenate([np.linspace(300, 1000, 40), np.linspace(1015, 3800, 90)])
        grid_mesh("far_land", xs, ys, land, principled("far_land", (0.006, 0.0065, 0.006), 0.95), c)
        # town lights: clusters (a town centre, villages) and scattered farms, on the ground and in windows
        pal = [(emission("town_sodium", (1.0, 0.55, 0.20), 70.0), 5), (emission("town_white", (0.85, 0.92, 1.0), 50.0), 3),
               (emission("town_warm", (1.0, 0.78, 0.50), 55.0), 3), (emission("town_red", (1.0, 0.12, 0.05), 60.0), 0.4),
               (emission("town_green", (0.30, 1.0, 0.55), 50.0), 0.3)]
        mats, wts = [m for m, _ in pal], [w for _, w in pal]
        groups = {m: [] for m in mats}
        tv, tf = sphere_template(8, 5)
        clusters = [(420, 1500, 170, 110, 230), (-80, 1080, 90, 60, 60), (950, 2150, 200, 140, 110),
                    (60, 1950, 130, 90, 50), (1300, 1300, 110, 80, 60)]
        pts = []
        for cx, cy, sx, sy, n in clusters:
            pts += [(r.gauss(cx, sx), r.gauss(cy, sy)) for _ in range(n)]
        pts += [(r.uniform(-1200, 2400), r.uniform(700, 2600)) for _ in range(90)]
        for x, y in pts:
            if y < 520: continue
            zg = float(land(np.array(x), np.array(y)))
            m = r.choices(mats, wts)[0]
            z = zg + (r.uniform(0.5, 6.0) if r.random() < 0.8 else r.uniform(6, 40))
            s = r.uniform(0.18, 0.5) * (y / 1400) ** 0.8 * (1.6 if r.random() < 0.06 else 1.0)
            groups[m].append(((x, y, z), (s, s, s)))
        # a road climbing across the far slope: a string of sodium lamps
        for k in range(110):
            x = -500 + k * 22.0
            y = 1150 + 260 * math.sin(k * 0.05)
            groups[mats[0]].append(((x, y, float(land(np.array(x), np.array(y))) + 7), (0.5, 0.5, 0.5)))
        for m, items in groups.items():
            if items:
                ob = merged_spheres("town_" + m.name, items, m, c, tv, tf)
                ob.visible_diffuse = False; ob.visible_shadow = False
        # haze over the town: the glow of a wet town in rain, strongest just above the lights, on the right
        haze = bpy.data.materials.new("town_haze"); haze.cycles.emission_sampling = "NONE"
        nt = haze.node_tree; Nn = nt.nodes; L = nt.links; Nn.clear()
        out = Nn.new("ShaderNodeOutputMaterial"); em = Nn.new("ShaderNodeEmission"); tr = Nn.new("ShaderNodeBsdfTransparent")
        add = Nn.new("ShaderNodeAddShader")
        tc = Nn.new("ShaderNodeTexCoord"); sep = Nn.new("ShaderNodeSeparateXYZ"); L.new(tc.outputs["UV"], sep.inputs[0])
        g = Nn.new("ShaderNodeValToRGB"); L.new(sep.outputs["Y"], g.inputs[0])
        cr = g.color_ramp; cr.interpolation = "EASE"
        cr.elements[0].position = 0.0; cr.elements[0].color = (0, 0, 0, 1)
        cr.elements[1].position = 1.0; cr.elements[1].color = (0, 0, 0, 1)
        cr.elements.new(0.22).color = (1, 1, 1, 1)
        cr.elements[1].position = 0.6
        gx = Nn.new("ShaderNodeValToRGB"); L.new(sep.outputs["X"], gx.inputs[0])
        cx = gx.color_ramp; cx.interpolation = "EASE"
        cx.elements[0].position = 0.0; cx.elements[0].color = (0.1, 0.1, 0.1, 1)
        cx.elements[1].position = 1.0; cx.elements[1].color = (0.25, 0.25, 0.25, 1)
        cx.elements.new(0.55).color = (1, 1, 1, 1)
        mul = Nn.new("ShaderNodeMix"); mul.data_type = "RGBA"; mul.blend_type = "MULTIPLY"; mul.inputs["Factor"].default_value = 1
        L.new(g.outputs["Color"], mul.inputs["A"]); L.new(gx.outputs["Color"], mul.inputs["B"])
        tint = Nn.new("ShaderNodeMix"); tint.data_type = "RGBA"; tint.blend_type = "MULTIPLY"; tint.inputs["Factor"].default_value = 1
        L.new(mul.outputs["Result"], tint.inputs["A"]); tint.inputs["B"].default_value = (1.0, 0.66, 0.36, 1)
        L.new(tint.outputs["Result"], em.inputs["Color"]); em.inputs["Strength"].default_value = 0.025
        L.new(tr.outputs[0], add.inputs[0]); L.new(em.outputs[0], add.inputs[1])
        L.new(add.outputs[0], out.inputs[0])
        me = bpy.data.meshes.new("haze")
        X0, X1, Y = -1400, 2600, 1250
        Z0, Z1 = -60.0, 130.0
        me.from_pydata([(X0, Y, Z0), (X1, Y, Z0), (X1, Y, Z1), (X0, Y, Z1)], [], [(0, 1, 2, 3)])
        me.uv_layers.new(name="UVMap")
        for li, uv in zip(me.loops, ((0, 0), (1, 0), (1, 1), (0, 1))): me.uv_layers[0].data[li.index].uv = uv
        me.materials.append(haze)
        hz = link(bpy.data.objects.new("haze", me), c)
        hz.visible_diffuse = False; hz.visible_shadow = False; hz.visible_glossy = False

    def _trees(self):
        """Conifers and rounder trees on the hill, dark against the cloud."""
        c = coll("trees", self.c)
        r = random.Random(23)
        bm = bmesh.new()
        def cone(x, y, z, h, rad):
            for k in range(3):                                 # three stacked tiers
                zz = z + h * (0.25 + 0.25 * k); rr = rad * (1 - 0.28 * k)
                ret = bmesh.ops.create_cone(bm, cap_ends=True, segments=7, radius1=rr, radius2=0.0, depth=h * 0.55)
                bmesh.ops.translate(bm, verts=ret["verts"], vec=(x, y, zz))
            ret = bmesh.ops.create_cone(bm, cap_ends=False, segments=5, radius1=rad * 0.08, radius2=rad * 0.06, depth=h * 0.3)
            bmesh.ops.translate(bm, verts=ret["verts"], vec=(x, y, z + h * 0.1))
        def blob(x, y, z, h, rad):
            for k in range(4):
                ret = bmesh.ops.create_icosphere(bm, subdivisions=1, radius=rad * r.uniform(0.55, 0.85))
                bmesh.ops.translate(bm, verts=ret["verts"], vec=(x + r.uniform(-rad, rad) * 0.5, y + r.uniform(-rad, rad) * 0.5,
                                                                   z + h * r.uniform(0.45, 0.85)))
        n = 0
        edge = 0
        while edge < 900:                                     # the flank toward the valley, thick with trees
            y = 3.0 + 60.0 * r.random() ** 1.8
            x = XP + 1.0 - 0.30 * (y - 4.0) - (2.5 * math.sin(y * 0.09 + 1.0) + 1.5 * math.sin(y * 0.23 + 2.0)) * min(1, (y - 4) / 10) - r.uniform(-2.0, 14.0)
            zg = float(self.hill_h(np.array(x), np.array(y)))
            if zg < FIELD_Z - 1 or face_d(x, y) > -2.0: continue
            h = r.uniform(5, 12); rad = h * r.uniform(0.2, 0.28)
            (cone if r.random() < 0.75 else blob)(x, y, zg - 0.4, h, rad)
            edge += 1
        while n < 900:
            x = r.uniform(-230, XP + 2); y = r.uniform(-30, 300)
            # keep the frame's left edge readable: fewer trees right above the portal
            zg = float(self.hill_h(np.array(x), np.array(y)))
            if zg < FIELD_Z: continue
            if face_d(x, y) > -5: continue
            h = r.uniform(5, 11); rad = h * r.uniform(0.22, 0.3)
            (cone if r.random() < 0.7 else blob)(x, y, zg - 0.5, h, rad)
            n += 1
        # a few on the far side of the line, right, and a line of bushes along the far fence
        me = bpy.data.meshes.new("trees"); bm.to_mesh(me); bm.free()
        for p in me.polygons: p.use_smooth = False
        me.materials.append(self.foliage)
        link(bpy.data.objects.new("trees", me), c)

    def _lamps(self):
        """The floodlight on the headwall (green-white, like the station's tubes) and one far-side yard lamp."""
        c = coll("lamps", self.c)
        fp, nrm = self.face_point, self.face_nrm
        p = fp(BORE_W / 2 + 2.6, CROWN_Z + 1.2, 0.0)
        body = principled("flood_body", (0.04, 0.04, 0.04), 0.4, metal=0.6)
        box("flood_body", -0.3, 0.3, -0.15, 0.15, -0.18, 0.18, body, c).location = p + nrm * 0.25
        lens = emission("flood_lens", GREEN_WHITE, 120.0)
        lo = box("flood_lens", -0.26, 0.26, -0.02, 0.02, -0.14, 0.14, lens, c)
        lo.location = p + nrm * 0.42; lo.rotation_euler = (math.radians(-20), 0, math.atan2(nrm.y, nrm.x) - math.pi / 2)
        ld = bpy.data.lights.new("flood", "SPOT"); ld.energy = 9000.0; ld.color = GREEN_WHITE
        ld.spot_size = math.radians(84); ld.spot_blend = 0.5; ld.shadow_soft_size = 0.25
        l = link(bpy.data.objects.new("flood", ld), c)
        l.location = p + nrm * 0.5
        d = Vector((4.0, -5.0, (BALLAST_Z - l.location.z) * 1.25))  # down and out across the track
        l.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        self.flood = l
        # a soft fill over the field from the town's sky (keeps the near ground from going to pure black)
        sd = bpy.data.lights.new("skyfill", "SUN"); sd.energy = 0.004; sd.color = (0.85, 0.95, 0.85); sd.angle = math.radians(40)
        sl = link(bpy.data.objects.new("skyfill", sd), c); sl.rotation_euler = (math.radians(70), 0, math.radians(200))
        # a lamp off frame right and in front of the line, lighting the rain between us and the train
        rd = bpy.data.lights.new("rainlight", "SPOT"); rd.energy = 26000.0; rd.color = (1.0, 0.86, 0.66)
        rd.spot_size = math.radians(70); rd.spot_blend = 0.8; rd.shadow_soft_size = 0.5
        rl = link(bpy.data.objects.new("rainlight", rd), c)
        rl.location = (30.0, -12.0, 10.0)
        rl.rotation_euler = (Vector((-32.0, -26.0, -11.0))).to_track_quat("-Z", "Y").to_euler()
        rl.visible_camera = False
        self.rainlight = rl
        # a block signal on the far side, just out of the portal: green, red once the train has gone by
        sx, sy = XP + 9.0, 2.7
        post = principled("signal_post", (0.03, 0.03, 0.03), 0.5, metal=0.5)
        box("signal_post", sx - 0.06, sx + 0.06, sy - 0.06, sy + 0.06, BALLAST_Z - 0.4, 3.3, post, c)
        box("signal_head", sx - 0.18, sx + 0.18, sy - 0.16, sy + 0.16, 2.7, 3.55, post, c)
        self.signal = []
        for k, (col, z) in enumerate((((0.25, 1.0, 0.45), 3.32), ((1.0, 0.06, 0.03), 2.95))):
            m = emission(f"signal_{k}", col, 60.0)
            g = merged_spheres(f"signal_lamp{k}", [((sx - 0.2, sy - 0.17, z), (0.075, 0.075, 0.075))], m, c)
            ld = bpy.data.lights.new(f"signal_{k}", "POINT"); ld.color = col; ld.shadow_soft_size = 0.05
            lo = link(bpy.data.objects.new(f"signal_{k}", ld), c); lo.location = (sx - 0.35, sy - 0.25, z)
            self.signal.append((m, ld))


# ====================================================================== the train, for outdoors
def outdoor_train(c):
    station.CARS = CARS
    station.TRAIN_L = CARS * station.CAR_L + (CARS - 1) * station.GAP
    tr = station.Train(c)
    TY = station.TRACK_Y
    under = principled("bogie", (0.025, 0.025, 0.025), 0.6, metal=0.4)
    wheel = principled("wheel", (0.18, 0.17, 0.16), 0.3, metal=1.0)
    roofbox = principled("roof_gear", (0.30, 0.31, 0.30), 0.45, metal=0.6)
    L = station.CAR_L
    for i in range(CARS):
        x1 = -i * (L + station.GAP); x0 = x1 - L
        for xc in (x0 + 2.6, x1 - 2.6):                         # two bogies per car, two wheelsets each
            box("bogie", xc - 1.5, xc + 1.5, TY - 1.15, TY + 1.15, RAIL_Z + 0.25, -0.62, under, tr.c).parent = tr.rig
            for dx in (-1.25, 1.25):
                bm = bmesh.new()
                ret = bmesh.ops.create_cone(bm, cap_ends=True, segments=20, radius1=0.46, radius2=0.46, depth=0.14)
                bmesh.ops.rotate(bm, verts=ret["verts"], cent=(0, 0, 0), matrix=__import__("mathutils").Matrix.Rotation(math.pi / 2, 3, "X"))
                me = bpy.data.meshes.new("wheel"); bm.to_mesh(me); bm.free(); me.materials.append(wheel)
                for s in (-1, 1):
                    ob = link(bpy.data.objects.new("wheel", me), tr.c)
                    ob.location = (xc + dx, TY + s * 0.75, RAIL_Z + 0.46); ob.parent = tr.rig
        # roof equipment boxes
        for xa, xb in ((x0 + 2.0, x0 + 4.6), (x1 - 4.4, x1 - 2.2)):
            box("roof_gear", xa, xb, TY - 0.6, TY + 0.6, station.Train.Z_ROOF, station.Train.Z_ROOF + 0.32, roofbox, tr.c).parent = tr.rig
    # the pantograph on the middle car: a single-arm frame up to the contact wire
    xm = -1 * (L + station.GAP) - L / 2
    zr = station.Train.Z_ROOF
    zc = RAIL_Z + 5.25 - 0.03
    arm = principled("panto", (0.16, 0.16, 0.16), 0.4, metal=0.8)
    def strut(a, b, r=0.035):
        a, b = Vector(a), Vector(b)
        bm = bmesh.new()
        ret = bmesh.ops.create_cone(bm, cap_ends=True, segments=8, radius1=r, radius2=r, depth=(b - a).length)
        me = bpy.data.meshes.new("strut"); bm.to_mesh(me); bm.free(); me.materials.append(arm)
        ob = link(bpy.data.objects.new("strut", me), tr.c)
        ob.location = (a + b) / 2
        ob.rotation_euler = (b - a).to_track_quat("Z", "Y").to_euler()
        ob.parent = tr.rig
    knee = (xm + 1.1, TY, zr + 0.85)
    for s in (-0.35, 0.35):
        strut((xm - 0.9, TY + s, zr + 0.15), (knee[0], TY + s * 0.6, knee[2]))
    strut(knee, (xm - 0.3, TY, zc - 0.08))
    box("pan_head", xm - 0.45, xm - 0.15, TY - 0.85, TY + 0.85, zc - 0.08, zc, arm, tr.c).parent = tr.rig
    box("panto_base", xm - 1.2, xm + 0.6, TY - 0.5, TY + 0.5, zr, zr + 0.16, roofbox, tr.c).parent = tr.rig
    tr.panto_x = xm - 0.3
    return tr


def arc_flashes(tr, c, frames):
    """Blue-white arcing at the pantograph on a few frames (wet wire): a tiny hot emitter and a point lamp."""
    hot = emission("arc", (0.70, 0.82, 1.0), 400.0)
    TY = station.TRACK_Y
    zc = RAIL_Z + 5.25
    from prod.common import box as _box
    spark = _box("arc", tr.panto_x - 0.08, tr.panto_x + 0.08, TY - 0.08, TY + 0.08, zc - 0.10, zc + 0.04, hot, tr.c)
    spark.parent = tr.rig
    ld = bpy.data.lights.new("arc", "POINT"); ld.color = (0.70, 0.82, 1.0); ld.shadow_soft_size = 0.05
    lo = link(bpy.data.objects.new("arc", ld), tr.c); lo.location = (tr.panto_x, TY, zc - 0.05); lo.parent = tr.rig
    interp("CONSTANT")
    on = {f: e for f, e in frames}
    for f in range(1, N + 2):
        e = on.get(f, 0.0)
        ld.energy = e; ld.keyframe_insert("energy", frame=f)
        spark.hide_render = e <= 0; spark.keyframe_insert("hide_render", frame=f)
    set_interp(ld, "CONSTANT"); set_interp(spark, "CONSTANT")
    interp("LINEAR")


def rain(c, seed, n, x0, x1, y0, y1, z0, z1, fall=9.0, drift=1.6, size=0.012, name="rain"):
    """A block of drops falling at `fall` m/s with a sideways drift; tall enough to keep falling the whole shot.
    One object, keyed linearly: motion blur draws each drop as a streak."""
    r = np.random.default_rng(seed)
    T = (N + 2) / FPS
    zz1 = z1 + fall * T
    pts = np.stack([r.uniform(x0 - drift * T, x1, n), r.uniform(y0, y1, n), r.uniform(z0, zz1, n)], -1)
    w = size * 0.3
    ln = size * 6.0
    verts, faces = [], []
    for i, (x, y, z) in enumerate(pts):
        dx = ln * drift / fall
        verts += [(x - w, y, z), (x + w, y, z), (x + w + dx, y, z + ln), (x - w + dx, y, z + ln)]
        faces.append((4 * i, 4 * i + 1, 4 * i + 2, 4 * i + 3))
    ob = mesh(name, verts, faces, rain_material(), c, smooth_shade=False)
    ob.visible_shadow = False; ob.visible_diffuse = False
    interp("LINEAR")
    for f in (1, N + 2):
        t = (f - 1) / FPS
        ob.location = (drift * t, 0, -fall * t)
        ob.keyframe_insert("location", frame=f)
    set_interp(ob, "LINEAR")
    return ob


def grass_fringe(c, seed=12, n=7000):
    """Tall wet grass along the near edge of the field (the bottom of the frame), caught by the lamp off frame."""
    r = random.Random(seed)
    verts, faces = [], []
    for i in range(n):
        y = r.uniform(-33.0, -24.0)
        D = y - CAM.y
        half = D * TAN * 1.06
        x = r.uniform(-half, half)
        zg = FIELD_Z + 0.25 * math.sin(x * 0.05) * math.cos(y * 0.07)
        h = r.uniform(0.35, 1.1) * (1.25 if r.random() < 0.15 else 1.0)
        lean = r.uniform(-0.25, 0.25) * h
        w0 = r.uniform(0.008, 0.016)
        k = len(verts)
        verts += [(x - w0, y, zg), (x + w0, y, zg), (x + lean * 0.6 + w0 * 0.4, y + r.uniform(-0.05, 0.05), zg + h * 0.6),
                  (x + lean, y, zg + h), (x + lean * 0.6 - w0 * 0.4, y, zg + h * 0.6)]
        faces += [(k, k + 1, k + 2, k + 4), (k + 4, k + 2, k + 3)]
    m = principled("grass_blades", (0.03, 0.045, 0.028), 0.35, sheen=0.0, spec=0.6)
    m.node_tree.nodes["Principled BSDF"].inputs["Transmission Weight"].default_value = 0.2
    ob = mesh("grass_fringe", verts, faces, m, c, smooth_shade=False)
    return ob


# ====================================================================== the shot
def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    import addon_utils; addon_utils.enable("cycles", default_set=True)
    interp("LINEAR")
    w = World()
    s = w.s
    tr = outdoor_train(w.c)
    interp("LINEAR")
    for fr in (-30, N + 30):
        tr.rig.location = (nose_x(fr), -station.TRACK_Y, 0)
        tr.rig.keyframe_insert("location", frame=fr)
    set_interp(tr.rig, "LINEAR")
    # pantograph arcs: as it passes the frame centre, and once more near the right
    f_mid = 1 + int(round((T_OUT + (0 - XP + 17.6 + 8.5) / V) * FPS))
    arc_flashes(tr, w.c, [(f_mid, 3500.0), (f_mid + 1, 900.0), (f_mid + 9, 2200.0)])
    # the signal turns red as the last car clears it
    f_red = 1 + int(round((T_OUT + (XP + 9.0 - XP + station.TRAIN_L) / V) * FPS))
    interp("CONSTANT")
    for (m, ld), (on0, on1) in zip(w.signal, ((1, 0), (0, 1))):
        e = m.node_tree.nodes["Emission"]
        for f, on in ((1, on0), (f_red, on1)):
            e.inputs["Strength"].default_value = 60.0 * on; e.inputs["Strength"].keyframe_insert("default_value", frame=f)
            ld.energy = 8.0 * on; ld.keyframe_insert("energy", frame=f)
        set_interp(m.node_tree, "CONSTANT"); set_interp(ld, "CONSTANT")
    interp("LINEAR")
    # rain: near (between us and the line, lit by the lamp off frame right), at the line, and around the portal
    rc = coll("rain", w.c)
    w.rainlight.light_linking.receiver_collection = rc
    grass_fringe(rc)
    # a thin haze of fine rain near the line: lamps and headlights draw beams in it
    fog = bpy.data.materials.new("rain_haze")
    nt = fog.node_tree; Nn = nt.nodes; Nn.remove(Nn["Principled BSDF"])
    pv = Nn.new("ShaderNodeVolumePrincipled"); pv.inputs["Density"].default_value = 0.012
    pv.inputs["Anisotropy"].default_value = 0.55; pv.inputs["Color"].default_value = (0.85, 0.9, 0.88, 1)
    nt.links.new(pv.outputs[0], Nn["Material Output"].inputs["Volume"])
    hz = box("rain_haze", XP - 60, 70, -18, 14, BALLAST_Z - 3, 40, fog, w.c)
    hz.visible_shadow = False
    rain(rc, 1, 60000, -14, 22, -44, -26, -5, 12, size=0.006, name="rain_near")
    rain(rc, 2, 60000, -26, 34, -12, 8, -5, 14, size=0.008, name="rain_line")
    rain(rc, 3, 40000, XP - 5, XP + 13, -9, 3, -3, 10, size=0.009, name="rain_portal")
    # camera: locked off on a tripod; the passing train shakes the ground a little
    cd = bpy.data.cameras.new("cam"); cd.sensor_width = 36; cd.lens = LENS
    cd.clip_start = 0.1; cd.clip_end = 6000
    cd.dof.use_dof = True; cd.dof.focus_distance = FOCUS; cd.dof.aperture_fstop = 2.0
    cam = link(bpy.data.objects.new("cam", cd), s.collection); s.camera = cam
    rng = random.Random(4)
    interp("LINEAR")
    for fr in range(1, N + 2):
        t = (fr - 1) / FPS
        amp = 0.00045 * math.exp(-((t - 1.7) / 0.7) ** 2)
        cam.location = CAM
        cam.rotation_euler = (math.pi / 2 + amp * rng.uniform(-1, 1), amp * 0.4 * rng.uniform(-1, 1), amp * rng.uniform(-1, 1))
        cam.keyframe_insert("location", frame=fr); cam.keyframe_insert("rotation_euler", frame=fr)
    set_interp(cam, "LINEAR")
    s.frame_start, s.frame_end = 1, N
    return w, tr


if __name__ == "__main__":
    args = dict(a.split("=", 1) for a in sys.argv[1:] if "=" in a)
    preview = args.get("preview") == "1"
    w, tr = build()
    res = tuple(int(v) for v in args.get("res", "960x402" if preview else "1920x804").split("x"))
    render_settings(w.s, int(args.get("spp", 12 if preview else SPP)), res, preview)
    w.s.cycles.volume_bounces = 0
    w.s.cycles.volume_step_rate = 4.0
    if args.get("save"): bpy.ops.wm.save_as_mainfile(filepath=args["save"])
    if preview:
        d = args.get("out", "/tmp/claude-0/s/457203548333/scratchpad/pv")
        os.makedirs(d, exist_ok=True)
        for fr in [int(x) for x in args.get("frames", "1").split(",")]:
            w.s.frame_set(fr)
            w.s.render.filepath = os.path.join(d, f"s09_{fr:04d}.png")
            bpy.ops.render.render(write_still=True)
    else:
        os.makedirs(OUT, exist_ok=True)
        w.s.render.filepath = os.path.join(OUT, "####")
        w.s.render.use_overwrite = False; w.s.render.use_placeholder = True
        a, b = (int(x) for x in args.get("range", f"1-{N}").split("-"))
        w.s.frame_start, w.s.frame_end = a, b
        bpy.ops.render.render(animation=True)
