"""Everything outside the carriage, on one moving rig.

The train stands still at the origin; the world slides past along -X. `Exterior.at(frame, s)` keys the rig so
that the journey position (metres travelled) is `s` at `frame`. Journey layout (rig-local x):
  x <  PORTAL          city at night (buildings with lit windows, street lights, catenary poles)
  PORTAL .. EXIT       tunnel: concrete walls, cable trays, fluorescent lamps every LAMP_STEP metres
  x >  EXIT            rail yard with high-mast sodium lamps, then city again
The hero window looks toward -Y. Rain sits on the hero window's outer pane (not on the rig).
"""
import bpy, bmesh, math, random, os
import numpy as np
from mathutils import Vector, Matrix
from .common import coll, link, box, principled, emission, pbr, HDRI

SPEED = 22.0          # m/s
PORTAL, EXIT = 400.0, 1000.0
LAMP_STEP = 14.0
FLOOR_Z = -1.15       # rail level relative to the carriage floor
WALL_Y = 2.25         # tunnel wall distance from the track centre


def lit_windows(name, seed=0.0, density=0.33, strength=6.0):
    """Facade with a grid of randomly lit windows (object space: floors every 3.2 m, bays every 2.6 m)."""
    m = bpy.data.materials.new(name)
    m.cycles.emission_sampling = "NONE"
    nt = m.node_tree; N = nt.nodes; L = nt.links
    p = N["Principled BSDF"]
    p.inputs["Base Color"].default_value = (0.012, 0.012, 0.014, 1); p.inputs["Roughness"].default_value = 0.6
    tc = N.new("ShaderNodeTexCoord")
    sep = N.new("ShaderNodeSeparateXYZ"); L.new(tc.outputs["Object"], sep.inputs[0])
    # horizontal coordinate: x + y so both facade orientations get bays
    hx = N.new("ShaderNodeMath"); hx.operation = "ADD"; L.new(sep.outputs[0], hx.inputs[0]); L.new(sep.outputs[1], hx.inputs[1])
    cx = N.new("ShaderNodeMath"); cx.operation = "DIVIDE"; cx.inputs[1].default_value = 2.6; L.new(hx.outputs[0], cx.inputs[0])
    cz = N.new("ShaderNodeMath"); cz.operation = "DIVIDE"; cz.inputs[1].default_value = 3.2; L.new(sep.outputs[2], cz.inputs[0])
    comb = N.new("ShaderNodeCombineXYZ"); L.new(cx.outputs[0], comb.inputs[0]); L.new(cz.outputs[0], comb.inputs[1])
    comb.inputs[2].default_value = seed
    # cell id -> random value (white noise on the floored cell)
    fl = N.new("ShaderNodeVectorMath"); fl.operation = "FLOOR"; L.new(comb.outputs[0], fl.inputs[0])
    wn = N.new("ShaderNodeTexWhiteNoise"); wn.noise_dimensions = "3D"; L.new(fl.outputs[0], wn.inputs["Vector"])
    # window rectangle inside each cell
    fr = N.new("ShaderNodeVectorMath"); fr.operation = "FRACTION"; L.new(comb.outputs[0], fr.inputs[0])
    sf = N.new("ShaderNodeSeparateXYZ"); L.new(fr.outputs[0], sf.inputs[0])
    def band(sock, lo, hi):
        a = N.new("ShaderNodeMath"); a.operation = "GREATER_THAN"; a.inputs[1].default_value = lo; L.new(sock, a.inputs[0])
        b = N.new("ShaderNodeMath"); b.operation = "LESS_THAN"; b.inputs[1].default_value = hi; L.new(sock, b.inputs[0])
        c = N.new("ShaderNodeMath"); c.operation = "MULTIPLY"; L.new(a.outputs[0], c.inputs[0]); L.new(b.outputs[0], c.inputs[1])
        return c.outputs[0]
    win = N.new("ShaderNodeMath"); win.operation = "MULTIPLY"
    L.new(band(sf.outputs[0], 0.18, 0.82), win.inputs[0]); L.new(band(sf.outputs[1], 0.25, 0.8), win.inputs[1])
    lit = N.new("ShaderNodeMath"); lit.operation = "LESS_THAN"; lit.inputs[1].default_value = density
    L.new(wn.outputs["Value"], lit.inputs[0])
    on = N.new("ShaderNodeMath"); on.operation = "MULTIPLY"; L.new(win.outputs[0], on.inputs[0]); L.new(lit.outputs[0], on.inputs[1])
    ramp = N.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (1.0, 0.62, 0.30, 1); ramp.color_ramp.elements[1].color = (0.75, 0.85, 1.0, 1)
    ramp.color_ramp.elements.new(0.6).color = (1.0, 0.85, 0.62, 1)
    L.new(wn.outputs["Color"], ramp.inputs["Fac"]) if "Color" in wn.outputs else None
    st = N.new("ShaderNodeMath"); st.operation = "MULTIPLY"; st.inputs[1].default_value = strength
    L.new(on.outputs[0], st.inputs[0])
    L.new(ramp.outputs["Color"], p.inputs["Emission Color"]); L.new(st.outputs[0], p.inputs["Emission Strength"])
    return m


def sphere_template(u=10, v=6):
    bm = bmesh.new(); bmesh.ops.create_uvsphere(bm, u_segments=u, v_segments=v, radius=1)
    tv = np.array([vv.co[:] for vv in bm.verts]); tf = [[vv.index for vv in f.verts] for f in bm.faces]
    bm.free()
    return tv, tf


def merged_spheres(name, items, mat, c, tv=None, tf=None):
    """items: (location, scale xyz). One mesh, many ellipsoids."""
    if tv is None: tv, tf = sphere_template()
    allv, allf = [], []
    for i, (loc, sc) in enumerate(items):
        allv.append(tv * np.array(sc) + np.array(loc))
        off = len(tv) * i
        allf.extend([[j + off for j in f] for f in tf])
    me = bpy.data.meshes.new(name)
    me.from_pydata(np.concatenate(allv).tolist(), [], allf)
    for p in me.polygons: p.use_smooth = True
    me.materials.append(mat)
    return link(bpy.data.objects.new(name, me), c)


class Exterior:
    def __init__(self, parent=None, seed=7):
        self.rng = random.Random(seed)
        self.c = coll("exterior", parent)
        self.rig = link(bpy.data.objects.new("world_rig", None), self.c)
        self._world_hdri()
        self._city()
        self._poles()
        self._tunnel()
        self._yard()

    def _own(self, ob):
        ob.parent = self.rig
        return ob

    # ------------------------------------------------------------ sky
    def _world_hdri(self):
        w = bpy.data.worlds.new("night"); bpy.context.scene.world = w
        nt = w.node_tree; N = nt.nodes; L = nt.links
        bg = N["Background"]
        env = N.new("ShaderNodeTexEnvironment")
        env.image = bpy.data.images.load(os.path.join(HDRI, "neuer_zollhof_2k.hdr"), check_existing=True)
        # a city night sky is a dim sodium haze, not the HDRI's twilight blue (drops on the glass image the sky)
        hs = N.new("ShaderNodeHueSaturation"); hs.inputs["Saturation"].default_value = 0.15
        tint = N.new("ShaderNodeMix"); tint.data_type = "RGBA"; tint.blend_type = "MULTIPLY"
        tint.inputs["Factor"].default_value = 1.0; tint.inputs["B"].default_value = (1.0, 0.58, 0.32, 1)
        L.new(env.outputs["Color"], hs.inputs["Color"]); L.new(hs.outputs[0], tint.inputs["A"])
        L.new(tint.outputs["Result"], bg.inputs["Color"])
        bg.inputs["Strength"].default_value = 0.07
        self.world_bg = bg

    # ------------------------------------------------------------ city
    def _city(self):
        r = self.rng
        c = coll("city", self.c)
        self.city = c
        facade = [lit_windows(f"facade{i}", seed=i * 3.1, density=d, strength=s)
                  for i, (d, s) in enumerate(((0.18, 0.5), (0.10, 0.8), (0.24, 0.4), (0.12, 1.0)))]
        for side in (-1, 1):
            for band, (ymin, ymax, n) in enumerate(((60, 110, 45), (110, 200, 90), (200, 420, 60))):
                for i in range(n):
                    x = r.uniform(-150, PORTAL + 20) if r.random() < 0.6 else r.uniform(EXIT + 60, EXIT + 900)
                    y = side * r.uniform(ymin, ymax)
                    w, d = r.uniform(12, 40), r.uniform(10, 30)
                    h = r.uniform(8, 25) if band == 0 else r.uniform(15, 70)
                    ob = box("bldg", x - w / 2, x + w / 2, y - d / 2, y + d / 2, FLOOR_Z - 1, FLOOR_Z + h, facade[r.randrange(4)], c)
                    self._own(ob)
        # street lights and stray colour lights (bokeh)
        warm = emission("street_sodium", (1.0, 0.50, 0.16), 22)
        cool = emission("street_led", (0.80, 0.88, 1.0), 16)
        red = emission("signal_red", (1.0, 0.08, 0.04), 18)
        green = emission("signal_green", (0.2, 1.0, 0.5), 14)
        amber = emission("amber", (1.0, 0.68, 0.22), 18)
        groups = {warm: [], cool: [], red: [], green: [], amber: []}
        for side in (-1, 1):
            for road_y, step, mat in ((24, 45, warm), (48, 38, cool), (85, 30, warm), (140, 40, cool)):
                x = -150 + r.uniform(0, step)
                while x < EXIT + 900:
                    if not (PORTAL - 10 < x < EXIT + 10):
                        groups[mat].append(((x, side * (road_y + r.uniform(-1, 1)), FLOOR_Z + r.uniform(6, 9)), (0.18,) * 3))
                    x += step * r.uniform(0.8, 1.2)
            for i in range(1100):
                x = r.uniform(-60, PORTAL) if r.random() < 0.5 else r.uniform(EXIT, EXIT + 450)
                m = r.choices((warm, cool, red, green, amber), (4, 3, 1, 0.6, 2))[0]
                dist = r.uniform(12, 120) if r.random() < 0.8 else r.uniform(120, 300)
                s = r.uniform(0.08, 0.22) * (dist / 40) ** 0.5
                groups[m].append(((x, side * dist, FLOOR_Z + r.uniform(0.3, 4.0) + dist * r.uniform(0.0, 0.08)), (s,) * 3))
        for m, items in groups.items():
            if items: self._own(merged_spheres("lights_" + m.name, items, m, c))
        g = box("ground", -200, EXIT + 1000, -500, 500, FLOOR_Z - 0.3, FLOOR_Z - 0.2, principled("ground", (0.012, 0.011, 0.010), 0.95, spec=0.08), c)
        self._own(g)
        rail = principled("rail", (0.55, 0.55, 0.56), 0.22, metal=1.0)
        for ty in (-4.6, 0.0, 4.6, -9.2):
            for ry in (-0.72, 0.72):
                self._own(box("rail", -200, EXIT + 1000, ty + ry - 0.035, ty + ry + 0.035, FLOOR_Z - 0.2, FLOOR_Z - 0.05, rail, c))

    def bokeh_field(self, x0, x1, count=500, seed=11, side=-1):
        """Dense colourful lights for close-up bokeh along a stretch of the journey (rig-local x)."""
        r = random.Random(seed)
        pal = [(emission(f"bk{i}", col, st), w) for i, (col, st, w) in enumerate((
            ((1.0, 0.52, 0.16), 14, 4), ((1.0, 0.80, 0.55), 10, 3), ((0.62, 0.80, 1.0), 10, 2.5),
            ((1.0, 0.16, 0.08), 12, 1), ((0.35, 1.0, 0.7), 9, 0.4), ((1.0, 0.68, 0.22), 12, 2)))]
        groups = {m: [] for m, _ in pal}
        for i in range(count):
            m = r.choices([m for m, _ in pal], [w for _, w in pal])[0]
            dist = r.uniform(14, 90)
            sz = r.uniform(0.07, 0.2) * (dist / 30) ** 0.6
            groups[m].append(((r.uniform(x0, x1), side * dist, FLOOR_Z + r.uniform(0.5, 3.0) + dist * r.uniform(-0.01, 0.09)), (sz,) * 3))
        c = coll("bokeh_field", self.c)
        for m, items in groups.items():
            if items: self._own(merged_spheres("bokeh_" + m.name, items, m, c))
        return c

    def city_glow(self, x0, x1, dist=40.0, strength=0.6, side=-1):
        """A far wall of city light (sky glow over a street of lit windows) that only refracted rays see.
        A drop on the window is a wide-angle lens: it shows a small inverted image of everything outside, and
        a real city at night fills that view with sodium sky glow and lit streets. The bokeh field alone is a
        few hundred small lamps on black, so drops refract black and read as chrome beads. Camera rays reach
        the outside through the window's transparent glass and never see this wall; only light bent by glass
        (the drops) does, so the background stays exactly as it was."""
        z0, z1 = FLOOR_Z - 12.0, FLOOR_Z + 150.0
        me = bpy.data.meshes.new("city_glow")
        me.from_pydata([(x0, side * dist, z0), (x1, side * dist, z0), (x1, side * dist, z1), (x0, side * dist, z1)],
                       [], [(0, 1, 2, 3)])
        me.uv_layers.new(name="UVMap")
        for li, uv in zip(me.loops, ((0, 0), (1, 0), (1, 1), (0, 1))): me.uv_layers[0].data[li.index].uv = uv
        m = bpy.data.materials.new("city_glow"); m.cycles.emission_sampling = "NONE"
        nt = m.node_tree; N = nt.nodes; L = nt.links; N.clear()
        out = N.new("ShaderNodeOutputMaterial"); em = N.new("ShaderNodeEmission")
        tc = N.new("ShaderNodeTexCoord"); sep = N.new("ShaderNodeSeparateXYZ"); L.new(tc.outputs["UV"], sep.inputs[0])
        h = (FLOOR_Z + 9.0 - z0) / (z1 - z0)                     # the skyline (9 m up), in v
        sky = N.new("ShaderNodeValToRGB"); L.new(sep.outputs["Y"], sky.inputs[0])
        cr = sky.color_ramp; cr.interpolation = "EASE"
        cr.elements[0].position = 0.0; cr.elements[0].color = (0.05, 0.035, 0.025, 1)
        cr.elements[1].position = 1.0; cr.elements[1].color = (0.10, 0.07, 0.06, 1)
        for pos, col in ((h - 0.02, (0.16, 0.09, 0.05, 1)), (h + 0.01, (1.0, 0.56, 0.28, 1)), (h + 0.12, (0.55, 0.32, 0.19, 1)),
                         (h + 0.45, (0.20, 0.13, 0.10, 1))):
            e = cr.elements.new(pos); e.color = col
        # lit windows and street lamps below the skyline: a field of small cells, a few of them on
        vo = N.new("ShaderNodeTexVoronoi"); vo.inputs["Scale"].default_value = 260.0
        mp = N.new("ShaderNodeMapping"); mp.inputs["Scale"].default_value = ((x1 - x0) / (z1 - z0), 1.0, 1.0)
        L.new(tc.outputs["UV"], mp.inputs[0]); L.new(mp.outputs[0], vo.inputs["Vector"])
        on = N.new("ShaderNodeMath"); on.operation = "GREATER_THAN"; on.inputs[1].default_value = 0.82
        L.new(vo.outputs["Color"], on.inputs[0])                 # colour's red channel: a random value per cell
        dot = N.new("ShaderNodeMath"); dot.operation = "LESS_THAN"; dot.inputs[1].default_value = 0.30
        L.new(vo.outputs["Distance"], dot.inputs[0])
        lit = N.new("ShaderNodeMath"); lit.operation = "MULTIPLY"; L.new(on.outputs[0], lit.inputs[0]); L.new(dot.outputs[0], lit.inputs[1])
        below = N.new("ShaderNodeMath"); below.operation = "LESS_THAN"; below.inputs[1].default_value = h - 0.005
        L.new(sep.outputs["Y"], below.inputs[0])
        win = N.new("ShaderNodeMath"); win.operation = "MULTIPLY"; L.new(lit.outputs[0], win.inputs[0]); L.new(below.outputs[0], win.inputs[1])
        wcol = N.new("ShaderNodeMix"); wcol.data_type = "RGBA"; wcol.blend_type = "ADD"
        wcol.inputs["B"].default_value = (2.2, 1.5, 0.8, 1)
        L.new(win.outputs[0], wcol.inputs["Factor"]); L.new(sky.outputs["Color"], wcol.inputs["A"])
        L.new(wcol.outputs["Result"], em.inputs["Color"]); em.inputs["Strength"].default_value = strength
        L.new(em.outputs[0], out.inputs[0])
        me.materials.append(m)
        ob = self._own(link(bpy.data.objects.new("city_glow", me), self.c))
        ob.visible_camera = False; ob.visible_diffuse = False; ob.visible_glossy = False
        ob.visible_shadow = False; ob.visible_volume_scatter = False; ob.visible_transmission = True
        return ob

    def _poles(self):
        c = coll("trackside", self.c)
        self.trackside = c
        steel = principled("pole", (0.05, 0.05, 0.05), 0.5, metal=0.6)
        x = -150.0
        while x < EXIT + 900:
            if not (PORTAL < x < EXIT):
                for side in (-1, 1):
                    self._own(box("pole", x - 0.09, x + 0.09, side * 3.0 - 0.09, side * 3.0 + 0.09, FLOOR_Z, FLOOR_Z + 7.0, steel, c))
                self._own(box("arm", x - 0.05, x + 0.05, -3.0, 3.0, FLOOR_Z + 6.2, FLOOR_Z + 6.3, steel, c))
            x += 48.0

    # ------------------------------------------------------------ tunnel
    def _tunnel(self):
        c = coll("tunnel", self.c)
        self.tunnel = c
        conc = pbr("tunnel_concrete", "concrete_panels", tint=(0.55, 0.55, 0.55), scale=0.35, rough_mul=0.3, rough_add=0.7,
                   normal_strength=1.2)
        dark = principled("soot", (0.015, 0.015, 0.016), 0.8)
        L0, L1 = PORTAL, EXIT
        for side in (-1, 1):
            y0, y1 = sorted((side * WALL_Y, side * (WALL_Y + 0.4)))
            self._own(box(f"tun_wall{side}", L0, L1, y0, y1, FLOOR_Z, FLOOR_Z + 4.6, conc, c))
            # cable trays
            for k, z in enumerate((0.15, 0.32, 0.45)):
                bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.025 + 0.01 * k, depth=L1 - L0,
                                                    location=((L0 + L1) / 2, side * (WALL_Y - 0.06 - 0.02 * k), z),
                                                    rotation=(0, math.pi / 2, 0))
                cab = bpy.context.object
                for cc in cab.users_collection: cc.objects.unlink(cab)
                link(cab, c); cab.data.materials.append(dark); self._own(cab)
        self._own(box("tun_roof", L0, L1, -WALL_Y - 0.4, WALL_Y + 0.4, FLOOR_Z + 4.6, FLOOR_Z + 5.0, conc, c))
        # portal faces (the dark mouth) at both ends
        for x, d in ((L0, -1), (L1, 1)):
            for side in (-1, 1):
                y0, y1 = sorted((side * (WALL_Y + 0.4), side * 30.0))
                self._own(box(f"portal{x}{side}", x - 0.6 if d < 0 else x, x if d < 0 else x + 0.6, y0, y1, FLOOR_Z - 0.2, FLOOR_Z + 14, conc, c))
            self._own(box(f"portal_top{x}", x - 0.6 if d < 0 else x, x if d < 0 else x + 0.6, -30, 30, FLOOR_Z + 5.0, FLOOR_Z + 14, conc, c))
        # fluorescent lamps: fittings + area lights facing the train (hero side gets the light that sweeps the carriage)
        tube = emission("tunnel_tube", (0.86, 0.95, 1.0), 25)
        housing = principled("lamp_housing", (0.2, 0.2, 0.2), 0.5)
        x = L0 + 8
        self.tunnel_lights = []
        while x < L1 - 4:
            for side in (-1, 1):
                ys = side * (WALL_Y - 0.03)
                self._own(box("fitting", x - 0.65, x + 0.65, *sorted((ys, ys - side * 0.07)), 1.42, 1.54, housing, c))
                self._own(box("tube", x - 0.6, x + 0.6, *sorted((ys - side * 0.07, ys - side * 0.09)), 1.45, 1.51, tube, c))
                bpy.ops.object.light_add(type="AREA", location=(x, ys - side * 0.12, 1.48))
                l = bpy.context.object
                for cc in l.users_collection: cc.objects.unlink(l)
                link(l, c); self._own(l)
                l.data.shape = "RECTANGLE"; l.data.size = 1.2; l.data.size_y = 0.06
                l.data.energy = 14; l.data.color = (0.86, 0.95, 1.0)
                l.rotation_euler = (math.radians(-90 * side), 0, 0)     # face the train (area lights shine down -Z)
                l.visible_camera = False
                self.tunnel_lights.append(l)
            x += LAMP_STEP

    # ------------------------------------------------------------ yard after the exit
    def _yard(self):
        c = coll("yard", self.c)
        self.yard = c
        pole = principled("mast", (0.04, 0.04, 0.04), 0.5, metal=0.5)
        head = emission("sodium_head", (1.0, 0.42, 0.08), 80)
        x = EXIT + 25
        self.sodium = []
        for i in range(10):
            for side in (-1, 1):
                y = side * self.rng.uniform(9, 14)
                self._own(box("mast", x - 0.15, x + 0.15, y - 0.15, y + 0.15, FLOOR_Z, FLOOR_Z + 14, pole, c))
                self._own(box("head", x - 0.5, x + 0.5, y - 0.3, y + 0.3, FLOOR_Z + 13.6, FLOOR_Z + 13.9, head, c))
                bpy.ops.object.light_add(type="SPOT", location=(x, y, FLOOR_Z + 13.4))
                l = bpy.context.object
                for cc in l.users_collection: cc.objects.unlink(l)
                link(l, c); self._own(l)
                l.data.energy = 3500; l.data.color = (1.0, 0.40, 0.08); l.data.spot_size = math.radians(110)
                l.data.spot_blend = 0.6; l.data.shadow_soft_size = 0.4
                l.rotation_euler = (math.radians(-28 * side), 0, 0)
                self.sodium.append(l)
            x += self.rng.uniform(35, 50)

    def passing_lights(self, x0, x1, step=24.0, y=-4.4, z=2.3, energy=4000.0, seed=5, tilt=76.0,
                       colors=((1.0, 0.45, 0.12),)):
        """Low trackside lamps that really light the carriage: as the train passes each one, window-shaped
        patches of light sweep through the interior (the decorative city emitters light nothing)."""
        r = random.Random(seed)
        c = coll("passing_lights", self.c)
        pole = principled("lamp_pole", (0.04, 0.04, 0.04), 0.5, metal=0.5)
        heads = {col: emission(f"lamp_head{i}", col, 60) for i, col in enumerate(colors)}
        side = -1 if y < 0 else 1
        x = x0
        while x < x1:
            col = r.choice(colors)
            yo = y + side * 0.35
            self._own(box("lamp_pole", x - 0.06, x + 0.06, yo - 0.06, yo + 0.06, FLOOR_Z, z + 0.25, pole, c))
            self._own(box("lamp_arm", x - 0.04, x + 0.04, min(yo, y), max(yo, y), z + 0.18, z + 0.25, pole, c))
            self._own(box("lamp_head", x - 0.22, x + 0.22, y - 0.12, y + 0.12, z, z + 0.16, heads[col], c))
            bpy.ops.object.light_add(type="SPOT", location=(x, y, z - 0.02))
            l = bpy.context.object
            for cc in l.users_collection: cc.objects.unlink(l)
            link(l, c); self._own(l)
            l.data.energy = energy * r.uniform(0.8, 1.15); l.data.color = col
            l.data.spot_size = math.radians(115); l.data.spot_blend = 0.25; l.data.shadow_soft_size = 0.12
            l.rotation_euler = (math.radians(-tilt * side), 0, 0)
            x += step * r.uniform(0.85, 1.15)
        return c

    # ------------------------------------------------------------ animation
    def at(self, frame, s):
        """Key the journey position s (m) at frame; use linear interpolation between keys."""
        self.rig.location = (-s, 0, 0)
        self.rig.keyframe_insert("location", index=0, frame=frame)     # linear: Scene sets new keys to LINEAR

    def run(self, f0, f1, s0, speed=SPEED, fps=24):
        self.at(f0, s0)
        self.at(f1, s0 + speed * (f1 - f0) / fps)


# ------------------------------------------------------------------ rain on the hero window
def glass_drop_material():
    m = bpy.data.materials.new("raindrop")
    nt = m.node_tree; N = nt.nodes; L = nt.links
    N.clear()
    out = N.new("ShaderNodeOutputMaterial")
    g = N.new("ShaderNodeBsdfGlass"); g.inputs["IOR"].default_value = 1.33; g.inputs["Roughness"].default_value = 0.0
    g.inputs["Color"].default_value = (0.97, 0.99, 1.0, 1)
    L.new(g.outputs[0], out.inputs[0])
    return m


def dome_template(seg=16, rings=6):
    """Unit dome: base disk at y=0, cap toward -y (outside the hero window)."""
    verts, faces = [(0.0, 0.0, 0.0)], []
    for j in range(1, rings + 1):
        phi = (math.pi / 2) * j / rings          # 0 at the apex
        for i in range(seg):
            t = 2 * math.pi * i / seg
            verts.append((math.sin(phi) * math.cos(t), -math.cos(phi), math.sin(phi) * math.sin(t)))
    apex = len(verts); verts.append((0.0, -1.0, 0.0))
    # rings: ring j occupies 1 + (j-1)*seg ..
    def ring(j, i): return 1 + (j - 1) * seg + (i % seg)
    for i in range(seg):
        faces.append((apex, ring(1, i + 1), ring(1, i)))
    for j in range(1, rings):
        for i in range(seg):
            faces.append((ring(j, i), ring(j, i + 1), ring(j + 1, i + 1), ring(j + 1, i)))
    base_c = 0
    for i in range(seg):
        faces.append((base_c, ring(rings, i), ring(rings, i + 1)))
    return np.array(verts), faces


def cap_template(theta_deg=38.0, seg=20, rings=8):
    """Unit spherical cap (a drop on glass): base disk of radius 1 at y=0, cap toward -y, meeting the glass at
    the contact angle theta. Unlike a half-ellipsoid it has no vertical wall at the rim, so light passes the rim
    instead of totally reflecting there (an ellipsoid bead renders as a black ball bearing)."""
    th = math.radians(theta_deg); R = 1.0 / math.sin(th); c0 = R * math.cos(th)
    verts, faces = [(0.0, 0.0, 0.0)], []
    for j in range(1, rings + 1):
        phi = th * j / rings                       # angle from the apex, on the sphere
        rho, y = R * math.sin(phi), -(R * math.cos(phi) - c0)
        for i in range(seg):
            t = 2 * math.pi * i / seg
            verts.append((rho * math.cos(t), y, rho * math.sin(t)))
    apex = len(verts); verts.append((0.0, -(R - c0), 0.0))
    def ring(j, i): return 1 + (j - 1) * seg + (i % seg)
    for i in range(seg):
        faces.append((apex, ring(1, i + 1), ring(1, i)))
    for j in range(1, rings):
        for i in range(seg):
            faces.append((ring(j, i), ring(j, i + 1), ring(j + 1, i + 1), ring(j + 1, i)))
    for i in range(seg):
        faces.append((0, ring(rings, i), ring(rings, i + 1)))
    # wind outward: Cycles glass decides entering/leaving from the face normal, and inside-out drops refract
    # like air bubbles in water (dark, ringed with total reflection)
    return np.array(verts), [tuple(reversed(f)) for f in faces]


def rain(window, c, seed=3, n=1400, sliders=14, region=None, name="beads", small=False):
    """Static beads + sliding drops on the outer face of a hero window. window: dict from Carriage.windows.
    region=(cx, zc, w, h) scatters the beads over that patch only (a dense patch where a close-up looks)."""
    r = random.Random(seed)
    tv, tf = cap_template()
    gy = window["glass_out_y"] - 0.00005
    cx, zc, h = window["center"].x, window["center"].z, window["h"]
    from .carriage import WIN_W
    if region:
        cx, zc, WIN_W, h = region
    mat = glass_drop_material()
    items = []
    for i in range(n):
        if small:      # a fine mist of droplets with a few beads among them
            q = r.random()
            rad = r.uniform(0.0003, 0.0009) if q < 0.72 else r.uniform(0.0009, 0.0019) if q < 0.96 else r.uniform(0.0022, 0.0036)
        else:
            rad = r.uniform(0.0008, 0.0035) if r.random() > 0.1 else r.uniform(0.004, 0.0075)
        x = cx + r.uniform(-WIN_W / 2 + 0.02, WIN_W / 2 - 0.02)
        z = zc + r.uniform(-h / 2 + 0.02, h / 2 - 0.02)
        st = r.uniform(1.0, 1.6) if r.random() < 0.8 else r.uniform(2.0, 4.0)
        items.append(((x, gy, z), (rad * st, rad * r.uniform(0.75, 1.15), rad)))
    beads = merged_spheres(name, items, mat, c, tv, tf)
    slide = []
    for i in range(sliders):
        rad = r.uniform(0.0045, 0.007)
        ob = merged_spheres(f"slider{i}", [((0, 0, 0), (rad * 1.3, rad * 1.2, rad))], mat, c, tv, tf)
        trail = merged_spheres(f"trail{i}", [((0, 0, 0), (1, 1, 1))], mat, c, tv, tf)
        trail.scale = (rad * 0.35, rad * 0.5, 0.02)
        slide.append(dict(ob=ob, trail=trail, x=cx + r.uniform(-WIN_W / 2 + 0.05, WIN_W / 2 - 0.05),
                          z=zc + r.uniform(-h / 4, h / 2 - 0.03), rad=rad, gy=gy, seed=r.random()))
    return beads, slide


def animate_sliders(slide, f0, f1, zmin, fps=24):
    """Stick-slip sliding: each drop waits, then runs down and back (wind) leaving a thin trail."""
    for d in slide:
        r = random.Random(d["seed"])
        x, z = d["x"], d["z"]
        f = f0 - r.randint(0, 40)
        moving = False
        while f <= f1 + 1:
            d["ob"].location = (x, d["gy"], z)
            d["ob"].keyframe_insert("location", frame=f)
            d["trail"].location = (x + 0.01, d["gy"] + 0.0003, z + 0.02)
            d["trail"].keyframe_insert("location", frame=f)
            if moving:
                step = r.uniform(4, 9)
                z -= r.uniform(0.004, 0.012) * step / 2; x -= r.uniform(0.002, 0.006) * step / 2
            else:
                step = r.randint(6, 30)
            moving = not moving if r.random() < 0.6 else moving
            f += int(step)
            if z < zmin: break
