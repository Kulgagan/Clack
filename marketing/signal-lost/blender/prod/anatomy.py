"""Skin shading and sculpted hand anatomy shared by the person builder.

sculpt_hands() works on a densified, rigged skin mesh in rest pose: slims the fingers, adds knuckles,
extensor tendons, joint creases and nail plates as real displacement, and writes shader masks
(nail, knuck, crease, ft). skin_material() reads those masks plus a static "rest" position attribute.
Bone convention (MakeHuman rig as built here): Y along the bone, X to the palm side, Z the flexion axis.
"""
import bpy, math
import numpy as np


def skin_material():
    m = bpy.data.materials.new("skin")
    nt = m.node_tree; N = nt.nodes; L = nt.links
    p = N["Principled BSDF"]
    p.subsurface_method = "RANDOM_WALK_SKIN"
    p.inputs["Subsurface Weight"].default_value = 1.0
    p.inputs["Subsurface Radius"].default_value = (1.0, 0.37, 0.19)
    p.inputs["Subsurface Scale"].default_value = 0.0036
    p.inputs["Subsurface IOR"].default_value = 1.4
    p.inputs["Specular IOR Level"].default_value = 0.5
    p.inputs["Coat Roughness"].default_value = 0.3
    tc = N.new("ShaderNodeAttribute"); tc.attribute_name = "rest"
    attr = lambda name: (lambda a: (setattr(a, "attribute_name", name), a)[1])(N.new("ShaderNodeAttribute"))
    nail, knuck, crease, ft = attr("nail"), attr("knuck"), attr("crease"), attr("ft")

    def mix(fac, a, b, kind="RGBA", blend="MIX"):
        x = N.new("ShaderNodeMix"); x.data_type = kind
        if kind == "RGBA": x.blend_type = blend
        L.new(fac, x.inputs["Factor"]) if not isinstance(fac, float) else setattr(x.inputs["Factor"], "default_value", fac)
        for sock, v in (("A", a), ("B", b)):
            if isinstance(v, tuple): x.inputs[sock].default_value = (*v, 1) if kind == "RGBA" else v
            elif isinstance(v, float): x.inputs[sock].default_value = v
            else: L.new(v, x.inputs[sock])
        return x.outputs["Result"]

    def noise(scale, detail=4, rough=0.5):
        t = N.new("ShaderNodeTexNoise"); t.inputs["Scale"].default_value = scale
        t.inputs["Detail"].default_value = detail; t.inputs["Roughness"].default_value = rough
        L.new(tc.outputs["Vector"], t.inputs["Vector"]); return t.outputs["Fac"]

    # albedo: mottled tone, redder knuckles, darker creases, pink nails
    ramp = N.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.40, 0.235, 0.17, 1)
    ramp.color_ramp.elements[1].color = (0.50, 0.32, 0.24, 1)
    L.new(noise(55, 6), ramp.inputs["Fac"])
    freck = N.new("ShaderNodeMapRange"); freck.inputs["From Min"].default_value = 0.62; freck.inputs["From Max"].default_value = 0.72
    L.new(noise(420, 2), freck.inputs["Value"])
    fm = N.new("ShaderNodeMath"); fm.operation = "MULTIPLY"; fm.inputs[1].default_value = 0.18
    L.new(freck.outputs["Result"], fm.inputs[0])
    col = mix(fm.outputs[0], ramp.outputs["Color"], (0.30, 0.16, 0.10))
    km = N.new("ShaderNodeMath"); km.operation = "MULTIPLY"; km.inputs[1].default_value = 0.55
    L.new(knuck.outputs["Fac"], km.inputs[0])
    col = mix(km.outputs[0], col, (0.40, 0.19, 0.15))
    col = mix(crease.outputs["Fac"], col, (0.62, 0.52, 0.50), blend="MULTIPLY")
    col = mix(nail.outputs["Fac"], col, (0.60, 0.40, 0.36))
    L.new(col, p.inputs["Base Color"])
    # roughness: skin 0.4-0.55, knuckles drier, nails glossy
    rmap = N.new("ShaderNodeMapRange"); rmap.inputs["To Min"].default_value = 0.40; rmap.inputs["To Max"].default_value = 0.55
    L.new(noise(140), rmap.inputs["Value"])
    r = mix(knuck.outputs["Fac"], rmap.outputs["Result"], 0.62, "FLOAT")
    r = mix(nail.outputs["Fac"], r, 0.16, "FLOAT")
    L.new(r, p.inputs["Roughness"])
    L.new(mix(nail.outputs["Fac"], 0.06, 0.7, "FLOAT"), p.inputs["Coat Weight"])
    # micro relief: pores + fine noise
    vor = N.new("ShaderNodeTexVoronoi"); vor.inputs["Scale"].default_value = 1700
    L.new(tc.outputs["Vector"], vor.inputs["Vector"])
    add = N.new("ShaderNodeMath"); add.operation = "ADD"
    L.new(vor.outputs["Distance"], add.inputs[0]); L.new(noise(520, 8), add.inputs[1])
    bump = N.new("ShaderNodeBump"); bump.inputs["Distance"].default_value = 0.00018
    L.new(add.outputs["Value"], bump.inputs["Height"])
    L.new(mix(nail.outputs["Fac"], 0.2, 0.03, "FLOAT"), bump.inputs["Strength"])
    # knuckle wrinkles: bands across the finger at each joint, wobbled by noise
    wob = N.new("ShaderNodeMath"); wob.operation = "MULTIPLY_ADD"
    L.new(noise(160, 3), wob.inputs[0]); wob.inputs[1].default_value = 0.0012
    L.new(ft.outputs["Fac"], wob.inputs[2])
    ph = N.new("ShaderNodeMath"); ph.operation = "MULTIPLY"; ph.inputs[1].default_value = 2 * math.pi / 0.0016
    L.new(wob.outputs[0], ph.inputs[0])
    cs = N.new("ShaderNodeMath"); cs.operation = "COSINE"; L.new(ph.outputs[0], cs.inputs[0])
    c1 = N.new("ShaderNodeMath"); c1.operation = "MULTIPLY_ADD"; c1.inputs[1].default_value = 0.5; c1.inputs[2].default_value = 0.5
    L.new(cs.outputs[0], c1.inputs[0])
    pw = N.new("ShaderNodeMath"); pw.operation = "POWER"; pw.inputs[1].default_value = 4.0
    L.new(c1.outputs[0], pw.inputs[0])
    wk = N.new("ShaderNodeMath"); wk.operation = "MULTIPLY"
    L.new(pw.outputs[0], wk.inputs[0]); L.new(knuck.outputs["Fac"], wk.inputs[1])
    cr = N.new("ShaderNodeMath"); cr.operation = "MULTIPLY_ADD"; cr.inputs[1].default_value = -0.8
    L.new(crease.outputs["Fac"], cr.inputs[0]); L.new(wk.outputs[0], cr.inputs[2])
    ng = N.new("ShaderNodeMath"); ng.operation = "MULTIPLY"; ng.inputs[1].default_value = -1.0
    L.new(cr.outputs[0], ng.inputs[0])
    bump2 = N.new("ShaderNodeBump"); bump2.inputs["Distance"].default_value = 0.00022; bump2.inputs["Strength"].default_value = 0.7
    L.new(ng.outputs[0], bump2.inputs["Height"]); L.new(bump.outputs["Normal"], bump2.inputs["Normal"])
    L.new(bump2.outputs["Normal"], p.inputs["Normal"])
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

