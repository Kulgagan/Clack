"""Assemble the production scene: carriage, laptop, passenger, exterior, rain, props, render settings."""
import bpy, bmesh, math, os, addon_utils
from mathutils import Vector, Matrix
from .common import coll, link, principled, emission, screen_material, ROOT, look_at
from .carriage import Carriage, TABLE_Z
from .laptop import Laptop
from .person import Person
from .exterior import Exterior, rain

LAPTOP_AT = Vector((-0.21, -1.02, TABLE_Z))
HIP = Vector((-0.70, -1.06, 0.565))
SCREENS = os.path.join(ROOT, "screens")


def lathe(name, prof, mat, c, steps=64, subd=1):
    bm = bmesh.new()
    vs = [bm.verts.new((r, 0, z)) for r, z in prof]
    edges = [bm.edges.new((vs[i], vs[i + 1])) for i in range(len(vs) - 1)]
    bmesh.ops.spin(bm, geom=vs + edges, cent=(0, 0, 0), axis=(0, 0, 1), angle=2 * math.pi, steps=steps, use_duplicate=False)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    for p in me.polygons: p.use_smooth = True
    me.materials.append(mat)
    ob = link(bpy.data.objects.new(name, me), c)
    if subd:
        s = ob.modifiers.new("subd", "SUBSURF"); s.levels = 1; s.render_levels = subd
    return ob


def paper_mat(name, color, rough=0.55, bump=0.08):
    m = principled(name, color, rough, spec=0.3)
    nt = m.node_tree; N = nt.nodes; L = nt.links; p = N["Principled BSDF"]
    tc = N.new("ShaderNodeTexCoord")
    nz = N.new("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value = 600; nz.inputs["Detail"].default_value = 6
    L.new(tc.outputs["Object"], nz.inputs["Vector"])
    b = N.new("ShaderNodeBump"); b.inputs["Strength"].default_value = bump; b.inputs["Distance"].default_value = 0.0002
    L.new(nz.outputs["Fac"], b.inputs["Height"]); L.new(b.outputs["Normal"], p.inputs["Normal"])
    return m


def coffee_cup(loc, c):
    root = link(bpy.data.objects.new("cup", None), c)
    cup = paper_mat("cup_paper", (0.78, 0.76, 0.72), 0.5)
    kraft = paper_mat("cup_sleeve", (0.30, 0.19, 0.11), 0.75, 0.25)
    lid_m = principled("cup_lid", (0.80, 0.80, 0.78), 0.32, spec=0.5)
    body = lathe("cup_body", [(0.0, 0.0005), (0.0262, 0.0005), (0.0272, 0.003), (0.0398, 0.108), (0.0405, 0.1095)], cup, c)
    sleeve = lathe("cup_sleeve", [(0.0305, 0.032), (0.0322, 0.033), (0.0362, 0.078), (0.0345, 0.079)], kraft, c)
    lid = lathe("cup_lid", [(0.0, 0.1215), (0.020, 0.1215), (0.030, 0.1185), (0.0365, 0.1185), (0.0405, 0.1165),
                            (0.0432, 0.1125), (0.0430, 0.1075), (0.0405, 0.1060)], lid_m, c)
    for ob in (body, sleeve, lid): ob.parent = root
    root.location = loc
    return root


def phone(loc, rot, c):
    from .common import slab, rounded_rect
    glass = principled("phone_glass", (0.005, 0.005, 0.006), 0.05, spec=0.6)
    frame = principled("phone_frame", (0.25, 0.25, 0.27), 0.3, metal=1.0)
    root = link(bpy.data.objects.new("phone", None), c)
    a = slab("phone_body", rounded_rect(0.147, 0.0716, 0.011, 8), 0.0, 0.0078, frame, c, bevel=0.0025, bevel_seg=4)
    b = slab("phone_glass", rounded_rect(0.145, 0.0700, 0.010, 8), 0.0078, 0.0080, glass, c, bevel=0.0004)
    for o in (a, b): o.parent = root
    root.location = loc; root.rotation_euler = (0, 0, rot)
    return root


class Scene:
    def __init__(self, screen="screen-diagram.png", sequence_frames=0, rain_on=True):
        addon_utils.enable("cycles", default_set=True)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.preferences.edit.keyframe_new_interpolation_type = "LINEAR"
        self.s = bpy.context.scene
        self.car = Carriage()
        self.ext = Exterior()
        self.screen_mat = screen_material("screen", os.path.join(SCREENS, screen), 0.6, sequence_frames)
        self.lap = Laptop(self.screen_mat, location=LAPTOP_AT)
        self.props = coll("props")
        self.cup = coffee_cup((0.02, -1.27, TABLE_Z), self.props)
        self.phone = phone((0.12, -0.80, TABLE_Z), math.radians(-14), self.props)
        self.person = Person(coll("person"))
        self.rain_c = coll("rain")
        self.beads, self.sliders = rain(self.car.windows[(-1, 0)], self.rain_c) if rain_on else (None, [])
        cam_data = bpy.data.cameras.new("cam"); cam_data.sensor_width = 36
        self.cam = link(bpy.data.objects.new("cam", cam_data), self.s.collection)
        self.s.camera = self.cam
        self.render_settings()

    # ------------------------------------------------------------ passenger
    def sit(self, lean=14, pitch=24):
        p = self.person
        p.reset()
        p.place(HIP, (1, 0, 0))
        for S, dy in ((".L", 0.11), (".R", -0.11)):
            p.leg(S, (HIP.x + 0.44, HIP.y + dy * 1.1, 0.085), (HIP.x + 0.6, HIP.y + dy, 0.9))
        p.lean(lean); p.look(pitch)

    def type_pose(self, lift_l=0.0, lift_r=0.0, curl=0.9, dl=Vector(), dr=Vector()):
        """Both hands on the home row; lift_* raises a wrist (m); dl/dr offset the wrists (world)."""
        p, lap = self.person, self.lap
        F, J = lap.key_world("r2_F"), lap.key_world("r2_J")
        p.arm(".L", F + Vector((-0.095, 0.010, 0.042 + lift_l)) + dl, (1, -0.12, -0.22), (0, -0.25, -1), Vector((-0.8, -0.7, 0.85)))
        p.arm(".R", J + Vector((-0.095, -0.010, 0.042 + lift_r)) + dr, (1, 0.12, -0.22), (0, 0.25, -1), Vector((-0.8, -1.45, 0.85)))
        for S in (".L", ".R"): p.relax(S, curl)

    # ------------------------------------------------------------ camera
    def camera(self, loc, at, lens, fstop=2.8, focus=None, frame=None):
        c = self.cam
        c.location = loc; look_at(c, at)
        c.data.lens = lens
        c.data.dof.use_dof = fstop is not None
        if fstop: c.data.dof.aperture_fstop = fstop
        c.data.dof.focus_distance = (Vector(loc) - Vector(focus if focus is not None else at)).length
        if frame is not None:
            c.keyframe_insert("location", frame=frame); c.keyframe_insert("rotation_euler", frame=frame)
            c.data.keyframe_insert("lens", frame=frame); c.data.dof.keyframe_insert("focus_distance", frame=frame)

    # ------------------------------------------------------------ render
    def render_settings(self, samples=48, res=(1920, 804)):
        s = self.s; r = s.render; cy = s.cycles
        r.engine = "CYCLES"; cy.device = "CPU"
        cy.samples = samples; cy.use_adaptive_sampling = True; cy.adaptive_threshold = 0.02
        cy.use_denoising = True; cy.denoiser = "OPENIMAGEDENOISE"
        cy.max_bounces = 6; cy.diffuse_bounces = 2; cy.glossy_bounces = 3; cy.transmission_bounces = 8
        cy.transparent_max_bounces = 12; cy.volume_bounces = 0
        cy.caustics_reflective = False; cy.caustics_refractive = False; cy.blur_glossy = 1.0
        cy.use_light_tree = True
        r.use_persistent_data = True
        r.resolution_x, r.resolution_y = res; r.resolution_percentage = 100
        r.fps = 24
        r.use_motion_blur = True; r.motion_blur_shutter = 0.5
        r.image_settings.file_format = "PNG"; r.image_settings.color_depth = "16"
        s.view_settings.view_transform = "AgX"; s.view_settings.look = "AgX - Base Contrast"
        r.film_transparent = False
