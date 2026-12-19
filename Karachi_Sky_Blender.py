"""Karachi Sky V2 — self-contained Blender 4.3+ animation.
In Blender: Scripting > Open > Run Script, then Render > Render Animation.
In a terminal:
    blender -b --python-exit-code 1 --python Karachi_Sky_Blender_V2.py -- --render
    blender -b --python-exit-code 1 --python Karachi_Sky_Blender_V2.py -- --preview --render
"""
from __future__ import annotations

import argparse
import math
import random
import sys
from pathlib import Path

import _cycles
import bmesh
import bpy
from mathutils import Euler, Vector

JET_NAME = "YASIR JALAL"
FPS = 24
SHOT_SECONDS = (5, 5, 5, 4, 6, 5)


def material(name, color, metallic=0.0, roughness=0.45, glow=0.0):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Metallic"].default_value = metallic
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Emission Color"].default_value = (*color, 1)
    shader.inputs["Emission Strength"].default_value = glow
    return mat


def mesh_object(name, verts, faces, materials, indices=None, parent=None, smooth=False):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    for mat in materials:
        mesh.materials.append(mat)
    for i, poly in enumerate(mesh.polygons):
        poly.use_smooth = smooth
        if indices is not None:
            poly.material_index = indices[i]
    obj.parent = parent
    return obj


def append_box(verts, faces, indices, center, size, mat_index=0):
    x, y, z = center
    a, b, c = (value / 2 for value in size)
    first = len(verts)
    verts.extend((x + dx, y + dy, z + dz) for dx, dy, dz in (
        (-a,-b,-c), (a,-b,-c), (a,b,-c), (-a,b,-c),
        (-a,-b,c), (a,-b,c), (a,b,c), (-a,b,c),
    ))
    for face in ((0,3,2,1), (4,5,6,7), (0,1,5,4), (1,2,6,5),
                 (2,3,7,6), (3,0,4,7)):
        faces.append(tuple(first + k for k in face))
        indices.append(mat_index)


def box(name, center, size, mat):
    verts, faces, ids = [], [], []
    append_box(verts, faces, ids, center, size)
    return mesh_object(name, verts, faces, [mat], ids)


def sphere(name, position, scale, mat, parent=None, *, segments=24):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segments, ring_count=segments // 2, location=position)
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale
    obj.parent = parent
    obj.data.materials.append(mat)
    for face in obj.data.polygons:
        face.use_smooth = True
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
            faces.append((a+k, a+(k+1)%4, a+(k+1)%4+4, a+k+4))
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


def make_jet():
    scene = bpy.context.scene
    root = bpy.data.objects.new("Jet • animated flight path", None)
    scene.collection.objects.link(root)
    white = material("Pearl fuselage", (0.73, 0.79, 0.86), 0.32, 0.26)
    navy = material("Midnight blue livery", (0.012, 0.036, 0.093), 0.4, 0.25)
    gold = material("Warm gold trim", (0.83, 0.48, 0.10), 0.48, 0.3)
    glass = material("Blue-black glass", (0.018, 0.052, 0.082), 0.38, 0.17)
    windshield = material("Smoke teal windshield", (.053,.143,.183), .49, .14)
    rim = material("Brushed alloy", (0.48, 0.57, 0.65), 0.7, 0.25)
    dark = material("Engine interior", (0.016, 0.019, 0.022), 0.4, 0.49)
    red = material("Port navigation light", (1.0, 0.025, 0.02), glow=5)
    green = material("Starboard navigation light", (0.016, 1, 0.42), glow=5)
    lamp = material("White wing light", (0.8, 0.92, 1), glow=4)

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
                y = ry * math.sqrt(max(0, 1 - (z / rz)**2))
                return x, side * (y + gap), z
        raise ValueError("Aircraft surface feature is outside the fuselage")

    def cabin_pane(name, x, z, width, height, side, gap, mat):
        # Triangles retain the curved silhouette and keep the glass flush with the paint.
        verts = [hull_surface(x, z, side, gap)]
        for j in range(28):
            angle = math.tau * j / 28
            verts.append(hull_surface(x + width*math.cos(angle),
                                      z + height*math.sin(angle), side, gap))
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

    lathe("Flight deck and fuselage", profile,
          (0, 0, 0), [white, navy, gold], root, hull_material, steps=96)

    for side in (-1, 1):
        def wing_section(leading, trailing, y, z, thickness):
            y *= side
            return ((leading, y, z), (trailing, y, z),
                    (trailing, y, z-thickness), (leading, y, z-thickness))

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
        # A continuous annular nacelle leaves a visible intake instead of a capped cylinder.
        lathe(f"Nacelle {side}", [
            (-1.19,.31,.31), (-.98,.52,.52), (-.2,.69,.69), (.9,.69,.69),
            (1.41,.58,.58), (1.44,.48,.48), (.95,.45,.45), (-.4,.33,.33),
            (-1.19,.25,.25),
        ], (-4.35, side*1.5, .39), [navy, rim, dark, gold], root,
            lambda i, angle: (1, 1, 0, 0, 3, 2, 2, 2)[i])
        sphere(f"Intake spinner {side}", (-3.55, side*1.5, .39), (.27,.12,.12), rim, root)
        for j in range(8):
            x = 2.65 - j * .82
            cabin_pane(f"Cabin trim {side}.{j}", x, .39, .151, .174, side, .012, rim)
            cabin_pane(f"Cabin glass {side}.{j}", x, .39, .129, .151, side, .019, glass)
        for index, corners in enumerate((
            ((3.97,.39),(4.65,.41),(4.76,.68),(4.02,.70)),
            ((4.72,.41),(5.3,.35),(5.22,.52),(4.84,.67)),
            ((5.35,.34),(5.79,.28),(5.68,.39),(5.29,.51)),
        )):
            # Match the panel curvature across the nose, including the center of the pane.
            center_x = sum(pair[0] for pair in corners) / 4
            center_z = sum(pair[1] for pair in corners) / 4
            points = [hull_surface(center_x, center_z, side, .028)]
            for j, (x,z) in enumerate(corners):
                qx,qz = corners[(j+1)%4]
                points.extend(hull_surface(x+(qx-x)*k/6, z+(qz-z)*k/6, side, .028)
                              for k in range(6))
            faces = [(0,j+1,(j+1)%24+1) for j in range(24)]
            if side > 0:
                faces = [face[::-1] for face in faces]
            mesh_object(f"Flight deck pane {side}.{index}", points, faces, [windshield], parent=root)
        for wing_y in (2.9, 4.5, 5.8):
            w = wing_y * side
            airfoil(f"Flap track fairing {side}.{wing_y}", [
                ((-2.35,w-.08,-.20),(-3.58,w-.08,-.20),
                 (-3.58,w+.08,-.20),(-2.35,w+.08,-.20)),
                ((-2.71,w-.04,-.40),(-3.45,w-.04,-.38),
                 (-3.45,w+.04,-.38),(-2.71,w+.04,-.40)),
            ], rim, root)
        sphere(f"Wingtip lamp {side}", (-2.72, side*8.13, .83),
               (.105,.10,.08), red if side < 0 else green, root)
        sphere(f"Landing light {side}", (.16, side*3.36, -.17), (.14,.16,.10), lamp, root)
        lettering = bpy.data.curves.new(f"Livery letters {side}", "FONT")
        lettering.body = JET_NAME
        lettering.align_x = "CENTER"
        lettering.size = .42
        lettering.extrude = .002
        text = bpy.data.objects.new(f"Livery {side}", lettering)
        scene.collection.objects.link(text)
        text.parent = root
        text.location = (1.12, side*1.045, -.04)
        text.rotation_euler = (math.pi/2, 0, 0 if side < 0 else math.pi)
        lettering.materials.append(white)

    airfoil("Swept vertical stabilizer", [
        ((-3.75,-.16,.45), (-7.03,-.16,.45), (-7.03,.16,.45), (-3.75,.16,.45)),
        ((-5.09,-.085,2.98), (-7.02,-.085,2.98), (-7.02,.085,2.98), (-5.09,.085,2.98)),
    ], navy, root)
    for side in (-1, 1):
        stripe = [(-4.76, side*.162,.75),(-5.27,side*.135,1.05),
                  (-7.02,side*.135,1.74),(-7.02,side*.14,1.52)]
        mesh_object(f"Gold tail sweep {side}", stripe, [(0,1,2,3)], [gold], parent=root)
    return root


def make_city(seed=28):
    randomizer = random.Random(seed)
    land = material("Coastal ground", (.033,.047,.051), roughness=.92)
    road = material("City asphalt", (.014,.020,.027), roughness=.84)
    lit_road = material("Amber median lights", (1,.39,.075), glow=1.8)
    facade = [
        material("Limestone", (.24,.23,.22)),
        material("Blue concrete", (.10,.145,.17)),
        material("Warm concrete", (.19,.15,.13)),
    ]
    windows = [
        material("Window lights • amber", (1,.43,.12), glow=2.4),
        material("Window lights • ivory", (.62,.81,1), glow=1.35),
    ]
    for i, facade_mat in enumerate(facade):
        nodes = facade_mat.node_tree.nodes
        links = facade_mat.node_tree.links
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 1.85
        noise.inputs["Detail"].default_value = 3
        links.new(nodes.new("ShaderNodeTexCoord").outputs["Object"], noise.inputs["Vector"])
        tone = nodes.new("ShaderNodeMixRGB")
        tone.blend_type = "MULTIPLY"
        tone.inputs[1].default_value = facade_mat.diffuse_color
        tone.inputs[2].default_value = (.41,.46,.50,1)
        links.new(noise.outputs["Fac"], tone.inputs[0])
        links.new(tone.outputs[0], nodes.get("Principled BSDF").inputs["Base Color"])
    box("Coastal land", (5,198,-.62), (700,378,1.2), land)
    verts, faces, ids = [], [], []
    lamps, lamp_faces, lamp_ids = [], [], []
    for col in range(-19, 20):
        x = col * 17
        for row in range(18):
            y = 20 + row * 17
            if abs(x-72) < 30 and 10 < y < 62:
                continue
            if randomizer.random() < (.20 if (col//3 + row//2) % 4 == 0 else .08):
                continue
            for offset in (-4.6, 4.6):
                bx = x + offset + randomizer.uniform(-.9,.9)
                by = y + randomizer.uniform(-2.6,2.6)
                w = randomizer.uniform(4.0,6.9)
                d = randomizer.uniform(4.6,9.7)
                district = 0.62 + .62*math.sin(col*.37 + row*.23)**2
                h = randomizer.uniform(2.1,9.4) * district
                if randomizer.random() < .045 and row > 2:
                    h *= 2.1
                append_box(verts, faces, ids, (bx,by,h/2), (w,d,h),
                           randomizer.randrange(len(facade)))
                append_box(verts, faces, ids, (bx,by,h+.16), (w+.16,d+.16,.32), 1)
                append_box(verts, faces, ids, (bx+w*.16,by-d*.15,h+.47), (w*.32,d*.31,.8), 1)
                if h >= 8:
                    append_box(verts, faces, ids, (bx,by,h*.5), (w+.16,d+.12,.13), 1)
                    append_box(verts, faces, ids, (bx-w*.22,by+d*.22,h+.59),
                               (.39,.39,1.18), 2)
                for floor in range(1, int(h)):
                    for along in (-.32, 0, .32):
                        if randomizer.random() < .43:
                            color = randomizer.randrange(2)
                            append_box(lamps,lamp_faces,lamp_ids,
                                       (bx+along*w,by-d/2-.025,floor+.2), (.42,.05,.25), color)
                            append_box(lamps,lamp_faces,lamp_ids,
                                       (bx+w/2+.025,by+along*d,floor+.2), (.05,.42,.25), color)
    mesh_object("City blocks • procedural", verts, faces, facade, ids)
    mesh_object("Lit windows • procedural", lamps, lamp_faces, windows, lamp_ids)
    verts, faces, ids = [], [], []
    for row in (0, 1, 3, 6, 10, 14):
        y = 13 + row * 17
        append_box(verts, faces, ids, (0,y,.025), (650,2.9,.075), 0)
        for x in range(-322, 325, 4):
            append_box(verts, faces, ids, (x,y,.07), (1.0,.095,.04), 1)
    for col in (-14, -8, -2, 3, 8, 14):
        x = col*17 + 8.25
        append_box(verts, faces, ids, (x,158,.026), (3,294,.07), 0)
        for y in range(14, 303, 5):
            append_box(verts, faces, ids, (x,y,.07), (.09,1,.045), 1)
    for x,y,h,w in ((44,89,29,6), (109,104,23,8), (-37,64,26,7),
                    (-18,133,32,8), (143,154,35,8), (129,124,24,7),
                    (164,169,21,8), (34,182,22,7)):
        append_box(verts, faces, ids, (x,y,h/2), (w,w*.64,h), 0)
        append_box(verts, faces, ids, (x,y,h+.22), (w+.16,w*.64+.16,.44), 0)
        for floor in range(2, h-1):
            for bay in (-.32,-.10,.12,.34):
                if randomizer.random() < .55:
                    append_box(verts, faces, ids, (x+w*bay,y-w*.32-.035,floor),
                               (.35,.045,.18), 1)
    mesh_object("Boulevards, road lights and distant towers", verts, faces, [road,lit_road], ids)


def make_landmark():
    stone = material("Monument • ivory stone", (.76,.74,.66), roughness=.36)
    shadow = material("Monument • doorway", (.029,.067,.085), roughness=.52)
    warm = material("Monument • path lights", (1,.48,.16), glow=2.7)
    x, y = 72, 34
    for step in range(7):
        inset = step*.39
        box(f"Monument stair {step}", (x,y,.085 + .165*step),
            (34-2*inset,27-2*inset,.17), stone)
    box("Monument platform", (x,y,1.15), (29.2,22.3,.29), stone)
    box("Monument podium", (x,y,1.74), (23,18,1.1), stone)
    box("Monument walls", (x,y,6.05), (15,12,8.1), stone)
    sphere("Monument dome", (x,y,10.15), (5.15,5.15,4.55), stone, segments=64)
    sphere("Monument finial", (x,y,14.72), (.10,.10,.48), warm)
    arch = [(x-2.35,y-6.012,2.28), (x+2.35,y-6.012,2.28)]
    arch.extend((x+2.35*math.cos(t*math.pi/24), y-6.012,
                 6.65+2.65*math.sin(t*math.pi/24)) for t in range(25))
    mesh_object("Inset arched entrance", arch, [tuple(range(len(arch)))], [shadow])
    box("Amber door panels", (x,y-6.04,3.7), (2.15,.04,2.8), warm)
    for column in range(-4,5):
        box("Door grille vertical", (x+.22*column,y-6.07,3.7), (.026,.038,2.8), shadow)
    for row in range(-5,6):
        box("Door grille horizontal", (x,y-6.07,3.7+.22*row), (2.15,.038,.026), shadow)
    verts, faces, ids = [], [], []
    for i in range(-14,15):
        append_box(verts, faces, ids, (x+i,y-10.8,1.29), (.22,.22,.09))
    mesh_object("Platform path lights", verts, faces, [warm], ids)


def make_ocean():
    water = material("Arabian Sea • stylized", (.008,.079,.122), .32, .27)
    node_tree = water.node_tree
    nodes, links = node_tree.nodes, node_tree.links
    coords = nodes.new("ShaderNodeTexCoord")
    stretch = nodes.new("ShaderNodeVectorMath")
    stretch.operation = "MULTIPLY"
    stretch.inputs[1].default_value = (.22, 1.45, 1)
    links.new(coords.outputs["Object"], stretch.inputs[0])
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = .42
    noise.inputs["Detail"].default_value = 3
    links.new(stretch.outputs["Vector"], noise.inputs["Vector"])
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = .19
    ramp.color_ramp.elements[0].color = (.004,.029,.064,1)
    ramp.color_ramp.elements[1].position = .82
    ramp.color_ramp.elements[1].color = (.031,.123,.186,1)
    links.new(noise.outputs["Fac"], ramp.inputs[0])
    shader = nodes.get("Principled BSDF")
    links.new(ramp.outputs[0], shader.inputs["Base Color"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = .28
    bump.inputs["Distance"].default_value = .18
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs[0], shader.inputs["Normal"])
    mesh_object("Sea surface", [(-5000,-5000,-.12), (5000,-5000,-.12),
                                (5000,5000,-.12), (-5000,5000,-.12)],
                [(0,1,2,3)], [water])

    foam = material("Coastal surf", (.12,.22,.24), roughness=.72)
    nodes, links = foam.node_tree.nodes, foam.node_tree.links
    surf_noise = nodes.new("ShaderNodeTexNoise")
    surf_noise.inputs["Scale"].default_value = 1.9
    surf_noise.inputs["Detail"].default_value = 3.7
    links.new(nodes.new("ShaderNodeTexCoord").outputs["Object"], surf_noise.inputs["Vector"])
    surf_color = nodes.new("ShaderNodeValToRGB")
    surf_color.color_ramp.elements[0].position = .36
    surf_color.color_ramp.elements[0].color = (.014,.064,.092,1)
    surf_color.color_ramp.elements[1].position = .74
    surf_color.color_ramp.elements[1].color = (.33,.44,.46,1)
    links.new(surf_noise.outputs["Fac"], surf_color.inputs[0])
    links.new(surf_color.outputs[0], nodes.get("Principled BSDF").inputs["Base Color"])
    verts, faces = [], []
    for band in range(3):
        offset = len(verts)
        for i in range(181):
            x = -360 + i*4
            y = 8.1 - band*1.85 + 1.13*math.sin(x*.051+band*.4) + .35*math.sin(x*.19)
            width = .13 + (.68-band*.14)*math.sin(x*.12+band)**2
            verts.extend(((x,y-width,.012), (x,y+width,.012)))
            if i:
                k = offset + i*2
                faces.append((k-2,k,k+1,k-1))
    mesh_object("Long coastal surf bands", verts, faces, [foam])


def make_sky(scene):
    world = bpy.data.worlds.new("Sunset sky with procedural clouds")
    scene.world = world
    world.use_nodes = True
    nodes, links = world.node_tree.nodes, world.node_tree.links
    coords = nodes.new("ShaderNodeTexCoord")
    separate = nodes.new("ShaderNodeSeparateXYZ")
    links.new(coords.outputs["Normal"], separate.inputs[0])
    height = nodes.new("ShaderNodeMath")
    height.operation = "ABSOLUTE"
    links.new(separate.outputs["Z"], height.inputs[0])
    gradient = nodes.new("ShaderNodeValToRGB")
    ramp = gradient.color_ramp
    ramp.elements[0].color = (.95,.39,.125,1)
    ramp.elements[1].position = .62
    ramp.elements[1].color = (.03,.085,.19,1)
    ramp.elements.new(.17).color = (.26,.25,.30,1)
    links.new(height.outputs[0], gradient.inputs[0])
    stretch = nodes.new("ShaderNodeVectorMath")
    stretch.operation = "MULTIPLY"
    stretch.inputs[1].default_value = (1,1,2.6)
    links.new(coords.outputs["Normal"], stretch.inputs[0])
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 7.2
    noise.inputs["Detail"].default_value = 4.5
    noise.inputs["Roughness"].default_value = .62
    noise.inputs["Distortion"].default_value = .45
    links.new(stretch.outputs["Vector"], noise.inputs["Vector"])
    clouds = nodes.new("ShaderNodeValToRGB")
    clouds.color_ramp.elements[0].position = .38
    clouds.color_ramp.elements[0].color = (.019,.039,.105,1)
    clouds.color_ramp.elements[1].position = .67
    clouds.color_ramp.elements[1].color = (.86,.43,.24,1)
    clouds.color_ramp.elements.new(.49).color = (.12,.107,.146,1)
    clouds.color_ramp.elements.new(.58).color = (.51,.218,.156,1)
    links.new(noise.outputs["Fac"], clouds.inputs[0])
    mix = nodes.new("ShaderNodeMixRGB")
    mix.inputs[0].default_value = .71
    links.new(gradient.outputs["Color"], mix.inputs[1])
    links.new(clouds.outputs["Color"], mix.inputs[2])
    bg = nodes.get("Background")
    bg.inputs["Strength"].default_value = .85
    links.new(mix.outputs[0], bg.inputs["Color"])

    sun_disc = material("Sun disc", (1,.48,.12), glow=9)
    sphere("Sun on distant horizon", (560,255,105), (10,10,10), sun_disc)
    for name, kind, position, target, color, energy, size in [
        ("Warm low sun","SUN",(50,-28,31),(0,0,0),(1,.68,.43),3.0,.105),
        ("Cool sky fill","SUN",(-30,10,27),(0,0,0),(.46,.65,1),.69,.2),
        ("Monument floodlight","AREA",(72,15,8),(72,34,8),(1,.65,.32),4200,10),
    ]:
        light = bpy.data.lights.new(name, kind)
        light.color, light.energy = color, energy
        if kind == "SUN":
            light.angle = size
        else:
            light.shape, light.size = "DISK", size
        obj = bpy.data.objects.new(name, light)
        scene.collection.objects.link(obj)
        obj.location = position
        obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z","Y").to_euler()


def flight(t):
    p = Vector((
        -132 + 253*t,
        -29 + 90*t - 18*math.sin(math.tau*t),
        22 + 42*t**2.8 + 3.6*math.sin(math.pi*t*2),
    ))
    yaw = math.atan2(90 - 18*math.tau*math.cos(math.tau*t), 253)
    pitch = math.atan2(117.6*t**1.8 + 7.2*math.pi*math.cos(math.tau*t), 253)
    bank = .31*math.sin(math.tau*t) - .14*math.sin(2*math.tau*t)
    return p, Euler((bank, -pitch, yaw), "XYZ")


def animate(scene, jet, shot_seconds):
    # Per-shot local camera offsets, horizontal lens in mm, and look-ahead.
    shots = [
        ("01 • Over the coast", (8,-28,3), (6,-25,2), 47, (1.1,0,.25)),
        ("02 • Rear aerial", (-18,-17,12), (-21,-12,15), 39, (2.1,0,-1.8)),
        ("03 • Wing and city", (1,-11,2.8), (-.8,-11.5,3.5), 28, (6.5,7,-5)),
        ("04 • Monument flyby", (0,0,0), (0,0,0), 42, (0,0,0)),
        ("05 • Sunset banking shot", (2,29,6), (-11,27,10), 52, (1,0,.3)),
        ("06 • Climb into the sunset", (-24,-16,4), (-51,-19,6), 46, (9,0,5)),
    ]
    total = FPS * sum(shot_seconds)
    scene.frame_start, scene.frame_end = 1, total
    frame = 1
    for i, (name, start, end, lens, target) in enumerate(shots):
        data = bpy.data.cameras.new(name)
        data.lens = lens
        data.clip_end = 1800
        camera = bpy.data.objects.new(name, data)
        scene.collection.objects.link(camera)
        marker = scene.timeline_markers.new(name, frame=frame)
        marker.camera = camera
        length = FPS * shot_seconds[i]
        previous = None
        for shot_frame in range(length):
            full_length = SHOT_SECONDS[i] * FPS
            sampled_frame = (full_length - length) // 2 + shot_frame
            t = (sum(SHOT_SECONDS[:i])*FPS + sampled_frame) / (sum(SHOT_SECONDS)*FPS - 1)
            u = sampled_frame / (full_length - 1)
            position, attitude = flight(t)
            jet.location, jet.rotation_euler = position, attitude
            jet.keyframe_insert("location", frame=frame)
            jet.keyframe_insert("rotation_euler", frame=frame)
            if i == 3:
                camera.location = Vector((47,-6,14)).lerp(Vector((66,-4,10)), u)
                focus = Vector((72,34,7.1))
            else:
                matrix = Euler((0,0,attitude.z),"XYZ").to_matrix()
                camera.location = position + matrix @ Vector(start).lerp(Vector(end),u)
                focus = position + matrix @ Vector(target)
            rotation = (focus-camera.location).to_track_quat("-Z","Y")
            if previous is not None and previous.dot(rotation) < 0:
                rotation.negate()
            previous = rotation.copy()
            camera.rotation_mode = "QUATERNION"
            camera.rotation_quaternion = rotation
            camera.keyframe_insert("location", frame=frame)
            camera.keyframe_insert("rotation_quaternion", frame=frame)
            frame += 1
        if i == 0:
            scene.camera = camera


def finish_image(scene):
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = .36
    scene.use_nodes = True
    tree = scene.node_tree
    layers = tree.nodes.get("Render Layers")
    output = tree.nodes.get("Composite")
    scene.view_layers[0].use_pass_z = True
    distance = tree.nodes.new("CompositorNodeMapRange")
    distance.use_clamp = True
    distance.inputs[1].default_value = 32
    distance.inputs[2].default_value = 210
    distance.inputs[3].default_value = 0
    distance.inputs[4].default_value = .51
    tree.links.new(layers.outputs["Depth"], distance.inputs[0])
    sky_mask = tree.nodes.new("CompositorNodeMath")
    sky_mask.operation = "LESS_THAN"
    sky_mask.inputs[1].default_value = 1790
    tree.links.new(layers.outputs["Depth"], sky_mask.inputs[0])
    haze_strength = tree.nodes.new("CompositorNodeMath")
    haze_strength.operation = "MULTIPLY"
    tree.links.new(distance.outputs[0], haze_strength.inputs[0])
    tree.links.new(sky_mask.outputs[0], haze_strength.inputs[1])
    haze = tree.nodes.new("CompositorNodeMixRGB")
    haze.inputs[2].default_value = (.16,.185,.235,1)
    tree.links.new(haze_strength.outputs[0], haze.inputs[0])
    tree.links.new(layers.outputs["Image"], haze.inputs[1])
    glare = tree.nodes.new("CompositorNodeGlare")
    glare.glare_type = "FOG_GLOW"
    glare.quality = "MEDIUM"
    glare.threshold = 2.2
    glare.size = 7
    glare.mix = -.82
    tree.links.new(haze.outputs[0], glare.inputs["Image"])
    tree.links.new(glare.outputs["Image"], output.inputs["Image"])


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path.home() / "Karachi_Sky_Render")
    parser.add_argument("--preview", action="store_true", help="12 seconds at 960×540")
    parser.add_argument("--render", action="store_true", help="render the full animation to MP4")
    parser.add_argument("--still", type=int, help="render a single frame to PNG")
    parser.add_argument("--engine", choices=("eevee","cycles"), default="eevee")
    options = parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    if options.render and options.still is not None:
        parser.error("--render and --still are mutually exclusive")
    return options


def main():
    args = arguments()
    scene = bpy.data.scenes.new("Karachi Sky")
    bpy.context.window.scene = scene
    scene.render.engine = "CYCLES" if args.engine == "cycles" else "BLENDER_EEVEE_NEXT"
    scene.render.resolution_x = 960 if args.preview else 1280
    scene.render.resolution_y = 540 if args.preview else 720
    scene.render.resolution_percentage = 100
    scene.render.fps = FPS
    scene.view_settings.view_transform = "AgX"
    denoise = bool(getattr(_cycles, "with_openimagedenoise", False))
    scene.cycles.use_denoising = denoise
    scene.cycles.adaptive_threshold = .055 if args.preview else .032
    scene.cycles.samples = (24 if args.preview else 48) if denoise else (64 if args.preview else 96)
    scene.eevee.taa_render_samples = 16 if args.preview else 48
    finish_image(scene)

    make_ocean()
    make_city()
    make_landmark()
    make_sky(scene)
    jet = make_jet()
    animate(scene, jet, (2,2,2,2,2,2) if args.preview else SHOT_SECONDS)
    scene.frame_set(1)

    output = args.output.expanduser().resolve()
    output.mkdir(exist_ok=True, parents=True)
    prefix = "Karachi_Sky_V2_Preview" if args.preview else "Karachi_Sky_V2"
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.constant_rate_factor = "HIGH"
    scene.render.filepath = str(output / prefix)
    project = output / f"{prefix}.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(project), copy=True)
    print(f"Saved {project} ({scene.frame_end} frames at {FPS} fps)")
    if args.still is not None:
        if not scene.frame_start <= args.still <= scene.frame_end:
            raise ValueError(f"Frame must be between {scene.frame_start} and {scene.frame_end}")
        scene.frame_set(args.still)
        scene.render.image_settings.file_format = "PNG"
        scene.render.filepath = str(output / f"{prefix}_{args.still:04d}.png")
        bpy.ops.render.render(write_still=True)
    elif args.render:
        bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    main()
