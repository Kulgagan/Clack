"""Shared helpers for the Signal Lost production scene."""
import bpy, bmesh, math, os
from mathutils import Vector, Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
BLENDER_DIR = os.path.dirname(HERE)
ROOT = os.path.dirname(BLENDER_DIR)                      # marketing/signal-lost
ASSETS = os.path.join(BLENDER_DIR, "assets")
TEX = os.path.join(ASSETS, "tex")
HDRI = os.path.join(ASSETS, "hdri")
FONT_SF = os.path.abspath(os.path.join(ROOT, "..", "launch-video", "assets", "fonts", "SFNS.ttf"))


def coll(name, parent=None):
    c = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    if c.name not in (parent or bpy.context.scene.collection).children:
        (parent or bpy.context.scene.collection).children.link(c)
    return c


def link(ob, c):
    c.objects.link(ob)
    return ob


def rounded_rect(w, h, r, seg=10, cx=0.0, cy=0.0):
    """2D points (x along w, y along h), counter-clockwise."""
    r = min(r, w / 2, h / 2)
    pts = []
    for (sx, sy, a0) in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        ccx, ccy = cx + sx * (w / 2 - r), cy + sy * (h / 2 - r)
        for i in range(seg + 1):
            a = math.radians(a0 + 90 * i / seg)
            pts.append((ccx + r * math.cos(a), ccy + r * math.sin(a)))
    return pts


def slab(name, pts2d, z0, z1, material, c, bevel=0.0, bevel_seg=4, angle=30, plane="XY", smooth=True):
    """Extrude a 2D outline into a solid; plane XY maps (a,b)->(x,y), YZ maps (a,b)->(y,z) extruded along x."""
    bm = bmesh.new()
    vs = []
    for a, b in pts2d:
        if plane == "XY":
            vs.append(bm.verts.new((a, b, z0)))
        else:  # outline in YZ, extrude along X
            vs.append(bm.verts.new((z0, a, b)))
    f = bm.faces.new(vs)
    d = Vector((0, 0, z1 - z0)) if plane == "XY" else Vector((z1 - z0, 0, 0))
    ext = bmesh.ops.extrude_face_region(bm, geom=[f])
    bmesh.ops.translate(bm, verts=[e for e in ext["geom"] if isinstance(e, bmesh.types.BMVert)], vec=d)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new(name, me)
    if material: me.materials.append(material)
    if bevel:
        m = ob.modifiers.new("bevel", "BEVEL")
        m.width = bevel; m.segments = bevel_seg; m.limit_method = "ANGLE"; m.angle_limit = math.radians(angle)
        m.harden_normals = False
    if smooth:
        for p in me.polygons: p.use_smooth = True
        ob.modifiers.new("wn", "WEIGHTED_NORMAL").keep_sharp = True
    return link(ob, c)


def box(name, xmin, xmax, ymin, ymax, zmin, zmax, material, c, bevel=0.0, seg=3):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector(((xmin + xmax) / 2 + v.co.x * (xmax - xmin), (ymin + ymax) / 2 + v.co.y * (ymax - ymin),
                       (zmin + zmax) / 2 + v.co.z * (zmax - zmin)))
    bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new(name, me)
    if material: me.materials.append(material)
    if bevel:
        m = ob.modifiers.new("bevel", "BEVEL"); m.width = bevel; m.segments = seg; m.limit_method = "ANGLE"
        for p in me.polygons: p.use_smooth = True
        ob.modifiers.new("wn", "WEIGHTED_NORMAL").keep_sharp = True
    return link(ob, c)


def quad(name, center, u, v, w, h, material, c):
    center, u, v = Vector(center), Vector(u).normalized(), Vector(v).normalized()
    me = bpy.data.meshes.new(name)
    pts = [center - u * w / 2 - v * h / 2, center + u * w / 2 - v * h / 2,
           center + u * w / 2 + v * h / 2, center - u * w / 2 + v * h / 2]
    me.from_pydata(pts, [], [(0, 1, 2, 3)])
    uv = me.uv_layers.new()
    for i, co in enumerate([(0, 0), (1, 0), (1, 1), (0, 1)]):
        uv.data[i].uv = co
    if material: me.materials.append(material)
    return link(bpy.data.objects.new(name, me), c)


def look_at(ob, target):
    d = Vector(target) - ob.location
    ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


# ------------------------------------------------------------------ materials
def principled(name, color=(0.8, 0.8, 0.8), rough=0.5, metal=0.0, **kw):
    m = bpy.data.materials.new(name)
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    names = {"spec": "Specular IOR Level", "coat": "Coat Weight", "coat_rough": "Coat Roughness",
             "trans": "Transmission Weight", "ior": "IOR", "sheen": "Sheen Weight", "aniso": "Anisotropic",
             "sss": "Subsurface Weight", "alpha": "Alpha"}
    for k, v in kw.items():
        p.inputs[names[k]].default_value = v
    return m


def emission(name, color, strength, sample=False):
    """Emissive material. sample=False: seen by camera/reflections but not importance-sampled as a light
    (cheap for decorative emitters; real illumination comes from explicit lamps)."""
    m = bpy.data.materials.new(name)
    if not sample:
        m.cycles.emission_sampling = "NONE"
    nt = m.node_tree; nt.nodes.clear()
    o = nt.nodes.new("ShaderNodeOutputMaterial"); e = nt.nodes.new("ShaderNodeEmission")
    e.inputs["Color"].default_value = (*color, 1); e.inputs["Strength"].default_value = strength
    nt.links.new(e.outputs[0], o.inputs[0])
    return m


def img(path, colorspace="sRGB"):
    im = bpy.data.images.load(path, check_existing=True)
    im.colorspace_settings.name = colorspace
    return im


def pbr(name, tex, tint=None, scale=1.0, rough_mul=1.0, rough_add=0.0, normal_strength=1.0, mapping="OBJECT",
        sheen=0.0, spec=0.5, bump_disp=0.0):
    """Material from a Poly Haven set in assets/tex: <tex>_diff/_nor/_rough.jpg. Box-projected in object space."""
    m = bpy.data.materials.new(name)
    nt = m.node_tree; N = nt.nodes; L = nt.links
    p = N["Principled BSDF"]
    p.inputs["Specular IOR Level"].default_value = spec
    p.inputs["Sheen Weight"].default_value = sheen
    tc = N.new("ShaderNodeTexCoord"); mp = N.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (scale, scale, scale)
    L.new(tc.outputs["Object" if mapping == "OBJECT" else "UV"], mp.inputs["Vector"])

    def tx(suffix, cs):
        f = os.path.join(TEX, f"{tex}_{suffix}.jpg")
        if not os.path.exists(f): return None
        t = N.new("ShaderNodeTexImage"); t.image = img(f, cs)
        if mapping == "OBJECT":
            t.projection = "BOX"; t.projection_blend = 0.25
        L.new(mp.outputs["Vector"], t.inputs["Vector"])
        return t
    d = tx("diff", "sRGB")
    if d:
        if tint:
            mix = N.new("ShaderNodeMix"); mix.data_type = "RGBA"; mix.blend_type = "MULTIPLY"
            mix.inputs["Factor"].default_value = 1.0; mix.inputs["B"].default_value = (*tint, 1)
            L.new(d.outputs["Color"], mix.inputs["A"]); L.new(mix.outputs["Result"], p.inputs["Base Color"])
        else:
            L.new(d.outputs["Color"], p.inputs["Base Color"])
    elif tint:
        p.inputs["Base Color"].default_value = (*tint, 1)
    r = tx("rough", "Non-Color")
    if r:
        mr = N.new("ShaderNodeMath"); mr.operation = "MULTIPLY_ADD"
        mr.inputs[1].default_value = rough_mul; mr.inputs[2].default_value = rough_add
        L.new(r.outputs["Color"], mr.inputs[0]); L.new(mr.outputs["Value"], p.inputs["Roughness"])
    n = tx("nor", "Non-Color")
    if n:
        nm = N.new("ShaderNodeNormalMap"); nm.inputs["Strength"].default_value = normal_strength
        L.new(n.outputs["Color"], nm.inputs["Color"]); L.new(nm.outputs["Normal"], p.inputs["Normal"])
    return m


def screen_material(name, image_path, strength=3.5, sequence_frames=0, offset=0):
    """Glossy black glass with an emissive picture under it (image or numbered sequence)."""
    m = bpy.data.materials.new(name)
    nt = m.node_tree; N = nt.nodes; L = nt.links
    N.clear()
    out = N.new("ShaderNodeOutputMaterial")
    t = N.new("ShaderNodeTexImage")
    t.image = img(image_path)
    if sequence_frames:
        t.image.source = "SEQUENCE"
        t.image_user.frame_duration = sequence_frames
        t.image_user.frame_offset = offset
        t.image_user.use_auto_refresh = True
    t.interpolation = "Cubic"
    e = N.new("ShaderNodeEmission"); e.inputs["Strength"].default_value = strength
    L.new(t.outputs["Color"], e.inputs["Color"])
    g = N.new("ShaderNodeBsdfPrincipled")
    g.inputs["Base Color"].default_value = (0.0, 0.0, 0.0, 1)
    g.inputs["Roughness"].default_value = 0.035
    g.inputs["Specular IOR Level"].default_value = 0.5
    add = N.new("ShaderNodeAddShader")
    L.new(e.outputs[0], add.inputs[0]); L.new(g.outputs[0], add.inputs[1])
    L.new(add.outputs[0], out.inputs[0])
    m["tex"] = t.name
    return m
