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
LANTERN_T = dict(zip(P.LANTERN_X[::-1], (31.0, 32.9, 34.8)))   # nearest post first
BOAT_KEYS = [(0, (310, 240)), (10, (250, 190)), (15, (228, 172)), (20, (204, 152)), (25, (180, 132)), (30, (156, 114)),
             (35, (132, 96)), (40, (106, 77)), (45, (80, 58)), (50, (64, 30)), (53, (53, 10)), (55, (44.1, 3.55)), (60, (44.1, 3.55))]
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
    return Vector((*ramp(t, BOAT_KEYS), 0.0))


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
    storm = ramp(t, [(0, 0.0), (5, 0.0), (9, 0.12), (10, 0.35), (15, 0.75), (17, 0.85), (42, 0.82), (45, 0.55), (50, 0.4),
                     (54, 0.25), (58, 0.08), (60, 0.05)])
    return dict(
        storm=storm,
        rain=ramp(t, [(0, 0), (9, 0), (12, 0.5), (15, 1), (45, 1), (50, 0.6), (54, 0.15), (57, 0)]),
        night=ramp(t, [(0, 0), (8, 0), (12, 0.5), (15, 0.95), (44, 0.95), (47, 0.7), (50, 0.35), (53, 0.05), (55, 0)]),
        sun_el=ramp(t, [(0, 3.0), (5, 1.0), (8, -1.5), (12, -4), (15, -10), (44, -14), (48, -9), (52, -4), (55, -1), (57, 1.8), (60, 7)]),
        exposure=ramp(t, [(0, 0.8), (5, 1.0), (8, 1.6), (10, 1.0), (15, 0.9), (16, 1.2), (20, 1.35), (25, 1.25), (30, 1.1),
                          (40, 1.4), (45, 1.45), (50, 1.2), (55, 0.9), (60, 0.7)]),
        haze=ramp(t, [(0, 0.45), (10, 0.45), (15, 0.7), (45, 0.5), (55, 0.45), (60, 0.35)]),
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


def light_cols(night):
    day = (0.62, 0.48, 0.44)
    nite = (0.04, 0.05, 0.07)
    return tuple(a + (b - a) * night for a, b in zip(day, nite))


# ---------------------------------------------------------------- cameras per shot
def camera(sh, t):
    """Return camera position, target and focal length for shot index sh (0..11) at time t."""
    u = (t - sh * SHOT_S) / SHOT_S
    B = boat_xy(t)
    if sh == 0:
        return Vector((40 - 8 * u, 28 + 5 * u, 2.2 + 0.5 * u)), Vector((8, 98, 21)), 34
    if sh == 1:
        s = Vector((30.0, 0.2, 2.4))
        return Vector((23.5 + 1.2 * u, -5.5, 3.4)), s + Vector((1.2, 0.0, 0.65)), 52
    if sh == 2:
        return Vector((196 - 6 * u, 142, 3.2 + 0.6 * u)), B + Vector((0, 0, 2.0)), 38
    if sh == 3:
        return Vector((30, 36 + 2 * u, 3.2)), Vector((9, 98, 24 + 4 * u)), 30
    if sh == 4:
        return Vector((158, 108, 3.5 + 0.4 * u)), B + Vector((0, 0, 3.0)), 46
    if sh == 5:
        lan = Vector((P.LANTERN_X[2], 1.05 - 0.55, P.DECK_Z + 1.75 - 0.2))     # son holds the lantern at chest height
        return Vector((20.45 + 0.1 * u, -0.5, 3.95)), Vector((19.0, 0.5, 3.8)), 85
    if sh == 6:
        x = ramp(t, [(30, 17.3), (31, 16.6), (32.9, 12.8), (34.8, 9.0), (35, 9.0)])
        return Vector((x + 4.5, -2.6, 3.2)), Vector((x - 3.0, 0.9, 3.5)), 30
    if sh == 7:
        a = Vector((150 - 6 * u, 116, 1.8))
        return a, Vector((14, 1, 5.5)), 46
    if sh == 8:
        fwd = (boat_xy(t + 0.3) - boat_xy(t - 0.3)).normalized()
        side = Vector((-fwd.y, fwd.x, 0))
        return B - fwd * 3 + side * (15 - 4 * u) + Vector((0, 0, 3.0 + 1.5 * u)), B + fwd * 9 + Vector((0, 0, 0.8)), 32
    if sh == 9:
        return Vector((26, 22, 2.4)), Vector((8, 98, 19)), 26
    if sh == 10:
        return Vector((37.6 - 2.0 * u, -0.8, 3.7)), Vector((44.0 - 1.0 * u, 3.0, 2.6)), 40
    return Vector((34.0, -2.2, 3.1 + 0.15 * u)), Vector((42.0, 2.3, 2.75)), 55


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
    rnd = random.Random(seed)
    pts = [(target.x + 25, target.y + 40, top_h)]
    n = 22
    for i in range(1, n + 1):
        u = i / n
        pts.append((target.x + 25 * (1 - u) + rnd.uniform(-9, 9) * (1 - u * 0.6), target.y + 40 * (1 - u) + rnd.uniform(-9, 9) * (1 - u * 0.6),
                    top_h * (1 - u) + target.z * u))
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
    tube("Lightning bolt", pts, 0.55, mat)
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


def rock_field():
    rm = rock_material()
    rnd = random.Random(31)
    info = []
    for t in (40.2, 41.6, 43.0, 44.4, 45.8, 47.2, 48.6):
        a, b = boat_xy(t - 0.2), boat_xy(t + 0.2)
        fwd = (b - a).normalized()
        n = Vector((-fwd.y, fwd.x, 0))
        for side in (-1, 1):
            r = rnd.uniform(2.3, 4.2)
            p = boat_xy(t) + n * side * (rnd.uniform(6.5, 10.0) + r * 0.6)
            rock(f"Reef rock {t:.1f} {side}", (p.x, p.y, -0.6), (r, r * 0.9, r * 0.75), rm, int(t * 10) + side)
            info.append((p.x, p.y, r))
    for k, (x, y) in enumerate(((92, 40), (70, 80), (100, 100), (60, 48), (118, 62))):          # scattered outliers
        r = rnd.uniform(2.0, 3.6)
        rock(f"Reef outlier {k}", (x, y, -0.6), (r, r * 0.9, r * 0.7), rm, 90 + k)
        info.append((x, y, r))
    return info


def foam_ring(name, loc, r):
    bpy.ops.mesh.primitive_circle_add(vertices=72, radius=r * 1.9, fill_type="TRIFAN", location=loc)
    ob = bpy.context.active_object
    ob.name = name
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    t = mat.node_tree
    for n_ in list(t.nodes):
        t.nodes.remove(n_)
    out = nd(t, "ShaderNodeOutputMaterial")
    tc = nd(t, "ShaderNodeTexCoord")
    ln = nd(t, "ShaderNodeVectorMath", operation="LENGTH")
    t.links.new(tc.outputs["Object"], ln.inputs[0])
    rr = mth(t, "DIVIDE", ln.outputs["Value"], r * 1.9)
    band = mth(t, "MULTIPLY", sm_node(t, rr, 0.38, 0.55), mth(t, "SUBTRACT", 1.0, sm_node(t, rr, 0.7, 1.0)))
    noise = fbm(t, tc.outputs["Object"], 1.6 / max(r, 1.0), 6, 0.6)
    a = mth(t, "MULTIPLY", band, mth(t, "GREATER_THAN", noise, 0.42))
    d = nd(t, "ShaderNodeBsdfDiffuse")
    d.inputs["Color"].default_value = (0.9, 0.93, 0.93, 1)
    tr = nd(t, "ShaderNodeBsdfTransparent")
    mix = nd(t, "ShaderNodeMixShader")
    t.links.new(mth(t, "MULTIPLY", a, 0.7), mix.inputs["Fac"])
    t.links.new(tr.outputs[0], mix.inputs[1])
    t.links.new(d.outputs[0], mix.inputs[2])
    t.links.new(mix.outputs[0], out.inputs["Surface"])
    ob.data.materials.append(mat)
    ob.visible_shadow = False
    return ob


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
    rock("Lighthouse pedestal", (LH.x, LH.y, -1.6), (24, 20, 7), rock_material(), 77)
    for k, (x, y, sx) in enumerate(((24, 38, 4.0), (14, 46, 3.2), (34, 52, 2.6), (3, 56, 3.4), (30, 22, 2.2))):
        rock(f"Shore rock {k}", (x, y, -0.7), (sx, sx * 0.85, sx * 0.6), rock_material(), 120 + k)
    R["sand"] = P.make_sand()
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
    R["reef"] = rock_field()
    for k, (x, y, r) in enumerate(R["reef"]):
        foam_ring(f"Foam ring {k}", (x, y, 0.5), r)
    R["sky"], R["sun"], R["flash"] = boat.make_sky(scene)
    R["sky"].sun_disc = True
    mo = bpy.data.lights.new("Moon", "SUN")
    mo.angle, mo.color, mo.energy = math.radians(3), (0.55, 0.66, 1.0), 0.0
    R["moon"] = bpy.data.objects.new("Moon", mo)
    scene.collection.objects.link(R["moon"])
    R["moon"].rotation_euler = (math.radians(48), math.radians(12), math.radians(150))
    R["haze_amt"], R["haze_col"] = boat.finish(scene)
    R["high"], R["low"] = boat.make_clouds()
    R["rig"] = bpy.data.objects.new("Rain rig", None)
    scene.collection.objects.link(R["rig"])
    R["rain"] = boat.make_rain(R["rig"])
    # people
    R["son"] = PE.make_person("Son", 1.58, (0.95, 0.68, 0.04), (0.04, 0.06, 0.11), (0.50, 0.33, 0.22), (0.07, 0.07, 0.09))
    R["dad"] = PE.make_person("Father", 1.74, (0.05, 0.09, 0.17), (0.28, 0.24, 0.17), (0.45, 0.29, 0.19), (0.62, 0.62, 0.58),
                              beard=True, hair=(0.35, 0.33, 0.31), scarf=(0.55, 0.08, 0.06))
    R["dad"]["root"].parent = R["boat"]
    # hand lantern follows the son's right hand but stays upright
    grip = empty("Grip", (0, 0, -0.14), R["son"]["wrR"])
    anchor = empty("Hand anchor")
    cl = anchor.constraints.new("COPY_LOCATION")
    cl.target = grip
    R["hand"] = P.make_lantern("Hand lantern", (0, 0, -0.34), anchor, False)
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
    x = ramp(t, [(0, 30.0), (16.6, 30.0), (25, 19.0), (28.7, 19.0), (30.6, 17.6), (31.0, 16.9), (32.9, 13.1), (34.8, 9.3), (46, 9.3),
                 (53, 40.0), (55, 40.8), (56.3, 41.85), (60, 41.85)])
    lift = sum(pulse(t, tl - 0.55, 1.1, 0.25) for tl in LANTERN_T.values())
    y = ramp(t, [(0, 0.2), (25, 0.5), (46, 0.5), (53, 0.7), (55.5, 1.3), (56.5, 1.45), (60, 1.45)]) + 0.3 * lift
    return x, y, lift


def son_yaw(t):
    base = ramp(t, [(0, 0.5), (15, 0.5), (17.5, math.pi), (34.8, math.pi), (36.5, 0.35), (53, 0.35), (55, 1.2), (57, 1.57), (60, 1.57)])
    return base - 0.8 * sum(pulse(t, tl - 0.55, 1.1, 0.25) for tl in LANTERN_T.values())


def son_z(x):
    return P.DECK_Z - (P.DECK_Z - P.LAND_Z) * max(0.0, min(1.0, (x - P.LAND_X0) / 1.25))


def dad_local(t):
    x = ramp(t, [(47.5, 0.9), (50, 3.0), (55.2, 3.0), (56.8, 2.25), (60, 2.25)])
    y = ramp(t, [(47.5, 0.0), (55.2, 0.2), (56.8, 1.0), (60, 1.0)])
    yaw = ramp(t, [(47.5, 0.0), (52, 0.35), (55.2, 0.35), (56.6, 1.45), (60, 1.57)])
    return x, y, yaw


def mixt(a, b, w):
    return tuple(x + (y - x) * w for x, y in zip(a, b))


Z3 = (0.0, 0.0, 0.0)


def figure(rig, t, v, phase, arms, lean=0.0):
    k = rig["k"]
    s = math.sin(phase)
    A = min(0.62, 0.28 * v) if v > 0.15 else 0.0
    P_ = {key: Z3 for key in ("hips", "spine", "neck", "head", "shR", "elR", "wrR", "shL", "elL", "wrL", "hpR", "knR", "hpL", "knL", "anR", "anL")}
    breath = 0.012 * math.sin(t * 1.7 + (0 if k < 1.7 else 1.3))
    P_["spine"] = (0.0, 0.03 + breath + 0.10 * min(1.0, v / 4.0) + lean, 0.0)
    P_["head"] = (0.0, -0.03 - 0.5 * lean, 0.10 * math.sin(t * 0.37 + k))
    P_["shR"], P_["shL"] = (0.10, 0.0, 0.0), (-0.10, 0.0, 0.0)
    P_["elR"], P_["elL"] = (0.0, -0.18, 0.0), (0.0, -0.18, 0.0)
    P_["loc:hips"] = (0.0, 0.0, 0.985 * k - 0.025 * k * (1 - abs(math.cos(phase))) * min(1.0, v / 1.5))
    if A > 0:
        P_["hpL"], P_["hpR"] = (0.0, -A * s, 0.0), (0.0, A * s, 0.0)
        P_["knL"], P_["knR"] = (0.0, A * 1.3 * max(0.0, -s) + 0.05, 0.0), (0.0, A * 1.3 * max(0.0, s) + 0.05, 0.0)
        P_["shL"], P_["shR"] = (-0.10, 0.7 * A * s, 0.0), (0.10, -0.7 * A * s, 0.0)
        P_["elL"], P_["elR"] = (0.0, -0.25 - 0.4 * A, 0.0), (0.0, -0.25 - 0.4 * A, 0.0)
    for key, (w, val) in arms.items():
        if w > 0.001:
            P_[key] = mixt(P_[key], val, min(1.0, w))
    return P_


SON_K = None


def pose_son(rig, t, v, phase):
    shade = sm((t - 6.5) / 0.8) * (1 - sm((t - 9.5) / 0.8))
    hold = sm((t - 24.2) / 0.8) * (1 - sm((t - 55.0) / 0.4))
    lift = son_xy(t)[2]
    hug = sm((t - 56.8) / 1.0)
    arms = {
        "shR": (max(shade, hold), mixt((0.2, -1.9, 0.0), (0.0, -0.5 - 0.35 * lift, 0.0), hold)),
        "elR": (max(shade, hold), mixt((0.0, -1.9, 0.0), (0.0, -1.6 + 0.15 * lift, 0.0), hold)),
        "shL": (hug, (-0.50, -1.30, 0.0)),
        "elL": (hug, (0.0, -0.45, 0.0)),
    }
    arms["shR"] = (max(arms["shR"][0], hug), mixt(arms["shR"][1], (0.50, -1.30, 0.0), hug))
    arms["elR"] = (max(arms["elR"][0], hug), mixt(arms["elR"][1], (0.0, -0.45, 0.0), hug))
    return figure(rig, t, v, phase, arms, lean=0.16 * hug)


def pose_dad(rig, t, v, phase):
    wave = sm((t - 52.3) / 0.6) * (1 - sm((t - 55.0) / 0.6))
    hug = sm((t - 56.9) / 1.0)
    arms = {
        "shR": (max(wave, hug), mixt((0.1, -2.9, 0.0), (0.50, -1.30, 0.0), hug)),
        "elR": (max(wave, hug), mixt((0.0, -0.5 + 0.35 * math.sin(t * 9), 0.0), (0.0, -0.45, 0.0), hug)),
        "shL": (hug, (-0.50, -1.30, 0.0)),
        "elL": (hug, (0.0, -0.45, 0.0)),
    }
    return figure(rig, t, v, phase, arms, lean=0.16 * hug)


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
        bpy.context.view_layer.update()
    except Exception as exc:                            # fall back to a gentle bob so a render never fails
        t = (scene.frame_current - 1) / FPS
        STATE["boat"].location.z = 0.15 * math.sin(t * 1.9)
        print("sync_boat fallback:", exc)


# ---------------------------------------------------------------- animation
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
        for attr, val in (("time", t * 0.9 + 3.0), ("wave_scale", 0.25 + 2.8 * storm), ("choppiness", 0.8 + 0.7 * storm),
                          ("foam_coverage", 0.35 * storm)):
            setattr(ocean, attr, val)
            sea.keyframe_insert(f'modifiers["Ocean"].{attr}', frame=fr)
        key(sea_rough, "default_value", 0.035 + 0.03 * storm, fr)
        far.location = (0, 0, -3.0 * storm)
        far.keyframe_insert("location", frame=fr)
        # sky, sun, moon, clouds
        el = math.radians(S["sun_el"])
        dx, dy = (1.0, 0.35)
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
        key(R["sun"].data, "energy", 2.0 * day * (1 - 0.8 * storm), fr)
        e = min(1.0, max(0.0, S["sun_el"] / 15))
        R["sun"].data.color = (1.0, 0.62 + 0.3 * e, 0.40 + 0.45 * e)
        R["sun"].data.keyframe_insert("color", frame=fr)
        key(R["moon"].data, "energy", 0.5 * night * (1 - 0.5 * storm), fr)
        key(hi["Cover"], "default_value", 0.42 + 0.2 * storm, fr)
        key(hi["Glow"], "default_value", (0.06 + 0.32 * day) * (1 - 0.7 * storm) * (1 - 0.8 * night), fr)
        key(hi["Drift"], "default_value", t * 0.01, fr)
        key(lo["Cover"], "default_value", min(0.95, storm * 1.05), fr)
        key(lo["Glow"], "default_value", 0.25 * (1 - 0.85 * night) + 1.6 * fl, fr)
        key(lo["Drift"], "default_value", 5 + t * 0.03, fr)
        key(rain_v, "default_value", S["rain"], fr)
        rain_map.default_value = (0.0, t * 9.0, 0.0)
        rain_map.keyframe_insert("default_value", frame=fr)
        # lighthouse and lightning
        bl = beam_level(t)
        key(beam_v, "default_value", bl, fr)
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
            on = sm((t - tl) / 0.5) * (1 - sm((t - (56.6 + 1.2 * (16.6 - x) / 7.6) - 0.0) / 1.4))
            fk = 1.0 + 0.10 * math.sin(t * 17 + x) + 0.05 * math.sin(t * 31 + 2 * x)
            lan = R["lanterns"][x]
            key(principled(lan["flame"]).inputs["Emission Strength"], "default_value", 40.0 * on * fk, fr)
            key(lan["light"].data, "energy", 30.0 * on * fk, fr)
        on = sm((t - HAND_LIGHT[0]) / (HAND_LIGHT[1] - HAND_LIGHT[0])) * (1 - sm((t - 57.0) / 1.0))
        fk = 1.0 + 0.10 * math.sin(t * 19) + 0.05 * math.sin(t * 29)
        key(principled(R["hand"]["flame"]).inputs["Emission Strength"], "default_value", 40.0 * on * fk, fr)
        key(R["hand"]["light"].data, "energy", 30.0 * on * fk, fr)
        # grading
        key(scene.view_settings, "exposure", S["exposure"], fr)
        key(R["haze_amt"].inputs[1], "default_value", S["haze"], fr)
        key(R["haze_col"].inputs[2], "default_value", (*light_cols(night), 1), fr)
        # people, keyed every second frame
        if fr % 2 == 1 or fr == TOTAL:
            sx, sy, _ = son_xy(t)
            sp = Vector((sx, sy, son_z(sx)))
            v = 0.0 if son_prev is None else (sp - son_prev).length / (2 / FPS)
            phase_s += 2 * math.pi * v / 1.5 * (2 / FPS)
            son_prev = sp
            son["root"].location = sp
            son["root"].keyframe_insert("location", frame=fr)
            son["root"].rotation_euler = (0, 0, son_yaw(t))
            son["root"].keyframe_insert("rotation_euler", frame=fr)
            PE.set_pose(son, fr, pose_son(son, t, v, phase_s))
            dx_, dy_, dyaw = dad_local(t)
            dp = Vector((dx_, dy_, R["zdeck"]))
            v = 0.0 if dad_prev is None else (dp - dad_prev).length / (2 / FPS)
            phase_d += 2 * math.pi * v / 1.6 * (2 / FPS)
            dad_prev = dp
            dad["root"].location = dp
            dad["root"].keyframe_insert("location", frame=fr)
            dad["root"].rotation_euler = (0, 0, dyaw)
            dad["root"].keyframe_insert("rotation_euler", frame=fr)
            vis = 1.0 if t >= 47.5 else 0.0
            dad["root"].scale = (vis, vis, vis)
            dad["root"].keyframe_insert("scale", frame=fr)
            # lantern leaves the hand and rests on the bollard at 55 s
            cons = R["hand"]["root"].parent.constraints[0]
            cons.influence = 1.0 if t < 55.0 else 0.0
            cons.keyframe_insert("influence", frame=fr)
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
    action = scene.animation_data.action if scene.animation_data else None
    for ob in bpy.data.objects:
        ad = ob.animation_data
        if ad and ad.action:
            for fc in ad.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"
    for blk in (scene.world.node_tree, *bpy.data.materials, *bpy.data.cameras, *bpy.data.lights, scene):
        tree = getattr(blk, "node_tree", None)
        for ad in (getattr(blk, "animation_data", None), getattr(tree, "animation_data", None)):
            if ad and ad.action:
                for fc in ad.action.fcurves:
                    for kp in fc.keyframe_points:
                        kp.interpolation = "LINEAR"
    scene.frame_start, scene.frame_end = 1, TOTAL


# ---------------------------------------------------------------- main
DESIGN_T = {3: STRIKE + 0.06, 4: 21.85, 5: 27.6, 6: 33.2, 11: 57.6, 9: 47.8}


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
    STATE.update(sea=R["sea"], boat=R["boat"])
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
