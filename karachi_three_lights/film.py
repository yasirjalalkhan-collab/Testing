"""Three Lights (تین روشنیاں): 60 s, 12 shots of 5 s, 1280x720 @ 24 fps, Blender Cycles.
Run: blender -b -P film.py -- --mode design|preview|full|path --out out [--frames a b] [--only 1,5]"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import *  # noqa: E402,F401,F403
import props as P  # noqa: E402
import people as PE  # noqa: E402

FPS, W, H = 24, 1280, 720
SHOT_S, N_SHOTS = 5.0, 12
TOTAL = int(SHOT_S * N_SHOTS * FPS)                    # 1440
LH = Vector((8.0, 100.0, 0.0))                          # lighthouse on the rock point
STRIKE = 16.6                                           # lightning strike (s)
RED = (20.6, 21.7, 22.8)                                # boat's three red flashes
HAND_LIGHT = (26.0, 28.5)                               # hand lantern ignition
LANTERN_T = dict(zip(P.LANTERN_X[::-1], (30.9, 32.5, 34.1)))   # nearest post first
BOAT_KEYS = [(0, (310, 240)), (10, (250, 190)), (15, (228, 172)), (20, (204, 152)), (25, (180, 132)), (30, (156, 114)),
             (35, (132, 96)), (40, (106, 77)), (45, (80, 58)), (50, (60, 17)), (52.5, (52.5, 7.6)), (55, (44.1, 3.55)), (60, (44.1, 3.55))]
SONG = "Three Lights"


# ---------------------------------------------------------------- small helpers
def sm(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def ramp(t, keys):
    """Smooth piecewise interpolation of (time, value) keys; value may be a float or tuple."""
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if t <= t1:
            u = sm((t - t0) / (t1 - t0))
            if isinstance(v0, (tuple, list)):
                return tuple(a + (b - a) * u for a, b in zip(v0, v1))
            return v0 + (v1 - v0) * u
    return keys[-1][1]


def pulse(t, t0, w=0.35, soft=0.06):
    return sm((t - t0) / soft) * (1 - sm((t - t0 - w) / soft))


def boat_xy(t):
    """Hermite curve through BOAT_KEYS so the boat never pauses at a key."""
    K = BOAT_KEYS
    t = max(K[0][0], min(K[-1][0], t))
    i = max(j for j in range(len(K) - 1) if K[j][0] <= t)
    slope = lambda a, b: tuple((K[b][1][c] - K[a][1][c]) / (K[b][0] - K[a][0]) for c in (0, 1))

    def tan(j):
        if j == 0:
            return slope(0, 1)
        if j >= len(K) - 2:
            return (0.0, 0.0)
        return slope(j - 1, j + 1)
    (t0, p0), (t1, p1) = K[i], K[i + 1]
    h, u = t1 - t0, (t - t0) / (t1 - t0)
    m0, m1 = tan(i), tan(i + 1)
    a, b, c, d = 2 * u ** 3 - 3 * u * u + 1, u ** 3 - 2 * u * u + u, -2 * u ** 3 + 3 * u * u, u ** 3 - u * u
    return Vector((*(a * p0[k] + b * h * m0[k] + c * p1[k] + d * h * m1[k] for k in (0, 1)), 0.0))


def boat_yaw(t):
    a, b = boat_xy(t - 0.15), boat_xy(t + 0.15)
    d = b - a
    yaw = math.atan2(d.y, d.x) if d.length > 1e-4 else -math.pi
    k = sm((t - 52.5) / 2.5)                              # swing alongside the stage, bow toward the shore
    target = -math.pi
    if yaw > 0:
        yaw -= 2 * math.pi
    return yaw + (target - yaw) * k


# ---------------------------------------------------------------- scene state over time
def world_state(t):
    storm = ramp(t, [(0, 0.0), (5, 0.0), (9.95, 0.08), (10.0, 0.72), (15, 0.82), (17, 0.85), (42, 0.82), (45, 0.55), (50, 0.4),
                     (54, 0.25), (58, 0.08), (60, 0.05)])
    return dict(
        storm=storm,
        rain=ramp(t, [(0, 0), (9.95, 0), (10.0, 0.75), (15, 1), (45, 1), (50, 0.6), (54, 0.15), (57, 0)]),
        night=ramp(t, [(0, 0), (9.95, 0), (10.0, 0.45), (13, 0.62), (15, 0.95), (44, 0.95), (47, 0.7), (50, 0.35), (53, 0.05), (55, 0)]),
        sun_el=ramp(t, [(0, 3.0), (5, 1.0), (9.95, 0.3), (10.0, -3), (12, -4), (15, -10), (44, -14), (48, -9), (52, -4), (55, -1), (57, 1.1), (60, 2.8)]),
        exposure=ramp(t, [(0, 0.35), (5, 0.55), (9.95, 0.9), (10.0, 1.7), (14.9, 1.9), (15, 1.0), (19.9, 1.2), (20, 1.5), (25, 1.35), (30, 1.4),
                          (40, 1.6), (45, 1.6), (50, 1.5), (54.9, 1.1), (55, 0.5), (60, 0.25)]),
        haze=ramp(t, [(0, 0.22), (10, 0.3), (12, 0.6), (45, 0.5), (55, 0.25), (60, 0.2)]),
    )


def beam_level(t):
    if t < STRIKE + 0.28:
        return 1.0
    flick = 0.5 + 0.5 * math.sin(t * 40)
    if t < STRIKE + 0.7:
        return 0.3 * flick
    if t < 45.5:
        return 0.0
    return sm((t - 45.5) / 1.2) * (0.85 + 0.15 * math.sin(t * 9))


def flash_level(t):
    f = 0.0
    for t0, k in ((STRIKE, 1.0), (22.2, 0.35), (38.0, 0.4), (41.7, 0.3)):
        f += k * (max(0.0, 1 - abs(t - t0) * 9) + 0.5 * max(0.0, 1 - abs(t - t0 - 0.18) * 12))
    return min(f, 1.2)


def haze_colour(t, night, storm):
    warm = ramp(t, [(0, (0.95, 0.46, 0.24)), (9.95, (0.70, 0.36, 0.30)), (10.0, (0.15, 0.18, 0.23)), (50, (0.20, 0.24, 0.32)),
                    (54, (0.62, 0.42, 0.38)), (57, (0.98, 0.58, 0.34)), (60, (1.0, 0.68, 0.44))])
    nite = (0.035, 0.050, 0.075)
    return tuple(a + (b - a) * night for a, b in zip(warm, nite))


def sun_dir(t):
    return (0.12, 1.0) if t < 10 else (1.0, 0.35)          # sunset behind the lighthouse, sunrise over the open sea


def sea_state(sh, t, storm):
    """Swell height factor: the bay by the jetty is sheltered, the open water is not."""
    if sh in (5, 6, 9, 10):
        return storm * 0.12
    if sh == 3:
        return storm * 0.35
    if sh == 7:
        return storm * 0.5
    if sh == 8:
        return storm * 0.55
    return storm


# ---------------------------------------------------------------- cameras per shot
def camera(sh, t):
    """Camera position, target and focal length for shot index sh (0..11) at time t."""
    u = (t - sh * SHOT_S) / SHOT_S
    B = boat_xy(t)
    fwd = boat_xy(t + 0.3) - boat_xy(t - 0.3)
    fwd = fwd.normalized() if fwd.length > 1e-3 else Vector((-1, 0, 0))
    side = Vector((-fwd.y, fwd.x, 0))
    up = lambda z: Vector((0, 0, z))
    if sh == 0:
        return Vector((44 - 8 * u, 26 + 4 * u, 2.4 + 0.6 * u)), Vector((14, 98, 19)), 32
    if sh == 1:
        c = Vector((35.0 - 0.8 * u, -9.0, 3.5))
        return c, c + Vector((-0.30, 1.0, 0.115)) * 10, 33
    if sh == 2:
        return B + fwd * (19 - 3 * u) - side * 11 + up(3.0), B + fwd * 1.5 + up(1.9), 34
    if sh == 3:
        return Vector((30, 36 + 2 * u, 3.2)), Vector((9, 98, 24 + 4 * u)), 30
    if sh == 4:
        return B + fwd * (24 - 3 * u) + side * 17 + up(2.8), B + up(3.0), 38
    if sh == 5:
        L = STATE.get("hand_at", Vector((18.54, 0.66, 3.50)))
        return Vector((17.30 - 0.10 * u, 0.16, 3.62 + 0.03 * u)), L + Vector((0.0, -0.07, -0.02)), 60
    if sh == 6:
        x = ramp(t, [(30, 17.3), (31, 16.6), (32.6, 12.9), (34.3, 10.2), (35, 9.9)])
        return Vector((x + 5.2, -2.7, 3.6)), Vector((x - 3.0, 0.9, 3.65)), 32
    if sh == 7:
        J = Vector((12.8, 1.05, 3.8))
        d = (B - J)
        d.z = 0
        d.normalize()
        perp = Vector((-d.y, d.x, 0))
        return B + d * (40 - 4 * u) - perp * 7 + up(2.6), B.lerp(J, 0.35) + up(2.2), 72
    if sh == 8:
        return B - fwd * (19 - 3 * u) + side * 3.0 + up(6.8), B + fwd * 9 + up(0.6), 28
    if sh == 9:
        return Vector((26, 22, 2.4)), Vector((8, 98, 19)), 26
    if sh == 10:
        c = Vector((34.6 + 0.4 * u, 2.5, 3.0))
        return c, c + Vector((1.0, 0.13, -0.06)) * 8, 28
    c = Vector((37.45 - 0.25 * u, -0.95, 2.72 + 0.06 * u))
    return c, Vector((41.9, 0.55, 2.42)), 40


# ---------------------------------------------------------------- building the world
def orange_paint():
    mat = boat.paint_material()
    mat.name = "Orange hull paint"
    ramp_node = next(n for n in mat.node_tree.nodes if n.bl_idname == "ShaderNodeValToRGB")
    cols = [(0.10, 0.04, 0.03), (0.95, 0.36, 0.04), (0.03, 0.17, 0.45), (0.95, 0.36, 0.04), (0.80, 0.80, 0.76),
            (0.95, 0.36, 0.04), (0.78, 0.28, 0.04)]
    for el, c in zip(ramp_node.color_ramp.elements, cols):
        el.color = (*c, 1)
    return mat


def banded_lighthouse():
    ob = bpy.data.objects["Lighthouse tower"]
    mat = material("Striped lighthouse", (0.85, 0.82, 0.75), roughness=0.55)
    t = mat.node_tree
    tc = nd(t, "ShaderNodeTexCoord")
    sep = nd(t, "ShaderNodeSeparateXYZ")
    t.links.new(tc.outputs["Object"], sep.inputs[0])
    band = mth(t, "MODULO", mth(t, "FLOOR", mth(t, "DIVIDE", sep.outputs["Z"], 5.2)), 2.0)
    mix = nd(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(band, mix.inputs["Factor"])
    mix.inputs["A"].default_value = (0.86, 0.83, 0.76, 1)
    mix.inputs["B"].default_value = (0.62, 0.07, 0.05, 1)
    stain = fbm(t, tc.outputs["Object"], 0.3, 8)
    dirt = nd(t, "ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
    t.links.new(mth(t, "MULTIPLY", stain, 0.4), dirt.inputs["Factor"])
    t.links.new(mix.outputs["Result"], dirt.inputs["A"])
    dirt.inputs["B"].default_value = (0.5, 0.45, 0.38, 1)
    t.links.new(dirt.outputs["Result"], principled(mat).inputs["Base Color"])
    ob.data.materials.clear()
    ob.data.materials.append(mat)


def bolt(target, top_h=440.0, seed=3):
    """Midpoint-displaced channel with a few thin branches."""
    rnd = random.Random(seed)

    def jag(a, b, amp, depth):
        pts = [Vector(a), Vector(b)]
        for _ in range(depth):
            out_ = [pts[0]]
            for p, q in zip(pts, pts[1:]):
                m = (p + q) / 2 + Vector((rnd.uniform(-amp, amp), rnd.uniform(-amp, amp), rnd.uniform(-amp, amp) * 0.3))
                out_ += [m, q]
            pts, amp = out_, amp * 0.55
        return pts
    main_ = jag((target.x + 40, target.y + 60, top_h), target, 26, 7)
    twigs = []
    for i in (38, 58, 74, 90, 104):
        p = main_[i]
        ln = p.z * 0.45
        twigs.append(jag(p, p + Vector((rnd.choice((-1, 1)) * ln * 0.7, rnd.uniform(-0.3, 0.3) * ln, -ln * 0.7)), ln * 0.14, 5))
    mat = bpy.data.materials.new("Bolt")
    mat.use_nodes = True
    t = mat.node_tree
    for n_ in list(t.nodes):
        t.nodes.remove(n_)
    out = nd(t, "ShaderNodeOutputMaterial")
    em = nd(t, "ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.75, 0.85, 1.0, 1)
    pw = value_node(t, "Bolt power", 0.0)
    t.links.new(pw.outputs[0], em.inputs["Strength"])
    tr = nd(t, "ShaderNodeBsdfTransparent")
    add = nd(t, "ShaderNodeAddShader")
    t.links.new(tr.outputs[0], add.inputs[0])
    t.links.new(em.outputs[0], add.inputs[1])
    t.links.new(add.outputs[0], out.inputs["Surface"])
    tube("Lightning bolt", main_, 0.16, mat)
    for i, tw in enumerate(twigs):
        tube(f"Lightning twig {i}", tw, 0.055, mat)
    return pw


def red_lamp(boat_root, zdeck):
    lamp = material("Red emergency lamp", (1.0, 0.04, 0.02), roughness=0.2, glow=0.0)
    ellipsoid("Red lamp", (1.4, -0.2, zdeck + 5.5), (0.17, 0.17, 0.2), lamp, boat_root, seg=20, rings=10)
    ld = bpy.data.lights.new("Red lamp light", "POINT")
    ld.energy, ld.color, ld.shadow_soft_size = 0.0, (1.0, 0.07, 0.04), 0.2
    lo = bpy.data.objects.new("Red lamp light", ld)
    bpy.context.scene.collection.objects.link(lo)
    lo.parent = boat_root
    lo.location = (1.4, -0.2, zdeck + 5.55)
    return principled(lamp).inputs["Emission Strength"], ld


def craggy(name, loc, scale, mat, seed):
    """boat.rock with a denser mesh and harder, layered faces."""
    ob = rock(name, loc, scale, mat, seed)
    big = max(scale) / 4.0
    sub = ob.modifiers.new("Dense", "SUBSURF")
    sub.subdivision_type, sub.levels, sub.render_levels = "SIMPLE", 1 if max(scale) > 10 else 2, 1 if max(scale) > 10 else 2
    ob.modifiers.move(len(ob.modifiers) - 1, 0)
    ob.modifiers["Mass"].strength = 1.7 * big
    ob.modifiers["Crags"].strength = 0.95 * big
    ob.modifiers["Crags"].texture.noise_scale = 1.25 * big
    ob.modifiers["Crags"].texture.distance_metric = "DISTANCE"
    ob.modifiers["Detail"].strength = 0.16 + 0.05 * big
    ob.modifiers["Detail"].texture.noise_scale = 0.45
    return ob


def wet_rock():
    """Layered coastal rock: strata, cracks, and a dark wet algae band near the waterline."""
    mat = rock_material()
    mat.name = "Wet reef rock"
    t = mat.node_tree
    p = principled(mat)
    base_col = p.inputs["Base Color"].links[0].from_socket
    geo = nd(t, "ShaderNodeNewGeometry")
    sep = nd(t, "ShaderNodeSeparateXYZ")
    t.links.new(geo.outputs["Position"], sep.inputs[0])
    n = fbm(t, geo.outputs["Position"], 0.7, 6, 0.6)
    mp = nd(t, "ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (0.25, 0.25, 2.2)
    mp.inputs["Rotation"].default_value = (0.25, 0.12, 0)
    t.links.new(geo.outputs["Position"], mp.inputs["Vector"])
    strata = fbm(t, mp.outputs["Vector"], 1.0, 8, 0.65)
    tone = nd(t, "ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
    tone.inputs["Factor"].default_value = 0.75
    cr = nd(t, "ShaderNodeValToRGB")
    cr.color_ramp.elements[0].position, cr.color_ramp.elements[1].position = 0.35, 0.65
    cr.color_ramp.elements[0].color, cr.color_ramp.elements[1].color = (0.35, 0.31, 0.28, 1), (1.25, 1.15, 1.0, 1)
    t.links.new(strata, cr.inputs[0])
    t.links.new(base_col, tone.inputs["A"])
    t.links.new(cr.outputs["Color"], tone.inputs["B"])
    dry = sm_node(t, mth(t, "ADD", sep.outputs["Z"], mth(t, "MULTIPLY", n, 1.6)), 1.3, 2.6)
    mix = nd(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(dry, mix.inputs["Factor"])
    mix.inputs["A"].default_value = (0.018, 0.022, 0.015, 1)
    t.links.new(tone.outputs["Result"], mix.inputs["B"])
    t.links.new(mix.outputs["Result"], p.inputs["Base Color"])
    t.links.new(mth(t, "ADD", 0.22, mth(t, "MULTIPLY", dry, 0.62)), p.inputs["Roughness"])
    b0 = p.inputs["Normal"].links[0].from_node
    b1 = nd(t, "ShaderNodeBump")
    b1.inputs["Strength"].default_value, b1.inputs["Distance"].default_value = 0.8, 0.25
    t.links.new(strata, b1.inputs["Height"])
    t.links.new(b1.outputs["Normal"], b0.inputs["Normal"])
    return mat


def rock_field(rm):
    rnd = random.Random(31)
    info = []
    for t in (40.2, 41.4, 42.6, 43.8, 45.0, 46.2, 47.4):
        a, b = boat_xy(t - 0.2), boat_xy(t + 0.2)
        fwd = (b - a).normalized()
        n = Vector((-fwd.y, fwd.x, 0))
        for side in (-1, 1):
            r = rnd.uniform(2.3, 4.2)
            p = boat_xy(t) + n * side * (rnd.uniform(5.5, 8.5) + r * 0.8)
            craggy(f"Reef rock {t:.1f} {side}", (p.x, p.y, -0.5), (r, r * 0.8, r * rnd.uniform(0.7, 1.05)), rm, int(t * 10) + side)
            info.append((p.x, p.y, r))
    for k, (x, y) in enumerate(((98, 38), (62, 84), (100, 104), (74, 28), (128, 58))):          # scattered outliers
        r = rnd.uniform(2.0, 3.6)
        craggy(f"Reef outlier {k}", (x, y, -0.6), (r, r * 0.8, r * 0.8), rm, 90 + k)
        info.append((x, y, r))
    return info


def rock_foam(sea, rocks):
    """White water around every rock, written into the sea shader so it rides on the waves."""
    t = sea.data.materials[0].node_tree
    out = t.nodes.get("Material Output")
    old = out.inputs["Surface"].links[0].from_socket
    geo = nd(t, "ShaderNodeNewGeometry")
    near = None
    for x, y, r in rocks:
        d = nd(t, "ShaderNodeVectorMath", operation="SUBTRACT")
        t.links.new(geo.outputs["Position"], d.inputs[0])
        d.inputs[1].default_value = (x, y, 0)
        flat = nd(t, "ShaderNodeVectorMath", operation="MULTIPLY")
        t.links.new(d.outputs[0], flat.inputs[0])
        flat.inputs[1].default_value = (1, 1, 0)
        ln = nd(t, "ShaderNodeVectorMath", operation="LENGTH")
        t.links.new(flat.outputs[0], ln.inputs[0])
        q = mth(t, "SUBTRACT", ln.outputs["Value"], r)
        near = q if near is None else mth(t, "MINIMUM", near, q)
    wob = fbm(t, geo.outputs["Position"], 0.45, 5, 0.6)
    band = mth(t, "SUBTRACT", 1.0, sm_node(t, mth(t, "ADD", near, mth(t, "MULTIPLY", mth(t, "SUBTRACT", wob, 0.5), 3.5)), -0.3, 2.6))
    lace = sm_node(t, fbm(t, geo.outputs["Position"], 2.4, 8, 0.7), 0.42, 0.62)
    amt = value_node(t, "Rock foam", 0.7)
    a = mth(t, "MULTIPLY", mth(t, "MULTIPLY", band, lace), amt.outputs[0])
    d = nd(t, "ShaderNodeBsdfDiffuse")
    d.inputs["Color"].default_value = (0.80, 0.85, 0.86, 1)
    mix = nd(t, "ShaderNodeMixShader")
    t.links.new(a, mix.inputs["Fac"])
    t.links.new(old, mix.inputs[1])
    t.links.new(d.outputs[0], mix.inputs[2])
    t.links.new(mix.outputs[0], out.inputs["Surface"])


def dress_boat(root, zdeck):
    """Break up the plain cabin: weathered paint, door, window frames, life ring, exhaust, crates of rope."""
    cab = bpy.data.objects["Boat cabin"]
    m = cab.data.materials[0]
    t = m.node_tree
    tc = nd(t, "ShaderNodeTexCoord")
    mp = nd(t, "ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (3.0, 3.0, 0.5)
    t.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    mix = nd(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(sm_node(t, fbm(t, mp.outputs["Vector"], 2.0, 8, 0.7), 0.48, 0.75), mix.inputs["Factor"])
    mix.inputs["A"].default_value, mix.inputs["B"].default_value = (0.56, 0.60, 0.56, 1), (0.22, 0.13, 0.07, 1)
    t.links.new(mix.outputs["Result"], principled(m).inputs["Base Color"])
    trim = material("Cabin trim", (0.03, 0.14, 0.34), roughness=0.45, coat=0.2)
    dark = material("Boat iron", (0.05, 0.05, 0.05), metallic=0.7, roughness=0.5)
    z = zdeck + 1.05
    for y in (-0.985, 0.985):
        for x in (-3.1, -2.2):
            tube(f"Win frame {x} {y}", [(x - 0.30, y, z - 0.23), (x + 0.30, y, z - 0.23), (x + 0.30, y, z + 0.23), (x - 0.30, y, z + 0.23), (x - 0.30, y, z - 0.23)], 0.024, trim, root)
    f = [(-1.51, -0.68, z - 0.19), (-1.51, 0.68, z - 0.19), (-1.51, 0.68, z + 0.30), (-1.51, -0.68, z + 0.30), (-1.51, -0.68, z - 0.19)]
    tube("Front frame", f, 0.026, trim, root)
    for y in (-0.22, 0.22):
        tube(f"Front bar {y}", [(-1.51, y, z - 0.19), (-1.51, y, z + 0.30)], 0.020, trim, root)
    ring_w, ring_o = material("Ring white", (0.8, 0.8, 0.76), roughness=0.6), material("Ring orange", (0.9, 0.22, 0.04), roughness=0.6)
    for k in range(8):
        a0 = 2 * math.pi * k / 8
        pts = [(-1.44, 0.05 + 0.25 * math.cos(a0 + i * math.pi / 32), zdeck + 0.50 + 0.25 * math.sin(a0 + i * math.pi / 32)) for i in range(9)]
        tube(f"Life ring {k}", pts, 0.055, ring_o if k % 2 else ring_w, root)
    tube("Exhaust", [(-3.3, 0.5, zdeck + 1.6), (-3.3, 0.5, zdeck + 2.55), (-3.42, 0.5, zdeck + 2.7)], 0.05, dark, root)
    rope = material("Coil rope", (0.42, 0.34, 0.22), roughness=0.95)
    for cx, cy, r in ((0.55, -0.75, 0.26), (-0.4, 0.95, 0.22)):
        pts = [(cx + (r - 0.012 * (i // 24)) * math.cos(i * math.pi / 12), cy + (r - 0.012 * (i // 24)) * math.sin(i * math.pi / 12), zdeck + 0.03 + 0.0019 * i) for i in range(120)]
        tube(f"Coil {cx}", pts, 0.022, rope, root)


def halo(lan, name):
    """Soft glow of a flame in wet air: additive, brightest toward the centre."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    t = mat.node_tree
    for n_ in list(t.nodes):
        t.nodes.remove(n_)
    out = nd(t, "ShaderNodeOutputMaterial")
    lw = nd(t, "ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.5
    core = mth(t, "POWER", mth(t, "SUBTRACT", 1.0, lw.outputs["Facing"], clamp=True), 7.0)
    pw = value_node(t, "Halo", 0.0)
    em = nd(t, "ShaderNodeEmission")
    em.inputs["Color"].default_value = (1.0, 0.56, 0.18, 1)
    t.links.new(mth(t, "MULTIPLY", core, pw.outputs[0]), em.inputs["Strength"])
    tr = nd(t, "ShaderNodeBsdfTransparent")
    add = nd(t, "ShaderNodeAddShader")
    t.links.new(tr.outputs[0], add.inputs[0])
    t.links.new(em.outputs[0], add.inputs[1])
    t.links.new(add.outputs[0], out.inputs["Surface"])
    ob = ellipsoid(name, (0, 0, 0.15), (0.5, 0.5, 0.5), mat, lan["root"], 24, 12)
    ob.visible_shadow = ob.visible_diffuse = False
    return pw.outputs[0]


def sun_ball():
    m = bpy.data.materials.new("Sun ball")
    m.use_nodes = True
    t = m.node_tree
    for n_ in list(t.nodes):
        t.nodes.remove(n_)
    em = nd(t, "ShaderNodeEmission", name="Sun glow")
    em.inputs["Color"].default_value = (1.0, 0.27, 0.04, 1)
    t.links.new(em.outputs[0], nd(t, "ShaderNodeOutputMaterial").inputs["Surface"])
    ob = ellipsoid("Sun ball", (0, 0, 0), (210, 210, 200), m, None, 48, 24)
    ob.visible_shadow = ob.visible_diffuse = False
    return ob, em.inputs["Strength"]


def sm_node(t, v, lo, hi):
    mr = nd(t, "ShaderNodeMapRange", interpolation_type="SMOOTHSTEP")
    mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = lo, hi
    t.links.new(v, mr.inputs["Value"])
    return mr.outputs["Result"]


def build(scene):
    R = {}
    R["sea"], R["ocean"], R["far"] = boat.make_sea()
    R["ocean"].repeat_x = R["ocean"].repeat_y = 11
    R["boat"], R["boat_light"], R["boat_lantern"] = boat.make_boat("Boat", lit=True)
    hull = bpy.data.objects["Boat hull"]
    hull.data.materials[0] = orange_paint()
    R["zdeck"] = boat.hull_station(0.3)[1] - 0.28
    R["wake"] = boat.make_wake(R["boat"])
    boat.LIGHTHOUSE = LH
    R["beam_pivot"], R["beam_mat"], R["glass"], R["lamp"], R["lh_top"] = boat.make_lighthouse()
    banded_lighthouse()
    rm = wet_rock()
    craggy("Lighthouse pedestal", (LH.x, LH.y, -1.6), (24, 20, 7), rm, 77)
    for ob in bpy.data.objects:
        if ob.name.startswith(("Headland", "Boulder")):
            ob.data.materials[0] = rm
    for k, (x, y, sx) in enumerate(((24, 38, 4.0), (14, 46, 3.2), (34, 52, 2.6), (3, 56, 3.4), (30, 22, 2.2))):
        craggy(f"Shore rock {k}", (x, y, -0.7), (sx, sx * 0.85, sx * 0.6), rm, 120 + k)
    R["sand"] = P.make_sand()
    P.make_scrub()
    P.make_jetty()
    R["red_es"], R["red_light"] = red_lamp(R["boat"], R["zdeck"])
    R["lanterns"] = {}
    for x in P.LANTERN_X:
        loc = P.make_lantern_post(x)
        R["lanterns"][x] = P.make_lantern(f"Lantern {x:.0f}", loc, None, True)
    for k, (x, y, h, lean) in enumerate(((-11, -9, 8.0, (1.6, 0.6)), (-20, 14, 9.0, (1.2, -0.4)), (-34, -22, 7.5, (0.8, 0.9)),
                                         (-16, 40, 8.5, (1.4, 0.2)), (-44, 34, 9.5, (0.6, -0.8)), (-14, 66, 7.0, (1.8, 0.3)),
                                         (-9, 22, 6.0, (1.0, 0.5)), (-28, 8, 8.0, (1.1, 0.2)))):
        gz = 0.35 + max(0.0, -(x + 6)) * 0.02 - 0.6
        P.make_palm(f"Palm {k}", (x, y, gz), h, lean, 40 + k)
    P.make_flag("Jetty flag", (45.8, -1.3, P.LAND_Z), 4.2, (0.70, 0.10, 0.08), size=(1.3, 0.75))
    fl = P.make_flag("Boat pennant", (0, 0, 0), 0.5, (0.9, 0.8, 0.2), size=(0.9, 0.5), pole=False, speed=2.2)
    fl.rotation_euler = (0, 0, math.pi / 2)
    fl.location = (1.4, 0.0, R["zdeck"] + 5.2)
    fl.parent = R["boat"]
    R["bolt"] = bolt(Vector((LH.x + 6, LH.y + 4, 8.0)))
    R["reef"] = rock_field(rm)
    rock_foam(R["sea"], R["reef"] + [(24, 38, 3.4), (14, 46, 2.7), (34, 52, 2.2), (30, 22, 1.8)])
    dress_boat(R["boat"], R["zdeck"])
    bpy.data.objects["Beam cone"].visible_glossy = False
    bpy.data.objects["Beam cone"].visible_diffuse = False
    R["halo"] = {x: halo(l, f"Halo {x:.0f}") for x, l in R["lanterns"].items()}
    R["sky"], R["sun"], R["flash"] = boat.make_sky(scene)
    R["sky"].sun_disc = False
    R["sun"].visible_glossy = False
    R["ball"], R["ball_es"] = sun_ball()
    mo = bpy.data.lights.new("Moon", "SUN")
    mo.angle, mo.color, mo.energy = math.radians(3), (0.55, 0.66, 1.0), 0.0
    R["moon"] = bpy.data.objects.new("Moon", mo)
    scene.collection.objects.link(R["moon"])
    R["moon"].rotation_euler = (math.radians(48), math.radians(12), math.radians(150))
    R["haze_amt"], R["haze_col"] = boat.finish(scene)
    for n_ in scene.node_tree.nodes:
        if n_.bl_idname == "CompositorNodeLensdist":
            n_.inputs["Dispersion"].default_value = 0.002
    R["high"], R["low"] = boat.make_clouds()
    for n_ in R["high"].node_tree.nodes:
        if n_.bl_idname == "ShaderNodeTexNoise":
            n_.inputs["Scale"].default_value, n_.inputs["Detail"].default_value = 0.0011, 9.0
        if n_.bl_idname == "ShaderNodeVectorMath":
            n_.inputs[1].default_value = (120.0, 0.0, 0.0)
    comp = scene.node_tree.nodes.get("Composite")
    if comp:
        hs = scene.node_tree.nodes.new("CompositorNodeHueSat")
        hs.inputs["Saturation"].default_value = 1.18
        src = comp.inputs["Image"].links[0].from_socket
        scene.node_tree.links.new(src, hs.inputs["Image"])
        scene.node_tree.links.new(hs.outputs["Image"], comp.inputs["Image"])
    R["rig"] = bpy.data.objects.new("Rain rig", None)
    scene.collection.objects.link(R["rig"])
    R["rain"] = boat.make_rain(R["rig"])
    # people
    R["son"] = PE.make_person("Son", 1.68, (0.86, 0.52, 0.03), (0.035, 0.05, 0.085), (0.42, 0.25, 0.155), (0.07, 0.07, 0.09), hood=True)
    R["dad"] = PE.make_person("Father", 1.74, (0.045, 0.075, 0.12), (0.16, 0.13, 0.09), (0.38, 0.22, 0.135), (0.30, 0.09, 0.06),
                              beard=True, hair=(0.42, 0.40, 0.38), scarf=(0.45, 0.08, 0.05))
    # the father rides on an anchor fixed to the boat until he has stepped ashore
    R["deck_anchor"] = empty("Deck anchor", (0, 0, 0), R["boat"])
    con = R["dad"]["root"].constraints.new("COPY_TRANSFORMS")
    con.target = R["deck_anchor"]
    # hand lantern follows the son's right hand but stays upright
    grip = empty("Grip", (0, 0, -0.095), R["son"]["wrR"])
    anchor = empty("Hand anchor")
    cl = anchor.constraints.new("COPY_LOCATION")
    cl.target = grip
    R["hand"] = P.make_lantern("Hand lantern", (0, 0, -0.36), anchor, False)
    R["halo"]["hand"] = halo(R["hand"], "Halo hand")
    # birds
    R["birds"] = []
    rnd = random.Random(8)
    for grp, (cx, cy, cz, rad, t0, t1) in enumerate(((16, 70, 16, 28, 0, 10), (78, -4, 12, 20, 54, 60))):
        for i in range(4):
            root, wings = P.make_bird(f"Gull {grp}.{i}", (0.93, 0.93, 0.90))
            root.scale = (1.7, 1.7, 1.7)
            R["birds"].append(dict(root=root, wings=wings, c=(cx + rnd.uniform(-6, 6), cy + rnd.uniform(-6, 6), cz + rnd.uniform(-3, 5)),
                                   r=rad * rnd.uniform(0.6, 1.1), ph=rnd.uniform(0, 6.28), w=rnd.uniform(0.16, 0.26) * rnd.choice((1, -1)),
                                   t0=t0, t1=t1, fr=rnd.uniform(1.6, 2.4)))
    return R


def make_steps():
    wood = P.plank_material()
    for i in range(5):
        x0 = P.LAND_X0 + 0.25 * i
        top = P.DECK_Z - 0.25 * (i + 1)
        v = [(x0, -0.8, P.LAND_Z), (x0 + 0.25, -0.8, P.LAND_Z), (x0 + 0.25, 0.8, P.LAND_Z), (x0, 0.8, P.LAND_Z),
             (x0, -0.8, top), (x0 + 0.25, -0.8, top), (x0 + 0.25, 0.8, top), (x0, 0.8, top)]
        mesh_object(f"Step {i}", v, [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)], [wood])


# ---------------------------------------------------------------- people choreography
def son_xy(t):
    x = ramp(t, [(0, 30.0), (16.6, 30.0), (25, 19.0), (28.7, 19.0), (30.4, 17.4), (30.9, 16.9), (32.5, 13.1), (34.1, 9.3), (45, 9.3),
                 (49.5, 39.0), (52.5, 39.4), (55, 39.9), (55.01, 41.0), (57.0, 41.93), (60, 41.93)])
    lift = sum(pulse(t, tl - 0.55, 1.1, 0.25) for tl in LANTERN_T.values())
    y = ramp(t, [(0, 0.2), (25, 0.5), (45, 0.5), (50, 0.5), (55, 0.7), (55.01, -0.95), (57.0, -0.08), (60, -0.08)]) + 0.3 * lift
    return x, y, lift


def son_yaw(t):
    base = ramp(t, [(0, 0.5), (15, 0.5), (17.5, math.pi), (34.8, math.pi), (36.5, 0.35), (55, 0.35), (55.01, 1.1), (57, 1.745), (60, 1.745)])
    return base - 0.8 * sum(pulse(t, tl - 0.55, 1.1, 0.25) for tl in LANTERN_T.values())


def son_z(x):
    return P.DECK_Z - (P.DECK_Z - P.LAND_Z) * max(0.0, min(1.0, (x - P.LAND_X0) / 1.25))


def dad_local(t):
    """On deck, in boat coordinates."""
    x = ramp(t, [(47.5, 0.2), (51.5, 0.55), (55, 0.55)])
    y = ramp(t, [(47.5, 0.0), (52, 0.35), (55, 0.55)])
    return x, y, ramp(t, [(47.5, 0.0), (52, 0.35), (55, 0.5)])


def dad_ashore(t):
    x = ramp(t, [(55, 42.7), (57.0, 41.87), (60, 41.87)])
    y = ramp(t, [(55, 1.25), (57.0, 0.25), (60, 0.25)])
    return x, y, ramp(t, [(55, -2.35), (57, 1.745 - math.pi), (60, 1.745 - math.pi)])


def mixt(a, b, w):
    return tuple(x + (y - x) * w for x, y in zip(a, b))


Z3 = (0.0, 0.0, 0.0)


def figure(rig, t, v, phase, arms, lean=0.0, side=0.0):
    k = rig["k"]
    sn, cs = math.sin(phase), math.cos(phase)
    go = sm((v - 0.10) / 0.5)
    A = min(0.60, 0.16 + 0.22 * v) * go
    P_ = {key: Z3 for key in ("hips", "spine", "neck", "head", "wrR", "wrL", "anR", "anL")}
    breath = 0.012 * math.sin(t * 1.7 + (0 if k < 0.98 else 1.3))
    sway = 0.025 * math.sin(t * 0.9 + k * 9)
    P_["hips"] = (0.02 * sn * go, 0.0, 0.07 * sn * go)
    P_["spine"] = (side + sway * 0.5, 0.03 + breath + 0.05 * min(1.0, v / 3.0) + lean, -0.10 * sn * go)
    P_["head"] = (-side * 0.5, 0.02 - 0.4 * lean, 0.08 * math.sin(t * 0.37 + k))
    for t_, m in (("R", -1), ("L", 1)):                      # m: which leg leads
        P_["hp" + t_] = (m * 0.05, -A * m * sn - 0.03, m * 0.06)
        P_["kn" + t_] = (0.0, 0.06 + 1.5 * A * max(0.0, m * cs), 0.0)
        P_["an" + t_] = (-m * 0.05, -0.03 + 0.5 * A * m * sn, 0.0)
        P_["sh" + t_] = (m * 0.16, 0.05 + 0.7 * A * m * sn, 0.0)
        P_["el" + t_] = (0.0, -0.28 - 0.5 * A, 0.0)
    P_["loc:hips"] = (0.0, 0.0, 0.93 * k - 0.82 * k * (1 - math.cos(A * sn)) * 0.9)
    for key, (w, val) in arms.items():
        if w > 0.001:
            P_[key] = mixt(P_[key], val, min(1.0, w))
    return P_


def pose_son(rig, t, v, phase):
    shade = sm((t - 6.2) / 0.9) * (1 - sm((t - 9.4) / 0.5))
    hold = sm((t - 24.2) / 0.8) if t < 45 else 0.0
    lift = son_xy(t)[2]
    hug = sm((t - 56.3) / 1.0)
    wave = sm((t - 52.8) / 0.5) if t < 55 else 0.0
    arms = {
        "shR": (max(hold, hug), mixt((-0.05, -0.55 - 0.40 * lift, 0.0), (-0.22, -1.05, 0.0), hug)),
        "elR": (max(hold, hug), mixt((0.0, -1.45 + 0.30 * lift, 0.0), (1.55, -0.10, 0.0), hug)),
        "shL": (max(shade, hug, wave), mixt(mixt((0.55, -1.55, 0.0), (0.45, -2.75, 0.0), wave), (0.22, -1.05, 0.0), hug)),
        "elL": (max(shade, hug, wave), mixt(mixt((-0.75, -1.75, 0.0), (0.30 * math.sin(t * 8), -0.35, 0.0), wave), (-1.55, -0.10, 0.0), hug)),
    }
    fig = figure(rig, t, v, phase, arms, lean=0.10 * hug, side=0.07 * hug)
    if hold > 0 and 25 <= t < 30:                            # looks down at the flame
        fig["head"] = (0.0, 0.28, -0.15)
    return fig


def pose_dad(rig, t, v, phase):
    wave = sm((t - 51.8) / 0.6) if t < 55 else 0.0
    hug = sm((t - 56.3) / 1.0)
    arms = {
        "shR": (max(wave, hug), mixt((-0.45, -2.75, 0.0), (-0.28, -1.45, 0.0), hug)),
        "elR": (max(wave, hug), mixt((0.30 * math.sin(t * 8), -0.35, 0.0), (1.55, -0.10, 0.0), hug)),
        "shL": (hug, (0.28, -1.40, 0.0)),
        "elL": (hug, (-1.55, -0.10, 0.0)),
    }
    return figure(rig, t, v, phase, arms, lean=0.12 * hug, side=0.07 * hug)


# ---------------------------------------------------------------- sea-synchronised boat
STATE = {}


def sync_boat(scene, depsgraph=None):
    from mathutils.bvhtree import BVHTree
    try:
        sea, bt = STATE["sea"], STATE["boat"]
        dg = bpy.context.evaluated_depsgraph_get()
        tree = BVHTree.FromObject(sea, dg)
        yaw = bt.rotation_euler.z
        c, s = math.cos(yaw), math.sin(yaw)

        def h(dx, dy):
            x, y = bt.location.x + dx * c - dy * s, bt.location.y + dx * s + dy * c
            hit = tree.ray_cast(Vector((x, y, 60.0)), Vector((0, 0, -1)), 120.0)
            return hit[0].z if hit[0] is not None else 0.0

        zc, zb, zs, zp, zq = h(0, 0), h(5.0, 0), h(-5.0, 0), h(0, 1.7), h(0, -1.7)
        pitch = max(-0.30, min(0.30, -0.85 * math.atan2(zb - zs, 10.0)))
        roll = max(-0.35, min(0.35, 0.85 * math.atan2(zp - zq, 3.4)))
        bt.location.z = 0.2 * (zc + zb + zs + zp + zq) + 0.03
        bt.rotation_euler = (roll, pitch, yaw)
        cam, sh = scene.camera, STATE.get("shot_of", lambda: 0)()
        if sh in (2, 4, 7, 8):
            base = camera(sh, (scene.frame_current - 1) / FPS)[0]
            hit = tree.ray_cast(Vector((base.x, base.y, 60.0)), Vector((0, 0, -1)), 120.0)
            zw = hit[0].z if hit[0] is not None else 0.0
            gap = base.z - (zw + 1.3)
            cam.location.z = zw + 1.3 + (gap + math.sqrt(gap * gap + 0.4)) / 2      # smooth maximum
        bpy.context.view_layer.update()
    except Exception as exc:                            # fall back to a gentle bob so a render never fails
        t = (scene.frame_current - 1) / FPS
        STATE["boat"].location.z = 0.15 * math.sin(t * 1.9)
        print("sync_boat fallback:", exc)


# ---------------------------------------------------------------- animation
def fcurves_of(block):
    """F-curves of a data-block on Blender 4.3 and on the layered actions of 5.x."""
    ad = getattr(block, "animation_data", None)
    if not ad or not ad.action:
        return []
    if hasattr(ad.action, "fcurves"):
        return list(ad.action.fcurves)
    return [fc for la in ad.action.layers for st in la.strips for bag in st.channelbags for fc in bag.fcurves]


def animate(scene, R):
    def key(owner, attr, value, frame, idx=-1):
        if idx < 0:
            setattr(owner, attr, value)
            owner.keyframe_insert(attr, frame=frame)
        else:
            cur = list(getattr(owner, attr))
            cur[idx] = value
            setattr(owner, attr, cur)
            owner.keyframe_insert(attr, frame=frame, index=idx)

    bg = scene.world.node_tree.nodes.get("Background")
    nodes = lambda mat, names: {k: mat.node_tree.nodes[k].outputs[0] for k in names}
    hi, lo = nodes(R["high"], ("Cover", "Glow", "Drift")), nodes(R["low"], ("Cover", "Glow", "Drift"))
    wake_v = R["wake"].node_tree.nodes["Wake amount"].outputs[0]
    beam_v = R["beam_mat"].node_tree.nodes["Beam power"].outputs[0]
    rain_v = R["rain"].node_tree.nodes["Rain amount"].outputs[0]
    rain_map = R["rain"].node_tree.nodes["Rain fall"].inputs["Location"]
    sea_rough = R["sea"].data.materials[0].node_tree.nodes["Sea rough"].outputs[0]
    glass_es = principled(R["glass"]).inputs["Emission Strength"]
    lan_es = principled(R["boat_lantern"]).inputs["Emission Strength"]
    bolt_v = bpy.data.materials["Bolt"].node_tree.nodes["Bolt power"].outputs[0]
    sea, ocean, boat_ob, far = R["sea"], R["ocean"], R["boat"], R["far"]
    son, dad = R["son"], R["dad"]
    # cameras and rain follow
    cams = []
    for sh in range(N_SHOTS):
        d = bpy.data.cameras.new(f"Cam {sh + 1:02d}")
        d.clip_start, d.clip_end = 0.05, 90000
        d.sensor_fit, d.sensor_width = "HORIZONTAL", 36
        co = bpy.data.objects.new(f"Cam {sh + 1:02d}", d)
        scene.collection.objects.link(co)
        co.rotation_mode = "QUATERNION"
        scene.timeline_markers.new(f"S{sh + 1:02d}", frame=1 + int(sh * SHOT_S * FPS)).camera = co
        if scene.camera is None:
            scene.camera = co
        cams.append((co, d, None))
    prevq = [None] * N_SHOTS
    phase_s = phase_d = 0.0
    son_prev = dad_prev = None
    for fr in range(1, TOTAL + 1):
        t = (fr - 1) / FPS
        sh = min(N_SHOTS - 1, int(t // SHOT_S))
        S = world_state(t)
        storm, night = S["storm"], S["night"]
        # camera
        co, d, _ = cams[sh]
        cp, tg_, lens = camera(sh, t)
        d.lens = lens
        d.keyframe_insert("lens", frame=fr)
        co.location = cp
        q = look_at(cp, tg_)
        if prevq[sh] is not None and prevq[sh].dot(q) < 0:
            q.negate()
        co.rotation_quaternion = q
        prevq[sh] = q.copy()
        co.keyframe_insert("location", frame=fr)
        co.keyframe_insert("rotation_quaternion", frame=fr)
        # boat: x, y, yaw keyed; height, pitch and roll come from the sea handler
        B = boat_xy(t)
        key(boat_ob, "location", B.x, fr, 0)
        key(boat_ob, "location", B.y, fr, 1)
        key(boat_ob, "rotation_euler", boat_yaw(t), fr, 2)
        moving = sm((t - 8.0) / 1.0) * (1 - sm((t - 53.5) / 1.5))
        key(wake_v, "default_value", 0.9 * moving * max(0.0, 1 - 2.2 * storm), fr)
        # sea
        for attr, val in (("time", t * 0.9 + 3.0), ("wave_scale", 0.25 + 2.8 * sea_state(sh, t, storm)), ("choppiness", 0.8 + 0.7 * storm),
                          ("foam_coverage", 0.22 * sea_state(sh, t, storm))):
            setattr(ocean, attr, val)
            sea.keyframe_insert(f'modifiers["Ocean"].{attr}', frame=fr)
        key(sea_rough, "default_value", 0.035 + 0.03 * storm, fr)
        far.location = (0, 0, -3.0 * sea_state(sh, t, storm))
        far.keyframe_insert("location", frame=fr)
        # sky, sun, moon, clouds
        el = math.radians(S["sun_el"])
        dx, dy = sun_dir(t)
        key(R["sky"], "sun_elevation", max(el, math.radians(-8)), fr)
        key(R["sky"], "sun_rotation", boat.sun_rot(dx, dy), fr)
        fl = flash_level(t)
        key(bg.inputs["Strength"], "default_value", 0.32 * (1 - 0.85 * night) * (1 - 0.55 * storm) + 0.6 * fl, fr)
        key(R["flash"].data, "energy", 4.0e6 * fl, fr)
        R["flash"].location = (200, 300, 900)
        sd = Vector((dx, dy, 0)).normalized()
        sv = Vector((sd.x * math.cos(el), sd.y * math.cos(el), math.sin(el)))
        R["sun"].rotation_mode = "QUATERNION"
        R["sun"].rotation_quaternion = (-sv).to_track_quat("-Z", "Y")
        R["sun"].keyframe_insert("rotation_quaternion", frame=fr)
        day = max(0.0, min(1.0, (S["sun_el"] + 2) / 8))
        R["ball"].location = sv * 20000
        R["ball"].keyframe_insert("location", frame=fr)
        key(R["ball_es"], "default_value", 2.6 * (1 - storm) if S["sun_el"] > -1 else 0.0, fr)
        key(R["sun"].data, "energy", 2.0 * day * (1 - 0.8 * storm), fr)
        e = min(1.0, max(0.0, S["sun_el"] / 15))
        R["sun"].data.color = (1.0, 0.62 + 0.3 * e, 0.40 + 0.45 * e)
        R["sun"].data.keyframe_insert("color", frame=fr)
        key(R["moon"].data, "energy", (1.5 if sh in (2, 4) else 1.0) * max(night, 0.7 if sh == 2 else 0.0) * (1 - 0.4 * storm), fr)
        f_ = tg_ - cp
        az = math.atan2(f_.y, f_.x) + math.radians(-55 if sh in (2, 6, 7) else 55)
        if fr == 1 + int(sh * SHOT_S * FPS):
            R["moon_q"] = Vector((math.cos(az), math.sin(az), -0.75)).to_track_quat("-Z", "Y")
        R["moon"].rotation_mode = "QUATERNION"
        R["moon"].rotation_quaternion = R["moon_q"]
        R["moon"].keyframe_insert("rotation_quaternion", frame=fr)
        key(hi["Cover"], "default_value", 0.50 + 0.12 * storm, fr)
        key(hi["Glow"], "default_value", (0.10 + 0.42 * day) * (1 - 0.7 * storm) * (1 - 0.8 * night), fr)
        key(hi["Drift"], "default_value", t * 0.01, fr)
        key(lo["Cover"], "default_value", min(0.95, storm * 1.05), fr)
        key(lo["Glow"], "default_value", 0.25 * (1 - 0.85 * night) + 1.6 * fl, fr)
        key(lo["Drift"], "default_value", 5 + t * 0.03, fr)
        key(rain_v, "default_value", 0.7 * S["rain"], fr)
        rain_map.default_value = (0.0, t * 9.0, 0.0)
        rain_map.keyframe_insert("default_value", frame=fr)
        # lighthouse and lightning
        bl = beam_level(t)
        key(beam_v, "default_value", bl * (0.05 + 0.06 * max(night, 0.6 * storm)) * (sh in (0, 1, 3, 9)), fr)
        key(glass_es, "default_value", 30.0 * bl, fr)
        key(R["lamp"].data, "energy", 3.0e4 * bl, fr)
        R["beam_pivot"].rotation_euler = (0, 0, t * 2 * math.pi / 6.0)
        R["beam_pivot"].keyframe_insert("rotation_euler", frame=fr)
        key(bolt_v, "default_value", 90.0 * pulse(t, STRIKE, 0.16, 0.02), fr)
        # boat lights: lantern, three red flashes
        key(lan_es, "default_value", 25.0 * min(1.0, 0.5 + night), fr)
        red = sum(pulse(t, t0, 0.38, 0.04) for t0 in RED)
        key(R["red_es"], "default_value", 220.0 * red, fr)
        key(R["red_light"], "energy", 9000.0 * red, fr)
        # lanterns
        for x, tl in LANTERN_T.items():
            flame_ob = bpy.data.objects[f"Lantern {x:.0f} flame"]
            on = sm((t - tl) / 0.5) * (1 - sm((t - (56.6 + 1.2 * (16.6 - x) / 7.6) - 0.0) / 1.4))
            fk = 1.0 + 0.10 * math.sin(t * 17 + x) + 0.05 * math.sin(t * 31 + 2 * x)
            lan = R["lanterns"][x]
            key(principled(lan["flame"]).inputs["Emission Strength"], "default_value", 40.0 * on * fk, fr)
            grow = max(0.001, on) ** 0.6
            key(flame_ob, "delta_scale", (grow, grow, grow * fk), fr)
            key(lan["light"].data, "energy", 45.0 * on * fk, fr)
            key(R["halo"][x], "default_value", on * fk * (5.0 if sh in (7, 8) else 0.03), fr)
        on = sm((t - HAND_LIGHT[0]) / (HAND_LIGHT[1] - HAND_LIGHT[0])) * (1 - sm((t - 57.0) / 1.0))
        fk = 1.0 + 0.10 * math.sin(t * 19) + 0.05 * math.sin(t * 29)
        key(principled(R["hand"]["flame"]).inputs["Emission Strength"], "default_value", (12.0 if sh == 5 else 40.0) * on * fk, fr)
        key(R["hand"]["light"].data, "energy", (6.0 if sh == 5 else 30.0) * on * fk, fr)
        grow = max(0.001, on) ** 0.6
        key(bpy.data.objects["Hand lantern flame"], "delta_scale", (grow * (1 + 0.04 * math.sin(t * 13)), grow, grow * fk), fr)
        key(R["halo"]["hand"], "default_value", 0.0 if sh == 5 else 0.03 * on * fk, fr)
        key(principled(bpy.data.materials["Cabin window"]).inputs["Emission Strength"], "default_value", 0.15 + 3.0 * night, fr)
        # grading
        key(scene.view_settings, "exposure", S["exposure"], fr)
        key(R["haze_amt"].inputs[1], "default_value", S["haze"], fr)
        key(R["haze_col"].inputs[2], "default_value", (*haze_colour(t, night, storm), 1), fr)
        # people, keyed every second frame
        if fr % 2 == 1 or fr == TOTAL:
            sx, sy, _ = son_xy(t)
            sp = Vector((sx, sy, son_z(sx)))
            v = 0.0 if son_prev is None or abs(t - 55) < 0.05 else (sp - son_prev).length / (2 / FPS)
            phase_s += 2 * math.pi * v / 1.35 * (2 / FPS)
            son_prev = sp
            son["root"].location = sp
            son["root"].keyframe_insert("location", frame=fr)
            son["root"].rotation_euler = (0, 0, son_yaw(t))
            son["root"].keyframe_insert("rotation_euler", frame=fr)
            PE.set_pose(son, fr, pose_son(son, t, v, phase_s))
            dx_, dy_, dyaw = dad_local(t) if t < 55 else dad_ashore(t)
            dp = Vector((dx_, dy_, R["zdeck"] if t < 55 else P.LAND_Z))
            v = 0.0 if dad_prev is None or abs(t - 55) < 0.05 else (dp - dad_prev).length / (2 / FPS)
            phase_d += 2 * math.pi * v / 1.4 * (2 / FPS)
            dad_prev = dp
            who = R["deck_anchor"] if t < 55 else dad["root"]
            who.location, who.rotation_euler = dp, (0, 0, dyaw)
            who.keyframe_insert("location", frame=fr)
            who.keyframe_insert("rotation_euler", frame=fr)
            con = dad["root"].constraints[0]
            con.influence = 1.0 if t < 55 else 0.0
            con.keyframe_insert("influence", frame=fr)
            PE.set_pose(dad, fr, pose_dad(dad, t, v, phase_d))
            # after the last lantern the hand lantern stands on the landing stage
            anchor = R["hand"]["root"].parent
            anchor.location = (42.55, -1.0, P.LAND_Z + 0.36)
            anchor.constraints[0].influence = 1.0 if t < 55.0 else 0.0
            anchor.constraints[0].keyframe_insert("influence", frame=fr)
            # birds
            for b in R["birds"]:
                inside = b["t0"] <= t <= b["t1"]
                s_ = 1.7 if inside else 0.0
                b["root"].scale = (s_, s_, s_)
                b["root"].keyframe_insert("scale", frame=fr)
                if inside:
                    ang = b["ph"] + b["w"] * t
                    b["root"].location = (b["c"][0] + b["r"] * math.cos(ang), b["c"][1] + b["r"] * math.sin(ang),
                                          b["c"][2] + 1.2 * math.sin(t * 0.6 + b["ph"]))
                    b["root"].rotation_euler = (0.25 * (1 if b["w"] > 0 else -1), 0, ang + (math.pi / 2 if b["w"] > 0 else -math.pi / 2))
                    b["root"].keyframe_insert("location", frame=fr)
                    b["root"].keyframe_insert("rotation_euler", frame=fr)
                    fa = 0.75 * math.sin(t * 2 * math.pi * b["fr"] + b["ph"]) * (0.4 + 0.6 * (math.sin(t * 0.8 + b["ph"]) > -0.3))
                    for hinge, sgn in zip(b["wings"], (1, -1)):
                        hinge.rotation_euler = (sgn * fa, 0, 0)
                        hinge.keyframe_insert("rotation_euler", frame=fr)
    # rain follows the active camera
    for sh in range(N_SHOTS):
        con = R["rig"].constraints.new("COPY_TRANSFORMS")
        con.target = cams[sh][0]
        f0 = 1 + int(sh * SHOT_S * FPS)
        f1 = f0 + int(SHOT_S * FPS) - 1
        for f, v in ((f0 - 1, 0.0), (f0, 1.0), (f1, 1.0), (f1 + 1, 0.0)):
            con.influence = v
            con.keyframe_insert("influence", frame=max(1, f))
    for blk in (*bpy.data.objects, scene, *bpy.data.materials, *bpy.data.cameras, *bpy.data.lights, scene.world):
        for owner in (blk, getattr(blk, "node_tree", None)):
            for fc in fcurves_of(owner):
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"
    scene.frame_start, scene.frame_end = 1, TOTAL
    # influences and the jump at 55 s must switch, not blend
    for ob in (R["dad"]["root"], R["hand"]["root"].parent):
        for fc in fcurves_of(ob):
            if "influence" in fc.data_path:
                for kp in fc.keyframe_points:
                    kp.interpolation = "CONSTANT"
    # focus on the flame in the close-up
    d = cams[5][1]
    d.dof.use_dof, d.dof.focus_distance, d.dof.aperture_fstop = True, 1.38, 4.0


# ---------------------------------------------------------------- main
DESIGN_T = {3: STRIKE + 0.06, 4: 21.85, 5: 28.6, 6: 33.2, 10: 53.4, 11: 58.2, 9: 47.8}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("out"))
    ap.add_argument("--mode", choices=("design", "preview", "full", "path"), default="design")
    ap.add_argument("--frames", type=int, nargs=2)
    ap.add_argument("--only")
    ap.add_argument("--samples", type=int)
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    t0 = time.time()
    scene = bpy.context.scene
    for ob in list(scene.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    scene.camera = None
    r = scene.render
    r.engine = "CYCLES"
    scene.cycles.device = "CPU"
    r.resolution_x, r.resolution_y = W, H
    r.resolution_percentage = 50 if a.mode == "preview" else 100
    r.fps = FPS
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    c = scene.cycles
    c.use_denoising, c.denoiser, c.denoising_input_passes = True, "OPENIMAGEDENOISE", "RGB_ALBEDO_NORMAL"
    c.use_adaptive_sampling, c.adaptive_threshold = True, 0.03
    c.samples = a.samples or (16 if a.mode == "preview" else 96)
    c.max_bounces, c.glossy_bounces, c.transparent_max_bounces = 6, 3, 12
    c.caustics_reflective = c.caustics_refractive = False
    c.use_light_tree = True
    r.use_persistent_data = True
    R = build(scene)
    make_steps()
    animate(scene, R)
    STATE.update(sea=R["sea"], boat=R["boat"], shot_of=lambda: min(N_SHOTS - 1, (scene.frame_current - 1) // int(SHOT_S * FPS)))
    bpy.app.handlers.frame_change_post.append(sync_boat)
    print(f"Scene built in {time.time() - t0:.1f}s, {scene.frame_end} frames, zdeck={R['zdeck']:.2f}", flush=True)
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    (out / "timeline.json").write_text(json.dumps({"fps": FPS, "frames": TOTAL, "strike": STRIKE, "red": RED,
                                                    "lanterns": list(LANTERN_T.values()), "hand": HAND_LIGHT}))
    if a.mode == "path":
        return
    r.image_settings.file_format, r.image_settings.color_depth = "PNG", "8"
    if a.mode == "design":
        picks = [int(x) - 1 for x in a.only.split(",")] if a.only else range(N_SHOTS)
        for sh in picks:
            tt = DESIGN_T.get(sh, sh * SHOT_S + 2.5)
            scene.frame_set(1 + round(tt * FPS))
            r.filepath = str(out / f"design_{sh + 1:02d}.png")
            t1 = time.time()
            bpy.ops.render.render(write_still=True)
            print(f"RENDERED shot {sh + 1} t={tt:.2f} in {time.time() - t1:.1f}s", flush=True)
        return
    first, last = a.frames if a.frames else (1, TOTAL)
    scene.frame_start, scene.frame_end = first, min(last, TOTAL)
    r.filepath = str(out / "f_####")
    bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    main()
