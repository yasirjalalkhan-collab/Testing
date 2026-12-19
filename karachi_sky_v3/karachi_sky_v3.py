"""Karachi Sky V3 — vertical 1080x1920 flight over Karachi, Blender 4.3 + Cycles.

    blender -b --python-exit-code 1 --python karachi_sky_v3.py -- \
        --city city.json --output out --mode test
    blender -b ... -- --city city.json --output out --mode full --frames 1 40

Modes: test  = a few stills, one from each shot, as PNG
       preview = every frame at half size, fewer samples
       full  = every frame at 1080x1920
Frames are written as PNG; the workflow joins them into an MP4.
The jet geometry is based on Karachi_Sky_Blender.py V2.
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
from mathutils import Euler, Matrix, Vector

JET_NAME = "doorsnwood.com"
FPS = 24
W, H = 1080, 1920
SPEED = 72.0          # jet ground speed, m/s
CITY_ALT = 150.0      # flight altitude over the city, m
CLOUD_BASE, CLOUD_TOP = 640.0, 880.0
# Nishita: direction = (cos e sin r, -cos e cos r, sin e); r=100° puts the sun
# a little south of +X (west in our local frame is -X, so the sun sits "east"
# only in name — what matters is that the cloud shot flies towards it).
SUN_ROT = math.radians(100)
SUN_DIR_XY = Vector((math.sin(SUN_ROT), -math.cos(SUN_ROT), 0)).normalized()
SUN_HEADING = math.atan2(SUN_DIR_XY.y, SUN_DIR_XY.x)

# name, seconds, sun elevation (deg)
SHOTS = [
    ("engine", 3.0, 1.2),
    ("side", 4.0, 1.2),
    ("chase", 3.0, 1.2),
    ("topdown", 4.0, 1.2),
    ("monument", 3.5, 1.2),
    ("clouds", 4.5, 3.5),
]


# ---------------------------------------------------------------- helpers
def node(tree, kind, **props):
    n = tree.nodes.new(kind)
    for key, value in props.items():
        setattr(n, key, value)
    return n


def math_node(tree, op, a=None, b=None, clamp=False):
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
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Metallic"].default_value = metallic
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Emission Color"].default_value = (*color, 1)
    shader.inputs["Emission Strength"].default_value = glow
    shader.inputs["Coat Weight"].default_value = coat
    shader.inputs["Coat Roughness"].default_value = 0.04
    return mat


def mesh_object(name, verts, faces, materials, indices=None, parent=None, smooth=False, uvs=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    for mat in materials:
        mesh.materials.append(mat)
    if indices is not None or smooth:
        for i, poly in enumerate(mesh.polygons):
            poly.use_smooth = smooth
            if indices is not None:
                poly.material_index = indices[i]
    if uvs is not None:
        layer = mesh.uv_layers.new(name="UVMap")
        for poly in mesh.polygons:
            for li in poly.loop_indices:
                layer.data[li].uv = uvs[mesh.loops[li].vertex_index]
    obj.parent = parent
    return obj


def append_box(verts, faces, indices, center, size, mat_index=0):
    x, y, z = center
    a, b, c = (value / 2 for value in size)
    first = len(verts)
    verts.extend((x + dx, y + dy, z + dz) for dx, dy, dz in (
        (-a, -b, -c), (a, -b, -c), (a, b, -c), (-a, b, -c),
        (-a, -b, c), (a, -b, c), (a, b, c), (-a, b, c),
    ))
    for face in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5),
                 (2, 3, 7, 6), (3, 0, 4, 7)):
        faces.append(tuple(first + k for k in face))
        indices.append(mat_index)


def box(name, center, size, mat, parent=None):
    verts, faces, ids = [], [], []
    append_box(verts, faces, ids, center, size)
    return mesh_object(name, verts, faces, [mat], ids, parent)


def sphere(name, position, scale, mat, parent=None, *, segments=24):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=segments, v_segments=segments // 2, radius=1.0)
    bm.to_mesh(mesh)
    bm.free()
    for face in mesh.polygons:
        face.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = position
    obj.scale = scale
    obj.parent = parent
    mesh.materials.append(mat)
    return obj


def lathe(name, profile, offset, materials, parent, face_material=None, steps=40):
    verts, faces, ids = [], [], []
    ox, oy, oz = offset
    for x, ry, rz in profile:
        for k in range(steps):
            angle = math.tau * k / steps
            verts.append((ox + x, oy + ry * math.cos(angle), oz + rz * math.sin(angle)))
    for i in range(len(profile) - 1):
        for k in range(steps):
            a, b = i * steps + k, i * steps + (k + 1) % steps
            faces.append((a, b, b + steps, a + steps))
            ids.append(face_material(i, math.tau * (k + 0.5) / steps) if face_material else 0)
    faces.extend((tuple(reversed(range(steps))), tuple(range(len(verts) - steps, len(verts)))))
    ids.extend((0, 0))
    return mesh_object(name, verts, faces, materials, ids, parent, smooth=True)


def airfoil(name, sections, mat, parent):
    verts = [point for section in sections for point in section]
    faces = [(3, 2, 1, 0)]
    for i in range(len(sections) - 1):
        a = 4 * i
        for k in range(4):
            faces.append((a + k, a + (k + 1) % 4, a + (k + 1) % 4 + 4, a + k + 4))
    faces.append(tuple(range(len(verts) - 4, len(verts))))
    obj = mesh_object(name, verts, faces, [mat], parent=parent)
    editable = bmesh.new()
    editable.from_mesh(obj.data)
    bmesh.ops.recalc_face_normals(editable, faces=list(editable.faces))
    editable.to_mesh(obj.data)
    editable.free()
    bevel = obj.modifiers.new("Rounded leading edges", "BEVEL")
    bevel.width = 0.06
    bevel.segments = 2
    obj.modifiers.new("Smooth panels", "WEIGHTED_NORMAL")
    return obj


def look_at(position, target, up=Vector((0, 0, 1))):
    """Camera rotation (quaternion) looking from position at target with an up hint."""
    forward = (Vector(target) - Vector(position)).normalized()
    up = Vector(up).normalized()
    if abs(forward.dot(up)) > 0.999:
        up = Vector((0, 1, 0))
    right = forward.cross(up).normalized()
    true_up = right.cross(forward)
    # Blender camera: looks down -Z, +Y is up, +X is right.
    basis = Matrix((right, true_up, -forward)).transposed()
    return basis.to_quaternion()


# ---------------------------------------------------------------- jet
def make_jet():
    scene = bpy.context.scene
    root = bpy.data.objects.new("Jet", None)
    scene.collection.objects.link(root)
    white = material("Pearl fuselage", (0.78, 0.81, 0.85), 0.25, 0.22, coat=0.8)
    navy = material("Midnight blue livery", (0.012, 0.030, 0.085), 0.35, 0.22, coat=0.8)
    gold = material("Warm gold trim", (0.83, 0.48, 0.10), 0.6, 0.25, coat=0.5)
    glass = material("Blue-black glass", (0.012, 0.035, 0.06), 0.5, 0.08)
    windshield = material("Smoke teal windshield", (.045, .12, .16), .55, .06)
    rim = material("Brushed alloy", (0.58, 0.62, 0.68), 0.9, 0.22)
    dark = material("Engine interior", (0.035, 0.038, 0.042), 0.6, 0.35)
    blade_mat = material("Fan titanium", (0.72, 0.74, 0.78), 1.0, 0.2)
    red = material("Port navigation light", (1.0, 0.025, 0.02), glow=12)
    green = material("Starboard navigation light", (0.016, 1, 0.42), glow=12)
    lamp = material("White wing light", (0.8, 0.92, 1), glow=6)
    letters = material("Livery letters", (0.95, 0.95, 0.93), 0.1, 0.3, coat=0.6)

    profile = [
        (-7.2, .035, .06), (-6.35, .42, .44), (-5.2, .82, .84),
        (-3.8, 1.02, .99), (2.9, 1.02, .99), (4.55, 1, .97),
        (5.05, .91, .87), (5.9, .65, .58), (6.7, .35, .30),
        (7.25, .025, .035),
    ]

    def hull_surface(x, z, side, gap):
        for (left, ry0, rz0), (right, ry1, rz1) in zip(profile, profile[1:]):
            if left <= x <= right:
                weight = (x - left) / (right - left)
                ry = ry0 + (ry1 - ry0) * weight
                rz = rz0 + (rz1 - rz0) * weight
                y = ry * math.sqrt(max(0, 1 - (z / rz) ** 2))
                return x, side * (y + gap), z
        raise ValueError("Aircraft surface feature is outside the fuselage")

    def cabin_pane(name, x, z, width, height, side, gap, mat):
        verts = [hull_surface(x, z, side, gap)]
        for j in range(28):
            angle = math.tau * j / 28
            verts.append(hull_surface(x + width * math.cos(angle),
                                      z + height * math.sin(angle), side, gap))
        faces = [(0, j + 1, (j + 1) % 28 + 1) for j in range(28)]
        if side > 0:
            faces = [face[::-1] for face in faces]
        mesh_object(name, verts, faces, [mat], parent=root)

    def hull_material(section, angle):
        height = math.sin(angle)
        if section in range(1, 7):
            if -0.24 < height < -0.09:
                return 2
            if -0.09 <= height < 0.68:
                return 1
        return 0

    lathe("Fuselage", profile, (0, 0, 0), [white, navy, gold], root, hull_material, steps=96)

    fans = []
    for side in (-1, 1):
        def wing_section(leading, trailing, y, z, thickness):
            y *= side
            return ((leading, y, z), (trailing, y, z),
                    (trailing, y, z - thickness), (leading, y, z - thickness))

        airfoil(f"Main wing {side}", [
            wing_section(1.95, -2.55, .82, -.22, .19),
            wing_section(-.15, -3.05, 3.8, -.02, .18),
            wing_section(-2.2, -3.85, 7.65, .36, .12),
            wing_section(-2.53, -3.92, 8.15, .84, .1),
        ], white, root)
        airfoil(f"Tailplane {side}", [
            wing_section(-5.02, -7.0, 0, 2.9, .16),
            wing_section(-6.05, -7.15, 2.65, 3.03, .10),
        ], white, root)
        lathe(f"Nacelle {side}", [
            (-1.19, .31, .31), (-.98, .52, .52), (-.2, .69, .69), (.9, .69, .69),
            (1.41, .58, .58), (1.44, .48, .48), (.95, .45, .45), (-.4, .33, .33),
            (-1.19, .25, .25),
        ], (-4.35, side * 1.5, .39), [navy, rim, dark, gold], root,
            lambda i, angle: (1, 1, 0, 0, 3, 2, 2, 2)[i])
        # Fan: a spinning hub with 22 twisted blades just behind the intake lip.
        fan = bpy.data.objects.new(f"Fan {side}", None)
        scene.collection.objects.link(fan)
        fan.parent = root
        fan.location = (-3.62, side * 1.5, .39)
        sphere(f"Spinner {side}", (0.05, 0, 0), (.30, .14, .14), rim, fan)
        verts, faces, ids = [], [], []
        for b in range(22):
            angle = math.tau * b / 22
            base = len(verts)
            for r, chord, twist in ((.13, .13, .25), (.43, .10, .85)):
                ca, sa = math.cos(angle), math.sin(angle)
                for t in (-1, 1):
                    dx = t * chord / 2 * math.cos(twist)
                    tang = t * chord / 2 * math.sin(twist)
                    verts.append((dx, r * ca - tang * sa, r * sa + tang * ca))
            faces.append((base, base + 1, base + 3, base + 2))
            ids.append(0)
        blades = mesh_object(f"Fan blades {side}", verts, faces, [blade_mat], ids, fan)
        blades.modifiers.new("Blade thickness", "SOLIDIFY").thickness = 0.012
        fans.append(fan)
        glow = bpy.data.lights.new(f"Intake fill {side}", "POINT")
        glow.energy = 6
        glow.shadow_soft_size = 0.3
        glow.color = (0.85, 0.9, 1.0)
        fill = bpy.data.objects.new(f"Intake fill {side}", glow)
        scene.collection.objects.link(fill)
        fill.parent = root
        fill.location = (-2.75, side * 1.5, .39)

        for j in range(8):
            x = 2.65 - j * .82
            cabin_pane(f"Cabin trim {side}.{j}", x, .39, .151, .174, side, .012, rim)
            cabin_pane(f"Cabin glass {side}.{j}", x, .39, .129, .151, side, .019, glass)
        for index, corners in enumerate((
            ((3.97, .39), (4.65, .41), (4.76, .68), (4.02, .70)),
            ((4.72, .41), (5.3, .35), (5.22, .52), (4.84, .67)),
            ((5.35, .34), (5.79, .28), (5.68, .39), (5.29, .51)),
        )):
            center_x = sum(pair[0] for pair in corners) / 4
            center_z = sum(pair[1] for pair in corners) / 4
            points = [hull_surface(center_x, center_z, side, .028)]
            for j, (x, z) in enumerate(corners):
                qx, qz = corners[(j + 1) % 4]
                points.extend(hull_surface(x + (qx - x) * k / 6, z + (qz - z) * k / 6, side, .028)
                              for k in range(6))
            faces = [(0, j + 1, (j + 1) % 24 + 1) for j in range(24)]
            if side > 0:
                faces = [face[::-1] for face in faces]
            mesh_object(f"Flight deck pane {side}.{index}", points, faces, [windshield], parent=root)
        for wing_y in (2.9, 4.5, 5.8):
            w = wing_y * side
            airfoil(f"Flap track fairing {side}.{wing_y}", [
                ((-2.35, w - .08, -.20), (-3.58, w - .08, -.20),
                 (-3.58, w + .08, -.20), (-2.35, w + .08, -.20)),
                ((-2.71, w - .04, -.40), (-3.45, w - .04, -.38),
                 (-3.45, w + .04, -.38), (-2.71, w + .04, -.40)),
            ], rim, root)
        sphere(f"Wingtip lamp {side}", (-2.72, side * 8.13, .83),
               (.105, .10, .08), red if side < 0 else green, root)
        sphere(f"Landing light {side}", (.16, side * 3.36, -.17), (.14, .16, .10), lamp, root)
        lettering = bpy.data.curves.new(f"Livery letters {side}", "FONT")
        lettering.body = JET_NAME
        lettering.align_x = "CENTER"
        lettering.align_y = "CENTER"
        lettering.size = .36
        lettering.extrude = .003
        text = bpy.data.objects.new(f"Livery {side}", lettering)
        scene.collection.objects.link(text)
        text.parent = root
        text.location = (0.9, side * 1.047, .02)
        text.rotation_euler = (math.pi / 2, 0, 0 if side < 0 else math.pi)
        lettering.materials.append(letters)

    airfoil("Swept vertical stabilizer", [
        ((-3.75, -.16, .45), (-7.03, -.16, .45), (-7.03, .16, .45), (-3.75, .16, .45)),
        ((-5.09, -.085, 2.98), (-7.02, -.085, 2.98), (-7.02, .085, 2.98), (-5.09, .085, 2.98)),
    ], navy, root)
    for side in (-1, 1):
        stripe = [(-4.76, side * .165, .75), (-5.27, side * .14, 1.05),
                  (-7.02, side * .14, 1.74), (-7.02, side * .145, 1.52)]
        mesh_object(f"Gold tail sweep {side}", stripe, [(0, 1, 2, 3)], [gold], parent=root)
    sphere("Tail beacon", (-6.6, 0, 3.05), (.07, .07, .07), red, root)
    return root, fans


# ---------------------------------------------------------------- city
def facade_material():
    """Concrete walls with procedural lit windows on every vertical face."""
    mat = bpy.data.materials.new("Facade with windows")
    mat.use_nodes = True
    t = mat.node_tree
    bsdf = t.nodes.get("Principled BSDF")
    geo = node(t, "ShaderNodeNewGeometry")
    sep_n = node(t, "ShaderNodeSeparateXYZ")
    t.links.new(geo.outputs["Normal"], sep_n.inputs[0])
    sep_p = node(t, "ShaderNodeSeparateXYZ")
    t.links.new(geo.outputs["Position"], sep_p.inputs[0])

    # horizontal coordinate along the wall: dot(position, normalize(normal x up))
    tangent = node(t, "ShaderNodeVectorMath", operation="CROSS_PRODUCT")
    t.links.new(geo.outputs["Normal"], tangent.inputs[0])
    tangent.inputs[1].default_value = (0, 0, 1)
    norm = node(t, "ShaderNodeVectorMath", operation="NORMALIZE")
    t.links.new(tangent.outputs[0], norm.inputs[0])
    along = node(t, "ShaderNodeVectorMath", operation="DOT_PRODUCT")
    t.links.new(norm.outputs[0], along.inputs[0])
    t.links.new(geo.outputs["Position"], along.inputs[1])
    h = along.outputs["Value"]

    wall = math_node(t, "LESS_THAN", math_node(t, "ABSOLUTE", sep_n.outputs["Z"]), 0.35)
    v = math_node(t, "DIVIDE", sep_p.outputs["Z"], 3.1)
    u = math_node(t, "DIVIDE", h, 2.7)
    fv = math_node(t, "FRACT", v)
    fu = math_node(t, "FRACT", u)
    in_v = math_node(t, "MULTIPLY", math_node(t, "GREATER_THAN", fv, 0.32),
                     math_node(t, "LESS_THAN", fv, 0.78))
    in_u = math_node(t, "MULTIPLY", math_node(t, "GREATER_THAN", fu, 0.22),
                     math_node(t, "LESS_THAN", fu, 0.78))
    ground_floor = math_node(t, "GREATER_THAN", sep_p.outputs["Z"], 2.0)
    window = math_node(t, "MULTIPLY", math_node(t, "MULTIPLY", in_v, in_u),
                       math_node(t, "MULTIPLY", wall, ground_floor))

    cell = node(t, "ShaderNodeCombineXYZ")
    t.links.new(math_node(t, "FLOOR", u), cell.inputs[0])
    t.links.new(math_node(t, "FLOOR", v), cell.inputs[1])
    t.links.new(math_node(t, "FLOOR", math_node(t, "DIVIDE", sep_p.outputs["X"], 41.0)), cell.inputs[2])
    noise = node(t, "ShaderNodeTexWhiteNoise", noise_dimensions="3D")
    t.links.new(cell.outputs[0], noise.inputs["Vector"])
    lit = math_node(t, "GREATER_THAN", noise.outputs["Value"], 0.66)
    lit_window = math_node(t, "MULTIPLY", window, lit)

    warm = node(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(noise.outputs["Color"], warm.inputs["Factor"])
    warm.inputs["A"].default_value = (1.0, 0.55, 0.22, 1)
    warm.inputs["B"].default_value = (1.0, 0.82, 0.58, 1)
    t.links.new(warm.outputs["Result"], bsdf.inputs["Emission Color"])
    strength = math_node(t, "MULTIPLY", lit_window,
                         math_node(t, "ADD", math_node(t, "MULTIPLY", noise.outputs["Value"], 3.0), 0.6))
    t.links.new(strength, bsdf.inputs["Emission Strength"])

    # wall colour: weathered concrete tints varied per building block
    tone = node(t, "ShaderNodeTexNoise")
    tone.inputs["Scale"].default_value = 0.02
    tone.inputs["Detail"].default_value = 2.0
    t.links.new(geo.outputs["Position"], tone.inputs["Vector"])
    ramp = node(t, "ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.10, 0.095, 0.09, 1)
    ramp.color_ramp.elements[1].color = (0.30, 0.27, 0.23, 1)
    t.links.new(tone.outputs["Fac"], ramp.inputs[0])
    glass_mix = node(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(window, glass_mix.inputs["Factor"])
    t.links.new(ramp.outputs["Color"], glass_mix.inputs["A"])
    glass_mix.inputs["B"].default_value = (0.02, 0.025, 0.03, 1)
    t.links.new(glass_mix.outputs["Result"], bsdf.inputs["Base Color"])
    rough = math_node(t, "SUBTRACT", 0.92, math_node(t, "MULTIPLY", window, 0.75))
    t.links.new(rough, bsdf.inputs["Roughness"])
    return mat


def roof_material():
    mat = material("Roofs", (0.20, 0.19, 0.18), roughness=0.9)
    t = mat.node_tree
    bsdf = t.nodes.get("Principled BSDF")
    noise = node(t, "ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 0.08
    geo = node(t, "ShaderNodeNewGeometry")
    t.links.new(geo.outputs["Position"], noise.inputs["Vector"])
    ramp = node(t, "ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.10, 0.10, 0.10, 1)
    ramp.color_ramp.elements[1].color = (0.34, 0.31, 0.27, 1)
    t.links.new(noise.outputs["Fac"], ramp.inputs[0])
    t.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    return mat


def road_material(name, glow):
    """Asphalt with amber street-light glow and moving pairs of car lights (UV u = metres)."""
    mat = material(name, (0.03, 0.03, 0.032), roughness=0.75)
    t = mat.node_tree
    bsdf = t.nodes.get("Principled BSDF")
    uv = node(t, "ShaderNodeUVMap")
    sep = node(t, "ShaderNodeSeparateXYZ")
    t.links.new(uv.outputs["UV"], sep.inputs[0])
    lane = math_node(t, "GREATER_THAN", sep.outputs["Y"], 0.5)          # which side of the road
    stripe = math_node(t, "FRACT", math_node(t, "ADD", math_node(t, "DIVIDE", sep.outputs["X"], 23.0),
                                             math_node(t, "MULTIPLY", lane, 0.37)))
    lane_pos = math_node(t, "ABSOLUTE", math_node(t, "SUBTRACT",
                         math_node(t, "ABSOLUTE", math_node(t, "SUBTRACT", sep.outputs["Y"], 0.5)), 0.24))
    in_lane = math_node(t, "LESS_THAN", lane_pos, 0.06)
    car = math_node(t, "MULTIPLY", math_node(t, "LESS_THAN", stripe, 0.05), in_lane)
    edge = math_node(t, "ABSOLUTE", math_node(t, "SUBTRACT", sep.outputs["Y"], 0.5))
    edge_glow = math_node(t, "POWER", math_node(t, "MULTIPLY", edge, 2.0), 3.0)
    colour = node(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(lane, colour.inputs["Factor"])
    colour.inputs["A"].default_value = (1.0, 0.92, 0.75, 1)   # headlights
    colour.inputs["B"].default_value = (1.0, 0.12, 0.05, 1)   # tail lights
    amber = node(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(car, amber.inputs["Factor"])
    amber.inputs["A"].default_value = (1.0, 0.42, 0.10, 1)
    t.links.new(colour.outputs["Result"], amber.inputs["B"])
    t.links.new(amber.outputs["Result"], bsdf.inputs["Emission Color"])
    strength = math_node(t, "ADD", math_node(t, "MULTIPLY", edge_glow, glow * 0.45),
                         math_node(t, "MULTIPLY", car, glow * 2.2))
    t.links.new(strength, bsdf.inputs["Emission Strength"])
    return mat


def ground_material():
    mat = material("Ground", (0.05, 0.05, 0.045), roughness=0.95)
    t = mat.node_tree
    bsdf = t.nodes.get("Principled BSDF")
    noise = node(t, "ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 0.004
    noise.inputs["Detail"].default_value = 6
    geo = node(t, "ShaderNodeNewGeometry")
    t.links.new(geo.outputs["Position"], noise.inputs["Vector"])
    ramp = node(t, "ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.025, 0.03, 0.02, 1)
    ramp.color_ramp.elements[1].color = (0.11, 0.10, 0.085, 1)
    t.links.new(noise.outputs["Fac"], ramp.inputs[0])
    t.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    return mat


def building_height(b, rnd):
    h = b.get("h")
    if h and h > 2:
        return float(h)
    # Most of central Karachi is 2–6 storeys with the odd tower.
    floors = rnd.choice((2, 3, 3, 4, 4, 5, 5, 6, 7, 8))
    if rnd.random() < 0.04:
        floors = rnd.randint(10, 18)
    return floors * 3.1 + rnd.uniform(-0.5, 0.8)


def ring_area(points):
    return 0.5 * sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1]))


ROAD_HALF = {"highway": 8.0, "major_road": 5.5, "minor_road": 3.25}


def fill_gaps(city, keep_clear, radius=2150.0, cell=4.0):
    """OpenStreetMap misses many Karachi buildings. Line every street with plausible
    plots wherever the map shows neither a building nor a road."""
    rnd = random.Random(11)
    taken = set()

    def mark_box(x0, y0, x1, y1):
        for i in range(int(math.floor(x0 / cell)), int(math.floor(x1 / cell)) + 1):
            for j in range(int(math.floor(y0 / cell)), int(math.floor(y1 / cell)) + 1):
                taken.add((i, j))

    for b in city["buildings"]:
        xs = [p[0] for p in b["p"]]
        ys = [p[1] for p in b["p"]]
        mark_box(min(xs), min(ys), max(xs), max(ys))
    for road in city["roads"]:
        half = ROAD_HALF[road["k"]] + 1.5
        pts = road["l"]
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            n = max(1, int(math.hypot(x1 - x0, y1 - y0) / (cell * 0.7)))
            for k in range(n + 1):
                x = x0 + (x1 - x0) * k / n
                y = y0 + (y1 - y0) * k / n
                mark_box(x - half, y - half, x + half, y + half)

    def free(corners):
        xs = [c[0] for c in corners]
        ys = [c[1] for c in corners]
        cells = []
        for i in range(int(math.floor(min(xs) / cell)), int(math.floor(max(xs) / cell)) + 1):
            for j in range(int(math.floor(min(ys) / cell)), int(math.floor(max(ys) / cell)) + 1):
                if (i, j) in taken:
                    return None
                cells.append((i, j))
        return cells

    added = []
    for road in city["roads"]:
        half = ROAD_HALF[road["k"]]
        pts = road["l"]
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            seg = math.hypot(x1 - x0, y1 - y0)
            if seg < 8:
                continue
            dx, dy = (x1 - x0) / seg, (y1 - y0) / seg
            nx, ny = -dy, dx
            for side, row in ((-1, 0), (1, 0), (-1, 1), (1, 1), (-1, 2), (1, 2)):
                pos = rnd.uniform(0, 4)
                while pos < seg - 6:
                    front = rnd.uniform(9, 17)
                    depth = rnd.uniform(11, 17)
                    gap = rnd.uniform(0.6, 2.5)
                    if pos + front > seg:
                        break
                    off = half + 2.5 + row * 19.0
                    cx, cy = x0 + dx * pos, y0 + dy * pos
                    corners = []
                    for a, d in ((0, off), (front, off), (front, off + depth), (0, off + depth)):
                        corners.append((cx + dx * a + side * nx * d, cy + dy * a + side * ny * d))
                    mx = sum(c[0] for c in corners) / 4
                    my = sum(c[1] for c in corners) / 4
                    r2 = mx * mx + my * my
                    if keep_clear ** 2 < r2 < radius ** 2 and rnd.random() > 0.06:
                        cells = free(corners)
                        if cells:
                            taken.update(cells)
                            added.append({"p": [list(c) for c in corners]})
                    pos += front + gap
    print(f"Filled gaps with {len(added)} street-front buildings")
    return added


def make_city_from_data(city, keep_clear, fill=True):
    rnd = random.Random(7)
    verts, faces, ids = [], [], []
    extra = fill_gaps(city, keep_clear) if fill else []
    for b in city["buildings"] + extra:
        pts = [tuple(p) for p in b["p"]]
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        if cx * cx + cy * cy < keep_clear ** 2:
            continue
        if ring_area(pts) < 0:
            pts.reverse()                   # counter-clockwise seen from above
        h = building_height(b, rnd)
        base = float(b.get("mh") or 0.0)
        n = len(pts)
        first = len(verts)
        verts.extend((x, y, base) for x, y in pts)
        verts.extend((x, y, h) for x, y in pts)
        faces.append(tuple(range(first + n, first + 2 * n)))
        ids.append(1)
        for i in range(n):
            j = (i + 1) % n
            faces.append((first + i, first + j, first + n + j, first + n + i))
            ids.append(0)
    obj = mesh_object("City buildings (OpenStreetMap)", verts, faces,
                      [facade_material(), roof_material()], ids)
    make_roads(city["roads"])
    return obj


def make_roads(roads):
    widths = {"highway": 16.0, "major_road": 11.0, "minor_road": 6.5}
    glow = {"highway": 2.0, "major_road": 1.4, "minor_road": 0.0}
    mats = {k: road_material(f"Road • {k}", g) for k, g in glow.items()}
    order = list(mats)
    verts, faces, ids, uvs = [], [], [], []
    for road in roads:
        kind = road["k"]
        width = widths[kind]
        z = {"highway": 0.09, "major_road": 0.07, "minor_road": 0.05}[kind]
        pts = [Vector((x, y, 0)) for x, y in road["l"]]
        if len(pts) < 2:
            continue
        dist = 0.0
        first = len(verts)
        for i, p in enumerate(pts):
            if i > 0:
                dist += (p - pts[i - 1]).length
            a = pts[max(i - 1, 0)]
            b = pts[min(i + 1, len(pts) - 1)]
            d = (b - a)
            if d.length < 1e-6:
                d = Vector((1, 0, 0))
            d.normalize()
            nrm = Vector((-d.y, d.x, 0)) * (width / 2)
            verts.append((p.x + nrm.x, p.y + nrm.y, z))
            verts.append((p.x - nrm.x, p.y - nrm.y, z))
            uvs.extend(((dist, 0.0), (dist, 1.0)))
        for i in range(len(pts) - 1):
            k = first + 2 * i
            faces.append((k, k + 1, k + 3, k + 2))
            ids.append(order.index(kind))
    if faces:
        obj = mesh_object("Roads (OpenStreetMap)", verts, faces, [mats[k] for k in order], ids, uvs=uvs)
        # flip any face that points down so all roads catch the light the same way
        for poly in obj.data.polygons:
            if poly.normal.z < 0:
                poly.flip()


def make_procedural_city(keep_clear):
    """Fallback when no map data could be downloaded: blocks, streets and boulevards."""
    rnd = random.Random(28)
    buildings, roads = [], []
    for gx in range(-34, 35):
        for gy in range(-34, 35):
            x, y = gx * 62.0, gy * 62.0
            for sx in (-1, 1):
                for sy in (-1, 1):
                    if rnd.random() < 0.15:
                        continue
                    w, d = rnd.uniform(12, 22), rnd.uniform(12, 22)
                    bx = x + sx * 14 + rnd.uniform(-2, 2)
                    by = y + sy * 14 + rnd.uniform(-2, 2)
                    buildings.append({"p": [[bx - w / 2, by - d / 2], [bx + w / 2, by - d / 2],
                                            [bx + w / 2, by + d / 2], [bx - w / 2, by + d / 2]]})
    for g in range(-34, 35):
        kind = "major_road" if g % 6 == 0 else "minor_road"
        c = g * 62.0 + 31.0
        roads.append({"k": kind, "l": [[-2150, c], [2150, c]]})
        roads.append({"k": kind, "l": [[c, -2150], [c, 2150]]})
    make_city_from_data({"buildings": buildings, "roads": roads}, keep_clear, fill=False)


def make_ground():
    mesh_object("Ground", [(-60000, -60000, 0), (60000, -60000, 0), (60000, 60000, 0), (-60000, 60000, 0)],
                [(0, 1, 2, 3)], [ground_material()])


def make_landmark(scale=3.2):
    stone = material("Monument • white marble", (.80, .79, .74), roughness=.3)
    shadow = material("Monument • doorway", (.029, .067, .085), roughness=.52)
    warm = material("Monument • lights", (1, .55, .2), glow=6)
    lawn = material("Monument • lawn", (.05, .09, .035), roughness=.95)
    root = bpy.data.objects.new("Monument", None)
    bpy.context.scene.collection.objects.link(root)
    root.scale = (scale, scale, scale)
    box("Monument park", (0, 0, .02), (150, 150, .04), lawn, root)
    for step in range(7):
        inset = step * .39
        box(f"Monument stair {step}", (0, 0, .085 + .165 * step),
            (34 - 2 * inset, 27 - 2 * inset, .17), stone, root)
    box("Monument platform", (0, 0, 1.15), (29.2, 22.3, .29), stone, root)
    box("Monument podium", (0, 0, 1.74), (23, 18, 1.1), stone, root)
    box("Monument walls", (0, 0, 6.05), (15, 15, 8.1), stone, root)
    sphere("Monument dome", (0, 0, 10.4), (6.6, 6.6, 5.4), stone, root, segments=64)
    sphere("Monument finial", (0, 0, 16.1), (.12, .12, .5), warm, root)
    for side in range(4):
        rot = Matrix.Rotation(side * math.pi / 2, 3, "Z")
        arch = [Vector((-2.35, -7.512, 2.28)), Vector((2.35, -7.512, 2.28))]
        arch.extend(Vector((2.35 * math.cos(k * math.pi / 24), -7.512,
                            6.65 + 2.65 * math.sin(k * math.pi / 24))) for k in range(25))
        mesh_object(f"Arch {side}", [tuple(rot @ p) for p in arch], [tuple(range(len(arch)))], [shadow], parent=root)
        door = box(f"Door {side}", (0, 0, 0), (2.15, .04, 2.8), warm, root)
        door.rotation_euler.z = side * math.pi / 2
        door.location = rot @ Vector((0, -7.54, 3.7))
    verts, faces, ids = [], [], []
    for i in range(-14, 15):
        for y in (-13.5, 13.5):
            append_box(verts, faces, ids, (i, y, 1.33), (.22, .22, .09))
    mesh_object("Path lights", verts, faces, [warm], ids, root)
    for i, (x, y) in enumerate(((-22, -22), (22, -22), (22, 22), (-22, 22))):
        light = bpy.data.lights.new(f"Floodlight {i}", "SPOT")
        light.energy = 60000
        light.color = (1, .78, .55)
        light.spot_size = math.radians(55)
        obj = bpy.data.objects.new(f"Floodlight {i}", light)
        bpy.context.scene.collection.objects.link(obj)
        obj.location = (x * scale, y * scale, 2)
        obj.rotation_euler = (Vector((0, 0, 14 * scale)) - obj.location).to_track_quat("-Z", "Y").to_euler()
    return root


# ---------------------------------------------------------------- sky and clouds
def make_sky(scene):
    world = bpy.data.worlds.new("Nishita dusk")
    scene.world = world
    world.use_nodes = True
    t = world.node_tree
    sky = t.nodes.new("ShaderNodeTexSky")
    sky.name = "Sky"
    sky.sky_type = "NISHITA"
    sky.sun_disc = True
    sky.sun_size = math.radians(1.2)
    sky.sun_intensity = 0.6
    sky.sun_rotation = SUN_ROT
    sky.altitude = 120
    sky.air_density = 1.0
    sky.dust_density = 1.2          # light Karachi haze
    bg = t.nodes.get("Background")
    bg.inputs["Strength"].default_value = 0.28
    t.links.new(sky.outputs["Color"], bg.inputs["Color"])
    world.cycles.sample_map_resolution = 1024
    return sky


def make_clouds():
    """A slab of procedural volumetric cumulus, lit by the low sun."""
    mat = bpy.data.materials.new("Cumulus volume")
    mat.use_nodes = True
    t = mat.node_tree
    out = t.nodes.get("Material Output")
    t.nodes.remove(t.nodes.get("Principled BSDF"))
    vol = t.nodes.new("ShaderNodeVolumePrincipled")
    vol.inputs["Color"].default_value = (1, 0.97, 0.94, 1)
    vol.inputs["Anisotropy"].default_value = 0.55
    t.links.new(vol.outputs[0], out.inputs["Volume"])
    coords = node(t, "ShaderNodeTexCoord")
    sep = node(t, "ShaderNodeSeparateXYZ")
    t.links.new(coords.outputs["Object"], sep.inputs[0])
    big = node(t, "ShaderNodeTexNoise")
    big.inputs["Scale"].default_value = 0.0032
    big.inputs["Detail"].default_value = 3
    big.inputs["Roughness"].default_value = 0.55
    t.links.new(coords.outputs["Object"], big.inputs["Vector"])
    fine = node(t, "ShaderNodeTexNoise")
    fine.inputs["Scale"].default_value = 0.009
    fine.inputs["Detail"].default_value = 5
    fine.inputs["Roughness"].default_value = 0.6
    t.links.new(coords.outputs["Object"], fine.inputs["Vector"])
    # height in the slab 0..1; coverage decides how tall each cloud grows
    height = math_node(t, "DIVIDE", math_node(t, "SUBTRACT", sep.outputs["Z"], CLOUD_BASE),
                       CLOUD_TOP - CLOUD_BASE)
    cover = node(t, "ShaderNodeMapRange", interpolation_type="SMOOTHSTEP")
    cover.inputs["From Min"].default_value = 0.42
    cover.inputs["From Max"].default_value = 0.68
    t.links.new(big.outputs["Fac"], cover.inputs["Value"])
    billow = math_node(t, "MULTIPLY", math_node(t, "SUBTRACT", fine.outputs["Fac"], 0.5), 0.55)
    d = math_node(t, "ADD", math_node(t, "MULTIPLY", cover.outputs["Result"], 1.05), billow)
    d = math_node(t, "SUBTRACT", d, math_node(t, "MULTIPLY", height, 1.0))
    base = math_node(t, "MULTIPLY", height, 12.0, clamp=True)
    density = math_node(t, "MULTIPLY", math_node(t, "MULTIPLY", d, 0.9, clamp=True), base)
    density = math_node(t, "MULTIPLY", density, 0.35)
    t.links.new(density, vol.inputs["Density"])
    mat.cycles.volume_step_rate = 3.0
    s = 5000
    verts = [(x, y, z) for z in (CLOUD_BASE, CLOUD_TOP) for x, y in ((-s, -s), (s, -s), (s, s), (-s, s))]
    faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return mesh_object("Cloud slab", verts, faces, [mat])


# ---------------------------------------------------------------- animation
def heading_frame(yaw):
    return Vector((math.cos(yaw), math.sin(yaw), 0))


def shot_rig(name, u, seconds):
    """Return jet position, jet rotation (Euler), camera position, target, up, lens, f-stop."""
    t = u * seconds
    shake = Vector((math.sin(t * 7.1) * 0.6 + math.sin(t * 13.3) * 0.3,
                    math.sin(t * 5.3 + 1) * 0.5, math.sin(t * 9.7 + 2) * 0.4))
    if name == "engine":
        yaw = math.radians(25)
        p = Vector((-900, -420, CITY_ALT + 20)) + heading_frame(yaw) * SPEED * t
        rot = Euler((0.05, -0.02, yaw), "XYZ")
        e = u * u * (3 - 2 * u)
        cam_local = Vector((-1.25, 1.62, .52)).lerp(Vector((2.2, 4.8, 1.9)), e)
        target_local = Vector((-3.62, 1.5, .39)).lerp(Vector((-2.4, 0.4, 0.5)), e)
        lens, fstop, up_local = 32 - 10 * e, 2.8, Vector((0, 0, 1))
    elif name == "side":
        yaw = math.radians(-12)
        p = Vector((-650, 380, CITY_ALT)) + heading_frame(yaw) * SPEED * t
        bank = 0.10 + 0.04 * math.sin(t * 0.8)
        rot = Euler((bank, -0.03, yaw), "XYZ")
        cam_local = Vector((6 - 4 * u, -36, 5.5)) + shake * 0.15
        target_local = Vector((-0.4, 0, -1.5))
        lens, fstop, up_local = 38, 4.0, Vector((0, 0, 1))
    elif name == "chase":
        yaw = math.radians(115)
        p = Vector((300, -750, CITY_ALT + 10)) + heading_frame(yaw) * SPEED * t
        rot = Euler((-0.16 * math.sin(u * math.pi), -0.02, yaw), "XYZ")
        cam_local = Vector((-31 + 4 * u, 5 - 3 * u, 8)) + shake * 0.12
        target_local = Vector((4, 0, -2.5))
        lens, fstop, up_local = 38, 5.6, Vector((0, 0, 1))
    elif name == "topdown":
        yaw = math.radians(62)
        p = Vector((-380, -620, CITY_ALT)) + heading_frame(yaw) * SPEED * t
        rot = Euler((0.12 * math.sin(u * math.pi), 0, yaw), "XYZ")
        cam_local = Vector((1.5, 0, 33 - 3 * u)) + shake * 0.1
        target_local = Vector((1.5, 0, 0))
        lens, fstop, up_local = 30, 5.6, Vector((1, 0, 0))
    elif name == "monument":
        yaw = math.radians(28)
        mid = Vector((-20, 25, CITY_ALT + 35))
        p = mid + heading_frame(yaw) * SPEED * (t - seconds / 2)
        rot = Euler((0.08, -0.06, yaw), "XYZ")
        cam = Vector((-38, -150, 7)) + shake * 0.08
        focus = Vector((0, 0, 40)).lerp(p, 0.25 + 0.3 * u)
        return p, rot, cam, focus, Vector((0, 0, 1)), 21, 11.0, True
    else:  # clouds
        yaw = SUN_HEADING
        climb = 0.10 * (1 - u)
        p = Vector((0, 0, CLOUD_TOP + 12)) + heading_frame(yaw) * SPEED * t + Vector((0, 0, 7 * t))
        rot = Euler((0.12 * math.sin(u * math.pi * 0.8), -climb - 0.05, yaw), "XYZ")
        cam_local = Vector((-34 + 6 * u, -15 + 4 * u, -3.5)) + shake * 0.3
        target_local = Vector((1.0, 0, 0.6))
        lens, fstop, up_local = 40, 5.6, Vector((0, 0, 1))
    m = rot.to_matrix()
    cam = p + m @ cam_local
    target = p + m @ target_local
    up = m @ up_local if name in ("topdown", "engine") else Vector((0, 0, 1))
    return p, rot, cam, target, up, lens, fstop, False


def animate(scene, jet, fans, sky, clouds, city_objects):
    frame = 1
    starts = {}
    for name, seconds, elevation in SHOTS:
        length = round(seconds * FPS)
        starts[name] = (frame, length)
        data = bpy.data.cameras.new(f"Camera {name}")
        data.clip_start = 0.05
        data.clip_end = 90000
        data.sensor_fit = "VERTICAL"
        data.sensor_height = 36
        data.dof.use_dof = True
        cam = bpy.data.objects.new(f"Camera {name}", data)
        scene.collection.objects.link(cam)
        cam.rotation_mode = "QUATERNION"
        scene.timeline_markers.new(name, frame=frame).camera = cam
        sky.sun_elevation = math.radians(elevation)
        sky.keyframe_insert("sun_elevation", frame=frame)
        clouds.hide_render = name != "clouds"
        clouds.keyframe_insert("hide_render", frame=frame)
        for obj in city_objects:
            obj.hide_render = name == "clouds"
            obj.keyframe_insert("hide_render", frame=frame)
        previous = None
        for i in range(length):
            u = i / max(1, length - 1)
            p, rot, cpos, target, up, lens, fstop, fixed = shot_rig(name, u, seconds)
            jet.location, jet.rotation_euler = p, rot
            jet.keyframe_insert("location", frame=frame)
            jet.keyframe_insert("rotation_euler", frame=frame)
            for k, fan in enumerate(fans):
                fan.rotation_euler = (frame * math.radians(31) + k, 0, 0)
                fan.keyframe_insert("rotation_euler", frame=frame)
            q = look_at(cpos, target, up)
            if previous is not None and previous.dot(q) < 0:
                q.negate()
            previous = q.copy()
            cam.location = cpos
            cam.rotation_quaternion = q
            cam.keyframe_insert("location", frame=frame)
            cam.keyframe_insert("rotation_quaternion", frame=frame)
            data.lens = lens
            data.keyframe_insert("lens", frame=frame)
            data.dof.aperture_fstop = fstop
            data.dof.focus_distance = max(0.3, (cpos - (target if fixed else p)).length)
            data.dof.keyframe_insert("focus_distance", frame=frame)
            data.dof.keyframe_insert("aperture_fstop", frame=frame)
            frame += 1
        if not bpy.context.scene.camera:
            scene.camera = cam
    for action_owner in [jet, *fans, *bpy.data.cameras, *bpy.data.objects]:
        ad = getattr(action_owner, "animation_data", None)
        if ad and ad.action:
            for fc in ad.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "CONSTANT" if fc.data_path == "hide_render" else "LINEAR"
    for fc in (sky.id_data.animation_data.action.fcurves if sky.id_data.animation_data else []):
        for kp in fc.keyframe_points:
            kp.interpolation = "CONSTANT"
    scene.frame_start, scene.frame_end = 1, frame - 1
    return starts


# ---------------------------------------------------------------- finishing
def finish_image(scene):
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = .4
    try:
        scene.use_nodes = True
        tree = scene.node_tree
        layers = tree.nodes.get("Render Layers")
        output = tree.nodes.get("Composite")
        scene.view_layers[0].use_pass_z = True
        scene.view_layers[0].use_pass_mist = True
        scene.world.mist_settings.start = 250
        scene.world.mist_settings.depth = 3200
        scene.world.mist_settings.falloff = "QUADRATIC"
        sky_mask = tree.nodes.new("CompositorNodeMath")
        sky_mask.operation = "LESS_THAN"
        sky_mask.inputs[1].default_value = 100000
        tree.links.new(layers.outputs["Depth"], sky_mask.inputs[0])
        amount = tree.nodes.new("CompositorNodeMath")
        amount.operation = "MULTIPLY"
        tree.links.new(layers.outputs["Mist"], amount.inputs[0])
        tree.links.new(sky_mask.outputs[0], amount.inputs[1])
        amount2 = tree.nodes.new("CompositorNodeMath")
        amount2.operation = "MULTIPLY"
        amount2.inputs[1].default_value = 0.75
        tree.links.new(amount.outputs[0], amount2.inputs[0])
        haze = tree.nodes.new("CompositorNodeMixRGB")
        haze.inputs[2].default_value = (0.42, 0.33, 0.27, 1)
        tree.links.new(amount2.outputs[0], haze.inputs[0])
        tree.links.new(layers.outputs["Image"], haze.inputs[1])
        glare = tree.nodes.new("CompositorNodeGlare")
        glare.glare_type = "FOG_GLOW"
        glare.quality = "HIGH"
        glare.threshold = 1.4
        glare.size = 8
        glare.mix = -0.7
        tree.links.new(haze.outputs[0], glare.inputs["Image"])
        tree.links.new(glare.outputs["Image"], output.inputs["Image"])
    except Exception as error:  # never let the finishing touch stop a render
        print(f"Compositor skipped: {error}")


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--city", type=Path)
    parser.add_argument("--output", type=Path, default=Path("render-v3"))
    parser.add_argument("--mode", choices=("test", "preview", "full"), default="test")
    parser.add_argument("--frames", type=int, nargs=2)
    parser.add_argument("--scale", type=int, help="resolution percentage override")
    parser.add_argument("--samples", type=int, help="sample count override")
    parser.add_argument("--only", help="test mode: comma separated shot names")
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    return parser.parse_args(argv)


def main():
    args = arguments()
    started = time.time()
    scene = bpy.context.scene
    scene.name = "Karachi Sky V3"
    for obj in list(scene.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.render.resolution_x, scene.render.resolution_y = W, H
    scene.render.resolution_percentage = args.scale or (50 if args.mode == "preview" else 100)
    scene.render.fps = FPS
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = 0.6
    denoise = bool(getattr(_cycles, "with_openimagedenoise", False))
    scene.cycles.use_denoising = denoise
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = .04
    scene.cycles.samples = args.samples or (24 if args.mode == "preview" else 64)
    scene.cycles.max_bounces = 4
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 2
    scene.cycles.transmission_bounces = 2
    scene.cycles.volume_bounces = 1
    scene.cycles.transparent_max_bounces = 4
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    scene.cycles.volume_step_rate = 2.0
    scene.cycles.volume_max_steps = 256
    scene.render.use_persistent_data = True
    scene.render.film_transparent = False

    make_ground()
    keep_clear = 250.0
    city = None
    if args.city and args.city.exists():
        city = json.loads(args.city.read_text())
    if city and city.get("ok"):
        make_city_from_data(city, keep_clear)
        print(f"City from OpenStreetMap: {len(city['buildings'])} buildings, {len(city['roads'])} roads")
    else:
        make_procedural_city(keep_clear)
        print("City data missing: procedural city used")
    monument = make_landmark()
    city_objects = [o for o in scene.objects if o.type in ("MESH", "LIGHT") and o.name != "Ground"]
    sky = make_sky(scene)
    finish_image(scene)
    clouds = make_clouds()
    jet, fans = make_jet()
    starts = animate(scene, jet, fans, sky, clouds, city_objects)
    print(f"Scene built in {time.time() - started:.1f}s, {scene.frame_end} frames")

    out = args.output.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 15

    if args.mode == "test":
        picks = args.only.split(",") if args.only else [s[0] for s in SHOTS]
        for name in picks:
            first, length = starts[name]
            f = first + length // 2
            scene.frame_set(f)
            scene.render.filepath = str(out / f"test_{name}_{f:04d}.png")
            t0 = time.time()
            bpy.ops.render.render(write_still=True)
            print(f"RENDERED {name} frame {f} in {time.time() - t0:.1f}s")
        return
    first, last = args.frames if args.frames else (scene.frame_start, scene.frame_end)
    last = min(last, scene.frame_end)
    scene.frame_start, scene.frame_end = first, last
    scene.render.filepath = str(out / "f_####")
    t0 = time.time()
    bpy.ops.render.render(animation=True)
    n = last - first + 1
    print(f"RENDERED frames {first}-{last} in {time.time() - t0:.1f}s ({(time.time() - t0) / n:.1f}s/frame)")


if __name__ == "__main__":
    main()
