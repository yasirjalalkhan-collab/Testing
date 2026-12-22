"""Fishermen for Three Lights: every garment is one fused, skinned surface (voxel remesh + armature),
driven by a hierarchy of joint empties whose Euler angles are keyed per frame."""
from __future__ import annotations

from common import *  # noqa: F401,F403

ARM_OUT = math.radians(42)                       # rest pose holds the arms away so sleeves do not fuse to the coat


# ---------------------------------------------------------------- materials
def skin_material(name, tone):
    m = material(name, tone, roughness=0.5)
    p = principled(m)
    t = m.node_tree
    p.inputs["Subsurface Weight"].default_value = 0.15
    p.inputs["Subsurface Radius"].default_value = (0.8, 0.35, 0.2)
    p.inputs["Subsurface Scale"].default_value = 0.01
    tc = nd(t, "ShaderNodeTexCoord")
    mix = nd(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(fbm(t, tc.outputs["Object"], 22.0, 6, 0.6), mix.inputs["Factor"])
    mix.inputs["A"].default_value = (*[c * 0.78 for c in tone], 1)
    mix.inputs["B"].default_value = (*[min(1, c * 1.15) for c in tone], 1)
    t.links.new(mix.outputs["Result"], p.inputs["Base Color"])
    bump = nd(t, "ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.25
    bump.inputs["Distance"].default_value = 0.002
    t.links.new(fbm(t, tc.outputs["Object"], 120.0, 4, 0.6), bump.inputs["Height"])
    t.links.new(bump.outputs["Normal"], p.inputs["Normal"])
    return m


def cloth_material(name, colour, rough=0.6, weave=40.0, folds=0.5, coat=0.0):
    m = material(name, colour, roughness=rough, coat=coat)
    t = m.node_tree
    p = principled(m)
    p.inputs["Coat Roughness"].default_value = 0.25
    tc = nd(t, "ShaderNodeTexCoord")
    mp = nd(t, "ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.0, 1.0, 0.45)
    t.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    fold = fbm(t, mp.outputs["Vector"], 9.0, 4, 0.55)
    fine = fbm(t, tc.outputs["Object"], weave * 6, 3, 0.7)
    b1 = nd(t, "ShaderNodeBump")
    b1.inputs["Strength"].default_value = folds
    b1.inputs["Distance"].default_value = 0.03
    t.links.new(fold, b1.inputs["Height"])
    b2 = nd(t, "ShaderNodeBump")
    b2.inputs["Strength"].default_value = 0.2
    b2.inputs["Distance"].default_value = 0.002
    t.links.new(fine, b2.inputs["Height"])
    t.links.new(b1.outputs["Normal"], b2.inputs["Normal"])
    t.links.new(b2.outputs["Normal"], p.inputs["Normal"])
    mix = nd(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(fbm(t, tc.outputs["Object"], 5.0, 6, 0.6), mix.inputs["Factor"])
    mix.inputs["A"].default_value = (*[c * 0.62 for c in colour], 1)
    mix.inputs["B"].default_value = (*[min(1, c * 1.2) for c in colour], 1)
    t.links.new(mix.outputs["Result"], p.inputs["Base Color"])
    return m


# ---------------------------------------------------------------- fused volumes
class Volume:
    """Collects rounded limbs and ellipsoids, then fuses them into one smooth surface."""

    def __init__(self):
        self.v, self.f = [], []

    def grid(self, rings):
        k, seg = len(self.v), len(rings[0])
        for ring in rings:
            self.v += [tuple(p) for p in ring]
        for i in range(len(rings) - 1):
            for s in range(seg):
                a, b = k + i * seg + s, k + i * seg + (s + 1) % seg
                self.f.append((a, b, b + seg, a + seg))
        self.f.append(tuple(k + s for s in range(seg))[::-1])
        self.f.append(tuple(k + (len(rings) - 1) * seg + s for s in range(seg)))

    def ball(self, c, size, rot=None, seg=20, n=12):
        c, rings = Vector(c), []
        for i in range(n + 1):
            th = math.pi * (0.04 + 0.92 * i / n)
            ring = []
            for s in range(seg):
                a = 2 * math.pi * s / seg
                p = Vector((size[0] * math.sin(th) * math.cos(a), size[1] * math.sin(th) * math.sin(a), -size[2] * math.cos(th)))
                ring.append(c + (rot @ p if rot else p))
            rings.append(ring)
        self.grid(rings)

    def limb(self, a, b, ra, rb, bulge=0.05, seg=18, n=8):
        """Capsule from a to b with hemispherical ends."""
        a, b = Vector(a), Vector(b)
        d = b - a
        q = d.to_track_quat("Z", "Y")
        rings = []
        prof = [(-ra * math.cos(x), ra * math.sin(x)) for x in (0.25, 0.7, 1.15)]
        prof += [(d.length * i / n, (ra + (rb - ra) * i / n) * (1 + bulge * math.sin(math.pi * i / n))) for i in range(n + 1)]
        prof += [(d.length + rb * math.cos(x), rb * math.sin(x)) for x in (1.15, 0.7, 0.25)]
        for z, r in prof:
            rings.append([a + q @ Vector((r * math.cos(2 * math.pi * s / seg), r * math.sin(2 * math.pi * s / seg), z)) for s in range(seg)])
        self.grid(rings)

    def loft(self, sections, seg=28):
        """Elliptic sections (z, half depth, half width, x shift)."""
        self.grid([[(x0 + d * math.cos(2 * math.pi * s / seg), w * math.sin(2 * math.pi * s / seg), z) for s in range(seg)]
                   for z, d, w, x0 in sections])

    def build(self, name, mat, voxel=0.012, iters=6, wrinkle=0.0, scale=0.12):
        ob = mesh_object(name, self.v, self.f, [mat], smooth=True)
        rm = ob.modifiers.new("Fuse", "REMESH")
        rm.mode, rm.voxel_size, rm.use_smooth_shade = "VOXEL", voxel, True
        if iters:
            s = ob.modifiers.new("Soften", "SMOOTH")
            s.factor, s.iterations = 0.5, iters
        if wrinkle:
            tex = bpy.data.textures.new(name + " folds", "CLOUDS")
            tex.noise_scale, tex.noise_depth = scale, 3
            dm = ob.modifiers.new("Folds", "DISPLACE")
            dm.texture, dm.strength, dm.mid_level = tex, wrinkle, 0.5
        bpy.context.view_layer.update()
        ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = bpy.data.meshes.new_from_object(ev)
        ob.modifiers.clear()
        ob.data = mesh
        if not mesh.materials:
            mesh.materials.append(mat)
        smooth_all(ob)
        return ob


def seg_dist(p, a, b):
    ab = b - a
    u = max(0.0, min(1.0, (p - a).dot(ab) / max(1e-9, ab.length_squared)))
    return (p - a - ab * u).length


def skin(ob, arm, segs, power=5):
    """Weights from the distance to each bone's segment, blended at the joints."""
    groups = {b: ob.vertex_groups.new(name=b) for b in segs}
    for v in ob.data.vertices:
        w = {b: 1.0 / (seg_dist(v.co, a, c) + 0.004) ** power for b, (a, c) in segs.items()}
        tot = sum(w.values())
        for b, x in w.items():
            if x / tot > 0.02:
                groups[b].add([v.index], x / tot, "REPLACE")
    ob.modifiers.new("Armature", "ARMATURE").object = arm
    ob.parent = arm


def person_armature(name, rest, rig):
    data = bpy.data.armatures.new(name + " rig")
    arm = bpy.data.objects.new(name + " rig", data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    for b, m in rest.items():
        eb = data.edit_bones.new(b)
        eb.head, eb.tail = (0, 0, 0), (0, 0.1, 0)
        eb.matrix = m
    bpy.ops.object.mode_set(mode="OBJECT")
    for b in rest:
        c = arm.pose.bones[b].constraints.new("COPY_TRANSFORMS")
        c.target = rig[b]
    return arm


# ---------------------------------------------------------------- a person
def make_person(name, height, jacket, trousers, skin_tone, cap, beard=False, hair=(0.03, 0.025, 0.02), scarf=None, hood=False):
    k = height / 1.75
    rig = {"k": k}
    root = rig["root"] = empty(name)                       # ground point between the feet, facing +x
    hip_z = 0.93 * k
    hips = rig["hips"] = empty(name + " hips", (0, 0, hip_z), root)
    spine = rig["spine"] = empty(name + " spine", (0, 0, 0), hips)
    neck = rig["neck"] = empty(name + " neck", (0, 0, 0.53 * k), spine)
    head = rig["head"] = empty(name + " head", (0.01 * k, 0, 0.085 * k), neck)
    rest = {"hips": Matrix.Translation((0, 0, hip_z)), "spine": Matrix.Translation((0, 0, hip_z)),
            "neck": Matrix.Translation((0, 0, hip_z + 0.53 * k)), "head": Matrix.Translation((0.01 * k, 0, hip_z + 0.615 * k))}
    J = {"hips": Vector((0, 0, hip_z)), "neck": Vector((0, 0, hip_z + 0.53 * k)), "head": Vector((0.01 * k, 0, hip_z + 0.615 * k))}
    for s, tag in ((-1, "R"), (1, "L")):
        sh = rig["sh" + tag] = empty(name + " shoulder " + tag, (0, s * 0.175 * k, 0.475 * k), spine)
        el = rig["el" + tag] = empty(name + " elbow " + tag, (0, 0, -0.29 * k), sh)
        rig["wr" + tag] = empty(name + " wrist " + tag, (0, 0, -0.255 * k), el)
        hp = rig["hp" + tag] = empty(name + " hip " + tag, (0, s * 0.09 * k, -0.03 * k), hips)
        kn = rig["kn" + tag] = empty(name + " knee " + tag, (0, 0, -0.42 * k), hp)
        rig["an" + tag] = empty(name + " ankle " + tag, (0, 0, -0.40 * k), kn)
        rot = Matrix.Rotation(s * ARM_OUT, 4, "X")
        ms = Matrix.Translation((0, s * 0.175 * k, hip_z + 0.475 * k)) @ rot
        me = ms @ Matrix.Translation((0, 0, -0.29 * k))
        mw = me @ Matrix.Translation((0, 0, -0.255 * k))
        mh = Matrix.Translation((0, s * 0.09 * k, hip_z - 0.03 * k))
        mk = mh @ Matrix.Translation((0, 0, -0.42 * k))
        ma = mk @ Matrix.Translation((0, 0, -0.40 * k))
        for b, m in (("sh", ms), ("el", me), ("wr", mw), ("hp", mh), ("kn", mk), ("an", ma)):
            rest[b + tag] = m
            J[b + tag] = m.translation.copy()
        J["tip" + tag] = mw @ Vector((0, 0, -0.17 * k))
        J["toe" + tag] = ma.translation + Vector((0.16 * k, 0, -0.06 * k))
    arm = person_armature(name, rest, rig)
    z = hip_z
    jac_m = cloth_material(name + " jacket", jacket, 0.42 if hood else 0.75, 60.0, folds=0.32 if hood else 0.5, coat=0.15 if hood else 0.0)
    tro_m = cloth_material(name + " trousers", trousers, 0.8, 90.0, folds=0.6)
    skn_m = skin_material(name + " skin", skin_tone)
    boot_m = material(name + " boots", (0.025, 0.027, 0.03), roughness=0.35, coat=0.3)
    cap_m = cloth_material(name + " cap", cap, 0.9, 120.0, folds=0.2)
    hair_m = cloth_material(name + " hair", hair, 0.85, 160.0, folds=0.3)
    parts = []

    # jacket: body, shoulders and sleeves in one surface
    V = Volume()
    V.loft([(z - 0.17 * k, 0.172 * k, 0.226 * k, 0.0), (z - 0.05 * k, 0.156 * k, 0.210 * k, 0.0), (z + 0.10 * k, 0.144 * k, 0.194 * k, 0.004 * k),
            (z + 0.26 * k, 0.147 * k, 0.200 * k, 0.010 * k), (z + 0.38 * k, 0.142 * k, 0.203 * k, 0.008 * k),
            (z + 0.47 * k, 0.108 * k, 0.172 * k, 0.0), (z + 0.525 * k, 0.078 * k, 0.110 * k, -0.004 * k), (z + 0.56 * k, 0.066 * k, 0.072 * k, 0.0)])
    for t in "RL":
        s = -1 if t == "R" else 1
        V.ball(J["sh" + t] + Vector((0, -s * 0.020 * k, -0.006 * k)), (0.064 * k, 0.064 * k, 0.060 * k))
        V.limb(J["sh" + t], J["el" + t], 0.058 * k, 0.054 * k)
        V.limb(J["el" + t], J["el" + t].lerp(J["wr" + t], 0.93), 0.057 * k, 0.050 * k, 0.08)
    ob = V.build(name + " jacket mesh", jac_m, 0.011, 5, wrinkle=0.030, scale=0.13)
    skin(ob, arm, {"hips": (J["hips"] - Vector((0, 0, 0.18 * k)), J["hips"]), "spine": (J["hips"] + Vector((0, 0, 0.05 * k)), J["neck"]),
                   **{"sh" + t: (J["sh" + t], J["el" + t]) for t in "RL"}, **{"el" + t: (J["el" + t], J["wr" + t]) for t in "RL"}})
    parts.append(ob)
    # placket, pocket flaps and hem band give the coat its cut
    V = Volume()
    pts = [Vector((0.152 * k, 0, z - 0.15 * k)), Vector((0.152 * k, 0, z + 0.10 * k)), Vector((0.159 * k, 0, z + 0.28 * k)), Vector((0.146 * k, 0, z + 0.385 * k))]
    for a, b in zip(pts, pts[1:]):
        V.limb(a, b, 0.011 * k, 0.011 * k, 0)
    for s in (-1, 1):
        V.limb((0.138 * k, s * 0.06 * k, z - 0.02 * k), (0.105 * k, s * 0.140 * k, z - 0.015 * k), 0.013 * k, 0.013 * k, 0)
    ob = V.build(name + " placket", jac_m, 0.006, 2)
    skin(ob, arm, {"hips": (J["hips"] - Vector((0, 0, 0.18 * k)), J["hips"]), "spine": (J["hips"] + Vector((0, 0, 0.05 * k)), J["neck"])})
    parts.append(ob)

    # trousers
    V = Volume()
    V.ball((0, 0, z - 0.03 * k), (0.115 * k, 0.165 * k, 0.12 * k))
    for t in "RL":
        V.limb(J["hp" + t], J["kn" + t], 0.088 * k, 0.066 * k, 0.03)
        V.limb(J["kn" + t], J["an" + t] + Vector((0, 0, 0.10 * k)), 0.066 * k, 0.062 * k, 0.05)
    ob = V.build(name + " trousers mesh", tro_m, 0.011, 4, wrinkle=0.026, scale=0.11)
    skin(ob, arm, {"hips": (J["hips"], J["hips"] - Vector((0, 0, 0.05 * k))), **{"hp" + t: (J["hp" + t], J["kn" + t]) for t in "RL"},
                   **{"kn" + t: (J["kn" + t], J["an" + t]) for t in "RL"}}, 6)
    parts.append(ob)

    # rubber boots, sole on the ground
    for t in "RL":
        a = J["an" + t]
        V = Volume()
        V.limb(a + Vector((0, 0, 0.17 * k)), a, 0.066 * k, 0.052 * k, 0)
        V.ball(a + Vector((-0.012 * k, 0, -0.035 * k)), (0.062 * k, 0.046 * k, 0.048 * k))
        V.limb(a + Vector((0.02 * k, 0, -0.035 * k)), a + Vector((0.135 * k, 0, -0.045 * k)), 0.046 * k, 0.036 * k, 0.12)
        ob = V.build(name + " boot " + t, boot_m, 0.008, 3)
        floor = a.z - 0.078 * k
        for v in ob.data.vertices:                          # flat sole
            v.co.z = max(v.co.z, floor)
        skin(ob, arm, {"kn" + t: (a + Vector((0, 0, 0.25 * k)), a + Vector((0, 0, 0.09 * k))), "an" + t: (a, J["toe" + t])})
        parts.append(ob)

    # hands: palm, curled fingers and thumb
    for t in "RL":
        s = -1 if t == "R" else 1
        mw = rest["wr" + t]
        P0 = lambda x, y, zz: mw @ Vector((x * k, y * k, zz * k))
        V = Volume()
        V.limb(P0(0, 0, 0.03), P0(0, 0, -0.02), 0.026 * k, 0.027 * k, 0)
        V.limb(P0(-0.018, 0, -0.03), P0(-0.018, 0, -0.075), 0.022 * k, 0.020 * k, 0)
        V.limb(P0(0.018, 0, -0.03), P0(0.018, 0, -0.075), 0.022 * k, 0.020 * k, 0)
        for i in range(4):
            x = -0.030 + 0.020 * i
            ln = (0.86, 1.0, 1.05, 0.95)[i]
            V.limb(P0(x, 0, -0.085), P0(x, -s * 0.014, -0.085 - 0.034 * ln), 0.0100 * k, 0.0092 * k, 0, 10, 4)
            V.limb(P0(x, -s * 0.014, -0.085 - 0.034 * ln), P0(x, -s * 0.040, -0.085 - 0.050 * ln), 0.0092 * k, 0.0080 * k, 0, 10, 4)
        V.limb(P0(0.030, -s * 0.005, -0.040), P0(0.046, -s * 0.024, -0.082), 0.0120 * k, 0.0092 * k, 0, 10, 4)
        ob = V.build(name + " hand " + t, skn_m, 0.0042, 2)
        skin(ob, arm, {"wr" + t: (J["wr" + t], J["tip" + t])})
        parts.append(ob)

    # head and neck as one form
    H = lambda x, y, zz: J["head"] + Vector((x * k, y * k, zz * k))
    V = Volume()
    V.limb(J["neck"] - Vector((0, 0, 0.05 * k)), H(0.0, 0, 0.04), 0.056 * k, 0.052 * k, 0)
    V.ball(H(-0.008, 0, 0.125), (0.098 * k, 0.077 * k, 0.098 * k))
    V.ball(H(0.030, 0, 0.070), (0.062 * k, 0.057 * k, 0.078 * k))
    V.ball(H(0.058, 0, 0.012), (0.030 * k, 0.030 * k, 0.024 * k))                  # chin
    V.limb(H(0.087, 0, 0.108), H(0.106, 0, 0.074), 0.009 * k, 0.0145 * k, 0, 12, 5)  # nose
    V.limb(H(0.080, -0.030, 0.122), H(0.080, 0.030, 0.122), 0.013 * k, 0.013 * k, 0, 12, 5)   # brow
    for zz, r in ((0.050, 0.0085), (0.038, 0.0095)):                                # lips
        V.limb(H(0.082, -0.018, zz), H(0.082, 0.018, zz), r * k, r * k, 0, 12, 5)
    for s in (-1, 1):
        V.ball(H(0.052, s * 0.042, 0.075), (0.028 * k, 0.020 * k, 0.026 * k))
        V.ball(H(-0.005, s * 0.080, 0.095), (0.020 * k, 0.009 * k, 0.032 * k))
    ob = V.build(name + " head mesh", skn_m, 0.0055, 3)
    skin(ob, arm, {"neck": (J["neck"] - Vector((0, 0, 0.06 * k)), J["neck"] + Vector((0, 0, 0.02 * k))), "head": (H(0, 0, 0.03), H(0, 0, 0.16))})
    parts.append(ob)
    eye_w = material(name + " eye white", (0.62, 0.58, 0.54), roughness=0.15)
    eye_d = material(name + " iris", (0.02, 0.012, 0.008), roughness=0.08)
    for s in (-1, 1):
        for (x, r, m) in ((0.0745, 0.0125, eye_w), (0.0815, 0.0072, eye_d)):
            ob = ellipsoid(name + " eye", (0, 0, 0), (r * k, r * 1.15 * k, r * 0.72 * k), m, None, 16, 10)
            ob.data.transform(Matrix.Translation(H(x, s * 0.030, 0.1005)))
            skin(ob, arm, {"head": (H(0, 0, 0), H(0, 0, 0.1))})
            parts.append(ob)
    V = Volume()                                                                   # hair, brows, beard
    V.ball(H(-0.028, 0, 0.122), (0.090 * k, 0.083 * k, 0.092 * k))
    for s in (-1, 1):
        V.limb(H(0.090, s * 0.014, 0.1215), H(0.082, s * 0.043, 0.1235), 0.0048 * k, 0.0038 * k, 0, 10, 4)
    if beard:
        V.ball(H(0.056, 0, 0.004), (0.044 * k, 0.048 * k, 0.042 * k))
        for s in (-1, 1):
            V.limb(H(0.010, s * 0.066, 0.075), H(0.045, s * 0.042, 0.010), 0.015 * k, 0.022 * k, 0)
            V.limb(H(0.093, s * 0.004, 0.0585), H(0.080, s * 0.028, 0.044), 0.0085 * k, 0.0060 * k, 0, 10, 4)
    ob = V.build(name + " hair mesh", hair_m, 0.005, 1, wrinkle=0.010, scale=0.02)
    skin(ob, arm, {"head": (H(0, 0, 0), H(0, 0, 0.1))})
    parts.append(ob)

    if hood:                                                                       # raincoat hood, open at the face
        nu, nv, verts, faces = 40, 26, [], []
        for i in range(nv + 1):
            th = math.pi * (0.02 + 0.80 * i / nv)
            for j in range(nu + 1):
                a = math.radians(52) + (2 * math.pi - 2 * math.radians(52)) * j / nu
                flare = 1.0 + 0.10 * max(0.0, math.cos(a))
                low = max(0.0, (i / nv - 0.62)) * 0.36
                back = max(0.0, -math.cos(a)) ** 2 * math.sin(th) ** 2
                verts.append(tuple(H(-0.012 + 0.128 * math.sin(th) * math.cos(a) * flare - low * 0.25 - 0.030 * back, 0.112 * math.sin(th) * math.sin(a) * (1 + low * 2),
                                     0.112 + 0.138 * math.cos(th) + 0.014 * math.cos(a) * math.sin(th) + 0.030 * back - 0.25 * low * max(0.0, -math.cos(a)))))
        for i in range(nv):
            for j in range(nu):
                q = i * (nu + 1) + j
                faces.append((q, q + 1, q + nu + 2, q + nu + 1))
        ob = mesh_object(name + " hood", verts, faces, [jac_m], smooth=True)
        ob.modifiers.new("Thick", "SOLIDIFY").thickness = 0.008
        tex = bpy.data.textures.new(name + " hood folds", "CLOUDS")
        tex.noise_scale, tex.noise_depth = 0.07, 2
        dm = ob.modifiers.new("Folds", "DISPLACE")
        dm.texture, dm.strength = tex, 0.022
        skin(ob, arm, {"head": (H(0, 0, 0.0), H(0, 0, 0.2)), "spine": (J["neck"] - Vector((0, 0, 0.10 * k)), J["neck"] - Vector((0, 0, 0.02 * k)))}, 3)
        parts.append(ob)
    else:                                                                          # knitted cap with a rolled brim
        V = Volume()
        V.loft([(H(0, 0, 0.142).z, 0.106 * k, 0.090 * k, J["head"].x - 0.010 * k), (H(0, 0, 0.180).z, 0.098 * k, 0.083 * k, J["head"].x - 0.014 * k),
                (H(0, 0, 0.215).z, 0.074 * k, 0.062 * k, J["head"].x - 0.018 * k), (H(0, 0, 0.236).z, 0.030 * k, 0.026 * k, J["head"].x - 0.020 * k)])
        for i in range(24):
            a, b = 2 * math.pi * i / 24, 2 * math.pi * (i + 1) / 24
            V.limb(H(-0.010 + 0.104 * math.cos(a), 0.088 * math.sin(a), 0.150), H(-0.010 + 0.104 * math.cos(b), 0.088 * math.sin(b), 0.150),
                   0.0145 * k, 0.0145 * k, 0, 10, 2)
        ob = V.build(name + " cap mesh", cap_m, 0.0055, 2)
        skin(ob, arm, {"head": (H(0, 0, 0), H(0, 0, 0.1))})
        parts.append(ob)
    if scarf:
        sc = cloth_material(name + " scarf", scarf, 0.9, 80.0, folds=0.8)
        V = Volume()
        for i in range(18):
            a, b = 2 * math.pi * i / 18, 2 * math.pi * (i + 1) / 18
            f = lambda q: J["neck"] + Vector(((0.012 + 0.078 * math.cos(q)) * k, 0.082 * k * math.sin(q), (0.022 - 0.022 * math.cos(q)) * k))
            V.limb(f(a), f(b), 0.027 * k, 0.027 * k, 0, 12, 3)
        V.limb(J["neck"] + Vector((0.095 * k, 0.03 * k, 0.0)), J["neck"] + Vector((0.140 * k, 0.045 * k, -0.17 * k)), 0.026 * k, 0.030 * k, 0)
        V.limb(J["neck"] + Vector((0.095 * k, 0.01 * k, 0.0)), J["neck"] + Vector((0.142 * k, -0.02 * k, -0.13 * k)), 0.024 * k, 0.028 * k, 0)
        ob = V.build(name + " scarf mesh", sc, 0.007, 3, wrinkle=0.016, scale=0.05)
        skin(ob, arm, {"spine": (J["hips"], J["neck"])})
        parts.append(ob)
    rig["parts"], rig["arm"] = parts, arm
    return rig


def set_pose(rig, frame, pose):
    """pose maps joint-key -> (x, y, z) Euler radians; 'loc:hips' keys a location."""
    for key, val in pose.items():
        ob = rig[key.replace("loc:", "")]
        path = "location" if key.startswith("loc:") else "rotation_euler"
        setattr(ob, path, val)
        ob.keyframe_insert(path, frame=frame)
