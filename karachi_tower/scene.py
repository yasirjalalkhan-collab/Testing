"""Karachi Tower — a seafront residential tower from afternoon to fireworks night.

    blender -b --python-exit-code 1 --python scene.py -- --mode design --out out
    blender -b ... -- --mode full --frames 1 40 --out out

Reuses the helpers of karachi_landing/scene.py (materials, meshes, sky).
"""
from __future__ import annotations

import argparse
import math
import random
import sys
import time
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "karachi_landing"))
import scene as base  # noqa: E402
from scene import add_box, box, cylinder, look_at, material, mesh_object, mth, nd, smooth, sphere  # noqa: E402

FPS = 24
W, H = 720, 1280
FLOORS, FH = 10, 3.4
TW, TD = 30.0, 22.0             # tower footprint (x along the sea, y depth); sea lies to -y
# name, seconds
SHOTS = [("orbit", 10.0), ("dusk", 8.0), ("balcony", 8.0), ("fireworks", 10.0), ("finale", 4.0)]
DOOR_FLOOR, DOOR_BAY = 7, 4     # the open balcony we fly into


def wood_material(name, light=(0.42, 0.24, 0.12), dark=(0.16, 0.08, 0.035), grain=(1.0, 1.0, 9.0), scale=2.2):
    mat = material(name, light, roughness=0.42, coat=0.4)
    t = mat.node_tree
    tc = nd(t, "ShaderNodeTexCoord")
    mp = nd(t, "ShaderNodeMapping")
    mp.inputs["Scale"].default_value = grain
    t.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    wave = nd(t, "ShaderNodeTexWave", wave_type="RINGS")
    wave.inputs["Scale"].default_value = scale
    wave.inputs["Distortion"].default_value = 7
    wave.inputs["Detail"].default_value = 6
    t.links.new(mp.outputs["Vector"], wave.inputs["Vector"])
    r = nd(t, "ShaderNodeValToRGB")
    r.color_ramp.elements[0].color = (*dark, 1)
    r.color_ramp.elements[1].color = (*light, 1)
    t.links.new(wave.outputs["Fac"], r.inputs[0])
    t.links.new(r.outputs["Color"], t.nodes.get("Principled BSDF").inputs["Base Color"])
    return mat


def glass_material():
    """Dark reflective glazing; behind it rooms light up as the evening goes on."""
    mat = material("Facade glass", (0.02, 0.03, 0.04), 0.0, 0.03)
    t = mat.node_tree
    bsdf = t.nodes.get("Principled BSDF")
    geo = nd(t, "ShaderNodeNewGeometry")
    sp = nd(t, "ShaderNodeSeparateXYZ")
    t.links.new(geo.outputs["Position"], sp.inputs[0])
    cell = nd(t, "ShaderNodeCombineXYZ")
    t.links.new(mth(t, "FLOOR", mth(t, "DIVIDE", sp.outputs["X"], 3.0)), cell.inputs[0])
    t.links.new(mth(t, "FLOOR", mth(t, "DIVIDE", sp.outputs["Y"], 3.0)), cell.inputs[1])
    t.links.new(mth(t, "FLOOR", mth(t, "DIVIDE", sp.outputs["Z"], FH)), cell.inputs[2])
    wn = nd(t, "ShaderNodeTexWhiteNoise", noise_dimensions="3D")
    t.links.new(cell.outputs[0], wn.inputs["Vector"])
    lit_value = nd(t, "ShaderNodeValue", name="Lit level")
    on = mth(t, "LESS_THAN", wn.outputs["Value"], lit_value.outputs[0])
    warm = nd(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(wn.outputs["Color"], warm.inputs["Factor"])
    warm.inputs["A"].default_value = (1.0, 0.48, 0.20, 1)
    warm.inputs["B"].default_value = (1.0, 0.74, 0.44, 1)
    t.links.new(warm.outputs["Result"], bsdf.inputs["Emission Color"])
    # each lit room gets its own brightness (curtains, lamps) instead of flat white blocks
    level = mth(t, "ADD", 0.5, mth(t, "MULTIPLY", mth(t, "FRACT", mth(t, "MULTIPLY", wn.outputs["Value"], 7.0)), 1.7))
    t.links.new(mth(t, "MULTIPLY", on, level), bsdf.inputs["Emission Strength"])
    return mat


def make_tower():
    glass = glass_material()
    concrete = material("White concrete", (0.78, 0.77, 0.74), roughness=0.6)
    wood = wood_material("Teak fins")
    rail = material("Balcony glass", (0.6, 0.75, 0.8), 0.0, 0.05)
    rail.node_tree.nodes.get("Principled BSDF").inputs["Alpha"].default_value = 0.25
    rail.blend_method = "BLEND"
    leaf = material("Planting", (0.05, 0.16, 0.04), roughness=0.8)
    v, f, i = [], [], []
    # glazed core
    add_box(v, f, i, (0, 0, FLOORS * FH / 2), (TW - 0.6, TD - 0.6, FLOORS * FH), 1)
    for k in range(FLOORS + 1):
        z = k * FH
        add_box(v, f, i, (0, -0.8, z + 0.15), (TW + 0.8, TD + 2.4, 0.3), 0)     # slabs, deeper to the sea
    add_box(v, f, i, (0, 0, FLOORS * FH + 1.6), (TW + 1.2, TD + 1.2, 0.5), 0)     # roof crown
    add_box(v, f, i, (0, 0, FLOORS * FH + 0.8), (TW * 0.4, TD * 0.4, 1.6), 0)
    for x in range(-14, 15, 2):                                                  # teak fins on the side walls
        for sx in (-1, 1):
            add_box(v, f, i, (sx * (TW / 2 + 0.2), x * 0.75, FLOORS * FH / 2), (0.25, 0.18, FLOORS * FH), 2)
    tower = mesh_object("Tower", v, f, [concrete, glass, wood], i)
    # balconies on the sea side: glass rails and planters, one bay left open (we fly through it)
    v, f, i = [], [], []
    for k in range(1, FLOORS):
        z = k * FH
        for b in range(6):
            x = -TW / 2 + 2.5 + b * 5.0
            add_box(v, f, i, (x, -TD / 2 - 2.0, z + 0.85), (4.6, 0.05, 1.1), 0)
            add_box(v, f, i, (x + 1.6, -TD / 2 - 1.5, z + 0.55), (1.2, 0.5, 0.5), 1)
    mesh_object("Balconies", v, f, [rail, leaf], i)
    return tower, glass


def make_room():
    """Living room behind the open balcony: oak floor, plaster, sofa, lamp and the hero door."""
    z0 = DOOR_FLOOR * FH + 0.3
    x0 = -TW / 2 + 2.5 + DOOR_BAY * 5.0
    y0 = -TD / 2 + 0.3
    floor = wood_material("Oak floor", (0.50, 0.34, 0.20), (0.34, 0.21, 0.11), grain=(1.0, 12.0, 1.0), scale=14.0)
    plaster = material("Plaster", (0.82, 0.79, 0.73), roughness=0.85)
    fabric = material("Sofa fabric", (0.18, 0.22, 0.25), roughness=0.95)
    door = wood_material("Walnut door", (0.19, 0.095, 0.042), (0.065, 0.032, 0.014))
    brass = material("Brass", (0.9, 0.7, 0.35), 1.0, 0.25)
    box("Room floor", (x0, y0 + 4.5, z0 + 0.02), (5.0, 9.0, 0.04), floor)
    box("Room back wall", (x0, y0 + 9.0, z0 + 1.55), (5.0, 0.2, 3.1), plaster)
    for s in (-1, 1):
        box(f"Room side {s}", (x0 + s * 2.5, y0 + 4.5, z0 + 1.55), (0.2, 9.0, 3.1), plaster)
    box("Room ceiling", (x0, y0 + 4.5, z0 + 3.08), (5.0, 9.0, 0.05), plaster)
    box("Sofa seat", (x0 - 1.2, y0 + 4.0, z0 + 0.25), (0.9, 2.2, 0.45), fabric)
    box("Sofa back", (x0 - 1.6, y0 + 4.0, z0 + 0.6), (0.2, 2.2, 0.8), fabric)
    # the hero door: frame, stiles, rails and raised panels
    dx, dy = x0 + 0.6, y0 + 8.88
    v, f, i = [], [], []
    add_box(v, f, i, (dx, dy, z0 + 1.05), (1.06, 0.12, 2.1), 0)                 # leaf
    for px in (-0.24, 0.24):
        for pz in (0.55, 1.5):
            add_box(v, f, i, (dx + px, dy - 0.07, z0 + pz), (0.38, 0.03, 0.75 if pz > 1 else 0.7), 0)
    add_box(v, f, i, (dx, dy + 0.02, z0 + 2.16), (1.3, 0.18, 0.12), 0)          # head
    for s in (-1, 1):
        add_box(v, f, i, (dx + s * 0.59, dy + 0.02, z0 + 1.08), (0.12, 0.18, 2.16), 0)
    mesh_object("Walnut door", v, f, [door], i)
    sphere("Door knob", (dx + 0.38, dy - 0.12, z0 + 1.02), (0.035, 0.035, 0.035), brass, None, 16)
    lamp = bpy.data.lights.new("Room lamp", "AREA")
    lamp.energy, lamp.size, lamp.color = 110, 1.2, (1.0, 0.82, 0.62)
    lo = bpy.data.objects.new("Room lamp", lamp)
    bpy.context.scene.collection.objects.link(lo)
    lo.location = (x0, y0 + 5.5, z0 + 2.9)
    spot = bpy.data.lights.new("Door spot", "SPOT")
    spot.energy, spot.spot_size, spot.color = 55, math.radians(40), (1.0, 0.8, 0.6)
    so = bpy.data.objects.new("Door spot", spot)
    bpy.context.scene.collection.objects.link(so)
    so.location = (dx, dy - 1.2, z0 + 2.95)
    so.rotation_euler = (math.radians(20), 0, 0)
    return Vector((dx, dy, z0 + 1.1)), Vector((x0, -TD / 2 - 1.2, z0 + 1.6))


def make_surroundings():
    paving = material("Plaza paving", (0.30, 0.28, 0.25), roughness=0.8)
    t = paving.node_tree
    br = nd(t, "ShaderNodeTexBrick")
    br.inputs["Scale"].default_value = 0.6
    geo = nd(t, "ShaderNodeNewGeometry")
    t.links.new(geo.outputs["Position"], br.inputs["Vector"])
    t.links.new(br.outputs["Color"], t.nodes.get("Principled BSDF").inputs["Base Color"])
    br.inputs["Color1"].default_value = (0.58, 0.55, 0.5, 1)
    br.inputs["Color2"].default_value = (0.45, 0.42, 0.38, 1)
    sand = material("Beach sand", (0.42, 0.34, 0.24), roughness=0.95)
    mesh_object("Plaza", [(-60, -45, 0.05), (60, -45, 0.05), (60, 60, 0.05), (-60, 60, 0.05)], [(0, 1, 2, 3)], [paving])
    mesh_object("Beach", [(-900, -140, 0.04), (900, -140, 0.04), (900, -45, 0.04), (-900, -45, 0.04)], [(0, 1, 2, 3)], [sand])
    base.make_ground_and_sea({"water": [[(-30000, -30000), (30000, -30000), (30000, -140), (-30000, -140)]]})
    trunk = material("Palm trunk", (0.30, 0.22, 0.14), roughness=0.9)
    frond = material("Palm frond", (0.08, 0.20, 0.05), roughness=0.7)
    rnd = random.Random(4)
    for k in range(10):
        x = -55 + k * 12 + rnd.uniform(-2, 2)
        y = -40 + rnd.uniform(-2, 2)
        h = rnd.uniform(7, 10)
        c = cylinder(f"Palm {k}", 0.22, h, trunk, None, 10)
        c.location = (x, y, h / 2)
        v, f, i = [], [], []
        for j in range(9):
            a = j * math.tau / 9
            d = Vector((math.cos(a), math.sin(a), 0))
            p0 = Vector((x, y, h))
            tip = p0 + d * 3.4 + Vector((0, 0, -1.3))
            side = Vector((-d.y, d.x, 0)) * 0.45
            n = len(v)
            v += [p0 + side * 0.2, p0 - side * 0.2, tip - side, tip + side]
            f.append((n, n + 1, n + 2, n + 3))
            i.append(0)
        mesh_object(f"Palm fronds {k}", v, f, [frond], i)
    city = base.facade_material()
    roof = base.roof_material()
    v, f, i = [], [], []
    for k in range(70):
        x = rnd.uniform(-700, 700)
        y = rnd.uniform(70, 900)
        if abs(x) < 45 and y < 90:
            continue
        w, d, h = rnd.uniform(14, 40), rnd.uniform(14, 40), rnd.choice((9, 12, 15, 18, 24, 30, 45))
        add_box(v, f, i, (x, y, h / 2), (w, d, h), 0)
    mesh_object("Neighbourhood", v, f, [city, roof], i)


def make_fireworks():
    """Six shells: each a ball of glowing embers that bursts, sags under gravity and fades."""
    rnd = random.Random(9)
    colours = [(1, .35, .1), (1, .85, .3), (.3, .6, 1), (1, .25, .6), (.4, 1, .45), (1, 1, .9)]
    shells = []
    for k, col in enumerate(colours):
        mat = material(f"Ember {k}", col, glow=0)
        v, f, i = [], [], []
        for _ in range(260):
            d = Vector((rnd.gauss(0, 1), rnd.gauss(0, 1), rnd.gauss(0, 1))).normalized() * rnd.uniform(0.85, 1.0)
            add_box(v, f, i, tuple(d), (0.02, 0.02, 0.02))
        ob = mesh_object(f"Shell {k}", v, f, [mat], i)
        start = 0.6 + k * 1.45 + rnd.uniform(0, 0.4)
        centre = Vector((rnd.uniform(-35, 35), rnd.uniform(-60, -20), rnd.uniform(70, 105)))
        shells.append((ob, mat, start, centre))
    return shells


def rig(name, u, secs, door_pt, balcony_pt):
    t = u * secs
    top = Vector((0, 0, FLOORS * FH * 0.55))
    if name == "orbit":
        a = math.radians(-120 + 110 * smooth(u))
        cam = Vector((math.cos(a) * 95, math.sin(a) * 95, 18 + 30 * u))
        return cam, top, 30, 11.0
    if name == "dusk":
        cam = Vector((25 - 10 * u, -150 + 40 * smooth(u), 12 + 6 * u))
        return cam, top + Vector((0, 0, 4)), 32, 11.0
    if name == "balcony":
        e = smooth(u)
        out = balcony_pt + Vector((6, -40, 6))
        mid = balcony_pt + Vector((0, -3.5, 0.2))
        inside = door_pt + Vector((0, -2.4, 0.4))
        cam = out.lerp(mid, min(1, e * 1.6)) if e < 0.62 else mid.lerp(inside, (e - 0.62) / 0.38)
        tgt = balcony_pt.lerp(door_pt, smooth((u - 0.35) / 0.5))
        return cam, tgt, 24, 4.0
    if name == "fireworks":
        cam = Vector((-40 + 12 * u, -230, 10 + 4 * u))
        return cam, Vector((0, -30, 60)), 24, 11.0
    cam = Vector((0, -190, 14 - 2 * u))
    return cam, top + Vector((0, 0, 6)), 28, 11.0


def animate(scene, sky, glass, shells, door_pt, balcony_pt):
    lit_node = glass.node_tree.nodes["Lit level"]
    total = sum(round(s * FPS) for _, s in SHOTS)
    frame, starts = 1, {}
    for name, secs in SHOTS:
        n = round(secs * FPS)
        starts[name] = (frame, n)
        data = bpy.data.cameras.new(f"Cam {name}")
        data.clip_start, data.clip_end = 0.05, 120000
        data.sensor_fit, data.sensor_height = "VERTICAL", 36
        data.dof.use_dof = True
        cam = bpy.data.objects.new(f"Cam {name}", data)
        scene.collection.objects.link(cam)
        cam.rotation_mode = "QUATERNION"
        scene.timeline_markers.new(name, frame=frame).camera = cam
        prev = None
        for k in range(n):
            u = k / max(1, n - 1)
            g = (frame - 1) / (total - 1)                       # film progress drives the day
            elev = 24 - 40 * smooth(g / 0.62) if g < 0.62 else -16
            sky.sun_elevation = math.radians(max(elev, -16))
            sky.keyframe_insert("sun_elevation", frame=frame)
            lit_node.outputs[0].default_value = 0.08 + 0.47 * smooth((g - 0.18) / 0.45)
            lit_node.outputs[0].keyframe_insert("default_value", frame=frame)
            ev = 1.3 * smooth((g - 0.3) / 0.35)
            if name == "balcony":                               # lit room: keep it from blowing out
                ev = min(ev, 0.2)
            scene.view_settings.exposure = ev
            scene.view_settings.keyframe_insert("exposure", frame=frame)
            pos, tgt, lens, fs = rig(name, u, secs, door_pt, balcony_pt)
            q = look_at(pos, tgt)
            if prev is not None and prev.dot(q) < 0:
                q.negate()
            prev = q.copy()
            cam.location, cam.rotation_quaternion = pos, q
            cam.keyframe_insert("location", frame=frame)
            cam.keyframe_insert("rotation_quaternion", frame=frame)
            data.lens, data.dof.aperture_fstop = lens, fs
            data.dof.focus_distance = (pos - tgt).length
            data.keyframe_insert("lens", frame=frame)
            data.dof.keyframe_insert("focus_distance", frame=frame)
            data.dof.keyframe_insert("aperture_fstop", frame=frame)
            # fireworks during the last two shots
            t_fw = (frame - starts.get("fireworks", (10 ** 6, 0))[0]) / FPS if "fireworks" in starts else -1
            for ob, mat, start, centre in shells:
                age = t_fw - start if t_fw >= 0 else -1
                while age > 8.7:
                    age -= 8.7
                if 0 <= age < 2.6:
                    r = 28 * (1 - math.exp(-age * 2.2))
                    ob.location = centre + Vector((0, 0, -3.5 * age * age))
                    ob.scale = (max(r, 0.01),) * 3
                    glow = 160 * max(0.0, 1 - age / 2.6) ** 1.5
                else:
                    ob.location, ob.scale, glow = centre, (0.01,) * 3, 0.0
                ob.keyframe_insert("location", frame=frame)
                ob.keyframe_insert("scale", frame=frame)
                es = mat.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
                es.default_value = glow
                es.keyframe_insert("default_value", frame=frame)
            frame += 1
        if scene.camera is None:
            scene.camera = cam
    scene.frame_start, scene.frame_end = 1, frame - 1
    return starts


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=Path("out"))
    p.add_argument("--mode", choices=("design", "preview", "full"), default="design")
    p.add_argument("--frames", type=int, nargs=2)
    p.add_argument("--only")
    a = p.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    scene = bpy.context.scene
    for obj in list(scene.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    scene.camera = None
    scene.render.engine = "CYCLES"
    scene.render.resolution_x, scene.render.resolution_y = W, H
    scene.render.resolution_percentage = 50 if a.mode == "preview" else 100
    scene.render.fps = FPS
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.cycles.use_denoising = True
    scene.cycles.samples = 16 if a.mode == "preview" else 48
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.max_bounces = 5
    scene.render.use_persistent_data = True
    make_surroundings()
    tower, glass = make_tower()
    door_pt, balcony_pt = make_room()
    sky = base.make_sky(scene)
    base.finish(scene)
    shells = make_fireworks()
    starts = animate(scene, sky, glass, shells, door_pt, balcony_pt)
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    scene.render.image_settings.file_format = "PNG"
    if a.mode == "design":
        names = a.only.split(",") if a.only else [s[0] for s in SHOTS]
        for nm in names:
            first, n = starts[nm]
            f = first + int(n * (0.55 if nm != "balcony" else 0.85))
            scene.frame_set(f)
            scene.render.filepath = str(out / f"design_{[s[0] for s in SHOTS].index(nm) + 1:02d}_{nm}.png")
            t0 = time.time()
            bpy.ops.render.render(write_still=True)
            print(f"RENDERED {nm} frame {f} in {time.time() - t0:.1f}s")
        return
    first, last = a.frames if a.frames else (scene.frame_start, scene.frame_end)
    scene.frame_start, scene.frame_end = first, min(last, scene.frame_end)
    scene.render.filepath = str(out / "f_####")
    bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    main()
