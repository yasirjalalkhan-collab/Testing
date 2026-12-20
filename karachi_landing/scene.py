"""Karachi Landing — a business jet flies over Karachi and lands at Jinnah International.

Blender 4.3 + Cycles, vertical video. Run in the background:

    blender -b --python-exit-code 1 --python scene.py -- --map map.json --mode design --out out
    blender -b ... -- --map map.json --mode full --frames 1 53 --out out
    blender -b ... -- --map map.json --mode path --out out        (flight data only, for the sound)

Modes: design  = one still from the middle of each shot (or --only shots)
       preview = every frame at 360x640, few samples
       full    = every frame at 720x1280
       path    = no render; writes path.json used by sound.py

The jet is modelled on the proportions of a large-cabin business jet; it carries
no manufacturer names or registration marks. The sticker carries the owner's
website and phone number.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

import _cycles
import bmesh
import bpy
from mathutils import Euler, Matrix, Quaternion, Vector

FPS = 24
W, H = 720, 1280
STICKER_WEBSITE = "doorsnwood.com"
STICKER_PHONE = "+92 321 2620327"
ORIGIN = (24.8753, 67.0408)
KX = 111320.0 * math.cos(math.radians(ORIGIN[0]))
KY = 110574.0
GEAR_H = 2.05            # height of the jet origin above the runway with gear down


def local(lat, lon):
    return Vector(((lon - ORIGIN[1]) * KX, (lat - ORIGIN[0]) * KY, 0.0))


# Runway thresholds (published coordinates)
RWY = {
    "25L": (local(24.9087, 67.1750), local(24.9004, 67.1426), 46.0),   # land here, heading 254
    "25R": (local(24.9124, 67.1780), local(24.9047, 67.1476), 46.0),
}
T25 = RWY["25L"][0]
RWY_DIR = (RWY["25L"][1] - RWY["25L"][0]).normalized()       # landing direction
RWY_LEFT = Vector((-RWY_DIR.y, RWY_DIR.x, 0))
RWY_HEADING = math.atan2(RWY_DIR.y, RWY_DIR.x)
TOUCHDOWN = T25 + RWY_DIR * 400.0
GLIDE = math.radians(3.0)

# Sun low in the west-south-west, as at a Karachi winter sunset.
SUN_ROT = math.atan2(-0.906, 0.423)
SUN_XY = Vector((math.sin(SUN_ROT), -math.cos(SUN_ROT), 0)).normalized()
SUN_HEADING = math.atan2(SUN_XY.y, SUN_XY.x)

CLOUD_BASE, CLOUD_TOP = 1400.0, 1900.0
CLOUD_CENTRE = Vector((0.0, -4000.0, 0.0))

# name, seconds, sun elevation (deg), throttle for the sound
SHOTS = [
    ("above", 6.0, 1.6, 0.85),
    ("sticker", 5.0, 1.6, 0.85),
    ("engine", 4.0, 1.6, 0.85),
    ("descent", 6.0, 1.6, 0.55),
    ("coast", 6.0, 2.0, 0.55),
    ("city", 5.0, 1.6, 0.55),
    ("mazar", 5.0, 1.6, 0.55),
    ("approach", 7.0, 0.9, 0.62),
    ("touchdown", 5.0, 0.9, 0.30),
    ("rollout", 4.0, 0.9, 0.90),
]


# ================================================================ helpers
def nd(tree, kind, **props):
    n = tree.nodes.new(kind)
    for key, value in props.items():
        setattr(n, key, value)
    return n


def mth(tree, op, a=None, b=None, clamp=False):
    n = tree.nodes.new("ShaderNodeMath")
    n.operation = op
    n.use_clamp = clamp
    for i, v in enumerate((a, b)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            n.inputs[i].default_value = v
        else:
            tree.links.new(v, n.inputs[i])
    return n.outputs[0]


def material(name, color, metallic=0.0, roughness=0.45, glow=0.0, coat=0.0):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    s = mat.node_tree.nodes.get("Principled BSDF")
    s.inputs["Base Color"].default_value = (*color, 1)
    s.inputs["Metallic"].default_value = metallic
    s.inputs["Roughness"].default_value = roughness
    s.inputs["Emission Color"].default_value = (*color, 1)
    s.inputs["Emission Strength"].default_value = glow
    s.inputs["Coat Weight"].default_value = coat
    s.inputs["Coat Roughness"].default_value = 0.03
    return mat


def mesh_object(name, verts, faces, mats, ids=None, parent=None, smooth=False, uvs=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(v) for v in verts], [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    for m in mats:
        mesh.materials.append(m)
    if ids is not None or smooth:
        for i, poly in enumerate(mesh.polygons):
            poly.use_smooth = smooth
            if ids is not None:
                poly.material_index = ids[i]
    if uvs is not None:
        layer = mesh.uv_layers.new(name="UVMap")
        for poly in mesh.polygons:
            for li in poly.loop_indices:
                layer.data[li].uv = uvs[mesh.loops[li].vertex_index]
    obj.parent = parent
    return obj


def add_box(verts, faces, ids, center, size, mat=0):
    x, y, z = center
    a, b, c = (s / 2 for s in size)
    first = len(verts)
    verts.extend((x + dx, y + dy, z + dz) for dx, dy, dz in (
        (-a, -b, -c), (a, -b, -c), (a, b, -c), (-a, b, -c),
        (-a, -b, c), (a, -b, c), (a, b, c), (-a, b, c)))
    for f in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
        faces.append(tuple(first + k for k in f))
        ids.append(mat)


def box(name, center, size, mat, parent=None):
    v, f, i = [], [], []
    add_box(v, f, i, center, size)
    return mesh_object(name, v, f, [mat], i, parent)


def sphere(name, pos, scale, mat, parent=None, seg=24):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=1.0)
    bm.to_mesh(mesh)
    bm.free()
    for p in mesh.polygons:
        p.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.location, obj.scale, obj.parent = pos, scale, parent
    mesh.materials.append(mat)
    return obj


def cylinder(name, radius, depth, mat, parent=None, seg=24, axis="Z"):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=radius, radius2=radius, depth=depth)
    if axis == "X":
        bmesh.ops.rotate(bm, verts=bm.verts, matrix=Matrix.Rotation(math.pi / 2, 3, "Y"))
    elif axis == "Y":
        bmesh.ops.rotate(bm, verts=bm.verts, matrix=Matrix.Rotation(math.pi / 2, 3, "X"))
    bm.to_mesh(mesh)
    bm.free()
    for p in mesh.polygons:
        p.use_smooth = len(p.vertices) == 4
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = parent
    mesh.materials.append(mat)
    return obj


def look_at(position, target, up=Vector((0, 0, 1))):
    fwd = (Vector(target) - Vector(position)).normalized()
    up = Vector(up).normalized()
    if abs(fwd.dot(up)) > 0.999:
        up = Vector((0, 1, 0))
    right = fwd.cross(up).normalized()
    true_up = right.cross(fwd)
    return Matrix((right, true_up, -fwd)).transposed().to_quaternion()


def smooth(u):
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


# ================================================================ the jet
# Fuselage stations: x, half-width, half-height, centre height (nose +x).
HULL = [
    (17.48, 0.03, 0.03, -0.30), (17.05, 0.42, 0.40, -0.28), (16.35, 0.82, 0.80, -0.20),
    (15.40, 1.17, 1.18, -0.10), (14.20, 1.40, 1.44, -0.02), (12.80, 1.47, 1.52, 0.0),
    (-5.50, 1.47, 1.52, 0.0), (-8.60, 1.33, 1.42, 0.10), (-11.40, 1.00, 1.18, 0.28),
    (-13.80, 0.62, 0.86, 0.48), (-15.40, 0.28, 0.52, 0.66), (-16.00, 0.05, 0.16, 0.78),
]


def hull_at(x):
    for a, b in zip(HULL, HULL[1:]):
        if b[0] <= x <= a[0]:
            w = (x - b[0]) / (a[0] - b[0])
            return tuple(b[k] + (a[k] - b[k]) * w for k in range(1, 4))
    raise ValueError(f"x={x} is off the fuselage")


def hull_side(x, z, side, gap=0.0):
    """Point on the side of the fuselage at station x and height z."""
    ry, rz, zc = hull_at(x)
    t = max(-0.999, min(0.999, (z - zc) / rz))
    y = ry * math.sqrt(1 - t * t)
    nrm = Vector((0, side * math.sqrt(1 - t * t) / ry, t / rz)).normalized()
    return Vector((x, side * y, z)) + nrm * gap


def hull_mesh(name, mats, parent, segs=128):
    verts, faces, ids = [], [], []
    rows = []
    # densify along x for smooth curvature
    xs = []
    for a, b in zip(HULL, HULL[1:]):
        n = max(2, int((a[0] - b[0]) / 0.5))
        xs.extend(a[0] - (a[0] - b[0]) * k / n for k in range(n))
    xs.append(HULL[-1][0])
    for x in xs:
        ry, rz, zc = hull_at(x)
        row = []
        for k in range(segs):
            ang = math.tau * k / segs
            row.append(len(verts))
            verts.append((x, ry * math.cos(ang), zc + rz * math.sin(ang)))
        rows.append(row)
    for i in range(len(rows) - 1):
        x = (xs[i] + xs[i + 1]) / 2
        for k in range(segs):
            a, b = rows[i][k], rows[i][(k + 1) % segs]
            c, d = rows[i + 1][(k + 1) % segs], rows[i + 1][k]
            faces.append((a, d, c, b))
            ang = math.tau * (k + 0.5) / segs
            s = math.sin(ang)
            mat = 0
            # thin navy cheat line along the lower fuselage, sweeping up at the nose
            line_z = -0.42 + 0.55 * smooth((x - 12.5) / 3.8)
            if -0.6 < x < 16.4 and abs(s - line_z) < 0.035:
                mat = 1
            ids.append(mat)
    faces.append(tuple(reversed(rows[0])))
    ids.append(0)
    faces.append(tuple(rows[-1]))
    ids.append(0)
    return mesh_object(name, verts, faces, mats, ids, parent, smooth=True)


def airfoil_points(le, te, thick_dir, t_ratio, camber=0.02, n=14):
    """Closed airfoil outline between leading and trailing edge points."""
    chord_v = te - le
    c = chord_v.length
    pts_up, pts_lo = [], []
    for i in range(n + 1):
        xc = 0.5 * (1 - math.cos(math.pi * i / n))
        yt = 5 * t_ratio * (0.2969 * math.sqrt(xc) - 0.126 * xc - 0.3516 * xc ** 2
                            + 0.2843 * xc ** 3 - 0.1036 * xc ** 4)
        yc = camber * 4 * xc * (1 - xc)
        base = le + chord_v * xc
        pts_up.append(base + thick_dir * (yc + yt) * c)
        pts_lo.append(base + thick_dir * (yc - yt) * c)
    return pts_up + list(reversed(pts_lo[1:-1]))


def loft(name, sections, mat, parent, cap=True):
    m = len(sections[0])
    verts = [p for s in sections for p in s]
    faces = []
    for i in range(len(sections) - 1):
        for k in range(m):
            a, b = i * m + k, i * m + (k + 1) % m
            faces.append((a, b, b + m, a + m))
    if cap:
        faces.append(tuple(reversed(range(m))))
        faces.append(tuple(range(len(verts) - m, len(verts))))
    obj = mesh_object(name, verts, faces, [mat], parent=parent, smooth=True)
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    bm.to_mesh(obj.data)
    bm.free()
    for p in obj.data.polygons:
        p.use_smooth = True
    return obj


def surface_patch(name, center_x, center_z, half_w, half_h, corner, side, gap, mat, parent, nx=64, nz=24):
    """A rounded rectangle laid onto the fuselage side (windows, sticker)."""
    verts, faces, idx = [], [], {}
    for i in range(nx + 1):
        for j in range(nz + 1):
            x = center_x - half_w + 2 * half_w * i / nx
            z = center_z - half_h + 2 * half_h * j / nz
            idx[i, j] = len(verts)
            verts.append(hull_side(x, z, side, gap))

    def inside(x, z):
        dx = max(abs(x - center_x) - (half_w - corner), 0)
        dz = max(abs(z - center_z) - (half_h - corner), 0)
        return dx * dx + dz * dz <= corner * corner

    for i in range(nx):
        for j in range(nz):
            x = center_x - half_w + 2 * half_w * (i + 0.5) / nx
            z = center_z - half_h + 2 * half_h * (j + 0.5) / nz
            if inside(x, z):
                f = (idx[i, j], idx[i + 1, j], idx[i + 1, j + 1], idx[i, j + 1])
                faces.append(f if side < 0 else f[::-1])
    obj = mesh_object(name, verts, faces, [mat], parent=parent, smooth=True)
    return obj


def oval(name, cx, cz, rw, rh, side, gap, mat, parent, n=32):
    verts = [hull_side(cx, cz, side, gap)]
    for k in range(n):
        a = math.tau * k / n
        verts.append(hull_side(cx + rw * math.cos(a), cz + rh * math.sin(a), side, gap))
    faces = [(0, k + 1, (k + 1) % n + 1) for k in range(n)]
    if side > 0:
        faces = [f[::-1] for f in faces]
    return mesh_object(name, verts, faces, [mat], parent=parent, smooth=True)


def make_jet():
    scene = bpy.context.scene
    root = bpy.data.objects.new("Jet", None)
    scene.collection.objects.link(root)
    paint = material("Gloss white paint", (0.86, 0.87, 0.88), 0.05, 0.22, coat=0.9)
    navy = material("Navy cheat line", (0.010, 0.018, 0.045), 0.2, 0.25, coat=0.9)
    glass = material("Cabin window", (0.008, 0.012, 0.018), 0.0, 0.03)
    glass.node_tree.nodes.get("Principled BSDF").inputs["IOR"].default_value = 1.52
    frame = material("Window surround", (0.62, 0.64, 0.66), 0.8, 0.25)
    shield = material("Flight deck glass", (0.02, 0.035, 0.05), 0.1, 0.02)
    alloy = material("Polished intake lip", (0.85, 0.86, 0.88), 1.0, 0.12)
    dark = material("Engine duct", (0.03, 0.032, 0.036), 0.5, 0.4)
    blade_m = material("Fan blades", (0.55, 0.57, 0.6), 1.0, 0.22)
    gear_m = material("Landing gear", (0.55, 0.56, 0.58), 0.9, 0.35)
    tyre = material("Tyres", (0.02, 0.02, 0.02), 0.0, 0.85)
    red = material("Red nav light", (1, .03, .02), glow=25)
    green = material("Green nav light", (.02, 1, .35), glow=25)
    white_l = material("White light", (1, .97, .9), glow=25)

    hull_mesh("Fuselage", [paint, navy], root)

    # windows: 10 large ovals per side, plus flight-deck panes
    for side in (-1, 1):
        for i in range(10):
            x = 10.2 - i * 1.32
            oval(f"Window surround {side}.{i}", x, 0.22, 0.30, 0.39, side, 0.004, frame, root)
            oval(f"Window {side}.{i}", x, 0.22, 0.265, 0.355, side, 0.009, glass, root)
        for k, (x0, x1, z0, z1) in enumerate(((14.35, 15.05, 0.38, 0.86), (15.12, 15.72, 0.30, 0.72))):
            pts = [hull_side(x0, z0, side, 0.01), hull_side(x1, z0 - 0.06, side, 0.01),
                   hull_side(x1 - 0.12, z1 - 0.1, side, 0.01), hull_side(x0 + 0.1, z1, side, 0.01)]
            f = (0, 1, 2, 3) if side < 0 else (3, 2, 1, 0)
            mesh_object(f"Flight deck {side}.{k}", pts, [f], [shield], parent=root)
        door = oval(f"Door line {side}", 12.4, 0.05, 0.48, 0.92, side, 0.003, navy, root)
        door.hide_render = side > 0

    # wings (low, 34° sweep, canted winglets) — chord, span and thickness from the 31.4 m class
    wing_parts, flaps = [], []
    for side in (-1, 1):
        def wp(le_x, te_x, y, z, t):
            return airfoil_points(Vector((le_x, side * y, z)), Vector((te_x, side * y, z)),
                                  Vector((0, 0, 1)), t, camber=0.025)
        secs = [wp(3.6, -3.2, 1.25, -0.95, 0.12), wp(2.4, -3.9, 3.2, -0.86, 0.11),
                wp(-0.6, -5.3, 7.5, -0.62, 0.10), wp(-4.6, -7.6, 13.2, -0.30, 0.09),
                wp(-6.0, -8.2, 14.9, -0.20, 0.09)]
        wing_parts.append(loft(f"Wing {side}", secs, paint, root))
        # winglet: blends from horizontal to 75° up
        wl = []
        for k, (dy, dz, le, te, tilt) in enumerate(((15.05, -0.15, -6.20, -8.25, 0.35),
                                                     (15.35, 0.15, -6.70, -8.35, 0.95),
                                                     (15.70, 1.75, -7.70, -8.75, 1.30))):
            thick = Vector((0, -side * math.sin(tilt), math.cos(tilt)))
            wl.append(airfoil_points(Vector((le, side * dy, dz)), Vector((te, side * dy, dz)), thick, 0.08, 0.0))
        loft(f"Winglet {side}", wl, paint, root)
        # trailing-edge flap (hinged on its leading edge)
        hinge = bpy.data.objects.new(f"Flap hinge {side}", None)
        scene.collection.objects.link(hinge)
        hinge.parent = root
        hinge.location = (-3.75, side * 4.4, -0.83)
        fl = loft(f"Flap {side}", [
            airfoil_points(Vector((0.35, side * -2.9, -0.02)), Vector((-1.1, side * -2.9, -0.06)), Vector((0, 0, 1)), 0.07, 0),
            airfoil_points(Vector((-0.35, side * 3.0, 0.20)), Vector((-1.45, side * 3.0, 0.18)), Vector((0, 0, 1)), 0.07, 0),
        ], paint, hinge)
        flaps.append(hinge)

    # T-tail
    def fin_sec(le, te, z, t):
        return airfoil_points(Vector((le, 0, z)), Vector((te, 0, z)), Vector((0, 1, 0)), t, 0.0)
    loft("Fin", [fin_sec(-9.4, -15.6, 1.05, 0.11), fin_sec(-12.6, -16.6, 4.6, 0.10),
                 fin_sec(-14.3, -17.0, 7.1, 0.09)], paint, root)
    for side in (-1, 1):
        def tp(le, te, y, z, t):
            return airfoil_points(Vector((le, side * y, z)), Vector((te, side * y, z)), Vector((0, 0, 1)), t, 0.0)
        loft(f"Tailplane {side}", [tp(-14.0, -17.1, 0.0, 7.05, 0.09), tp(-15.8, -17.7, 3.3, 7.15, 0.08),
                                   tp(-17.0, -18.2, 5.5, 7.25, 0.08)], paint, root)
    sphere("Fin tip", (-15.6, 0, 7.12), (1.4, 0.14, 0.12), paint, root)

    # engines on aft pylons
    fans = []
    for side in (-1, 1):
        cy, cz = side * 2.55, 0.95
        prof = [(-6.55, 0.62), (-6.62, 0.74), (-6.95, 0.86), (-8.4, 0.88), (-10.6, 0.80), (-11.9, 0.62),
                (-11.9, 0.55), (-11.4, 0.52), (-7.2, 0.64), (-6.7, 0.60)]
        verts, faces, ids = [], [], []
        seg = 64
        for x, r in prof:
            for k in range(seg):
                a = math.tau * k / seg
                verts.append((x, cy + r * math.cos(a), cz + r * math.sin(a)))
        for i in range(len(prof)):
            j = (i + 1) % len(prof)
            for k in range(seg):
                faces.append((i * seg + k, i * seg + (k + 1) % seg, j * seg + (k + 1) % seg, j * seg + k))
                ids.append(2 if i in (0, 8, 9) else (1 if i in (5, 6, 7) else 0))
        mesh_object(f"Nacelle {side}", verts, faces, [paint, dark, alloy], ids, root, smooth=True)
        cone = cylinder(f"Exhaust cone {side}", 0.28, 1.0, dark, root, 32, "X")
        cone.location = (-11.95, cy, cz)
        fan = bpy.data.objects.new(f"Fan {side}", None)
        scene.collection.objects.link(fan)
        fan.parent = root
        fan.location = (-7.15, cy, cz)
        sphere(f"Spinner {side}", (0.1, 0, 0), (0.42, 0.2, 0.2), alloy, fan)
        v, f, i2 = [], [], []
        for b in range(24):
            a = math.tau * b / 24
            base = len(v)
            for r, ch, tw in ((0.2, 0.24, 0.3), (0.6, 0.19, 0.95)):
                for t in (-1, 1):
                    dx = t * ch / 2 * math.cos(tw)
                    tg = t * ch / 2 * math.sin(tw)
                    v.append((dx, r * math.cos(a) - tg * math.sin(a), r * math.sin(a) + tg * math.cos(a)))
            f.append((base, base + 1, base + 3, base + 2))
            i2.append(0)
        blades = mesh_object(f"Fan blades {side}", v, f, [blade_m], i2, fan)
        blades.modifiers.new("Thickness", "SOLIDIFY").thickness = 0.015
        fans.append(fan)
        loft(f"Pylon {side}", [
            airfoil_points(Vector((-8.0, side * 1.1, 0.75)), Vector((-10.6, side * 1.1, 0.80)), Vector((0, 0, 1)), 0.10, 0),
            airfoil_points(Vector((-8.2, side * 1.95, 0.90)), Vector((-10.4, side * 1.95, 0.92)), Vector((0, 0, 1)), 0.10, 0),
        ], paint, root)

    # landing gear (pivots animate between stowed and down)
    gears = []

    def gear(name, at, wheel_r, axle_y, stow_axis, stow_angle):
        piv = bpy.data.objects.new(name, None)
        scene.collection.objects.link(piv)
        piv.parent = root
        piv.location = at
        strut = cylinder(f"{name} strut", 0.11, GEAR_H - 0.95, gear_m, piv, 16)
        strut.location = (0, 0, -(GEAR_H - 0.95) / 2)
        for y in axle_y:
            w = cylinder(f"{name} tyre {y}", wheel_r, 0.32, tyre, piv, 32, "Y")
            w.location = (0, y, -(GEAR_H + at[2]) + wheel_r)
            hub = cylinder(f"{name} hub {y}", wheel_r * 0.5, 0.34, gear_m, piv, 24, "Y")
            hub.location = w.location
        piv["stow_axis"] = stow_axis
        piv["stow_angle"] = stow_angle
        gears.append(piv)

    gear("Nose gear", (13.2, 0, -0.95), 0.40, (-0.22, 0.22), "Y", -math.pi / 2)
    gear("Main gear L", (-1.3, -2.35, -0.95), 0.55, (-0.25, 0.25), "X", math.pi / 2)
    gear("Main gear R", (-1.3, 2.35, -0.95), 0.55, (-0.25, 0.25), "X", -math.pi / 2)

    # lights
    sphere("Nav light L", (-8.1, -15.15, -0.12), (0.09,) * 3, red, root, 12)
    sphere("Nav light R", (-8.1, 15.15, -0.12), (0.09,) * 3, green, root, 12)
    strobe_m = material("Strobe", (1, 1, 1), glow=0)
    beacon_m = material("Beacon", (1, 0.05, 0.02), glow=0)
    sphere("Tail strobe", (-18.3, 0, 7.25), (0.08,) * 3, strobe_m, root, 12)
    sphere("Wing strobe L", (-8.3, -15.2, -0.1), (0.07,) * 3, strobe_m, root, 12)
    sphere("Wing strobe R", (-8.3, 15.2, -0.1), (0.07,) * 3, strobe_m, root, 12)
    sphere("Beacon top", (2.0, 0, 1.55), (0.12, 0.12, 0.07), beacon_m, root, 12)
    sphere("Beacon belly", (1.0, 0, -1.55), (0.12, 0.12, 0.07), beacon_m, root, 12)
    lamps = []
    lens_m = material("Landing light lens", (1, 0.96, 0.88), glow=0)
    for side in (-1, 1):
        sphere(f"Landing lens {side}", (3.0, side * 1.45, -0.98), (0.16, 0.1, 0.1), lens_m, root, 16)
        ld = bpy.data.lights.new(f"Landing light {side}", "SPOT")
        ld.energy = 0
        ld.spot_size = math.radians(24)
        ld.spot_blend = 0.4
        ld.color = (1, 0.95, 0.85)
        ld.shadow_soft_size = 0.2
        lo = bpy.data.objects.new(f"Landing light {side}", ld)
        scene.collection.objects.link(lo)
        lo.parent = root
        lo.location = (3.2, side * 1.45, -1.0)
        lo.rotation_euler = (0, math.radians(-86), 0)   # spot looks down -Z; this aims it forward, 4 degrees down
        lamps.append(lo)

    make_sticker(root)
    return root, fans, gears, flaps, lamps, (strobe_m, beacon_m, lens_m)


def make_sticker(root):
    """A navy vinyl sticker with a white contour edge and the owner's details."""
    edge = material("Sticker contour", (0.92, 0.92, 0.9), 0.0, 0.3, coat=1.0)
    face = material("Sticker vinyl", (0.012, 0.03, 0.075), 0.0, 0.32, coat=1.0)
    gold = material("Sticker gold", (0.95, 0.66, 0.22), 1.0, 0.25)
    letters = material("Sticker letters", (0.97, 0.97, 0.95), 0.0, 0.35, coat=0.6)
    phone = material("Sticker phone", (0.98, 0.74, 0.32), 0.6, 0.3, coat=0.6)
    cx, cz, hw, hh = -4.30, 0.12, 2.10, 0.70
    fuselage = bpy.data.objects["Fuselage"]
    for side in (-1, 1):
        surface_patch(f"Sticker edge {side}", cx, cz, hw + 0.045, hh + 0.045, 0.22, side, 0.006, edge, root)
        surface_patch(f"Sticker {side}", cx, cz, hw, hh, 0.18, side, 0.010, face, root)
        for k, z in enumerate((cz + hh - 0.11, cz - hh + 0.11)):
            surface_patch(f"Sticker line {side}.{k}", cx, z, hw - 0.18, 0.012, 0.006, side, 0.013, gold, root, 64, 2)
        for txt, size, z, mat in ((STICKER_WEBSITE, 0.44, cz + 0.14, letters),
                                  (STICKER_PHONE, 0.32, cz - 0.33, phone)):
            curve = bpy.data.curves.new(f"Sticker text {side} {txt}", "FONT")
            curve.body = txt
            curve.align_x = "CENTER"
            curve.align_y = "CENTER"
            curve.size = size
            curve.extrude = 0.002
            curve.resolution_u = 6
            curve.materials.append(mat)
            obj = bpy.data.objects.new(curve.name, curve)
            bpy.context.scene.collection.objects.link(obj)
            obj.parent = root
            p = hull_side(cx, z, side, 0.03)
            obj.location = p
            obj.rotation_euler = (math.pi / 2, 0, 0 if side < 0 else math.pi)
            sw = obj.modifiers.new("Hug the fuselage", "SHRINKWRAP")
            sw.target = fuselage
            sw.wrap_method = "NEAREST_SURFACEPOINT"
            sw.offset = 0.016


# ================================================================ world
def facade_material():
    mat = bpy.data.materials.new("Facade")
    mat.use_nodes = True
    t = mat.node_tree
    bsdf = t.nodes.get("Principled BSDF")
    geo = nd(t, "ShaderNodeNewGeometry")
    sn = nd(t, "ShaderNodeSeparateXYZ")
    t.links.new(geo.outputs["Normal"], sn.inputs[0])
    sp = nd(t, "ShaderNodeSeparateXYZ")
    t.links.new(geo.outputs["Position"], sp.inputs[0])
    tan = nd(t, "ShaderNodeVectorMath", operation="CROSS_PRODUCT")
    t.links.new(geo.outputs["Normal"], tan.inputs[0])
    tan.inputs[1].default_value = (0, 0, 1)
    nrm = nd(t, "ShaderNodeVectorMath", operation="NORMALIZE")
    t.links.new(tan.outputs[0], nrm.inputs[0])
    along = nd(t, "ShaderNodeVectorMath", operation="DOT_PRODUCT")
    t.links.new(nrm.outputs[0], along.inputs[0])
    t.links.new(geo.outputs["Position"], along.inputs[1])
    wall = mth(t, "LESS_THAN", mth(t, "ABSOLUTE", sn.outputs["Z"]), 0.35)
    v = mth(t, "DIVIDE", sp.outputs["Z"], 3.1)
    u = mth(t, "DIVIDE", along.outputs["Value"], 2.9)
    fv, fu = mth(t, "FRACT", v), mth(t, "FRACT", u)
    win = mth(t, "MULTIPLY",
              mth(t, "MULTIPLY", mth(t, "GREATER_THAN", fv, 0.34), mth(t, "LESS_THAN", fv, 0.76)),
              mth(t, "MULTIPLY", mth(t, "GREATER_THAN", fu, 0.24), mth(t, "LESS_THAN", fu, 0.74)))
    win = mth(t, "MULTIPLY", win, mth(t, "MULTIPLY", wall, mth(t, "GREATER_THAN", sp.outputs["Z"], 2.2)))
    cell = nd(t, "ShaderNodeCombineXYZ")
    t.links.new(mth(t, "FLOOR", u), cell.inputs[0])
    t.links.new(mth(t, "FLOOR", v), cell.inputs[1])
    t.links.new(mth(t, "FLOOR", mth(t, "DIVIDE", sp.outputs["X"], 37.0)), cell.inputs[2])
    noise = nd(t, "ShaderNodeTexWhiteNoise", noise_dimensions="3D")
    t.links.new(cell.outputs[0], noise.inputs["Vector"])
    lit = mth(t, "MULTIPLY", win, mth(t, "GREATER_THAN", noise.outputs["Value"], 0.72))
    warm = nd(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(noise.outputs["Color"], warm.inputs["Factor"])
    warm.inputs["A"].default_value = (1.0, 0.52, 0.20, 1)
    warm.inputs["B"].default_value = (1.0, 0.84, 0.62, 1)
    t.links.new(warm.outputs["Result"], bsdf.inputs["Emission Color"])
    t.links.new(mth(t, "MULTIPLY", lit, mth(t, "ADD", mth(t, "MULTIPLY", noise.outputs["Value"], 2.5), 0.5)),
                bsdf.inputs["Emission Strength"])
    tone = nd(t, "ShaderNodeTexNoise")
    tone.inputs["Scale"].default_value = 0.03
    t.links.new(geo.outputs["Position"], tone.inputs["Vector"])
    ramp = nd(t, "ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.16, 0.15, 0.13, 1)
    ramp.color_ramp.elements[1].color = (0.46, 0.42, 0.36, 1)
    t.links.new(tone.outputs["Fac"], ramp.inputs[0])
    mix = nd(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(win, mix.inputs["Factor"])
    t.links.new(ramp.outputs["Color"], mix.inputs["A"])
    mix.inputs["B"].default_value = (0.02, 0.025, 0.03, 1)
    t.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    t.links.new(mth(t, "SUBTRACT", 0.9, mth(t, "MULTIPLY", win, 0.8)), bsdf.inputs["Roughness"])
    return mat


def roof_material():
    mat = material("Roofs", (0.22, 0.21, 0.19), roughness=0.92)
    t = mat.node_tree
    n = nd(t, "ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = 0.09
    geo = nd(t, "ShaderNodeNewGeometry")
    t.links.new(geo.outputs["Position"], n.inputs["Vector"])
    r = nd(t, "ShaderNodeValToRGB")
    r.color_ramp.elements[0].color = (0.12, 0.115, 0.11, 1)
    r.color_ramp.elements[1].color = (0.42, 0.39, 0.34, 1)
    t.links.new(n.outputs["Fac"], r.inputs[0])
    t.links.new(r.outputs["Color"], t.nodes.get("Principled BSDF").inputs["Base Color"])
    return mat


def road_material(name, glow):
    mat = material(name, (0.035, 0.035, 0.037), roughness=0.75)
    t = mat.node_tree
    bsdf = t.nodes.get("Principled BSDF")
    uv = nd(t, "ShaderNodeUVMap")
    sp = nd(t, "ShaderNodeSeparateXYZ")
    t.links.new(uv.outputs["UV"], sp.inputs[0])
    side = mth(t, "GREATER_THAN", sp.outputs["Y"], 0.5)
    stripe = mth(t, "FRACT", mth(t, "ADD", mth(t, "DIVIDE", sp.outputs["X"], 26.0), mth(t, "MULTIPLY", side, 0.37)))
    lane = mth(t, "ABSOLUTE", mth(t, "SUBTRACT", mth(t, "ABSOLUTE", mth(t, "SUBTRACT", sp.outputs["Y"], 0.5)), 0.24))
    car = mth(t, "MULTIPLY", mth(t, "LESS_THAN", stripe, 0.05), mth(t, "LESS_THAN", lane, 0.06))
    edge = mth(t, "POWER", mth(t, "MULTIPLY", mth(t, "ABSOLUTE", mth(t, "SUBTRACT", sp.outputs["Y"], 0.5)), 2.0), 3.0)
    col = nd(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(side, col.inputs["Factor"])
    col.inputs["A"].default_value = (1.0, 0.92, 0.75, 1)
    col.inputs["B"].default_value = (1.0, 0.12, 0.05, 1)
    amb = nd(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(car, amb.inputs["Factor"])
    amb.inputs["A"].default_value = (1.0, 0.45, 0.12, 1)
    t.links.new(col.outputs["Result"], amb.inputs["B"])
    t.links.new(amb.outputs["Result"], bsdf.inputs["Emission Color"])
    t.links.new(mth(t, "ADD", mth(t, "MULTIPLY", edge, glow * 0.45), mth(t, "MULTIPLY", car, glow * 2.0)),
                bsdf.inputs["Emission Strength"])
    return mat


def ground_material():
    """Dusty Karachi ground; far away it turns into a carpet of city lights."""
    mat = material("Land", (0.09, 0.08, 0.065), roughness=0.95)
    t = mat.node_tree
    bsdf = t.nodes.get("Principled BSDF")
    geo = nd(t, "ShaderNodeNewGeometry")
    n = nd(t, "ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = 0.002
    n.inputs["Detail"].default_value = 8
    t.links.new(geo.outputs["Position"], n.inputs["Vector"])
    r = nd(t, "ShaderNodeValToRGB")
    r.color_ramp.elements[0].color = (0.025, 0.025, 0.024, 1)
    r.color_ramp.elements[1].color = (0.11, 0.10, 0.085, 1)
    t.links.new(n.outputs["Fac"], r.inputs[0])
    t.links.new(r.outputs["Color"], bsdf.inputs["Base Color"])
    vor = nd(t, "ShaderNodeTexVoronoi")
    vor.inputs["Scale"].default_value = 0.05
    t.links.new(geo.outputs["Position"], vor.inputs["Vector"])
    dots = mth(t, "LESS_THAN", vor.outputs["Distance"], 0.09)
    dense = nd(t, "ShaderNodeTexNoise")
    dense.inputs["Scale"].default_value = 0.0006
    t.links.new(geo.outputs["Position"], dense.inputs["Vector"])
    mask = mth(t, "GREATER_THAN", dense.outputs["Fac"], 0.36)
    t.links.new(mth(t, "MULTIPLY", mth(t, "MULTIPLY", dots, mask), 5.0), bsdf.inputs["Emission Strength"])
    bsdf.inputs["Emission Color"].default_value = (1.0, 0.62, 0.3, 1)
    return mat


def sea_material():
    mat = material("Arabian Sea", (0.01, 0.06, 0.075), roughness=0.04)
    t = mat.node_tree
    bsdf = t.nodes.get("Principled BSDF")
    bsdf.inputs["Specular IOR Level"].default_value = 0.6
    geo = nd(t, "ShaderNodeNewGeometry")
    wave = nd(t, "ShaderNodeTexWave", wave_type="BANDS", bands_direction="DIAGONAL")
    wave.inputs["Scale"].default_value = 0.012
    wave.inputs["Distortion"].default_value = 6
    wave.inputs["Detail"].default_value = 6
    t.links.new(geo.outputs["Position"], wave.inputs["Vector"])
    fine = nd(t, "ShaderNodeTexNoise")
    fine.inputs["Scale"].default_value = 0.4
    fine.inputs["Detail"].default_value = 8
    t.links.new(geo.outputs["Position"], fine.inputs["Vector"])
    h = mth(t, "ADD", mth(t, "MULTIPLY", wave.outputs["Fac"], 0.6), fine.outputs["Fac"])
    bump = nd(t, "ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.6
    bump.inputs["Distance"].default_value = 0.5
    t.links.new(h, bump.inputs["Height"])
    t.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def building_height(b, rnd):
    h = b.get("h")
    if h and h > 2:
        return float(h)
    f = rnd.choice((2, 3, 3, 4, 4, 5, 5, 6, 7, 8))
    if rnd.random() < 0.04:
        f = rnd.randint(10, 20)
    return f * 3.1 + rnd.uniform(-0.5, 0.8)


def ring_area(pts):
    return 0.5 * sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))


ROAD_HALF = {"highway": 8.0, "major_road": 5.5, "minor_road": 3.25}


def in_airfield(x, y):
    p = Vector((x, y, 0)) - (T25 + RWY_DIR * 1700)
    along = abs(p.dot(RWY_DIR))
    across = abs(p.dot(RWY_LEFT))
    return along < 2900 and across < 700


def fill_gaps(buildings, roads, zones, keep_clear, cell=4.0):
    rnd = random.Random(11)
    taken = set()

    def mark(x0, y0, x1, y1):
        for i in range(int(math.floor(x0 / cell)), int(math.floor(x1 / cell)) + 1):
            for j in range(int(math.floor(y0 / cell)), int(math.floor(y1 / cell)) + 1):
                taken.add((i, j))

    for b in buildings:
        xs = [p[0] for p in b["p"]]
        ys = [p[1] for p in b["p"]]
        mark(min(xs), min(ys), max(xs), max(ys))
    for r in roads:
        half = ROAD_HALF[r["k"]] + 1.5
        for (x0, y0), (x1, y1) in zip(r["l"], r["l"][1:]):
            n = max(1, int(math.hypot(x1 - x0, y1 - y0) / (cell * 0.7)))
            for k in range(n + 1):
                x, y = x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n
                mark(x - half, y - half, x + half, y + half)

    def in_zones(x, y):
        return any((x - zx) ** 2 + (y - zy) ** 2 < zr * zr for zx, zy, zr in zones)

    added = []
    for r in roads:
        half = ROAD_HALF[r["k"]]
        for (x0, y0), (x1, y1) in zip(r["l"], r["l"][1:]):
            seg = math.hypot(x1 - x0, y1 - y0)
            if seg < 8:
                continue
            dx, dy = (x1 - x0) / seg, (y1 - y0) / seg
            nx, ny = -dy, dx
            for side, row in ((-1, 0), (1, 0), (-1, 1), (1, 1), (-1, 2), (1, 2)):
                pos = rnd.uniform(0, 4)
                while pos < seg - 6:
                    front, depth, gap = rnd.uniform(9, 17), rnd.uniform(11, 17), rnd.uniform(0.6, 2.5)
                    if pos + front > seg:
                        break
                    off = half + 2.5 + row * 19.0
                    cx, cy = x0 + dx * pos, y0 + dy * pos
                    cs = [(cx + dx * a + side * nx * d, cy + dy * a + side * ny * d)
                          for a, d in ((0, off), (front, off), (front, off + depth), (0, off + depth))]
                    mx, my = sum(c[0] for c in cs) / 4, sum(c[1] for c in cs) / 4
                    if (mx * mx + my * my > keep_clear ** 2 and in_zones(mx, my)
                            and not in_airfield(mx, my) and rnd.random() > 0.06):
                        xs, ys = [c[0] for c in cs], [c[1] for c in cs]
                        cells = []
                        ok = True
                        for i in range(int(math.floor(min(xs) / cell)), int(math.floor(max(xs) / cell)) + 1):
                            for j in range(int(math.floor(min(ys) / cell)), int(math.floor(max(ys) / cell)) + 1):
                                if (i, j) in taken:
                                    ok = False
                                    break
                                cells.append((i, j))
                            if not ok:
                                break
                        if ok:
                            taken.update(cells)
                            added.append({"p": [list(c) for c in cs]})
                    pos += front + gap
    print(f"Filled streets with {len(added)} buildings")
    return added


def make_city(data, keep_clear):
    rnd = random.Random(7)
    zones = [tuple(v) for v in data.get("zones", {}).values()]
    blds = list(data["buildings"])
    extra = fill_gaps(blds, data["roads"], zones, keep_clear) if zones else []
    verts, faces, ids = [], [], []
    for b in blds + extra:
        pts = [tuple(p) for p in b["p"]]
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        if cx * cx + cy * cy < keep_clear ** 2:
            continue
        if ring_area(pts) < 0:
            pts.reverse()
        h = building_height(b, rnd)
        base = float(b.get("mh") or 0.0)
        n, first = len(pts), len(verts)
        verts.extend((x, y, base) for x, y in pts)
        verts.extend((x, y, h) for x, y in pts)
        faces.append(tuple(range(first + n, first + 2 * n)))
        ids.append(1)
        for i in range(n):
            j = (i + 1) % n
            faces.append((first + i, first + j, first + n + j, first + n + i))
            ids.append(0)
    city = mesh_object("Buildings (OpenStreetMap + street fill)", verts, faces, [facade_material(), roof_material()], ids)
    make_roads(data["roads"])
    return city


def make_roads(roads):
    widths = {"highway": 16.0, "major_road": 11.0, "minor_road": 6.5}
    glow = {"highway": 2.0, "major_road": 1.4, "minor_road": 0.0}
    order = list(widths)
    mats = [road_material(f"Road {k}", glow[k]) for k in order]
    verts, faces, ids, uvs = [], [], [], []
    for r in roads:
        k = r["k"]
        if any(in_airfield(x, y) for x, y in r["l"][:1]):
            continue
        pts = [Vector((x, y, 0)) for x, y in r["l"]]
        z = {"highway": 0.09, "major_road": 0.07, "minor_road": 0.05}[k]
        dist, first = 0.0, len(verts)
        for i, p in enumerate(pts):
            if i:
                dist += (p - pts[i - 1]).length
            d = pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]
            d = d.normalized() if d.length > 1e-6 else Vector((1, 0, 0))
            nv = Vector((-d.y, d.x, 0)) * (widths[k] / 2)
            verts += [(p.x + nv.x, p.y + nv.y, z), (p.x - nv.x, p.y - nv.y, z)]
            uvs += [(dist, 0.0), (dist, 1.0)]
        for i in range(len(pts) - 1):
            a = first + 2 * i
            faces.append((a, a + 1, a + 3, a + 2))
            ids.append(order.index(k))
    if faces:
        obj = mesh_object("Roads", verts, faces, mats, ids, uvs=uvs)
        for p in obj.data.polygons:
            if p.normal.z < 0:
                p.flip()


def make_ground_and_sea(data):
    s = 120000
    mesh_object("Land", [(-s, -s, 0), (s, -s, 0), (s, s, 0), (-s, s, 0)], [(0, 1, 2, 3)], [ground_material()])
    sea = sea_material()
    water = data.get("water") or []
    if water:
        verts, faces = [], []
        for poly in water:
            pts = list(poly)
            if ring_area(pts) < 0:
                pts.reverse()
            first = len(verts)
            verts += [(x, y, 0.12) for x, y in pts]
            faces.append(tuple(range(first, first + len(pts))))
        mesh_object("Sea (OpenStreetMap)", verts, faces, [sea])
    # beyond the mapped area the open sea continues to the south and west
    far = [(-s, -s, 0.1), (s, -s, 0.1), (s, -26000, 0.1), (-s, -26000, 0.1)]
    mesh_object("Open sea", far, [(0, 1, 2, 3)], [sea])


def make_monument(scale=3.2):
    stone = material("Marble", (.82, .81, .77), roughness=.3)
    shadow = material("Doorway", (.03, .06, .08), roughness=.5)
    warm = material("Monument lights", (1, .55, .2), glow=6)
    lawn = material("Lawn", (.05, .09, .035), roughness=.95)
    root = bpy.data.objects.new("Monument", None)
    bpy.context.scene.collection.objects.link(root)
    root.scale = (scale,) * 3
    box("Park", (0, 0, .02), (150, 150, .04), lawn, root)
    for st in range(7):
        i = st * .39
        box(f"Stair {st}", (0, 0, .085 + .165 * st), (34 - 2 * i, 27 - 2 * i, .17), stone, root)
    box("Platform", (0, 0, 1.15), (29.2, 22.3, .29), stone, root)
    box("Podium", (0, 0, 1.74), (23, 18, 1.1), stone, root)
    box("Walls", (0, 0, 6.05), (15, 15, 8.1), stone, root)
    sphere("Dome", (0, 0, 10.4), (6.6, 6.6, 5.4), stone, root, 64)
    sphere("Finial", (0, 0, 16.1), (.12, .12, .5), warm, root, 12)
    for sd in range(4):
        rot = Matrix.Rotation(sd * math.pi / 2, 3, "Z")
        arch = [Vector((-2.35, -7.512, 2.28)), Vector((2.35, -7.512, 2.28))]
        arch += [Vector((2.35 * math.cos(k * math.pi / 24), -7.512, 6.65 + 2.65 * math.sin(k * math.pi / 24)))
                 for k in range(25)]
        mesh_object(f"Arch {sd}", [rot @ p for p in arch], [tuple(range(len(arch)))], [shadow], parent=root)
        d = box(f"Door {sd}", (0, 0, 0), (2.15, .04, 2.8), warm, root)
        d.rotation_euler.z = sd * math.pi / 2
        d.location = rot @ Vector((0, -7.54, 3.7))
    for i, (x, y) in enumerate(((-22, -22), (22, -22), (22, 22), (-22, 22))):
        l = bpy.data.lights.new(f"Floodlight {i}", "SPOT")
        l.energy, l.color, l.spot_size = 60000, (1, .78, .55), math.radians(55)
        o = bpy.data.objects.new(l.name, l)
        bpy.context.scene.collection.objects.link(o)
        o.location = (x * scale, y * scale, 2)
        o.rotation_euler = (Vector((0, 0, 14 * scale)) - o.location).to_track_quat("-Z", "Y").to_euler()


# ---------------------------------------------------------------- airport
def runway_material():
    mat = material("Runway", (0.16, 0.16, 0.155), roughness=0.85)
    t = mat.node_tree
    bsdf = t.nodes.get("Principled BSDF")
    uv = nd(t, "ShaderNodeUVMap")
    sp = nd(t, "ShaderNodeSeparateXYZ")
    t.links.new(uv.outputs["UV"], sp.inputs[0])
    u, v = sp.outputs["X"], sp.outputs["Y"]          # u: metres from this end, v: -23..23 m across
    av = mth(t, "ABSOLUTE", v)
    edge = mth(t, "MULTIPLY", mth(t, "GREATER_THAN", av, 21.2), mth(t, "LESS_THAN", av, 22.1))
    centre = mth(t, "MULTIPLY", mth(t, "LESS_THAN", av, 0.45),
                 mth(t, "LESS_THAN", mth(t, "FRACT", mth(t, "DIVIDE", u, 50.0)), 0.6))
    # threshold piano keys and aiming point for both ends: fold u to distance from nearest end
    length = nd(t, "ShaderNodeAttribute", attribute_name='["rwy_len"]', attribute_type="OBJECT")
    d_end = mth(t, "MINIMUM", u, mth(t, "SUBTRACT", length.outputs["Fac"], u))
    keys = mth(t, "MULTIPLY",
               mth(t, "MULTIPLY", mth(t, "GREATER_THAN", d_end, 6.0), mth(t, "LESS_THAN", d_end, 36.0)),
               mth(t, "MULTIPLY", mth(t, "LESS_THAN", mth(t, "FRACT", mth(t, "DIVIDE", mth(t, "ADD", av, 0.9), 2.6)), 0.65),
                   mth(t, "GREATER_THAN", av, 1.6)))
    keys = mth(t, "MULTIPLY", keys, mth(t, "LESS_THAN", av, 19.0))
    aim = mth(t, "MULTIPLY",
              mth(t, "MULTIPLY", mth(t, "GREATER_THAN", d_end, 400.0), mth(t, "LESS_THAN", d_end, 460.0)),
              mth(t, "MULTIPLY", mth(t, "GREATER_THAN", av, 6.0), mth(t, "LESS_THAN", av, 16.0)))
    tdz = mth(t, "MULTIPLY",
              mth(t, "MULTIPLY", mth(t, "LESS_THAN", d_end, 900.0), mth(t, "GREATER_THAN", d_end, 150.0)),
              mth(t, "MULTIPLY", mth(t, "LESS_THAN", mth(t, "FRACT", mth(t, "DIVIDE", d_end, 150.0)), 0.15),
                  mth(t, "MULTIPLY", mth(t, "GREATER_THAN", av, 3.5), mth(t, "LESS_THAN", av, 9.5))))
    paint = mth(t, "MINIMUM", mth(t, "ADD", mth(t, "ADD", edge, centre), mth(t, "ADD", mth(t, "ADD", keys, aim), tdz)), 1.0)
    rubber = nd(t, "ShaderNodeTexNoise")
    rubber.inputs["Scale"].default_value = 0.08
    rubber.inputs["Detail"].default_value = 6
    t.links.new(uv.outputs["UV"], rubber.inputs["Vector"])
    marks = mth(t, "MULTIPLY",
                mth(t, "MULTIPLY", mth(t, "GREATER_THAN", d_end, 250.0), mth(t, "LESS_THAN", d_end, 1100.0)),
                mth(t, "MULTIPLY", mth(t, "LESS_THAN", av, 8.0), rubber.outputs["Fac"]))
    base = nd(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(mth(t, "MULTIPLY", marks, 0.9), base.inputs["Factor"])
    base.inputs["A"].default_value = (0.20, 0.20, 0.19, 1)
    base.inputs["B"].default_value = (0.04, 0.04, 0.04, 1)
    col = nd(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(paint, col.inputs["Factor"])
    t.links.new(base.outputs["Result"], col.inputs["A"])
    col.inputs["B"].default_value = (0.85, 0.85, 0.82, 1)
    t.links.new(col.outputs["Result"], bsdf.inputs["Base Color"])
    return mat


def light_points(points, size, mat_index, verts, faces, ids):
    for p in points:
        add_box(verts, faces, ids, (p.x, p.y, 0.35), (size, size, 0.5), mat_index)


def make_airport():
    rmat = runway_material()
    lights = [material("Edge white", (1, .93, .8), glow=40), material("Threshold green", (.1, 1, .3), glow=40),
              material("End red", (1, .06, .03), glow=40), material("Edge yellow", (1, .75, .2), glow=40),
              material("Taxi blue", (.1, .3, 1), glow=30), material("Approach white", (1, .97, .9), glow=55)]
    strobe = material("Approach flasher", (1, 1, 1), glow=0)
    apron = material("Apron concrete", (0.25, 0.25, 0.24), roughness=0.85)
    verts, faces, ids = [], [], []
    for name, (a, b, width) in RWY.items():
        d = (b - a)
        length = d.length
        d.normalize()
        left = Vector((-d.y, d.x, 0))
        p = [a + left * width / 2, a - left * width / 2, b - left * width / 2, b + left * width / 2]
        uv = [(0, width / 2), (0, -width / 2), (length, -width / 2), (length, width / 2)]
        ob = mesh_object(f"Runway {name}", [(q.x, q.y, 0.15) for q in p], [(0, 1, 2, 3)], [rmat],
                         uvs=dict(enumerate(uv)))
        ob["rwy_len"] = length
        # shoulders
        for s in (-1, 1):
            q = [a + left * s * (width / 2), a + left * s * (width / 2 + 7.5),
                 b + left * s * (width / 2 + 7.5), b + left * s * (width / 2)]
            f = (0, 1, 2, 3) if s > 0 else (3, 2, 1, 0)
            mesh_object(f"Shoulder {name} {s}", [(v.x, v.y, 0.14) for v in q], [f], [apron])
        # runway lights
        n = int(length // 60)
        for k in range(n + 1):
            u = k * length / n
            for s in (-1, 1):
                pt = a + d * u + left * s * (width / 2 + 1.5)
                light_points([pt], 0.55, 3 if u > length - 600 else 0, verts, faces, ids)
        for k in range(int(length // 15) + 1):
            u = k * 15.0
            rem = length - u
            m = 2 if rem < 300 else (2 if rem < 900 and k % 2 else 0)
            light_points([a + d * u], 0.35, m, verts, faces, ids)
        for s in range(-11, 12):
            light_points([a + left * s * 2.1 - d * 1.5], 0.5, 1, verts, faces, ids)
            light_points([b + left * s * 2.1 + d * 1.5], 0.5, 2, verts, faces, ids)
        if name == "25L":
            for k in range(1, 31):                               # 900 m approach lighting
                c = a - d * (30.0 * k)
                for s in range(-2, 3):
                    light_points([c + left * s * 1.1], 0.5, 5, verts, faces, ids)
                if k == 10:
                    for s in range(-15, 16):
                        light_points([c + left * s * 1.1], 0.5, 5, verts, faces, ids)
            for k in range(4):                                  # PAPI: two white, two red
                light_points([a + d * 400 + left * (width / 2 + 15 + k * 9)], 0.9, 0 if k >= 2 else 2,
                             verts, faces, ids)
            # parallel taxiway with blue edges
            for s in (1,):
                for k in range(int(length // 40)):
                    c = a + d * (k * 40) - left * 190
                    light_points([c + left * 12, c - left * 12], 0.4, 4, verts, faces, ids)
            tw = [a - left * 178, a - left * 202, b - left * 202, b - left * 178]
            mesh_object("Taxiway", [(v.x, v.y, 0.13) for v in tw], [(3, 2, 1, 0)], [apron])
    mesh_object("Airfield lights", verts, faces, lights, ids)
    make_airport_buildings()
    # sequenced flashers on the approach lights
    fl_v, fl_f, fl_i = [], [], []
    a, b, _ = RWY["25L"]
    d = (b - a).normalized()
    for k in range(10, 31):
        add_box(fl_v, fl_f, fl_i, tuple(a - d * (30.0 * k) + Vector((0, 0, 0.6))), (0.6, 0.6, 0.6))
    flashers = mesh_object("Approach flashers", fl_v, fl_f, [strobe], fl_i)
    return strobe


def make_airport_buildings():
    """Terminal side of the field (north of the runways): tower, hangars, apron and flood lights."""
    facade = bpy.data.materials.get("Facade") or facade_material()
    metal = material("Hangar cladding", (0.55, 0.56, 0.57), 0.6, 0.45)
    glass = material("Tower cab glass", (0.6, 0.8, 0.9), glow=3.0)
    lamp = material("Apron flood", (1, .85, .6), glow=60)
    apron = bpy.data.materials.get("Apron concrete")
    a, b, _ = RWY["25R"]
    d = (b - a).normalized()
    left = Vector((-d.y, d.x, 0))      # north of the field
    centre = a + (b - a) * 0.5
    ap = [centre - d * 1300 + left * 260, centre + d * 900 + left * 260,
          centre + d * 900 + left * 520, centre - d * 1300 + left * 520]
    mesh_object("Apron", [(v.x, v.y, 0.13) for v in ap], [(0, 1, 2, 3)], [apron])
    yaw = math.atan2(d.y, d.x)
    v, f, i = [], [], []
    for k in range(6):                                   # hangars
        c = centre - d * (1100 - k * 120) + left * 610
        add_box(v, f, i, (c.x, c.y, 11), (70, 55, 22))
    mesh_object("Hangars", v, f, [metal], i)
    tc = centre + d * 300 + left * 600
    shaft = cylinder("Control tower", 5.0, 48, facade, None, 24)
    shaft.location = (tc.x, tc.y, 24)
    cab = cylinder("Tower cab", 8.5, 6, glass, None, 24)
    cab.location = (tc.x, tc.y, 51)
    roof = cylinder("Tower roof", 9.5, 1.2, metal, None, 24)
    roof.location = (tc.x, tc.y, 54.6)
    v, f, i = [], [], []
    for k in range(12):                                  # apron flood-light masts
        c = centre - d * (1250 - k * 190) + left * 270
        add_box(v, f, i, (c.x, c.y, 15), (0.5, 0.5, 30), 0)
        add_box(v, f, i, (c.x, c.y, 30.4), (3.0, 1.2, 0.8), 1)
    mesh_object("Apron masts", v, f, [metal, lamp], i)


# ---------------------------------------------------------------- sky, clouds, smoke
def make_sky(scene):
    world = bpy.data.worlds.new("Karachi dusk")
    scene.world = world
    world.use_nodes = True
    t = world.node_tree
    sky = t.nodes.new("ShaderNodeTexSky")
    sky.name = "Sky"
    sky.sky_type = "NISHITA"
    sky.sun_disc = True
    sky.sun_size = math.radians(1.0)
    sky.sun_intensity = 0.55
    sky.sun_rotation = SUN_ROT
    sky.altitude = 200
    sky.air_density = 1.0
    sky.dust_density = 1.4
    bg = t.nodes.get("Background")
    bg.inputs["Strength"].default_value = 0.30
    t.links.new(sky.outputs["Color"], bg.inputs["Color"])
    world.cycles.sample_map_resolution = 1024
    return sky


def make_clouds():
    """Smoke-like cumulus: billowing Worley shapes, eroded by noise, lit by the low sun."""
    mat = bpy.data.materials.new("Cumulus")
    mat.use_nodes = True
    t = mat.node_tree
    out = t.nodes.get("Material Output")
    t.nodes.remove(t.nodes.get("Principled BSDF"))
    vol = t.nodes.new("ShaderNodeVolumePrincipled")
    vol.inputs["Color"].default_value = (1, 0.97, 0.94, 1)
    vol.inputs["Anisotropy"].default_value = 0.6
    t.links.new(vol.outputs[0], out.inputs["Volume"])
    tc = nd(t, "ShaderNodeTexCoord")
    sp = nd(t, "ShaderNodeSeparateXYZ")
    t.links.new(tc.outputs["Object"], sp.inputs[0])
    # coverage map decides where clouds grow and how tall
    cov = nd(t, "ShaderNodeTexNoise")
    cov.inputs["Scale"].default_value = 0.0007
    cov.inputs["Detail"].default_value = 2
    t.links.new(tc.outputs["Object"], cov.inputs["Vector"])
    covr = nd(t, "ShaderNodeMapRange", interpolation_type="SMOOTHSTEP")
    covr.inputs["From Min"].default_value = 0.36
    covr.inputs["From Max"].default_value = 0.56
    t.links.new(cov.outputs["Fac"], covr.inputs["Value"])
    # billows: inverted Worley at two sizes
    w1 = nd(t, "ShaderNodeTexVoronoi")
    w1.inputs["Scale"].default_value = 0.0026
    t.links.new(tc.outputs["Object"], w1.inputs["Vector"])
    w2 = nd(t, "ShaderNodeTexVoronoi")
    w2.inputs["Scale"].default_value = 0.009
    t.links.new(tc.outputs["Object"], w2.inputs["Vector"])
    billow = mth(t, "ADD", mth(t, "MULTIPLY", mth(t, "SUBTRACT", 1.0, w1.outputs["Distance"]), 0.65),
                 mth(t, "MULTIPLY", mth(t, "SUBTRACT", 1.0, w2.outputs["Distance"]), 0.35))
    ero = nd(t, "ShaderNodeTexNoise")
    ero.inputs["Scale"].default_value = 0.02
    ero.inputs["Detail"].default_value = 6
    ero.inputs["Roughness"].default_value = 0.65
    t.links.new(tc.outputs["Object"], ero.inputs["Vector"])
    h = mth(t, "DIVIDE", mth(t, "SUBTRACT", sp.outputs["Z"], CLOUD_BASE), CLOUD_TOP - CLOUD_BASE)
    top = mth(t, "MULTIPLY", covr.outputs["Result"], 1.05)                       # local cloud-top height 0..1
    shape = mth(t, "SUBTRACT", mth(t, "ADD", mth(t, "MULTIPLY", billow, 0.9), mth(t, "MULTIPLY", top, 0.6)),
                mth(t, "MULTIPLY", h, 1.25))
    shape = mth(t, "SUBTRACT", shape, mth(t, "MULTIPLY", mth(t, "SUBTRACT", ero.outputs["Fac"], 0.5), 0.15))
    base = mth(t, "MULTIPLY", h, 14.0, clamp=True)
    dens = mth(t, "MULTIPLY", mth(t, "MULTIPLY", mth(t, "SUBTRACT", shape, 0.62), 2.5, clamp=True), base)
    dens = mth(t, "MULTIPLY", dens, covr.outputs["Result"])
    t.links.new(mth(t, "MULTIPLY", dens, 0.16), vol.inputs["Density"])
    mat.cycles.volume_step_rate = 2.0
    s = 12000
    c = CLOUD_CENTRE
    vs = [(c.x + x, c.y + y, z) for z in (CLOUD_BASE, CLOUD_TOP) for x, y in ((-s, -s), (s, -s), (s, s), (-s, s))]
    fs = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return mesh_object("Cloud layer", vs, fs, [mat])


def make_streaks():
    """Glowing vapour droplets along the opening shot's path; motion blur turns them into streaks."""
    mat = material("Vapour streak", (1.0, 0.85, 0.7), glow=25.0)
    rnd = random.Random(5)
    v, f, i = [], [], []
    for k in range(140):
        u = rnd.random()
        r = rig("above", u, 6.0)
        m = r["rot"].to_matrix()
        off = Vector((rnd.uniform(-140, 40), rnd.uniform(-34, -14), rnd.uniform(-6, 6)))
        p = r["jet"] + m @ off
        add_box(v, f, i, tuple(p), (0.3, 0.3, 0.3))
    obj = mesh_object("Speed streaks", v, f, [mat], i)
    return obj


def cloud_layer_material(name, seed, threshold, glow):
    """A sea of soft cumulus painted on a plane: fractal noise for the shapes, a
    sun-side emboss for lit tops and blue shadowed flanks, see-through between clouds."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.blend_method = "BLEND"
    t = mat.node_tree
    out = t.nodes.get("Material Output")
    t.nodes.remove(t.nodes.get("Principled BSDF"))
    geo = nd(t, "ShaderNodeNewGeometry")
    shift = nd(t, "ShaderNodeVectorMath", operation="ADD")
    t.links.new(geo.outputs["Position"], shift.inputs[0])
    shift.inputs[1].default_value = tuple(SUN_XY * 45.0)

    def fbm(vec):
        n = nd(t, "ShaderNodeTexNoise", noise_dimensions="4D")
        n.inputs["W"].default_value = seed
        n.inputs["Scale"].default_value = 0.0019
        n.inputs["Detail"].default_value = 9
        n.inputs["Roughness"].default_value = 0.6
        t.links.new(vec, n.inputs["Vector"])
        return n.outputs["Fac"]

    here = fbm(geo.outputs["Position"])
    sunward = fbm(shift.outputs[0])
    shade = mth(t, "ADD", mth(t, "MULTIPLY", mth(t, "SUBTRACT", here, sunward), 9.0), 0.48, clamp=True)
    body = nd(t, "ShaderNodeMapRange", interpolation_type="SMOOTHSTEP")
    body.inputs["From Min"].default_value = threshold
    body.inputs["From Max"].default_value = threshold + 0.13
    t.links.new(here, body.inputs["Value"])
    lit = nd(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(shade, lit.inputs["Factor"])
    lit.inputs["A"].default_value = (0.16, 0.17, 0.30, 1)       # blue-violet shadow
    lit.inputs["B"].default_value = (1.00, 0.62, 0.47, 1)       # pink-peach sunlit tops
    under = nd(t, "ShaderNodeMix", data_type="RGBA")             # seen from below: grey-blue bases
    t.links.new(geo.outputs["Backfacing"], under.inputs["Factor"])
    t.links.new(lit.outputs["Result"], under.inputs["A"])
    under.inputs["B"].default_value = (0.20, 0.21, 0.30, 1)
    em = nd(t, "ShaderNodeEmission")
    t.links.new(under.outputs["Result"], em.inputs["Color"])
    em.inputs["Strength"].default_value = glow
    clear = nd(t, "ShaderNodeBsdfTransparent")
    mix = nd(t, "ShaderNodeMixShader")
    t.links.new(body.outputs["Result"], mix.inputs[0])
    t.links.new(clear.outputs[0], mix.inputs[1])
    t.links.new(em.outputs[0], mix.inputs[2])
    t.links.new(mix.outputs[0], out.inputs["Surface"])
    return mat


CLOUD_LAYERS = (1720.0, 1790.0, 1860.0)


def make_cloud_sea():
    layers = []
    s = 30000
    c = CLOUD_CENTRE
    for k, (z, seed, thr, glow) in enumerate(zip(CLOUD_LAYERS, (1.3, 7.9, 4.4), (0.46, 0.50, 0.55), (1.1, 1.25, 1.4))):
        mat = cloud_layer_material(f"Cloud sea {k}", seed, thr, glow)
        ob = mesh_object(f"Cloud sea {k}", [(c.x - s, c.y - s, z), (c.x + s, c.y - s, z),
                                            (c.x + s, c.y + s, z), (c.x - s, c.y + s, z)], [(0, 1, 2, 3)], [mat])
        ob.visible_shadow = False
        layers.append(ob)
    return layers


def make_tyre_smoke():
    mat = bpy.data.materials.new("Tyre smoke")
    mat.use_nodes = True
    t = mat.node_tree
    out = t.nodes.get("Material Output")
    t.nodes.remove(t.nodes.get("Principled BSDF"))
    vol = t.nodes.new("ShaderNodeVolumePrincipled")
    vol.inputs["Color"].default_value = (0.85, 0.84, 0.82, 1)
    t.links.new(vol.outputs[0], out.inputs["Volume"])
    tc = nd(t, "ShaderNodeTexCoord")
    n = nd(t, "ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = 3.0
    n.inputs["Detail"].default_value = 6
    t.links.new(tc.outputs["Object"], n.inputs["Vector"])
    g = nd(t, "ShaderNodeTexGradient", gradient_type="SPHERICAL")
    t.links.new(tc.outputs["Object"], g.inputs["Vector"])
    vl = nd(t, "ShaderNodeValue", name="Smoke density")
    vl.outputs[0].default_value = 0.0
    d = mth(t, "MULTIPLY", mth(t, "MULTIPLY", g.outputs["Fac"], mth(t, "SUBTRACT", n.outputs["Fac"], 0.25)), vl.outputs[0])
    t.links.new(mth(t, "MAXIMUM", d, 0.0), vol.inputs["Density"])
    puffs = []
    for i in range(2):
        p = sphere(f"Tyre smoke {i}", (0, 0, -100), (1, 1, 1), mat, None, 16)
        puffs.append(p)
    return puffs, vl


# ================================================================ choreography
def hdg(yaw):
    return Vector((math.cos(yaw), math.sin(yaw), 0))


def rig(name, u, secs):
    """Jet position/attitude and camera for a shot at progress u (0..1).

    Returns dict(jet, rot, cam, target, up, lens, fstop, focus, gear, flap, lights, onground, reverse, smoke)."""
    t = u * secs
    sh = Vector((math.sin(t * 7.1) * .6 + math.sin(t * 13.3) * .3, math.sin(t * 5.3 + 1) * .5,
                 math.sin(t * 9.7 + 2) * .4))
    r = dict(gear=0.0, flap=0.0, lights=0.0, onground=False, reverse=0.0, smoke=None, fixed=False, up=None)
    if name == "above":
        yaw = SUN_HEADING + 0.25
        p = CLOUD_CENTRE + Vector((-1500, 800, 0)) + hdg(yaw) * 230 * t
        p.z = 1872 + 60 * smooth(u)
        rot = Euler((0.10 * math.sin(t * .7), -0.05 * (1 - u), yaw), "XYZ")
        cl, tl, lens, fs = Vector((-64 + 12 * u, -26, -3 + 3 * u)) + sh * .3, Vector((2, 0, 1)), 32, 2.8
    elif name == "sticker":
        yaw = math.pi / 2 + 0.05
        p = CLOUD_CENTRE + Vector((2500, -2000, 1905)) + hdg(yaw) * 230 * t
        rot = Euler((0.04 * math.sin(t * .9), -0.03, yaw), "XYZ")
        cl = Vector((-5.6 + 2.6 * smooth(u), -12.5, 0.8)) + sh * .03
        tl = Vector((-5.0 + 1.4 * smooth(u), 0, 0.1))
        lens, fs = 35, 2.8
    elif name == "engine":
        yaw = math.pi / 2 + 0.05
        p = CLOUD_CENTRE + Vector((2500, 800, CLOUD_TOP + 110)) + hdg(yaw) * 230 * t
        rot = Euler((0.03, -0.03, yaw), "XYZ")
        e = smooth(u)
        cl = Vector((-5.75, 2.72, 1.12)).lerp(Vector((-0.6, 9.0, 3.8)), e)
        tl = Vector((-7.15, 2.55, 0.95)).lerp(Vector((-6.0, 0.8, 0.6)), e)
        lens, fs = 30 - 12 * e, 2.8
        r["up"] = "jet"
    elif name == "descent":
        yaw = SUN_HEADING + 0.9
        p = CLOUD_CENTRE + Vector((0, 3500, 0)) + hdg(yaw) * 200 * t
        p.z = 1905 - 290 * u
        rot = Euler((0.05, 0.09, yaw), "XYZ")
        cl, tl, lens, fs = Vector((-58, 16, 10)) + sh * .3, Vector((12, 0, -5)), 36, 8.0
    elif name == "coast":
        yaw = SUN_HEADING - 0.35
        zc = ZONES.get("coast", (2141.0, -9653.0, 0.0))
        c = Vector((zc[0], zc[1], 0.0))
        p = c + hdg(yaw) * 150 * (t - secs / 2)
        p.z = 420
        rot = Euler((-0.28 * math.sin(u * math.pi), 0.0, yaw + 0.25 * u), "XYZ")
        cl, tl, lens, fs = Vector((-75, -50, 32)) + sh * .5, Vector((10, 0, -30)), 32, 11.0
    elif name == "city":
        yaw = math.radians(62)
        p = Vector((-420, -650, 300)) + hdg(yaw) * 150 * t
        rot = Euler((0.12 * math.sin(u * math.pi), 0, yaw), "XYZ")
        cl, tl, lens, fs = Vector((2, 0, 58 - 4 * u)) + sh * .1, Vector((2, 0, 0)), 28, 8.0
        r["up"] = "jet_forward"
    elif name == "mazar":
        yaw = math.radians(28)
        p = Vector((-10, -70, 115)) + hdg(yaw) * 120 * (t - secs / 2)
        rot = Euler((0.06, -0.04, yaw), "XYZ")
        cam = Vector((-40, -165, 8)) + sh * .08
        tgt = Vector((0, 0, 40)).lerp(p, 0.30 + 0.30 * u)
        r.update(jet=p, rot=rot, cam=cam, target=tgt, lens=22, fstop=11.0, fixed=True, flap=0.3)
        return r
    elif name == "approach":
        s = 2300 - 70 * t
        p = TOUCHDOWN - RWY_DIR * s
        p.z = GEAR_H + s * math.tan(GLIDE)
        rot = Euler((0.01 * math.sin(t * 1.3), -math.radians(2.0), RWY_HEADING), "XYZ")
        cl, tl, lens, fs = Vector((-62, -20, 11)) + sh * .25, Vector((60, 0, -8)), 34, 8.0
        r.update(gear=smooth(t / 3.0), flap=1.0, lights=smooth(t / 1.5))
    elif name == "touchdown":
        s = 210 - 66 * t
        p = TOUCHDOWN - RWY_DIR * s
        glide = max(0.0, s) * math.tan(GLIDE)
        flare = smooth(1 - s / 90.0) if s < 90 else 0.0
        alt = glide * (1 - flare) if s > 0 else 0.0
        p.z = GEAR_H + alt
        pitch = math.radians(2.0 + 3.5 * flare) if s > 0 else math.radians(5.5 * max(0, 1 + s / 70.0))
        rot = Euler((0, -pitch, RWY_HEADING), "XYZ")
        cam = TOUCHDOWN - RWY_DIR * 25 + RWY_LEFT * 85 + Vector((0, 0, 1.7)) + sh * .03
        r.update(jet=p, rot=rot, cam=cam, target=p + Vector((0, 0, 1.5)), lens=48, fstop=5.6, fixed=True,
                 gear=1.0, flap=1.0, lights=1.0, onground=s <= 0, smoke=-s / 66.0 if s <= 0 else None)
        return r
    else:  # rollout
        v0, a = 60.0, 6.0
        dist = v0 * t - 0.5 * a * t * t
        p = TOUCHDOWN + RWY_DIR * (240 + dist)
        p.z = GEAR_H
        rot = Euler((0, 0, RWY_HEADING), "XYZ")
        cam = p - RWY_DIR * (55 + 10 * u) + Vector((0, 0, 3.2)) + RWY_LEFT * 6 + sh * .04
        r.update(jet=p, rot=rot, cam=cam, target=p + RWY_DIR * 30 + Vector((0, 0, 2.5)), lens=40, fstop=5.6,
                 fixed=True, gear=1.0, flap=1.0, lights=1.0, onground=True, reverse=smooth(t / 0.8) * (1 - smooth((t - 3) / 1)))
        return r
    m = rot.to_matrix()
    up = None
    if r.get("up") == "jet":
        up = m @ Vector((0, 0, 1))
    elif r.get("up") == "jet_forward":
        up = m @ Vector((1, 0, 0))
    r.update(jet=p, rot=rot, cam=p + m @ cl, target=p + m @ tl, up=up, lens=lens, fstop=fs)
    return r


ZONES = {}


def animate(scene, jet, fans, gears, flaps, lamps, light_mats, strobe, clouds, sky, puffs, smoke_val):
    strobe_m, beacon_m, lens_m = light_mats
    frame, starts, path = 1, {}, []
    for name, secs, elev, throttle in SHOTS:
        n = round(secs * FPS)
        starts[name] = (frame, n)
        data = bpy.data.cameras.new(f"Cam {name}")
        data.clip_start, data.clip_end = 0.05, 140000
        data.sensor_fit, data.sensor_height = "VERTICAL", 36
        data.dof.use_dof = True
        cam = bpy.data.objects.new(f"Cam {name}", data)
        scene.collection.objects.link(cam)
        cam.rotation_mode = "QUATERNION"
        scene.timeline_markers.new(name, frame=frame).camera = cam
        sky.sun_elevation = math.radians(elev)
        sky.keyframe_insert("sun_elevation", frame=frame)
        for cl_obj in clouds:
            cl_obj.hide_render = name not in ("above", "sticker", "engine", "descent")
            cl_obj.keyframe_insert("hide_render", frame=frame)
        st_obj = bpy.data.objects.get("Speed streaks")
        if st_obj:
            st_obj.hide_render = name != "above"
            st_obj.keyframe_insert("hide_render", frame=frame)
        prev = None
        for i in range(n):
            u = i / max(1, n - 1)
            r = rig(name, u, secs)
            # motion-blur guard: key the jet half a frame outside the shot with extrapolated values
            for sub, uu in ((-0.45, -0.45 / max(1, n - 1)), (0.0, u)) if i == 0 else ((0.0, u),):
                rr = r if sub == 0.0 else rig(name, uu, secs)
                jet.location, jet.rotation_euler = rr["jet"], rr["rot"]
                jet.keyframe_insert("location", frame=frame + sub)
                jet.keyframe_insert("rotation_euler", frame=frame + sub)
            if i == n - 1:
                rr = rig(name, u + 0.45 / max(1, n - 1), secs)
                jet.location, jet.rotation_euler = rr["jet"], rr["rot"]
                jet.keyframe_insert("location", frame=frame + 0.45)
                jet.keyframe_insert("rotation_euler", frame=frame + 0.45)
                jet.location, jet.rotation_euler = r["jet"], r["rot"]
            for k, fan in enumerate(fans):
                fan.rotation_euler = (frame * math.radians(29) + k, 0, 0)
                fan.keyframe_insert("rotation_euler", frame=frame)
            for g in gears:
                ang = g["stow_angle"] * (1 - r["gear"])
                g.rotation_euler = (ang, 0, 0) if g["stow_axis"] == "X" else (0, ang, 0)
                g.keyframe_insert("rotation_euler", frame=frame)
                g.hide_render = r["gear"] < 0.02
                g.keyframe_insert("hide_render", frame=frame)
                for ch in g.children:
                    ch.hide_render = g.hide_render
                    ch.keyframe_insert("hide_render", frame=frame)
            for fl in flaps:
                fl.rotation_euler = (0, math.radians(28) * r["flap"], 0)
                fl.keyframe_insert("rotation_euler", frame=frame)
            for lp in lamps:
                lp.data.energy = 600000 * r["lights"]
                lp.data.keyframe_insert("energy", frame=frame)
            em = lens_m.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
            em.default_value = 60 * r["lights"]
            em.keyframe_insert("default_value", frame=frame)
            on = (frame % 24) in (0, 1)
            s_in = strobe_m.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
            s_in.default_value = 400 if on else 0
            s_in.keyframe_insert("default_value", frame=frame)
            b_in = beacon_m.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
            b_in.default_value = 60 if (frame % 30) < 3 else 2
            b_in.keyframe_insert("default_value", frame=frame)
            a_in = strobe.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
            a_in.default_value = 300 if (frame % 12) < 2 else 0
            a_in.keyframe_insert("default_value", frame=frame)
            # tyre smoke
            sm = r["smoke"]
            for j, pf in enumerate(puffs):
                if sm is None or sm > 1.6:
                    pf.location = (0, 0, -100)
                    pf.scale = (0.01,) * 3
                else:
                    m = r["rot"].to_matrix()
                    off = Vector((-1.3 - 18 * sm, (-2.35, 2.35)[j], -GEAR_H + 0.6 + 1.2 * sm))
                    pf.location = r["jet"] + m @ off
                    g = 0.6 + 3.5 * sm
                    pf.scale = (g * 1.8, g, g * 0.8)
                pf.keyframe_insert("location", frame=frame)
                pf.keyframe_insert("scale", frame=frame)
            smoke_val.outputs[0].default_value = 0.0 if sm is None else 6.0 * max(0.0, 1 - sm / 1.6)
            smoke_val.outputs[0].keyframe_insert("default_value", frame=frame)

            q = look_at(r["cam"], r["target"], r["up"] if r["up"] is not None else Vector((0, 0, 1)))
            if prev is not None and prev.dot(q) < 0:
                q.negate()
            prev = q.copy()
            cam.location, cam.rotation_quaternion = r["cam"], q
            cam.keyframe_insert("location", frame=frame)
            cam.keyframe_insert("rotation_quaternion", frame=frame)
            data.lens = r["lens"]
            data.keyframe_insert("lens", frame=frame)
            data.dof.aperture_fstop = r["fstop"]
            focus_on = r["target"] if r["fixed"] and name == "mazar" else r["jet"]
            data.dof.focus_distance = max(0.4, (r["cam"] - focus_on).length)
            data.dof.keyframe_insert("focus_distance", frame=frame)
            data.dof.keyframe_insert("aperture_fstop", frame=frame)
            fwd = q @ Vector((0, 0, -1))
            right = q @ Vector((1, 0, 0))
            path.append({"f": frame, "shot": name, "jet": list(r["jet"]), "cam": list(r["cam"]),
                         "fwd": list(fwd), "right": list(right), "throttle": throttle,
                         "gear": r["gear"], "onground": r["onground"], "reverse": r["reverse"],
                         "smoke": r["smoke"], "attached": not r["fixed"]})
            frame += 1
        if scene.camera is None:
            scene.camera = cam
    # interpolation: physical channels linear, switches constant
    for idb in list(bpy.data.objects) + list(bpy.data.cameras) + list(bpy.data.lights) + list(bpy.data.materials) + [sky.id_data]:
        ad = getattr(idb, "animation_data", None)
        nt = getattr(idb, "node_tree", None)
        for a in [ad, getattr(nt, "animation_data", None)]:
            if a and a.action:
                for fc in a.action.fcurves:
                    step = ("hide_render" in fc.data_path or "sun_elevation" in fc.data_path
                            or "Emission Strength" in fc.data_path or "default_value" in fc.data_path)
                    for kp in fc.keyframe_points:
                        kp.interpolation = "CONSTANT" if step else "LINEAR"
    scene.frame_start, scene.frame_end = 1, frame - 1
    return starts, path


# ================================================================ finishing
def finish(scene):
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = 0.4
    try:
        scene.use_nodes = True
        tree = scene.node_tree
        layers = tree.nodes.get("Render Layers")
        comp = tree.nodes.get("Composite")
        vl = scene.view_layers[0]
        vl.use_pass_z = True
        vl.use_pass_mist = True
        scene.world.mist_settings.start = 400
        scene.world.mist_settings.depth = 16000
        scene.world.mist_settings.falloff = "QUADRATIC"
        sky_mask = tree.nodes.new("CompositorNodeMath")
        sky_mask.operation = "LESS_THAN"
        sky_mask.inputs[1].default_value = 130000
        tree.links.new(layers.outputs["Depth"], sky_mask.inputs[0])
        amt = tree.nodes.new("CompositorNodeMath")
        amt.operation = "MULTIPLY"
        tree.links.new(layers.outputs["Mist"], amt.inputs[0])
        tree.links.new(sky_mask.outputs[0], amt.inputs[1])
        amt2 = tree.nodes.new("CompositorNodeMath")
        amt2.operation = "MULTIPLY"
        amt2.inputs[1].default_value = 0.8
        tree.links.new(amt.outputs[0], amt2.inputs[0])
        haze = tree.nodes.new("CompositorNodeMixRGB")
        haze.inputs[2].default_value = (0.45, 0.36, 0.30, 1)
        tree.links.new(amt2.outputs[0], haze.inputs[0])
        tree.links.new(layers.outputs["Image"], haze.inputs[1])
        glare = tree.nodes.new("CompositorNodeGlare")
        glare.glare_type = "FOG_GLOW"
        glare.quality = "HIGH"
        glare.threshold = 1.3
        glare.size = 8
        glare.mix = -0.72
        tree.links.new(haze.outputs[0], glare.inputs["Image"])
        lens = tree.nodes.new("CompositorNodeLensdist")
        lens.inputs["Dispersion"].default_value = 0.012
        tree.links.new(glare.outputs["Image"], lens.inputs["Image"])
        tree.links.new(lens.outputs["Image"], comp.inputs["Image"])
    except Exception as err:
        print(f"Compositor skipped: {err}")


def args_():
    p = argparse.ArgumentParser()
    p.add_argument("--map", type=Path)
    p.add_argument("--out", type=Path, default=Path("out"))
    p.add_argument("--mode", choices=("design", "preview", "full", "path"), default="design")
    p.add_argument("--frames", type=int, nargs=2)
    p.add_argument("--only")
    p.add_argument("--samples", type=int)
    p.add_argument("--scale", type=int)
    return p.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])


def main():
    a = args_()
    t0 = time.time()
    scene = bpy.context.scene
    for obj in list(scene.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    scene.camera = None
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.render.resolution_x, scene.render.resolution_y = W, H
    scene.render.resolution_percentage = a.scale or (50 if a.mode == "preview" else 100)
    scene.render.fps = FPS
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = 0.5
    dn = bool(getattr(_cycles, "with_openimagedenoise", False))
    scene.cycles.use_denoising = dn
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.03
    scene.cycles.samples = a.samples or (16 if a.mode == "preview" else 48)
    scene.cycles.max_bounces = 4
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 2
    scene.cycles.transmission_bounces = 2
    scene.cycles.volume_bounces = 1
    scene.cycles.transparent_max_bounces = 4
    scene.cycles.caustics_reflective = scene.cycles.caustics_refractive = False
    scene.cycles.volume_step_rate = 1.5
    scene.cycles.volume_max_steps = 384
    scene.render.use_persistent_data = True

    data = {"ok": False, "buildings": [], "roads": [], "water": []}
    if a.map and a.map.exists():
        data = json.loads(a.map.read_text())
    ZONES.update(data.get("zones", {}))
    make_ground_and_sea(data)
    if data.get("ok"):
        make_city(data, keep_clear=250.0)
        print(f"Map: {len(data['buildings'])} buildings, {len(data['roads'])} roads, {len(data['water'])} sea polygons")
    else:
        print("Map data missing: no city buildings")
    make_monument()
    strobe = make_airport()
    sky = make_sky(scene)
    finish(scene)
    clouds = make_cloud_sea()
    puffs, smoke_val = make_tyre_smoke()
    streaks = make_streaks()
    jet, fans, gears, flaps, lamps, lmats = make_jet()
    starts, path = animate(scene, jet, fans, gears, flaps, lamps, lmats, strobe, clouds, sky, puffs, smoke_val)
    print(f"Scene built in {time.time() - t0:.1f}s, {scene.frame_end} frames")

    out = a.out.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    (out / "path.json").write_text(json.dumps({"fps": FPS, "frames": path,
                                               "shots": {k: v for k, v in starts.items()}}))
    if a.mode == "path":
        return
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 15
    if a.mode == "design":
        names = a.only.split(",") if a.only else [s[0] for s in SHOTS]
        for nm in names:
            first, n = starts[nm]
            f = first + int(n * (0.72 if nm == "touchdown" else 0.5))
            scene.frame_set(f)
            scene.render.filepath = str(out / f"design_{SHOTS.index(next(s for s in SHOTS if s[0] == nm)) + 1:02d}_{nm}.png")
            t1 = time.time()
            bpy.ops.render.render(write_still=True)
            print(f"RENDERED {nm} frame {f} in {time.time() - t1:.1f}s")
        return
    first, last = a.frames if a.frames else (scene.frame_start, scene.frame_end)
    last = min(last, scene.frame_end)
    scene.frame_start, scene.frame_end = first, last
    scene.render.filepath = str(out / "f_####")
    t1 = time.time()
    bpy.ops.render.render(animation=True)
    print(f"RENDERED frames {first}-{last} in {time.time() - t1:.1f}s ({(time.time() - t1) / (last - first + 1):.1f}s/frame)")


if __name__ == "__main__":
    main()
