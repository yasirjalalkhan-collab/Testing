"""Procedural fishermen for Three Lights: lofted torso, tapered limbs, jacket, cap, beard.
A person is a hierarchy of joint empties; poses are Euler angles keyed per frame."""
from __future__ import annotations

from common import *  # noqa: F401,F403


def skin_material(name, tone):
    m = material(name, tone, roughness=0.55)
    p = principled(m)
    p.inputs["Subsurface Weight"].default_value = 0.12
    p.inputs["Subsurface Radius"].default_value = (0.8, 0.35, 0.2)
    return m


def cloth_material(name, colour, rough=0.6, weave=40.0):
    m = material(name, colour, roughness=rough)
    t = m.node_tree
    tc = nd(t, "ShaderNodeTexCoord")
    bump = nd(t, "ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.25
    bump.inputs["Distance"].default_value = 0.004
    t.links.new(fbm(t, tc.outputs["Object"], weave, 4, 0.7), bump.inputs["Height"])
    t.links.new(bump.outputs["Normal"], principled(m).inputs["Normal"])
    return m


def torso(name, mat, parent, h=0.62, w=0.19, d=0.12, hem=0.05):
    """Elliptic loft from the hips (z 0) up to the shoulders (z h)."""
    sections = [(0.0, 1.00, 0.90), (0.12, 0.93, 0.88), (0.30, 0.98, 0.95), (0.46, 1.08, 1.0), (h - 0.05, 1.12, 0.92),
                (h, 0.62, 0.55)]
    verts, faces, seg = [], [], 18
    for z, fw, fd in sections:
        for s in range(seg):
            a = 2 * math.pi * s / seg
            verts.append((d * fd * math.cos(a), w * fw * math.sin(a), z - (hem if z == 0 else 0)))
    for i in range(len(sections) - 1):
        for s in range(seg):
            a, b = i * seg + s, i * seg + (s + 1) % seg
            faces.append((a, b, b + seg, a + seg))
    ob = mesh_object(name, verts, faces, [mat], smooth=True)
    ob.parent = parent
    mod = ob.modifiers.new("Sub", "SUBSURF")
    mod.levels = mod.render_levels = 2
    return ob


def make_person(name, height, jacket, trousers, skin, cap, beard=False, hair=(0.03, 0.025, 0.02), scarf=None):
    k = height / 1.75
    rig = {}
    root = empty(name)                                     # origin on the ground between the feet
    rig["root"] = root
    skin_m = skin_material(name + " skin", skin)
    jac_m = cloth_material(name + " jacket", jacket, 0.5, 60.0)
    tro_m = cloth_material(name + " trousers", trousers, 0.8, 90.0)
    boot_m = material(name + " boots", (0.03, 0.03, 0.03), roughness=0.35, coat=0.2)
    cap_m = cloth_material(name + " cap", cap, 0.85, 120.0)
    hair_m = material(name + " hair", hair, roughness=0.6)
    hip_z = 0.985 * k
    hips = empty(name + " hips", (0, 0, hip_z), root)
    rig["hips"] = hips
    spine = empty(name + " spine", (0, 0, 0.0), hips)
    rig["spine"] = spine
    torso(name + " torso", jac_m, spine, h=0.62 * k, w=0.19 * k, d=0.12 * k)
    ellipsoid(name + " pelvis", (0, 0, -0.04 * k), (0.10 * k, 0.17 * k, 0.10 * k), tro_m, hips)
    neck = empty(name + " neck", (0, 0, 0.62 * k), spine)
    rig["neck"] = neck
    tapered(name + " neck mesh", 0.10 * k, 0.045 * k, 0.05 * k, skin_m, neck, seg=10, rings=2)
    head = empty(name + " head", (0, 0, 0.12 * k), neck)
    rig["head"] = head
    ellipsoid(name + " skull", (0.005 * k, 0, 0.11 * k), (0.095 * k, 0.082 * k, 0.118 * k), skin_m, head)
    ellipsoid(name + " nose", (0.092 * k, 0, 0.095 * k), (0.022 * k, 0.014 * k, 0.034 * k), skin_m, head, seg=10, rings=6)
    for s in (-1, 1):
        ellipsoid(name + f" ear {s}", (0.0, s * 0.082 * k, 0.105 * k), (0.012 * k, 0.008 * k, 0.026 * k), skin_m, head, seg=8, rings=6)
        ellipsoid(name + f" eye {s}", (0.078 * k, s * 0.034 * k, 0.125 * k), (0.012 * k, 0.012 * k, 0.010 * k),
                  material(name + " eye", (0.02, 0.015, 0.012), roughness=0.2), head, seg=8, rings=6)
        ellipsoid(name + f" brow {s}", (0.08 * k, s * 0.036 * k, 0.143 * k), (0.012 * k, 0.026 * k, 0.006 * k), hair_m, head, seg=8, rings=6)
    ellipsoid(name + " cap crown", (-0.004 * k, 0, 0.165 * k), (0.104 * k, 0.092 * k, 0.062 * k), cap_m, head)
    ellipsoid(name + " cap peak", (0.095 * k, 0, 0.148 * k), (0.06 * k, 0.07 * k, 0.008 * k), cap_m, head, seg=16, rings=6)
    if beard:
        ellipsoid(name + " beard", (0.04 * k, 0, 0.045 * k), (0.07 * k, 0.07 * k, 0.07 * k), hair_m, head, seg=16, rings=8)
    ellipsoid(name + " hair back", (-0.03 * k, 0, 0.12 * k), (0.085 * k, 0.082 * k, 0.085 * k), hair_m, head)
    ellipsoid(name + " collar", (0, 0, 0.58 * k), (0.085 * k, 0.15 * k, 0.05 * k), jac_m, spine)
    if scarf:
        sc = cloth_material(name + " scarf", scarf, 0.9, 80.0)
        ellipsoid(name + " scarf wrap", (0, 0, 0.64 * k), (0.075 * k, 0.095 * k, 0.04 * k), sc, spine)
        verts, faces = [], []
        for i in range(10):
            u = i / 9
            verts += [(-0.07 * k - 0.5 * u * k, -0.03 * k, 0.62 * k - 0.15 * u * k), (-0.07 * k - 0.5 * u * k, 0.03 * k, 0.62 * k - 0.15 * u * k)]
        for i in range(9):
            faces.append((2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2))
        tail = mesh_object(name + " scarf tail", verts, faces, [sc], smooth=True)
        tail.modifiers.new("Thick", "SOLIDIFY").thickness = 0.004
        wm = tail.modifiers.new("Wind", "WAVE")
        wm.use_x, wm.use_y, wm.height, wm.width, wm.speed, wm.narrowness = True, False, 0.06, 0.6, 1.6, 1.2
        wm.start_position_x, wm.start_position_y = -0.07 * k, 0.0
        tail.parent = spine
    for s, tag in ((-1, "R"), (1, "L")):
        sh = empty(name + " shoulder " + tag, (0, s * 0.215 * k, 0.55 * k), spine)
        ua = tapered(name + " upper arm " + tag, 0.30 * k, 0.055 * k, 0.045 * k, jac_m, sh)
        el = empty(name + " elbow " + tag, (0, 0, -0.30 * k), sh)
        tapered(name + " forearm " + tag, 0.26 * k, 0.045 * k, 0.036 * k, jac_m, el)
        wr = empty(name + " wrist " + tag, (0, 0, -0.27 * k), el)
        ellipsoid(name + " hand " + tag, (0, 0, -0.06 * k), (0.032 * k, 0.045 * k, 0.075 * k), skin_m, wr, seg=14, rings=8)
        rig["sh" + tag], rig["el" + tag], rig["wr" + tag] = sh, el, wr
        hp = empty(name + " hip " + tag, (0, s * 0.095 * k, 0.0), hips)
        tapered(name + " thigh " + tag, 0.46 * k, 0.085 * k, 0.062 * k, tro_m, hp)
        kn = empty(name + " knee " + tag, (0, 0, -0.46 * k), hp)
        tapered(name + " shin " + tag, 0.42 * k, 0.058 * k, 0.045 * k, tro_m, kn)
        an = empty(name + " ankle " + tag, (0, 0, -0.43 * k), kn)
        ellipsoid(name + " boot " + tag, (0.05 * k, 0, -0.045 * k), (0.12 * k, 0.05 * k, 0.05 * k), boot_m, an, seg=16, rings=8)
        rig["hp" + tag], rig["kn" + tag], rig["an" + tag] = hp, kn, an
    rig["k"] = k
    return rig


def set_pose(rig, frame, pose):
    """pose maps joint-key -> (x, y, z) Euler radians; hips/root also accept 'loc'."""
    for key, val in pose.items():
        ob = rig[key.replace("loc:", "")]
        if key.startswith("loc:"):
            ob.location = val
            ob.keyframe_insert("location", frame=frame)
        else:
            ob.rotation_euler = val
            ob.keyframe_insert("rotation_euler", frame=frame)
