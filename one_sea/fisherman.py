"""One Sea, shot 9: a fisherman on his boat at first light, a finger-long fish in his palm. Blender 4.3 Cycles, 720x1280.
    blender -b -P fisherman.py -- --assets one_sea_assets --out out"""
import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector, noise
from mathutils.bvhtree import BVHTree

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import underwater as U  # noqa: E402  (helpers and the fish)
from underwater import link, mesh, nd, nodes, plain  # noqa: E402

rnd = random.Random(4)
D = dict(np.load(HERE / "char" / "fisherman.npz"))


NECK_Z = float(D["J_neck01"][0][2])


def relax_chest():
    """Iron out the hard horizontal crease under the chest; the other folds stay."""
    v = D["kameez_v"].astype(np.float64)
    a, b, i = [], [], 0
    for k in D["kameez_n"]:
        q = D["kameez_i"][i:i + k]
        a += list(q)
        b += list(np.roll(q, -1))
        i += k
    a, b = np.array(a + b), np.array(b + a)
    deg = np.bincount(a, minlength=len(v))[:, None]
    ch = v[:, 2] - (float(D["J_neck01"][0][2]) - NECK_Z)          # heights as in the sitting figure
    w = np.clip((ch - 1.10) / 0.05, 0, 1) * np.clip((1.36 - ch) / 0.05, 0, 1) * np.clip((0.215 - np.abs(v[:, 0])) / 0.04, 0, 1) * (v[:, 1] < -0.02)
    f, i = [], 0
    for k in D["body_n"]:
        f.append(tuple(int(x) for x in D["body_i"][i:i + k]))
        i += k
    tree = BVHTree.FromPolygons([Vector(map(float, p)) for p in D["body_v"]], f)
    inside = np.flatnonzero(w[:] > 0.02)
    # hang the front in a straight line from the chest to the belly, as loose cotton does
    fr = v[:, 1] < -0.02
    col = lambda x, z0, z1: [y for y in v[fr & (np.abs(v[:, 0] - x) < 0.025) & (ch > z0) & (ch < z1), 1]]
    xs = np.linspace(-0.2, 0.2, 21)
    top = np.array([np.min(col(x, 1.33, 1.38) or [np.nan]) for x in xs])
    bot = np.array([np.min(col(x, 1.06, 1.12) or [np.nan]) for x in xs])
    for e in (top, bot):
        ok = ~np.isnan(e)
        e[:] = np.interp(xs, xs[ok], e[ok])
        for _ in range(4):
            e[1:-1] = (e[:-2] + e[1:-1] * 2 + e[2:]) / 4
    for q in inside:
        k = np.clip((ch[q] - 1.09) / 0.265, 0, 1)
        line = np.interp(v[q, 0], xs, bot) * (1 - k) + np.interp(v[q, 0], xs, top) * k
        v[q, 1] += min(1.0, w[q] * 1.5) * (min(v[q, 1], line) - v[q, 1])
    for step in range(18):
        m = np.zeros_like(v)
        np.add.at(m, a, v[b])
        v += (m / deg - v) * (0.6 * w[:, None])
        if step % 6 == 5:                                             # never let the cloth sink into the chest
            for q in inside:
                c, n, _, _ = tree.find_nearest(Vector(v[q]))
                gap = (Vector(v[q]) - c).dot(n)
                if gap < 0.014:
                    v[q] += np.array(n * (0.014 - gap))
    D["kameez_v"] = v.astype(np.float32)


relax_chest()
LOOK = dict(cloth=(0.155, 0.185, 0.190), cloth2=(0.140, 0.165, 0.172), white=0.20, tan=(0.56, 0.56, 0.56),
            cap=((0.42, 0.37, 0.28), (0.17, 0.018, 0.016), (0.40, 0.33, 0.23), (0.035, 0.030, 0.045), (0.50, 0.24, 0.05), (0.15, 0.018, 0.016)))
EYE = 1.612                                                      # rest height of the eyes the hair masks were drawn for


def faces_of(k):
    f, i = [], 0
    for n in D[k + "_n"]:
        f.append(tuple(int(x) for x in D[k + "_i"][i:i + n]))
        i += n
    return f


def shirt_over_shalwar():
    """The two garments were draped one at a time; lift the shirt clear of the trousers and let it fall smooth again."""
    v = D["kameez_v"].astype(np.float64)
    tree = BVHTree.FromPolygons([Vector(map(float, p)) for p in D["shalwar_v"]], faces_of("shalwar"))
    a, b = [], []
    for q in faces_of("kameez"):
        a += list(q)
        b += list(q[1:]) + [q[0]]
    a, b = np.array(a + b), np.array(b + a)
    deg = np.bincount(a, minlength=len(v))[:, None]
    waist = float(D["J_neck01"][0][2]) - 0.42
    sel = np.flatnonzero(v[:, 2] < waist)
    axis = v[sel, :2].mean(0)
    w = np.clip((waist + 0.02 - v[:, 2]) / 0.08, 0, 1)[:, None]
    for _ in range(26):
        for q in sel:
            p = Vector(v[q])
            o = Vector((p.x - axis[0], p.y - axis[1], 0))
            if o.length < 1e-4:
                continue
            o.normalize()
            far = p + o * 0.40                                        # nearest trouser cloth seen from outside
            hit = tree.ray_cast(far, -o, 0.40 + 0.012)
            if hit[0] is not None:
                v[q] = np.array(hit[0] + o * 0.012)
        m = np.zeros_like(v)
        np.add.at(m, a, v[b])
        v += (m / deg - v) * (0.42 * w)
    D["kameez_v"] = v.astype(np.float32)


def flatter_chest():
    """Let the shirt front hang closer to the body instead of ballooning over the belly."""
    v = D["kameez_v"].astype(np.float64)
    tree = BVHTree.FromPolygons([Vector(map(float, p)) for p in D["body_v"]],
                                  [f for f in faces_of("body") if all(abs(D["rest"][i][0]) < 0.185 for i in f)])   # trunk only, no arms
    nz = float(D["J_neck01"][0][2])
    ss = lambda x, a, b: (lambda q: q * q * (3 - 2 * q))(np.clip((x - a) / (b - a), 0, 1))
    w = ss(v[:, 2], nz - 0.46, nz - 0.34) * (1 - ss(v[:, 2], nz - 0.13, nz - 0.05)) * (1 - ss(np.abs(v[:, 0]), 0.19, 0.29))
    w *= v[:, 1] < float(D["J_spine01"][0][1])
    arms = BVHTree.FromPolygons([Vector(map(float, p)) for p in D["body_v"]],
                                [f for f in faces_of("body") if any(abs(D["rest"][i][0]) > 0.200 for i in f)])
    for q in np.flatnonzero(w > 0.01):                                # cloth that belongs to a sleeve stays as draped
        da, db = arms.find_nearest(Vector(v[q]))[3], tree.find_nearest(Vector(v[q]))[3]
        w[q] *= float(ss(da - 0.6 * db, 0.012, 0.045))
    move = np.zeros_like(v)
    for q in np.flatnonzero(w > 0.01):
        hit, _, _, d = tree.find_nearest(Vector(v[q]))
        if hit is not None and d > 0.016:
            move[q] = (np.array(hit) - v[q]) * (1 - 0.016 / d) * 0.8 * w[q]
    a, b = [], []
    for q in faces_of("kameez"):
        a += list(q)
        b += list(q[1:]) + [q[0]]
    a, b = np.array(a + b), np.array(b + a)
    deg = np.bincount(a, minlength=len(v))[:, None]
    for _ in range(12):                                               # smooth the correction, not the folds
        m = np.zeros_like(v)
        np.add.at(m, a, move[b])
        move = 0.4 * move + 0.6 * m / deg
    move *= np.clip(w * 4, 0, 1)[:, None]
    D["kameez_v"] = (v + move).astype(np.float32)


def use(name, **look):
    """Switch every builder below to another posed character."""
    global D, SHIFT
    D = dict(np.load(HERE / "char" / f"{name}.npz"))
    SHIFT = float(D["J_eyerest"][2]) - EYE if "J_eyerest" in D else 0.0
    if not name.endswith("slump"):
        relax_chest()
    if name.endswith(("stand", "hold", "wait", "pull")):
        shirt_over_shalwar()
    if not name.endswith("slump"):
        flatter_chest()
    LOOK.update(look)


SHIFT = 0.0
J = lambda k, end=0: Vector(map(float, D["J_" + k][end]))


def load(name, mats, sub=1):
    v, n, idx = D[name + "_v"], D[name + "_n"], D[name + "_i"]
    f, i = [], 0
    for k in n:
        f.append(tuple(int(x) for x in idx[i:i + k]))
        i += k
    me = mesh(name, [tuple(map(float, p)) for p in v], f, mats)
    if name + "_uv" in D:
        me.uv_layers.new(name="UV").data.foreach_set("uv", D[name + "_uv"].ravel())
    if name in ("kameez", "shalwar"):                                 # upper part and skirt must face the same way
        import bmesh
        old = [p.normal.copy() for p in me.polygons]
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.faces.ensure_lookup_table()
        if sum(f_.normal.dot(o_) < 0 for f_, o_ in zip(bm.faces, old)) > len(old) / 2:
            bmesh.ops.reverse_faces(bm, faces=bm.faces)
        bm.to_mesh(me)
        bm.free()
    ob = link(bpy.data.objects.new(name.title(), me))
    if sub:
        s = ob.modifiers.new("Sub", "SUBSURF")
        s.levels, s.render_levels = 1, sub
    return ob


def image(t, path, colour=True, vec=None):
    i = nd(t, "ShaderNodeTexImage")
    i.image = bpy.data.images.load(str(Path(path).resolve()), check_existing=True)
    if not colour:
        i.image.colorspace_settings.name = "Non-Color"
    if vec is not None:
        t.links.new(vec, i.inputs[0])
    return i


def bump(t, height, strength, dist, under=None):
    b = nd(t, "ShaderNodeBump")
    b.inputs["Strength"].default_value, b.inputs["Distance"].default_value = strength, dist
    t.links.new(height, b.inputs["Height"])
    if under is not None:
        t.links.new(under, b.inputs["Normal"])
    return b.outputs[0]


def noise_tex(t, scale, detail=6, rough=0.6, vec=None):
    n = nd(t, "ShaderNodeTexNoise")
    n.inputs["Scale"].default_value, n.inputs["Detail"].default_value, n.inputs["Roughness"].default_value = scale, detail, rough
    t.links.new(vec if vec is not None else nd(t, "ShaderNodeTexCoord").outputs["Object"], n.inputs["Vector"])
    return n.outputs["Fac"]


def times(t, sock, col, fac=1.0):
    m = nd(t, "ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
    m.inputs["Factor"].default_value = fac
    t.links.new(sock, m.inputs["A"])
    if hasattr(col, "links"):
        t.links.new(col, m.inputs["B"])
    else:
        m.inputs["B"].default_value = (*col, 1)
    return m.outputs["Result"]


# ------------------------------------------------------------------ the man
def skin_mat():
    m, t, p, _ = nodes("Skin")
    im = image(t, HERE / "char" / "skin.jpg")
    c = times(t, im.outputs[0], LOOK["tan"])
    blot = nd(t, "ShaderNodeValToRGB")
    blot.color_ramp.elements[0].position, blot.color_ramp.elements[1].position = 0.3, 0.7
    blot.color_ramp.elements[0].color, blot.color_ramp.elements[1].color = (0.74, 0.70, 0.68, 1), (1.05, 1.03, 1.0, 1)
    t.links.new(noise_tex(t, 26, 5), blot.inputs[0])
    c = times(t, c, blot.outputs[0], 0.8)
    t.links.new(c, p.inputs["Base Color"])
    p.inputs["Subsurface Weight"].default_value, p.inputs["Subsurface Scale"].default_value = 0.12, 0.004
    p.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.18)
    r = nd(t, "ShaderNodeMapRange")
    r.inputs["To Min"].default_value, r.inputs["To Max"].default_value = 0.36, 0.62
    t.links.new(noise_tex(t, 40, 4), r.inputs["Value"])
    t.links.new(r.outputs[0], p.inputs["Roughness"])
    bw = nd(t, "ShaderNodeRGBToBW")
    t.links.new(im.outputs[0], bw.inputs[0])
    b = bump(t, bw.outputs[0], 0.55, 0.004)
    vo = nd(t, "ShaderNodeTexVoronoi", feature="DISTANCE_TO_EDGE")
    vo.inputs["Scale"].default_value = 520
    t.links.new(nd(t, "ShaderNodeTexCoord").outputs["Object"], vo.inputs["Vector"])
    b = bump(t, vo.outputs["Distance"], 0.35, 0.0006, b)
    t.links.new(bump(t, noise_tex(t, 170, 5), 0.30, 0.0015, b), p.inputs["Normal"])
    return m


def card_mat(name, f, tint):
    m, t, p, _ = nodes(name)
    i = image(t, f)
    p.inputs["Base Color"].default_value, p.inputs["Roughness"].default_value = (*tint, 1), 0.7
    t.links.new(i.outputs["Alpha"], p.inputs["Alpha"])
    return m


def cotton(name, col, stripe=False):
    m, t, p, _ = nodes(name)
    tc = nd(t, "ShaderNodeTexCoord").outputs["Object"]
    r = nd(t, "ShaderNodeValToRGB")
    r.color_ramp.elements[0].position, r.color_ramp.elements[1].position = 0.32, 0.70
    r.color_ramp.elements[0].color, r.color_ramp.elements[1].color = (*[c * 0.55 for c in col], 1), (*[c * 1.12 for c in col], 1)
    t.links.new(noise_tex(t, 5.5, 9, 0.65), r.inputs[0])
    st = nd(t, "ShaderNodeValToRGB")                               # salt and fish-oil stains
    st.color_ramp.elements[0].position, st.color_ramp.elements[1].position = 0.56, 0.68
    st.color_ramp.elements[0].color, st.color_ramp.elements[1].color = (1, 1, 1, 1), (0.50, 0.43, 0.34, 1)
    t.links.new(noise_tex(t, 3.1, 10, 0.7), st.inputs[0])
    t.links.new(times(t, r.outputs[0], st.outputs[0], 1.0), p.inputs["Base Color"])
    p.inputs["Roughness"].default_value, p.inputs["Sheen Weight"].default_value = 0.95, 0.08
    p.inputs["Subsurface Weight"].default_value, p.inputs["Subsurface Scale"].default_value = 0.04, 0.003
    waves = []
    for d in ("X", "Z"):
        w = nd(t, "ShaderNodeTexWave", wave_type="BANDS", bands_direction=d)
        w.inputs["Scale"].default_value, w.inputs["Distortion"].default_value = 260, 1.2
        t.links.new(tc, w.inputs["Vector"])
        waves.append(w.outputs["Fac"])
    a = nd(t, "ShaderNodeMath", operation="ADD")
    t.links.new(waves[0], a.inputs[0])
    t.links.new(waves[1], a.inputs[1])
    b = bump(t, noise_tex(t, 21, 7), 0.75, 0.010)
    t.links.new(bump(t, a.outputs[0], 0.45, 0.0010, b), p.inputs["Normal"])
    return m


def smoothstep(x, a, b):
    x = max(0.0, min(1.0, (x - a) / (b - a)))
    return x * x * (3 - 2 * x)


def beard_weight(p):
    """Density of facial hair, in the coordinates of the resting face (chin 1.500, mouth 1.541, nose 1.562, eyes 1.612)."""
    x, y, z = abs(p[0]), p[1], p[2]
    if z > 1.62 or z < 1.455 or y > 0.012:
        return 0.0
    top = 1.530 + 0.95 * max(0.0, x - 0.020) if x < 0.066 else 1.605
    w = 1 - smoothstep(z, top - 0.006, top + 0.004)
    w *= smoothstep(z, 1.458, 1.480) * (1 - smoothstep(y, -0.045 if z < 1.50 else -0.012, 0.004))
    lip = x < 0.027 and 1.5285 < z < 1.5505 and y < -0.105
    mous = smoothstep(z, 1.5475, 1.5515) * (1 - smoothstep(z, 1.558, 1.5625)) * (1 - smoothstep(x, 0.030, 0.038)) * (1.0 if y < -0.095 else 0)
    return max(0.0 if lip else w, mous)


def scalp_weight(p):
    x, y, z = abs(p[0]), p[1], p[2]
    if z < 1.50 or z > 1.68:
        return 0.0
    behind = smoothstep(y, -0.030, -0.012)
    ear = 1.0 if not (x > 0.066 and -0.035 < y < 0.022 and z < 1.625) else 0.0
    side = smoothstep(z, 1.592, 1.606) if y < 0.02 else smoothstep(z, 1.515, 1.545)
    return behind * side * ear


def hair(ob, name, group, count, k, mat_slot, children, rough):
    ps = ob.modifiers.new(name, "PARTICLE_SYSTEM").particle_system
    s = ps.settings
    ps.seed = 3
    s.type, s.count, s.hair_length, s.hair_step = "HAIR", count, 0.02, 4
    s.use_advanced_hair = True
    ps.vertex_group_density = group
    s.use_modifier_stack = False
    s.normal_factor, s.factor_random, s.object_align_factor = 0.010 * k, 0.006 * k, (0, -0.002 * k, -0.016 * k)
    s.child_type, s.rendered_child_count, s.child_radius = "INTERPOLATED", children, 0.004
    s.roughness_1, s.roughness_1_size, s.roughness_endpoint, s.roughness_2 = rough, 0.02, rough * 1.5, rough
    s.child_percent, s.display_percentage = children, 100
    s.child_length, s.clump_factor = 0.9, 0.15
    s.root_radius, s.tip_radius, s.radius_scale = 1.0, 0.25, 0.00009
    s.material = mat_slot
    s.length_random = 0.5


def hair_mat():
    m = bpy.data.materials.new("Beard")
    m.use_nodes = True
    t = m.node_tree
    t.nodes.clear()
    h = nd(t, "ShaderNodeBsdfHairPrincipled", parametrization="COLOR")
    hi = nd(t, "ShaderNodeHairInfo")
    r = nd(t, "ShaderNodeValToRGB")
    e = r.color_ramp.elements
    e[0].position, e[0].color = 0.0, (0.018, 0.014, 0.012, 1)
    e[1].position, e[1].color = 1.0, (0.55, 0.53, 0.50, 1)
    x = e.new(1.0 - LOOK["white"])
    x.color = (0.035, 0.028, 0.024, 1)
    x = e.new(1.0 - LOOK["white"] * 0.7)
    x.color = (0.36, 0.34, 0.32, 1)
    t.links.new(hi.outputs["Random"], r.inputs[0])
    t.links.new(r.outputs[0], h.inputs["Color"])
    h.inputs["Roughness"].default_value, h.inputs["Radial Roughness"].default_value = 0.35, 0.45
    t.links.new(h.outputs[0], nd(t, "ShaderNodeOutputMaterial").inputs["Surface"])
    return m


def cap():
    """Sindhi cap: a stiff embroidered band with the arched opening over the forehead."""
    rest = D["rest"]
    head = rest[(rest[:, 2] > 1.60 + SHIFT) & (np.abs(rest[:, 0]) < 0.12)]
    c = Vector((0, float(head[:, 1].min() + head[:, 1].max()) / 2, 0))
    N, rows = 96, 22
    tilt = 0.10                                                       # a little lower at the back

    def radius(a, z):
        s = head[np.abs(head[:, 2] - SHIFT - z) < 0.010]
        d = np.arctan2(s[:, 1] - c.y, s[:, 0])
        r = np.hypot(s[:, 0], s[:, 1] - c.y)
        k = np.abs((d - a + math.pi) % (2 * math.pi) - math.pi) < 0.22
        return float(r[k].max()) if k.any() else 0.08
    base = []
    for i in range(N):
        a = 2 * math.pi * i / N
        base.append(max(radius(a, 1.655), radius(a, 1.668)) + 0.0050)
    base = [sum(base[(i + k) % N] for k in range(-4, 5)) / 9 for i in range(N)]
    v, f, uv = [], [], []
    for j in range(rows + 1):
        q = j / rows
        for i in range(N):
            a = 2 * math.pi * i / N
            fr = max(0.0, math.cos(a + math.pi / 2)) ** 1.0            # 1 at the forehead (-y)
            arch = 0.020 * smoothstep(math.cos(a + math.pi / 2), 0.80, 0.97)
            z0 = 1.6480 + arch + tilt * (-(math.sin(a)) * base[i]) * 0.55
            z1 = 1.7215 + 0.004 * math.cos(a + math.pi / 2)
            if q <= 0.78:
                k = q / 0.78
                r = base[i] * (1 - 0.055 * k * k)
                z = z0 + (z1 - z0) * k
            else:
                k = (q - 0.78) / 0.22
                r = base[i] * 0.945 * (1 - k ** 1.6 * 0.995)
                z = z1 + 0.0085 * math.sin(k * math.pi / 2)
            v.append((c.x + r * math.cos(a), c.y + r * math.sin(a), z + SHIFT))
            uv.append((i / N, q))
    for j in range(rows):
        for i in range(N):
            f.append((j * N + i, j * N + (i + 1) % N, (j + 1) * N + (i + 1) % N, (j + 1) * N + i))
    m, t, p, _ = nodes("Cap embroidery")
    u = nd(t, "ShaderNodeUVMap")
    mp = nd(t, "ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (22, 7.5, 1)
    t.links.new(u.outputs[0], mp.inputs[0])

    def mth(op, a, b=0.0):
        n = nd(t, "ShaderNodeMath", operation=op)
        for k, x in enumerate((a, b)):
            if hasattr(x, "links"):
                t.links.new(x, n.inputs[k])
            else:
                n.inputs[k].default_value = x
        return n.outputs[0]
    sp = nd(t, "ShaderNodeSeparateXYZ")
    t.links.new(mp.outputs[0], sp.inputs[0])
    fx = mth("ABSOLUTE", mth("SUBTRACT", mth("FRACT", sp.outputs[0]), 0.5))
    fy = mth("ABSOLUTE", mth("SUBTRACT", mth("FRACT", sp.outputs[1]), 0.5))
    dia = mth("ADD", fx, fy)
    r = nd(t, "ShaderNodeValToRGB")
    r.color_ramp.interpolation = "CONSTANT"
    e = r.color_ramp.elements
    CP = LOOK["cap"]
    e[0].position, e[0].color = 0.0, (*CP[0], 1)
    e[1].position, e[1].color = 0.13, (*CP[1], 1)
    for pos, col in ((0.30, CP[2]), (0.37, CP[3]), (0.56, CP[4]), (0.64, CP[5])):
        x = e.new(pos)
        x.color = (*col, 1)
    t.links.new(mth("MULTIPLY", dia, 1.0), r.inputs[0])
    fade = nd(t, "ShaderNodeValToRGB")
    fade.color_ramp.elements[0].color, fade.color_ramp.elements[1].color = (0.45, 0.42, 0.38, 1), (1, 1, 1, 1)
    t.links.new(noise_tex(t, 30, 8), fade.inputs[0])
    t.links.new(times(t, r.outputs[0], fade.outputs[0], 0.9), p.inputs["Base Color"])
    p.inputs["Roughness"].default_value, p.inputs["Sheen Weight"].default_value = 0.85, 0.3
    th = nd(t, "ShaderNodeTexWave", wave_type="BANDS", bands_direction="DIAGONAL")
    th.inputs["Scale"].default_value, th.inputs["Distortion"].default_value = 9.0, 2.0
    t.links.new(mp.outputs[0], th.inputs["Vector"])
    b = bump(t, th.outputs["Fac"], 0.8, 0.0012, bump(t, dia, 0.9, 0.0025))
    t.links.new(bump(t, noise_tex(t, 700, 3), 0.5, 0.0008, b), p.inputs["Normal"])
    me = mesh("Cap", v, f, [m])
    lay = me.uv_layers.new(name="UV")
    for poly in me.polygons:
        us = [uv[me.loops[li].vertex_index] for li in poly.loop_indices]
        wrap = max(x[0] for x in us) - min(x[0] for x in us) > 0.5
        for li, x in zip(poly.loop_indices, us):
            lay.data[li].uv = (x[0] + (1 if wrap and x[0] < 0.5 else 0), x[1])
    ob = link(bpy.data.objects.new("Cap", me))
    ob.matrix_world = Matrix(D["J_headmat"].tolist()) @ Matrix(D["J_headrest"].tolist()).inverted()
    s = ob.modifiers.new("Thick", "SOLIDIFY")
    s.thickness, s.offset = 0.0035, 1
    ob.modifiers.new("Sub", "SUBSURF").render_levels = 1
    return ob


def collar(mat):
    """Stand collar on the neck opening, button placket and buttons, fitted to the draped shirt."""
    from collections import defaultdict
    v = [Vector(map(float, p)) for p in D["kameez_v"]]
    f, i = [], 0
    for k in D["kameez_n"]:
        f.append(tuple(int(x) for x in D["kameez_i"][i:i + k]))
        i += k
    cnt = defaultdict(int)
    for p in f:
        for a, b in zip(p, p[1:] + p[:1]):
            cnt[(min(a, b), max(a, b))] += 1
    adj = defaultdict(list)
    for (a, b), c in cnt.items():
        if c == 1:
            adj[a].append(b)
            adj[b].append(a)
    neck = J("neck01").lerp(J("head"), 0.25)
    start = min(adj, key=lambda q: (v[q] - neck).length)
    lp, prev = [start], None
    while True:
        nx = [q for q in adj[lp[-1]] if q != prev and q not in lp[-3:]]
        if not nx or nx[0] == start:
            break
        prev = lp[-1]
        lp.append(nx[0])
        if len(lp) > 400:
            break
    pts = [v[q] for q in lp]
    n = len(pts)
    for _ in range(6):
        pts = [(pts[k - 1] + pts[k] * 2 + pts[(k + 1) % n]) / 4 for k in range(n)]
    c = sum(pts, Vector()) / n
    up = (J("head") - J("neck01")).normalized()
    front = min(range(n), key=lambda k: pts[k].y)
    print("collar loop", n)
    vs, fs, R = [], [], 7
    order = [(front + 2 + k) % n for k in range(n - 3)]               # open at the throat
    for j in range(R):
        q = j / (R - 1)
        for k in order:
            d = pts[k] - c
            d -= up * d.dot(up)
            vs.append(pts[k] + d.normalized() * (0.004 - 0.016 * q) + up * (-0.012 + 0.040 * q))
    m = len(order)
    for j in range(R - 1):
        for k in range(m - 1):
            fs.append((j * m + k, j * m + k + 1, (j + 1) * m + k + 1, (j + 1) * m + k))
    ob = link(bpy.data.objects.new("Collar", mesh("Collar", vs, fs, [mat])))
    sd = ob.modifiers.new("Thick", "SOLIDIFY")
    sd.thickness, sd.offset = 0.0035, 1
    ob.modifiers.new("Sub", "SUBSURF").render_levels = 2
    tree = BVHTree.FromPolygons(v, f)
    p0, path = pts[front], []
    for k in range(26):
        hit = tree.ray_cast(Vector((p0.x + 0.002, p0.y - 0.4, p0.z - 0.004 - 0.0105 * k)), Vector((0, 1, 0)), 1.0)
        if hit[0] is not None:
            path.append(hit[0] + Vector((0, -0.0075, 0)))
    for _ in range(4):
        path = [path[0]] + [(a + b * 2 + c_) / 4 for a, b, c_ in zip(path, path[1:], path[2:])] + [path[-1]]
    pl = board("Placket", path, 0.030, 0.003, mat, Vector((1, 0, 0)))
    pl.modifiers["Bevel"].width = 0.001
    btn = plain("Button", (0.55, 0.50, 0.42), 0.3)
    for k in (3, 10, 17):
        if k + 1 < len(path):
            d = (path[k + 1] - path[k - 1]).normalized()
            bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.0055, depth=0.0022, location=path[k] + Vector((1, 0, 0)).cross(d) * -0.0 + Vector((0, -0.0030, 0)))
            o = bpy.context.object
            o.rotation_mode = "QUATERNION"
            o.rotation_quaternion = d.cross(Vector((1, 0, 0))).to_track_quat("Z", "Y")
            o.data.materials.append(btn)
            o.modifiers.new("Bevel", "BEVEL").width = 0.0006


def man():
    body = load("body", [skin_mat(), hair_mat()], 2)
    rest = D["rest"]
    for g, fn in (("beard", beard_weight), ("scalp", scalp_weight)):
        vg = body.vertex_groups.new(name=g)
        for i, p in enumerate(rest):
            w = fn((p[0], p[1], p[2] - SHIFT))
            if w > 0.01:
                vg.add([i], w, "REPLACE")
    hair(body, "Beard", "beard", 3400, 0.30, 2 if False else 2, 9, 0.0035)
    hair(body, "Scalp", "scalp", 2600, 0.16, 2, 8, 0.0015)
    m, t, p, _ = nodes("Eye")
    t.links.new(image(t, HERE / "char" / "eye.png").outputs[0], p.inputs["Base Color"])
    p.inputs["Roughness"].default_value, p.inputs["Coat Weight"].default_value, p.inputs["Coat Roughness"].default_value = 0.15, 1.0, 0.02
    load("eyes", [m], 1)
    load("eyebrows", [card_mat("Brow", HERE / "char" / "brow.png", (0.035, 0.028, 0.024))], 1)
    load("eyelashes", [card_mat("Lash", HERE / "char" / "lash.png", (0.010, 0.008, 0.007))], 1)
    for n, col in (("kameez", LOOK["cloth"]), ("shalwar", LOOK["cloth2"])):
        ob = load(n, [cotton(n, col)], 2)
        sm = ob.modifiers.new("Ease", "SMOOTH")
        sm.factor, sm.iterations = 0.5, 2
        ob.modifiers.move(1, 0)
        dp = ob.modifiers.new("Layer", "DISPLACE")                # keep the shirt outside the shalwar
        dp.strength, dp.mid_level = (0.004 if n == "kameez" else -0.004), 0.0
        sd = ob.modifiers.new("Thick", "SOLIDIFY")
        sd.thickness = 0.0016
    collar(cotton("Collar", LOOK["cloth"]))
    cap()
    return body


# ------------------------------------------------------------------ boat, nets, sea, light
def wood(rep, name, tint=(1, 1, 1), scale=1.0, rot=0.0, key="planks"):
    a = rep.get(key, {})
    m, t, p, _ = nodes(name)
    mp = nd(t, "ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (scale,) * 3
    mp.inputs["Rotation"].default_value = (0, 0, rot)
    t.links.new(nd(t, "ShaderNodeTexCoord").outputs["Object"], mp.inputs[0])
    p.inputs["Roughness"].default_value = 0.7
    if "col" in a:
        def box(k, colour):
            i = image(t, a[k], colour, mp.outputs[0])
            i.projection, i.projection_blend = "BOX", 0.15
            return i.outputs[0]
        t.links.new(times(t, box("col", True), tint), p.inputs["Base Color"])
        if "rough" in a:
            t.links.new(box("rough", False), p.inputs["Roughness"])
        if "nor" in a:
            n = nd(t, "ShaderNodeNormalMap")
            t.links.new(box("nor", False), n.inputs["Color"])
            t.links.new(n.outputs[0], p.inputs["Normal"])
    else:
        p.inputs["Base Color"].default_value = (0.25 * tint[0], 0.18 * tint[1], 0.11 * tint[2], 1)
    return m


def board(name, path, w, h, mat, side=Vector((0, 0, 1))):
    """A bevelled plank swept along a path; w along `side`, h across it."""
    v, f = [], []
    for i, p in enumerate(path):
        d = (path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]).normalized()
        s = (side - d * side.dot(d)).normalized()
        n = d.cross(s)
        for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            v.append(p + s * a * w / 2 + n * b * h / 2)
    for i in range(len(path) - 1):
        for k in range(4):
            a, b = 4 * i + k, 4 * i + (k + 1) % 4
            f.append((a, b, b + 4, a + 4))
    f += [(3, 2, 1, 0), tuple(4 * (len(path) - 1) + k for k in range(4))]
    ob = link(bpy.data.objects.new(name, mesh(name, v, f, [mat], smooth=False)))
    b = ob.modifiers.new("Bevel", "BEVEL")
    b.width, b.segments = 0.006, 2
    return ob


def boat(rep, deck, seat):
    paint = wood(rep, "Painted hull", (0.42, 0.72, 0.95), 0.9, key="painted")
    inner = wood(rep, "Inner planks", (0.80, 0.72, 0.62), 0.8)
    worn = wood(rep, "Worn rail", (0.95, 0.80, 0.62), 1.3)
    Y = seat.y
    side = lambda x: Y + 1.12 - 0.055 * x * x
    xs = [-3.4 + 6.8 * i / 34 for i in range(35)]
    for k in range(5):
        z = deck + 0.06 + 0.128 * k
        board(f"Strake {k}", [Vector((x, side(x) + 0.05 * (k / 4) + rnd.uniform(-0.002, 0.002), z + 0.035 * x * x * 0.3)) for x in xs], 0.122, 0.03, paint if k > 2 else inner)
    for k in range(9):
        x = -3.0 + 0.75 * k
        board(f"Rib {k}", [Vector((x, side(x) - 0.045, deck + z * 0.1)) for z in range(0, 7)], 0.06, 0.05, inner, Vector((1, 0, 0)))
    board("Rail", [Vector((x, side(x) + 0.04, deck + 0.70 + 0.0105 * x * x)) for x in xs], 0.05, 0.16, worn)
    y = Y - 2.2
    while y < Y + 1.1:
        board("Deck board", [Vector((-3.2 + 0.4 * i, y, deck - 0.018 + rnd.uniform(-0.002, 0.002))) for i in range(17)], 0.030, 0.138, inner)
        y += 0.146
    board("Thwart", [Vector((-1.7 + 0.2 * i, seat.y + 0.02, seat.z - 0.03)) for i in range(18)], 0.05, 0.34, worn)
    for x in (-1.2, 1.2):
        board("Thwart leg", [Vector((x, seat.y + 0.02, deck + (seat.z - 0.05 - deck) * i / 4)) for i in range(5)], 0.08, 0.22, inner, Vector((1, 0, 0)))


def net_heap(c, rx, ry, h, colour, n, seed):
    r = random.Random(seed)

    def top(x, y):
        q = (x / rx) ** 2 + (y / ry) ** 2
        lump = 0.30 * noise.fractal(Vector((x * 3.2 + seed, y * 3.2, 1)), 1, 2, 4)
        return max(0.0, h * (max(0, 1 - q)) ** 0.6 * (1 + lump))
    v, f, N = [], [], 60
    for j in range(N + 1):
        for i in range(N + 1):
            x, y = rx * (2 * i / N - 1), ry * (2 * j / N - 1)
            v.append(c + Vector((x, y, top(x, y) - 0.012)))
    for j in range(N):
        for i in range(N):
            k = j * (N + 1) + i
            f.append((k, k + 1, k + N + 2, k + N + 1))
    dark = plain("Heap core", [x * 0.35 for x in colour], 0.95, 0, 0.8, 40)
    link(bpy.data.objects.new("Heap", mesh("Heap", v, f, [dark])))
    lines = []
    for _ in range(n):
        p = Vector((r.gauss(0, 0.45) * rx, r.gauss(0, 0.45) * ry, 0))
        a, pts = r.uniform(0, 6.28), []
        for i in range(70):
            a += r.gauss(0, 0.45)
            q = p + Vector((math.cos(a), math.sin(a), 0)) * 0.014
            if (q.x / rx) ** 2 + (q.y / ry) ** 2 > 0.96:
                a += 1.6
                continue
            p = q
            pts.append(c + Vector((p.x, p.y, top(p.x, p.y) + 0.004 + 0.010 * r.random())))
        if len(pts) > 5:
            lines.append(pts)
    U.curve("Heap twine", lines, 0.0011, plain("Heap twine", colour, 0.7, 0, 0.3, 200), 0)
    fl = plain("Cork float", (0.62, 0.24, 0.05), 0.6, 0, 0.5, 16)
    for _ in range(7):
        x, y = r.uniform(-0.6, 0.6) * rx, r.uniform(-0.7, 0.6) * ry
        bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=14, radius=0.032, location=c + Vector((x, y, top(x, y) + 0.02)))
        o = bpy.context.object
        o.scale = (1.5, 1, 1)
        o.rotation_euler = (r.uniform(-1, 1), r.uniform(-1, 1), r.uniform(0, 3))
        o.data.materials.append(fl)
        bpy.ops.object.shade_smooth()


def sea(level):
    bpy.ops.mesh.primitive_plane_add(size=1, location=(0, 0, level))
    ob = bpy.context.object
    ob.name = "Sea"
    o = ob.modifiers.new("Ocean", "OCEAN")
    o.geometry_mode, o.spatial_size, o.resolution, o.viewport_resolution = "GENERATE", 50, 20, 8
    o.repeat_x = o.repeat_y = 5
    o.wave_scale, o.choppiness, o.wind_velocity, o.time, o.random_seed = 0.32, 0.9, 6, 3.0, 5
    ob.location = (-100, -30, level)
    m, t, p, _ = nodes("Sea water")
    p.inputs["Base Color"].default_value = (0.012, 0.045, 0.055, 1)
    p.inputs["Roughness"].default_value, p.inputs["IOR"].default_value = 0.06, 1.333
    t.links.new(bump(t, noise_tex(t, 5.0, 8, 0.6), 0.25, 0.03), p.inputs["Normal"])
    ob.data.materials.append(m)
    bpy.ops.mesh.primitive_plane_add(size=16000, location=(0, 0, level - 0.25))
    bpy.context.object.data.materials.append(m)


def light(scene, rep, sun_az):
    w = bpy.data.worlds.new("Dawn")
    scene.world = w
    w.use_nodes = True
    t = w.node_tree
    bg = t.nodes["Background"]
    if "sky" in rep:
        im = bpy.data.images.load(str(Path(rep["sky"]["hdr"]).resolve()))
        W, H = im.size
        px = np.empty(W * H * 4, np.float32)
        im.pixels.foreach_get(px)
        lum = px.reshape(H, W, 4)[:, :, :3].sum(2)
        lum = lum.reshape(H // 8, 8, W // 8, 8).mean((1, 3))
        j, i = np.unravel_index(lum.argmax(), lum.shape)
        u = (i + 0.5) / lum.shape[1]
        # equirectangular: direction azimuth = pi - 2 pi u (Blender: u = 0.5 looks to -Y ... measured from atan2(y, -x))
        az = math.atan2(-math.sin(2 * math.pi * (u - 0.5)) if False else 0, 1)
        phi = 2 * math.pi * (u - 0.5)                               # u = atan2(d.y, -d.x) / 2pi + 0.5
        az = math.atan2(math.sin(phi), -math.cos(phi))
        print(f"sky brightest at u={u:.3f}, elevation {180 * ((j + 0.5) / lum.shape[0] - 0.5):.0f} deg, azimuth {math.degrees(az):.0f}")
        mp = nd(t, "ShaderNodeMapping")
        mp.inputs["Rotation"].default_value = (0, 0, az - sun_az)
        t.links.new(nd(t, "ShaderNodeTexCoord").outputs["Generated"], mp.inputs[0])
        e = nd(t, "ShaderNodeTexEnvironment")
        e.image = im
        t.links.new(mp.outputs[0], e.inputs[0])
        t.links.new(e.outputs[0], bg.inputs[0])
        bg.inputs[1].default_value = 0.62
    else:
        bg.inputs[0].default_value = (0.5, 0.42, 0.40, 1)
    sd = bpy.data.lights.new("Sun", "SUN")
    sd.energy, sd.angle, sd.color = 4.5, math.radians(2.0), (1.0, 0.60, 0.30)
    so = link(bpy.data.objects.new("Sun", sd))
    so.rotation_mode = "QUATERNION"
    d = Vector((math.cos(sun_az), math.sin(sun_az), math.tan(math.radians(13))))
    so.rotation_quaternion = (-d).to_track_quat("-Z", "Y")


AFTER_MAN = None


def build(assets):
    scene = bpy.context.scene
    for ob in list(scene.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    rp = Path(assets) / "report.json"
    rep = json.loads(rp.read_text()) if rp.exists() else {}
    man()
    if AFTER_MAN:
        AFTER_MAN()
    deck = float(D["body_v"][:, 2].min()) - 0.004
    sv = D["shalwar_v"]
    back = sv[(np.abs(sv[:, 0]) < 0.2) & (sv[:, 1] > float(np.percentile(sv[:, 1], 70)))]
    seat = Vector((0, float(J("spine01").y) * 0 + 0.03, float(back[:, 2].min()) + 0.004))
    print("deck", round(deck, 3), "seat", [round(x, 3) for x in seat])
    boat(rep, deck, seat)
    net_heap(Vector((-0.66, 0.10, seat.z)), 0.34, 0.24, 0.27, (0.045, 0.19, 0.12), 700, 3)
    net_heap(Vector((0.70, 0.12, seat.z)), 0.32, 0.24, 0.20, (0.05, 0.15, 0.24), 600, 9)
    sea(deck - 0.55)
    # the fish on his right palm
    bv = D["body_v"]
    f, i = [], 0
    for k in D["body_n"]:
        f.append(tuple(int(x) for x in D["body_i"][i:i + k]))
        i += k
    tree = BVHTree.FromPolygons([Vector(map(float, p)) for p in bv], f)
    a, b = J("wrist.R"), J("finger3-1.R")
    c = a.lerp(b, 0.80)
    hit = tree.ray_cast(c + Vector((0, 0, 0.10)), Vector((0, 0, -1)), 0.3)
    along = (J("finger3-1.R") - J("wrist.R")).normalized()
    across = (J("finger5-1.R") - J("finger2-1.R")).normalized()
    nose = (along * 0.80 + across * 0.55)
    n = hit[1] if hit[1].z > 0 else -hit[1]
    nose = (nose - n * nose.dot(n)).normalized()
    fs = [(k, me) for k, me in U.fish_set()]
    me = [m for k, m in fs if k == 0][2]
    for m in me.materials:
        if m.name.startswith("Fish"):
            pb = m.node_tree.nodes["Principled BSDF"]
            for x in m.node_tree.nodes:
                if x.bl_idname == "ShaderNodeMix":
                    x.inputs["Factor"].default_value = 0.22
            pb.inputs["Metallic"].default_value, pb.inputs["Roughness"].default_value = 0.72, 0.24
            pb.inputs["Coat Weight"].default_value, pb.inputs["Coat Roughness"].default_value = 1.0, 0.06
    L = 0.108
    n_up = n
    see = (Vector((-0.46, J("head").y - 1.62, hit[0].z + 0.40)) - hit[0]).normalized()
    n = n * 0.75 + see * 0.65                                       # lean the flank toward the lens
    n = (n - nose * nose.dot(n)).normalized()
    zax = nose.cross(n).normalized()                                 # fish lies on its flank: its side faces the sky
    M = Matrix((nose, n, zax)).transposed().to_4x4()
    fish = link(bpy.data.objects.new("Little fish", me))
    fish.matrix_world = Matrix.Translation(hit[0] + n_up * 0.0085) @ M @ Matrix.Scale(L, 4)
    light(scene, rep, math.radians(62))
    head, hand = J("head"), hit[0]
    cam = Vector((-0.46, head.y - 1.62, hand.z + 0.40))
    aim = Vector((-0.005, head.y + 0.03, (head.z + hand.z) / 2 - 0.045))
    ad = bpy.data.lights.new("Bounce", "AREA")                        # soft light coming back off the water and sail
    ad.shape, ad.size, ad.energy, ad.color = "DISK", 1.6, 16, (0.80, 0.88, 1.0)
    ao = link(bpy.data.objects.new("Bounce", ad))
    ao.location = (-1.7, head.y - 1.5, head.z + 0.5)
    ao.rotation_mode = "QUATERNION"
    ao.rotation_quaternion = (aim - ao.location).to_track_quat("-Z", "Y")
    cd = bpy.data.cameras.new("Cam")
    cd.lens, cd.sensor_fit, cd.sensor_height, cd.clip_start, cd.clip_end = 55, "VERTICAL", 36, 0.02, 9000
    cd.dof.use_dof, cd.dof.focus_distance, cd.dof.aperture_fstop = True, (hand.lerp(head, 0.45) - cam).length, 3.2
    co = link(bpy.data.objects.new("Cam", cd))
    co.location = cam
    co.rotation_mode = "QUATERNION"
    co.rotation_quaternion = (aim - cam).to_track_quat("-Z", "Y")
    scene.camera = co
    return scene


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--assets", default="one_sea_assets")
    ap.add_argument("--out", default="out")
    ap.add_argument("--samples", type=int, default=320)
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    t0 = time.time()
    scene = build(a.assets)
    print(f"built in {time.time() - t0:.0f}s", flush=True)
    r, c = scene.render, scene.cycles
    r.engine, c.device = "CYCLES", "CPU"
    r.resolution_x, r.resolution_y, r.resolution_percentage = 720, 1280, 100
    c.samples, c.use_adaptive_sampling, c.adaptive_threshold = a.samples, True, 0.015
    c.use_denoising, c.denoiser = True, "OPENIMAGEDENOISE"
    c.max_bounces, c.transparent_max_bounces, c.sample_clamp_indirect = 8, 16, 5
    r.hair_type = "STRAND" if hasattr(r, "hair_type") else r.hair_type
    scene.view_settings.view_transform, scene.view_settings.look = "AgX", "AgX - Medium High Contrast"
    scene.view_settings.exposure = -0.05
    r.image_settings.file_format = "PNG"
    Path(a.out).mkdir(parents=True, exist_ok=True)
    r.filepath = str((Path(a.out) / "test_fisherman.png").resolve())
    t1 = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"rendered in {time.time() - t1:.0f}s", flush=True)


if __name__ == "__main__":
    main()
