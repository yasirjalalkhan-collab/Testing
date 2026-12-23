"""Wooden Karachi / Makran launches for One Sea: planked hull, painted bands, wheelhouse, rig, deck gear."""
from __future__ import annotations

import math
import random

import bpy
from mathutils import Matrix, Vector, noise

import fisherman as F
from fisherman import board, bump, image, net_heap, noise_tex, times, wood
from underwater import curve, link, mesh, nd, nodes, plain


def tinted(rep, name, tint, scale=0.8, key="painted", wear=0.8, rough=0.55):
    """Scanned peeling paint, recoloured: the scan gives the light and dark, the tint gives the colour."""
    m, t, p, _ = nodes(name)
    a = rep.get(key, {})
    tc = nd(t, "ShaderNodeTexCoord").outputs["Object"]
    mp = nd(t, "ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (scale,) * 3
    t.links.new(tc, mp.inputs[0])
    if "col" in a:
        i = image(t, a["col"], True, mp.outputs[0])
        i.projection, i.projection_blend = "BOX", 0.2
        bw = nd(t, "ShaderNodeRGBToBW")
        t.links.new(i.outputs[0], bw.inputs[0])
        g = nd(t, "ShaderNodeMapRange")
        g.inputs["From Min"].default_value, g.inputs["From Max"].default_value = 0.04, 0.34
        g.inputs["To Min"].default_value, g.inputs["To Max"].default_value = 0.25, 1.15
        t.links.new(bw.outputs[0], g.inputs["Value"])
        c = nd(t, "ShaderNodeCombineColor")
        for k in range(3):
            t.links.new(g.outputs[0], c.inputs[k])
        base = times(t, c.outputs[0], tint)
        if "nor" in a:
            n = image(t, a["nor"], False, mp.outputs[0])
            n.projection, n.projection_blend = "BOX", 0.2
            nm = nd(t, "ShaderNodeNormalMap")
            t.links.new(n.outputs[0], nm.inputs["Color"])
            t.links.new(nm.outputs[0], p.inputs["Normal"])
    else:
        rgb = nd(t, "ShaderNodeRGB")
        rgb.outputs[0].default_value = (*tint, 1)
        base = rgb.outputs[0]
    r = nd(t, "ShaderNodeValToRGB")
    r.color_ramp.elements[0].position, r.color_ramp.elements[1].position = 0.40, 0.66
    r.color_ramp.elements[0].color, r.color_ramp.elements[1].color = (1, 1, 1, 1), (0.40, 0.33, 0.27, 1)
    st = nd(t, "ShaderNodeMapping")
    st.inputs["Scale"].default_value = (1.6, 1.6, 0.35)
    t.links.new(tc, st.inputs[0])
    t.links.new(noise_tex(t, 1.6, 9, 0.7, st.outputs[0]), r.inputs[0])
    t.links.new(times(t, base, r.outputs[0], wear), p.inputs["Base Color"])
    p.inputs["Roughness"].default_value = rough
    return m


class Hull:
    def __init__(self, L=12.0, beam=1.75, sheer=1.05, bow=1.35):
        self.L, self.bm, self.sh, self.bow = L, beam, sheer, bow

    def b(self, u):
        if u < 0.55:
            return self.bm * (0.74 + 0.26 * math.sin(math.pi / 2 * u / 0.55))
        return self.bm * max(0.0, 1 - ((u - 0.55) / 0.45) ** 2.3)

    def s(self, u):
        return self.sh + self.bow * max(0, (u - 0.42) / 0.58) ** 2.3 + 0.28 * max(0, (0.3 - u) / 0.3) ** 2

    def k(self, u):
        return -0.70 + 1.0 * max(0, (u - 0.80) / 0.20) ** 2.4 + 0.25 * max(0, (0.12 - u) / 0.12)

    def p(self, u, t, inset=0.0):
        """Point on the starboard-positive skin: u stern..bow, t keel..sheer."""
        q = max(0, (u - 0.62) / 0.38)
        full = (math.sin(t * math.pi / 2) ** 0.72) * (1 - q) + (t ** (1.0 + 0.5 * q)) * q
        y = max(0.0, self.b(u) * full - inset)
        z = self.k(u) + (self.s(u) - self.k(u)) * t ** 1.15
        rake = 0.115 * self.L * q ** 2 * t
        return Vector(((u - 0.5) * self.L * 0.90 + rake, y, z))

    def at_z(self, u, z):
        lo, hi = 0.0, 1.0
        for _ in range(26):
            m = (lo + hi) / 2
            lo, hi = (m, hi) if self.p(u, m).z < z else (lo, m)
        return (lo + hi) / 2


def skin(h, bands, inset=0.0, t0=None, nu=110, nt=66, lap=0.012, strakes=12):
    v, f, mi = [], [], []
    for sgn in (1, -1):
        k0 = len(v)
        for i in range(nu + 1):
            u = i / nu
            a = 0.0 if t0 is None else h.at_z(u, t0)
            for j in range(nt + 1):
                t = a + (1 - a) * j / nt
                p = h.p(u, t, inset)
                saw = (t * strakes) % 1.0
                if p.y > 0.03:
                    p.y += (lap * (1 - saw) - lap * 0.5) * (1 if inset == 0 else 0)
                v.append((p.x, sgn * p.y, p.z))
        for i in range(nu):
            for j in range(nt):
                a = k0 + i * (nt + 1) + j
                q = (a, a + nt + 1, a + nt + 2, a + 1)
                f.append(q if sgn < 0 else q[::-1])
                t = (j + 0.5) / nt
                mi.append(next((n for n, (lim, _) in enumerate(bands) if t <= lim), len(bands) - 1))
    # flat transom
    n0 = len(v)
    a0 = 0.0 if t0 is None else h.at_z(0, t0)
    for j in range(nt + 1):
        p = h.p(0, a0 + (1 - a0) * j / nt, inset)
        v += [(p.x + inset, p.y, p.z), (p.x + inset, -p.y, p.z)]
    for j in range(nt):
        f.append((n0 + 2 * j, n0 + 2 * j + 1, n0 + 2 * j + 3, n0 + 2 * j + 2))
        t = (j + 0.5) / nt
        mi.append(next((n for n, (lim, _) in enumerate(bands) if t <= lim), len(bands) - 1))
    me = mesh("Hull", v, f, [m for _, m in bands], smooth=False)
    me.polygons.foreach_set("material_index", mi)
    return link(bpy.data.objects.new("Hull", me))


def glass_mat(night):
    m, t, p, _ = nodes("Cabin glass")
    p.inputs["Base Color"].default_value = (0.012, 0.018, 0.022, 1)
    p.inputs["Roughness"].default_value = 0.06
    if night:
        p.inputs["Emission Color"].default_value = (1.0, 0.62, 0.28, 1)
        p.inputs["Emission Strength"].default_value = 3.0
    return m


def lamp(loc, power, col=(1, 0.86, 0.66), size=0.09, spot=None, parent=None):
    m = plain("Lamp glass", (1, 1, 1), 0.2)
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Emission Color"].default_value, p.inputs["Emission Strength"].default_value = (*col, 1), 40 if power else 0
    bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=12, radius=size, location=loc)
    b = bpy.context.object
    b.data.materials.append(m)
    b.visible_shadow = False
    b.parent = parent
    if power:
        ld = bpy.data.lights.new("Lamp", "SPOT" if spot else "POINT")
        ld.energy, ld.color, ld.shadow_soft_size = power, col, size
        lo = link(bpy.data.objects.new("Lamp", ld), parent)
        lo.location = loc
        if spot:
            ld.spot_size, ld.spot_blend = math.radians(110), 0.7
            lo.rotation_mode = "QUATERNION"
            lo.rotation_quaternion = (Vector(spot) - Vector(loc)).to_track_quat("-Z", "Y")


def launch(rep, main=(0.10, 0.42, 0.55), accent=(0.85, 0.55, 0.10), L=12.0, seed=1, number=None, night=False, trawler=False, flag=(0.65, 0.12, 0.08), nets=True, cabin=True):
    """Returns (root, deck height, hull). Local x runs stern to bow, z 0 is the waterline."""
    before = set(bpy.data.objects)
    r = random.Random(seed)
    k = L / 12.0
    h = Hull(L, 1.75 * k, 1.05 * k, 1.35 * k)
    white = (0.72, 0.70, 0.64)
    bands = [(0.44, tinted(rep, "Antifoul", (0.20, 0.050, 0.035))), (0.485, tinted(rep, "Boot top", white)), (0.80, tinted(rep, "Topside", main)),
             (0.865, tinted(rep, "Stripe", accent)), (0.94, tinted(rep, "Upper band", white)), (1.0, tinted(rep, "Sheer strake", main))]
    skin(h, bands)
    zd = 0.42 * k
    inner = [(1.0, tinted(rep, "Bulwark inside", (0.42, 0.55, 0.52), wear=1.0))]
    skin(h, inner, inset=0.07, t0=zd - 0.05, nt=10)
    worn = wood(rep, "Rail wood", (0.80, 0.66, 0.50), 1.2)
    deckm = wood(rep, "Deck wood", (0.72, 0.66, 0.58), 0.75)
    ns = 70
    for s in (1, -1):
        cap_ = [h.p(i / ns, 1.0) + Vector((0, 0, 0.02)) for i in range(ns + 1)]
        board("Cap rail", [Vector((p.x, s * max(0.0, p.y - 0.03), p.z)) for p in cap_], 0.055, 0.17, worn)
        rub = [h.p(i / ns, 0.83) for i in range(ns + 1)]
        board("Rubbing strake", [Vector((p.x, s * (p.y + 0.02), p.z)) for p in rub], 0.075, 0.06, worn)
    y = -h.bm
    while y < h.bm:                                                  # deck planks trimmed to the hull
        us = [i / 60 for i in range(61) if h.p(i / 60, h.at_z(i / 60, zd), 0.08).y > abs(y) + 0.07]
        if len(us) > 3:
            board("Deck plank", [Vector((h.p(u, 0.5).x, y, zd - 0.02 + r.uniform(-0.002, 0.002))) for u in us], 0.03, 0.132, deckm)
        y += 0.14
    tip = h.p(1.0, 1.0)
    board("Stem post", [h.p(1.0, t) + Vector((0.03, 0, 0)) for t in [j / 14 for j in range(15)]] + [tip + Vector((0.10, 0, 0.32 * k))], 0.15, 0.13, worn, Vector((1, 0, 0)))
    curve("Cutwater", [[h.p(1.0, 0.12) + Vector((0.02, 0, 0)), h.p(1.0, 0.04)] + [h.p(1 - 0.012 * j, 0.0) for j in range(18)]], 0.062, worn, 5)   # the stem runs on into the keel
    X = lambda u: (u - 0.5) * L * 0.90
    rope = plain("Hemp rope", (0.30, 0.24, 0.15), 0.95, 0, 0.8, 90)
    iron = plain("Rusty iron", (0.16, 0.075, 0.045), 0.8, 0.4, 0.7, 12)
    if cabin:
        cw, cx0, cx1, ch = 1.02 * k, X(0.10), X(0.36), 1.62 * k
        wall = tinted(rep, "Cabin paint", (0.70, 0.74, 0.70), 0.9, wear=1.0)
        trim = tinted(rep, "Cabin trim", main, 1.6)
        gl = glass_mat(night)
        nb = 9
        for s in (1, -1):                                            # boarded walls with a real opening for the windows
            for j in range(nb):
                z = zd + ch * (j + 0.5) / nb
                seg = [(cx0, cx1)] if not (0.55 < (j + 0.5) / nb < 0.90) else [(cx0, cx0 + 0.22 * k), ((cx0 + cx1) / 2 - 0.10 * k, (cx0 + cx1) / 2 + 0.10 * k), (cx1 - 0.22 * k, cx1)]
                for a, b in seg:
                    board("Cabin board", [Vector((a + (b - a) * q / 3, s * cw, z)) for q in range(4)], ch / nb - 0.004, 0.035, wall)
            board("Pane", [Vector((cx0 + 0.1 + (cx1 - cx0 - 0.2) * q / 3, s * (cw - 0.02), zd + ch * 0.725)) for q in range(4)], ch * 0.36, 0.006, gl)
            for a in (cx0, cx0 + 0.22 * k, (cx0 + cx1) / 2 - 0.1 * k, (cx0 + cx1) / 2 + 0.1 * k, cx1 - 0.22 * k, cx1):
                board("Cabin post", [Vector((a, s * (cw + 0.012), zd + ch * q / 3)) for q in range(4)], 0.055, 0.04, trim, Vector((1, 0, 0)))
            for z in (0.54, 0.91):
                board("Window rail", [Vector((cx0 + (cx1 - cx0) * q / 3, s * (cw + 0.012), zd + ch * z)) for q in range(4)], 0.05, 0.045, trim)
        for x, front in ((cx1, True), (cx0, False)):
            for j in range(nb):
                z = zd + ch * (j + 0.5) / nb
                win = 0.55 < (j + 0.5) / nb < 0.90 and front
                for a, b in ([(-cw, -cw + 0.16), (-0.06, 0.06), (cw - 0.16, cw)] if win else [(-cw, cw)]):
                    board("Cabin end", [Vector((x, a + (b - a) * q / 3, z)) for q in range(4)], ch / nb - 0.004, 0.035, wall)
            if front:
                board("Front pane", [Vector((x - 0.02, -cw + 0.1 + (2 * cw - 0.2) * q / 3, zd + ch * 0.725)) for q in range(4)], ch * 0.36, 0.006, gl)
                for z in (0.54, 0.91):
                    board("Front rail", [Vector((x + 0.012, -cw + 2 * cw * q / 3, zd + ch * z)) for q in range(4)], 0.05, 0.045, trim)
        v, f = [], []                                               # cambered roof with an overhang
        for i in range(15):
            for j in range(15):
                a, b = i / 14, j / 14 * 2 - 1
                v.append((cx0 - 0.35 * k + (cx1 - cx0 + 0.95 * k) * a, b * (cw + 0.22 * k), zd + ch + 0.10 * k * (1 - b * b) + 0.03 + 0.04 * a))
        for i in range(14):
            for j in range(14):
                q = i * 15 + j
                f.append((q, q + 15, q + 16, q + 1))
        rf = link(bpy.data.objects.new("Roof", mesh("Roof", v, f, [trim])))
        sd = rf.modifiers.new("Thick", "SOLIDIFY")
        sd.thickness = 0.05
        rf.modifiers.new("Bevel", "BEVEL").width = 0.012
        for i in range(3):                                          # drums and a rolled tarpaulin on the roof
            bpy.ops.mesh.primitive_cylinder_add(vertices=40, radius=0.20, depth=0.55, location=(cx0 + 0.25 * k + 0.5 * i, r.uniform(-0.5, 0.5), zd + ch + 0.42 * k), rotation=(0, 0, 0))
            o = bpy.context.object
            o.modifiers.new("Bevel", "BEVEL").width = 0.03
            o.data.materials.append(plain("Drum", (0.03, 0.12, 0.33) if i % 2 else (0.45, 0.42, 0.36), 0.5, 0, 0.3, 6))
            bpy.ops.object.shade_smooth()
    # mast, boom, stays
    mx, mh = X(0.47), (4.3 if not trawler else 5.2) * k
    curve("Mast", [[Vector((mx, 0, zd + mh * i / 10)) for i in range(11)]], 0.065 * k, worn, 6)
    curve("Boom", [[Vector((mx, 0, zd + 0.9 * k)).lerp(Vector((mx - 3.1 * k, 0, zd + 2.7 * k)), i / 8) for i in range(9)]], 0.045 * k, worn, 5)
    top = Vector((mx, 0, zd + mh * 0.96))
    stays = [tip + Vector((0, 0, 0.1)), Vector((X(0.40), h.bm * 0.95, h.s(0.40))), Vector((X(0.40), -h.bm * 0.95, h.s(0.40))), Vector((X(0.02), 0, h.s(0.02))), Vector((mx - 3.1 * k, 0, zd + 2.7 * k))]
    curve("Stays", [[top.lerp(e, i / 12) - Vector((0, 0, 0.10 * math.sin(math.pi * i / 12))) for i in range(13)] for e in stays], 0.010, rope, 2)
    v, f = [], []                                                   # flag streaming aft
    for i in range(25):
        for j in range(11):
            a, b = i / 24, j / 10
            v.append((mx - 0.95 * k * a, 0.13 * a * math.sin(7 * a + 1.3 * b + seed), zd + mh * 0.97 - 0.50 * k * b - 0.16 * a * a))
    for i in range(24):
        for j in range(10):
            q = i * 11 + j
            f.append((q, q + 11, q + 12, q + 1))
    link(bpy.data.objects.new("Flag", mesh("Flag", v, f, [F.cotton("Flag cloth", flag)])))
    rubber = plain("Old tyre", (0.022, 0.022, 0.024), 0.85, 0, 0.6, 24)
    for u in (0.16, 0.34, 0.52, 0.68):
        for s in (1, -1):
            p = h.p(u, 0.74)
            bpy.ops.mesh.primitive_torus_add(major_radius=0.27, minor_radius=0.095, major_segments=40, minor_segments=16, location=(p.x, s * (p.y + 0.10), p.z - 0.05), rotation=(math.pi / 2, 0, 0))
            o = bpy.context.object
            o.data.materials.append(rubber)
            bpy.ops.object.shade_smooth()
            q = h.p(u, 1.0)
            curve("Tyre rope", [[Vector((p.x, s * (p.y + 0.12), p.z + 0.18)), Vector((q.x, s * (q.y + 0.02), q.z + 0.06))]], 0.012, rope, 2)
    if nets:
        net_heap(Vector((X(0.62), 0.25 * k, zd)), 1.05 * k, 0.80 * k, 0.62 * k, (0.04, 0.20, 0.13), 900, seed + 3)
        net_heap(Vector((X(0.05), -0.2 * k, zd)), 0.45 * k, 0.70 * k, 0.40 * k, (0.05, 0.14, 0.24), 420, seed + 7)
    if number:
        for s in (1, -1):
            cu = bpy.data.curves.new("Number", "FONT")
            cu.body, cu.size, cu.extrude, cu.align_x, cu.align_y = number, 0.40 * k, 0.004, "CENTER", "CENTER"
            cu.materials.append(plain("Number paint", (0.88, 0.86, 0.80), 0.6))
            o = link(bpy.data.objects.new("Number", cu))
            u, t = 0.80, 0.64
            p, pu, pt = h.p(u, t), h.p(u + 0.02, t), h.p(u, t + 0.02)
            ex, ey = (pu - p).normalized(), (pt - p).normalized()
            ex, ey, p = (Vector((a.x, s * a.y, a.z)) for a in (ex, ey, p))
            ex = -ex if s > 0 else ex
            n = ex.cross(ey).normalized()
            ey = n.cross(ex)
            o.matrix_world = Matrix.Translation(p + n * 0.035) @ Matrix((ex, ey, n)).transposed().to_4x4()
    if trawler:                                                     # stern gantry, winch, warps and work lamps
        for s in (1, -1):
            foot = abs(h.p(0.05, 1.0).y) - 0.12 * k                  # the legs stand on deck, inside the bulwark
            curve("Gantry", [[Vector((X(0.05), s * foot, zd)), Vector((X(0.0), s * 1.12 * k, zd + 2.9 * k))]], 0.065 * k, iron, 6)
            curve("Gantry brace", [[Vector((X(0.14), s * foot, zd)), Vector((X(0.01), s * 1.13 * k, zd + 2.2 * k))]], 0.035 * k, iron, 4)
            curve("Block strop", [[Vector((X(0.0), s * 1.0 * k, zd + 2.9 * k)), Vector((X(0.0), s * 1.0 * k, zd + 2.62 * k))]], 0.018 * k, iron, 3)
            bpy.ops.mesh.primitive_torus_add(major_radius=0.10 * k, minor_radius=0.045 * k, major_segments=32, minor_segments=14, location=(X(0.0), s * 1.0 * k, zd + 2.60 * k), rotation=(math.pi / 2, 0, 0))
            bpy.context.object.data.materials.append(iron)
            bpy.ops.object.shade_smooth()
        curve("Gantry top", [[Vector((X(0.0), -1.17 * k, zd + 2.9 * k)), Vector((X(0.0), 1.17 * k, zd + 2.9 * k))]], 0.075 * k, iron, 6)
        bpy.ops.mesh.primitive_cylinder_add(vertices=40, radius=0.33 * k, depth=1.5 * k, location=(X(0.42), 0, zd + 0.45 * k), rotation=(math.pi / 2, 0, 0))
        bpy.context.object.data.materials.append(iron)
        warps = []
        for s in (1, -1):
            a, b = Vector((X(0.0), s * 1.0 * k, zd + 2.52 * k)), Vector((X(0.0) - 15, s * 2.6, -0.9))
            warps.append([a.lerp(b, i / 20) - Vector((0, 0, 0.7 * math.sin(math.pi * i / 20))) for i in range(21)])
        curve("Warps", warps, 0.020, iron, 3)
    if night:
        lamp((X(0.36) + 0.75, 0, zd + 2.05 * k), 160 * k)
        if trawler:
            for s in (1, -1):
                lamp((X(0.0), s * 0.9 * k, zd + 3.0 * k), 2600, (0.92, 0.96, 1.0), 0.12, (X(0.0) - 6, s * 1.5, 0))
                lamp((mx, s * 0.25, zd + mh * 0.80), 1500, (0.95, 0.97, 1.0), 0.11, (mx - 4, s * 2, 0))
    root = link(bpy.data.objects.new("Boat root", None))
    for o in set(bpy.data.objects) - before - {root}:
        if o.parent is None:
            o.parent = root
    return root, zd, h


def wake(root_loc, heading, L, B, strength=1.0):
    """Foam trail and bow wash as a thin sheet just over the water."""
    m = bpy.data.materials.new("Wake")
    m.use_nodes = True
    t = m.node_tree
    t.nodes.clear()
    uv = nd(t, "ShaderNodeUVMap")
    sp = nd(t, "ShaderNodeSeparateXYZ")
    t.links.new(uv.outputs[0], sp.inputs[0])

    def mth(op, a, b=0.0, clamp=False):
        n = nd(t, "ShaderNodeMath", operation=op, use_clamp=clamp)
        for i, x in enumerate((a, b)):
            if hasattr(x, "links"):
                t.links.new(x, n.inputs[i])
            else:
                n.inputs[i].default_value = x
        return n.outputs[0]
    v = mth("ABSOLUTE", mth("SUBTRACT", sp.outputs[1], 0.5))
    edge = mth("SUBTRACT", 1, mth("MULTIPLY", mth("ABSOLUTE", mth("SUBTRACT", v, 0.36)), 12), True)
    core = mth("SUBTRACT", 1, mth("MULTIPLY", v, 6.0), True)
    fade = mth("SUBTRACT", 1, sp.outputs[0], True)
    n = noise_tex(t, 2.2, 10, 0.72, nd(t, "ShaderNodeNewGeometry").outputs["Position"])
    lace = mth("MULTIPLY", mth("SUBTRACT", n, 0.44), 7, True)
    a = mth("MULTIPLY", mth("MULTIPLY", mth("MAXIMUM", edge, mth("MULTIPLY", core, 0.8)), fade), mth("MULTIPLY", lace, 0.9 * strength))
    d, tr, mix = nd(t, "ShaderNodeBsdfDiffuse"), nd(t, "ShaderNodeBsdfTransparent"), nd(t, "ShaderNodeMixShader")
    d.inputs[0].default_value = (0.82, 0.87, 0.88, 1)
    t.links.new(a, mix.inputs[0])
    t.links.new(tr.outputs[0], mix.inputs[1])
    t.links.new(d.outputs[0], mix.inputs[2])
    t.links.new(mix.outputs[0], nd(t, "ShaderNodeOutputMaterial").inputs["Surface"])
    N, Mv, vs, fs, uvs = 60, 24, [], [], []
    for i in range(N + 1):
        q = i / N
        half = B * 0.9 + (L * 0.75) * q
        for j in range(Mv + 1):
            w = j / Mv
            vs.append((L * 0.42 - L * 3.0 * q, (w - 0.5) * 2 * half, 0.0))
            uvs.append((q, w))
    for i in range(N):
        for j in range(Mv):
            a = i * (Mv + 1) + j
            fs.append((a, a + Mv + 1, a + Mv + 2, a + 1))
    me = mesh("Wake", vs, fs, [m])
    lay = me.uv_layers.new(name="UV")
    for lp in me.loops:
        lay.data[lp.index].uv = uvs[lp.vertex_index]
    ob = link(bpy.data.objects.new("Wake", me))
    ob.location = root_loc
    ob.rotation_euler = (0, 0, heading)
    ob.visible_shadow = False
    return ob
