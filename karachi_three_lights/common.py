"""Shared imports for the Three Lights film: Blender helpers from karachi_landing and the
sea/boat/lighthouse builders from karachi_boat (loaded without touching either file)."""
from __future__ import annotations

import importlib.util
import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "karachi_landing"))
import scene as base  # noqa: E402
from scene import look_at, material, mesh_object, mth, nd, smooth  # noqa: E402

_spec = importlib.util.spec_from_file_location("boat", ROOT / "karachi_boat" / "scene.py")
boat = importlib.util.module_from_spec(_spec)
sys.modules["boat"] = boat
_spec.loader.exec_module(boat)

principled = boat.principled
fbm = boat.fbm
value_node = boat.value_node
tube = boat.tube
lathe = boat.lathe
rock = boat.rock
rock_material = boat.rock_material


def link(ob, parent=None):
    if parent is not None:
        ob.parent = parent
    return ob


def empty(name, loc=(0, 0, 0), parent=None):
    e = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(e)
    e.location = loc
    e.parent = parent
    return e


def smooth_all(ob):
    for poly in ob.data.polygons:
        poly.use_smooth = True
    return ob


def ellipsoid(name, loc, size, mat, parent=None, seg=32, rings=16):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=seg, ring_count=rings, radius=1, location=loc)
    ob = bpy.context.active_object
    ob.name = name
    ob.data.transform(Matrix.Diagonal((*size, 1.0)))
    ob.data.materials.append(mat)
    smooth_all(ob)
    ob.parent = parent
    return ob


def tapered(name, length, r0, r1, mat, parent=None, seg=14, rings=8, cap0=True):
    """A rounded tapered limb hanging down from its joint at the origin (axis -Z)."""
    verts, faces = [], []
    prof = []
    if cap0:
        prof.append((0.0, r0 * 0.15))
    for i in range(rings + 1):
        v = i / rings
        r = r0 + (r1 - r0) * v
        r *= 1.0 + 0.10 * math.sin(math.pi * v)
        prof.append((r, -length * v))
    prof.append((0.0, -length - r1 * 0.9))
    for r, z in prof:
        for s in range(seg):
            a = 2 * math.pi * s / seg
            verts.append((r * math.cos(a), r * math.sin(a), z))
    for i in range(len(prof) - 1):
        for s in range(seg):
            a, b = i * seg + s, i * seg + (s + 1) % seg
            faces.append((a, b, b + seg, a + seg))
    ob = mesh_object(name, verts, faces, [mat], smooth=True)
    ob.parent = parent
    return ob
