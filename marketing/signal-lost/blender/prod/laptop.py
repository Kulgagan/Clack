"""Generic thin aluminium laptop (no third-party branding), built to real dimensions.

Local frame (before placement): origin at the centre of the base underside,
+X toward the hinge (away from the user), +Y to the user's left, +Z up.
"""
import bpy, bmesh, math
from mathutils import Vector, Matrix, Euler
from .common import (coll, link, rounded_rect, slab, quad, principled, emission, FONT_SF)

W, D, H = 0.3045, 0.2150, 0.0113        # base width (Y), depth (X), thickness
R = 0.0095                               # plan corner radius
LID_D, LID_T = 0.2125, 0.0048
PITCH, KEY = 0.0186, 0.0158


def materials():
    alu = principled("laptop_alu", (0.56, 0.57, 0.59), 0.30, metal=1.0)
    nt = alu.node_tree; N = nt.nodes; L = nt.links; p = N["Principled BSDF"]
    # micro roughness variation + faint smudges on the palm rest
    tc = N.new("ShaderNodeTexCoord")
    n1 = N.new("ShaderNodeTexNoise"); n1.inputs["Scale"].default_value = 180; n1.inputs["Detail"].default_value = 4
    n2 = N.new("ShaderNodeTexNoise"); n2.inputs["Scale"].default_value = 5; n2.inputs["Detail"].default_value = 1
    L.new(tc.outputs["Object"], n1.inputs["Vector"]); L.new(tc.outputs["Object"], n2.inputs["Vector"])
    smudge = N.new("ShaderNodeMapRange")
    smudge.inputs["From Min"].default_value = 0.4; smudge.inputs["From Max"].default_value = 0.8
    smudge.inputs["To Min"].default_value = 0.0; smudge.inputs["To Max"].default_value = 0.05
    L.new(n2.outputs["Fac"], smudge.inputs["Value"])
    base = N.new("ShaderNodeMapRange"); base.inputs["To Min"].default_value = 0.29; base.inputs["To Max"].default_value = 0.33
    L.new(n1.outputs["Fac"], base.inputs["Value"])
    add = N.new("ShaderNodeMath"); add.operation = "ADD"
    L.new(base.outputs["Result"], add.inputs[0]); L.new(smudge.outputs["Result"], add.inputs[1])
    L.new(add.outputs["Value"], p.inputs["Roughness"])
    return {
        "alu": alu,
        "alu_dark": principled("laptop_hinge", (0.10, 0.10, 0.11), 0.35, metal=1.0),
        "well": principled("kb_well", (0.006, 0.006, 0.007), 0.55),
        "key": principled("keycap", (0.009, 0.009, 0.010), 0.55, spec=0.3, coat=0.05),
        "legend": emission("legend", (0.92, 0.95, 1.0), 1.4),
        "bleed": emission("kb_bleed", (0.85, 0.9, 1.0), 0.35),
        "trackpad": principled("trackpad", (0.50, 0.51, 0.53), 0.22, metal=0.85),
        "gap": principled("gap", (0.01, 0.01, 0.01), 0.6),
        "glass": principled("display_glass", (0.0, 0.0, 0.0), 0.03, spec=0.5),
        "rubber": principled("rubber", (0.02, 0.02, 0.02), 0.8),
    }


class Laptop:
    def __init__(self, screen_mat, location=(0, 0, 0), rot_z=0.0, open_deg=112.0, name="laptop"):
        self.c = coll(name)
        self.M = materials()
        self.root = link(bpy.data.objects.new(name + "_root", None), self.c)
        self.root.location = location
        self.root.rotation_euler = (0, 0, rot_z)
        self.keys = {}
        self._parts = []
        self._build(screen_mat, open_deg)

    def _own(self, ob):
        ob.parent = self.root
        self._parts.append(ob)
        return ob

    def _build(self, screen_mat, open_deg):
        M, c = self.M, self.c
        # ---- base: rounded slab with soft edges
        self._own(slab("lap_base", rounded_rect(D, W, R, 14), 0.0, H, M["alu"], c, bevel=0.0016, bevel_seg=6))
        # keyboard well (flush black plate) + backlight bleed under the caps
        kb_w, kb_d = 14 * PITCH + 0.004, 6 * PITCH - 0.004
        self.kb_cx = D / 2 - 0.0165 - kb_d / 2
        self._own(slab("kb_well", rounded_rect(kb_d, kb_w, 0.003, 6, self.kb_cx, 0), H - 0.00005, H + 0.00002, M["well"], c, smooth=False))
        self._own(slab("kb_bleed", rounded_rect(kb_d - 0.002, kb_w - 0.002, 0.002, 4, self.kb_cx, 0), H + 0.00003, H + 0.00004, M["bleed"], c, smooth=False))
        # trackpad + hairline gap
        tp_d, tp_w = 0.082, 0.130
        tp_cx = -D / 2 + 0.011 + tp_d / 2
        self._own(slab("tp_gap", rounded_rect(tp_d + 0.0008, tp_w + 0.0008, 0.0062, 8, tp_cx, 0), H - 0.0004, H + 0.00001, M["gap"], c, smooth=False))
        self._own(slab("trackpad", rounded_rect(tp_d, tp_w, 0.0058, 8, tp_cx, 0), H - 0.0003, H + 0.00003, M["trackpad"], c, bevel=0.0003, bevel_seg=2))
        # rubber feet
        for sx in (-1, 1):
            for sy in (-1, 1):
                bpy.ops.mesh.primitive_cylinder_add(radius=0.0045, depth=0.0012, location=(sx * (D / 2 - 0.02), sy * (W / 2 - 0.025), -0.0004))
                f = bpy.context.object
                for cc in f.users_collection: cc.objects.unlink(f)
                link(f, c); f.data.materials.append(M["rubber"]); self._own(f)
        self._keyboard()
        # ---- lid (pivot at the hinge line)
        self.hinge = link(bpy.data.objects.new("lap_hinge", None), c)
        self.hinge.parent = self.root
        self.hinge.location = (D / 2 - 0.0025, 0, H + 0.0004)
        self.hinge.rotation_euler = (0, math.radians(open_deg - 90), 0)
        lid = slab("lap_lid", rounded_rect(W, LID_D, R, 14, 0, LID_D / 2 + 0.002), -LID_T, 0.0, M["alu"], c,
                   bevel=0.0012, bevel_seg=5, plane="YZ")
        lid.parent = self.hinge
        glass = slab("lap_glass", rounded_rect(W - 0.0016, LID_D - 0.0016, R - 0.0008, 12, 0, LID_D / 2 + 0.002),
                     -LID_T - 0.00025, -LID_T + 0.0001, M["glass"], c, plane="YZ", smooth=False)
        glass.parent = self.hinge
        sw = 0.2856; sh = sw * 10 / 16
        self.screen_center_local = Vector((-LID_T - 0.0003, 0, LID_D / 2 + 0.0055))
        self.screen = quad("lap_screen", self.screen_center_local, (0, -1, 0), (0, 0, 1), sw, sh, screen_mat, c)
        self.screen.parent = self.hinge
        self.screen_size = (sw, sh)
        bpy.ops.mesh.primitive_cylinder_add(radius=0.0032, depth=W - 0.05, location=(0, 0, 0), rotation=(math.pi / 2, 0, 0))
        hc = bpy.context.object
        for cc in hc.users_collection: cc.objects.unlink(hc)
        link(hc, c); hc.data.materials.append(M["alu_dark"]); hc.parent = self.root
        hc.location = (D / 2 - 0.0035, 0, H - 0.0008)
        # screen glow (the panel lights hands, keys and table)
        ld = bpy.data.lights.new("screen_glow", "AREA")
        ld.shape = "RECTANGLE"; ld.size = sw; ld.size_y = sh; ld.energy = 5.0
        ld.color = (0.96, 0.93, 0.88)
        self.glow = link(bpy.data.objects.new("screen_glow", ld), c)
        self.glow.parent = self.hinge
        self.glow.location = self.screen_center_local + Vector((-0.004, 0, 0))
        self.glow.rotation_euler = Euler((0, math.radians(90), 0))   # area emits along -Z -> lid -X
        self.glow.visible_camera = False
        self.glow.visible_glossy = False

    # ---------------------------------------------------------------- keyboard
    def _keycap_mesh(self, w, d):
        key = (round(w, 5), round(d, 5))
        cache = getattr(self, "_capcache", {})
        self._capcache = cache
        if key in cache: return cache[key]
        bm = bmesh.new()
        pts = rounded_rect(d, w, 0.0019, 6)
        vs = [bm.verts.new((a, b, 0)) for a, b in pts]
        f = bm.faces.new(vs)
        ext = bmesh.ops.extrude_face_region(bm, geom=[f])
        bmesh.ops.translate(bm, verts=[e for e in ext["geom"] if isinstance(e, bmesh.types.BMVert)], vec=(0, 0, 0.0009))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        me = bpy.data.meshes.new(f"cap_{key}")
        bm.to_mesh(me); bm.free()
        me.materials.append(self.M["key"])
        for p in me.polygons: p.use_smooth = True
        cache[key] = me
        return me

    def _key(self, name, cx, cy, w, d, legends=(), press=0.0):
        ob = bpy.data.objects.new("key_" + name, self._keycap_mesh(w, d))
        link(ob, self.c)
        ob.location = (cx, cy, H + 0.00025 - press)
        b = ob.modifiers.new("bevel", "BEVEL"); b.width = 0.00032; b.segments = 3; b.limit_method = "ANGLE"
        self._own(ob)
        self.keys[name] = dict(ob=ob, cx=cx, cy=cy, w=w, d=d)
        for text, size, (ox, oy) in legends:
            cu = bpy.data.curves.new("lg", "FONT")
            cu.body = text; cu.font = self.font; cu.size = size
            cu.align_x = "CENTER"; cu.align_y = "CENTER"
            cu.materials.append(self.M["legend"])
            lg = link(bpy.data.objects.new("lg_" + name, cu), self.c)
            lg.parent = ob
            lg.location = (ox, -oy, 0.00092)
            lg.rotation_euler = (0, 0, -math.pi / 2)
        return ob

    def _keyboard(self):
        self.font = bpy.data.fonts.load(FONT_SF, check_existing=True)
        left = 7 * PITCH
        row_back = self.kb_cx + 3 * PITCH - 0.002
        for j in range(14):
            self._key(f"f{j}", row_back - 0.0045, left - (j + 0.5) * PITCH, KEY, 0.0088)
        rows = [list("`1234567890-=") + ["delete"], ["tab"] + list("QWERTYUIOP[]") + ["\\"],
                ["caps"] + list("ASDFGHJKL;'") + ["return"], ["shift"] + list("ZXCVBNM,./") + ["shift_r"]]
        wide = {"delete": 1.5, "tab": 1.5, "caps": 1.8, "return": 1.7, "shift": 2.3, "shift_r": 2.3}
        words = {"delete": "delete", "tab": "tab", "caps": "caps lock", "return": "return", "shift": "shift", "shift_r": "shift"}
        for ri, row in enumerate(rows):
            cx = row_back - 0.0128 - ri * PITCH
            units = [wide.get(k, 1.0) for k in row]
            sc = 14.0 / sum(units)
            y = left
            for k, u in zip(row, units):
                wu = u * sc * PITCH
                if len(k) == 1:
                    lab = [(k, 0.0047, (0.0, 0.0))]
                else:
                    side = -1 if k in ("tab", "caps", "shift") else 1
                    lab = [(words[k], 0.0021, (-0.0042, side * (wu / 2 - 0.0055 - len(words[k]) * 0.0006)))]
                self._key(f"r{ri}_{k}", cx, y - wu / 2, wu - (PITCH - KEY), KEY, lab)
                y -= wu
        self.bottom_x = row_back - 0.0128 - 4 * PITCH
        self.build_bottom_row(())

    def build_bottom_row(self, pressed=()):
        for n in ("fn", "ctrl", "opt", "cmd", "space", "cmd_r", "opt_r", "arrows"):
            if n in self.keys:
                for ch in list(self.keys[n]["ob"].children): bpy.data.objects.remove(ch)
                bpy.data.objects.remove(self.keys[n]["ob"]); del self.keys[n]
        bottom = [("fn", 1.0, [("fn", 0.0028, (0.0038, -0.0038)), ("\U0001F310", 0.0001, (0, 0))]),
                  ("ctrl", 1.0, [("⌃", 0.0046, (0.0040, -0.0042)), ("control", 0.0020, (-0.0043, -0.0010))]),
                  ("opt", 1.0, [("⌥", 0.0042, (0.0040, -0.0042)), ("option", 0.0020, (-0.0043, -0.0013))]),
                  ("cmd", 1.25, [("⌘", 0.0042, (0.0040, -0.0060)), ("command", 0.0020, (-0.0043, -0.0028))]),
                  ("space", 5.5, []),
                  ("cmd_r", 1.25, [("⌘", 0.0042, (0.0040, 0.0060)), ("command", 0.0020, (-0.0043, 0.0028))]),
                  ("opt_r", 1.0, [("⌥", 0.0042, (0.0040, 0.0042)), ("option", 0.0020, (-0.0043, 0.0013))]),
                  ("arrows", 3.0, [])]
        y = 7 * PITCH
        sc = 14.0 / sum(u for _, u, _ in bottom)
        for name, u, lab in bottom:
            wu = u * sc * PITCH
            lab = [l for l in lab if l[1] > 0.001]
            self._key(name, self.bottom_x, y - wu / 2, wu - (PITCH - KEY), KEY, lab, press=0.0)
            y -= wu

    def set_press(self, name, amount):
        """Animate-able: depress a key by amount (m), via its object z."""
        k = self.keys[name]
        k["ob"].location.z = H + 0.00025 - amount

    def key_world(self, name, dx=0.0, dy=0.0, dz=0.0):
        k = self.keys[name]
        bpy.context.view_layer.update()
        return self.root.matrix_world @ Vector((k["cx"] + dx, k["cy"] + dy, H + 0.00025 + 0.0009 + dz))

    def screen_world(self):
        bpy.context.view_layer.update()
        return self.screen.matrix_world.translation.copy()
