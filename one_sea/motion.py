"""One Sea: everything that moves. Each shot registers small functions of time; the renderer calls update(t) per frame."""
import math
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector, noise

ACT, RIGS, CAM = [], {}, {}
T = 8.0


def reset():
    ACT.clear()
    RIGS.clear()
    CAM.clear()


def ease(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def keys(t, ks):
    """Eased value through (time as a fraction of the shot, value) keys."""
    q = t / T
    if q <= ks[0][0]:
        return ks[0][1]
    for (a, x), (b, y) in zip(ks, ks[1:]):
        if q <= b:
            return x + (y - x) * ease((q - a) / (b - a))
    return ks[-1][1]


# ------------------------------------------------------------------ people
def rig(name, objs, root, D, waist_drop=0.42):
    """Three soft bones: breath, chest and head. The hands stay where they hold."""
    J = lambda k, e=0: np.array(D["J_" + k][e], float)
    neck, head = J("neck01"), J("head")
    waist = np.array([0, float(D["J_spine01"][0][1]) + 0.02, neck[2] - waist_drop])
    ad = bpy.data.armatures.new(name + " bones")
    ao = bpy.data.objects.new(name + " rig", ad)
    bpy.context.scene.collection.objects.link(ao)
    ao.parent = root
    bpy.context.view_layer.objects.active = ao
    bpy.ops.object.mode_set(mode="EDIT")
    for b, p in (("base", waist), ("chest", waist), ("breath", waist), ("head", neck)):
        e = ad.edit_bones.new(b)
        e.head, e.tail = Vector(p), Vector(p) + Vector((0, 0, 0.1))
    bpy.ops.object.mode_set(mode="OBJECT")
    ao.hide_render = True
    ss = lambda x, a, b: (lambda q: q * q * (3 - 2 * q))(np.clip((x - a) / (b - a), 0, 1))
    wr = [J("wrist.R"), J("wrist.L")]
    rest = D["rest"].astype(float)
    er = D["J_eyerest"] if "J_eyerest" in D else np.load(Path(__file__).resolve().parent / "char" / "ramzan_stand.npz")["J_eyerest"]
    ry, rn = float(er[1]), float(er[2]) - 0.165
    for o in objs:
        if o.type != "MESH":
            continue
        M = np.array(o.matrix_basis)
        v = np.empty(len(o.data.vertices) * 3)
        o.data.vertices.foreach_get("co", v)
        p = v.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
        n = o.name.split(".")[0].lower()
        if n in ("eyes", "eyebrows", "eyelashes", "cap"):
            wh = np.ones(len(p))
        elif n == "body":
            h = rest[:, 2] - rn + 0.45 * np.clip(ry + 0.10 - rest[:, 1], -0.05, 0.12)
            wh = ss(h, 0.0, 0.085) * (np.abs(rest[:, 0]) < 0.13)
        else:
            wh = np.zeros(len(p))
        d = np.min([np.linalg.norm(p - w, axis=1) for w in wr], axis=0)
        wc = ss(p[:, 2], waist[2] - 0.12, waist[2] + 0.26) * ss(d, 0.10, 0.36)
        wb = np.exp(-(((p[:, 2] - waist[2] - 0.24) / 0.13) ** 2 + (p[:, 0] / 0.16) ** 2)) * (p[:, 1] < waist[1]) * wc * (1 - wh) * 0.8
        W = dict(head=wh, breath=wb, chest=wc * (1 - wh) - wb, base=(1 - wc) * (1 - wh))
        for b, w in W.items():
            g = o.vertex_groups.new(name=b)
            for q in np.unique(np.round(w, 2)):
                if q > 0:
                    g.add(np.flatnonzero(np.round(w, 2) == q).tolist(), float(q), "REPLACE")
        m = o.modifiers.new("Bones", "ARMATURE")
        m.object = ao
        o.modifiers.move(len(o.modifiers) - 1, 0)
    RIGS[name] = ao
    ao["waist"], ao["neck"] = list(waist), list(neck)
    return ao


def act(name, nod=((0, 0),), turn=((0, 0),), lean=((0, 0),), sway=0.5, breath=1.0, ph=0.0):
    """nod: chin down in degrees, turn: head to his left, lean: chest forward; all relative to the still."""
    ao = RIGS[name]
    waist, neck = Vector(ao["waist"]), Vector(ao["neck"])
    R = lambda a, ax: Matrix.Rotation(math.radians(a), 4, ax)
    about = lambda c, M: Matrix.Translation(c) @ M @ Matrix.Translation(-c)

    def f(t):
        br = 0.5 - 0.5 * math.cos(2 * math.pi * t / 3.9 + ph)
        lean_ = keys(t, lean) + sway * 0.6 * math.sin(0.9 * t + ph) - 0.35 * breath * br
        C = about(waist, R(lean_, "X") @ R(sway * math.sin(0.7 * t + 1.7 + ph), "Y"))
        H = C @ about(neck, R(keys(t, turn) + 0.8 * noise.noise(Vector((t * 0.35, ph, 1))), "Z") @ R(keys(t, nod) - 0.6 * lean_ + 0.9 * noise.noise(Vector((t * 0.4, ph, 5))), "X"))
        B = C @ Matrix.Translation((0, -0.006 * breath * br, 0.004 * breath * br))
        for b, M in (("base", Matrix()), ("chest", C), ("breath", B), ("head", H)):
            pb = ao.pose.bones[b]
            pb.rotation_mode = "QUATERNION"
            pb.matrix_basis = pb.bone.matrix_local.inverted() @ M @ pb.bone.matrix_local
    ACT.append(f)


# ------------------------------------------------------------------ boats, camera, loose things
def carry(child, root):
    """child keeps its place on a boat that moves."""
    bpy.context.view_layer.update()
    w = child.matrix_world.copy()
    child.parent = root
    child.matrix_parent_inverse = root.matrix_world.inverted()
    child.matrix_world = w


def ride(root, vel=(0, 0, 0), amp=1.0, ph=0.0, mid=0.5):
    base, vel = root.matrix_world.copy(), Vector(vel)

    def f(t):
        s = math.sin
        root.matrix_world = (Matrix.Translation(vel * (t - T * mid) + Vector((0, 0, 0.035 * amp * s(1.15 * t + ph)))) @ base
                             @ Matrix.Rotation(math.radians(1.3 * amp * s(0.95 * t + 2 * ph)), 4, "X") @ Matrix.Rotation(math.radians(0.8 * amp * s(0.80 * t + ph + 1)), 4, "Y"))
    ACT.append(f)


def drift(obs, vel, mid=0.5):
    B, vel = [(o, o.location.copy()) for o in obs], Vector(vel)
    ACT.append(lambda t: [setattr(o, "location", p + vel * (t - T * mid)) for o, p in B] and None)


def camera(co, loc, aim, focus):
    CAM.update(ob=co, loc=Vector(loc), aim=Vector(aim), focus=Vector(focus))


def dolly(start=(0, 0, 0), end=(0, 0, 0), aim0=(0, 0, 0), aim1=(0, 0, 0), focus=None, bob=0.0, hand=0.004, lens=None):
    """Camera offsets from the approved framing at the first and the last frame."""
    v = [Vector(x) for x in (start, end, aim0, aim1)]
    co = CAM["ob"]
    l0 = co.data.lens

    def f(t):
        q = t / T
        q = 0.75 * q + 0.25 * ease(q)
        n = lambda k: noise.noise(Vector((t * 0.45, k, 3)))
        loc = CAM["loc"] + v[0].lerp(v[1], q) + Vector((n(1), n(2), n(3))) * hand + Vector((0, 0, bob * math.sin(1.1 * t)))
        aim = CAM["aim"] + v[2].lerp(v[3], q) + Vector((n(4), n(5), n(6))) * hand
        co.location = loc
        roll = Quaternion((0, 0, 1), math.radians(bob * 14 * math.sin(0.85 * t + 0.6)))
        co.rotation_quaternion = (aim - loc).to_track_quat("-Z", "Y") @ roll
        if lens:
            co.data.lens = l0 + (lens - l0) * q
        fc = CAM["focus"].lerp(Vector(focus), ease((t / T - 0.3) / 0.4)) if focus is not None else CAM["focus"]
        co.data.dof.focus_distance = max(0.05, (fc - loc).dot((aim - loc).normalized()))
    ACT.append(f)


def wobble(ob, fn):
    """fn(rest points Nx3, t) -> new points, for curves (nets) and meshes (flags, weed)."""
    if ob.type == "CURVE":
        S, rest = [], []
        for s in ob.data.splines:
            a = np.empty(len(s.points) * 4, np.float32)
            s.points.foreach_get("co", a)
            S.append(s)
            rest.append(a.reshape(-1, 4))
        cut = np.cumsum([len(r) for r in rest])[:-1]
        allp = np.concatenate(rest)

        def f(t):
            q = allp.copy()
            q[:, :3] = fn(allp[:, :3].astype(np.float64), t)
            for s, a in zip(S, np.split(q, cut)):
                s.points.foreach_set("co", a.ravel())
            ob.data.update_tag()
    else:
        me = ob.data
        a = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", a)
        rest = a.reshape(-1, 3).astype(np.float64)

        def f(t):
            me.vertices.foreach_set("co", fn(rest, t).astype(np.float32).ravel())
            me.update()
    ACT.append(f)


def flags():
    for o in bpy.data.objects:
        if o.name.startswith("Flag"):
            x1 = max(c[0] for c in o.bound_box)

            def fn(p, t, x1=x1, k=len(o.name)):
                q = p.copy()
                d = np.clip(x1 - p[:, 0], 0, None)
                q[:, 1] = 0.12 * d * np.sin(7 * d - 7.5 * t + k + 1.5 * p[:, 2]) + p[:, 1] * 0.3
                q[:, 2] += 0.03 * d * np.sin(4 * d - 5 * t)
                return q
            wobble(o, fn)


def water():
    """Run the ocean and let the fine ripples and foam change with time."""
    for o in bpy.data.objects:
        for m in o.modifiers:
            if m.type == "OCEAN":
                m.resolution = 15
                t0 = m.time
                ACT.append(lambda t, m=m, t0=t0: setattr(m, "time", t0 + 0.85 * t))
    for name, sp in (("Sea water", 0.35), ("Wake", 0.12)):
        for mat in bpy.data.materials:
            if mat.name.startswith(name) and mat.use_nodes:
                for n in mat.node_tree.nodes:
                    if n.bl_idname == "ShaderNodeTexNoise":
                        n.noise_dimensions = "4D"
                        ACT.append(lambda t, n=n, sp=sp: setattr(n.inputs["W"], "default_value", sp * t))


def swimmer(o, bends, vel=None, speed=0.3, hz=2.0, ph=0.0, wig=0.0, mid=0.5, k=0):
    """Fish: tail beat by stepping through the bent bodies, path along his nose (or vel)."""
    M0 = o.matrix_world.copy()
    nose = (M0.to_3x3() @ Vector((1, 0, 0))).normalized()
    v = Vector(vel) if vel is not None else nose * speed
    seq = [bends[i] for i in (0, 1, 2, 3, 2, 1)]

    def f(t):
        o.data = seq[int(t * hz * 6 + ph * 6) % 6]
        w = Vector((noise.noise(Vector((t * 0.8, k, 0))), noise.noise(Vector((t * 0.8, k, 9))), noise.noise(Vector((t * 0.8, k, 17))))) * wig
        M = Matrix.Rotation(0.10 * math.sin(2 * math.pi * hz * t + ph * 6.28), 4, "Z") @ M0.to_3x3().to_4x4()
        o.matrix_world = Matrix.Translation(M0.translation + v * (t - T * mid) + w) @ M
    ACT.append(f)


def update(t):
    for f in ACT:
        f(t)
