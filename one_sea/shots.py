"""One Sea: the twelve shots of the reel as stills. Blender 4.3 Cycles, 720x1280.
    blender -b -P shots.py -- --shot 2 --assets one_sea_assets --out out"""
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

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import boats as B  # noqa: E402
import fisherman as F  # noqa: E402
import motion as K  # noqa: E402
import underwater as U  # noqa: E402
from fisherman import board, bump, noise_tex, times, wood  # noqa: E402
from underwater import curve, link, mesh, nd, nodes, plain, put_fish  # noqa: E402

DAD = dict(cloth=(0.20, 0.165, 0.115), cloth2=(0.23, 0.20, 0.15), white=0.04, tan=(0.47, 0.46, 0.46),
           cap=((0.55, 0.52, 0.44), (0.045, 0.10, 0.075), (0.50, 0.46, 0.38), (0.03, 0.045, 0.06), (0.40, 0.30, 0.12), (0.05, 0.10, 0.08)))
RAM = dict(F.LOOK)
rnd = random.Random(77)


# ------------------------------------------------------------------ building blocks
def man(who, loc, heading=0.0):
    """Put a posed character with his soles at loc; heading 0 looks along -Y. Returns a point mapper for his joints."""
    before = set(bpy.data.objects)
    F.use(who, **(DAD if who.startswith("dad") else RAM))
    F.man()
    foot = float(F.D["body_v"][:, 2].min())
    root = link(bpy.data.objects.new(who, None))
    for o in set(bpy.data.objects) - before - {root}:
        if o.parent is None:
            o.parent = root
    M = Matrix.Translation(Vector(loc)) @ Matrix.Rotation(heading, 4, "Z") @ Matrix.Translation((0, 0, -foot))
    root.matrix_world = M
    K.rig(who, [o for o in set(bpy.data.objects) - before if o.parent is root], root, F.D)
    man.root = root
    J = {k[2:]: [M @ Vector(map(float, p)) for p in F.D[k][:2]] for k in F.D if k.startswith("J_") and F.D[k].shape == (2, 3)}
    return J, M


def grip(J, s):
    """Middle of the closed hand."""
    return J["wrist." + s][0].lerp(J["finger3-1." + s][0], 0.85)


def fist(J, s):
    """Where a rope passes through the closed hand."""
    return J["finger3-1." + s][0].lerp(J["finger3-3." + s][1], 0.5)


def sea(waves=0.35, seed=5, t=3.0, tint=(0.010, 0.040, 0.050), chop=0.9, centre=(0, 0), foam=0.0):
    bpy.ops.mesh.primitive_plane_add(size=1, location=(0, 0, 0))
    ob = bpy.context.object
    ob.name = "Sea"
    o = ob.modifiers.new("Ocean", "OCEAN")
    o.geometry_mode, o.spatial_size, o.resolution, o.viewport_resolution = "GENERATE", 60, 22, 8
    o.repeat_x = o.repeat_y = 5
    o.wave_scale, o.choppiness, o.wind_velocity, o.time, o.random_seed = waves, chop, 7, t, seed
    ob.location = (centre[0] - 150, centre[1] - 150, 0)
    m, t_, p, _ = nodes("Sea water")
    p.inputs["Base Color"].default_value = (*tint, 1)
    p.inputs["Roughness"].default_value, p.inputs["IOR"].default_value = 0.05, 1.333
    geo = nd(t_, "ShaderNodeNewGeometry").outputs["Position"]
    b = bump(t_, noise_tex(t_, 1.7, 9, 0.62, geo), 0.30, 0.10)
    t_.links.new(bump(t_, noise_tex(t_, 9.0, 6, 0.6, geo), 0.18, 0.02, b), p.inputs["Normal"])
    if foam:
        o.use_foam, o.foam_layer_name, o.foam_coverage = True, "foam", foam
        at = nd(t_, "ShaderNodeAttribute", attribute_name="foam")
        n = nd(t_, "ShaderNodeMath", operation="MULTIPLY", use_clamp=True)
        t_.links.new(at.outputs["Fac"], n.inputs[0])
        t_.links.new(noise_tex(t_, 3.0, 9, 0.7, geo), n.inputs[1])
        mx = nd(t_, "ShaderNodeMix", data_type="RGBA")
        t_.links.new(n.outputs[0], mx.inputs["Factor"])
        mx.inputs["A"].default_value, mx.inputs["B"].default_value = (*tint, 1), (0.75, 0.80, 0.82, 1)
        t_.links.new(mx.outputs["Result"], p.inputs["Base Color"])
    ob.data.materials.append(m)
    bpy.ops.mesh.primitive_plane_add(size=16000, location=(0, 0, -0.35 - 1.15 * waves))
    bpy.context.object.name = "Far sea"
    bpy.context.object.data.materials.append(m)


def sky(scene, rep, key, sun_az, strength=0.6, sun=3.0, el=14, col=(1, 0.70, 0.42), ang=1.5, fallback=(0.5, 0.5, 0.52)):
    w = bpy.data.worlds.new("Sky")
    scene.world = w
    w.use_nodes = True
    t = w.node_tree
    bg = t.nodes["Background"]
    if key in rep:
        im = bpy.data.images.load(str(Path(rep[key]["hdr"]).resolve()))
        Wd, Hd = im.size
        px = np.empty(Wd * Hd * 4, np.float32)
        im.pixels.foreach_get(px)
        lum = px.reshape(Hd, Wd, 4)[:, :, :3].sum(2).reshape(Hd // 8, 8, Wd // 8, 8).mean((1, 3))
        i = np.unravel_index(lum.argmax(), lum.shape)[1]
        phi = 2 * math.pi * ((i + 0.5) / lum.shape[1] - 0.5)
        az = math.atan2(math.sin(phi), -math.cos(phi))
        mp = nd(t, "ShaderNodeMapping")
        mp.inputs["Rotation"].default_value = (0, 0, az - sun_az)
        t.links.new(nd(t, "ShaderNodeTexCoord").outputs["Generated"], mp.inputs[0])
        e = nd(t, "ShaderNodeTexEnvironment")
        e.image = im
        t.links.new(mp.outputs[0], e.inputs[0])
        t.links.new(e.outputs[0], bg.inputs[0])
        print("sky", rep[key]["asset"], "mean", round(float(lum.mean()), 3))
    else:
        bg.inputs[0].default_value = (*fallback, 1)
    bg.inputs[1].default_value = strength
    if sun:
        sd = bpy.data.lights.new("Sun", "SUN")
        sd.energy, sd.angle, sd.color = sun, math.radians(ang), col
        so = link(bpy.data.objects.new("Sun", sd))
        so.rotation_mode = "QUATERNION"
        d = Vector((math.cos(sun_az), math.sin(sun_az), math.tan(math.radians(el))))
        so.rotation_quaternion = (-d).to_track_quat("-Z", "Y")


def soft(loc, aim, size, watts, col=(0.85, 0.92, 1.0)):
    ld = bpy.data.lights.new("Soft", "AREA")
    ld.shape, ld.size, ld.energy, ld.color = "DISK", size, watts, col
    lo = link(bpy.data.objects.new("Soft", ld))
    lo.location = loc
    lo.rotation_mode = "QUATERNION"
    lo.rotation_quaternion = (Vector(aim) - Vector(loc)).to_track_quat("-Z", "Y")
    lo.visible_glossy = False


def camera(scene, loc, aim, lens, fstop=None, focus=None):
    cd = bpy.data.cameras.new("Cam")
    cd.lens, cd.sensor_fit, cd.sensor_height, cd.clip_start, cd.clip_end = lens, "VERTICAL", 36, 0.03, 9000
    loc, aim = Vector(loc), Vector(aim)
    if fstop:
        cd.dof.use_dof, cd.dof.aperture_fstop, cd.dof.focus_distance = True, fstop, ((Vector(focus) if focus is not None else aim) - loc).length
    co = link(bpy.data.objects.new("Cam", cd))
    co.location = loc
    co.rotation_mode = "QUATERNION"
    co.rotation_quaternion = (aim - loc).to_track_quat("-Z", "Y")
    scene.camera = co
    K.camera(co, loc, aim, focus if focus is not None else aim)


def hung_net(pts, drop, cell, colour, r=0.0012, seed=1, spread=1.12, sway=0.05, floats=True, torn=0.0):
    """A net hanging in folds from a line of points (the hands): diamond mesh of side `cell`."""
    q = random.Random(seed)
    path = [Vector(p) for p in pts]
    seg = [(b - a).length for a, b in zip(path, path[1:])]
    tot = sum(seg)
    nx, nz = max(8, int(tot * spread / cell / 1.2)), max(6, int(drop / cell / 1.2))

    def top(u):
        d = u * tot
        for a, b, l in zip(path, path[1:], seg):
            if d <= l or b is path[-1]:
                k = min(1, d / l)
                return a.lerp(b, k) - Vector((0, 0, 0.16 * l * math.sin(math.pi * k)))
            d -= l
    side = (path[-1] - path[0]).normalized()
    out = side.cross(Vector((0, 0, 1))).normalized()

    def at(u, w):
        p = top(min(1, max(0, u)))
        fold = 0.075 * math.sin(u * tot * 26 + 1.2 * math.sin(w * 3)) * (0.35 + 0.65 * w) + sway * noise.noise(Vector((u * 5, w * 3, seed)))
        c = (u - 0.5) * tot * (spread - 1) * w
        return p + out * fold + side * c - Vector((0, 0, drop * w * (1 - 0.05 * math.sin(u * 9))))
    lines = []
    for d in (1, -1):
        for i in range(-nz, nx + nz + 1):
            pl = []
            for j in range(nz * 2 + 1):
                u = (i + d * j / 2) / nx
                if 0 <= u <= 1 and noise.noise(Vector((u * 6, j / nz * 3, seed + 9))) > torn - 1:
                    pl.append(at(u, j / (2 * nz)))
                else:
                    if len(pl) > 1:
                        lines.append(pl)
                    pl = []
            if len(pl) > 1:
                lines.append(pl)
    curve("Hung net", lines, r, plain("Net cord", colour, 0.7, 0, 0.4, 200), 1)
    rope = plain("Net rope", (0.34, 0.27, 0.16), 0.9, 0, 0.8, 120)
    curve("Head rope", [[at(i / 80, 0) for i in range(81)]], 0.0065, rope, 3)
    if not torn:                                                      # selvage cords round the edge
        curve("Selvage", [[at(e, j / 40) for j in range(41)] for e in (0, 1)] + [[at(i / 120, 1) for i in range(121)]], r * 1.7, plain("Selvage cord", colour, 0.7, 0, 0.4, 200), 2)
    if floats:
        fm = plain("Net float", (0.55, 0.20, 0.04), 0.55, 0, 0.4, 14)
        for i in range(1, int(tot / 0.22) + 1):
            p = at(i / (tot / 0.22 + 1), 0)
            bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=14, radius=0.028, location=p)
            o = bpy.context.object
            o.scale = (1.0, 1.0, 1.0)
            o.data.materials.append(fm)
            bpy.ops.object.shade_smooth()


def deck_patch(rep, wet=True, size=3.4):
    m = wood(rep, "Wet deck", (0.55, 0.50, 0.46), 0.9)
    if wet:
        p = m.node_tree.nodes["Principled BSDF"]
        for lk in list(p.inputs["Roughness"].links):
            m.node_tree.links.remove(lk)
        p.inputs["Roughness"].default_value = 0.30
        p.inputs["Coat Weight"].default_value, p.inputs["Coat Roughness"].default_value = 0.7, 0.08
    y = -size / 2
    while y < size / 2:
        board("Deck board", [Vector((-size / 2 + size * i / 16, y, -0.02 + rnd.uniform(-0.0015, 0.0015))) for i in range(17)], 0.04, 0.150, m)
        y += 0.156


def settle(obs, floor=0.0, frames=70):
    """Let the fish fall into a heap with rigid-body physics, then freeze them."""
    sc = bpy.context.scene
    bpy.ops.rigidbody.world_add()
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, floor - 0.5))
    fl = bpy.context.object
    fl.scale = (8, 8, 1)
    bpy.ops.object.select_all(action="DESELECT")
    fl.select_set(True)
    bpy.context.view_layer.objects.active = fl
    bpy.ops.rigidbody.object_add(type="PASSIVE")
    bpy.ops.object.select_all(action="DESELECT")
    for o in obs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = obs[0]
    bpy.ops.rigidbody.objects_add(type="ACTIVE")
    for o in obs:
        b = o.rigid_body
        b.collision_shape, b.friction, b.restitution, b.collision_margin = "CONVEX_HULL", 0.6, 0.05, 0.0005
        b.linear_damping, b.angular_damping = 0.2, 0.4
    sc.rigidbody_world.point_cache.frame_end = frames
    sc.rigidbody_world.substeps_per_frame = 12
    for f in range(1, frames + 1):
        sc.frame_set(f)
    dg = bpy.context.evaluated_depsgraph_get()
    M = {o: o.evaluated_get(dg).matrix_world.copy() for o in obs}
    bpy.ops.object.select_all(action="DESELECT")
    for o in obs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = obs[0]
    bpy.ops.rigidbody.objects_remove()
    bpy.ops.rigidbody.world_remove()
    bpy.data.objects.remove(fl, do_unlink=True)
    sc.frame_set(1)
    for o, m in M.items():
        o.matrix_world = m


def silver(fs, spk=0.30):
    """Fresh, wet skin for fish seen in air: small scales, bright flank, gill cover, firm fins."""
    done = set()
    for kind, me in fs:
        for m in me.materials:
            if m.name in done:
                continue
            done.add(m.name)
            t = m.node_tree
            p = t.nodes["Principled BSDF"]
            if m.name.startswith("Fin"):
                for x in t.nodes:
                    if x.bl_idname == "ShaderNodeMapRange":
                        x.inputs["To Min"].default_value, x.inputs["To Max"].default_value = 0.42, 0.92
                p.inputs["Base Color"].default_value = (0.13, 0.14, 0.13, 1)
                p.inputs["Coat Weight"].default_value = 0.6
            if not m.name.startswith("Fish"):
                continue
            back = ((0.045, 0.075, 0.085), (0.075, 0.075, 0.050), (0.10, 0.060, 0.050))[kind]
            side = ((0.52, 0.56, 0.57), (0.56, 0.54, 0.44), (0.58, 0.48, 0.44))[kind]
            for x in t.nodes:
                if x.bl_idname == "ShaderNodeMix":
                    x.inputs["Factor"].default_value = spk
                if x.bl_idname == "ShaderNodeMapping":
                    x.inputs["Scale"].default_value = (120, 34, 150)
                if x.bl_idname == "ShaderNodeBump":
                    x.inputs["Strength"].default_value, x.inputs["Distance"].default_value = 0.40, 0.003
                if x.bl_idname == "ShaderNodeValToRGB" and len(x.color_ramp.elements) == 4:
                    e = x.color_ramp.elements
                    for el, c in zip(e, ((0.74, 0.75, 0.73), side, [(u + v) / 2 for u, v in zip(back, side)], back)):
                        el.color = (*c, 1)
            src = p.inputs["Base Color"].links[0].from_socket
            tc = nd(t, "ShaderNodeTexCoord").outputs["Object"]
            sp = nd(t, "ShaderNodeSeparateXYZ")
            t.links.new(tc, sp.inputs[0])

            def mth(op, a, b=0.0, clamp=False):
                n = nd(t, "ShaderNodeMath", operation=op, use_clamp=clamp)
                for i, x in enumerate((a, b)):
                    if hasattr(x, "links"):
                        t.links.new(x, n.inputs[i])
                    else:
                        n.inputs[i].default_value = x
                return n.outputs[0]
            arc = mth("ADD", sp.outputs[0], mth("MULTIPLY", mth("MULTIPLY", sp.outputs[2], sp.outputs[2]), -4.0))
            gill = mth("SUBTRACT", 1, mth("MULTIPLY", mth("ABSOLUTE", mth("SUBTRACT", arc, 0.285)), 130), True)
            mouth = mth("MULTIPLY", mth("GREATER_THAN", sp.outputs[0], 0.462), mth("SUBTRACT", 1, mth("MULTIPLY", mth("ABSOLUTE", mth("ADD", sp.outputs[2], 0.012)), 260), True))
            dark = nd(t, "ShaderNodeMix", data_type="RGBA")
            t.links.new(mth("MULTIPLY", mth("MAXIMUM", gill, mouth), 0.8), dark.inputs["Factor"])
            t.links.new(src, dark.inputs["A"])
            dark.inputs["B"].default_value = (0.05, 0.030, 0.026, 1)
            t.links.new(dark.outputs["Result"], p.inputs["Base Color"])
            p.inputs["Metallic"].default_value, p.inputs["Roughness"].default_value = 0.55, 0.27
            p.inputs["Coat Weight"].default_value, p.inputs["Coat Roughness"].default_value = 1.0, 0.07
    return fs


# ------------------------------------------------------------------ the shots
def s01(sc, rep):
    """Hook: the deck after a gujja net, small dead fish."""
    deck_patch(rep)
    fs = silver(U.fish_set(True))
    obs = []
    for i in range(330):
        a, r = rnd.uniform(0, 6.28), 0.42 * rnd.random() ** 0.6
        o = put_fish(fs, (r * math.cos(a), r * math.sin(a) * 0.8 + 0.10, 0.05 + 0.0028 * i), rnd.choice((0.075, 0.085, 0.095, 0.105, 0.12)), rnd.uniform(0, 6.28), rnd.uniform(-0.6, 0.6), rnd.uniform(-1.6, 1.6))
        obs.append(o)
    for x, y in ((-0.34, -0.36), (0.12, -0.44), (0.40, -0.26), (-0.10, -0.33), (0.05, -0.37)):
        obs.append(put_fish(fs, (x, y, 0.05), rnd.uniform(0.08, 0.11), rnd.uniform(0, 6.28), 0, 1.5))
    settle(obs)
    lines = []
    for i in range(34):                                               # a corner of the net under and over the heap
        a = -0.75 + 0.016 * i
        for d in (1, -1):
            lines.append([Vector((a + d * 0.008 * j + (0.27 if d < 0 else 0), 0.62 - 0.011 * j, 0.012 + 0.05 * max(0, noise.noise(Vector((a * 4, j * 0.1, 2)))) + 0.002 * (j % 2))) for j in range(36)])
    curve("Fine net", lines, 0.0009, plain("Gujja twine", (0.03, 0.16, 0.11), 0.6, 0, 0.3, 200), 1)
    curve("Rope", [[Vector((-0.9 + 0.045 * i, 0.60 + 0.06 * math.sin(i * 0.5), 0.015)) for i in range(42)]], 0.011, plain("Rope", (0.34, 0.27, 0.16), 0.9, 0, 0.8, 120), 3)
    bw = B.tinted(rep, "Bulwark", (0.30, 0.45, 0.44), 0.9, wear=1.0)
    for k in range(5):
        board("Bulwark board", [Vector((-2.4 + 0.3 * i, 1.35, 0.07 + 0.125 * k)) for i in range(17)], 0.12, 0.03, bw)
    for x in (-1.0, -0.2, 0.6, 1.4):
        board("Bulwark rib", [Vector((x, 1.31, 0.11 * i)) for i in range(7)], 0.07, 0.06, bw, Vector((1, 0, 0)))
    sky(sc, rep, "sky", math.radians(75), 0.75, 5.0, 24)
    soft((-0.9, -1.0, 0.9), (0, 0, 0), 0.8, 7)
    camera(sc, (0.06, -0.80, 0.50), (0.0, -0.05, 0.045), 46, 6.3, (0.02, -0.24, 0.05))
    lone = min(obs, key=lambda o: o.matrix_world.translation.y if abs(o.matrix_world.translation.x) < 0.12 else 9)
    for n, o in enumerate([lone] + rnd.sample([o for o in obs if o.matrix_world.translation.z > 0.03], 5)):
        def gasp(t, o=o, M=o.matrix_world.copy(), t0=(1.6 if n == 0 else 0.5 + 0.8 * n)):       # the last few twitches
            k = 0.0
            for s_ in (t0, t0 + 0.55) if o is lone else (t0,):
                u = t - s_
                if 0 < u < 0.7:
                    k += math.sin(u * 26) * math.exp(-u * 6)
            o.matrix_world = Matrix.Translation((0, 0, 0.012 * abs(k))) @ M @ Matrix.Rotation(0.30 * k, 4, "Z") @ Matrix.Rotation(0.25 * k, 4, "X")
        K.ACT.append(gasp)
    p = lone.matrix_world.translation
    K.dolly((0, 0.02, 0.06), (0.02, -0.02, -0.12), (0, 0.06, 0), (p.x * 0.8, -0.20, -0.01), focus=p, hand=0.002)
    return 0.15


def s02(sc, rep):
    """Two launches leaving together at first light."""
    sea(0.30, 5)
    for x, y, h, kw, who in ((-2.5, 0, 88, dict(main=(0.06, 0.36, 0.50), accent=(0.80, 0.50, 0.08), seed=2, flag=(0.62, 0.50, 0.12)), "ramzan_wait"),
                             (3.4, 8.0, 84, dict(main=(0.42, 0.09, 0.05), accent=(0.75, 0.70, 0.55), seed=6, flag=(0.10, 0.30, 0.20)), "dad_wait")):
        root, zd, hull = B.launch(rep, **kw)
        root.matrix_world = Matrix.Translation((x, y, 0)) @ Matrix.Rotation(math.radians(h), 4, "Z") @ Matrix.Rotation(math.radians(1.5), 4, "X")
        man(who, root.matrix_world @ Vector((-5.0, 0.55, zd)), math.radians(h + 90 + (25 if x < 0 else -30)))
        K.carry(man.root, root)
        wk = B.wake((x, y, 0.06), math.radians(h), 12, 1.7, 0.9)
        v = Vector((math.cos(math.radians(h)), math.sin(math.radians(h)), 0)) * 0.95
        K.ride(root, v, 1.0, x)
        K.drift([wk], v)
        K.act(who, ph=x)
    sky(sc, rep, "sky", math.radians(82), 0.75, 3.6, 7, (1, 0.62, 0.32))
    camera(sc, (-0.3, -17.5, 4.0), (0.35, 10, 2.5), 40)
    K.dolly((0, -2.0, -0.2), (0, 2.6, 0.35), (0, -1, 0), (0, 2, 0), bob=0.03, hand=0.03)
    return 0.05


def s03(sc, rep):
    """The good years: a full net coming over the rail."""
    sea(0.35, 9)
    root, zd, hull = B.launch(rep, main=(0.42, 0.09, 0.05), accent=(0.75, 0.70, 0.55), seed=6, nets=False, flag=(0.10, 0.30, 0.20))
    x0 = 0.75
    J, _ = man("dad_pull", (x0, -0.72, zd), 0.0)
    rail = hull.s(0.57)
    gr, gl = fist(J, "R"), fist(J, "L")
    yr = -hull.p(0.57, 1.0).y
    neck = Vector((x0, yr - 0.10, rail + 0.10))
    c, R = Vector((x0, yr - 0.42, rail - 0.62)), Vector((0.62, 0.40, 0.66))

    def bag(a, w):                                                   # w 0 neck .. 1 bottom
        th = math.pi * (0.04 + 0.95 * w)
        s = math.sin(th) ** 0.8 * (0.35 + 0.65 * min(1, w * 1.8))
        p = c + Vector((R.x * s * math.cos(a), R.y * s * math.sin(a), R.z * math.cos(th)))
        return p.lerp(neck + (p - c) * 0.12, max(0, 1 - w * 4) ** 2)
    lines, N = [], 58
    for d in (1, -1):
        for i in range(N):
            lines.append([bag(2 * math.pi * i / N + d * 1.7 * j / 60, j / 60) for j in range(61)])
    curve("Catch net", lines, 0.0021, plain("Legal net", (0.05, 0.24, 0.20), 0.65, 0, 0.4, 200), 1)
    gather = []
    for g in (gr, gl):
        for i in range(46):                                           # the neck of the net bunched up in each fist
            o = Vector((rnd.gauss(0, 1), rnd.gauss(0, 1), rnd.gauss(0, 1)))
            ph, tail = rnd.uniform(0, 6.28), rnd.uniform(0.05, 0.26)
            up = [(neck + Vector((o.x * 0.045, o.y * 0.03, 0))).lerp(g + o * 0.009, j / 16)
                  + Vector((0.010 * math.sin(j * 1.1 + ph), 0.008 * math.cos(j * 0.9 + ph), -0.035 * math.sin(math.pi * j / 16))) for j in range(17)]
            dn = [g + o * (0.009 + 0.018 * k / 8) + Vector((0.008 * math.sin(k + ph), 0.012 * k / 8, -tail * k / 8)) for k in range(1, 9)]
            gather.append(up + dn)
    curve("Gathered net", gather, 0.0018, plain("Legal net 2", (0.05, 0.24, 0.20), 0.65, 0, 0.4, 200), 1)
    fs = silver(U.fish_set())
    n, catch = 0, []
    while n < 270:
        a, w, k = rnd.uniform(0, 6.28), rnd.uniform(0.30, 0.97), rnd.random() ** 0.35 * 0.80
        ax = c + Vector((0, 0, R.z * math.cos(math.pi * (0.04 + 0.95 * w))))
        p, L_, h_, pt = ax.lerp(bag(a, w), k), rnd.uniform(0.26, 0.40), rnd.uniform(0, 6.28), rnd.uniform(-1.3, 1.3)
        d = Vector((math.cos(h_) * math.cos(pt), math.sin(h_) * math.cos(pt), -math.sin(pt))) * L_ * 0.56
        if any((((p + s_ * d - c).x / R.x) ** 2 + ((p + s_ * d - c).y / R.y) ** 2 + ((p + s_ * d - c).z / R.z) ** 2) > 0.90 for s_ in (1, -1)):
            continue                                                 # nose and tail must both be inside the net
        catch.append(put_fish(fs, p, L_, h_, pt, rnd.uniform(-3, 3)))
        n += 1
    sky(sc, rep, "sky", math.radians(205), 0.8, 4.5, 24, (1, 0.80, 0.58))
    soft((3, -5, 3), (x0, -1, 1.2), 2.5, 160)
    camera(sc, (x0 - 1.15, -4.7, 1.95), (x0 + 0.05, -1.15, 1.12), 40, 5.6, (x0, -1.4, 1.2))
    piv = link(bpy.data.objects.new("Bag", None))                      # the bag swings and climbs a little on each pull
    piv.location = neck
    bpy.context.view_layer.update()
    for o in catch + [o for o in bpy.data.objects if o.name.startswith("Catch net")]:
        K.carry(o, piv)
    lift = lambda t: -0.10 + 0.10 * K.ease((t - 0.8) / 1.4) + 0.05 * K.ease((t - 3.6) / 1.4)

    def swing(t):
        piv.location = neck + Vector((0.010 * math.sin(1.5 * t), 0, lift(t)))
        piv.rotation_euler = (math.radians(1.6 * math.sin(1.35 * t)), math.radians(2.8 * math.sin(1.5 * t + 0.5)), math.radians(4 * math.sin(0.6 * t)))
    K.ACT.append(swing)
    gn = [o for o in bpy.data.objects if o.name.startswith("Gathered net")][0]
    zg, zn = min(gr.z, gl.z), neck.z

    def strands(p, t):
        q = p.copy()
        near = np.exp(-(np.linalg.norm(p - np.array(neck), axis=1) / 0.22) ** 2)
        q[:, 2] += near * lift(t)
        q[:, 0] += near * 0.010 * math.sin(1.5 * t)
        return q
    K.wobble(gn, strands)
    dm, t_, p_, _ = nodes("Drip")
    p_.inputs["Transmission Weight"].default_value, p_.inputs["Roughness"].default_value, p_.inputs["IOR"].default_value = 1.0, 0.02, 1.333
    for i in range(46):                                              # water running out of the catch
        bpy.ops.mesh.primitive_uv_sphere_add(segments=8, ring_count=6, radius=rnd.uniform(0.003, 0.006))
        o = bpy.context.object
        o.data.materials.append(dm)
        a, k, ph = rnd.uniform(0, 6.28), rnd.random() ** 0.5 * 0.7, rnd.random()

        def drop(t, o=o, a=a, k=k, ph=ph):
            u = (t * 1.3 + ph) % 1.0 * 0.62
            o.location = c + Vector((R.x * k * math.cos(a), R.y * k * math.sin(a), -R.z * math.sqrt(1 - k * k) - 4.9 * u * u + lift(t)))
            o.scale = (0.7, 0.7, 1 + 5 * u)
        K.ACT.append(drop)
    K.act("dad_pull", nod=((0, 4), (0.5, -2), (1, 2)), lean=((0, 2.0), (0.14, 2.0), (0.32, -1.5), (0.5, 1.0), (0.68, -1.5), (1, 0)), sway=0.4)
    K.dolly((0.05, -0.25, 0.05), (0.10, 0.45, 0.02), (0, 0, -0.10), (0, 0, 0.06), bob=0.012, hand=0.008)
    return 0.25


def s04(sc, rep):
    """Night: the trawler and its floodlights."""
    sea(0.75, 3, tint=(0.004, 0.012, 0.018), foam=0.10)
    root, zd, hull = B.launch(rep, main=(0.24, 0.26, 0.27), accent=(0.30, 0.09, 0.04), L=20, seed=11, trawler=True, night=True, flag=(0.10, 0.10, 0.11))
    root.matrix_world = Matrix.Translation((0, 0, 0.1)) @ Matrix.Rotation(math.radians(38), 4, "Z") @ Matrix.Rotation(math.radians(-3.5), 4, "X")
    wk = B.wake((0, 0, 0.30), math.radians(38), 20, 3.0, 1.0)
    v = Vector((math.cos(math.radians(38)), math.sin(math.radians(38)), 0)) * 1.3
    K.ride(root, v, 1.7)
    K.drift([wk], v)
    sky(sc, rep, "night", math.radians(120), 0.05, 0.12, 40, (0.55, 0.68, 1.0), 2, fallback=(0.03, 0.045, 0.08))
    camera(sc, (-15.5, -16.5, 2.3), (-1.0, 0.2, 3.7), 38)
    K.dolly(-v * K.T * 0.5 + Vector((0, 0, 0.1)), v * K.T * 0.40, -v * K.T * 0.5, v * K.T * 0.46, bob=0.06, hand=0.05)
    return 0.7


def s06(sc, rep):
    """Dad Karim lifts an empty net."""
    sea(0.30, 14)
    root, zd, hull = B.launch(rep, main=(0.42, 0.09, 0.05), accent=(0.75, 0.70, 0.55), seed=6, nets=False, flag=(0.10, 0.30, 0.20))
    root.matrix_world = Matrix.Rotation(math.radians(8), 4, "Z")
    J, M = man("dad_hold", (1.1, 0.10, zd), math.radians(10))
    gr, gl = fist(J, "R"), fist(J, "L")
    side = (gl - gr).normalized()
    hung_net([gr - side * 0.42 - Vector((0, 0, 0.26)), gr, gl, gl + side * 0.46 - Vector((0, 0, 0.30))], 0.80, 0.030, (0.10, 0.22, 0.17), 0.0011, 4, torn=0.42)
    sky(sc, rep, "overcast", math.radians(140), 0.75, 1.6, 45, (1, 0.94, 0.86), 6)
    camera(sc, J["head"][0] + Vector((-0.75, -2.15, -0.12)), J["head"][0].lerp((gr + gl) / 2, 0.52), 50, 3.2, J["head"][0].lerp(gr, 0.4))
    soft(J["head"][0] + Vector((-1.3, -1.8, -0.5)), J["head"][0], 1.4, 26)
    zt, mn = gr.z, np.array((gr + gl) / 2)

    def hang(p, t):
        q = p.copy()
        w = np.clip((zt - p[:, 2]) / 0.8, 0, 1) ** 1.2
        q[:, 1] += w * (0.045 * np.sin(1.5 * t + 3 * p[:, 0]) + 0.012 * np.sin(3.1 * t + 9 * p[:, 0]))
        q[:, 0] += w * 0.030 * np.sin(1.1 * t + 0.8)
        return q
    K.wobble([o for o in bpy.data.objects if o.name.startswith("Hung net")][0], hang)
    K.act("dad_hold", nod=((0, 0), (0.45, 3), (0.62, -7), (1, -9)), turn=((0, 0), (0.5, 0), (0.8, 10), (1, 11)), lean=((0, 0), (0.5, 1), (1, -1)))
    K.dolly((0.05, 0.25, -0.30), (0.02, 0.10, 0.03), (0.04, -0.05, -0.42), (0, 0, 0.10), focus=J["head"][0], bob=0.010, hand=0.006)
    return 0.40


def s07(sc, rep):
    """Launches tied up at the quay; Ramzan sits with his back to us."""
    sea(0.10, 8, tint=(0.016, 0.034, 0.030))
    cols = [((0.06, 0.36, 0.50), (0.80, 0.50, 0.08)), ((0.10, 0.34, 0.16), (0.78, 0.72, 0.55)), ((0.45, 0.20, 0.04), (0.10, 0.25, 0.42)), ((0.05, 0.16, 0.40), (0.75, 0.15, 0.08)),
            ((0.36, 0.40, 0.38), (0.70, 0.35, 0.05)), ((0.30, 0.05, 0.08), (0.75, 0.70, 0.55))]
    for i, (a, b) in enumerate(cols):
        root, zd, hull = B.launch(rep, main=a, accent=b, seed=20 + i, L=11.5 + (i % 3) * 0.7, flag=(0.5, 0.45, 0.35) if i % 2 else (0.12, 0.28, 0.20))
        root.matrix_world = Matrix.Translation((-9.6 + 3.95 * i, 9.6 + 0.5 * (i % 2), 0)) @ Matrix.Rotation(math.radians(-90 + (i * 37 % 7) - 3), 4, "Z") @ Matrix.Rotation(math.radians((i * 13 % 5) - 2), 4, "X")
        K.ride(root, (0, 0, 0), 0.75, i * 1.9)
    q = 1.05
    con, t, p, _ = nodes("Quay concrete")
    r = nd(t, "ShaderNodeValToRGB")
    r.color_ramp.elements[0].color, r.color_ramp.elements[1].color = (0.10, 0.095, 0.085, 1), (0.30, 0.285, 0.26, 1)
    r.color_ramp.elements[0].position, r.color_ramp.elements[1].position = 0.32, 0.68
    t.links.new(noise_tex(t, 1.3, 12, 0.72), r.inputs[0])
    t.links.new(r.outputs[0], p.inputs["Base Color"])
    p.inputs["Roughness"].default_value = 0.85
    t.links.new(bump(t, noise_tex(t, 14, 10, 0.7), 0.7, 0.02), p.inputs["Normal"])
    v, f = [], []
    for i in range(81):
        for j in range(61):
            x, y = -12 + 0.3 * i, -9 + 11.6 * j / 60
            v.append((x, y, q + 0.02 * noise.fractal(Vector((x * 0.6, y * 0.6, 3)), 1, 2, 5)))
    for i in range(80):
        for j in range(60):
            a = i * 61 + j
            f.append((a, a + 61, a + 62, a + 1))
    link(bpy.data.objects.new("Quay", mesh("Quay", v, f, [con])))
    board("Quay edge", [Vector((-12 + 0.6 * i, 2.72, q - 0.45)) for i in range(41)], 1.0, 0.26, con)
    worn = wood(rep, "Crate wood", (0.70, 0.60, 0.48), 1.6)
    J, M = man("ramzan_slump", (0.25, 1.35, q + 0.02), math.radians(168))
    seat = M @ Vector((0, 0.03, float(np.percentile(F.D["shalwar_v"][:, 2], 62))))
    st = M @ Vector((0, 0.03, 0))
    sv = F.D["shalwar_v"]
    low = float(sv[(np.abs(sv[:, 0]) < 0.2) & (sv[:, 1] > float(np.percentile(sv[:, 1], 70)))][:, 2].min())
    top = (M @ Vector((0, 0, low))).z
    ax = (M.to_3x3() @ Vector((1, 0, 0))).normalized()
    ay = (M.to_3x3() @ Vector((0, 1, 0))).normalized()
    for k in range(4):                                               # a fish crate to sit on
        for s in (1, -1):
            z = q - 0.012 + (top - q + 0.002) * (k + 0.5) / 4
            board("Crate slat", [st + ay * (0.02 + s * 0.19) + ax * (-0.34 + 0.68 * i / 4) + Vector((0, 0, z - st.z)) for i in range(5)], (top - q) / 4 - 0.012, 0.018, worn)
            board("Crate end", [st + ax * (s * 0.34) + ay * (0.02 - 0.19 + 0.38 * i / 4) + Vector((0, 0, z - st.z)) for i in range(5)], (top - q) / 4 - 0.012, 0.018, worn)
    for k in range(4):
        board("Crate top", [st + ay * (-0.14 + 0.105 * k) + ax * (-0.36 + 0.72 * i / 4) + Vector((0, 0, top - 0.010 - st.z)) for i in range(5)], 0.018, 0.098, worn)
    iron = plain("Chain iron", (0.13, 0.075, 0.05), 0.7, 0.6, 0.6, 20)
    a, b = Vector((-2.2, 2.45, q + 0.42)), Vector((2.7, 2.45, q + 0.42))
    n = 78
    pts = [a.lerp(b, i / n) - Vector((0, 0, 0.26 * math.sin(math.pi * i / n))) for i in range(n + 1)]
    for i, (p0, p1) in enumerate(zip(pts, pts[1:])):                 # the chain that closes the berth
        bpy.ops.mesh.primitive_torus_add(major_radius=0.032, minor_radius=0.0085, major_segments=20, minor_segments=10)
        o = bpy.context.object
        o.data.transform(Matrix.Diagonal((1.45, 1, 1, 1)))
        d = (p1 - p0).normalized()
        o.matrix_world = Matrix.Translation((p0 + p1) / 2) @ d.to_track_quat("X", "Z").to_matrix().to_4x4() @ Matrix.Rotation(math.pi / 2 * (i % 2), 4, "X")
        o.data.materials.append(iron)
        bpy.ops.object.shade_smooth()
    for e in (a, b):
        curve("Chain post", [[Vector((e.x, e.y, q - 0.05)), Vector((e.x, e.y, q + 0.55))]], 0.06, iron, 6)
    B.net_heap(Vector((-1.25, 1.2, q)), 0.62, 0.50, 0.42, (0.05, 0.14, 0.24), 700, 31)
    sky(sc, rep, "overcast", math.radians(60), 0.55, 1.4, 22, (1, 0.82, 0.62), 5)
    camera(sc, (1.05, -2.9, q + 1.55), (-0.05, 3.2, q + 0.92), 38, 5.6, J["head"][0])
    K.act("ramzan_slump", nod=((0, -6), (0.35, -6), (0.65, 3), (1, 5)), lean=((0, -2.5), (0.35, -2.5), (0.7, 1.0), (1, 1.5)), sway=0.25)
    K.dolly((0.15, -0.55, 0.10), (-0.05, 0.75, -0.05), (0.02, 0, 0.05), (0.05, 0, 0), hand=0.006)
    return 0.45


def s08(sc, rep):
    """Bow to bow."""
    sea(0.32, 21, tint=(0.012, 0.035, 0.040))
    for s, kw, who in ((-1, dict(main=(0.06, 0.36, 0.50), accent=(0.80, 0.50, 0.08), seed=2, flag=(0.62, 0.50, 0.12)), "ramzan_wait"),
                       (1, dict(main=(0.42, 0.09, 0.05), accent=(0.75, 0.70, 0.55), seed=6, flag=(0.10, 0.30, 0.20)), "dad_wait")):
        root, zd, hull = B.launch(rep, **kw)
        h = 0 if s < 0 else 180
        root.matrix_world = Matrix.Translation((s * 7.35, 0.25 * s, -0.10)) @ Matrix.Rotation(math.radians(h - 7 * s if s > 0 else 7), 4, "Z") @ Matrix.Rotation(math.radians(2.0 * s), 4, "Y")
        # each stands on the foredeck, so chest and head clear the bulwark
        z = 1.22
        p = root.matrix_world @ Vector((4.05, 0, z))
        x = 3.0
        while x < 4.5:
            w = max(0.1, hull.p(x / (0.9 * hull.L) + 0.5, hull.at_z(x / (0.9 * hull.L) + 0.5, z), 0.10).y)
            o = board("Foredeck", [Vector((x, -w + 2 * w * i / 8, z - 0.02)) for i in range(9)], 0.03, 0.15, wood(rep, "Foredeck wood", (0.72, 0.62, 0.50), 0.9))
            o.parent = root
            x += 0.156
        man(who, p, math.radians(90 if s < 0 else -90) + 0.35 * s)
        K.carry(man.root, root)
        K.ride(root, (-0.055 * s, 0, 0), 1.2, 1.0 + s)
        K.act(who, nod=((0, 2), (0.4, 0), (1, -4)), sway=0.7, ph=s)
    sky(sc, rep, "overcast", math.radians(100), 0.60, 0.8, 35, (1, 0.93, 0.85), 8)
    camera(sc, (0.15, -11.0, 2.0), (0.0, 0, 2.30), 29)
    K.dolly((0, -0.6, 0.1), (0, 0.9, -0.1), (0, 0, 0), (0, 0, 0.05), bob=0.02, hand=0.02)
    return 0.30


def s10(sc, rep):
    """Two friends spread a legal net beside a numbered boat."""
    sea(0.15, 8, tint=(0.012, 0.045, 0.050))
    root, zd, hull = B.launch(rep, main=(0.06, 0.36, 0.50), accent=(0.80, 0.50, 0.08), seed=2, number="0147", flag=(0.62, 0.50, 0.12))
    root.matrix_world = Matrix.Translation((-3.42, 4.7, 0.05)) @ Matrix.Rotation(math.radians(-8), 4, "Z")
    K.ride(root, (0, 0, 0), 0.6)
    q = 0.72
    pl = wood(rep, "Jetty planks", (0.80, 0.72, 0.62), 0.8)
    y = -4.0
    while y < 2.3:
        board("Jetty plank", [Vector((-5 + 10 * i / 20, y, q - 0.025 + rnd.uniform(-0.004, 0.004))) for i in range(21)], 0.05, 0.185, pl)
        y += 0.195
    J1, _ = man("ramzan_hold", (-0.56, 0.25, q), math.radians(26))
    J2, _ = man("dad_hold", (0.60, 0.15, q), math.radians(-30))
    a = [fist(J1, "R"), fist(J1, "L"), fist(J2, "R"), fist(J2, "L")]
    hung_net(a, 0.62, 0.064, (0.62, 0.60, 0.52), 0.0016, 12, spread=1.05)
    sky(sc, rep, "clear", math.radians(215), 0.55, 4.2, 32, (1, 0.88, 0.72))
    m = (J1["head"][0] + J2["head"][0]) / 2
    camera(sc, m + Vector((0.10, -3.45, 0.10)), m + Vector((0, 0, -0.40)), 41, 5.6, m)
    soft(m + Vector((-1.2, -2.6, 0.1)), m, 1.6, 45, (1, 0.93, 0.84))
    zt = a[0].z

    def hang(p, t):
        z = p.copy()
        w = np.clip((zt - p[:, 2]) / 0.62, 0, 1) ** 1.2
        z[:, 1] += w * (0.040 * np.sin(1.4 * t + 2.5 * p[:, 0]) + 0.012 * np.sin(2.9 * t + 7 * p[:, 0]))
        z[:, 0] += w * 0.018 * np.sin(1.0 * t)
        return z
    for o in list(bpy.data.objects):
        if o.name.startswith(("Hung net", "Selvage")):
            K.wobble(o, hang)
    K.act("ramzan_hold", nod=((0, 0), (0.35, 0), (0.6, -21), (1, -20)), turn=((0, 0), (0.35, 0), (0.6, 30), (1, 32)), ph=0.4)
    K.act("dad_hold", nod=((0, 0), (0.42, 0), (0.68, -21), (1, -20)), turn=((0, 0), (0.42, 0), (0.68, -30), (1, -32)), ph=2.1)
    K.dolly((0, 0.35, -0.22), (0, -0.05, 0.03), (0, 0, -0.18), (0, 0, 0.02), hand=0.008)
    return 0.25


def s11(sc, rep):
    """Two provinces' patrol boats side by side over a quiet sea."""
    sea(0.16, 30, tint=(0.008, 0.050, 0.062))
    for x, y, a, b, sd in ((-3.2, 0, (0.66, 0.68, 0.68), (0.72, 0.26, 0.04), 41), (3.3, 4.2, (0.68, 0.69, 0.66), (0.05, 0.22, 0.48), 42)):
        root, zd, hull = B.launch(rep, main=a, accent=b, seed=sd, nets=False, flag=(0.04, 0.26, 0.12))
        h = math.radians(-84 - 5 * (x > 0))
        root.matrix_world = Matrix.Translation((x, y, 0.05)) @ Matrix.Rotation(h, 4, "Z")
        wk = B.wake((x, y, 0.05), h, 12, 1.7, 1.0)
        v = Vector((math.cos(h), math.sin(h), 0)) * 0.9
        K.ride(root, v, 0.8, x)
        K.drift([wk], v)
        man("dad_wait" if x > 0 else "ramzan_wait", root.matrix_world @ Vector((1.6, 0.2, zd)), h + math.pi / 2)
        K.carry(man.root, root)
        K.act("dad_wait" if x > 0 else "ramzan_wait", turn=((0, 0), (1, 12 if x < 0 else -12)), ph=x)
    sky(sc, rep, "sky", math.radians(150), 0.85, 4.0, 16, (1, 0.72, 0.45))
    camera(sc, (0.6, -19.5, 7.5), (0.1, 3.0, 1.3), 46)
    K.dolly((0, 1.5, -0.5), (0, -3.5, 0.6), (0, 0.8, 0), (0, -2.6, 0), hand=0.03)
    return 0.0


def s12(sc, rep):
    """Waist-deep at sunrise, letting the small one go."""
    J, M = man("ramzan_stand", (0, 0, 0), 0.0)
    gr = grip(J, "R")
    level = gr.z + 0.012
    root = [o for o in bpy.data.objects if o.name.startswith("ramzan_stand") and o.type == "EMPTY"][0]
    root.matrix_world = Matrix.Translation((0, 0, -level)) @ root.matrix_world
    dz = Vector((0, 0, -level))
    gr, gl, head = gr + dz, grip(J, "L") + dz, J["head"][0] + dz
    sea(0.040, 17, tint=(0.008, 0.045, 0.050), centre=(2, 1))
    fs = silver([(k, m) for k, m in U.fish_set(True) if k == 0], 0.2)
    f1 = put_fish(fs, gr + Vector((0.03, -0.035, 0.030)), 0.115, math.radians(-62), 0.12, 0.35)
    f2 = put_fish(fs, (gr + gl) / 2 + Vector((0.0, -0.20, 0.012)), 0.10, math.radians(-100), 0.25, 0.1)
    for o in bpy.data.objects:                                       # the shirt is soaked where it meets the water
        if o.name.startswith("kameez"):
            for cm in {x.material for x in o.material_slots if x.material}:
                t = cm.node_tree
                p = t.nodes["Principled BSDF"]
                pos = nd(t, "ShaderNodeNewGeometry").outputs["Position"]
                sp = nd(t, "ShaderNodeSeparateXYZ")
                t.links.new(pos, sp.inputs[0])
                ad = nd(t, "ShaderNodeMath", operation="MULTIPLY_ADD")
                t.links.new(noise_tex(t, 11, 5, 0.6, pos), ad.inputs[0])
                ad.inputs[1].default_value = -0.10
                t.links.new(sp.outputs[2], ad.inputs[2])
                mr = nd(t, "ShaderNodeMapRange")
                mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 0.035, 0.0
                t.links.new(ad.outputs[0], mr.inputs["Value"])
                wet = nd(t, "ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
                t.links.new(mr.outputs[0], wet.inputs["Factor"])
                if p.inputs["Base Color"].links:
                    t.links.new(p.inputs["Base Color"].links[0].from_socket, wet.inputs["A"])
                else:
                    wet.inputs["A"].default_value = p.inputs["Base Color"].default_value
                wet.inputs["B"].default_value = (0.42, 0.44, 0.46, 1)
                t.links.new(wet.outputs["Result"], p.inputs["Base Color"])
                t.links.new(mr.outputs[0], p.inputs["Coat Weight"])
                p.inputs["Coat Roughness"].default_value = 0.25
    m, t, p, _ = nodes("Drops")
    p.inputs["Transmission Weight"].default_value, p.inputs["Roughness"].default_value, p.inputs["IOR"].default_value = 1.0, 0.0, 1.333
    for _ in range(34):                                              # water running off the hands
        c = rnd.choice((gr, gl))
        bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=rnd.uniform(0.0007, 0.0018), location=c + Vector((rnd.gauss(0, 0.030), rnd.gauss(-0.01, 0.025), rnd.uniform(-0.012, 0.006))))
        bpy.context.object.data.materials.append(m)
        bpy.ops.object.shade_smooth()
    root2, zd, hull = B.launch(rep, main=(0.06, 0.36, 0.50), accent=(0.80, 0.50, 0.08), seed=2, flag=(0.62, 0.50, 0.12))
    root2.matrix_world = Matrix.Translation((-7.2, 30, 0)) @ Matrix.Rotation(math.radians(160), 4, "Z")
    root3, zd, hull = B.launch(rep, main=(0.42, 0.09, 0.05), accent=(0.75, 0.70, 0.55), seed=6, flag=(0.10, 0.30, 0.20))
    root3.matrix_world = Matrix.Translation((9.0, 34, 0)) @ Matrix.Rotation(math.radians(170), 4, "Z")
    sky(sc, rep, "sky", math.radians(66), 0.72, 4.6, 12, (1, 0.62, 0.34))
    soft((-1.6, -1.6, 1.3), (0, 0, 0.3), 1.5, 16)
    camera(sc, (-0.42, -1.72, 0.52), head.lerp((gr + gl) / 2, 0.56) + Vector((0, 0, 0.0)), 43, 3.5, (gr + gl) / 2 + Vector((0, 0, 0.1)))
    bend = [m for k, m in fs if k == 0]
    A, Bm = f1.matrix_world.copy(), f2.matrix_world.copy()

    def away(o, M, t0, d, k):
        """Lies in the hand, slips into the water and swims off."""
        d = Vector(d)
        flat = d.normalized().to_track_quat("X", "Z").to_matrix().to_4x4() @ Matrix.Scale(M.to_scale().x, 4)

        def f(t):
            u = t - t0
            o.data = bend[(0, 1, 2, 3, 2, 1)[int(t * (15 if u > 0 else 5)) % 6]]
            if u <= 0:
                o.matrix_world = M @ Matrix.Rotation(0.10 * math.sin(9 * t) * (0.5 + 0.5 * math.sin(2.2 * t)), 4, "Z")
                return
            a = K.ease(u / 0.5)
            p = M.translation + d * (0.055 * u + 0.085 * u * u / (0.6 + u)) + Vector((0.012 * math.sin(7 * u + k), 0, -0.007 * K.ease(u / 0.45)))
            Q = M.to_quaternion().slerp(flat.to_quaternion(), a)
            o.matrix_world = Matrix.Translation(p) @ Q.to_matrix().to_4x4() @ Matrix.Rotation(0.12 * math.sin(14 * u), 4, "Z") @ Matrix.Scale(M.to_scale().x, 4)
        K.ACT.append(f)
    away(f1, A, 3.0, (0.70, -0.75, 0), 0)
    away(f2, Bm, 0.0, (0.25, -0.95, 0), 2)
    for r_ in (root2, root3):
        K.ride(r_, (0, 0, 0), 0.8, 1.0)
    K.act("ramzan_stand", nod=((0, 2), (0.4, 3), (0.75, -2), (1, -5)), lean=((0, 1), (1, -0.5)), sway=0.6)
    K.dolly((-0.02, 0.22, -0.02), (0.0, -0.30, 0.08), (0, -0.03, -0.03), (0, 0, 0.04), hand=0.006)
    return 0.0


def fix09(sc, rep):
    F.use("fisherman", **RAM)

    def after():
        obs = [o for o in bpy.data.objects if o.parent is None]
        root = link(bpy.data.objects.new("Ramzan", None))
        for o in obs:
            o.parent = root
        K.rig("fisherman", obs, root, F.D)
    F.AFTER_MAN = after
    F.build(ASSETS)
    F.AFTER_MAN = None
    co = bpy.context.scene.camera
    fish = bpy.data.objects["Little fish"].matrix_world.translation.copy()
    aim = co.location + (co.rotation_quaternion @ Vector((0, 0, -1))) * co.data.dof.focus_distance
    K.camera(co, co.location, aim, co.location + (aim - co.location))
    K.act("fisherman", nod=((0, -4), (0.4, 0), (0.7, 1), (1, 2)), lean=((0, -1), (1, 0.6)), sway=0.35)
    K.dolly((-0.05, -0.22, 0.03), (0.04, 0.20, -0.02), (0, 0, 0.04), (0.0, 0, -0.03), focus=fish, hand=0.005)
    return -0.05


def s05():
    """Under water: the net comes on over the sand and the young fish run from it."""
    sc = bpy.context.scene
    net = link(bpy.data.objects.new("Trawl", None))
    vel = Vector((0, -0.30, 0))
    for o in list(bpy.data.objects):
        if o.name.startswith(("Net", "Belly rope", "Head line", "Ground rope", "Bridle", "Sphere", "Torus")) and o.parent is None:
            o.parent = net
    K.ACT.append(lambda t: (setattr(net, "location", vel * (t - K.T * 0.5)), setattr(net, "scale", (1 + 0.008 * math.sin(1.7 * t), 1, 1 + 0.012 * math.sin(1.3 * t))))[0])
    K.drift([bpy.data.objects["Mud plume"]], vel)
    kinds = {}
    for m in bpy.data.meshes:
        if m.name.startswith("Fish "):
            kinds.setdefault(m.name.split()[1], []).append(m)
    kinds = {k: sorted(v, key=lambda m: float(m.name.split()[2])) for k, v in kinds.items()}
    for i, o in enumerate(o for o in list(bpy.data.objects) if "g" in o.keys()):
        g, b, ph = o["g"], kinds[o.data.name.split()[1]], rnd.random()
        if g == 1:
            K.swimmer(o, b, vel * rnd.uniform(0.75, 1.05), hz=rnd.uniform(2, 3.2), ph=ph, wig=0.16, k=i)
        elif g == 2:
            K.swimmer(o, b, vel, hz=1.2, ph=ph, wig=0.03, k=i)
        elif g == 3:
            K.swimmer(o, b, None, 0.16, hz=2.2, ph=ph, wig=0.05, k=i)
        else:
            K.swimmer(o, b, None, rnd.uniform(0.30, 0.60), hz=rnd.uniform(2.2, 3.4), ph=ph, wig=0.10, k=i)
    for m in bpy.data.meshes:                                         # the swell rocks the weed
        if m.name.startswith("Tuft"):
            o = next((o for o in bpy.data.objects if o.data is m), None)
            if o:
                def fn(p, t, k=int(m.name.split()[1])):
                    q = p.copy()
                    h = np.clip(p[:, 2], 0, None) / 0.4
                    q[:, 0] += 0.055 * h ** 1.5 * np.sin(1.25 * t + 0.8 * k + 1.5 * h)
                    q[:, 1] += 0.030 * h ** 1.5 * np.sin(0.95 * t + k)
                    return q
                K.wobble(o, fn)
    K.drift([o for o in bpy.data.objects if o.name.startswith("Speck")], (0.02, -0.05, 0.004))
    K.drift([bpy.data.objects["Surface cookie"]], (0.10, 0.05, 0))
    for n in bpy.data.materials["Surface cookie"].node_tree.nodes:
        if n.bl_idname == "ShaderNodeTexNoise":
            n.noise_dimensions = "4D"
            K.ACT.append(lambda t, n=n: setattr(n.inputs["W"], "default_value", 0.30 * t))
    fwd = (U.AIM - U.CAM).normalized()
    K.camera(sc.camera, U.CAM, U.CAM + fwd * 6.5, U.CAM + fwd * 6.5)
    K.dolly((0.15, 0.25, 0.05), (-0.15, -0.35, -0.03), hand=0.05)


DUR = {1: 6, 2: 6, 3: 6.5, 4: 5, 5: 6.5, 6: 6.5, 7: 6.5, 8: 6, 9: 8, 10: 7, 11: 6.5, 12: 10}   # cut to the narration
SHOTS = {1: s01, 2: s02, 3: s03, 4: s04, 6: s06, 7: s07, 8: s08, 9: fix09, 10: s10, 11: s11, 12: s12}
ASSETS = "one_sea_assets"


def build(n, assets):
    global ASSETS
    ASSETS = assets
    scene = bpy.context.scene
    for ob in list(scene.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    rp = Path(assets) / "report.json"
    rep = json.loads(rp.read_text()) if rp.exists() else {}
    rnd.seed(77 + n)
    K.reset()
    K.T = DUR[n]
    if n == 5:
        U.build(assets)
        s05()
        return scene, 0.7
    ex = SHOTS[n](scene, rep)
    K.water()
    K.flags()
    return scene, ex


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shot", type=int, required=True)
    ap.add_argument("--assets", default="one_sea_assets")
    ap.add_argument("--out", default="out")
    ap.add_argument("--samples", type=int, default=224)
    ap.add_argument("--size", type=int, default=720)
    ap.add_argument("--fps", type=float, default=0)                    # 0: one still
    ap.add_argument("--part", default="0/1")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    t0 = time.time()
    scene, ex = build(a.shot, a.assets)
    print(f"shot {a.shot} built in {time.time() - t0:.0f}s, {len(scene.objects)} objects", flush=True)
    r, c = scene.render, scene.cycles
    r.engine, c.device = "CYCLES", "CPU"
    r.resolution_x, r.resolution_y, r.resolution_percentage = a.size, (a.size * 16 // 9) // 2 * 2, 100
    c.samples, c.use_adaptive_sampling, c.adaptive_threshold = a.samples, True, 0.02
    c.use_denoising, c.denoiser = True, "OPENIMAGEDENOISE"
    c.max_bounces, c.volume_bounces, c.transparent_max_bounces, c.sample_clamp_indirect = 7, 1, 20, 5
    c.volume_step_rate, c.volume_max_steps = 1.5, 256
    c.caustics_reflective = c.caustics_refractive = False
    c.use_light_tree = True
    scene.view_settings.view_transform, scene.view_settings.look = "AgX", "AgX - Medium High Contrast"
    scene.view_settings.exposure = ex
    r.image_settings.file_format = "PNG"
    Path(a.out).mkdir(parents=True, exist_ok=True)
    if a.fps:
        r.use_persistent_data = a.shot not in (3, 6, 9, 10, 12)       # kept data thins the beards after the first frame
        r.image_settings.file_format, r.image_settings.quality = "JPEG", 95
        c.adaptive_threshold = 0.04 if a.samples < 40 else 0.02
        i, n = map(int, a.part.split("/"))
        N = round(DUR[a.shot] * a.fps)
        for f in range(N * i // n, N * (i + 1) // n):
            t1 = time.time()
            K.update(f / a.fps)
            c.seed = f
            r.filepath = str((Path(a.out) / f"s{a.shot:02d}_{f:04d}.jpg").resolve())
            bpy.ops.render.render(write_still=True)
            print(f"frame {a.shot}/{f} {time.time() - t1:.1f}s", flush=True)
        return
    r.filepath = str((Path(a.out) / f"shot_{a.shot:02d}.png").resolve())
    t1 = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"shot {a.shot} rendered in {time.time() - t1:.0f}s", flush=True)


if __name__ == "__main__":
    main()
