"""The rigged passenger (assets/person.blend, built by build_body.py) and posing helpers.

Poses are set in armature space by assigning pose-bone matrices: legs and arms use an analytic two-bone
solve, the hand orientation is exact (the wrist bone absorbs the difference to the forearm), fingers are
FK curls with optional IK to a fingertip target.
Finger bones: Y along the bone, X to the palm side, Z the flexion axis (negative Z rotation = curl).
The character faces -Y in armature space.
"""
import bpy, os, math
from mathutils import Vector, Matrix, Quaternion
from .common import ASSETS

PERSON = os.path.join(ASSETS, "person.blend")
PARTS = ("person_skin", "person_hoodie", "person_hood", "person_jeans")


def _frame(fwd, palm):
    f = Vector(fwd).normalized()
    n = Vector(palm)
    n = (n - f * n.dot(f)).normalized()
    return Matrix((f, n.cross(f), n)).transposed()


def _fabric_folds(ob):
    """Soft folds and puckers in the cotton fleece, so the hood is not a smooth shell. UV-mapped, so the
    folds stay put on the cloth as the armature moves it; added after the subdivision for fine detail."""
    big = bpy.data.textures.new(ob.name + "_folds", "CLOUDS"); big.noise_scale = 0.10; big.noise_depth = 2
    fine = bpy.data.textures.new(ob.name + "_pucker", "CLOUDS"); fine.noise_scale = 0.025; fine.noise_depth = 1
    sub = next((i for i, m in enumerate(ob.modifiers) if m.type == "SUBSURF"), None)
    for tex, st in ((big, 0.010), (fine, 0.0022)):
        md = ob.modifiers.new(tex.name, "DISPLACE")
        md.texture = tex; md.texture_coords = "UV"; md.strength = st; md.mid_level = 0.5
        if sub is not None:
            bpy.context.view_layer.objects.active = ob
            with bpy.context.temp_override(object=ob):
                bpy.ops.object.modifier_move_to_index(modifier=md.name, index=sub + 1)
            sub += 1


def two_bone(S, W, a, b, pole):
    d = W - S
    L = min(max(d.length, abs(a - b) + 1e-4), a + b - 1e-4)
    dn = d.normalized()
    x = (a * a - b * b + L * L) / (2 * L)
    h = math.sqrt(max(a * a - x * x, 0.0))
    p = pole - S
    p = (p - dn * p.dot(dn)).normalized()
    return S + dn * x + p * h, d.length > a + b


class Person:
    def __init__(self, c, name="person"):
        with bpy.data.libraries.load(PERSON, link=False) as (src, dst):
            dst.objects = ["person_rig", *PARTS]
        self.rig = dst.objects[0]
        self.parts = dst.objects[1:]
        for ob in dst.objects:
            c.objects.link(ob)
        # the skin shader lives in anatomy.py: rebuild it so shading changes need no new person.blend
        from .anatomy import skin_material
        skin = skin_material()
        for ob in self.parts:
            if ob.name.startswith("person_skin"):
                for i, sl in enumerate(ob.material_slots): ob.data.materials[i] = skin
        for ob in self.parts:
            if ob.name in ("person_hood", "person_hoodie"):
                _fabric_folds(ob)
        self.c = c
        self.pb = self.rig.pose.bones
        self.B = self.rig.data.bones
        for p in self.pb:
            p.rotation_mode = "XYZ" if p.name.startswith(("finger", "metacarpal")) else "QUATERNION"
        self.rest = {b.name: b.matrix_local.copy() for b in self.B}
        self.targets = {}
        self.spread_sign = {".L": -1.0, ".R": 1.0}
        self._hand_rest = {}
        for S in (".L", ".R"):
            kn = sum((self.B[f"finger{i}-1" + S].head_local for i in (2, 3, 4, 5)), Vector()) / 4
            palm = sum((self.B[f"metacarpal{i}" + S].matrix_local.to_3x3().col[0] for i in (1, 2, 3, 4)), Vector())
            fore = (self.B["wrist" + S].head_local - self.B["lowerarm01" + S].head_local).normalized()
            self._hand_rest[S] = (_frame(kn - self.B["wrist" + S].head_local, palm), fore)

    # ------------------------------------------------------------------ basics
    def _upd(self):
        bpy.context.view_layer.update()

    def head(self, n):
        return self.pb[n].matrix.translation.copy()

    def to_arm(self, p):
        return self.rig.matrix_world.inverted() @ Vector(p)

    def dir_to_arm(self, d):
        return (self.rig.matrix_world.inverted().to_3x3() @ Vector(d)).normalized()

    def world(self, p):
        return self.rig.matrix_world @ Vector(p)

    def set_bone(self, n, R, head=None):
        h = self.head(n) if head is None else Vector(head)
        self.pb[n].matrix = Matrix.Translation(h) @ (R @ self.rest[n].to_3x3()).to_4x4()
        self._upd()

    def rotate(self, n, R):
        """Rotate a bone (and its children) about its head by R, in armature space."""
        m = self.pb[n].matrix.copy()
        self.pb[n].matrix = Matrix.Translation(m.translation) @ (R @ m.to_3x3()).to_4x4()
        self._upd()

    def reset(self):
        for p in self.pb:
            p.location = (0, 0, 0); p.rotation_quaternion = Quaternion(); p.rotation_euler = (0, 0, 0)
        self._upd()

    # ------------------------------------------------------------------ placement & body
    def place(self, hip, facing=(1, 0, 0)):
        """Put the pelvis (root bone head) at `hip` (world), facing a horizontal direction."""
        d = Vector(facing).normalized()
        a = math.atan2(d.x, -d.y)
        R = Matrix.Rotation(a, 4, "Z")
        root = self.B["root"].head_local
        self.rig.matrix_world = Matrix.Translation(Vector(hip) - (R @ root.to_4d()).to_3d()) @ R
        self._upd()

    def leg(self, S, ankle_world, knee_hint_world):
        H = self.head("upperleg01" + S)
        A = self.to_arm(ankle_world)
        r = self.rest
        a = (r["lowerleg01" + S].translation - r["upperleg01" + S].translation).length
        b = (r["foot" + S].translation - r["lowerleg01" + S].translation).length
        K, out = two_bone(H, A, a, b, self.to_arm(knee_hint_world))
        R1 = (r["lowerleg01" + S].translation - r["upperleg01" + S].translation).normalized().rotation_difference((K - H).normalized()).to_matrix()
        self.set_bone("upperleg01" + S, R1, H)
        self.set_bone("upperleg02" + S, R1, H + R1 @ (r["upperleg02" + S].translation - r["upperleg01" + S].translation))
        R2 = (r["foot" + S].translation - r["lowerleg01" + S].translation).normalized().rotation_difference((A - K).normalized()).to_matrix()
        self.set_bone("lowerleg01" + S, R2, K)
        self.set_bone("lowerleg02" + S, R2, K + R2 @ (r["lowerleg02" + S].translation - r["lowerleg01" + S].translation))
        self.set_bone("foot" + S, Matrix.Identity(3), K + R2 @ (r["foot" + S].translation - r["lowerleg01" + S].translation))

    def lean(self, deg, side_deg=0.0):
        """Forward lean of the upper body, spread over the spine (armature X = character's left)."""
        for n, f in (("spine05", 0.45), ("spine04", 0.2), ("spine03", 0.2), ("spine02", 0.15)):
            self.rotate(n, Matrix.Rotation(math.radians(deg * f), 3, "X") @ Matrix.Rotation(math.radians(side_deg * f), 3, "Y"))

    def look(self, pitch, yaw=0.0, roll=0.0):
        """Head pitch (+ looks down), yaw (+ turns to the character's left)."""
        for n, f in (("neck01", 0.35), ("neck02", 0.25), ("head", 0.4)):
            self.rotate(n, Matrix.Rotation(math.radians(yaw * f), 3, "Z") @ Matrix.Rotation(math.radians(pitch * f), 3, "X")
                        @ Matrix.Rotation(math.radians(roll * f), 3, "Y"))

    def shrug(self, S, deg):
        self.rotate("clavicle" + S, Matrix.Rotation(math.radians(deg) * (1 if S == ".L" else -1), 3, "Y"))

    # ------------------------------------------------------------------ arms & hands
    def arm(self, S, wrist_world, fwd, palm=(0, 0, -1), elbow_hint_world=None):
        """Wrist at wrist_world, knuckles toward fwd, palm facing palm (world). Returns True if out of reach."""
        r = self.rest
        Sh = self.head("upperarm01" + S)
        Wt = self.to_arm(wrist_world)
        a = (r["lowerarm01" + S].translation - r["upperarm01" + S].translation).length
        b = (r["wrist" + S].translation - r["lowerarm01" + S].translation).length
        hint = self.to_arm(elbow_hint_world) if elbow_hint_world is not None else Sh + Vector((0.25 if S == ".L" else -0.25, 0.1, -0.3))
        E, out = two_bone(Sh, Wt, a, b, hint)
        rest_hand, rest_fore = self._hand_rest[S]
        O = _frame(self.dir_to_arm(fwd), self.dir_to_arm(palm)) @ rest_hand.inverted()
        f = (Wt - E).normalized()
        Rf = (O @ rest_fore).rotation_difference(f).to_matrix() @ O
        Ru = (r["lowerarm01" + S].translation - r["upperarm01" + S].translation).normalized().rotation_difference((E - Sh).normalized()).to_matrix()
        self.set_bone("upperarm01" + S, Ru, Sh)
        self.set_bone("upperarm02" + S, Ru, Sh + Ru @ (r["upperarm02" + S].translation - r["upperarm01" + S].translation))
        # forearm twist: lowerarm01 takes half of the pronation, lowerarm02 all of it
        Rnt = rest_fore.rotation_difference(f).to_matrix()
        q = (Rf @ Rnt.inverted()).to_quaternion()
        Rm = Quaternion().slerp(q, 0.5).to_matrix() @ Rnt
        self.set_bone("lowerarm01" + S, Rm, E)
        self.set_bone("lowerarm02" + S, Rf, E + Rf @ (r["lowerarm02" + S].translation - r["lowerarm01" + S].translation))
        self.set_bone("wrist" + S, O, E + Rf @ (r["wrist" + S].translation - r["lowerarm01" + S].translation))
        return out

    def curl(self, S, finger, a1, a2=None, a3=None, spread=0.0, twist=0.0):
        a2 = a1 if a2 is None else a2
        a3 = a2 * 0.8 if a3 is None else a3
        for j, a in enumerate((a1, a2, a3), 1):
            p = self.pb[f"finger{finger}-{j}{S}"]
            p.rotation_euler = (math.radians(spread) * self.spread_sign[S] if j == 1 else 0.0,
                                math.radians(twist) if j == 1 else 0.0, -math.radians(a))

    def relax(self, S, amount=1.0, thumb=1.0):
        for f, (a1, a2, a3, sp) in {2: (22, 38, 22, 5), 3: (26, 42, 24, 0), 4: (30, 46, 26, -4), 5: (34, 46, 24, -9)}.items():
            self.curl(S, f, a1 * amount, a2 * amount, a3 * amount, sp)
        self.curl(S, 1, 8 * thumb, 14 * thumb, 10 * thumb)

    def ik(self, S, finger, target_world):
        key = (S, finger)
        e = self.targets.get(key)
        if e is None:
            e = bpy.data.objects.new(f"ik{S}{finger}", None)
            e.empty_display_size = 0.004
            self.c.objects.link(e)
            k = self.pb[f"finger{finger}-3{S}"].constraints.new("IK")
            k.target = e; k.chain_count = 3; k.use_tail = True; k.iterations = 200
            for j in (1, 2, 3):
                p = self.pb[f"finger{finger}-{j}{S}"]
                p.lock_ik_y = True
                p.use_ik_limit_z = True; p.ik_min_z = math.radians(-100); p.ik_max_z = math.radians(8)
                if j == 1:
                    p.use_ik_limit_x = True; p.ik_min_x = math.radians(-12); p.ik_max_x = math.radians(12)
                else:
                    p.lock_ik_x = True
            self.targets[key] = e
        e.location = Vector(target_world)
        return e

    def ik_off(self, S, finger, off=True):
        k = self.pb[f"finger{finger}-3{S}"].constraints.get("IK")
        if k: k.influence = 0.0 if off else 1.0

    def tip(self, S, finger):
        self._upd()
        return self.rig.matrix_world @ self.pb[f"finger{finger}-3{S}"].tail

    # ------------------------------------------------------------------ animation
    def key(self, frame):
        for p in self.pb:
            p.keyframe_insert("location", frame=frame)
            if p.rotation_mode == "QUATERNION":
                p.keyframe_insert("rotation_quaternion", frame=frame)
            else:
                p.keyframe_insert("rotation_euler", frame=frame)
        for e in self.targets.values():
            e.keyframe_insert("location", frame=frame)
        for p in self.pb:
            for k in p.constraints:
                k.keyframe_insert("influence", frame=frame)
