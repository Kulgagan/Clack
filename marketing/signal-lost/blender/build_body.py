"""Build the rigged passenger from the CC0 MakeHuman base mesh.

Output: assets/person.blend, collection "Person":
  person_rig     armature with the full MakeHuman skeleton (163 bones), rest = MakeHuman A-pose
  person_skin    hands (sculpted anatomy) + neck/head, densified
  person_hoodie  charcoal hoodie (torso, sleeves to a ribbed cuff)
  person_hood    hood up, open at the face
  person_jeans   dark denim
All meshes share the rig's vertex groups and deform with it. The character faces -Y in rig space.
Run: /opt/blender/bin/python build_body.py
"""
import bpy, json, os, sys, math, addon_utils
import numpy as np
from mathutils import Vector, Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from prod.anatomy import skin_material, sculpt_hands
from prod.common import pbr

MH = os.path.join(HERE, "assets", "makehuman")
OUT = os.path.join(HERE, "assets", "person.blend")

addon_utils.enable("cycles", default_set=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

# ------------------------------------------------------------------ mesh (body group)
V, UV, F = [], [], []
group = None
with open(os.path.join(MH, "base.obj")) as f:
    for line in f:
        if line.startswith("v "):
            x, y, z = map(float, line.split()[1:4])
            V.append((x, -z, y))
        elif line.startswith("vt "):
            UV.append(tuple(map(float, line.split()[1:3])))
        elif line.startswith("g "):
            group = line.split()[1]
        elif line.startswith("f ") and group == "body":
            idx = [p.split("/") for p in line.split()[1:]]
            F.append(([int(a[0]) - 1 for a in idx], [int(a[1]) - 1 if len(a) > 1 and a[1] else None for a in idx]))
V = np.array(V) * 0.1
nv = len(V)
skel = json.load(open(os.path.join(MH, "default.mhskel")))
WTS = json.load(open(os.path.join(MH, "default_weights.mhw")))["weights"]
BONES = skel["bones"]


def J(name):
    return Vector(V[skel["joints"][name]].mean(axis=0))


# vertex normals of the full body (for inflating clothes)
NRM = np.zeros((nv, 3))
for fv, _ in F:
    p = V[fv]
    fn = np.cross(p[2] - p[0], p[-1] - p[1] if len(fv) == 4 else p[1] - p[0])
    if len(fv) == 3: fn = np.cross(p[1] - p[0], p[2] - p[0])
    NRM[fv] += fn
NRM /= np.maximum(np.linalg.norm(NRM, axis=1, keepdims=True), 1e-12)
print("normal outwardness", float(np.mean(np.sum(NRM * (V - V.mean(axis=0)), axis=1) > 0)))

# ------------------------------------------------------------------ regions
def descendants(root):
    out, stack = [], [root]
    while stack:
        b = stack.pop(); out.append(b)
        stack += [k for k, v in BONES.items() if v["parent"] == b]
    return out

HEAD, NECK, TORSO, UPPER, FORE, HAND, LEG = range(7)
B2R = {b: TORSO for b in BONES}
for b in descendants("head"): B2R[b] = HEAD
for b in ("neck01", "neck02", "neck03"): B2R[b] = NECK
for S in (".L", ".R"):
    for b in ("clavicle", "shoulder01", "upperarm01", "upperarm02"): B2R[b + S] = UPPER
    for b in ("lowerarm01", "lowerarm02"): B2R[b + S] = FORE
    for b in descendants("wrist" + S): B2R[b] = HAND
    for b in descendants("pelvis" + S): B2R[b] = LEG
RW = np.zeros((nv, 7))
for bn, lst in WTS.items():
    if bn in B2R:
        a = np.array(lst)
        np.add.at(RW[:, B2R[bn]], a[:, 0].astype(int), a[:, 1])
REG = RW.argmax(axis=1)

# forearm coordinate t: 0 at the elbow, 1 at the wrist (per side by x sign; character's left is +x)
T = np.zeros(nv)
for S, sgn in ((".L", 1), (".R", -1)):
    E, Wr = np.array(J(BONES["lowerarm01" + S]["head"])), np.array(J(BONES["wrist" + S]["head"]))
    d = Wr - E
    sel = np.sign(V[:, 0]) == sgn
    T[sel] = ((V[sel] - E) @ d) / (d @ d)
HEM = J(BONES["upperleg01.L"]["head"]).z + 0.07          # hoodie hem height (rest pose)
hv = np.where(REG == HEAD)[0]
HEAD_YMIN = V[hv, 1].min()
NECK_Y = np.array(J(BONES["neck02"]["head"]))[1]
CHIN_Z = J(BONES["head"]["head"]).z


def smooth(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)

# ------------------------------------------------------------------ rig
arm = bpy.data.armatures.new("person_rig")
rig = bpy.data.objects.new("person_rig", arm)
col = bpy.data.collections.new("Person"); scene.collection.children.link(col)
col.objects.link(rig)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT")
eb = {}
for bn, b in BONES.items():
    e = arm.edit_bones.new(bn)
    e.head = J(b["head"]); e.tail = J(b["tail"])
    if (e.tail - e.head).length < 1e-5: e.tail = e.head + Vector((0, 0, 0.01))
    pl = skel["planes"].get(b["rotation_plane"]) if b.get("rotation_plane") else None
    if pl:
        a, c, d = (J(j) for j in pl)
        nrm = (c - a).cross(d - a)
        if nrm.length > 1e-9: e.align_roll(nrm.normalized())
    eb[bn] = e
for bn, b in BONES.items():
    if b["parent"] in eb:
        eb[bn].parent = eb[b["parent"]]; eb[bn].use_connect = False
bpy.ops.object.mode_set(mode="OBJECT")

# ------------------------------------------------------------------ submeshes
def submesh(name, keep_vert, offset=None, material=None):
    keep = keep_vert
    vmap, kv, kf, kuv = {}, [], [], []
    for fv, fuv in F:
        if keep[fv].all():
            for v in fv:
                if v not in vmap: vmap[v] = len(kv); kv.append(v)
            kf.append([vmap[v] for v in fv]); kuv.append(fuv)
    kv = np.array(kv)
    co = V[kv].copy()
    if offset is not None:
        co += NRM[kv] * offset[kv][:, None]
    me = bpy.data.meshes.new(name)
    me.from_pydata(co.tolist(), [], kf)
    uvl = me.uv_layers.new(name="UVMap")
    for poly, fuv in zip(me.polygons, kuv):
        for k, loop in enumerate(poly.loop_indices):
            if fuv[k] is not None: uvl.data[loop].uv = UV[fuv[k]]
    for p in me.polygons: p.use_smooth = True
    if material: me.materials.append(material)
    ob = bpy.data.objects.new(name, me); col.objects.link(ob)
    inv = {int(v): i for i, v in enumerate(kv)}
    for bn, lst in WTS.items():
        if bn not in BONES: continue
        pairs = [(inv[vi], w) for vi, w in lst if vi in inv]
        if not pairs: continue
        vg = ob.vertex_groups.new(name=bn)
        for i, w in pairs: vg.add([i], w, "REPLACE")
    ob.parent = rig
    return ob, kv


def finish(ob, subd=1, solid=0.0):
    m = ob.modifiers.new("arm", "ARMATURE"); m.object = rig
    if subd:
        s = ob.modifiers.new("subd", "SUBSURF"); s.levels = 0; s.render_levels = subd
    if solid:
        so = ob.modifiers.new("solid", "SOLIDIFY"); so.thickness = solid; so.offset = -1.0
        so.use_even_offset = False; so.use_rim = True


def store_rest(ob):
    me = ob.data
    co = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get("co", co)
    a = me.attributes.get("rest") or me.attributes.new("rest", "FLOAT_VECTOR", "POINT")
    a.data.foreach_set("vector", co)


def denim():
    m = bpy.data.materials.new("denim")
    nt = m.node_tree; N = nt.nodes; L = nt.links; p = N["Principled BSDF"]
    rest = N.new("ShaderNodeAttribute"); rest.attribute_name = "rest"
    nz = N.new("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value = 30; nz.inputs["Detail"].default_value = 8
    L.new(rest.outputs["Vector"], nz.inputs["Vector"])
    ramp = N.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.010, 0.013, 0.024, 1); ramp.color_ramp.elements[1].color = (0.026, 0.034, 0.058, 1)
    L.new(nz.outputs["Fac"], ramp.inputs["Fac"]); L.new(ramp.outputs["Color"], p.inputs["Base Color"])
    p.inputs["Roughness"].default_value = 0.85
    wave = N.new("ShaderNodeTexWave"); wave.wave_type = "BANDS"; wave.bands_direction = "DIAGONAL"
    wave.inputs["Scale"].default_value = 900; wave.inputs["Distortion"].default_value = 2
    L.new(rest.outputs["Vector"], wave.inputs["Vector"])
    bump = N.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.25; bump.inputs["Distance"].default_value = 0.0003
    L.new(wave.outputs["Fac"], bump.inputs["Height"]); L.new(bump.outputs["Normal"], p.inputs["Normal"])
    return m


def hoodie_mat():
    m = pbr("hoodie", "jogging_melange", tint=(0.12, 0.12, 0.13), scale=3.0, mapping="UV", normal_strength=0.8,
            rough_mul=0.4, rough_add=0.55)
    nt = m.node_tree; N = nt.nodes; L = nt.links; p = N["Principled BSDF"]
    p.inputs["Sheen Weight"].default_value = 0.25; p.inputs["Sheen Roughness"].default_value = 0.6
    p.inputs["Sheen Tint"].default_value = (0.35, 0.35, 0.37, 1)
    # ribbed cuffs/hem: bands from the "rib" attribute masked by "cuff"
    rib = N.new("ShaderNodeAttribute"); rib.attribute_name = "rib"
    cuff = N.new("ShaderNodeAttribute"); cuff.attribute_name = "cuff"
    sn = N.new("ShaderNodeMath"); sn.operation = "SINE"; L.new(rib.outputs["Fac"], sn.inputs[0])
    mul = N.new("ShaderNodeMath"); mul.operation = "MULTIPLY"
    L.new(sn.outputs[0], mul.inputs[0]); L.new(cuff.outputs["Fac"], mul.inputs[1])
    bump = N.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.6; bump.inputs["Distance"].default_value = 0.0006
    nm = next(n for n in N if n.bl_idname == "ShaderNodeNormalMap")
    L.new(nm.outputs["Normal"], bump.inputs["Normal"])
    L.new(mul.outputs[0], bump.inputs["Height"]); L.new(bump.outputs["Normal"], p.inputs["Normal"])
    return m


def drape(ob, weight, iters=20, lam=0.5, mu=-0.53):
    """Taubin smoothing with pinned boundary: cloth hangs over the body instead of hugging it."""
    me = ob.data
    n = len(me.vertices)
    co = np.empty(n * 3); me.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
    edges = np.array([e.vertices[:] for e in me.edges])
    deg = np.bincount(edges.ravel(), minlength=n).astype(float)
    # boundary verts (edges used by one face) stay put
    ec = {}
    for poly in me.polygons:
        for ek in poly.edge_keys: ec[ek] = ec.get(ek, 0) + 1
    pin = np.zeros(n, bool)
    for (a, b), c in ec.items():
        if c == 1: pin[a] = pin[b] = True
    w = weight * (~pin)
    # straighten ragged boundaries (hem, cuffs, hood opening) along themselves
    bed = np.array([k for k, c in ec.items() if c == 1])
    if len(bed):
        bdeg = np.bincount(bed.ravel(), minlength=n).astype(float)
        for it in range(30):
            acc = np.zeros_like(co)
            np.add.at(acc, bed[:, 0], co[bed[:, 1]]); np.add.at(acc, bed[:, 1], co[bed[:, 0]])
            m = bdeg > 0
            co[m] += 0.5 * (acc[m] / bdeg[m, None] - co[m])
    for it in range(iters):
        for f in (lam, mu):
            acc = np.zeros_like(co)
            np.add.at(acc, edges[:, 0], co[edges[:, 1]]); np.add.at(acc, edges[:, 1], co[edges[:, 0]])
            co += f * (acc / np.maximum(deg, 1)[:, None] - co) * w[:, None]
    me.vertices.foreach_set("co", co.ravel()); me.update()


def folds(ob, amp, scale, seed):
    """Low-frequency cloth folds: displacement along normals from rest-space noise (baked into the mesh)."""
    me = ob.data
    n = len(me.vertices)
    co = np.empty(n * 3); me.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
    nor = np.empty(n * 3); me.vertex_normals.foreach_get("vector", nor); nor = nor.reshape(-1, 3)
    rng = np.random.default_rng(seed)
    d = np.zeros(n)
    for k in range(6):
        w = rng.normal(size=3); w /= np.linalg.norm(w)
        fq = scale * (1.6 ** k)
        d += np.sin(co @ w * fq + rng.uniform(0, 6.28)) / (1.7 ** k)
    co += nor * (d * amp)[:, None]
    me.vertices.foreach_set("co", co.ravel()); me.update()


SKIN = skin_material()
# skin: hands from just under the cuff, plus neck and head (inside the hood)
skin_keep = (REG == HAND) | ((REG == FORE) & (T > 0.70)) | (REG == HEAD) | (REG == NECK)
skin, _ = submesh("person_skin", skin_keep, material=SKIN)
bpy.context.view_layer.objects.active = skin
for o in bpy.context.selected_objects: o.select_set(False)
skin.select_set(True)
pre = skin.modifiers.new("pre", "SUBSURF"); pre.levels = 2; pre.quality = 4
bpy.ops.object.modifier_apply(modifier="pre")
sculpt_hands(skin, arm)
store_rest(skin)
finish(skin, subd=1)

# hoodie: torso + sleeves, loose on the body, snug ribbed cuffs
hood_off = np.where(REG == TORSO, 0.030, 0.0) + np.where(REG == UPPER, 0.022, 0.0) + \
           np.where(REG == FORE, 0.015 - 0.008 * smooth(0.70, 0.84, T), 0.0) + np.where(REG == LEG, 0.022, 0.0)
hoodie_keep = (((REG == TORSO) | (REG == LEG)) & (V[:, 2] > HEM)) | (REG == UPPER) | ((REG == FORE) & (T < 0.86)) | \
              ((REG == NECK) & (V[:, 2] < CHIN_Z - 0.03))
BREAST = np.zeros(nv)
for bn in ("breast.L", "breast.R"):
    a = np.array(WTS[bn]); np.add.at(BREAST, a[:, 0].astype(int), a[:, 1])
hoodie, hk = submesh("person_hoodie", hoodie_keep, offset=hood_off + np.where(REG == NECK, 0.02, 0.0) - 0.03 * np.clip(BREAST * 1.5, 0, 1),
                     material=hoodie_mat())
# rib attributes: cuffs (around the forearm) and hem (around the body)
me = hoodie.data
co = np.array([v.co[:] for v in me.vertices])
rib = np.zeros(len(co)); cuff = np.zeros(len(co))
for S, sgn in ((".L", 1), (".R", -1)):
    E, Wr = np.array(J(BONES["lowerarm01" + S]["head"])), np.array(J(BONES["wrist" + S]["head"]))
    ax = (Wr - E) / np.linalg.norm(Wr - E)
    u = np.cross(ax, (0, 0, 1)); u /= np.linalg.norm(u); w = np.cross(ax, u)
    sel = (np.sign(co[:, 0]) == sgn) & (REG[hk] == FORE)
    r = co[sel] - E
    ang = np.arctan2(r @ w, r @ u)
    rib[sel] = ang * 60
    cuff[sel] = smooth(0.74, 0.78, T[hk][sel])
hem = (co[:, 2] < HEM + 0.07) & (REG[hk] != FORE)
ang = np.arctan2(co[hem, 1], co[hem, 0])
rib[hem] = ang * 260
cuff[hem] = np.maximum(cuff[hem], 1 - smooth(HEM + 0.04, HEM + 0.07, co[hem, 2]))
for nm, arr in (("rib", rib), ("cuff", cuff)):
    a = me.attributes.new(nm, "FLOAT", "POINT"); a.data.foreach_set("value", arr.astype(np.float32))
drape(hoodie, np.where(np.isin(REG[hk], (TORSO, LEG, NECK)), 1.0, np.where(REG[hk] == UPPER, 0.6, 0.25)), iters=25)
folds(hoodie, 0.0025, 38, 1)
store_rest(hoodie)
finish(hoodie, subd=2, solid=0.003)

# hood: back and sides of the head, open at the face, roomy at the crown
NECK_BASE_Z = J(BONES["neck01"]["head"]).z
hood_keep = ((REG == HEAD) & (V[:, 1] > HEAD_YMIN + 0.055)) | ((REG == NECK) & (V[:, 1] > NECK_Y - 0.01))
crown = smooth(CHIN_Z, CHIN_Z + 0.22, V[:, 2])
back = smooth(HEAD_YMIN + 0.12, HEAD_YMIN + 0.22, V[:, 1])
hood, hdk = submesh("person_hood", hood_keep, offset=0.026 + 0.026 * crown + 0.03 * back * crown + np.where(np.isin(REG, (TORSO, UPPER)), 0.016, 0.0),
                  material=bpy.data.materials["hoodie"])
drape(hood, np.ones(len(hdk)), iters=120)
hd = hood.data; hco = np.array([v.co[:] for v in hd.vertices])
brim = smooth(HEAD_YMIN + 0.10, HEAD_YMIN + 0.05, hco[:, 1]) * smooth(CHIN_Z - 0.02, CHIN_Z + 0.05, hco[:, 2])
hco[:, 1] -= 0.018 * brim
hd.vertices.foreach_set("co", hco.ravel()); hd.update()
folds(hood, 0.003, 30, 2)
store_rest(hood)
finish(hood, subd=2, solid=0.004)

# jeans
jeans_keep = (REG == LEG) | ((REG == TORSO) & (V[:, 2] < HEM + 0.10))
jeans, _ = submesh("person_jeans", jeans_keep, offset=np.full(nv, 0.006), material=denim())
folds(jeans, 0.0015, 45, 3)
store_rest(jeans)
finish(jeans, subd=1, solid=0.0)

for ob in (skin, hoodie, hood, jeans):
    print(ob.name, len(ob.data.vertices), "verts")
bpy.ops.wm.save_as_mainfile(filepath=OUT)
print("saved", OUT)
