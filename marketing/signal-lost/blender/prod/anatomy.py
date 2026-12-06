"""Skin shading and sculpted hand anatomy shared by the person builder.

sculpt_hands() works on a densified, rigged skin mesh in rest pose: slims the fingers, adds knuckles,
extensor tendons, joint creases and nail plates as real displacement, and writes shader masks
(nail, knuck, crease, ft). skin_material() reads those masks plus a static "rest" position attribute.
Bone convention (MakeHuman rig as built here): Y along the bone, X to the palm side, Z the flexion axis.
"""
import bpy, math
import numpy as np


def skin_material():
    """Hand skin for macro shots. Albedo: mottled, warmer knuckles and fingertips, darker creases, pink nails.
    Relief, finest first: pores, the diamond crosshatch of skin lines, wobbly joint wrinkles, sculpted creases.
    Specular: a broad lobe plus a thin oily coat; a little sheen for the vellus hair at grazing angles."""
    m = bpy.data.materials.new("skin")
    nt = m.node_tree; N = nt.nodes; L = nt.links
    p = N["Principled BSDF"]
    p.subsurface_method = "RANDOM_WALK_SKIN"
    p.inputs["Subsurface Weight"].default_value = 1.0
    p.inputs["Subsurface Radius"].default_value = (1.0, 0.36, 0.17)
    p.inputs["Subsurface Scale"].default_value = 0.0021
    p.inputs["Subsurface IOR"].default_value = 1.4
    p.inputs["Subsurface Anisotropy"].default_value = 0.8
    p.inputs["Specular IOR Level"].default_value = 0.5
    p.inputs["Coat Roughness"].default_value = 0.28
    p.inputs["Coat IOR"].default_value = 1.45
    p.inputs["Sheen Weight"].default_value = 0.12
    p.inputs["Sheen Roughness"].default_value = 0.35
    p.inputs["Sheen Tint"].default_value = (0.95, 0.85, 0.80, 1)
    tc = N.new("ShaderNodeAttribute"); tc.attribute_name = "rest"
    attr = lambda name: (lambda a: (setattr(a, "attribute_name", name), a)[1])(N.new("ShaderNodeAttribute"))
    nail, knuck, crease, ft = attr("nail"), attr("knuck"), attr("crease"), attr("ft")

    def math_(op, a, b=None, c=None):
        x = N.new("ShaderNodeMath"); x.operation = op
        for i, v in enumerate((a, b, c)):
            if v is None: continue
            if isinstance(v, (int, float)): x.inputs[i].default_value = v
            else: L.new(v, x.inputs[i])
        return x.outputs[0]

    def mix(fac, a, b, kind="RGBA", blend="MIX"):
        x = N.new("ShaderNodeMix"); x.data_type = kind
        if kind == "RGBA": x.blend_type = blend
        L.new(fac, x.inputs["Factor"]) if not isinstance(fac, float) else setattr(x.inputs["Factor"], "default_value", fac)
        for sock, v in (("A", a), ("B", b)):
            if isinstance(v, tuple): x.inputs[sock].default_value = (*v, 1) if kind == "RGBA" else v
            elif isinstance(v, float): x.inputs[sock].default_value = v
            else: L.new(v, x.inputs[sock])
        return x.outputs["Result"]

    def noise(scale, detail=4, rough=0.5, vec=None):
        t = N.new("ShaderNodeTexNoise"); t.inputs["Scale"].default_value = scale
        t.inputs["Detail"].default_value = detail; t.inputs["Roughness"].default_value = rough
        L.new(vec or tc.outputs["Vector"], t.inputs["Vector"]); return t.outputs["Fac"]

    def band(v, lo, hi):
        r = N.new("ShaderNodeMapRange"); r.inputs["From Min"].default_value = lo; r.inputs["From Max"].default_value = hi
        L.new(v, r.inputs["Value"]); return r.outputs["Result"]

    # ---- albedo
    ramp = N.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.33, 0.175, 0.12, 1)
    ramp.color_ramp.elements[1].color = (0.46, 0.27, 0.19, 1)
    L.new(noise(48, 6), ramp.inputs["Fac"])
    col = ramp.outputs["Color"]
    col = mix(math_("MULTIPLY", band(noise(14, 3), 0.45, 0.75), 0.35), col, (0.42, 0.15, 0.12))        # blotchy flush
    col = mix(math_("MULTIPLY", band(noise(420, 2), 0.62, 0.72), 0.22), col, (0.25, 0.13, 0.08))       # freckles
    col = mix(math_("MULTIPLY", knuck.outputs["Fac"], 0.75), col, (0.40, 0.155, 0.13))                 # knuckles
    tip = band(ft.outputs["Fac"], 0.80, 1.0)
    col = mix(math_("MULTIPLY", tip, 0.45), col, (0.43, 0.17, 0.14))                                   # fingertips
    col = mix(crease.outputs["Fac"], col, (0.58, 0.47, 0.45), blend="MULTIPLY")
    col = mix(nail.outputs["Fac"], col, (0.62, 0.42, 0.38))
    L.new(col, p.inputs["Base Color"])

    # ---- specular: broad lobe varies, knuckles drier, nails glossy; a thin oily coat in patches
    r = band(noise(120), 0.0, 1.0)
    rm = N.new("ShaderNodeMapRange"); rm.inputs["To Min"].default_value = 0.36; rm.inputs["To Max"].default_value = 0.52
    L.new(r, rm.inputs["Value"])
    rr = mix(knuck.outputs["Fac"], rm.outputs["Result"], 0.6, "FLOAT")
    rr = mix(nail.outputs["Fac"], rr, 0.14, "FLOAT")
    L.new(rr, p.inputs["Roughness"])
    oil = math_("MULTIPLY", band(noise(26, 3), 0.35, 0.8), 0.22)
    L.new(mix(nail.outputs["Fac"], oil, 0.75, "FLOAT"), p.inputs["Coat Weight"])

    # ---- relief
    v = tc.outputs["Vector"]
    # pores: small pits
    vor = N.new("ShaderNodeTexVoronoi"); vor.inputs["Scale"].default_value = 2600; vor.feature = "F1"
    L.new(v, vor.inputs["Vector"])
    pores = math_("POWER", math_("MINIMUM", math_("MULTIPLY", vor.outputs["Distance"], 2.2), 1.0), 0.5)
    # skin lines: two sets of wobbly stripes ~0.9 mm apart crossing at about 70 degrees
    def stripes(axis, period, seed):
        sep = N.new("ShaderNodeSeparateXYZ"); L.new(v, sep.inputs[0])
        a = math_("ADD", math_("MULTIPLY", sep.outputs[axis[0]], axis[1]), math_("MULTIPLY", sep.outputs[axis[2]], axis[3]))
        a = math_("ADD", a, math_("MULTIPLY", noise(300, 2, vec=None), 0.0009 + 0.0001 * seed))
        s_ = math_("SINE", math_("MULTIPLY", a, 2 * math.pi / period))
        return math_("POWER", math_("MULTIPLY_ADD", s_, 0.5, 0.5), 3.0)
    l1 = stripes((0, 0.82, 1, 0.57), 0.0009, 1)
    l2 = stripes((0, 0.82, 1, -0.57), 0.0011, 2)
    lines = math_("MULTIPLY", math_("MAXIMUM", l1, l2), band(noise(9, 2), 0.3, 0.9))
    fine = math_("ADD", math_("MULTIPLY", pores, 0.6), math_("MULTIPLY", lines, -0.5))
    fine = math_("ADD", fine, math_("MULTIPLY", noise(700, 6), 0.35))
    b1 = N.new("ShaderNodeBump"); b1.inputs["Distance"].default_value = 0.00010
    L.new(fine, b1.inputs["Height"])
    L.new(mix(nail.outputs["Fac"], 0.55, 0.05, "FLOAT"), b1.inputs["Strength"])
    # joint wrinkles: bands across the finger at each knuckle, wobbled
    wob = math_("MULTIPLY_ADD", noise(160, 3), 0.0014, ft.outputs["Fac"])
    cs = math_("COSINE", math_("MULTIPLY", wob, 2 * math.pi / 0.0017))
    wk = math_("MULTIPLY", math_("POWER", math_("MULTIPLY_ADD", cs, 0.5, 0.5), 3.0), knuck.outputs["Fac"])
    wk = math_("MULTIPLY", wk, band(noise(40, 2), 0.25, 0.75))
    h2 = math_("MULTIPLY", math_("MULTIPLY_ADD", crease.outputs["Fac"], -0.8, wk), -1.0)
    b2 = N.new("ShaderNodeBump"); b2.inputs["Distance"].default_value = 0.00032; b2.inputs["Strength"].default_value = 0.85
    L.new(h2, b2.inputs["Height"]); L.new(b1.outputs["Normal"], b2.inputs["Normal"])
    L.new(b2.outputs["Normal"], p.inputs["Normal"])
    L.new(b2.outputs["Normal"], p.inputs["Coat Normal"])
    return m


def sculpt_hands(ob, arm, sides=(".L", ".R")):
    """Knuckles, tendons, joint creases and nail plates as real displacement, plus shader masks."""
    me = ob.data
    n = len(me.vertices)
    co = np.empty(n * 3); me.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
    nor = np.empty(n * 3); me.vertex_normals.foreach_get("vector", nor); nor = nor.reshape(-1, 3)
    need = {f"finger{i}-{j}{S}" for i in range(1, 6) for j in (1, 2, 3) for S in sides} | \
           {f"metacarpal{k}{S}" for k in range(1, 5) for S in sides} | {f"wrist{S}" for S in sides}
    gi = {g.index: g.name for g in ob.vertex_groups if g.name in need}
    Wf = {name: np.zeros(n, np.float32) for name in need}
    for v in me.vertices:
        for g in v.groups:
            nm = gi.get(g.group)
            if nm: Wf[nm][v.index] = g.weight
    disp = np.zeros(n); knuck = np.zeros(n); crease = np.zeros(n); nail = np.zeros(n); ft = np.zeros(n)
    best = np.full(n, 1e9)
    for S in sides:
        W = {k[:-len(S)]: v for k, v in Wf.items() if k.endswith(S)}
        co, nor = _hand(me, arm, S, W, co, nor, disp, knuck, crease, nail, ft, best)
    co += nor * disp[:, None]
    me.vertices.foreach_set("co", co.ravel())
    for name, arr in (("nail", nail), ("knuck", knuck), ("crease", crease), ("ft", ft)):
        a = me.attributes.get(name) or me.attributes.new(name, "FLOAT", "POINT")
        a.data.foreach_set("value", arr.astype(np.float32))
    me.update()


def _hand(me, arm, S, W, co, nor, disp, knuck, crease, nail, ft, best):
    n = len(co)
    # slimmer, more tapered fingers: pull finger skin toward the bone axis
    delta = np.zeros((n, 3))
    for i in (1, 2, 3, 4, 5):
        for j in (1, 2, 3):
            b = arm.bones[f"finger{i}-{j}" + S]
            h = np.array(b.head_local); Y = np.array(b.matrix_local.to_3x3().col[1])
            r = co - h
            perp = r - np.outer(r @ Y, Y)
            k = (0.90 if i > 1 else 0.94) - 0.03 * (j - 1)
            delta += perp * (1 - k) * W[f"finger{i}-{j}"][:, None]
    co -= delta
    me.vertices.foreach_set("co", co.ravel()); me.update()
    nor = np.empty(n * 3); me.vertex_normals.foreach_get("vector", nor); nor = nor.reshape(-1, 3)

    def fr(bn):
        b = arm.bones[bn + S]; M = b.matrix_local.to_3x3()
        return np.array(b.head_local), np.array(M.col[0]), np.array(M.col[1]), np.array(M.col[2]), b.length

    def local(bn):
        h, X, Y, Z, L = fr(bn)
        r = co - h
        return r @ Z, r @ Y, r @ X, -(nor @ X), L      # lateral, axial, palmward, back-facing (palm side = +X)

    sm = lambda e0, e1, x: np.clip((x - e0) / (e1 - e0), 0, 1) ** 2 * (3 - 2 * np.clip((x - e0) / (e1 - e0), 0, 1))
    joints = []   # (child bone, parent bone, bump amp, sigma, crease depth, kind)
    for i in (2, 3, 4, 5):
        joints += [(f"finger{i}-1", f"metacarpal{i - 1}", 0.0011, 0.0065, 0.00045, "mcp"),
                   (f"finger{i}-2", f"finger{i}-1", 0.0007, 0.0045, 0.0006, "pip"),
                   (f"finger{i}-3", f"finger{i}-2", 0.00035, 0.0035, 0.0005, "dip")]
    joints += [("finger1-2", "finger1-1", 0.0008, 0.0055, 0.0004, "mcp"),
               ("finger1-3", "finger1-2", 0.0004, 0.004, 0.0005, "dip")]
    for child, parent, amp, sig, cd, kind in joints:
        xc, t, zc, back, L = local(child)
        mask = np.clip((W[child] + W[parent]) * 1.4, 0, 1)
        b = np.clip(back, 0, 1); pm = np.clip(-back, 0, 1)
        g = np.exp(-(t / sig) ** 2)
        lat = np.exp(-(xc / 0.0065) ** 2)
        disp += amp * g * lat * b ** 1.5 * mask                                   # bony prominence
        disp -= cd * np.exp(-((t + 0.0006) / 0.0014) ** 2) * pm ** 2 * mask       # palmar crease
        k = np.exp(-(t / (sig * 1.1)) ** 2) * b * mask * (0.6 if kind == "mcp" else 1.0)
        np.maximum(knuck, k, out=knuck)
        np.maximum(crease, np.exp(-((t + 0.0006) / 0.0016) ** 2) * pm * mask, out=crease)
        d = np.abs(t) + (1 - mask) * 1e3
        sel = d < best
        best[sel] = d[sel]; ft[sel] = t[sel]
    # extensor tendons on the back of the hand
    for k in (1, 2, 3, 4):
        xc, t, zc, back, L = local(f"metacarpal{k}")
        win = sm(0.1, 0.35, t / L) * (1 - sm(0.75, 0.95, t / L))
        disp += 0.00045 * np.exp(-(xc / 0.0026) ** 2) * win * np.clip(back, 0, 1) ** 2 * np.clip(W[f"metacarpal{k}"] + W["wrist"], 0, 1)
    # nail plates
    for i in (1, 2, 3, 4, 5):
        xc, t, zc, back, L = local(f"finger{i}-3")
        u = t / L
        m = sm(0.52, 0.66, back) * sm(0.40, 0.47, u) * (1 - sm(1.02, 1.12, u)) * (W[f"finger{i}-3"] > 0.4)
        np.maximum(nail, m, out=nail)
    edge = np.clip(nail * (1 - nail) * 4, 0, 1)
    disp += (0.00022 * nail - 0.00012 * edge) * (W["finger1-3"] + W["finger2-3"] + W["finger3-3"] + W["finger4-3"] + W["finger5-3"] > 0.3)
    return co, nor

