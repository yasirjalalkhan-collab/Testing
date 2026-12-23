"""One Sea, shot 4: a fine-mesh bottom trawl dragged over the sea bed, seen from below. Blender 4.3 Cycles, 720x1280.
    blender -b -P underwater.py -- --assets one_sea_assets --out out [--samples 256]"""
import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

import bpy
from mathutils import Matrix, Vector, noise

W, H = 720, 1280
rnd = random.Random(12)
WATER = (0.030, 0.135, 0.150)


# ------------------------------------------------------------------ helpers
def link(ob, parent=None):
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = parent
    return ob


def mesh(name, v, f, mats=(), smooth=True):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(p) for p in v], [], f)
    me.update()
    for m in mats:
        me.materials.append(m)
    if smooth:
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    return me


def nodes(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    t = m.node_tree
    return m, t, t.nodes.get("Principled BSDF"), t.nodes.get("Material Output")


def nd(t, kind, **kw):
    n = t.nodes.new(kind)
    for k, v in kw.items():
        setattr(n, k, v)
    return n


def plain(name, col, rough=0.6, metal=0.0, bump=0.0, scale=60.0):
    m, t, p, _ = nodes(name)
    tc = nd(t, "ShaderNodeTexCoord")
    n = nd(t, "ShaderNodeTexNoise")
    n.inputs["Scale"].default_value, n.inputs["Detail"].default_value = scale, 8
    t.links.new(tc.outputs["Object"], n.inputs["Vector"])
    r = nd(t, "ShaderNodeValToRGB")
    r.color_ramp.elements[0].position, r.color_ramp.elements[1].position = 0.35, 0.68
    r.color_ramp.elements[0].color = (*[c * 0.45 for c in col], 1)
    r.color_ramp.elements[1].color = (*[min(1, c * 1.25) for c in col], 1)
    t.links.new(n.outputs["Fac"], r.inputs[0])
    t.links.new(r.outputs[0], p.inputs["Base Color"])
    p.inputs["Roughness"].default_value, p.inputs["Metallic"].default_value = rough, metal
    if bump:
        b = nd(t, "ShaderNodeBump")
        b.inputs["Strength"].default_value, b.inputs["Distance"].default_value = bump, 0.01
        t.links.new(n.outputs["Fac"], b.inputs["Height"])
        t.links.new(b.outputs[0], p.inputs["Normal"])
    return m


# ------------------------------------------------------------------ sea bed
def ground(x, y):
    p = Vector((x * 0.09, y * 0.09, 0.3))
    z = 0.55 * noise.fractal(p, 1.0, 2.0, 4) + 0.05 * math.sin(2.1 * y + 1.3 * noise.noise(Vector((x * 0.5, y * 0.5, 0))) * 4)
    if y > 0.0 and abs(x) < 5.2:                                   # the strip the net has already scraped flat
        k = min(1, y / 1.2) * min(1, (5.2 - abs(x)) / 0.7)
        z = z * (1 - 0.75 * k) - 0.12 * k + 0.035 * k * math.sin(x * 9.0)
    return z


def sand_material(a):
    m, t, p, out = nodes("Sea bed")
    tc = nd(t, "ShaderNodeTexCoord")
    mp = nd(t, "ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (0.85, 0.85, 0.85)
    t.links.new(tc.outputs["Object"], mp.inputs["Vector"])

    def img(path, colour):
        i = nd(t, "ShaderNodeTexImage")
        i.image = bpy.data.images.load(str(Path(path).resolve()))
        if not colour:
            i.image.colorspace_settings.name = "Non-Color"
        t.links.new(mp.outputs[0], i.inputs[0])
        return i.outputs[0]
    p.inputs["Roughness"].default_value = 0.9
    big = nd(t, "ShaderNodeTexNoise")
    big.inputs["Scale"].default_value, big.inputs["Detail"].default_value = 0.5, 10
    t.links.new(tc.outputs["Object"], big.inputs["Vector"])
    mix = nd(t, "ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
    mix.inputs["Factor"].default_value = 0.8
    cr = nd(t, "ShaderNodeValToRGB")
    cr.color_ramp.elements[0].position, cr.color_ramp.elements[1].position = 0.38, 0.62
    cr.color_ramp.elements[0].color, cr.color_ramp.elements[1].color = (0.55, 0.56, 0.45, 1), (1, 0.97, 0.90, 1)
    t.links.new(big.outputs["Fac"], cr.inputs[0])
    t.links.new(cr.outputs[0], mix.inputs["B"])
    if "col" in a:
        t.links.new(img(a["col"], True), mix.inputs["A"])
    else:
        mix.inputs["A"].default_value = (0.42, 0.35, 0.25, 1)
    br = nd(t, "ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
    br.inputs["Factor"].default_value, br.inputs["B"].default_value = 1.0, (2.1, 1.85, 1.5, 1)
    t.links.new(mix.outputs["Result"], br.inputs["A"])
    t.links.new(br.outputs["Result"], p.inputs["Base Color"])
    if "nor" in a:
        nm = nd(t, "ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = 0.6
        t.links.new(img(a["nor"], False), nm.inputs["Color"])
        t.links.new(nm.outputs[0], p.inputs["Normal"])
    return m


def sea_bed(a):
    v, f = [], []
    xs = [s * (abs(i) / 130) ** 1.7 * 60 for i in range(-130, 131) for s in ((1 if i >= 0 else -1),)]
    ys = [-12 + 80 * (j / 300) ** 1.6 for j in range(301)]
    for y in ys:
        for x in xs:
            v.append((x, y, ground(x, y) + 0.02 * noise.fractal(Vector((x * 1.7, y * 1.7, 2)), 1, 2, 4)))
    n = len(xs)
    for j in range(300):
        for i in range(n - 1):
            k = j * n + i
            f.append((k, k + 1, k + n + 1, k + n))
    ob = link(bpy.data.objects.new("Sea bed", mesh("Sea bed", v, f, [sand_material(a)])))
    return ob


# ------------------------------------------------------------------ fish
def fish_material(back, side):
    m, t, p, _ = nodes("Fish")
    tc = nd(t, "ShaderNodeTexCoord")
    sep = nd(t, "ShaderNodeSeparateXYZ")
    t.links.new(tc.outputs["Object"], sep.inputs[0])
    n = nd(t, "ShaderNodeTexNoise")
    n.inputs["Scale"].default_value, n.inputs["Detail"].default_value = 14, 6
    t.links.new(tc.outputs["Object"], n.inputs["Vector"])
    ad = nd(t, "ShaderNodeMath", operation="MULTIPLY_ADD")
    t.links.new(n.outputs["Fac"], ad.inputs[0])
    ad.inputs[1].default_value = 0.10
    t.links.new(sep.outputs["Z"], ad.inputs[2])
    r = nd(t, "ShaderNodeValToRGB")
    e = r.color_ramp.elements
    e[0].position, e[0].color = 0.0, (0.58, 0.60, 0.57, 1)
    e[1].position, e[1].color = 1.0, (*back, 1)
    x = e.new(0.42)
    x.color = (*side, 1)
    x = e.new(0.62)
    x.color = (*[(a + b) / 2 for a, b in zip(back, side)], 1)
    mr = nd(t, "ShaderNodeMapRange")
    mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = -0.10, 0.22
    t.links.new(ad.outputs[0], mr.inputs["Value"])
    t.links.new(mr.outputs[0], r.inputs[0])
    sp = nd(t, "ShaderNodeTexNoise")
    sp.inputs["Scale"].default_value, sp.inputs["Detail"].default_value = 38, 3
    t.links.new(tc.outputs["Object"], sp.inputs["Vector"])
    sr = nd(t, "ShaderNodeValToRGB")
    sr.color_ramp.elements[0].position, sr.color_ramp.elements[1].position = 0.40, 0.56
    sr.color_ramp.elements[0].color, sr.color_ramp.elements[1].color = (0.34, 0.36, 0.34, 1), (1, 1, 1, 1)
    t.links.new(sp.outputs["Fac"], sr.inputs[0])
    mu = nd(t, "ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
    mu.inputs["Factor"].default_value = 0.75
    t.links.new(r.outputs[0], mu.inputs["A"])
    t.links.new(sr.outputs[0], mu.inputs["B"])
    t.links.new(mu.outputs["Result"], p.inputs["Base Color"])
    p.inputs["Metallic"].default_value, p.inputs["Roughness"].default_value = 0.50, 0.30
    mp = nd(t, "ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (70, 20, 95)
    t.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    vo = nd(t, "ShaderNodeTexVoronoi")
    vo.inputs["Scale"].default_value = 1
    t.links.new(mp.outputs[0], vo.inputs["Vector"])
    b = nd(t, "ShaderNodeBump")
    b.inputs["Strength"].default_value, b.inputs["Distance"].default_value = 0.95, 0.006
    t.links.new(vo.outputs["Distance"], b.inputs["Height"])
    t.links.new(b.outputs[0], p.inputs["Normal"])
    return m


def fish_mesh(name, bend, deep, mats, young=False):
    """Unit-length fish, nose at +x 0.5; body, fins and eyes in one mesh, bent sideways as in a tail beat."""
    prof = [(0.0, 0.004), (0.02, 0.028), (0.06, 0.058), (0.12, 0.088), (0.20, 0.112), (0.30, 0.124), (0.42, 0.120), (0.54, 0.100),
            (0.66, 0.072), (0.76, 0.044), (0.83, 0.026), (0.87, 0.021), (0.89, 0.020)]
    if young:                                                         # small fish: blunt head, big eye
        prof[:4] = [(0.0, 0.010), (0.02, 0.046), (0.06, 0.078), (0.12, 0.102)]
    v, f, mi, seg = [], [], [], 18
    off = lambda u: bend * (u - 0.25) ** 2 * math.copysign(1, u - 0.25) if u > 0.25 else 0.0
    for u, r in prof:
        for s in range(seg):
            a = 2 * math.pi * s / seg
            zz = math.sin(a) * r * deep * (1.0 if math.sin(a) > 0 else 0.92)
            v.append((0.5 - u, off(u) + math.cos(a) * r * 0.46 * (1 - 0.25 * abs(math.sin(a))), zz))
    for i in range(len(prof) - 1):
        for s in range(seg):
            a, b = i * seg + s, i * seg + (s + 1) % seg
            f.append((a, a + seg, b + seg, b))
            mi.append(0)

    def fin(pts, both=False):
        k = len(v)
        v.extend(pts)
        f.append(tuple(range(k, k + len(pts))))
        mi.append(1)
    P = lambda u, z, y=0.0: (0.5 - u, off(u) + y, z)
    top = lambda u: next(r0 + (r1 - r0) * (u - u0) / (u1 - u0) for (u0, r0), (u1, r1) in zip(prof, prof[1:]) if u0 <= u <= u1) * deep
    ds = [0.30, 0.36, 0.42, 0.48, 0.54, 0.60]
    for u0, u1, h0, h1 in zip(ds, ds[1:], *((((0.010, 0.036, 0.034, 0.028, 0.022), (0.036, 0.034, 0.028, 0.022, 0.010))) if young else ((0.02, 0.085, 0.080, 0.065, 0.050), (0.085, 0.080, 0.065, 0.050, 0.022)))):
        fin([P(u0, top(u0) * 0.97), P(u1, top(u1) * 0.97), P(u1 + 0.03, top(u1) + h1), P(u0 + 0.03, top(u0) + h0)])
    for u0, u1, h0, h1 in (((0.60, 0.65, 0.026, 0.022), (0.65, 0.72, 0.022, 0.008)) if young else ((0.58, 0.64, 0.055, 0.040), (0.64, 0.72, 0.040, 0.015))):
        fin([P(u0, -top(u0) * 0.88), P(u0 + 0.03, -top(u0) * 0.9 - h0), P(u1 + 0.03, -top(u1) * 0.9 - h1), P(u1, -top(u1) * 0.88)])
    for sgn in (1, -1):                                              # forked tail
        for a0, a1 in ((0.0, 0.35), (0.35, 0.7), (0.7, 1.0)):
            tip = lambda q: P(0.94 + 0.09 * q, sgn * (0.02 + 0.135 * q))
            root = lambda q: P(0.875 + 0.04 * q, sgn * (0.004 + 0.075 * q))
            fin([root(a0), root(a1), tip(a1), tip(a0)])
        fin([P(0.24, -0.025, sgn * 0.052), P(0.29, -0.050, sgn * 0.056), P(0.38, -0.075, sgn * 0.100), P(0.36, -0.030, sgn * 0.105)])
    for sgn in (1, -1):                                              # eyes
        big = 1.75 if young else 1.0
        for (r, dy, m) in ((0.0165 * big, 0.0, 2), (0.0095 * big, 0.0085 * big, 3)):
            k, c = len(v), Vector((0.5 - 0.075, sgn * ((0.0335 if young else 0.0265) + dy), 0.020 * deep))
            for i in range(7):
                th = math.pi * (0.03 + 0.94 * i / 6)
                for s in range(12):
                    a = 2 * math.pi * s / 12
                    v.append((c.x + r * math.sin(th) * math.cos(a), c.y + 0.6 * r * math.cos(th), c.z + r * math.sin(th) * math.sin(a)))
            for i in range(6):
                for s in range(12):
                    a, b = k + i * 12 + s, k + i * 12 + (s + 1) % 12
                    f.append((a, b, b + 12, a + 12))
                    mi.append(m)
    me = mesh(name, v, f, mats)
    me.polygons.foreach_set("material_index", mi)
    return me


def fish_set(young=False):
    fin, t, p, out = nodes("Fin")
    p.inputs["Base Color"].default_value = (0.20, 0.21, 0.18, 1)
    p.inputs["Roughness"].default_value = 0.35
    w = nd(t, "ShaderNodeTexWave", wave_type="BANDS", bands_direction="X")
    w.inputs["Scale"].default_value, w.inputs["Distortion"].default_value = 28, 1.5
    t.links.new(nd(t, "ShaderNodeTexCoord").outputs["Object"], w.inputs["Vector"])
    mr = nd(t, "ShaderNodeMapRange")
    mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = 0.22, 0.75
    t.links.new(w.outputs["Fac"], mr.inputs["Value"])
    t.links.new(mr.outputs[0], p.inputs["Alpha"])
    white, black = plain("Eye ring", (0.65, 0.62, 0.45), 0.25, 0.4), plain("Pupil", (0.004, 0.004, 0.004), 0.05)
    kinds = [fish_material((0.05, 0.11, 0.12), (0.36, 0.41, 0.41)), fish_material((0.16, 0.12, 0.05), (0.42, 0.36, 0.20)),
             fish_material((0.22, 0.07, 0.05), (0.46, 0.22, 0.16))]
    out_ = []
    for k, m in enumerate(kinds):
        for b in (-0.38, -0.16, 0.14, 0.36):
            out_.append((k, fish_mesh(f"Fish {k} {b}", b, (1.0, 1.25, 1.45)[k], [m, fin, white, black], young)))
    return out_


GROUP = 0


def put_fish(fs, loc, size, heading, pitch=0.0, roll=0.0, kind=None):
    me = rnd.choice([m for k, m in fs if kind is None or k == kind])
    ob = link(bpy.data.objects.new("Fish", me))
    ob["g"] = GROUP
    ob.matrix_world = Matrix.Translation(loc) @ Matrix.Rotation(heading, 4, "Z") @ Matrix.Rotation(pitch, 4, "Y") @ Matrix.Rotation(roll, 4, "X") @ Matrix.Scale(size, 4)
    return ob


# ------------------------------------------------------------------ trawl
LEN = 22.0


def net_point(u, a):
    """u 0 (mouth) .. 1 (cod end), a angle; a belly that drags on the sand and a swollen tail."""
    s = u ** 0.85
    rx = 4.4 * (1 - s) + 0.95 * s
    rz = 2.35 * (1 - s) + 0.85 * s
    bag = math.exp(-((u - 0.90) / 0.10) ** 2)
    rx, rz = rx + 0.55 * bag, rz + 0.45 * bag
    if u > 0.94:
        k = (1 - u) / 0.06
        rx, rz = rx * max(0.10, k) ** 0.5, rz * max(0.10, k) ** 0.5
    x, z = rx * math.cos(a), rz * math.sin(a)
    if u < 0.25:                                                      # head line is set back over the ground rope
        yb = 1.6 * (0.5 + 0.5 * math.sin(a)) * (1 - u / 0.25)
    else:
        yb = 0
    y = LEN * u + yb
    cz = rz * 0.96 + 0.05
    w = 0.10 * noise.noise(Vector((x * 0.7, y * 0.45, z * 0.9))) * (0.4 + u)
    p = Vector((x * (1 + w), y, cz + z * (1 + w)))
    p.z = max(p.z, ground(p.x, p.y) + 0.03)
    return p


def curve(name, lines, radius, mat, res=1):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions, cu.bevel_depth, cu.bevel_resolution, cu.resolution_u = "3D", radius, res, 2
    for pts in lines:
        sp = cu.splines.new("POLY")
        sp.points.add(len(pts) - 1)
        for q, p in zip(sp.points, pts):
            q.co = (*p, 1)
    cu.materials.append(mat)
    return link(bpy.data.objects.new(name, cu))


def trawl(fs):
    twine = plain("Net twine", (0.018, 0.050, 0.036), 0.75, 0, 0.5, 300)
    rope = plain("Rope", (0.36, 0.29, 0.17), 0.9, 0, 0.8, 120)
    steel = plain("Rusty steel", (0.23, 0.10, 0.05), 0.75, 0.5, 0.7, 14)
    rubber = plain("Rubber", (0.035, 0.035, 0.035), 0.7, 0, 0.5, 30)
    N, turns, steps = 150, 1.15, 260
    lines = []
    for d in (1, -1):
        for i in range(N):
            a0 = 2 * math.pi * i / N
            lines.append([net_point(j / steps, a0 + d * turns * 2 * math.pi * (j / steps) ** 0.8) for j in range(steps + 1)])
    curve("Net", lines, 0.0068, twine, 0)
    for u in (0.35, 0.6, 0.8):                                        # strengthening ropes
        curve("Belly rope", [[net_point(u, 2 * math.pi * i / 96) for i in range(97)]], 0.014, rope)
    head = [net_point(0, math.pi * i / 60) for i in range(61)]
    foot = [net_point(0, -math.pi * i / 60) for i in range(61)]
    curve("Head line", [head], 0.026, rope, 3)
    curve("Ground rope", [foot], 0.034, steel, 3)
    floatm = plain("Float", (0.75, 0.30, 0.05), 0.45, 0, 0.3, 8)
    for i in range(3, 58, 4):
        p = head[i]
        bpy.ops.mesh.primitive_uv_sphere_add(segments=28, ring_count=16, radius=0.115, location=p + Vector((0, 0, 0.12)))
        o = bpy.context.object
        o.data.materials.append(floatm)
        bpy.ops.object.shade_smooth()
    for i in range(2, 59):                                            # rubber bobbins with steel links between them
        p, q = foot[i], foot[min(60, i + 1)]
        big = i % 3 == 0
        bpy.ops.mesh.primitive_torus_add(major_radius=0.105 if big else 0.052, minor_radius=0.062 if big else 0.026, major_segments=28, minor_segments=14, location=p)
        o = bpy.context.object
        o.rotation_mode = "QUATERNION"
        o.rotation_quaternion = (q - p).to_track_quat("Z", "Y")
        o.data.materials.append(rubber if big else steel)
        bpy.ops.object.shade_smooth()
    for s in (1, -1):                                                 # bridles to the otter boards
        a, b = net_point(0, 0 if s > 0 else math.pi), Vector((s * 8.5, -10, 0.9))
        curve("Bridle", [[a.lerp(b, i / 30) - Vector((0, 0, 0.35 * math.sin(math.pi * i / 30))) for i in range(31)]], 0.022, steel, 3)
    global GROUP
    GROUP = 1
    # the catch: young fish swept down the funnel and packed in the cod end
    for _ in range(520):
        u, a, r = rnd.random() ** 0.8 * 0.80 + 0.03, rnd.uniform(0, 6.283), rnd.random() ** 0.5 * 0.86
        c = net_point(u, 0).lerp(net_point(u, math.pi), 0.5)
        p = c.lerp(net_point(u, a), r)
        p.z = max(p.z, ground(p.x, p.y) + 0.10)
        put_fish(fs, p, rnd.choice((0.14, 0.17, 0.2, 0.24, 0.42)), -math.pi / 2 + rnd.gauss(0, 0.7), rnd.gauss(0, 0.35), rnd.gauss(0, 0.4))
    GROUP = 2
    for _ in range(950):
        u, a, r = rnd.uniform(0.80, 0.975), rnd.uniform(0, 6.283), rnd.random() ** 0.4 * 0.95
        c = net_point(u, math.pi / 2).lerp(net_point(u, -math.pi / 2), 0.5)
        put_fish(fs, c.lerp(net_point(u, a), r), rnd.uniform(0.2, 0.42), rnd.uniform(0, 6.28), rnd.uniform(-1.2, 1.2), rnd.uniform(-3, 3))


# ------------------------------------------------------------------ dressing
def rocks(rep):
    src = []
    for key in ("rock_a", "rock_b"):
        if key not in rep:
            continue
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(Path(rep[key]["gltf"]).resolve()))
        for o in set(bpy.data.objects) - before:
            if o.type == "MESH":
                src.append(o.data)
        for o in set(bpy.data.objects) - before:
            bpy.data.objects.remove(o, do_unlink=True)
    if not src:
        print("NO SCANNED ROCKS")
        return
    spots = [(1.9, -5.4, 0.7), (-2.4, -4.0, 1.0), (4.9, -3.0, 1.5), (-5.6, -1.5, 1.9), (-0.6, -5.2, 0.35), (2.6, -4.4, 0.45), (0.4, -5.6, 0.3)]
    spots += [(rnd.choice((-1, 1)) * rnd.uniform(6, 26), rnd.uniform(-2, 40), rnd.uniform(0.6, 2.8)) for _ in range(26)]
    for x, y, s in spots:
        me = rnd.choice(src)
        d = max(max(c[i] for c in (v.co for v in me.vertices)) - min(c[i] for c in (v.co for v in me.vertices)) for i in range(3)) if not hasattr(rocks, me.name) else getattr(rocks, me.name)
        setattr(rocks, me.name, d)
        ob = link(bpy.data.objects.new("Rock", me))
        ob.scale = (s / d,) * 3
        ob.rotation_euler = (math.pi / 2 + rnd.uniform(-0.2, 0.2), rnd.uniform(-0.2, 0.2), rnd.uniform(0, 6.28)) if False else (rnd.uniform(-0.2, 0.2), rnd.uniform(-0.2, 0.2), rnd.uniform(0, 6.28))
        ob.location = (x, y, ground(x, y) - 0.10 * s)


def weeds():
    """Sea grass and small bushy weed, only where the net has not passed."""
    m, t, p, _ = nodes("Weed")
    oi = nd(t, "ShaderNodeObjectInfo")
    mix = nd(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(oi.outputs["Random"], mix.inputs["Factor"])
    mix.inputs["A"].default_value, mix.inputs["B"].default_value = (0.06, 0.13, 0.03, 1), (0.20, 0.15, 0.05, 1)
    t.links.new(mix.outputs["Result"], p.inputs["Base Color"])
    p.inputs["Roughness"].default_value = 0.5
    p.inputs["Transmission Weight"].default_value = 0.0
    p.inputs["Subsurface Weight"].default_value = 0.2
    tufts = []
    for k in range(6):
        v, f = [], []
        for _ in range(46):
            a, h = rnd.uniform(0, 6.28), rnd.uniform(0.18, 0.55)
            r0, lean, wd = rnd.random() ** 0.5 * 0.13, rnd.uniform(0.05, 0.5), rnd.uniform(0.004, 0.009)
            cur = 0.35
            b = Vector((r0 * math.cos(a), r0 * math.sin(a), -0.02))
            sd = Vector((-math.sin(a * 3), math.cos(a * 3), 0)) * wd
            j0 = len(v)
            for i in range(8):
                q = i / 7
                c = b + Vector((lean * h * q * q * math.cos(a), lean * h * q * q * math.sin(a) + cur * h * q * q, h * q * (1 - 0.25 * q)))
                w = sd * (1 - q ** 3)
                v += [c - w, c + w]
            for i in range(7):
                f.append((j0 + 2 * i, j0 + 2 * i + 1, j0 + 2 * i + 3, j0 + 2 * i + 2))
        tufts.append(mesh(f"Tuft {k}", v, f, [m]))
    n = 0
    while n < 620:
        x, y = rnd.uniform(-16, 16), rnd.uniform(-9.5, 26)
        if (y > -0.4 and abs(x) < 5.6) or noise.noise(Vector((x * 0.33, y * 0.33, 7))) < 0.02:
            continue
        ob = link(bpy.data.objects.new("Weed", rnd.choice(tufts)))
        ob.location = (x, y, ground(x, y))
        ob.rotation_euler = (0, 0, rnd.uniform(-0.6, 0.6))
        s = rnd.uniform(0.6, 1.5)
        ob.scale = (s, s, s)
        n += 1


def plume():
    """Mud thrown up along the ground rope."""
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 9.0, 1.6))
    ob = bpy.context.object
    ob.name = "Mud plume"
    ob.scale = (15, 17.5, 4.4)
    m = bpy.data.materials.new("Mud plume")
    m.use_nodes = True
    t = m.node_tree
    t.nodes.clear()
    out = nd(t, "ShaderNodeOutputMaterial")
    vol = nd(t, "ShaderNodeVolumePrincipled")
    vol.inputs["Color"].default_value = (0.74, 0.58, 0.36, 1)
    vol.inputs["Anisotropy"].default_value = 0.2
    geo = nd(t, "ShaderNodeNewGeometry")
    sep = nd(t, "ShaderNodeSeparateXYZ")
    t.links.new(geo.outputs["Position"], sep.inputs[0])
    n = nd(t, "ShaderNodeTexNoise")
    n.inputs["Scale"].default_value, n.inputs["Detail"].default_value, n.inputs["Roughness"].default_value = 0.62, 7, 0.62
    n.inputs["Distortion"].default_value = 0.6
    t.links.new(geo.outputs["Position"], n.inputs["Vector"])

    def m2(op, a, b, clamp=False):
        q = nd(t, "ShaderNodeMath", operation=op, use_clamp=clamp)
        for i, x in enumerate((a, b)):
            if hasattr(x, "links"):
                t.links.new(x, q.inputs[i])
            else:
                q.inputs[i].default_value = x
        return q.outputs[0]
    ax = m2("ABSOLUTE", sep.outputs["X"], 0)
    edge = m2("SUBTRACT", 1, m2("MULTIPLY", m2("ABSOLUTE", m2("SUBTRACT", ax, 4.6), 0), 0.34), True)      # two rolling banks beside the net
    low = m2("SUBTRACT", 1, m2("DIVIDE", sep.outputs["Z"], m2("ADD", 0.55, m2("MULTIPLY", sep.outputs["Y"], 0.36))), True)
    start = m2("MULTIPLY", m2("SUBTRACT", sep.outputs["Y"], -0.15), 0.8, True)
    puff = m2("MULTIPLY", m2("SUBTRACT", n.outputs["Fac"], 0.42), 4.5, True)
    dens = m2("MULTIPLY", m2("MULTIPLY", m2("MULTIPLY", edge, low), start), puff)
    t.links.new(m2("MULTIPLY", dens, 15.0), vol.inputs["Density"])
    t.links.new(vol.outputs[0], out.inputs["Volume"])
    ob.data.materials.append(m)


def water_and_light(scene):
    w = bpy.data.worlds.new("Deep")
    scene.world = w
    w.use_nodes = True
    t = w.node_tree
    bg = t.nodes["Background"]
    tc, sep, r = nd(t, "ShaderNodeTexCoord"), nd(t, "ShaderNodeSeparateXYZ"), nd(t, "ShaderNodeValToRGB")
    t.links.new(tc.outputs["Generated"], sep.inputs[0])
    t.links.new(sep.outputs["Z"], r.inputs[0])
    e = r.color_ramp.elements
    e[0].position, e[0].color = 0.0, (0.012, 0.060, 0.070, 1)
    e[1].position, e[1].color = 1.0, (0.26, 0.66, 0.74, 1)
    x = e.new(0.35)
    x.color = (0.035, 0.17, 0.23, 1)
    t.links.new(r.outputs[0], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.75
    sd = bpy.data.lights.new("Sun", "SUN")
    sd.energy, sd.angle, sd.color = 9.0, math.radians(0.6), (0.72, 1.0, 0.92)
    so = link(bpy.data.objects.new("Sun", sd))
    so.rotation_mode = "QUATERNION"
    so.rotation_quaternion = Vector((-0.28, -0.42, -1.0)).to_track_quat("-Z", "Y")
    # rippled surface as a light cookie: bright caustic veins and shafts
    bpy.ops.mesh.primitive_plane_add(size=160, location=(0, 10, 15))
    pl = bpy.context.object
    pl.name = "Surface cookie"
    pl.visible_camera = pl.visible_diffuse = pl.visible_glossy = pl.visible_volume_scatter = False
    m = bpy.data.materials.new("Surface cookie")
    m.use_nodes = True
    t = m.node_tree
    t.nodes.clear()
    geo = nd(t, "ShaderNodeNewGeometry")
    wob = nd(t, "ShaderNodeTexNoise")
    wob.inputs["Scale"].default_value = 0.5
    t.links.new(geo.outputs["Position"], wob.inputs["Vector"])
    add = nd(t, "ShaderNodeVectorMath", operation="ADD")
    t.links.new(geo.outputs["Position"], add.inputs[0])
    sc = nd(t, "ShaderNodeVectorMath", operation="SCALE")
    t.links.new(wob.outputs["Color"], sc.inputs[0])
    sc.inputs["Scale"].default_value = 1.6
    t.links.new(sc.outputs[0], add.inputs[1])
    vo = nd(t, "ShaderNodeTexVoronoi", feature="DISTANCE_TO_EDGE")
    vo.inputs["Scale"].default_value = 0.85
    t.links.new(add.outputs[0], vo.inputs["Vector"])
    r = nd(t, "ShaderNodeValToRGB")
    e = r.color_ramp.elements
    e[0].position, e[0].color = 0.0, (1, 1, 1, 1)
    e[1].position, e[1].color = 0.22, (0.20, 0.20, 0.20, 1)
    t.links.new(vo.outputs["Distance"], r.inputs[0])
    tr = nd(t, "ShaderNodeBsdfTransparent")
    t.links.new(r.outputs[0], tr.inputs["Color"])
    t.links.new(tr.outputs[0], nd(t, "ShaderNodeOutputMaterial").inputs["Surface"])
    pl.data.materials.append(m)
    # the water itself
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 25, 4))
    b = bpy.context.object
    b.name = "Water"
    b.scale = (150, 100, 21.5)
    m = bpy.data.materials.new("Water")
    m.use_nodes = True
    t = m.node_tree
    t.nodes.clear()
    ab, sca, ad = nd(t, "ShaderNodeVolumeAbsorption"), nd(t, "ShaderNodeVolumeScatter"), nd(t, "ShaderNodeAddShader")
    ab.inputs["Color"].default_value, ab.inputs["Density"].default_value = (0.22, 0.70, 0.84, 1), 0.060
    sca.inputs["Color"].default_value, sca.inputs["Density"].default_value = (0.40, 0.78, 0.90, 1), 0.024
    sca.inputs["Anisotropy"].default_value = 0.55
    t.links.new(ab.outputs[0], ad.inputs[0])
    t.links.new(sca.outputs[0], ad.inputs[1])
    t.links.new(ad.outputs[0], nd(t, "ShaderNodeOutputMaterial").inputs["Volume"])
    b.data.materials.append(m)


def snow():
    m = plain("Marine snow", (0.7, 0.72, 0.62), 0.9)
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=1)
    src = bpy.context.object
    me = src.data
    me.materials.append(m)
    bpy.data.objects.remove(src)
    for _ in range(900):
        ob = link(bpy.data.objects.new("Speck", me))
        ob.location = (rnd.uniform(-3, 6), rnd.uniform(-8.5, 3), rnd.uniform(0.1, 6))
        s = rnd.uniform(0.0012, 0.0042)
        ob.scale = (s, s * 0.7, s)


CAM, AIM, LENS = Vector((3.3, -7.4, 1.0)), Vector((-0.25, 1.0, 2.35)), 25


def build(assets):
    scene = bpy.context.scene
    for ob in list(scene.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    rep = {}
    p = Path(assets) / "report.json"
    if p.exists():
        rep = json.loads(p.read_text())
    sea_bed(rep.get("sand", {}))
    fs = fish_set()
    global GROUP
    trawl(fs)
    GROUP = 3
    rocks(rep)
    weeds()
    plume()
    snow()
    # young fish bolting ahead of the net, toward and past the camera
    fwd = (AIM - CAM).normalized()
    right = fwd.cross(Vector((0, 0, 1))).normalized()
    upv = right.cross(fwd)
    for d, x, z, s, k in ((1.5, -0.27, -0.30, 0.27, 0), (1.9, 0.33, -0.05, 0.30, 1), (2.3, -0.42, 0.16, 0.29, 0), (2.0, 0.10, -0.52, 0.24, 2),
                          (2.8, 0.40, 0.42, 0.30, 0), (3.0, -0.20, 0.62, 0.30, 0), (3.2, 0.05, 0.02, 0.17, 1)):
        put_fish(fs, CAM + fwd * d + right * x * d * 0.95 + upv * z * d * 0.95, s, -math.pi / 2 + rnd.uniform(-0.9, 0.9), rnd.uniform(-0.25, 0.25), rnd.uniform(-0.2, 0.2), k)
    GROUP = 4
    for _ in range(330):
        x, y = rnd.gauss(-0.6, 2.3), rnd.uniform(-5.6, 0.2)
        z = ground(x, y) + 0.15 + abs(rnd.gauss(0, 1.35))
        if (Vector((x, y, z)) - CAM).length < 2.2:
            continue
        put_fish(fs, (x, y, z), rnd.choice((0.11, 0.13, 0.15, 0.18, 0.22)), -math.pi / 2 + rnd.gauss(0, 0.55), rnd.gauss(0, 0.2), rnd.gauss(0, 0.15), rnd.choice((0, 0, 0, 1, 2)))
    water_and_light(scene)
    for sx in (-1, 1):
        ld = bpy.data.lights.new("Diver lamp", "SPOT")
        ld.energy, ld.color, ld.spot_size, ld.spot_blend, ld.shadow_soft_size = 95, (1.0, 0.84, 0.66), math.radians(95), 1.0, 0.12
        lo = link(bpy.data.objects.new("Diver lamp", ld))
        lo.location = CAM + right * sx * 0.9 + upv * 0.5 - fwd * 0.3
        lo.rotation_mode = "QUATERNION"
        lo.rotation_quaternion = (fwd - right * sx * 0.12 - upv * 0.1).to_track_quat("-Z", "Y")
    cd = bpy.data.cameras.new("Cam")
    cd.lens, cd.sensor_fit, cd.sensor_height, cd.clip_end = LENS, "VERTICAL", 36, 400
    cd.dof.use_dof, cd.dof.focus_distance, cd.dof.aperture_fstop = True, 6.5, 2.8
    co = link(bpy.data.objects.new("Cam", cd))
    co.location = CAM
    co.rotation_mode = "QUATERNION"
    co.rotation_quaternion = fwd.to_track_quat("-Z", "Y")
    scene.camera = co
    return scene


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--assets", default="one_sea_assets")
    ap.add_argument("--out", default="out")
    ap.add_argument("--samples", type=int, default=256)
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    t0 = time.time()
    scene = build(a.assets)
    print(f"built in {time.time() - t0:.0f}s, {len(scene.objects)} objects", flush=True)
    r, c = scene.render, scene.cycles
    r.engine, c.device = "CYCLES", "CPU"
    r.resolution_x, r.resolution_y, r.resolution_percentage = W, H, 100
    c.samples, c.use_adaptive_sampling, c.adaptive_threshold = a.samples, True, 0.02
    c.use_denoising, c.denoiser = True, "OPENIMAGEDENOISE"
    c.max_bounces, c.volume_bounces, c.transparent_max_bounces = 6, 1, 24
    c.volume_step_rate, c.volume_max_steps = 1.5, 256
    c.sample_clamp_indirect = 4
    c.caustics_reflective = c.caustics_refractive = False
    scene.view_settings.view_transform, scene.view_settings.look = "AgX", "AgX - Medium High Contrast"
    scene.view_settings.exposure = 0.7
    Path(a.out).mkdir(parents=True, exist_ok=True)
    r.image_settings.file_format = "PNG"
    r.filepath = str((Path(a.out) / "test_underwater.png").resolve())
    t1 = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"rendered in {time.time() - t1:.0f}s", flush=True)


if __name__ == "__main__":
    main()
