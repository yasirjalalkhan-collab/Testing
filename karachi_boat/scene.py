"""Akhri Roshni (The Last Light) — a Karachi fishing boat, a storm and the Manora lighthouse.

    blender -b --python-exit-code 1 --python scene.py -- --mode design --out out
    blender -b ... -- --mode full --frames 1 40 --out out
    blender -b ... -- --mode path --out out        # only writes path.json for the soundtrack

Everything is curved or displaced geometry: an Ocean-modifier sea, a lofted plank hull,
a lathed lighthouse on displaced rocks, painted cloud layers. Reuses helpers from
karachi_landing/scene.py.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "karachi_landing"))
import scene as base  # noqa: E402
from scene import look_at, material, mesh_object, mth, nd, smooth  # noqa: E402

FPS = 24
W, H = 720, 1280
# name, seconds
# shot lengths follow the narration (one spoken line per shot, see sound.py VOICE_LINES)
SHOTS = [("harbour", 5.625), ("lighthouse", 5.25), ("opensea", 4.375),
         ("storm", 4.625), ("night", 5.75), ("return", 4.25)]
LIGHTHOUSE = Vector((360.0, 300.0, 0.0))
FLASHES = [18.65, 21.5, 23.8]                    # lightning (seconds)


def sun_rot(dx, dy):
    """Nishita sun_rotation for a sun standing in the horizontal direction (dx, dy)."""
    return math.atan2(dx, -dy)


def principled(mat):
    return mat.node_tree.nodes.get("Principled BSDF")


def value_node(tree, name, v):
    n = nd(tree, "ShaderNodeValue", name=name, label=name)
    n.outputs[0].default_value = v
    return n


def fbm(tree, vec, scale, detail=8.0, rough=0.6, w=None):
    n = nd(tree, "ShaderNodeTexNoise", noise_dimensions="4D" if w is not None else "3D")
    n.inputs["Scale"].default_value = scale
    n.inputs["Detail"].default_value = detail
    n.inputs["Roughness"].default_value = rough
    if w is not None:
        n.inputs["W"].default_value = w
    tree.links.new(vec, n.inputs["Vector"])
    return n.outputs["Fac"]


# ================================================================ sea
def water_material(foam=True):
    mat = material("Sea water" if foam else "Far sea", (0.004, 0.026, 0.034), roughness=0.035)
    t = mat.node_tree
    p = principled(mat)
    p.inputs["IOR"].default_value = 1.333
    p.inputs["Specular IOR Level"].default_value = 0.6
    rough = value_node(t, "Sea rough", 0.035)
    t.links.new(rough.outputs[0], p.inputs["Roughness"])
    if not foam:
        tc = nd(t, "ShaderNodeTexCoord")
        bump = nd(t, "ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.25
        t.links.new(fbm(t, tc.outputs["Object"], 0.08, 6), bump.inputs["Height"])
        t.links.new(bump.outputs["Normal"], p.inputs["Normal"])
        return mat
    attr = nd(t, "ShaderNodeAttribute", attribute_name="foam")
    tc = nd(t, "ShaderNodeTexCoord")
    breakup = fbm(t, tc.outputs["Object"], 0.9, 6)
    amount = mth(t, "MULTIPLY", attr.outputs["Fac"], mth(t, "ADD", breakup, 0.35), clamp=True)
    amount = mth(t, "POWER", amount, 2.2)
    mix = nd(t, "ShaderNodeMixShader")
    t.links.new(amount, mix.inputs["Fac"])
    foam_bsdf = nd(t, "ShaderNodeBsdfPrincipled")
    foam_bsdf.inputs["Base Color"].default_value = (0.85, 0.88, 0.88, 1)
    foam_bsdf.inputs["Roughness"].default_value = 0.6
    out = t.nodes.get("Material Output")
    t.links.new(p.outputs["BSDF"], mix.inputs[1])
    t.links.new(foam_bsdf.outputs["BSDF"], mix.inputs[2])
    t.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def make_sea():
    bpy.ops.mesh.primitive_plane_add(size=2)
    sea = bpy.context.active_object
    sea.name = "Ocean"
    m = sea.modifiers.new("Ocean", "OCEAN")
    m.geometry_mode = "GENERATE"
    m.spatial_size = 60
    m.resolution = 11
    m.repeat_x = m.repeat_y = 9
    m.wind_velocity = 11.0
    m.wave_alignment = 0.35
    m.wave_direction = math.radians(20)
    m.choppiness = 0.9
    m.wave_scale = 0.35
    m.damping = 0.5
    m.use_normals = True
    m.use_foam = True
    m.foam_layer_name = "foam"
    m.foam_coverage = 0.0
    m.random_seed = 7
    sea.data.materials.append(water_material(True))
    sea.location = (0, 0, 0)
    # far sea out to the horizon, a little below the swell troughs
    far = mesh_object("Far sea", [(-40000, -40000, -0.08), (40000, -40000, -0.08), (40000, 40000, -0.08), (-40000, 40000, -0.08)],
                      [(0, 1, 2, 3)], [water_material(False)])
    return sea, m, far


# ================================================================ boat
L_BOAT = 11.0


def hull_station(u):
    """u 0 = transom, 1 = stem. Returns half-beam, sheer height, keel height (waterline z = 0)."""
    beam = 1.65 * math.sin(math.pi * min(1.0, 0.18 + 0.82 * u)) ** 0.85 if u < 0.98 else 0.02
    beam = max(beam, 0.02)
    if u < 0.12:
        beam = max(beam, 1.15 + 3.0 * u)
    sheer = 1.05 + 0.25 * (1 - u) ** 3 + 1.25 * u ** 3.2
    keel = -0.62 + 0.35 * u ** 4
    return beam, sheer, keel


def hull_loft(n_st=48, n_side=14):
    verts, faces = [], []
    rows = []
    for i in range(n_st + 1):
        u = i / n_st
        x = -L_BOAT / 2 + u * L_BOAT
        b, zs, zk = hull_station(u)
        ring = []
        for j in range(-n_side, n_side + 1):
            v = abs(j) / n_side                      # 0 keel -> 1 sheer
            y = b * (1 - (1 - v) ** 2.0) * (1 if j >= 0 else -1)
            z = zk + (zs - zk) * (v ** 1.15)
            ring.append(len(verts))
            verts.append((x, y, z))
        rows.append(ring)
    for i in range(n_st):
        for j in range(2 * n_side):
            a, b_, c, d = rows[i][j], rows[i][j + 1], rows[i + 1][j + 1], rows[i + 1][j]
            faces.append((a, b_, c, d))
    faces.append(tuple(reversed(rows[0])))          # transom
    return verts, faces, rows


def paint_material():
    """Karachi boat paint: white topsides, blue and red bands, plank seams, worn antifouling below."""
    mat = material("Boat paint", (0.8, 0.8, 0.78), roughness=0.55)
    t = mat.node_tree
    p = principled(mat)
    tc = nd(t, "ShaderNodeTexCoord")
    sep = nd(t, "ShaderNodeSeparateXYZ")
    t.links.new(tc.outputs["Object"], sep.inputs[0])
    z = sep.outputs["Z"]
    ramp = nd(t, "ShaderNodeValToRGB")
    cr = ramp.color_ramp
    cr.interpolation = "CONSTANT"
    stops = [(0.0, (0.16, 0.05, 0.03)), (0.36, (0.78, 0.78, 0.74)), (0.47, (0.03, 0.17, 0.45)),
             (0.60, (0.78, 0.78, 0.74)), (0.70, (0.55, 0.05, 0.04)), (0.73, (0.78, 0.78, 0.74)),
             (0.88, (0.85, 0.55, 0.08))]
    cr.elements[0].position, cr.elements[0].color = stops[0][0], (*stops[0][1], 1)
    cr.elements[1].position, cr.elements[1].color = stops[1][0], (*stops[1][1], 1)
    for pos, col in stops[2:]:
        e = cr.elements.new(pos)
        e.color = (*col, 1)
    # map z (-0.62 .. 2.3) to 0..1, the waterline (0) lands at ~0.21
    t.links.new(mth(t, "DIVIDE", mth(t, "ADD", z, 0.62), 2.9), ramp.inputs[0])
    # weathering
    dirt = fbm(t, tc.outputs["Object"], 2.5, 8)
    grime = nd(t, "ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
    t.links.new(mth(t, "MULTIPLY", dirt, 0.55), grime.inputs["Factor"])
    t.links.new(ramp.outputs["Color"], grime.inputs["A"])
    grime.inputs["B"].default_value = (0.45, 0.38, 0.3, 1)
    t.links.new(grime.outputs["Result"], p.inputs["Base Color"])
    # plank seams every 18 cm
    seam = nd(t, "ShaderNodeTexWave", wave_type="BANDS", bands_direction="Z")
    seam.inputs["Scale"].default_value = 1.85
    seam.inputs["Distortion"].default_value = 0.3
    t.links.new(tc.outputs["Object"], seam.inputs["Vector"])
    sharp = mth(t, "POWER", seam.outputs["Fac"], 8.0)
    bump = nd(t, "ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.35
    bump.inputs["Distance"].default_value = 0.01
    t.links.new(mth(t, "ADD", mth(t, "MULTIPLY", sharp, -1.0), mth(t, "MULTIPLY", dirt, 0.3)), bump.inputs["Height"])
    t.links.new(bump.outputs["Normal"], p.inputs["Normal"])
    t.links.new(mth(t, "ADD", 0.4, mth(t, "MULTIPLY", dirt, 0.4)), p.inputs["Roughness"])
    return mat


def deck_material():
    mat = material("Deck planks", (0.30, 0.22, 0.15), roughness=0.75)
    t = mat.node_tree
    p = principled(mat)
    tc = nd(t, "ShaderNodeTexCoord")
    mp = nd(t, "ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (0.15, 6.0, 1.0)
    t.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    grain = fbm(t, mp.outputs["Vector"], 6.0, 10, 0.7)
    planks = nd(t, "ShaderNodeTexWave", wave_type="BANDS", bands_direction="Y")
    planks.inputs["Scale"].default_value = 3.0
    t.links.new(tc.outputs["Object"], planks.inputs["Vector"])
    col = nd(t, "ShaderNodeValToRGB")
    col.color_ramp.elements[0].color = (0.13, 0.09, 0.06, 1)
    col.color_ramp.elements[1].color = (0.42, 0.33, 0.24, 1)
    t.links.new(mth(t, "MULTIPLY", grain, mth(t, "ADD", 0.55, mth(t, "MULTIPLY", planks.outputs["Fac"], 0.45))), col.inputs[0])
    t.links.new(col.outputs["Color"], p.inputs["Base Color"])
    bump = nd(t, "ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.3
    t.links.new(mth(t, "POWER", planks.outputs["Fac"], 6.0), bump.inputs["Height"])
    t.links.new(bump.outputs["Normal"], p.inputs["Normal"])
    return mat


def add_subsurf(obj, level=2):
    m = obj.modifiers.new("Smooth", "SUBSURF")
    m.levels = m.render_levels = level
    for poly in obj.data.polygons:
        poly.use_smooth = True


def tube(name, points, radius, mat, parent=None):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = radius
    cu.bevel_resolution = 4
    sp = cu.splines.new("POLY")
    sp.points.add(len(points) - 1)
    for i, p in enumerate(points):
        sp.points[i].co = (*p, 1)
    ob = bpy.data.objects.new(name, cu)
    bpy.context.scene.collection.objects.link(ob)
    cu.materials.append(mat)
    if parent:
        ob.parent = parent
    return ob


def rounded_block(name, size, mat, parent, loc, radius=0.06):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    ob = bpy.context.active_object
    ob.name = name
    ob.scale = size
    bpy.ops.object.transform_apply(scale=True)
    m = ob.modifiers.new("Bevel", "BEVEL")
    m.width, m.segments = radius, 4
    for poly in ob.data.polygons:
        poly.use_smooth = True
    ob.data.materials.append(mat)
    ob.parent = parent
    return ob


def make_boat(name="Boat", lit=True):
    root = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(root)
    paint, deck = paint_material(), deck_material()
    verts, faces, rows = hull_loft()
    hull = mesh_object(name + " hull", verts, faces, [paint], smooth=True)
    hull.parent = root
    add_subsurf(hull, 2)
    so = hull.modifiers.new("Thickness", "SOLIDIFY")
    so.thickness = 0.06
    # deck: a slightly lower closed surface following the sheer
    dverts, dfaces = [], []
    n_st = len(rows) - 1
    for i in range(n_st + 1):
        u = i / n_st
        x = -L_BOAT / 2 + u * L_BOAT
        b, zs, _ = hull_station(u)
        dverts += [(x, -b * 0.96, zs - 0.28), (x, b * 0.96, zs - 0.28)]
    for i in range(n_st):
        dfaces.append((2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1))
    d = mesh_object(name + " deck", dverts, dfaces, [deck], smooth=True)
    d.parent = root
    # gunwale rails
    wood = material("Rail wood", (0.32, 0.17, 0.08), roughness=0.5, coat=0.3)
    for side in (-1, 1):
        pts = []
        for i in range(0, n_st + 1, 2):
            u = i / n_st
            b, zs, _ = hull_station(u)
            pts.append((-L_BOAT / 2 + u * L_BOAT, side * b, zs + 0.02))
        tube(f"{name} rail {side}", pts, 0.05, wood, root)
    # wheelhouse with a curved roof
    cabin_paint = material("Cabin paint", (0.70, 0.72, 0.68), roughness=0.5)
    zdeck = hull_station(0.3)[1] - 0.28
    cab = rounded_block(name + " cabin", (2.1, 1.9, 1.55), cabin_paint, root, (-2.6, 0, zdeck + 0.78), 0.07)
    rverts, rfaces = [], []
    for i in range(13):
        a = -1 + i / 6
        rverts += [(-3.85, a * 1.2, zdeck + 1.62 + 0.18 * (1 - a * a)), (-1.4, a * 1.2, zdeck + 1.62 + 0.18 * (1 - a * a))]
    for i in range(12):
        rfaces.append((2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2))
    roof = mesh_object(name + " roof", rverts, rfaces, [material("Roof", (0.06, 0.20, 0.45), roughness=0.5)], smooth=True)
    roof.parent = root
    roof.modifiers.new("Thick", "SOLIDIFY").thickness = 0.06
    glow = material("Cabin window", (1.0, 0.62, 0.3), roughness=0.1, glow=6.0 if lit else 0.3)
    for y in (-0.96, 0.96):
        for x in (-3.1, -2.2):
            rounded_block(f"{name} win {x} {y}", (0.55, 0.03, 0.42), glow, root, (x, y, zdeck + 1.05), 0.012)
    rounded_block(name + " front win", (0.03, 1.3, 0.45), glow, root, (-1.53, 0, zdeck + 1.1), 0.012)
    # mast, stays and lantern
    pole = material("Mast", (0.25, 0.15, 0.08), roughness=0.6)
    tube(name + " mast", [(1.4, 0, zdeck), (1.4, 0, zdeck + 5.2)], 0.07, pole, root)
    tube(name + " boom", [(1.4, 0, zdeck + 3.3), (3.6, 0, zdeck + 2.6)], 0.04, pole, root)
    rope = material("Rope", (0.55, 0.48, 0.36), roughness=0.9)
    for p in [(L_BOAT / 2 - 0.2, 0, hull_station(1)[1]), (-1.2, -1.4, zdeck + 0.1), (-1.2, 1.4, zdeck + 0.1)]:
        tube(name + " stay", [(1.4, 0, zdeck + 5.1), p], 0.012, rope, root)
    lamp_mat = material("Lantern", (1.0, 0.72, 0.38), roughness=0.1, glow=25.0 if lit else 0.0)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.11, location=(1.4, 0.16, zdeck + 4.6))
    lan = bpy.context.active_object
    lan.name = name + " lantern"
    lan.data.materials.append(lamp_mat)
    lan.parent = root
    light = None
    if lit:
        ld = bpy.data.lights.new(name + " lantern light", "POINT")
        ld.energy, ld.color, ld.shadow_soft_size = 60, (1.0, 0.7, 0.4), 0.1
        light = bpy.data.objects.new(name + " lantern light", ld)
        bpy.context.scene.collection.objects.link(light)
        light.parent = root
        light.location = (1.4, 0.16, zdeck + 4.45)
    # tyre fenders and a heap of nets
    rubber = material("Tyre", (0.02, 0.02, 0.02), roughness=0.8)
    for x in (-2.8, 0.0, 2.6):
        for side in (-1, 1):
            b, zs, _ = hull_station((x + L_BOAT / 2) / L_BOAT)
            bpy.ops.mesh.primitive_torus_add(major_radius=0.28, minor_radius=0.1, location=(x, side * (b + 0.08), zs - 0.55),
                                             rotation=(math.pi / 2, 0, 0))
            tyre = bpy.context.active_object
            tyre.data.materials.append(rubber)
            tyre.parent = root
            for poly in tyre.data.polygons:
                poly.use_smooth = True
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=4, radius=0.9, location=(2.9, 0, zdeck + 0.25))
    nets = bpy.context.active_object
    nets.name = name + " nets"
    nets.scale = (1.4, 0.9, 0.35)
    tex = bpy.data.textures.new(name + " net lumps", "CLOUDS")
    tex.noise_scale = 0.35
    dm = nets.modifiers.new("Lumps", "DISPLACE")
    dm.texture, dm.strength = tex, 0.35
    net_mat = material("Nets", (0.05, 0.30, 0.22), roughness=0.9)
    nets.data.materials.append(net_mat)
    nets.parent = root
    for poly in nets.data.polygons:
        poly.use_smooth = True
    return root, light, lamp_mat


def make_wake(boat):
    mat = bpy.data.materials.new("Wake")
    mat.use_nodes = True
    mat.blend_method = "BLEND"
    t = mat.node_tree
    for n in list(t.nodes):
        t.nodes.remove(n)
    out = nd(t, "ShaderNodeOutputMaterial")
    tc = nd(t, "ShaderNodeTexCoord")
    sep = nd(t, "ShaderNodeSeparateXYZ")
    t.links.new(tc.outputs["Object"], sep.inputs[0])
    x, y = sep.outputs["X"], sep.outputs["Y"]            # x runs aft (negative), y across
    back = mth(t, "MULTIPLY", x, -1.0)
    width = mth(t, "ADD", 1.6, mth(t, "MULTIPLY", back, 0.28))
    inside = mth(t, "SUBTRACT", 1.0, mth(t, "DIVIDE", mth(t, "ABSOLUTE", y), width), clamp=True)
    fade = mth(t, "SUBTRACT", 1.0, mth(t, "DIVIDE", back, 45.0), clamp=True)
    churn = fbm(t, tc.outputs["Object"], 0.9, 8, 0.65, w=0.0)
    lines = mth(t, "GREATER_THAN", churn, 0.52)
    strength = value_node(t, "Wake amount", 0.0)
    a = mth(t, "MULTIPLY", mth(t, "MULTIPLY", inside, fade), mth(t, "MULTIPLY", lines, strength.outputs[0]))
    foam = nd(t, "ShaderNodeBsdfDiffuse")
    foam.inputs["Color"].default_value = (0.85, 0.9, 0.9, 1)
    tr = nd(t, "ShaderNodeBsdfTransparent")
    mix = nd(t, "ShaderNodeMixShader")
    t.links.new(a, mix.inputs["Fac"])
    t.links.new(tr.outputs[0], mix.inputs[1])
    t.links.new(foam.outputs[0], mix.inputs[2])
    t.links.new(mix.outputs[0], out.inputs["Surface"])
    w = mesh_object("Wake", [(-L_BOAT / 2, -2, 0.05), (-L_BOAT / 2 - 45, -16, 0.05), (-L_BOAT / 2 - 45, 16, 0.05), (-L_BOAT / 2, 2, 0.05)],
                    [(0, 1, 2, 3)], [mat])
    w.parent = boat
    return mat


# ================================================================ lighthouse and coast
def lathe(name, profile, mat, seg=64, loc=(0, 0, 0)):
    verts, faces = [], []
    for r, z in profile:
        for s in range(seg):
            a = 2 * math.pi * s / seg
            verts.append((loc[0] + r * math.cos(a), loc[1] + r * math.sin(a), loc[2] + z))
    for i in range(len(profile) - 1):
        for s in range(seg):
            a, b = i * seg + s, i * seg + (s + 1) % seg
            faces.append((a, b, b + seg, a + seg))
    ob = mesh_object(name, verts, faces, [mat], smooth=True)
    return ob


def rock_material():
    mat = material("Rock", (0.28, 0.25, 0.21), roughness=0.9)
    t = mat.node_tree
    p = principled(mat)
    tc = nd(t, "ShaderNodeTexCoord")
    n = fbm(t, tc.outputs["Object"], 0.6, 10, 0.7)
    col = nd(t, "ShaderNodeValToRGB")
    col.color_ramp.elements[0].color = (0.07, 0.07, 0.065, 1)
    col.color_ramp.elements[1].color = (0.30, 0.29, 0.27, 1)
    t.links.new(n, col.inputs[0])
    t.links.new(col.outputs["Color"], p.inputs["Base Color"])
    bump = nd(t, "ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.6
    t.links.new(fbm(t, tc.outputs["Object"], 3.0, 10, 0.7), bump.inputs["Height"])
    t.links.new(bump.outputs["Normal"], p.inputs["Normal"])
    return mat


def rock(name, loc, scale, mat, seed):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=6 if max(scale) > 10 else 4, radius=1, location=loc)
    ob = bpy.context.active_object
    ob.name = name
    ob.data.transform(Matrix.Diagonal((*scale, 1.0)))   # bake the size into the mesh: displacement in metres
    ob.scale = (1, 1, 1)
    tex = bpy.data.textures.new(name + " tex", "VORONOI")
    big = max(scale) / 4.0
    tex0 = bpy.data.textures.new(name + " mass", "CLOUDS")
    tex0.noise_scale, tex0.noise_depth = 2.2 * big, 2
    dm0 = ob.modifiers.new("Mass", "DISPLACE")
    dm0.texture, dm0.strength, dm0.texture_coords = tex0, 0.5 * big, "GLOBAL"
    tex.noise_scale = 0.9 * big
    tex.distance_metric = "DISTANCE_SQUARED"
    dm = ob.modifiers.new("Crags", "DISPLACE")
    dm.texture, dm.strength, dm.texture_coords = tex, 0.35 * big, "GLOBAL"
    tex2 = bpy.data.textures.new(name + " tex2", "CLOUDS")
    tex2.noise_scale = 0.18
    tex2.noise_depth = 6
    dm2 = ob.modifiers.new("Detail", "DISPLACE")
    dm2.texture, dm2.strength, dm2.texture_coords = tex2, 0.18, "GLOBAL"
    ob.data.materials.append(mat)
    for poly in ob.data.polygons:
        poly.use_smooth = True
    ob.rotation_euler = (seed * 0.7, seed * 1.3, seed * 2.1)
    return ob


def make_lighthouse():
    c = LIGHTHOUSE
    rmat = rock_material()
    rnd = random.Random(5)
    rock("Headland", (c.x, c.y + 6, -6), (30, 24, 7), rmat, 1)
    rock("Headland west", (c.x - 26, c.y + 2, -5), (16, 14, 7), rmat, 2)
    rock("Headland east", (c.x + 24, c.y + 12, -6), (18, 16, 8), rmat, 3)
    for i in range(22):                                   # breakwater boulders running toward the harbour
        a = i / 21
        p = (c.x - 30 - a * 260, c.y - 40 - a * 30 + rnd.uniform(-3, 3), -1.2)
        rock(f"Boulder {i}", p, (rnd.uniform(4, 7), rnd.uniform(3.5, 5), rnd.uniform(2.2, 3.4)), rmat, i)
    white = material("Lighthouse paint", (0.82, 0.78, 0.70), roughness=0.55)
    t = white.node_tree
    tc = nd(t, "ShaderNodeTexCoord")
    stain = fbm(t, tc.outputs["Object"], 0.25, 8)
    mix = nd(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(mth(t, "MULTIPLY", stain, 0.35), mix.inputs["Factor"])
    mix.inputs["A"].default_value = (0.82, 0.78, 0.70, 1)
    mix.inputs["B"].default_value = (0.45, 0.40, 0.33, 1)
    t.links.new(mix.outputs["Result"], principled(white).inputs["Base Color"])
    base_z = 5.0
    prof = [(4.6, base_z - 4), (4.6, base_z), (4.2, base_z + 0.4)]
    for k in range(13):
        z = base_z + 0.4 + k * 2.6
        prof.append((4.2 - 1.55 * (k / 12) ** 1.1, z))
    tower = lathe("Lighthouse tower", prof, white, loc=c)
    top = base_z + 0.4 + 12 * 2.6
    dark = material("Lantern iron", (0.05, 0.06, 0.06), metallic=0.8, roughness=0.4)
    lathe("Gallery", [(2.45, top), (3.6, top + 0.15), (3.6, top + 0.55), (2.45, top + 0.6)], dark, loc=c)
    glass = material("Lantern glass", (1.0, 0.86, 0.6), roughness=0.05, glow=0.0)
    lantern = lathe("Lantern room", [(2.0, top + 0.6), (2.0, top + 3.4)], glass, loc=c)
    lathe("Lantern roof", [(2.4, top + 3.4), (1.6, top + 4.4), (0.5, top + 5.2), (0.05, top + 5.9)], dark, loc=c)
    for k in range(24):                                   # gallery railing posts
        a = 2 * math.pi * k / 24
        p0 = (c.x + 3.45 * math.cos(a), c.y + 3.45 * math.sin(a))
        tube(f"Rail post {k}", [(p0[0], p0[1], top + 0.55), (p0[0], p0[1], top + 1.6)], 0.035, dark)
    tube("Rail top", [(c.x + 3.45 * math.cos(2 * math.pi * k / 48), c.y + 3.45 * math.sin(2 * math.pi * k / 48), top + 1.6)
                      for k in range(49)], 0.04, dark)
    # sweeping beam: a long transparent cone
    beam = bpy.data.materials.new("Beam")
    beam.use_nodes = True
    bt = beam.node_tree
    for n in list(bt.nodes):
        bt.nodes.remove(n)
    out = nd(bt, "ShaderNodeOutputMaterial")
    tc = nd(bt, "ShaderNodeTexCoord")
    sep = nd(bt, "ShaderNodeSeparateXYZ")
    bt.links.new(tc.outputs["Generated"], sep.inputs[0])
    along = sep.outputs["Z"]                              # 0 at the lamp end of the cone
    lw = nd(bt, "ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.4
    edge = mth(bt, "SUBTRACT", 1.0, lw.outputs["Facing"], clamp=True)
    fall = mth(bt, "POWER", mth(bt, "SUBTRACT", 1.0, along, clamp=True), 2.5)
    power = value_node(bt, "Beam power", 0.0)
    em = nd(bt, "ShaderNodeEmission")
    em.inputs["Color"].default_value = (1.0, 0.88, 0.62, 1)
    bt.links.new(mth(bt, "MULTIPLY", mth(bt, "MULTIPLY", edge, fall), mth(bt, "MULTIPLY", power.outputs[0], 4.0)), em.inputs["Strength"])
    add = nd(bt, "ShaderNodeAddShader")
    tr = nd(bt, "ShaderNodeBsdfTransparent")
    bt.links.new(tr.outputs[0], add.inputs[0])
    bt.links.new(em.outputs[0], add.inputs[1])
    bt.links.new(add.outputs[0], out.inputs["Surface"])
    bpy.ops.mesh.primitive_cone_add(vertices=48, radius1=0.6, radius2=60, depth=900, end_fill_type="NOTHING")
    cone = bpy.context.active_object
    cone.name = "Beam cone"
    cone.data.materials.append(beam)
    cone.rotation_euler = (0, math.radians(90), 0)       # point along +x
    cone.location = (450, 0, 0)
    pivot = bpy.data.objects.new("Beam pivot", None)
    bpy.context.scene.collection.objects.link(pivot)
    pivot.location = (c.x, c.y, top + 2.0)
    cone.parent = pivot
    for poly in cone.data.polygons:
        poly.use_smooth = True
    ld = bpy.data.lights.new("Lamp", "POINT")
    ld.energy, ld.color, ld.shadow_soft_size = 0.0, (1.0, 0.85, 0.6), 0.6
    lamp = bpy.data.objects.new("Lamp", ld)
    bpy.context.scene.collection.objects.link(lamp)
    lamp.location = pivot.location
    return pivot, beam, glass, lamp, top


def make_coast():
    """Distant Karachi shore: a low headland band with port lights, plus moored boats."""
    rmat = rock_material()
    land = material("Shore land", (0.10, 0.09, 0.08), roughness=0.95)
    verts, faces = [], []
    n = 160
    rnd = random.Random(3)
    for i in range(n + 1):
        x = -1800 + 3600 * i / n
        y = 650 + 60 * math.sin(i * 0.21) + rnd.uniform(-10, 10)
        h = 6 + 10 * abs(math.sin(i * 0.13)) + rnd.uniform(0, 4)
        verts += [(x, y, -1), (x, y + 40, h), (x, y + 400, h + 5)]
    for i in range(n):
        a = 3 * i
        faces += [(a, a + 3, a + 4, a + 1), (a + 1, a + 4, a + 5, a + 2)]
    mesh_object("Shore", verts, faces, [land], smooth=True)
    lights = material("Port lights", (1.0, 0.72, 0.42), roughness=0.3, glow=18.0)
    pv, pf = [], []
    for i in range(260):
        x = rnd.uniform(-1700, 1700)
        y = 690 + 60 * math.sin((x + 1800) / 3600 * n * 0.21) + rnd.uniform(5, 160)
        z = rnd.uniform(6, 30)
        s = rnd.uniform(0.5, 1.2)
        k = len(pv)
        pv += [(x - s, y, z - s), (x + s, y, z - s), (x + s, y, z + s), (x - s, y, z + s)]
        pf.append((k, k + 1, k + 2, k + 3))
    mesh_object("Port lights", pv, pf, [lights])
    return lights


# ================================================================ sky, clouds, rain
def cloud_material(name, seed, lit, shadow, dark=False):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.blend_method = "BLEND"
    t = mat.node_tree
    for n in list(t.nodes):
        t.nodes.remove(n)
    out = nd(t, "ShaderNodeOutputMaterial")
    tc = nd(t, "ShaderNodeTexCoord")
    cover = value_node(t, "Cover", 0.5)
    glow = value_node(t, "Glow", 0.3)
    drift = value_node(t, "Drift", 0.0)
    shape = fbm(t, tc.outputs["Object"], 0.0045 if not dark else 0.0022, 10 if not dark else 5, 0.62 if not dark else 0.55, w=seed)
    n_node = shape.node
    t.links.new(drift.outputs[0], n_node.inputs["W"])
    sh = nd(t, "ShaderNodeVectorMath", operation="ADD")
    sh.inputs[1].default_value = (35.0, 0.0, 0.0)
    t.links.new(tc.outputs["Object"], sh.inputs[0])
    shifted = fbm(t, sh.outputs[0], 0.0045 if not dark else 0.0022, 10 if not dark else 5, 0.62 if not dark else 0.55, w=seed)
    t.links.new(drift.outputs[0], shifted.node.inputs["W"])
    lo = mth(t, "SUBTRACT", 1.0, cover.outputs[0])
    mask = nd(t, "ShaderNodeMapRange")
    t.links.new(shape, mask.inputs["Value"])
    t.links.new(lo, mask.inputs["From Min"])
    t.links.new(mth(t, "ADD", lo, 0.14 if not dark else 0.32), mask.inputs["From Max"])
    shade = mth(t, "ADD", 0.5, mth(t, "MULTIPLY", mth(t, "SUBTRACT", shape, shifted), 9.0), clamp=True)
    col = nd(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(shade, col.inputs["Factor"])
    col.inputs["A"].default_value = (*shadow, 1)
    col.inputs["B"].default_value = (*lit, 1)
    em = nd(t, "ShaderNodeEmission")
    t.links.new(col.outputs["Result"], em.inputs["Color"])
    t.links.new(glow.outputs[0], em.inputs["Strength"])
    tr = nd(t, "ShaderNodeBsdfTransparent")
    mix = nd(t, "ShaderNodeMixShader")
    t.links.new(mask.outputs["Result"], mix.inputs["Fac"])
    t.links.new(tr.outputs[0], mix.inputs[1])
    t.links.new(em.outputs[0], mix.inputs[2])
    t.links.new(mix.outputs[0], out.inputs["Surface"])
    return mat


def make_clouds():
    high = cloud_material("High clouds", 3.0, (1.0, 0.62, 0.50), (0.30, 0.32, 0.45))
    low = cloud_material("Storm clouds", 9.0, (0.30, 0.31, 0.34), (0.05, 0.055, 0.065), dark=True)
    for name, z, mat in (("High cloud layer", 1400, high), ("Storm layer", 520, low)):
        ob = mesh_object(name, [(-30000, -30000, z), (30000, -30000, z), (30000, 30000, z), (-30000, 30000, z)],
                         [(0, 3, 2, 1)], [mat])
        ob.visible_shadow = False
    return high, low


def make_rain(cam_parent):
    mat = bpy.data.materials.new("Rain")
    mat.use_nodes = True
    mat.blend_method = "BLEND"
    t = mat.node_tree
    for n in list(t.nodes):
        t.nodes.remove(n)
    out = nd(t, "ShaderNodeOutputMaterial")
    tc = nd(t, "ShaderNodeTexCoord")
    mp = nd(t, "ShaderNodeMapping", name="Rain fall")
    mp.inputs["Scale"].default_value = (140.0, 1.4, 1.0)
    mp.inputs["Rotation"].default_value = (0, 0, math.radians(8))
    t.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    n = nd(t, "ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = 1.0
    n.inputs["Detail"].default_value = 2.0
    t.links.new(mp.outputs["Vector"], n.inputs["Vector"])
    streak = mth(t, "SUBTRACT", n.outputs["Fac"], 0.66, clamp=True)
    amt = value_node(t, "Rain amount", 0.0)
    a = mth(t, "MULTIPLY", mth(t, "MULTIPLY", streak, 3.0), amt.outputs[0])
    em = nd(t, "ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.7, 0.75, 0.8, 1)
    em.inputs["Strength"].default_value = 0.35
    tr = nd(t, "ShaderNodeBsdfTransparent")
    mix = nd(t, "ShaderNodeMixShader")
    t.links.new(mth(t, "MINIMUM", a, 0.22), mix.inputs["Fac"])
    t.links.new(tr.outputs[0], mix.inputs[1])
    t.links.new(em.outputs[0], mix.inputs[2])
    t.links.new(mix.outputs[0], out.inputs["Surface"])
    planes = []
    for k, d in enumerate((2.5, 6.0)):
        ob = mesh_object(f"Rain {k}", [(-3 * d / 2.5, -5 * d / 2.5, -d), (3 * d / 2.5, -5 * d / 2.5, -d),
                                       (3 * d / 2.5, 5 * d / 2.5, -d), (-3 * d / 2.5, 5 * d / 2.5, -d)],
                         [(0, 1, 2, 3)], [mat])
        ob.visible_shadow = False
        ob.parent = cam_parent
        planes.append(ob)
    return mat


def make_sky(scene):
    sky = base.make_sky(scene)
    sky.altitude = 0
    sky.dust_density = 1.2
    sky.air_density = 1.0
    sd = bpy.data.lights.new("Sun", "SUN")
    sd.angle = math.radians(1.2)
    sun = bpy.data.objects.new("Sun", sd)
    scene.collection.objects.link(sun)
    fl = bpy.data.lights.new("Lightning", "AREA")
    fl.size, fl.energy, fl.color = 900, 0.0, (0.75, 0.82, 1.0)
    flash = bpy.data.objects.new("Lightning", fl)
    scene.collection.objects.link(flash)
    return sky, sun, flash


def finish(scene):
    scene.render.use_motion_blur = False
    scene.use_nodes = True
    tree = scene.node_tree
    layers = tree.nodes.get("Render Layers")
    comp = tree.nodes.get("Composite")
    vl = scene.view_layers[0]
    vl.use_pass_mist = True
    scene.world.mist_settings.start = 30
    scene.world.mist_settings.depth = 3500
    scene.world.mist_settings.falloff = "QUADRATIC"
    amt = tree.nodes.new("CompositorNodeMath")
    amt.operation = "MULTIPLY"
    amt.name = "Haze amount"
    amt.inputs[1].default_value = 0.5
    tree.links.new(layers.outputs["Mist"], amt.inputs[0])
    haze = tree.nodes.new("CompositorNodeMixRGB")
    haze.name = "Haze colour"
    haze.inputs[2].default_value = (0.5, 0.45, 0.42, 1)
    tree.links.new(amt.outputs[0], haze.inputs[0])
    tree.links.new(layers.outputs["Image"], haze.inputs[1])
    glare = tree.nodes.new("CompositorNodeGlare")
    glare.glare_type = "FOG_GLOW"
    glare.quality = "HIGH"
    glare.threshold = 1.0
    glare.size = 8
    glare.mix = -0.6
    tree.links.new(haze.outputs[0], glare.inputs["Image"])
    lens = tree.nodes.new("CompositorNodeLensdist")
    lens.inputs["Dispersion"].default_value = 0.01
    tree.links.new(glare.outputs["Image"], lens.inputs["Image"])
    tree.links.new(lens.outputs["Image"], comp.inputs["Image"])
    return amt, haze


# ================================================================ choreography
def shot_state(name, u, secs):
    """Boat position/heading/speed-driven state, camera, sun and weather for one shot (u in 0..1)."""
    t = u * secs
    st = dict(storm=0.0, rain=0.0, night=0.0, beam=0.0, sun_el=4.0, sun_dir=(0.3, 1.0), lantern=1.0,
              cover_hi=0.45, cover_lo=0.0, haze=0.45, haze_col=(0.55, 0.45, 0.42), wake=1.0, exposure=0.6,
              sea_rough=0.035, lens=35.0, port=1.0)
    if name == "harbour":
        go = smooth((t - 1.6) / 2.4)
        boat = Vector((-6.0 + 3.0 * go * go * 2.4, -10.0, 0.0))
        yaw = 0.0
        st.update(sun_el=-1.2, sun_dir=(1.0, 0.9), cover_hi=0.4, haze=0.45, haze_col=(0.32, 0.36, 0.48),
                  wake=go, exposure=2.3, lens=32)
        cam = boat + Vector((12.8 - 1.0 * u, -14.0 + 0.8 * u, 1.45))
        tgt = boat + Vector((0.5, 0.0, 1.9))
    elif name == "lighthouse":
        boat = Vector((LIGHTHOUSE.x - 70 + 7.0 * t, LIGHTHOUSE.y - 62, 0.0))
        yaw = 0.0
        st.update(sun_el=2.2, sun_dir=(0.25, 1.0), cover_hi=0.5, haze=0.45, haze_col=(0.62, 0.48, 0.44),
                  exposure=0.7, lens=30)
        away = (boat - LIGHTHOUSE).normalized()
        side = Vector((-away.y, away.x, 0))
        cam = boat + away * (30 - 5 * u) + side * 6 + Vector((0, 0, 2.4 + 0.8 * u))
        tgt = boat.lerp(LIGHTHOUSE + Vector((0, 0, 30)), 0.36)
    elif name == "opensea":
        boat = Vector((2400 + 8.0 * t, -300, 0.0))
        yaw = 0.0
        st.update(sun_el=14.0, sun_dir=(0.8, -0.3), cover_hi=0.42, haze=0.35, haze_col=(0.62, 0.62, 0.62),
                  exposure=-0.35, lens=30, port=0.0, lantern=0.0)
        a = 0.6 - 0.5 * u
        cam = boat + Vector((-26 * math.cos(a), -26 * math.sin(a), 17 - 3 * u))
        tgt = boat + Vector((4.0, 0, 0))
    elif name == "storm":
        k = smooth(u * 1.25)
        boat = Vector((5200 + 5.0 * t, -300, 0.0))
        yaw = 0.15 * math.sin(t * 0.9)
        st.update(storm=0.35 + 0.55 * k, rain=smooth((t - 1.6) / 1.5), sun_el=10.0 - 6 * u, sun_dir=(0.8, -0.3),
                  cover_hi=0.55, cover_lo=0.15 + 0.75 * k, haze=0.5 + 0.35 * k, haze_col=(0.30, 0.33, 0.36),
                  exposure=0.6 + 0.5 * k, lens=28, port=0.0, lantern=0.6 + 0.4 * k, sea_rough=0.06)
        cam = boat + Vector((3.0 - 6 * u, -19.0, 1.8))
        tgt = boat + Vector((0, 0, 1.6))
    elif name == "night":
        turn = smooth((t - 1.5) / 2.8)
        boat = Vector((LIGHTHOUSE.x - 1300, LIGHTHOUSE.y - 900, 0.0))
        to_l = (LIGHTHOUSE - boat).normalized()
        aim = math.atan2(to_l.y, to_l.x)
        turn = smooth((t - 0.4) / 3.0)
        yaw = aim - 0.55 * (1 - turn)
        st.update(storm=0.9, rain=1.0, night=1.0, beam=1.0, sun_el=-14, sun_dir=(0.8, -0.3), cover_hi=0.6,
                  cover_lo=0.9, haze=0.3, haze_col=(0.04, 0.05, 0.07), exposure=1.6, lens=30, port=0.35,
                  sea_rough=0.06)
        fwd = Vector((math.cos(yaw), math.sin(yaw), 0))
        cam = boat - fwd * 18 + Vector((0, 0, 5.2)) + Vector((-fwd.y, fwd.x, 0)) * 5
        tgt = boat + fwd * 40 + Vector((0, 0, 6))
    else:  # return
        boat = Vector((LIGHTHOUSE.x - 220 + 6.0 * t, LIGHTHOUSE.y - 150, 0.0))
        yaw = math.radians(170)
        boat = Vector((LIGHTHOUSE.x - 120 - 6.0 * t, LIGHTHOUSE.y - 120, 0.0))
        st.update(sun_el=3.0, sun_dir=(1.0, 0.6), cover_hi=0.38, haze=0.45, haze_col=(0.70, 0.52, 0.38),
                  beam=1.0 - smooth(u * 1.4), exposure=0.75, lens=32, lantern=0.7)
        fwd = Vector((math.cos(yaw), math.sin(yaw), 0))
        away = (boat - LIGHTHOUSE).normalized()
        side = Vector((-away.y, away.x, 0))
        cam = boat + away * (24 - 5 * u) - side * 5 + Vector((0, 0, 1.8))
        tgt = boat.lerp(LIGHTHOUSE + Vector((0, 0, 30)), 0.12)
    # waves move the boat
    amp = 0.12 + 1.1 * st["storm"]
    bob = Vector((0, 0, amp * 0.6 * math.sin(t * 1.9) + amp * 0.25 * math.sin(t * 3.3 + 1)))
    pitch = amp * 0.09 * math.sin(t * 1.9 + 0.8)
    roll = amp * 0.12 * math.sin(t * 1.4 + 0.3)
    st.update(boat=boat + bob, yaw=yaw, pitch=pitch, roll=roll, cam=cam + bob * 0.35, tgt=tgt + bob * 0.5)
    return st


def animate(scene, sea, ocean, boat, lantern_light, lantern_mat, wake_mat, beam_pivot, beam_mat, lamp, glass,
            port_lights, sky, sun, flash, high, low, rain_mat, haze_amt, haze_col):
    def key(sock_owner, path, value, frame):
        setattr(sock_owner, path, value)
        sock_owner.keyframe_insert(path, frame=frame)

    bg = scene.world.node_tree.nodes.get("Background")
    wake_v = wake_mat.node_tree.nodes["Wake amount"].outputs[0]
    beam_v = beam_mat.node_tree.nodes["Beam power"].outputs[0]
    rain_v = rain_mat.node_tree.nodes["Rain amount"].outputs[0]
    rain_map = rain_mat.node_tree.nodes["Rain fall"].inputs["Location"]
    hi = {k: high.node_tree.nodes[k].outputs[0] for k in ("Cover", "Glow", "Drift")}
    lo = {k: low.node_tree.nodes[k].outputs[0] for k in ("Cover", "Glow", "Drift")}
    sea_rough = sea.data.materials[0].node_tree.nodes["Sea rough"].outputs[0]
    lan_es = principled(lantern_mat).inputs["Emission Strength"]
    glass_es = principled(glass).inputs["Emission Strength"]
    port_es = principled(port_lights).inputs["Emission Strength"]
    frame, starts, path = 1, {}, []
    for name, secs in SHOTS:
        n = round(secs * FPS)
        starts[name] = (frame, n)
        data = bpy.data.cameras.new(f"Cam {name}")
        data.clip_start, data.clip_end = 0.1, 90000
        data.sensor_fit, data.sensor_height = "VERTICAL", 36
        cam = bpy.data.objects.new(f"Cam {name}", data)
        scene.collection.objects.link(cam)
        cam.rotation_mode = "QUATERNION"
        scene.timeline_markers.new(name, frame=frame).camera = cam
        if scene.camera is None:
            scene.camera = cam
        prev = None
        for k in range(n):
            u = k / max(1, n - 1)
            tg = (frame - 1) / FPS
            s = shot_state(name, u, secs)
            # camera
            data.lens = s["lens"]
            data.keyframe_insert("lens", frame=frame)
            cam.location = s["cam"]
            q = look_at(s["cam"], s["tgt"])
            if prev is not None and prev.dot(q) < 0:
                q.negate()
            cam.rotation_quaternion = q
            prev = q.copy()
            cam.keyframe_insert("location", frame=frame)
            cam.keyframe_insert("rotation_quaternion", frame=frame)
            # boat
            boat.location = s["boat"]
            boat.rotation_euler = (s["roll"], s["pitch"], s["yaw"])
            boat.keyframe_insert("location", frame=frame)
            boat.keyframe_insert("rotation_euler", frame=frame)
            # sea follows the boat, snapped to the tile so the swell does not slide
            tile = 60.0
            sea.location = (round(s["boat"].x / tile) * tile, round(s["boat"].y / tile) * tile, 0)
            sea.keyframe_insert("location", frame=frame)
            for attr, v in (("time", tg * 0.9 + 3.0), ("wave_scale", 0.25 + 4.0 * s["storm"]),
                            ("choppiness", 0.8 + 0.7 * s["storm"]), ("foam_coverage", 0.35 * s["storm"])):
                setattr(ocean, attr, v)
                sea.keyframe_insert(f'modifiers["Ocean"].{attr}', frame=frame)
            key(sea_rough, "default_value", s["sea_rough"], frame)
            far = bpy.data.objects[scene["far_sea"]]               # keep the flat far sea below the storm troughs
            far.location = (0, 0, -4.5 * s["storm"])
            far.keyframe_insert("location", frame=frame)
            key(wake_v, "default_value", s["wake"] * max(0.0, 1 - 2.5 * s["storm"]), frame)
            # sky and sun
            el = math.radians(s["sun_el"])
            dx, dy = s["sun_dir"]
            key(sky, "sun_elevation", max(el, math.radians(-8)), frame)
            key(sky, "sun_rotation", sun_rot(dx, dy), frame)
            sky_strength = 0.32 * (1 - 0.85 * s["night"]) * (1 - 0.55 * s["storm"])
            # lightning
            fl = sum(max(0.0, 1 - abs(tg - f) * 9) + 0.5 * max(0.0, 1 - abs(tg - f - 0.18) * 12) for f in FLASHES)
            fl *= 1.0 if s["storm"] > 0.5 else 0.0
            key(bg.inputs["Strength"], "default_value", sky_strength + 0.6 * fl, frame)
            key(flash.data, "energy", 4.0e6 * fl, frame)
            flash.location = s["boat"] + Vector((-300, 400, 900))
            flash.keyframe_insert("location", frame=frame)
            sd = Vector((dx, dy, 0)).normalized()
            sun_vec = Vector((sd.x * math.cos(el), sd.y * math.cos(el), math.sin(el)))
            sun.rotation_mode = "QUATERNION"
            sun.rotation_quaternion = (-sun_vec).to_track_quat("-Z", "Y")
            sun.keyframe_insert("rotation_quaternion", frame=frame)
            day = max(0.0, min(1.0, (s["sun_el"] + 2) / 8))
            key(sun.data, "energy", 2.0 * day * (1 - 0.8 * s["storm"]), frame)
            sun.data.color = (1.0, 0.72 + 0.2 * min(1, s["sun_el"] / 15), 0.52 + 0.35 * min(1, s["sun_el"] / 15))
            sun.data.keyframe_insert("color", frame=frame)
            # clouds
            key(hi["Cover"], "default_value", s["cover_hi"], frame)
            key(hi["Glow"], "default_value", (0.06 + 0.32 * day) * (1 - 0.7 * s["storm"]) * (1 - 0.8 * s["night"]), frame)
            key(hi["Drift"], "default_value", tg * 0.01, frame)
            key(lo["Cover"], "default_value", s["cover_lo"], frame)
            key(lo["Glow"], "default_value", 0.25 * (1 - 0.85 * s["night"]) + 1.6 * fl, frame)
            key(lo["Drift"], "default_value", 5 + tg * 0.03, frame)
            # rain
            key(rain_v, "default_value", s["rain"], frame)
            rain_map.default_value = (0.0, tg * 9.0, 0.0)
            rain_map.keyframe_insert("default_value", frame=frame)
            # lights
            key(lan_es, "default_value", 25.0 * s["lantern"], frame)
            if lantern_light:
                key(lantern_light.data, "energy", 60.0 * s["lantern"], frame)
            key(port_es, "default_value", 18.0 * s["port"], frame)
            key(beam_v, "default_value", s["beam"], frame)
            key(glass_es, "default_value", 30.0 * s["beam"], frame)
            key(lamp.data, "energy", 3.0e4 * s["beam"], frame)
            beam_pivot.rotation_euler = (0, 0, tg * 2 * math.pi / 6.0)
            beam_pivot.keyframe_insert("rotation_euler", frame=frame)
            # grading
            key(scene.view_settings, "exposure", s["exposure"], frame)
            key(haze_amt.inputs[1], "default_value", s["haze"], frame)
            key(haze_col.inputs[2], "default_value", (*s["haze_col"], 1), frame)
            path.append({"t": round(tg, 3), "shot": name, "storm": round(s["storm"], 3), "rain": round(s["rain"], 3),
                         "flash": round(fl, 3), "engine": round(1.0 if name != "harbour" else smooth((u * secs - 1.4) / 0.6), 3),
                         "cam_dist": round((s["cam"] - s["boat"]).length, 2)})
            frame += 1
    for fc in [*(scene.animation_data.action.fcurves if scene.animation_data and scene.animation_data.action else [])]:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
    scene.frame_start, scene.frame_end = 1, frame - 1
    return starts, path


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=Path("out"))
    p.add_argument("--mode", choices=("design", "preview", "full", "path"), default="design")
    p.add_argument("--frames", type=int, nargs=2)
    p.add_argument("--only")
    a = p.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    t0 = time.time()
    scene = bpy.context.scene
    for obj in list(scene.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    scene.camera = None
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.render.resolution_x, scene.render.resolution_y = W, H
    scene.render.resolution_percentage = 50 if a.mode == "preview" else 100
    scene.render.fps = FPS
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.03
    scene.cycles.samples = 16 if a.mode == "preview" else 64
    scene.cycles.max_bounces = 6
    scene.cycles.glossy_bounces = 3
    scene.cycles.transparent_max_bounces = 12
    scene.cycles.caustics_reflective = scene.cycles.caustics_refractive = False
    scene.cycles.use_light_tree = True
    scene.render.use_persistent_data = True

    sea, ocean, far_sea = make_sea()
    scene["far_sea"] = far_sea.name
    boat, lantern_light, lantern_mat = make_boat("Boat", lit=True)
    wake_mat = make_wake(boat)
    beam_pivot, beam_mat, glass, lamp, _top = make_lighthouse()
    port = make_coast()
    rnd = random.Random(11)
    for i, (x, y, yaw) in enumerate([(-34, 18, 0.4), (22, 30, -0.3), (-70, 46, 1.2), (48, 58, 2.8), (-12, 70, -1.6)]):
        moored, _, _ = make_boat(f"Moored {i}", lit=False)
        moored.location = (x, y, -0.05)
        moored.rotation_euler = (rnd.uniform(-0.02, 0.02), rnd.uniform(-0.02, 0.02), yaw)
    sky, sun, flash = make_sky(scene)
    haze_amt, haze_col = finish(scene)
    high, low = make_clouds()
    rig = bpy.data.objects.new("Rain rig", None)
    scene.collection.objects.link(rig)
    rain_mat = make_rain(rig)
    starts, path = animate(scene, sea, ocean, boat, lantern_light, lantern_mat, wake_mat, beam_pivot, beam_mat, lamp,
                           glass, port, sky, sun, flash, high, low, rain_mat, haze_amt, haze_col)
    # rain planes ride with whichever camera is active
    for name, (first, n) in starts.items():
        c = bpy.data.objects[f"Cam {name}"]
        con = rig.constraints.new("COPY_TRANSFORMS")
        con.target = c
        con.influence = 0.0
        for f, v in ((first - 1, 0.0), (first, 1.0), (first + n - 1, 1.0), (first + n, 0.0)):
            con.influence = v
            con.keyframe_insert("influence", frame=max(1, f))
    print(f"Scene built in {time.time() - t0:.1f}s, {scene.frame_end} frames")
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    (out / "path.json").write_text(json.dumps({"fps": FPS, "frames": path, "shots": starts}))
    if a.mode == "path":
        return
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_depth = "8"
    names = [s[0] for s in SHOTS]
    if a.mode == "design":
        pick = {"storm": 0.70, "night": 0.70}
        for nm in (a.only.split(",") if a.only else names):
            first, n = starts[nm]
            f = first + int(n * pick.get(nm, 0.55))
            if nm == "storm":
                f = round(FLASHES[0] * FPS) + 1
            scene.frame_set(f)
            scene.render.filepath = str(out / f"design_{names.index(nm) + 1:02d}_{nm}.png")
            t1 = time.time()
            bpy.ops.render.render(write_still=True)
            print(f"RENDERED {nm} frame {f} in {time.time() - t1:.1f}s")
        return
    first, last = a.frames if a.frames else (scene.frame_start, scene.frame_end)
    scene.frame_start, scene.frame_end = first, min(last, scene.frame_end)
    scene.render.filepath = str(out / "f_####")
    bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    main()
