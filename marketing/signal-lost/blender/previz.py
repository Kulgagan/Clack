"""Signal Lost: previz scene builder and shot renderer.

Run:  /opt/blender/bin/python previz.py [shot ...] [--samples N] [--res WxH] [--out DIR]
Builds a night-train carriage, a generic laptop showing Clack, hands, rain on glass,
city bokeh, then renders the storyboard shots (default: all).
"""
import bpy, bmesh, math, random, sys, os, argparse, addon_utils
from mathutils import Vector, Matrix, Quaternion, Euler

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
SCREENS = os.path.join(ROOT, "screens")
FONT_SF = os.path.abspath(os.path.join(ROOT, "..", "launch-video", "assets", "fonts", "SFNS.ttf"))

ap = argparse.ArgumentParser()
ap.add_argument("shots", nargs="*")
ap.add_argument("--samples", type=int, default=32)
ap.add_argument("--res", default="1280x536")
ap.add_argument("--out", default=os.path.join(ROOT, "storyboard", "panels"))
ap.add_argument("--save", action="store_true", help="save the .blend next to this script")
args = ap.parse_args([a for a in sys.argv[1:]])

addon_utils.enable("cycles", default_set=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
rng = random.Random(7)
import time as _t
_T0=[_t.time()]
def T(l):
    print(f'T {l} {_t.time()-_T0[0]:.1f}s', flush=True); _T0[0]=_t.time()

T("materials")
# ---------------------------------------------------------------- materials
def mat(name, color=(0.8, 0.8, 0.8), rough=0.5, metal=0.0, emit=None, emit_strength=0.0,
        sss=0.0, transmission=0.0, ior=1.45, sheen=0.0, coat=0.0):
    m = bpy.data.materials.new(name)
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    p.inputs["IOR"].default_value = ior
    p.inputs["Transmission Weight"].default_value = transmission
    p.inputs["Subsurface Weight"].default_value = sss
    p.inputs["Sheen Weight"].default_value = sheen
    p.inputs["Coat Weight"].default_value = coat
    if sss:
        p.inputs["Subsurface Radius"].default_value = (1.0, 0.45, 0.25)
        p.inputs["Subsurface Scale"].default_value = 0.004
    if emit:
        p.inputs["Emission Color"].default_value = (*emit, 1)
        p.inputs["Emission Strength"].default_value = emit_strength
    return m

def emission_mat(name, color, strength):
    m = bpy.data.materials.new(name)
    nt = m.node_tree
    nt.nodes.clear()
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    e = nt.nodes.new("ShaderNodeEmission")
    e.inputs["Color"].default_value = (*color, 1)
    e.inputs["Strength"].default_value = strength
    nt.links.new(e.outputs[0], o.inputs[0])
    return m

def window_glass_mat():
    """Thin window pane: transparent with a fresnel reflection (night mirror)."""
    m = bpy.data.materials.new("window_glass")
    nt = m.node_tree
    nt.nodes.clear()
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    t = nt.nodes.new("ShaderNodeBsdfTransparent")
    t.inputs[0].default_value = (0.92, 0.96, 0.97, 1)
    g = nt.nodes.new("ShaderNodeBsdfGlossy")
    g.inputs["Roughness"].default_value = 0.02
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.18
    mx = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(lw.outputs["Fresnel"], mx.inputs[0])
    nt.links.new(t.outputs[0], mx.inputs[1])
    nt.links.new(g.outputs[0], mx.inputs[2])
    nt.links.new(mx.outputs[0], o.inputs[0])
    return m

def screen_mat(name, image_path, strength=2.2):
    m = bpy.data.materials.new(name)
    nt = m.node_tree
    nt.nodes.clear()
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(image_path)
    e = nt.nodes.new("ShaderNodeEmission")
    e.inputs["Strength"].default_value = strength
    g = nt.nodes.new("ShaderNodeBsdfGlossy")
    g.inputs["Roughness"].default_value = 0.08
    g.inputs["Color"].default_value = (0.04, 0.04, 0.04, 1)
    add = nt.nodes.new("ShaderNodeAddShader")
    nt.links.new(tex.outputs["Color"], e.inputs["Color"])
    nt.links.new(e.outputs[0], add.inputs[0])
    nt.links.new(g.outputs[0], add.inputs[1])
    nt.links.new(add.outputs[0], o.inputs[0])
    m["tex_node"] = tex.name
    return m

def _spec(m, lvl):
    m.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = lvl
M = {
    "wall": mat("wall", (0.20, 0.21, 0.22), 0.5),
    "frame": mat("frame", (0.18, 0.18, 0.19), 0.4),
    "ceiling": mat("ceiling", (0.35, 0.35, 0.36), 0.6),
    "floor": mat("floor", (0.035, 0.037, 0.045), 0.95),
    "seat": mat("seat", (0.035, 0.06, 0.09), 0.85),
    "headrest": mat("headrest", (0.12, 0.12, 0.13), 0.8),
    "table": mat("table", (0.075, 0.07, 0.065), 0.28, coat=0.3),
    "alu": mat("alu", (0.78, 0.79, 0.81), 0.32, metal=1.0),
    "key": mat("key", (0.010, 0.010, 0.011), 0.62),
    "legend": emission_mat("legend", (0.95, 0.97, 1.0), 2.2),
    "bezel": mat("bezel", (0.005, 0.005, 0.006), 0.15),
    "trackpad": mat("trackpad", (0.70, 0.71, 0.73), 0.22, metal=1.0),
    "skin": mat("skin", (0.50, 0.30, 0.20), 0.42, sss=0.2),
    "sleeve": mat("sleeve", (0.06, 0.065, 0.07), 0.9),
    "cup": mat("cup", (0.55, 0.38, 0.22), 0.8),
    "cup_sleeve": mat("cup_sleeve", (0.30, 0.20, 0.12), 0.9),
    "lid": mat("lid", (0.88, 0.87, 0.85), 0.35),
    "notebook": mat("notebook", (0.10, 0.12, 0.16), 0.7),
    "rain": mat("rain", (1, 1, 1), 0.0, transmission=1.0, ior=1.333),
    "glass": window_glass_mat(),
    "strip": emission_mat("strip", (0.85, 0.92, 1.0), 6.0),
    "tunnel": mat("tunnel", (0.03, 0.03, 0.03), 0.9),
}
_spec(M["key"], 0.25); _spec(M["skin"], 0.35)
M["skin"].node_tree.nodes["Principled BSDF"].inputs["Subsurface Scale"].default_value = 0.0025
SCREEN_MATS = {k: screen_mat("screen_" + k, os.path.join(SCREENS, f"screen-{k}.png"))
               for k in ("diagram", "offline", "point", "dictate")}

# ---------------------------------------------------------------- helpers
def link(obj, coll=None):
    (coll or scene.collection).objects.link(obj)
    return obj

def new_coll(name):
    c = bpy.data.collections.new(name)
    scene.collection.children.link(c)
    return c

def box(name, xmin, xmax, ymin, ymax, zmin, zmax, material, bevel=0.0, coll=None, segs=3):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x = (xmin + xmax) / 2 + v.co.x * (xmax - xmin)
        v.co.y = (ymin + ymax) / 2 + v.co.y * (ymax - ymin)
        v.co.z = (zmin + zmax) / 2 + v.co.z * (zmax - zmin)
    bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new(name, me)
    me.materials.append(material)
    if bevel:
        b = ob.modifiers.new("bevel", "BEVEL")
        b.width = bevel; b.segments = segs; b.limit_method = "NONE"
        ob.modifiers.new("wn", "WEIGHTED_NORMAL")
        for p in me.polygons: p.use_smooth = True
    return link(ob, coll)

def quad(name, center, u, v, w, h, material, coll=None):
    """A UV-mapped quad; normal = u x v."""
    center, u, v = Vector(center), Vector(u).normalized(), Vector(v).normalized()
    me = bpy.data.meshes.new(name)
    pts = [center - u * w / 2 - v * h / 2, center + u * w / 2 - v * h / 2,
           center + u * w / 2 + v * h / 2, center - u * w / 2 + v * h / 2]
    me.from_pydata(pts, [], [(0, 1, 2, 3)])
    uv = me.uv_layers.new()
    for i, c in enumerate([(0, 0), (1, 0), (1, 1), (0, 1)]):
        uv.data[i].uv = c
    me.materials.append(material)
    return link(bpy.data.objects.new(name, me), coll)

def look_at(obj, target):
    d = Vector(target) - obj.location
    obj.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()

T("carriage")
# ---------------------------------------------------------------- carriage
car = new_coll("carriage")
W_IN, Z_SILL, Z_HEAD, WIN_W, PITCH = 1.40, 0.86, 1.72, 1.15, 2.0
box("floor", -9, 9, -1.5, 1.5, -0.05, 0, M["floor"], coll=car)
box("ceiling", -9, 9, -1.5, 1.5, 2.30, 2.35, M["ceiling"], coll=car)
for side in (-1, 1):
    y0, y1 = sorted((side * W_IN, side * (W_IN + 0.06)))
    box(f"wall_low_{side}", -9, 9, y0, y1, 0, Z_SILL, M["wall"], coll=car)
    box(f"wall_high_{side}", -9, 9, y0, y1, Z_HEAD, 2.30, M["wall"], coll=car)
    for k in range(-5, 5):
        xa, xb = k * PITCH + WIN_W / 2, (k + 1) * PITCH - WIN_W / 2
        box(f"pillar_{side}_{k}", xa, xb, y0, y1, Z_SILL, Z_HEAD, M["wall"], coll=car)
    for k in range(-4, 5):
        cx = k * PITCH
        fy0, fy1 = sorted((side * (W_IN - 0.02), side * (W_IN + 0.01)))
        box(f"frm_t_{side}_{k}", cx - WIN_W / 2, cx + WIN_W / 2, fy0, fy1, Z_HEAD - 0.03, Z_HEAD, M["frame"], 0.008, car)
        box(f"frm_b_{side}_{k}", cx - WIN_W / 2, cx + WIN_W / 2, fy0, fy1, Z_SILL, Z_SILL + 0.03, M["frame"], 0.008, car)
        box(f"frm_l_{side}_{k}", cx - WIN_W / 2, cx - WIN_W / 2 + 0.03, fy0, fy1, Z_SILL, Z_HEAD, M["frame"], 0.008, car)
        box(f"frm_r_{side}_{k}", cx + WIN_W / 2 - 0.03, cx + WIN_W / 2, fy0, fy1, Z_SILL, Z_HEAD, M["frame"], 0.008, car)
        gy = side * (W_IN + 0.055)
        quad(f"glass_{side}_{k}", (cx, gy, (Z_SILL + Z_HEAD) / 2), (1, 0, 0), (0, 0, 1),
             WIN_W, Z_HEAD - Z_SILL, M["glass"], car)
    # luggage rack lip
    box(f"rack_{side}", -9, 9, *sorted((side * 1.0, side * W_IN)), 1.92, 1.95, M["frame"], 0.01, car)

lights = new_coll("interior_lights")
for y in (-0.55, 0.55):
    box(f"strip_{y}", -9, 9, y - 0.05, y + 0.05, 2.27, 2.30, M["strip"], coll=lights)

def seat(cx, cy, facing, coll):
    """facing=+1 faces +X (back toward -X)."""
    d = facing
    box("cush", cx - 0.24, cx + 0.24, cy - 0.23, cy + 0.23, 0.40, 0.52, M["seat"], 0.04, coll)
    bx = cx - d * 0.26
    box("back", bx - 0.07, bx + 0.07, cy - 0.23, cy + 0.23, 0.45, 1.22, M["seat"], 0.05, coll)
    box("head", bx - 0.075, bx + 0.075, cy - 0.20, cy + 0.20, 1.05, 1.24, M["headrest"], 0.04, coll)

furn = new_coll("furniture")
for side in (-1, 1):
    for k in range(-4, 5):
        cx = k * PITCH
        for cy in (side * 1.12, side * 0.64):
            seat(cx - 0.72, cy, +1, furn)
            seat(cx + 0.72, cy, -1, furn)
        ty0, ty1 = sorted((side * 1.38, side * 0.44))
        box(f"table_{side}_{k}", cx - 0.36, cx + 0.36, ty0, ty1, 0.715, 0.74, M["table"], 0.008, furn)
        box(f"leg_{side}_{k}", cx - 0.03, cx + 0.03, side * 0.98 - 0.03, side * 0.98 + 0.03, 0, 0.715, M["frame"], 0.01, furn)

T("outside world")
# ---------------------------------------------------------------- outside world
city = new_coll("city")
sph = bpy.data.meshes.new("bulb")
bm = bmesh.new(); bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=6, radius=1); bm.to_mesh(sph); bm.free()
palette = [((1.0, 0.55, 0.18), 1.0), ((1.0, 0.85, 0.65), 0.8), ((0.65, 0.82, 1.0), 0.5),
           ((1.0, 0.25, 0.15), 0.25), ((0.4, 1.0, 0.8), 0.1)]
bulb_mats = [emission_mat(f"bulb_{i}", c, 30) for i, (c, _) in enumerate(palette)]
sph.materials.append(bulb_mats[0])
weights = [w for _, w in palette]
for i in range(300):
    m = rng.choices(bulb_mats, weights=weights)[0]
    dist = rng.uniform(25, 160)
    ob = link(bpy.data.objects.new("bulb", sph), city)
    ob.location = (rng.uniform(-70, 70), -dist, rng.uniform(-6, 2) + dist * rng.uniform(-0.05, 0.25))
    s = rng.uniform(0.05, 0.16) * (dist / 40) ** 0.6
    ob.scale = (s, s, s)  # some smeared by motion
    ob.material_slots[0].link = "OBJECT"
    ob.material_slots[0].material = m
# near passing streaks (trackside lamps)
streak_m = emission_mat("streak", (1.0, 0.6, 0.25), 25)
for i in range(8):
    ob = bpy.data.objects.new("streak", sph)
    ob.location = (rng.uniform(-40, 40), rng.uniform(-14, -24), rng.uniform(0.5, 4.0))
    ob.scale = (rng.uniform(1.5, 3), 0.015, 0.015)
    link(ob, city)
    ob.material_slots[0].link = "OBJECT"
    ob.material_slots[0].material = streak_m

tunnel = new_coll("tunnel")
box("tunnel_wall", -40, 40, -3.6, -3.4, -3, 6, M["tunnel"], coll=tunnel)
box("tunnel_wall_r", -40, 40, 3.4, 3.6, -3, 6, M["tunnel"], coll=tunnel)

T("city")
# rain on the hero window (outside face)
rain = new_coll("rain")
import numpy as np
tb = bmesh.new(); bmesh.ops.create_uvsphere(tb, u_segments=14, v_segments=8, radius=1)
tv = np.array([v.co[:] for v in tb.verts]); tf = [[v.index for v in f.verts] for f in tb.faces]; tb.free()
gy = -(W_IN + 0.06)
allv, allf = [], []
for i in range(1100):
    r = rng.uniform(0.0012, 0.0055) if rng.random() > 0.08 else rng.uniform(0.006, 0.009)
    x = rng.uniform(-WIN_W / 2 + 0.03, WIN_W / 2 - 0.03)
    z = rng.uniform(Z_SILL + 0.03, Z_HEAD - 0.03)
    stretch = rng.uniform(2.5, 7) if rng.random() < 0.18 else 1.0
    mtx = np.array(Matrix.Translation((x, gy - r * 0.18, z)) @
           Matrix.Rotation(rng.uniform(-0.25, 0.1), 4, "Y") @
           Matrix.Diagonal((r * stretch, r * 0.42, r, 1)))
    off = len(tv) * i
    allv.append(tv @ mtx[:3, :3].T + mtx[:3, 3])
    allf.extend([[j + off for j in f] for f in tf])
me = bpy.data.meshes.new("drops")
me.from_pydata(np.concatenate(allv).tolist(), [], allf)
for p in me.polygons: p.use_smooth = True
me.materials.append(M["rain"])
link(bpy.data.objects.new("drops", me), rain)

T("laptop")
# ---------------------------------------------------------------- laptop
LX, LY, TZ = -0.15, -0.95, 0.74
BW, BD, BH = 0.304, 0.215, 0.0145
lap = new_coll("laptop")
box("base", LX - BD / 2, LX + BD / 2, LY - BW / 2, LY + BW / 2, TZ, TZ + BH, M["alu"], 0.004, lap, segs=4)
TOP = TZ + BH
# trackpad
box("trackpad", LX - BD / 2 + 0.012, LX - BD / 2 + 0.012 + 0.08, LY - 0.065, LY + 0.065, TOP - 0.0004, TOP + 0.0001, M["trackpad"], 0.002, lap)

keys = new_coll("keys")
font = bpy.data.fonts.load(FONT_SF)
PITCH_K, KEY = 0.0186, 0.0164
hinge_x = LX + BD / 2
row_x0 = hinge_x - 0.016          # back of keyboard (function row)
KEYMAP = {}                         # name -> (cx, cy, w, d)

def add_key(name, cx, cy, w, d, legends=(), press=0.0):
    z0 = TOP + 0.0002 - press
    box("key_" + name, cx - d / 2, cx + d / 2, cy - w / 2, cy + w / 2, z0, z0 + 0.0011, M["key"], 0.0009, keys, segs=2)
    KEYMAP[name] = (cx, cy, w, d)
    for text, size, (ox, oy) in legends:  # ox along +X (far), oy along user's right (-Y)
        cu = bpy.data.curves.new("lg", "FONT")
        cu.body = text; cu.font = font; cu.size = size
        cu.align_x = "CENTER"; cu.align_y = "CENTER"
        ob = bpy.data.objects.new("lg_" + name, cu)
        ob.location = (cx + ox, cy - oy, z0 + 0.00112)
        ob.rotation_euler = (0, 0, -math.pi / 2)
        cu.materials.append(M["legend"])
        link(ob, keys)

KB_W = 14 * PITCH_K
left_y = LY + KB_W / 2  # user's left edge (+Y)
rows = [
    list("`1234567890-=") + ["delete"],
    ["tab"] + list("QWERTYUIOP[]") + ["\\"],
    ["caps"] + list("ASDFGHJKL;'") + ["return"],
    ["shift"] + list("ZXCVBNM,./") + ["shift_r"],
]
WIDE = {"delete": 1.5, "tab": 1.5, "\\": 1.0, "caps": 1.8, "return": 1.7, "shift": 2.3, "shift_r": 2.3}
# function row (half height)
fx = row_x0 - 0.004
for j in range(14):
    add_key(f"f{j}", fx, left_y - (j + 0.5) * PITCH_K, KEY, 0.0085)
for ri, row in enumerate(rows):
    cx = row_x0 - 0.0125 - ri * PITCH_K
    units = [WIDE.get(k, 1.0) for k in row]
    scale = 14.0 / sum(units)
    y = left_y
    for k, u in zip(row, units):
        wu = u * scale * PITCH_K
        lab = [] if len(k) > 1 else [(k, 0.0052, (0.0, 0.0))]
        add_key(f"r{ri}_{k}", cx, y - wu / 2, wu - (PITCH_K - KEY), KEY, lab)
        y -= wu
BOTTOM_X = row_x0 - 0.0125 - 4 * PITCH_K
bottom = [("fn", 1.0, [("fn", 0.0032, (0.0035, -0.0035))]),
          ("ctrl", 1.0, [("⌃", 0.0050, (0.0035, -0.004)), ("control", 0.0022, (-0.004, 0.0))]),
          ("opt", 1.0, [("⌥", 0.0046, (0.0035, -0.004)), ("option", 0.0022, (-0.004, 0.0))]),
          ("cmd", 1.25, [("⌘", 0.0046, (0.0035, -0.005)), ("command", 0.0022, (-0.004, 0.0))]),
          ("space", 5.5, []),
          ("cmd_r", 1.25, [("⌘", 0.0046, (0.0035, 0.005))]),
          ("opt_r", 1.0, [("⌥", 0.0046, (0.0035, 0.004))]),
          ("arrows", 3.0, [])]
PRESS = {}  # filled per shot
def build_bottom_row(pressed=()):
    y = left_y
    tot = sum(u for _, u, _ in bottom); sc = 14.0 / tot
    for name, u, lab in bottom:
        wu = u * sc * PITCH_K
        add_key(name, BOTTOM_X, y - wu / 2, wu - (PITCH_K - KEY), KEY, lab,
                press=0.0009 if name in pressed else 0.0)
        y -= wu
build_bottom_row(pressed=("ctrl", "opt"))

T("keys")
# lid with screen
LID_H, LID_T = 0.212, 0.0045
hinge = bpy.data.objects.new("hinge", None)
hinge.location = (hinge_x - 0.002, LY, TOP - 0.004)
hinge.rotation_euler = (0, math.radians(20), 0)
link(hinge, lap)
lid = box("lid", -LID_T, 0, -BW / 2, BW / 2, 0, LID_H, M["alu"], 0.003, lap, segs=3)
lid.parent = hinge
bez = quad("bezel", (-LID_T - 0.0002, 0, LID_H / 2), (0, -1, 0), (0, 0, 1), BW - 0.004, LID_H - 0.004, M["bezel"], lap)
bez.parent = hinge
SCR_W = 0.286; SCR_H = SCR_W * 10 / 16
screen = quad("screen", (-LID_T - 0.0004, 0, LID_H / 2 + 0.002), (0, -1, 0), (0, 0, 1), SCR_W, SCR_H, SCREEN_MATS["diagram"], lap)
screen.parent = hinge
# screen glow light (the panel lights the hands and table)
bpy.ops.object.light_add(type="AREA")
glow = bpy.context.object
for c in glow.users_collection: c.objects.unlink(glow)
link(glow, lap)
glow.data.shape = "RECTANGLE"; glow.data.size = SCR_W; glow.data.size_y = SCR_H
glow.data.energy = 6.0; glow.data.color = (0.95, 0.92, 0.86)
glow.parent = hinge
glow.location = (-LID_T - 0.006, 0, LID_H / 2)
glow.rotation_euler = Euler((0, math.radians(90), 0))  # area light emits along local -Z -> lid -X

def set_screen(kind):
    screen.data.materials[0] = SCREEN_MATS[kind]

T("props")
# ---------------------------------------------------------------- props
props = new_coll("props")
bpy.ops.mesh.primitive_cone_add(vertices=48, radius1=0.027, radius2=0.040, depth=0.11,
                                location=(LX + 0.10, LY - 0.25, TZ + 0.055))
cup = bpy.context.object
for c in cup.users_collection: c.objects.unlink(cup)
link(cup, props); cup.data.materials.append(M["cup"]); bpy.ops.object.shade_smooth()
bpy.ops.mesh.primitive_cone_add(vertices=48, radius1=0.0335, radius2=0.0368, depth=0.04,
                                location=(LX + 0.10, LY - 0.25, TZ + 0.06))
sl = bpy.context.object
for c in sl.users_collection: c.objects.unlink(sl)
link(sl, props); sl.data.materials.append(M["cup_sleeve"])
bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=0.0425, depth=0.012,
                                    location=(LX + 0.10, LY - 0.25, TZ + 0.115))
ld = bpy.context.object
for c in ld.users_collection: c.objects.unlink(ld)
link(ld, props); ld.data.materials.append(M["lid"])
b = ld.modifiers.new("b", "BEVEL"); b.width = 0.004; b.segments = 3
nb = box("notebook", -0.075, 0.075, -0.105, 0.105, TZ, TZ + 0.012, M["notebook"], 0.003, props)
nb.location = (0.17, -0.70, 0); nb.rotation_euler = (0, 0, math.radians(12))

T("hands (metaballs)")
# ---------------------------------------------------------------- hands (metaballs)
people = new_coll("people")

def capsule(mb, a, b, radius, stiff=10.0):
    a, b = Vector(a), Vector(b)
    el = mb.elements.new(type="CAPSULE")
    el.co = (a + b) / 2
    d = b - a
    el.size_x = max(d.length / 2, 1e-4)
    el.radius = radius
    el.stiffness = stiff
    el.rotation = Vector((1, 0, 0)).rotation_difference(d.normalized())
    return el

def ball(mb, c, radius, scale=(1, 1, 1), stiff=8.0, rot=None):
    el = mb.elements.new(type="ELLIPSOID")
    el.co = c; el.radius = radius; el.stiffness = stiff
    el.size_x, el.size_y, el.size_z = scale
    if rot: el.rotation = rot
    return el

def make_hand(name, wrist_unused, tips, side, material, coll, lift=0.030):
    """tips: 5 fingertip points (thumb..pinky) on the keys. Knuckles and wrist are derived
    from the tips so finger lengths stay human (~6 cm knuckle-to-tip horizontally)."""
    mbd = bpy.data.metaballs.new(name)
    mbd.resolution = 0.0014; mbd.render_resolution = 0.0010; mbd.threshold = 0.6
    tips = [Vector(t) for t in tips]
    up = Vector((0, 0, 1))
    fwd = Vector((1, 0, 0))
    lat = up.cross(fwd)  # +Y
    lengths = [0, 0.060, 0.066, 0.062, 0.050]
    radii = [0.0098, 0.0086, 0.0088, 0.0084, 0.0074]
    K = {}
    for i in range(1, 5):
        K[i] = tips[i] - fwd * lengths[i] + up * lift
    kc = sum((K[i] for i in range(1, 5)), Vector()) / 4
    W = kc - fwd * 0.070 + up * (0.004 - lift * 0.35)
    # palm plate: capsules from the wrist fanning out to each knuckle
    for i in range(1, 5):
        wpt = W + lat * (K[i] - kc).dot(lat) * 0.45
        capsule(mbd, wpt, K[i] - fwd * 0.004, 0.0175, 4.0)
    for i in range(1, 5):
        k, t = K[i], tips[i]
        r = radii[i] / 0.78
        j1 = k.lerp(t, 0.42) + up * 0.010
        j2 = k.lerp(t, 0.76) + up * 0.004
        capsule(mbd, k, j1, r * 1.04)
        capsule(mbd, j1, j2, r * 0.97)
        capsule(mbd, j2, t + up * radii[i] * 0.9, r * 0.9)
    # thumb: from the palm's inner edge near the wrist down onto the space bar
    tb = W + fwd * 0.018 - lat * side * 0.026 + up * 0.004
    tt = tips[0]
    tj = tb.lerp(tt, 0.5) + up * 0.006 - lat * side * 0.004
    capsule(mbd, tb, tj, 0.0125 / 0.78 * 0.95, 6.0)
    capsule(mbd, tj, tt + up * 0.009, 0.0102 / 0.78, 10.0)
    ob = bpy.data.objects.new(name, mbd)
    mbd.materials.append(material)
    link(ob, coll)
    # forearm + sleeve (separate family so it doesn't blob into the hand)
    arm = bpy.data.metaballs.new(name + "_arm")
    arm.resolution = 0.004; arm.render_resolution = 0.003
    elbow = W - fwd * 0.26 + Vector((0, 0, -0.05)) + lat * side * 0.07
    capsule(arm, W - fwd * 0.045, elbow, 0.046, 4.0)
    capsule(mbd, W + fwd * 0.01, W - fwd * 0.06, 0.0165, 3.5)  # wrist into sleeve
    aob = bpy.data.objects.new(name + "_arm", arm)
    arm.materials.append(M["sleeve"])
    link(aob, coll)
    return ob

def key_top(name, dx=0.0, dy=0.0):
    cx, cy, w, d = KEYMAP[name]
    return Vector((cx + dx, cy + dy, TOP + 0.0016))

def hands_typing(press_chord=False):
    for ob in list(people.objects):
        if ob.name.startswith("hand"): bpy.data.objects.remove(ob)
    # left hand (user's left = +Y)
    if press_chord:
        lt = [key_top("space", 0.002, 0.03), key_top("opt"), key_top("ctrl"),
              key_top("ctrl", -0.030, 0.004) + Vector((0, 0, 0.016)),
              key_top("fn", -0.036, 0.006) + Vector((0, 0, 0.018))]
        lt[1].z -= 0.0009; lt[2].z -= 0.0009
        lw = Vector((LX - BD / 2 - 0.035, KEYMAP["ctrl"][1] + 0.01, TOP + 0.012))
    else:
        lt = [key_top("space", 0.0, 0.035), key_top("r2_F"), key_top("r2_D"), key_top("r2_S"), key_top("r2_A")]
        lw = Vector((LX - BD / 2 - 0.03, KEYMAP["r2_D"][1] + 0.01, TOP + 0.012))
    make_hand("hand_L", lw, lt, +1, M["skin"], people)
    rt = [key_top("space", 0.0, -0.035), key_top("r2_J"), key_top("r2_K"), key_top("r2_L"), key_top("r2_;")]
    rw = Vector((LX - BD / 2 - 0.03, KEYMAP["r2_K"][1] - 0.01, TOP + 0.012))
    make_hand("hand_R", rw, rt, -1, M["skin"], people)

def make_torso():
    mbd = bpy.data.metaballs.new("torso")
    mbd.resolution = 0.01; mbd.render_resolution = 0.008
    px, py = -0.70, LY
    ball(mbd, (px - 0.02, py, 0.92), 0.30, (0.55, 1.0, 0.75), 3.0)       # chest
    ball(mbd, (px - 0.06, py, 1.06), 0.24, (0.5, 1.05, 0.45), 3.0)       # shoulders
    ball(mbd, (px - 0.01, py, 1.34), 0.15, (1.0, 0.85, 1.05), 3.0)       # hooded head
    ob = bpy.data.objects.new("torso", mbd)
    mbd.materials.append(M["sleeve"])
    link(ob, people)
    return ob
torso = make_torso()

T("lights, world, render")
# ---------------------------------------------------------------- lights, world, render
world = bpy.data.worlds.new("night"); scene.world = world
world.node_tree.nodes["Background"].inputs[0].default_value = (0.006, 0.010, 0.018, 1)
world.node_tree.nodes["Background"].inputs[1].default_value = 1.0

def area(name, loc, rot, size, size_y, energy, color, coll):
    bpy.ops.object.light_add(type="AREA", location=loc, rotation=rot)
    l = bpy.context.object
    for c in l.users_collection: c.objects.unlink(l)
    link(l, coll); l.name = name
    l.data.shape = "RECTANGLE"; l.data.size = size; l.data.size_y = size_y
    l.data.energy = energy; l.data.color = color
    return l
for y in (-0.55, 0.55):
    area(f"ceil_{y}", (0, y, 2.25), (0, 0, 0), 18, 0.12, 70, (0.80, 0.90, 1.0), lights)
sodium = new_coll("sodium")
area("sodium", (0.6, -4.0, 1.9), (math.radians(68), 0, 0), 2.0, 1.0, 2600, (1.0, 0.36, 0.07), sodium)

cam_data = bpy.data.cameras.new("cam")
cam = bpy.data.objects.new("cam", cam_data); link(cam)
scene.camera = cam
cam_data.sensor_width = 36
cam_data.dof.use_dof = True

r = scene.render
r.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = args.samples
scene.cycles.use_denoising = True
scene.cycles.max_bounces = 8
scene.cycles.transmission_bounces = 10
scene.cycles.transparent_max_bounces = 16
scene.cycles.caustics_reflective = False
scene.cycles.caustics_refractive = False
scene.cycles.blur_glossy = 1.0
rx, ry = map(int, args.res.split("x"))
r.resolution_x, r.resolution_y = rx, ry
r.image_settings.file_format = "PNG"
try:
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Punchy"
except Exception:
    try: scene.view_settings.look = "Punchy"
    except Exception: pass
r.film_transparent = False

T("shots")
# ---------------------------------------------------------------- shots
def state(city_on=True, tunnel_on=False, sodium_on=False, ceil=70, torso_on=False, screen_kind="diagram",
          chord=False, glow=6.0):
    for c, on in ((city, city_on), (tunnel, tunnel_on), (sodium, sodium_on)):
        c.hide_render = not on
    for l in lights.objects:
        if l.type == "LIGHT": l.data.energy = ceil
    M["strip"].node_tree.nodes["Emission"].inputs["Strength"].default_value = 4.0 * ceil / 70
    torso.hide_render = not torso_on
    set_screen(screen_kind)
    hands_typing(press_chord=chord)
    globals()["glow"].data.energy = glow

SCR_C = None
def screen_center():
    bpy.context.view_layer.update()
    return screen.matrix_world.translation.copy() + Vector((0, 0, 0))

SHOTS = {
    "s01_rain": dict(state=dict(), cam=(0.05, -1.17, 1.31), at=(-0.02, -1.47, 1.28), lens=70, fstop=5.6, focus="glass"),
    "s02_laptop": dict(state=dict(), cam=(-0.50, -0.42, 1.06), at=(-0.12, -1.00, 0.80), lens=45, fstop=2.0, focus="keys"),
    "s03_tunnel": dict(state=dict(city_on=False, tunnel_on=True, ceil=14, screen_kind="offline", glow=7),
                       cam=(-0.62, -0.36, 1.12), at=(-0.12, -1.05, 0.86), lens=35, fstop=2.2, focus="keys"),
    "s04_keys": dict(state=dict(chord=True, city_on=False, tunnel_on=True, ceil=14, screen_kind="offline", glow=2.5),
                     cam="keys_cam", lens=60, fstop=5.6, focus="ctrl"),
    "s05_point": dict(state=dict(city_on=False, tunnel_on=True, ceil=14, screen_kind="point", glow=5),
                      cam=(-0.62, -0.93, 0.98), at="screen_mid", lens=27, fstop=2.0, focus="screen"),
    "s06_dictate": dict(state=dict(city_on=False, tunnel_on=True, ceil=14, screen_kind="dictate", torso_on=True, glow=7),
                        cam=(-0.88, -1.20, 1.21), at="screen", lens=38, fstop=2.4, focus="screen"),
    "s07_exit": dict(state=dict(sodium_on=True, ceil=8, torso_on=True, screen_kind="dictate"),
                     cam=(-2.7, 0.18, 1.62), at=(-0.25, -0.95, 0.95), lens=28, fstop=4.0, focus="laptop"),
    "t_hands": dict(state=dict(), cam=(-0.40, -0.95, 1.02), at=(-0.17, -0.95, 0.75), lens=50, fstop=8, focus="keys"),
    "t_hands_chord": dict(state=dict(chord=True), cam=(-0.36, -0.80, 0.90), at=(-0.17, -0.90, 0.75), lens=50, fstop=8, focus="chord"),
    "s08_supers": dict(state=dict(screen_kind="point"), cam=(-0.15, -0.60, 0.87), at=(-0.09, -1.25, 0.93),
                       lens=40, fstop=2.0, focus="laptop"),
}

def render_shot(name, spec):
    state(**spec["state"])
    bpy.context.view_layer.update()
    sc = screen.matrix_world.translation
    if spec["cam"] == "keys_cam":
        c = key_top("ctrl"); o = key_top("opt")
        mid = (c + o) / 2
        cam.location = mid + Vector((-0.045, 0.115, 0.032))
        look_at(cam, mid + Vector((0.0, -0.002, 0.004)))
        cam_data.clip_start = 0.075
    else:
        cam.location = spec["cam"]
        tgt = {"screen": sc, "screen_low": sc - Vector((0, 0, 0.05)), "screen_mid": sc - Vector((0, 0, 0.025))}.get(spec["at"], spec["at"]) if isinstance(spec["at"], str) else spec["at"]
        look_at(cam, tgt)
    bpy.context.view_layer.update()
    if spec["cam"] != "keys_cam": cam_data.clip_start = 0.01
    cam_data.lens = spec["lens"]
    cam_data.dof.aperture_fstop = spec["fstop"]
    f = spec["focus"]
    if f == "glass":
        target = Vector((0.0, -(W_IN + 0.06), 1.28))
        # distance along view axis to the glass plane
        fwd = cam.matrix_world.to_quaternion() @ Vector((0, 0, -1))
        t = (target.y - cam.location.y) / fwd.y
        dist = t
    else:
        target = {"keys": key_top("r2_G"), "chord": (key_top("ctrl") + key_top("opt")) / 2, "ctrl": key_top("ctrl"),
                  "screen": sc, "laptop": Vector((LX, LY, TOP + 0.05))}[f]
        dist = (target - cam.location).length
    cam_data.dof.focus_distance = dist
    os.makedirs(args.out, exist_ok=True)
    r.filepath = os.path.join(args.out, name + ".png")
    import time; t0 = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"RENDERED {name} in {time.time() - t0:.1f}s", flush=True)

todo = args.shots or [k for k in SHOTS if not k.startswith("t_")]
if todo == ["none"]: todo = []
for n in todo:
    key = next(k for k in SHOTS if k.startswith(n))
    render_shot(key, SHOTS[key])
if args.save:
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "signal_lost.blend"))
