"""Jetty, lanterns, birds, palms and flags for Three Lights. All geometry is built in code."""
from __future__ import annotations

from common import *  # noqa: F401,F403

JETTY_X0, JETTY_X1, DECK_Z, JETTY_W = -4.0, 38.0, 2.4, 3.2
LANTERN_X = (9.0, 12.8, 16.6)
ARM_H = 1.75


def plank_material():
    mat = material("Jetty planks", (0.30, 0.22, 0.15), roughness=0.8)
    t = mat.node_tree
    p = principled(mat)
    tc = nd(t, "ShaderNodeTexCoord")
    mp = nd(t, "ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (9.0, 1.0, 9.0)
    t.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    grain = fbm(t, mp.outputs["Vector"], 3.0, 9, 0.65)
    sep = nd(t, "ShaderNodeSeparateXYZ")
    t.links.new(tc.outputs["Object"], sep.inputs[0])
    cell = mth(t, "FLOOR", mth(t, "DIVIDE", sep.outputs["X"], 0.235))
    wn = nd(t, "ShaderNodeTexWhiteNoise", noise_dimensions="1D")
    t.links.new(cell, wn.inputs["W"])
    tone = mth(t, "ADD", 0.65, mth(t, "MULTIPLY", wn.outputs["Value"], 0.55))
    col = nd(t, "ShaderNodeValToRGB")
    col.color_ramp.elements[0].color = (0.10, 0.07, 0.05, 1)
    col.color_ramp.elements[1].color = (0.46, 0.35, 0.25, 1)
    t.links.new(mth(t, "MULTIPLY", mth(t, "ADD", 0.45, mth(t, "MULTIPLY", grain, 0.55)), tone), col.inputs[0])
    t.links.new(col.outputs["Color"], p.inputs["Base Color"])
    bump = nd(t, "ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.4
    bump.inputs["Distance"].default_value = 0.01
    t.links.new(grain, bump.inputs["Height"])
    t.links.new(bump.outputs["Normal"], p.inputs["Normal"])
    return mat


def pile_material():
    mat = material("Pile wood", (0.12, 0.09, 0.07), roughness=0.85)
    t = mat.node_tree
    p = principled(mat)
    tc = nd(t, "ShaderNodeTexCoord")
    sep = nd(t, "ShaderNodeSeparateXYZ")
    t.links.new(tc.outputs["Object"], sep.inputs[0])
    wet = mth(t, "SUBTRACT", 1.0, mth(t, "DIVIDE", mth(t, "ADD", sep.outputs["Z"], 2.0), 3.2), clamp=True)
    crust = fbm(t, tc.outputs["Object"], 9.0, 6, 0.7)
    barn = mth(t, "MULTIPLY", wet, mth(t, "GREATER_THAN", crust, 0.5))
    mix = nd(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(barn, mix.inputs["Factor"])
    mix.inputs["A"].default_value = (0.10, 0.075, 0.055, 1)
    mix.inputs["B"].default_value = (0.36, 0.38, 0.33, 1)
    t.links.new(mix.outputs["Result"], p.inputs["Base Color"])
    grain = nd(t, "ShaderNodeBump")
    grain.inputs["Strength"].default_value = 0.8
    t.links.new(fbm(t, tc.outputs["Object"], 18.0, 8, 0.7), grain.inputs["Height"])
    t.links.new(grain.outputs["Normal"], p.inputs["Normal"])
    return mat


LAND_X0, LAND_X1, LAND_Z = 36.0, 47.0, 1.15            # low landing stage where the boat ties up


def planks(wood, x, x_end, z, rnd, name):
    verts, faces, pw, gap = [], [], 0.22, 0.016
    while x < x_end:
        L = JETTY_W + rnd.uniform(-0.03, 0.03)
        zt = z + rnd.uniform(-0.006, 0.01)
        tilt = rnd.uniform(-0.004, 0.004)
        k = len(verts)
        for sx in (x, x + pw):
            for sy in (-L / 2, L / 2):
                verts += [(sx, sy, zt - 0.07), (sx, sy, zt + tilt * sy)]
        faces += [(k, k + 1, k + 3, k + 2), (k + 4, k + 6, k + 7, k + 5), (k, k + 2, k + 6, k + 4),
                  (k + 1, k + 5, k + 7, k + 3), (k, k + 4, k + 5, k + 1), (k + 2, k + 3, k + 7, k + 6)]
        x += pw + gap
    deck = mesh_object(name, verts, faces, [wood])
    mod = deck.modifiers.new("Bevel", "BEVEL")
    mod.width, mod.segments = 0.008, 2
    return deck


def make_jetty():
    """Main deck (z 2.4) plus a low landing stage, stringers, piles, braces, bollards and tyre fenders."""
    rnd = random.Random(21)
    wood, piles = plank_material(), pile_material()
    planks(wood, JETTY_X0, LAND_X0, DECK_Z, rnd, "Jetty deck")
    planks(wood, LAND_X0, LAND_X1, LAND_Z, rnd, "Landing stage")
    for (x0, x1, z) in ((JETTY_X0, LAND_X0, DECK_Z), (LAND_X0, LAND_X1, LAND_Z)):
        for side in (-1, 1):                                        # long stringers under the deck
            sv = [(x0, side * 1.15 - 0.09, z - 0.32), (x1, side * 1.15 - 0.09, z - 0.32),
                  (x1, side * 1.15 + 0.09, z - 0.32), (x0, side * 1.15 + 0.09, z - 0.32)]
            v2 = sv + [(a, b, c + 0.25) for a, b, c in sv]
            mesh_object(f"Stringer {x0:.0f} {side}", v2, [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)], [piles])
    px = JETTY_X0 + 1.0
    while px < LAND_X1:
        zt = DECK_Z if px < LAND_X0 else LAND_Z
        for side in (-1, 1):
            lean = (rnd.uniform(-0.03, 0.03), rnd.uniform(-0.03, 0.03))
            r = rnd.uniform(0.15, 0.19)
            top = zt + rnd.choice([0.0, 0.0, 0.25])
            ob = lathe(f"Pile {px:.0f} {side}", [(r, -3.2), (r * 0.98, top)], piles, seg=14, loc=(px, side * 1.35, 0))
            ob.rotation_euler = (lean[0], lean[1], 0)
        for side in (-1, 1):
            tube(f"Brace {px:.0f} {side}", [(px, side * 1.35, zt - 1.4), (px + 3.0, -side * 1.35, zt - 0.4)], 0.045, piles)
        px += 3.0
    rope = material("Jetty rope", (0.50, 0.42, 0.30), roughness=0.9)
    for ex, zt in ((LAND_X1 - 0.5, LAND_Z), (LAND_X1 - 6.0, LAND_Z), (LAND_X0 + 2.0, LAND_Z)):
        side = 1
        lathe(f"Bollard {ex:.0f}", [(0.14, zt), (0.12, zt + 0.25), (0.17, zt + 0.33), (0.10, zt + 0.36)], piles, seg=16, loc=(ex, side * 1.35, 0))
        bpy.ops.mesh.primitive_torus_add(major_radius=0.15, minor_radius=0.025, location=(ex, side * 1.35, zt + 0.2))
        bpy.context.active_object.data.materials.append(rope)
    rubber = material("Jetty tyre", (0.02, 0.02, 0.02), roughness=0.8)
    for ex, zt in ((12.0, DECK_Z), (20.0, DECK_Z), (28.0, DECK_Z), (39.0, LAND_Z), (44.0, LAND_Z)):
        bpy.ops.mesh.primitive_torus_add(major_radius=0.30, minor_radius=0.11, location=(ex, 1.75, zt - 0.55), rotation=(math.pi / 2, 0, 0))
        tyre = bpy.context.active_object
        tyre.data.materials.append(rubber)
        smooth_all(tyre)
    return DECK_Z


# ================================================================ lanterns
def make_lantern(name, loc, parent=None, hanging=True):
    """Traditional storm lantern: iron base, four bars, glass globe, wick flame, cap and ring."""
    root = empty(name, loc, parent)
    iron = material("Lantern iron", (0.03, 0.03, 0.03), metallic=0.85, roughness=0.45)
    glass = material("Lantern glass", (1, 1, 1), roughness=0.03)
    pg = principled(glass)
    pg.inputs["Transmission Weight"].default_value = 1.0
    pg.inputs["IOR"].default_value = 1.45
    flame = material("Flame " + name, (1.0, 0.55, 0.16), roughness=0.5, glow=0.0)
    lathe(name + " base", [(0.0, 0.0), (0.085, 0.0), (0.095, 0.02), (0.07, 0.05), (0.06, 0.07)], iron, seg=24, loc=(0, 0, 0)).parent = root
    ob = lathe(name + " globe", [(0.058, 0.07), (0.072, 0.10), (0.078, 0.16), (0.066, 0.22), (0.052, 0.26)], glass, seg=28)
    ob.parent = root
    ob.visible_shadow = False                              # the flame must light the scene through the glass
    for k in range(4):
        a = math.pi / 4 + k * math.pi / 2
        tube(name + f" bar {k}", [(0.07 * math.cos(a), 0.07 * math.sin(a), 0.05), (0.07 * math.cos(a), 0.07 * math.sin(a), 0.29)],
             0.006, iron, root)
    lathe(name + " cap", [(0.075, 0.27), (0.07, 0.30), (0.04, 0.33), (0.012, 0.345)], iron, seg=24).parent = root
    bpy.ops.mesh.primitive_torus_add(major_radius=0.035, minor_radius=0.005, location=(0, 0, 0.365), rotation=(math.pi / 2, 0, 0))
    ring = bpy.context.active_object
    ring.data.materials.append(iron)
    ring.parent = root
    wick = lathe(name + " wick", [(0.012, 0.07), (0.010, 0.095)], iron, seg=8)
    wick.parent = root
    lathe(name + " flame", [(0.0, 0.0), (0.010, 0.008), (0.0145, 0.024), (0.0125, 0.044), (0.0080, 0.066), (0.003, 0.084), (0.0, 0.094)], flame, seg=20).parent = root
    bpy.data.objects[name + " flame"].location = (0, 0, 0.092)
    for ob in [o for o in bpy.data.objects if o.name.startswith(name + " flame")]:
        ob.visible_shadow = False
    ld = bpy.data.lights.new(name + " light", "POINT")
    ld.energy, ld.color, ld.shadow_soft_size = 0.0, (1.0, 0.62, 0.25), 0.03
    light = bpy.data.objects.new(name + " light", ld)
    bpy.context.scene.collection.objects.link(light)
    light.parent = root
    light.location = (0, 0, 0.15)
    return dict(root=root, flame=flame, light=light)


def make_lantern_post(x):
    piles = pile_material()
    tube(f"Lantern post {x}", [(x, 1.45, DECK_Z), (x, 1.45, DECK_Z + ARM_H)], 0.05, piles)
    tube(f"Lantern arm {x}", [(x, 1.45, DECK_Z + ARM_H), (x, 1.05, DECK_Z + ARM_H)], 0.03, piles)
    tube(f"Lantern brace {x}", [(x, 1.45, DECK_Z + 1.25), (x, 1.12, DECK_Z + ARM_H - 0.03)], 0.02, piles)
    return (x, 1.05, DECK_Z + ARM_H - 0.37)                           # lantern origin hangs below the arm tip


# ================================================================ birds
def make_bird(name, colour, tip=(0.12, 0.12, 0.12)):
    root = empty(name)
    body_m = material(name + " body", colour, roughness=0.7)
    wing_m = material(name + " wing", colour, roughness=0.7)
    t = wing_m.node_tree
    tc = nd(t, "ShaderNodeTexCoord")
    sep = nd(t, "ShaderNodeSeparateXYZ")
    t.links.new(tc.outputs["Object"], sep.inputs[0])
    ramp = nd(t, "ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.55, 0.85
    ramp.color_ramp.elements[0].color = (*colour, 1)
    ramp.color_ramp.elements[1].color = (*tip, 1)
    t.links.new(mth(t, "ABSOLUTE", sep.outputs["Y"]), ramp.inputs[0])
    t.links.new(ramp.outputs["Color"], principled(wing_m).inputs["Base Color"])
    ellipsoid(name + " body", (0, 0, 0), (0.26, 0.07, 0.065), body_m, root, seg=16, rings=8)
    ellipsoid(name + " head", (0.27, 0, 0.025), (0.07, 0.05, 0.05), body_m, root, seg=12, rings=8)
    beak = mesh_object(name + " beak", [(0.33, -0.012, 0.02), (0.33, 0.012, 0.02), (0.42, 0, 0.0), (0.33, 0, 0.0)],
                       [(0, 1, 2), (0, 3, 1), (0, 2, 3), (1, 3, 2)], [material(name + " beak", (0.9, 0.62, 0.1), roughness=0.5)])
    beak.parent = root
    tail = mesh_object(name + " tail", [(-0.24, 0, 0.0), (-0.45, -0.07, 0.0), (-0.45, 0.07, 0.0)], [(0, 1, 2)], [body_m])
    tail.parent = root
    wings = []
    for side in (-1, 1):
        hinge = empty(f"{name} hinge {side}", (0.02, side * 0.05, 0.02), root)
        verts, faces = [], []
        for i in range(7):
            u = i / 6
            y = side * (0.02 + 0.62 * u)
            chord = 0.20 * (1 - 0.55 * u) + 0.04
            lead = 0.07 - 0.12 * u
            verts += [(lead + chord * 0.3, y, 0.02 * (1 - u)), (lead - chord * 0.7, y, 0.0)]
        for i in range(6):
            a = 2 * i
            faces.append((a, a + 1, a + 3, a + 2) if side > 0 else (a, a + 2, a + 3, a + 1))
        w = mesh_object(f"{name} wing {side}", verts, faces, [wing_m], smooth=True)
        w.parent = hinge
        w.modifiers.new("Thick", "SOLIDIFY").thickness = 0.006
        wings.append(hinge)
    return root, wings


# ================================================================ palms, flags, sand
def bark_material():
    mat = material("Palm bark", (0.28, 0.21, 0.14), roughness=0.9)
    t = mat.node_tree
    p = principled(mat)
    tc = nd(t, "ShaderNodeTexCoord")
    mp = nd(t, "ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (3.0, 3.0, 22.0)
    t.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    rings = nd(t, "ShaderNodeTexWave", wave_type="BANDS", bands_direction="Z")
    rings.inputs["Scale"].default_value = 1.0
    t.links.new(mp.outputs["Vector"], rings.inputs["Vector"])
    bump = nd(t, "ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.9
    t.links.new(mth(t, "POWER", rings.outputs["Fac"], 2.0), bump.inputs["Height"])
    t.links.new(bump.outputs["Normal"], p.inputs["Normal"])
    return mat


def frond_material():
    mat = material("Palm frond", (0.10, 0.26, 0.07), roughness=0.55)
    t = mat.node_tree
    p = principled(mat)
    p.inputs["Subsurface Weight"].default_value = 0.15
    tc = nd(t, "ShaderNodeTexCoord")
    sep = nd(t, "ShaderNodeSeparateXYZ")
    t.links.new(tc.outputs["Object"], sep.inputs[0])
    mix = nd(t, "ShaderNodeMix", data_type="RGBA")
    t.links.new(mth(t, "ADD", mth(t, "MULTIPLY", sep.outputs["X"], 0.22), mth(t, "MULTIPLY", fbm(t, tc.outputs["Object"], 3.0, 4, 0.5), 0.3), clamp=True), mix.inputs["Factor"])
    mix.inputs["A"].default_value = (0.05, 0.17, 0.04, 1)
    mix.inputs["B"].default_value = (0.20, 0.34, 0.08, 1)
    t.links.new(mix.outputs["Result"], p.inputs["Base Color"])
    return mat


def make_palm(name, base, height, lean, seed):
    rnd = random.Random(seed)
    bark, leaf = bark_material(), frond_material()
    ax = [Vector((base[0] + lean[0] * (i / 10) ** 2, base[1] + lean[1] * (i / 10) ** 2, base[2] + height * i / 10)) for i in range(11)]
    verts, faces, seg = [], [], 12
    for i, c in enumerate(ax):
        r = 0.20 - 0.07 * i / 10 + (0.05 if i == 0 else 0)
        for s in range(seg):
            a = 2 * math.pi * s / seg
            verts.append((c.x + r * math.cos(a), c.y + r * math.sin(a), c.z))
    for i in range(10):
        for s in range(seg):
            a, b = i * seg + s, i * seg + (s + 1) % seg
            faces.append((a, b, b + seg, a + seg))
    trunk = mesh_object(name + " trunk", verts, faces, [bark], smooth=True)
    top = ax[-1]
    for k in range(11):
        yaw = 2 * math.pi * k / 11 + rnd.uniform(-0.15, 0.15)
        up = rnd.uniform(0.15, 0.7)
        ln = rnd.uniform(2.6, 3.6)
        fv, ff = [], []
        n = 9
        for i in range(n + 1):
            u = i / n
            out = ln * u
            z = ln * (up * u - 0.55 * u * u)
            w = 0.55 * math.sin(math.pi * min(1.0, 0.18 + 0.82 * u)) ** 0.8 * (1 - 0.3 * u)
            c = Vector((top.x + out * math.cos(yaw), top.y + out * math.sin(yaw), top.z + 0.1 + z))
            side = Vector((-math.sin(yaw), math.cos(yaw), 0))
            fv += [tuple(c + side * w - Vector((0, 0, 0.18 * w))), tuple(c), tuple(c - side * w - Vector((0, 0, 0.18 * w)))]
        for i in range(n):
            a = 3 * i
            ff += [(a, a + 1, a + 4, a + 3), (a + 1, a + 2, a + 5, a + 4)]
        fr = mesh_object(f"{name} frond {k}", fv, ff, [leaf], smooth=True)
        wm = fr.modifiers.new("Wind", "WAVE")
        wm.height, wm.width, wm.speed, wm.narrowness = 0.10, 1.4, 0.12 + 0.03 * (k % 3), 1.5
        wm.time_offset = rnd.uniform(0, 6)
        wm.use_normal = True
        wm.use_x, wm.use_y = (abs(math.cos(yaw)) > 0.5), (abs(math.sin(yaw)) >= 0.5)
    return trunk


def make_flag(name, loc, height, colour, parent=None, size=(0.9, 0.55), pole=True, speed=1.4):
    m = material(name + " cloth", colour, roughness=0.8)
    if pole:
        tube(name + " pole", [loc, (loc[0], loc[1], loc[2] + height)], 0.025, material(name + " pole", (0.2, 0.15, 0.1), roughness=0.6), parent)
    nx, ny = 14, 6
    verts, faces = [], []
    for i in range(nx + 1):
        for j in range(ny + 1):
            verts.append((loc[0], loc[1] + size[0] * i / nx, loc[2] + height - size[1] * j / ny))
    for i in range(nx):
        for j in range(ny):
            a = i * (ny + 1) + j
            faces.append((a, a + 1, a + ny + 2, a + ny + 1))
    cloth = mesh_object(name + " cloth", verts, faces, [m], smooth=True)
    cloth.modifiers.new("Thick", "SOLIDIFY").thickness = 0.004
    # wind: a noise field streaming along the cloth, pinned at the pole
    vg = cloth.vertex_groups.new(name="free")
    for i in range(nx + 1):
        vg.add([i * (ny + 1) + j for j in range(ny + 1)], (i / nx) ** 0.8, "REPLACE")
    field = empty(name + " wind", loc, parent)
    for f in (1, 1441):
        field.location = (loc[0], loc[1] + speed * (f - 1) / 24.0, loc[2] - 0.15 * (f - 1) / 24.0)
        field.keyframe_insert("location", frame=f)
    tex = bpy.data.textures.new(name + " gust", "CLOUDS")
    tex.noise_scale, tex.noise_depth = 0.42 * size[0], 1
    cloth.modifiers.new("Soft", "SUBSURF").render_levels = 2
    dm = cloth.modifiers.new("Flutter", "DISPLACE")
    dm.texture, dm.texture_coords, dm.texture_coords_object = tex, "OBJECT", field
    dm.direction, dm.strength, dm.mid_level, dm.vertex_group = "X", 0.75 * size[0], 0.5, "free"
    cloth.modifiers.move(0, len(cloth.modifiers) - 1)
    cloth.parent = parent
    return cloth


def make_sand():
    """Beach and dune land west of the jetty: displaced grid with wet sand near the waterline."""
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=330, y_subdivisions=300, size=1)
    ob = bpy.context.active_object
    ob.name = "Beach"
    ob.data.transform(Matrix.Diagonal((700.0, 600.0, 1.0, 1.0)))
    ob.location = (-350.0 - 6.0, 0.0, 0.0)
    for v in ob.data.vertices:
        gx = ob.location.x + v.co.x
        inland = max(0.0, -(gx + 6.0))
        v.co.z = 0.35 + inland * 0.02 + 9.0 * smooth((inland - 25.0) / 90.0)
    tex = bpy.data.textures.new("Dunes", "CLOUDS")
    tex.noise_scale, tex.noise_depth = 16.0, 4
    dm = ob.modifiers.new("Dunes", "DISPLACE")
    dm.texture, dm.strength, dm.texture_coords, dm.mid_level = tex, 2.2, "GLOBAL", 0.40
    mat = material("Beach sand", (0.42, 0.35, 0.25), roughness=0.95)
    t = mat.node_tree
    p = principled(mat)
    tc = nd(t, "ShaderNodeTexCoord")
    sep = nd(t, "ShaderNodeSeparateXYZ")
    t.links.new(tc.outputs["Object"], sep.inputs[0])
    fine = fbm(t, tc.outputs["Object"], 18.0, 6, 0.6)
    col = nd(t, "ShaderNodeValToRGB")
    col.color_ramp.elements[0].color = (0.10, 0.078, 0.052, 1)
    col.color_ramp.elements[1].color = (0.27, 0.215, 0.145, 1)
    t.links.new(mth(t, "ADD", 0.35, mth(t, "MULTIPLY", fine, 0.55)), col.inputs[0])
    green = nd(t, "ShaderNodeMix", data_type="RGBA")             # scrub and wrack darken the dunes in patches
    pm = nd(t, "ShaderNodeMapRange", interpolation_type="SMOOTHSTEP")
    pm.inputs["From Min"].default_value, pm.inputs["From Max"].default_value = 0.46, 0.60
    t.links.new(fbm(t, tc.outputs["Object"], 0.09, 8, 0.65), pm.inputs["Value"])
    t.links.new(pm.outputs["Result"], green.inputs["Factor"])
    t.links.new(col.outputs["Color"], green.inputs["A"])
    green.inputs["B"].default_value = (0.045, 0.050, 0.025, 1)
    t.links.new(green.outputs["Result"], p.inputs["Base Color"])
    bump = nd(t, "ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.35
    bump.inputs["Distance"].default_value = 0.02
    ripples = nd(t, "ShaderNodeTexWave", wave_type="BANDS", bands_direction="Y")
    ripples.inputs["Scale"].default_value = 2.2
    ripples.inputs["Distortion"].default_value = 6.0
    t.links.new(tc.outputs["Object"], ripples.inputs["Vector"])
    t.links.new(mth(t, "ADD", fine, mth(t, "MULTIPLY", ripples.outputs["Fac"], 0.6)), bump.inputs["Height"])
    t.links.new(bump.outputs["Normal"], p.inputs["Normal"])
    ob.data.materials.append(mat)
    smooth_all(ob)
    return ob


def make_scrub(n=260, seed=5):
    """Low salt-bush on the dunes, one mesh of many small leaves, set on the displaced beach."""
    rnd = random.Random(seed)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    beach = bpy.data.objects["Beach"].evaluated_get(dg)
    verts, faces = [], []
    for _ in range(n):
        x, y = -11 - 120 * rnd.random() ** 1.4, rnd.uniform(-130, 150)
        ok, hit, _n, _f = beach.ray_cast(beach.matrix_world.inverted() @ Vector((x, y, 60)), Vector((0, 0, -1)))
        if not ok:
            continue
        z = (beach.matrix_world @ hit).z
        r = rnd.uniform(0.5, 1.7)
        for _k in range(int(110 * r)):
            a, e = rnd.uniform(0, 2 * math.pi), math.asin(rnd.random() ** 0.8)
            q = r * rnd.uniform(0.55, 1.0)
            c = Vector((x + q * math.cos(a) * math.cos(e), y + q * math.sin(a) * math.cos(e), z + 0.75 * q * math.sin(e)))
            u = Vector((rnd.uniform(-1, 1), rnd.uniform(-1, 1), rnd.uniform(0.1, 1.2))).normalized() * rnd.uniform(0.10, 0.24)
            w = u.cross(Vector((rnd.uniform(-1, 1), rnd.uniform(-1, 1), 0.3))).normalized() * 0.045
            m = len(verts)
            verts += [tuple(c - w), tuple(c + w), tuple(c + u)]
            faces.append((m, m + 1, m + 2))
    mat = material("Salt bush", (0.055, 0.075, 0.030), roughness=0.8)
    return mesh_object("Scrub", verts, faces, [mat])
