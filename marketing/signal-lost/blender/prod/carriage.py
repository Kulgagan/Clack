"""Night-train carriage interior: X runs along the train, Y across (hero windows at -Y), Z up.

Bays every PITCH metres centred on x = k * PITCH: a window, two facing double seats and a table per side.
The hero bay is k = 0 on the -Y side (table x -0.36..0.36, y -1.36..-0.44, top at TABLE_Z).
"""
import bpy, bmesh, math
from mathutils import Vector, Matrix
from .common import coll, link, rounded_rect, slab, box, principled, emission, pbr, FONT_SF

W_IN, Z_SILL, Z_HEAD, WIN_W, PITCH = 1.40, 0.86, 1.72, 1.15, 2.0
CEIL, LENGTH = 2.28, 9.0
TABLE_Z = 0.74
BAYS = range(-4, 5)
WALL_T = 0.075                 # carbody depth at the window: inner face -W_IN, outer glass at -(W_IN + WALL_T)


# ------------------------------------------------------------------ materials
def thin_glass(name, tint=(0.92, 0.97, 0.95), refl=2.0, rough=0.0):
    """Architectural thin glass: light passes straight through (no caustics), Fresnel reflections."""
    m = bpy.data.materials.new(name)
    nt = m.node_tree; N = nt.nodes; L = nt.links
    N.clear()
    out = N.new("ShaderNodeOutputMaterial")
    tr = N.new("ShaderNodeBsdfTransparent"); tr.inputs["Color"].default_value = (*tint, 1)
    gl = N.new("ShaderNodeBsdfGlossy"); gl.inputs["Roughness"].default_value = rough
    fr = N.new("ShaderNodeFresnel"); fr.inputs["IOR"].default_value = 1.5
    mul = N.new("ShaderNodeMath"); mul.operation = "MULTIPLY"; mul.use_clamp = True; mul.inputs[1].default_value = refl
    L.new(fr.outputs[0], mul.inputs[0])
    lp = N.new("ShaderNodeLightPath")
    inv = N.new("ShaderNodeMath"); inv.operation = "SUBTRACT"; inv.inputs[0].default_value = 1.0
    L.new(lp.outputs["Is Shadow Ray"], inv.inputs[1])
    fac = N.new("ShaderNodeMath"); fac.operation = "MULTIPLY"
    L.new(mul.outputs[0], fac.inputs[0]); L.new(inv.outputs[0], fac.inputs[1])
    mx = N.new("ShaderNodeMixShader")
    L.new(fac.outputs[0], mx.inputs[0]); L.new(tr.outputs[0], mx.inputs[1]); L.new(gl.outputs[0], mx.inputs[2])
    L.new(mx.outputs[0], out.inputs[0])
    return m


def laminate(name, color, rough=0.35, noise_amt=0.06, scale=40.0):
    m = principled(name, color, rough, coat=0.0)
    nt = m.node_tree; N = nt.nodes; L = nt.links; p = N["Principled BSDF"]
    tc = N.new("ShaderNodeTexCoord")
    nz = N.new("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value = scale; nz.inputs["Detail"].default_value = 6
    L.new(tc.outputs["Object"], nz.inputs["Vector"])
    mr = N.new("ShaderNodeMapRange"); mr.inputs["To Min"].default_value = rough - noise_amt; mr.inputs["To Max"].default_value = rough + noise_amt
    L.new(nz.outputs["Fac"], mr.inputs["Value"]); L.new(mr.outputs["Result"], p.inputs["Roughness"])
    nz2 = N.new("ShaderNodeTexNoise"); nz2.inputs["Scale"].default_value = 900; nz2.inputs["Detail"].default_value = 2
    L.new(tc.outputs["Object"], nz2.inputs["Vector"])
    bump = N.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.05; bump.inputs["Distance"].default_value = 0.0002
    L.new(nz2.outputs["Fac"], bump.inputs["Height"]); L.new(bump.outputs["Normal"], p.inputs["Normal"])
    return m


def materials():
    M = {}
    M["wall"] = laminate("wall", (0.50, 0.50, 0.49), 0.42)
    M["wall_low"] = laminate("wall_low", (0.10, 0.105, 0.115), 0.5)
    M["ceiling"] = laminate("ceiling", (0.62, 0.62, 0.61), 0.6, 0.04)
    M["trim"] = principled("trim", (0.035, 0.036, 0.04), 0.45)
    M["rubber"] = principled("gasket", (0.012, 0.012, 0.013), 0.75)
    M["glass"] = thin_glass("window_glass")
    M["alu"] = principled("rail_alu", (0.6, 0.6, 0.62), 0.28, metal=1.0)
    M["steel"] = principled("brushed_steel", (0.55, 0.55, 0.56), 0.33, metal=1.0, aniso=0.6)
    M["frost"] = principled("frost", (0.7, 0.72, 0.72), 0.45, trans=0.6, ior=1.5)
    M["seat"] = pbr("moquette", "floral_jacquard", tint=(0.55, 0.72, 1.55), scale=14.0, mapping="OBJECT", spec=0.25,
                    rough_mul=0.3, rough_add=0.7)
    M["cover"] = pbr("antimacassar", "fabric_pattern_07", tint=(0.55, 0.55, 0.56), scale=8.0, spec=0.2,
                     rough_mul=0.2, rough_add=0.75)
    M["shell"] = laminate("seat_shell", (0.11, 0.112, 0.12), 0.32, 0.05)
    M["table"] = laminate("table_top", (0.20, 0.19, 0.175), 0.28, 0.05, 25)
    M["carpet"] = pbr("carpet", "dirty_carpet", tint=(0.75, 0.9, 1.35), scale=1.2, spec=0.2, rough_mul=0.2, rough_add=0.8)
    M["led"] = emission("led_strip", (1.0, 0.96, 0.9), 6.0)
    M["display"] = emission("display_text", (1.0, 0.45, 0.08), 6.0)
    M["black"] = principled("black_panel", (0.004, 0.004, 0.005), 0.25)
    return M


# ------------------------------------------------------------------ geometry helpers
def profile_xz(name, pts, y0, y1, mat, c, bevel=0.0, seg=3, subd=0, angle=40):
    """Closed outline in (x, z), extruded from y0 to y1."""
    bm = bmesh.new()
    vs = [bm.verts.new((x, y0, z)) for x, z in pts]
    f = bm.faces.new(vs)
    ext = bmesh.ops.extrude_face_region(bm, geom=[f])
    bmesh.ops.translate(bm, verts=[e for e in ext["geom"] if isinstance(e, bmesh.types.BMVert)], vec=(0, y1 - y0, 0))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    for p in me.polygons: p.use_smooth = True
    if mat: me.materials.append(mat)
    ob = link(bpy.data.objects.new(name, me), c)
    if bevel:
        b = ob.modifiers.new("bevel", "BEVEL"); b.width = bevel; b.segments = seg
        b.limit_method = "ANGLE"; b.angle_limit = math.radians(angle)
    if subd:
        s = ob.modifiers.new("subd", "SUBSURF"); s.levels = 1; s.render_levels = subd
    else:
        ob.modifiers.new("wn", "WEIGHTED_NORMAL").keep_sharp = True
    return ob


def soft_box(name, x0, x1, y0, y1, z0, z1, mat, c, bevel=0.02, subd=2):
    ob = box(name, x0, x1, y0, y1, z0, z1, mat, c)
    b = ob.modifiers.new("bevel", "BEVEL"); b.width = bevel; b.segments = 2; b.limit_method = "NONE"
    s = ob.modifiers.new("subd", "SUBSURF"); s.levels = 1; s.render_levels = subd
    for p in ob.data.polygons: p.use_smooth = True
    return ob


def rr_face(name, w, h, r, center, mat, c, seg=12, normal_y=-1):
    """Rounded-rect n-gon in the XZ plane at y = center.y."""
    cx, cy, cz = center
    pts = rounded_rect(w, h, r, seg)
    me = bpy.data.meshes.new(name)
    vs = [(cx + a, cy, cz + b) for a, b in pts]
    me.from_pydata(vs, [], [list(range(len(vs)))[::(1 if normal_y < 0 else -1)]])
    if mat: me.materials.append(mat)
    return link(bpy.data.objects.new(name, me), c)


def rr_ring(name, w, h, r, width, center, thick, mat, c, seg=12):
    cx, cy, cz = center
    o = rounded_rect(w, h, r, seg)
    i = rounded_rect(w - 2 * width, h - 2 * width, max(r - width, 0.005), seg)
    bm = bmesh.new()
    vo = [bm.verts.new((cx + a, cy, cz + b)) for a, b in o]
    vi = [bm.verts.new((cx + a, cy, cz + b)) for a, b in i]
    n = len(vo)
    for k in range(n):
        bm.faces.new((vo[k], vo[(k + 1) % n], vi[(k + 1) % n], vi[k]))
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    for p in me.polygons: p.use_smooth = True
    if mat: me.materials.append(mat)
    ob = link(bpy.data.objects.new(name, me), c)
    so = ob.modifiers.new("solid", "SOLIDIFY"); so.thickness = thick; so.offset = 0
    s = ob.modifiers.new("subd", "SUBSURF"); s.levels = 1; s.render_levels = 1
    return ob


# ------------------------------------------------------------------ carriage
class Carriage:
    def __init__(self, parent=None):
        self.M = materials()
        self.c = coll("carriage", parent)
        self.lights = coll("carriage_lights", parent)
        self.windows = {}
        self._shell()
        self._windows()
        self._ceiling()
        self._racks()
        self._seats()
        self._tables()
        self._ends()
        self._lighting()

    # walls, floor
    def _shell(self):
        M, c = self.M, self.c
        box("carpet", -LENGTH, LENGTH, -W_IN, W_IN, -0.02, 0.0, M["carpet"], c)
        for side in (-1, 1):
            y0, y1 = sorted((side * W_IN, side * (W_IN + WALL_T)))
            box(f"wall_low{side}", -LENGTH, LENGTH, y0, y1, 0.0, Z_SILL, M["wall_low"], c)
            box(f"wall_up{side}", -LENGTH, LENGTH, y0, y1, Z_HEAD, 1.96, M["wall"], c)
            # sill shelf and heater duct
            sy0, sy1 = sorted((side * W_IN, side * (W_IN - 0.035)))
            soft_box(f"sill{side}", -LENGTH, LENGTH, sy0, sy1, Z_SILL - 0.02, Z_SILL + 0.012, M["trim"], c, 0.006, 1)
            hy0, hy1 = sorted((side * W_IN, side * (W_IN - 0.07)))
            soft_box(f"duct{side}", -LENGTH, LENGTH, hy0, hy1, 0.04, 0.22, M["trim"], c, 0.01, 1)

    def _window_panel(self, side):
        """Window-zone wall between sill and head for one bay, with a rounded reveal (boolean)."""
        M, c = self.M, self.c
        y0, y1 = sorted((side * W_IN, side * (W_IN + WALL_T)))
        pan = box(f"winpanel{side}", -PITCH / 2, PITCH / 2, y0, y1, Z_SILL, Z_HEAD, M["wall"], c)
        h = Z_HEAD - Z_SILL - 0.09
        cut = profile_xz("cutter", [(a, (Z_SILL + Z_HEAD) / 2 + b) for a, b in rounded_rect(WIN_W, h, 0.095, 14)],
                         y0 - 0.05, y1 + 0.05, None, c)
        bm = pan.modifiers.new("hole", "BOOLEAN"); bm.object = cut; bm.solver = "EXACT"
        bpy.context.view_layer.objects.active = pan
        for o in bpy.context.selected_objects: o.select_set(False)
        pan.select_set(True)
        bpy.ops.object.modifier_apply(modifier="hole")
        bpy.data.objects.remove(cut)
        for p in pan.data.polygons: p.use_smooth = True
        b = pan.modifiers.new("bevel", "BEVEL"); b.width = 0.014; b.segments = 4; b.limit_method = "ANGLE"
        b.angle_limit = math.radians(50)
        pan.modifiers.new("wn", "WEIGHTED_NORMAL").keep_sharp = True
        return pan, h

    def _windows(self):
        M, c = self.M, self.c
        for side in (-1, 1):
            pan, h = self._window_panel(side)
            zc = (Z_SILL + Z_HEAD) / 2
            g_in = side * (W_IN + WALL_T - 0.016)
            g_out = side * (W_IN + WALL_T)
            gasket = rr_ring(f"gasket{side}", WIN_W + 0.01, h + 0.01, 0.10, 0.022, (0, g_in - side * 0.003, zc), 0.008, M["rubber"], c)
            p_in = rr_face(f"glass_in{side}", WIN_W + 0.01, h + 0.01, 0.10, (0, g_in, zc), M["glass"], c, normal_y=-side)
            p_out = rr_face(f"glass_out{side}", WIN_W + 0.04, h + 0.04, 0.11, (0, g_out, zc), M["glass"], c, normal_y=-side)
            parts = (pan, gasket, p_in, p_out)
            for k in BAYS:
                for ob in parts:
                    inst = ob if k == BAYS[0] else link(ob.copy(), c)
                    inst.location.x = k * PITCH
                self.windows[(side, k)] = dict(glass_out_y=g_out, center=Vector((k * PITCH, g_out, zc)), h=h)

    def _ceiling(self):
        M, c = self.M, self.c
        for side in (-1, 1):
            # cove: quarter-ellipse from the wall top (y=W_IN, z=1.96) to the ceiling (y=0.98, z=CEIL)
            pts_out, pts_in = [], []
            for i in range(17):
                t = i / 16 * math.pi / 2
                pts_out.append((W_IN + 0.04 - (W_IN + 0.04 - 0.98) * (1 - math.cos(t)), 1.96 + (CEIL + 0.04 - 1.96) * math.sin(t)))
                pts_in.append((W_IN - (W_IN - 0.98) * (1 - math.cos(t)), 1.96 + (CEIL - 1.96) * math.sin(t)))
            outline = [(side * y, z) for y, z in pts_in] + [(side * y, z) for y, z in reversed(pts_out)]
            ob = slab(f"cove{side}", outline, -LENGTH, LENGTH, M["ceiling"], c, plane="YZ")
            # LED diffuser strip where the cove meets the ceiling
            ly0, ly1 = sorted((side * 0.90, side * 0.98))
            box(f"led{side}", -LENGTH, LENGTH, ly0, ly1, CEIL - 0.012, CEIL + 0.01, M["led"], self.lights)
        box("ceiling", -LENGTH, LENGTH, -0.98, 0.98, CEIL, CEIL + 0.04, M["ceiling"], c)
        # air vent slots down the middle
        for k in BAYS:
            box(f"vent{k}", k * PITCH - 0.5, k * PITCH + 0.5, -0.06, 0.06, CEIL - 0.004, CEIL, M["trim"], c)

    def _racks(self):
        M, c = self.M, self.c
        for side in (-1, 1):
            y0, y1 = sorted((side * W_IN, side * 1.06))
            box(f"rack_glass{side}", -LENGTH, LENGTH, y0, y1, 1.915, 1.925, M["frost"], c)
            bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.013, depth=2 * LENGTH, location=(0, side * 1.06, 1.93),
                                                rotation=(0, math.pi / 2, 0))
            rail = bpy.context.object
            for cc in rail.users_collection: cc.objects.unlink(rail)
            link(rail, c); rail.name = f"rack_rail{side}"; rail.data.materials.append(M["alu"])
            for p in rail.data.polygons: p.use_smooth = True
            for k in list(BAYS) + [BAYS[-1] + 1]:
                x = (k - 0.5) * PITCH
                profile_xz(f"bracket{side}{k}", [(x - 0.004, 1.90), (x + 0.004, 1.90), (x + 0.004, 1.96), (x - 0.004, 1.96)],
                           *sorted((side * W_IN, side * 1.07)), M["alu"], c, bevel=0.002)

    def _seat_unit(self):
        """Double seat facing +X, centred on y = 0 (seats at y = +-0.235). Returns a collection to instance."""
        M = self.M
        uc = bpy.data.collections.new("seat_unit")
        for sy in (-0.235, 0.235):
            y0, y1 = sy - 0.215, sy + 0.215
            soft_box("cushion", -0.24, 0.24, y0, y1, 0.40, 0.49, M["seat"], uc, 0.035, 2)
            back = [(-0.22, 0.47), (-0.23, 0.62), (-0.245, 0.78), (-0.27, 0.95), (-0.30, 1.10), (-0.315, 1.22),
                    (-0.33, 1.25), (-0.40, 1.24), (-0.39, 1.10), (-0.37, 0.90), (-0.35, 0.70), (-0.34, 0.47)]
            profile_xz("back", back, y0, y1, M["seat"], uc, bevel=0.03, seg=3, subd=2, angle=30)
            shell = [(-0.345, 0.42), (-0.335, 0.80), (-0.37, 1.00), (-0.395, 1.20), (-0.40, 1.27), (-0.425, 1.27),
                     (-0.43, 1.05), (-0.41, 0.70), (-0.385, 0.42)]
            profile_xz("shell", shell, y0 - 0.012, y1 + 0.012, M["shell"], uc, bevel=0.012, seg=3, subd=1, angle=30)
            # antimacassar draped over the headrest
            cov = [(-0.292, 1.04), (-0.312, 1.17), (-0.322, 1.235), (-0.345, 1.257), (-0.395, 1.25), (-0.40, 1.235),
                   (-0.392, 1.235), (-0.34, 1.243), (-0.31, 1.225), (-0.302, 1.17), (-0.282, 1.04)]
            profile_xz("cover", cov, y0 + 0.03, y1 - 0.03, M["cover"], uc, bevel=0.003, seg=2, subd=1)
        # armrest on the aisle side, grab handle on the shell
        soft_box("armrest", -0.30, 0.16, 0.455, 0.505, 0.60, 0.645, M["shell"], uc, 0.012, 1)
        profile_xz("arm_post", [(-0.30, 0.42), (-0.24, 0.42), (-0.24, 0.62), (-0.30, 0.62)], 0.455, 0.505, M["shell"], uc, bevel=0.008)
        cu = bpy.data.curves.new("handle", "CURVE"); cu.dimensions = "3D"; cu.bevel_depth = 0.0075; cu.bevel_resolution = 4
        sp = cu.splines.new("BEZIER"); sp.bezier_points.add(2)
        for bp, co in zip(sp.bezier_points, ((-0.42, 0.43, 1.215), (-0.455, 0.40, 1.28), (-0.425, 0.35, 1.275))):
            bp.co = co; bp.handle_left_type = bp.handle_right_type = "AUTO"
        cu.materials.append(M["steel"])
        link(bpy.data.objects.new("grab", cu), uc)
        # frame foot
        box("seat_frame", -0.20, 0.10, -0.40, 0.40, 0.10, 0.40, M["trim"], uc, 0.01)
        return uc

    def _seats(self):
        uc = self._seat_unit()
        self.seat_unit = uc
        for side in (-1, 1):
            for k in BAYS:
                cx, cy = k * PITCH, side * 0.90
                for dx, rot in ((-0.72, 0.0), (0.72, math.pi)):
                    e = link(bpy.data.objects.new(f"seats{side}_{k}_{'a' if dx < 0 else 'b'}", None), self.c)
                    e.instance_type = "COLLECTION"; e.instance_collection = uc
                    e.location = (cx + dx, cy, 0); e.rotation_euler = (0, 0, rot)
                    e.scale.y = (-side) * (1 if rot == 0.0 else -1)        # armrest on the aisle side

    def _tables(self):
        M, c = self.M, self.c
        top = None
        for side in (-1, 1):
            for k in BAYS:
                cx = k * PITCH
                y0, y1 = sorted((side * 1.36, side * 0.44))
                cy = (y0 + y1) / 2
                if top is None:
                    top = slab("table_top", rounded_rect(0.72, 0.92, 0.035, 8), TABLE_Z - 0.016, TABLE_Z, M["table"], c, bevel=0.003)
                    edge = slab("table_edge", rounded_rect(0.724, 0.924, 0.036, 8), TABLE_Z - 0.026, TABLE_Z - 0.004, M["alu"], c, bevel=0.002)
                    leg = slab("table_leg", rounded_rect(0.06, 0.06, 0.029, 6), 0.0, TABLE_Z - 0.026, M["steel"], c)
                    proto = (top, edge, leg)
                for ob in proto:
                    inst = ob if (side, k) == (-1, BAYS[0]) else link(ob.copy(), c)
                    inst.location = (cx, cy if ob is not proto[2] else side * 0.56, 0)

    def _ends(self):
        M, c = self.M, self.c
        for end in (-1, 1):
            x0, x1 = sorted((end * LENGTH, end * (LENGTH + 0.08)))
            box(f"end_l{end}", x0, x1, -W_IN, -0.48, 0, CEIL + 0.04, M["wall"], c)
            box(f"end_r{end}", x0, x1, 0.48, W_IN, 0, CEIL + 0.04, M["wall"], c)
            box(f"end_top{end}", x0, x1, -0.48, 0.48, 2.02, CEIL + 0.04, M["wall"], c)
            # door: steel frame + glass
            dx = end * (LENGTH + 0.04)
            for y0, y1 in ((-0.48, -0.42), (0.42, 0.48)):
                box(f"door_jamb{end}{y0}", dx - 0.03, dx + 0.03, y0, y1, 0, 2.02, M["steel"], c, 0.004)
            box(f"door{end}", dx - 0.012, dx + 0.012, -0.42, 0.42, 0, 2.0, M["steel"], c, 0.004)
            dg = bpy.data.objects.new(f"door_glass{end}", bpy.data.meshes.new("dg"))
            dg.data.from_pydata([(dx - end * 0.013, -0.3, 0.95), (dx - end * 0.013, 0.3, 0.95), (dx - end * 0.013, 0.3, 1.85),
                                 (dx - end * 0.013, -0.3, 1.85)], [], [(0, 1, 2, 3) if end > 0 else (3, 2, 1, 0)])
            dg.data.materials.append(M["black"]); link(dg, c)
            # destination display above the door
            box(f"display{end}", dx - end * 0.05, dx - end * 0.02, -0.36, 0.36, 2.06, 2.16, M["black"], c, 0.004)
            cu = bpy.data.curves.new("disp", "FONT"); cu.body = "Night service  ·  Wi-Fi unavailable in tunnels"
            cu.font = bpy.data.fonts.load(FONT_SF, check_existing=True); cu.size = 0.032; cu.align_x = "CENTER"; cu.align_y = "CENTER"
            cu.materials.append(M["display"])
            t = link(bpy.data.objects.new(f"display_text{end}", cu), c)
            t.location = (dx - end * 0.052, 0, 2.11); t.rotation_euler = (math.pi / 2, 0, -end * math.pi / 2)

    def _lighting(self):
        self.ceiling_lights = []
        for side in (-1, 1):
            bpy.ops.object.light_add(type="AREA", location=(0, side * 0.94, CEIL - 0.03))
            l = bpy.context.object
            for cc in l.users_collection: cc.objects.unlink(l)
            link(l, self.lights)
            l.name = f"ceil_light{side}"
            l.data.shape = "RECTANGLE"; l.data.size = 2 * LENGTH; l.data.size_y = 0.08
            l.data.energy = 60; l.data.color = (1.0, 0.95, 0.88)
            l.visible_camera = False; l.visible_glossy = False
            self.ceiling_lights.append(l)

    def set_lights(self, level):
        """level 1 = normal night lighting, 0 = off."""
        for l in self.ceiling_lights: l.data.energy = 60 * level
        self.M["led"].node_tree.nodes["Emission"].inputs["Strength"].default_value = 6.0 * level
