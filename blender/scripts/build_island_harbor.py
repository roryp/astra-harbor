"""Build Astra Harbor's island, lighthouse, harbor and gameplay markers.

Run:
    blender -b --python blender/scripts/build_island_harbor.py
"""

from pathlib import Path
from math import sin, cos, pi, tau, atan, atan2, sqrt, hypot
import random

import bpy
import bmesh
from mathutils import Vector, Matrix, Euler


ROOT = Path(__file__).resolve().parents[2]
BLEND = ROOT / "blend"
EXPORT = ROOT / "exports"

for directory in (BLEND, EXPORT):
    directory.mkdir(parents=True, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)

scene = bpy.context.scene or bpy.data.scenes.new("Astra Harbor")
if bpy.context.window:
    bpy.context.window.scene = scene

scene.name = "Astra Harbor - Island"
scene.world = scene.world or bpy.data.worlds.new("Harbor World")
scene.unit_settings.system = 'METRIC'
scene.unit_settings.scale_length = 1.0
scene.render.fps = 24
scene.frame_start = 1
scene.frame_end = 121

rng = random.Random(731904)

collections = {}

for name in (
    "Terrain", "Lighthouse", "Pier", "Cottages",
    "Foliage", "Ocean", "Markers"
):
    collection = bpy.data.collections.new(name)
    scene.collection.children.link(collection)
    collections[name] = collection

C = collections["Terrain"]
P = None

# Static geometry is batched by collection, parent and material.
# This keeps the exported island's draw-call count manageable.
batches = {}
procedural_links = []


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------

def linear_rgba(hex_color, alpha=1.0):
    h = hex_color.lstrip("#")

    def convert(v):
        v /= 255.0
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return tuple(convert(int(h[i:i + 2], 16)) for i in (0, 2, 4)) + (alpha,)


def set_bsdf_input(bsdf, name, value):
    if name in bsdf.inputs:
        bsdf.inputs[name].default_value = value


def material(name, color, roughness=0.66, metallic=0.0,
             noise=0.0, strength=0.0, alpha=1.0, grain=None):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True

    rgba = linear_rgba(color, alpha)
    mat.diffuse_color = rgba

    tree = mat.node_tree
    nodes = tree.nodes
    links = tree.links

    bsdf = nodes.get("Principled BSDF")
    if bsdf is None:
        bsdf = nodes.new("ShaderNodeBsdfPrincipled")
        out = nodes.get("Material Output") or nodes.new("ShaderNodeOutputMaterial")
        links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    set_bsdf_input(bsdf, "Base Color", rgba)
    set_bsdf_input(bsdf, "Roughness", roughness)
    set_bsdf_input(bsdf, "Metallic", metallic)
    set_bsdf_input(bsdf, "Alpha", alpha)
    set_bsdf_input(bsdf, "IOR", 1.46)
    set_bsdf_input(bsdf, "Specular IOR Level", 0.38)

    if strength:
        set_bsdf_input(bsdf, "Emission Color", rgba)
        set_bsdf_input(bsdf, "Emission Strength", strength)

    if alpha < 1.0 and hasattr(mat, "surface_render_method"):
        mat.surface_render_method = 'DITHERED'

    if noise > 0.0:
        coord = nodes.new("ShaderNodeTexCoord")
        coord.location = (-850, 20)
        socket = coord.outputs["Object"]

        if grain:
            scale = nodes.new("ShaderNodeVectorMath")
            scale.operation = 'MULTIPLY'
            scale.inputs[1].default_value = grain
            scale.location = (-650, 20)
            links.new(socket, scale.inputs[0])
            socket = scale.outputs[0]

        tex = nodes.new("ShaderNodeTexNoise")
        tex.location = (-450, 20)
        tex.inputs["Scale"].default_value = noise
        tex.inputs["Detail"].default_value = 3.2
        tex.inputs["Roughness"].default_value = 0.62
        links.new(socket, tex.inputs["Vector"])

        mix = nodes.new("ShaderNodeMix")
        mix.data_type = 'RGBA'
        mix.location = (-190, 90)

        mix.inputs[6].default_value = tuple(v * 0.62 for v in rgba[:3]) + (1.0,)
        mix.inputs[7].default_value = tuple(
            min(1.0, v * 1.38) for v in rgba[:3]
        ) + (1.0,)

        links.new(tex.outputs["Fac"], mix.inputs[0])
        links.new(mix.outputs[2], bsdf.inputs["Base Color"])
        procedural_links.append((tree, mix.outputs[2], bsdf.inputs["Base Color"]))

    return mat


rock = material("Granite - blue shadow", "485969", 0.90, noise=3.7)
rock2 = material("Granite - salt grey", "76858A", 0.88, noise=4.2)
rock3 = material("Granite - sun faces", "A0A397", 0.86, noise=5.1)
basalt = material("Basalt footings", "344550", 0.91, noise=5.0)
grass = material("Sea grass", "719653", 0.89, noise=2.4)
grass_light = material("Lime grass", "93AE5D", 0.90, noise=3.4)
sand = material("Shell sand", "E6C290", 0.93, noise=6.5)
path_stone = material("Old limestone", "B6AE91", 0.82, noise=6.0)

wood = material("Weathered oak", "855539", 0.76, noise=3.0,
                grain=(0.65, 4.0, 4.0))
wood_light = material("Sunlit oak", "B77C48", 0.72, noise=3.5,
                      grain=(0.55, 4.5, 4.0))
wood_dark = material("Tarred timber", "49342C", 0.81, noise=4.1)
wood_gold = material("Honey boards", "CA9156", 0.73, noise=3.1)
rope = material("Hemp rope", "D0AC73", 0.89, noise=8.0)

iron = material("Blackened iron", "26333A", 0.39, 0.77, noise=6.0)
brass = material("Brushed brass", "D69A40", 0.29, 0.82, noise=4.1)
copper = material("Verdigris copper", "418B82", 0.38, 0.66, noise=3.8)
copper_dark = material("Dark copper seams", "265D5D", 0.43, 0.65)
white = material("Lighthouse limewash", "F0E6CE", 0.77, noise=5.2)
red = material("Lighthouse vermilion", "B93830", 0.65, noise=5.1)
red_dark = material("Red masonry joints", "94352C", 0.80)
joint = material("Limestone joints", "C8C0AA", 0.82)

plaster = material("Warm cottage stucco", "E2C599", 0.83, noise=5.3)
plaster2 = material("Pale cottage stucco", "E9DCC2", 0.85, noise=5.1)
plaster3 = material("Seafoam cottage stucco", "ADC8B4", 0.84, noise=5.0)
tile = material("Terracotta roof", "B94F35", 0.76, noise=6.0)
tile2 = material("Burnished clay roof", "D06C40", 0.77, noise=5.5)
slate = material("Welsh slate roof", "405C6C", 0.76, noise=5.8)
shutter_blue = material("Blue shutters", "34777C", 0.68, noise=4.0)
shutter_red = material("Red shutters", "93463B", 0.68, noise=4.0)

glass = material("Lantern sea glass", "87C3CC", 0.13, 0.08, alpha=0.20)
window_glow = material("Cottage window glow", "FFB85E", 0.35, strength=3.2)
lamp_glow = material("Pier lamp glow", "FFC46C", 0.29, strength=6.0)
beacon_glow = material("Beacon incandescent core", "FFD783", 0.20, strength=17.0)
lens_glow = material("Fresnel crystal", "FFD59A", 0.19, 0.16, strength=1.8)

bark = material("Cedar bark", "62432D", 0.94, noise=5.6)
pine1 = material("Pine deep needles", "194C43", 0.90, noise=3.0)
pine2 = material("Pine green needles", "27715A", 0.90, noise=3.2)
pine3 = material("Pine tips", "408760", 0.90, noise=3.2)

sea = material("Astra Ocean", "207D89", 0.28, 0.14, noise=0.52)
foam = material("Shore foam", "D7F2E9", 0.57, strength=0.10)
sea_glint = material("Ocean highlights", "69B6B7", 0.38, 0.05)


# ---------------------------------------------------------------------------
# Mesh helpers
# ---------------------------------------------------------------------------

def empty(name, position=(0, 0, 0), rotation=(0, 0, 0), size=0.25):
    obj = bpy.data.objects.new(name, None)
    C.objects.link(obj)
    obj.parent = P
    obj.location = position
    obj.rotation_euler = rotation
    obj.empty_display_type = 'PLAIN_AXES'
    obj.empty_display_size = size
    return obj


def mesh_object(name, bm, mats, collection=None, parent=None):
    mesh = bpy.data.meshes.new(name + " Mesh")
    for mat in mats:
        mesh.materials.append(mat)

    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    obj = bpy.data.objects.new(name, mesh)
    (collection or C).objects.link(obj)
    obj.parent = parent
    return obj


def batch(bm, mat, position=(0, 0, 0), rotation=(0, 0, 0)):
    key = (C, P, mat)

    if key not in batches:
        batches[key] = bmesh.new()

    target = batches[key]

    matrix = (
        Matrix.Translation(Vector(position))
        @ Euler(tuple(rotation), 'XYZ').to_matrix().to_4x4()
    )
    bm.transform(matrix)

    copied = {v: target.verts.new(v.co) for v in bm.verts}

    for face in bm.faces:
        new_face = target.faces.new([copied[v] for v in face.verts])
        new_face.smooth = face.smooth

    bm.free()


def box(position, dimensions, mat, rotation=(0, 0, 0), bevel=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, verts=list(bm.verts), vec=Vector(dimensions))

    if bevel > 0:
        bm.normal_update()
        bmesh.ops.bevel(
            bm, geom=list(bm.edges),
            offset=min(bevel, min(dimensions) * 0.24),
            segments=1, profile=0.5, affect='EDGES'
        )

    batch(bm, mat, position, rotation)


def cone(position, radius1, radius2, height, mat, sides=16,
         rotation=(0, 0, 0), smooth=False):
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm, cap_ends=True, cap_tris=False, segments=sides,
        radius1=radius1, radius2=radius2, depth=height
    )

    if smooth:
        for face in bm.faces:
            if len(face.verts) <= 4:
                face.smooth = True

    batch(bm, mat, position, rotation)


def cylinder(position, radius, height, mat, sides=16,
             rotation=(0, 0, 0), smooth=False):
    cone(position, radius, radius, height, mat, sides, rotation, smooth)


def beam(a, b, radius, mat, sides=8):
    a, b = Vector(a), Vector(b)
    delta = b - a
    if delta.length < 0.0001:
        return
    rotation = delta.to_track_quat('Z', 'Y').to_euler()
    cylinder((a + b) / 2, radius, delta.length, mat, sides, rotation)


def block_beam(a, b, width, depth, mat):
    a, b = Vector(a), Vector(b)
    delta = b - a
    rotation = delta.to_track_quat('Z', 'Y').to_euler()
    box((a + b) / 2, (width, depth, delta.length), mat, rotation, 0.012)


def pebble(position, dimensions, mat, subdivisions=1,
           rotation=(0, 0, 0)):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=subdivisions, radius=1.0)
    bmesh.ops.scale(bm, verts=list(bm.verts), vec=Vector(dimensions))
    batch(bm, mat, position, rotation)


def hoop(position, major, minor, mat, rotation=(0, 0, 0),
         segments=32, tube_segments=6):
    bm = bmesh.new()
    rings = []

    for i in range(segments):
        a = tau * i / segments
        row = []
        for j in range(tube_segments):
            b = tau * j / tube_segments
            radius = major + minor * cos(b)
            row.append(bm.verts.new((
                radius * cos(a), radius * sin(a), minor * sin(b)
            )))
        rings.append(row)

    for i in range(segments):
        for j in range(tube_segments):
            face = bm.faces.new((
                rings[i][j],
                rings[(i + 1) % segments][j],
                rings[(i + 1) % segments][(j + 1) % tube_segments],
                rings[i][(j + 1) % tube_segments]
            ))
            face.smooth = True

    batch(bm, mat, position, rotation)


def solid(vertices, faces, mat):
    bm = bmesh.new()
    verts = [bm.verts.new(v) for v in vertices]
    for indices in faces:
        bm.faces.new([verts[i] for i in indices])
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    batch(bm, mat)


def flush_batches():
    for (collection, parent, mat), bm in batches.items():
        prefix = parent.name if parent else collection.name
        mesh_object(prefix + " | " + mat.name, bm, [mat], collection, parent)
    batches.clear()


# ---------------------------------------------------------------------------
# Island geology
# ---------------------------------------------------------------------------

GROUND = 2.42
HILL = 6.50
LIGHTHOUSE_X = -6.0
LIGHTHOUSE_Y = 4.5
BEACON_Z = HILL + 10.05


def shoreline_factor(a):
    irregularity = (
        1.0 + 0.025 * sin(5 * a + 0.7)
        + 0.018 * cos(8 * a)
        + 0.012 * sin(13 * a)
    )
    cove = 1.0 - 0.31 * max(0.0, -sin(a)) ** 9
    return irregularity * cove


def shore(a, scale=1.0):
    r = scale * shoreline_factor(a)
    return 17.8 * r * cos(a), 1.0 + 17.0 * r * sin(a)


def make_island():
    bm = bmesh.new()
    count = 112

    profile = [
        (1.050, -1.45, -1.45),
        (1.000, 0.00, 0.00),
        (0.991, 0.25, 0.15),
        (0.955, 0.62, 0.30),
        (0.925, 0.72, 0.43),
        (0.932, 1.14, 0.54),
        (0.895, 1.55, 0.65),
        (0.862, 1.84, 0.76),
        (0.832, 2.14, 0.88),
        (0.805, 2.28, 2.28),
        (0.795, GROUND, GROUND),
    ]

    mats = [basalt, rock, rock2, rock3, sand, grass, grass_light]
    rings = []

    for row_index, (scale, cliff_z, beach_z) in enumerate(profile):
        row = []
        for i in range(count):
            a = tau * i / count
            x, y = shore(a, scale)
            beach_weight = min(1.0, max(0.0, (-sin(a) - 0.60) / 0.23))
            z = cliff_z * (1 - beach_weight) + beach_z * beach_weight

            if 2 <= row_index <= 8:
                z += 0.055 * sin(7 * a + row_index) * (1 - beach_weight)

            row.append(bm.verts.new((x, y, z)))
        rings.append(row)

    for k in range(len(rings) - 1):
        for i in range(count):
            j = (i + 1) % count
            a = tau * (i + 0.5) / count

            face = bm.faces.new((
                rings[k][i], rings[k][j],
                rings[k + 1][j], rings[k + 1][i]
            ))

            if k == 0:
                index = 0
            elif k >= 9:
                index = 5
            elif -sin(a) > 0.72 and k <= 7:
                index = 4
            else:
                index = (1, 2, 3, 1, 2, 3, 2, 1, 3)[min(k, 8)]
                if rng.random() < 0.19:
                    index = rng.choice((1, 2, 3))

            face.material_index = index

    cap = bm.faces.new(rings[-1])
    cap.material_index = 5
    bm.faces.new(list(reversed(rings[0]))).material_index = 0

    bmesh.ops.triangulate(bm, faces=[cap])
    mesh_object("Island - tidal terraces", bm, mats, C)


def make_hill():
    bm = bmesh.new()
    count = 48

    profile = [
        (1.00, 1.72),
        (1.00, 2.76),
        (0.95, 3.00),
        (0.91, 3.55),
        (0.93, 3.78),
        (0.86, 4.47),
        (0.83, 4.67),
        (0.81, 5.49),
        (0.74, 5.78),
        (0.72, 6.27),
        (0.69, HILL),
    ]

    rings = []
    for k, (scale, z) in enumerate(profile):
        row = []
        for i in range(count):
            a = tau * i / count
            radius = scale * (
                1 + 0.038 * sin(5 * a + 0.9) + 0.026 * cos(8 * a)
            )
            x = LIGHTHOUSE_X + 7.65 * radius * cos(a)
            y = LIGHTHOUSE_Y + 6.9 * radius * sin(a)
            height = z if k in (0, len(profile) - 1) else (
                z + 0.09 * sin(6 * a + k)
            )
            row.append(bm.verts.new((x, y, height)))
        rings.append(row)

    for k in range(len(rings) - 1):
        for i in range(count):
            j = (i + 1) % count
            face = bm.faces.new((
                rings[k][i], rings[k][j],
                rings[k + 1][j], rings[k + 1][i]
            ))
            face.material_index = (
                3 if k == len(rings) - 2
                else rng.choice((0, 0, 1, 1, 2))
            )

    cap = bm.faces.new(rings[-1])
    cap.material_index = 3
    bm.faces.new(list(reversed(rings[0]))).material_index = 0
    bmesh.ops.triangulate(bm, faces=[cap])

    mesh_object("Watch Hill - layered granite", bm,
                [rock, rock2, rock3, grass_light], C)


make_island()
make_hill()

# Cove seawall: individually cut blocks in staggered courses.
start_angle = -2.39
end_angle = -0.76

for course in range(4):
    count = 34
    step = (end_angle - start_angle) / count
    offset = 0.5 * step if course % 2 else 0

    for i in range(count):
        a0 = start_angle + i * step + offset
        a1 = a0 + step
        x0, y0 = shore(a0, 0.818)
        x1, y1 = shore(a1, 0.818)

        length = hypot(x1 - x0, y1 - y0)
        yaw = atan2(y1 - y0, x1 - x0)
        z = 1.025 + course * 0.395

        box(
            ((x0 + x1) / 2, (y0 + y1) / 2, z),
            (length * 1.035, 0.49, 0.39),
            rng.choice((rock2, rock3, path_stone)),
            (0, 0, yaw), 0.017
        )

for i in range(38):
    a0 = start_angle + (end_angle - start_angle) * i / 38
    a1 = start_angle + (end_angle - start_angle) * (i + 1) / 38
    x0, y0 = shore(a0, 0.818)
    x1, y1 = shore(a1, 0.818)

    box(
        ((x0 + x1) / 2, (y0 + y1) / 2, 2.435),
        (hypot(x1 - x0, y1 - y0) * 1.03, 0.58, 0.15),
        path_stone,
        (0, 0, atan2(y1 - y0, x1 - x0)), 0.025
    )

# Broad landing and eight stone risers down to the pier.
box((3.0, -9.11, 1.57), (2.60, 3.35, 1.90), rock2, bevel=0.05)
box((3.0, -9.11, 2.565), (2.67, 3.38, 0.11),
    path_stone, bevel=0.025)

for i in range(7):
    top = 2.42 - 0.20 * i
    y = -10.93 - 0.30 * i
    box((3.0, y, (top - 0.14) / 2),
        (2.48, 0.32, top + 0.14), rock2, bevel=0.015)
    box((3.0, y, top - 0.035),
        (2.51, 0.34, 0.07), path_stone, bevel=0.012)

# Winding flagstone path between the cottages and hill.
for i in range(24):
    t = i / 23
    x = 3.0 + 1.25 * sin(t * pi) - 1.30 * t
    y = -7.25 + 10.7 * t
    for side in (-1, 1):
        box(
            (x + side * 0.32, y, GROUND + 0.025),
            (0.59, 0.405, 0.055),
            rng.choice((path_stone, rock3)),
            (0, 0, rng.uniform(-0.12, 0.12)), 0.022
        )

# Large coastal rocks, kept out of the navigable cove.
for i in range(78):
    a = rng.uniform(0, tau)
    if sin(a) < -0.63:
        continue
    x, y = shore(a, rng.uniform(0.966, 1.033))
    radius = rng.uniform(0.35, 1.08)
    pebble(
        (x, y, rng.uniform(-0.08, 0.26)),
        (radius, radius * rng.uniform(0.72, 1.25),
         radius * rng.uniform(0.67, 1.26)),
        rng.choice((rock, rock2, basalt)),
        1, (rng.random(), rng.random(), rng.random() * tau)
    )


# ---------------------------------------------------------------------------
# Lighthouse
# ---------------------------------------------------------------------------

C = collections["Lighthouse"]
P = None

tower = empty("Lighthouse_Root", (LIGHTHOUSE_X, LIGHTHOUSE_Y, HILL))
P = tower

cylinder((0, 0, 0.16), 2.37, 0.32, basalt, 24)
cone((0, 0, 0.40), 2.24, 2.08, 0.32, rock3, 24)


def tower_radius(z):
    return 2.07 - 0.082 * (z - 0.52)


stripe_height = 1.55
for i in range(5):
    z0 = 0.52 + stripe_height * i
    z1 = z0 + stripe_height
    paint = white if i % 2 == 0 else red

    cone((0, 0, (z0 + z1) / 2),
         tower_radius(z0), tower_radius(z1),
         stripe_height + 0.006, paint, 24)

    for k in (1, 2):
        z = z0 + stripe_height * k / 3
        cylinder((0, 0, z), tower_radius(z) + 0.014, 0.022,
                 joint if i % 2 == 0 else red_dark, 24)

# Recessed arched entry with a timber door and masonry surround.
P = empty("Lighthouse Entrance", (0, -2.055, 0.48),
          (-atan(0.082), 0, 0))
box((0, -0.025, 0.69), (1.17, 0.15, 1.38), wood_dark, bevel=0.025)
cylinder((0, -0.025, 1.38), 0.585, 0.15, wood_dark, 24, (pi / 2, 0, 0))

for i in range(6):
    x = -0.445 + i * 0.178
    height = 1.34 + sqrt(max(0.0, 0.49 ** 2 - x ** 2))
    box((x, -0.132, height / 2), (0.166, 0.075, height),
        wood if i % 2 else wood_light, bevel=0.009)

for x in (-0.661, 0.661):
    box((x, -0.115, 0.68), (0.17, 0.22, 1.40),
        path_stone, bevel=0.018)

for i in range(12):
    a0 = pi * i / 12
    a1 = pi * (i + 1) / 12
    block_beam(
        (0.66 * cos(a0), -0.115, 1.37 + 0.66 * sin(a0)),
        (0.66 * cos(a1), -0.115, 1.37 + 0.66 * sin(a1)),
        0.175, 0.205, path_stone
    )

for z in (0.39, 1.13):
    box((0, -0.20, z), (1.00, 0.055, 0.065), iron, bevel=0.008)
pebble((0.32, -0.25, 0.79), (0.065, 0.055, 0.065), brass, 2)

P = tower

for i in range(3):
    height = 0.48 - i * 0.16
    box((0, -2.24 - i * 0.35, height / 2),
        (1.72 + 0.10 * i, 0.43, height),
        path_stone, bevel=0.028)

# Narrow recessed tower windows with stone lintels.
for index, (a, z) in enumerate((
    (-0.84, 2.95), (0.72, 3.62), (-0.10, 5.22),
    (1.52, 6.08), (-1.35, 6.55), (2.90, 4.22)
)):
    r = tower_radius(z) - 0.012
    P = empty("Tower Window %02d" % (index + 1),
              (r * sin(a), -r * cos(a), z),
              (-atan(0.082), 0, a))

    box((0, -0.024, 0), (0.47, 0.10, 0.82), iron, bevel=0.018)
    box((0, -0.085, 0), (0.315, 0.05, 0.65),
        window_glow, bevel=0.012)

    for x in (-0.24, 0.24):
        box((x, -0.104, 0), (0.07, 0.10, 0.86), path_stone)
    for h in (-0.435, 0.435):
        box((0, -0.115, h), (0.57, 0.15, 0.087), path_stone)
    box((0, -0.126, 0), (0.335, 0.035, 0.034), iron)
    P = tower

# Gallery corbels and cantilever.
for i in range(16):
    a = tau * i / 16
    beam(
        (1.40 * cos(a), 1.40 * sin(a), 7.67),
        (2.00 * cos(a), 2.00 * sin(a), 8.34),
        0.084, iron
    )

cone((0, 0, 8.31), 1.54, 2.10, 0.32, white, 32)
cylinder((0, 0, 8.51), 2.17, 0.16, iron, 32)
cylinder((0, 0, 8.62), 2.10, 0.09, path_stone, 32)

for i in range(24):
    a = tau * i / 24
    cylinder((2.03 * cos(a), 2.03 * sin(a), 9.12), 0.032, 0.94, iron, 8)

hoop((0, 0, 9.59), 2.03, 0.052, iron, segments=48)
hoop((0, 0, 9.15), 2.03, 0.023, iron, segments=48)

# Lantern room and glazing.
cylinder((0, 0, 8.88), 1.40, 0.43, red, 24)
cylinder((0, 0, 9.13), 1.43, 0.09, brass, 24)
cylinder((0, 0, 10.07), 1.31, 1.82, glass, 16)
cylinder((0, 0, 11.03), 1.46, 0.14, iron, 24)

for i in range(12):
    a = tau * i / 12
    cylinder((1.32 * cos(a), 1.32 * sin(a), 10.07),
             0.048, 1.90, iron, 8)

hoop((0, 0, 10.10), 1.325, 0.031, brass)

# Animated Fresnel assembly.
lens = empty("Fresnel_Rotor", (0, 0, 10.05))
P = lens

cylinder((0, 0, -0.75), 0.55, 0.14, brass, 24)
cylinder((0, 0, 0.75), 0.53, 0.12, brass, 24)
cylinder((0, 0, 0), 0.245, 1.16, beacon_glow, 24, smooth=True)

for i in range(11):
    z = -0.62 + i * 0.124
    radius = 0.50 + 0.19 * cos(z / 0.67 * pi / 2)
    hoop((0, 0, z), radius, 0.052, lens_glow, segments=32)

for i in range(4):
    a = tau * i / 4
    cylinder((0.76 * cos(a), 0.76 * sin(a), 0),
             0.035, 1.51, brass, 8)

hoop((0, 0, 0), 0.80, 0.038, brass, (pi / 2, 0, 0))
hoop((0, 0, 0), 0.80, 0.038, brass, (0, pi / 2, 0))

# Asymmetric reflector gives the rotation a readable directional silhouette.
for i in range(7):
    a = pi * 0.22 + i * pi * 0.085
    x, y = 0.84 * cos(a), 0.84 * sin(a)
    box((x, y, 0), (0.245, 0.045, 1.17),
        brass, (0, 0, a + pi / 2), 0.008)

for frame in range(1, 122):
    lens.rotation_euler.z = tau * (frame - 1) / 120
    lens.keyframe_insert(data_path="rotation_euler", index=2, frame=frame)

P = tower

# Copper dome with radial ribs and lightning finial.
cylinder((0, 0, 11.16), 1.61, 0.14, copper_dark, 32)

roof_profile = [
    (1.57, 11.22), (1.53, 11.44), (1.39, 11.76),
    (1.16, 12.04), (0.86, 12.26), (0.48, 12.43),
    (0.14, 12.54)
]

for index in range(len(roof_profile) - 1):
    r0, z0 = roof_profile[index]
    r1, z1 = roof_profile[index + 1]
    cone((0, 0, (z0 + z1) / 2), r0, r1,
         z1 - z0, copper, 32, smooth=True)

for i in range(12):
    a = tau * i / 12
    for k in range(len(roof_profile) - 1):
        r0, z0 = roof_profile[k]
        r1, z1 = roof_profile[k + 1]
        beam(((r0 + 0.012) * cos(a), (r0 + 0.012) * sin(a), z0),
             ((r1 + 0.012) * cos(a), (r1 + 0.012) * sin(a), z1),
             0.022, copper_dark, 6)

pebble((0, 0, 12.62), (0.19, 0.19, 0.19), brass, 2)
cone((0, 0, 13.16), 0.074, 0.012, 1.10, brass, 12)
beam((-0.34, 0, 12.97), (0.34, 0, 12.97), 0.022, brass)

P = None


# ---------------------------------------------------------------------------
# Harbor cottages
# ---------------------------------------------------------------------------

C = collections["Cottages"]


def cottage(index, position, width, depth, yaw, wall_mat, roof_mat, trim):
    global P

    root = empty("Cottage_%02d" % index,
                 (position[0], position[1], GROUND), (0, 0, yaw))
    P = root

    half = width / 2
    front = -depth / 2
    eave = 2.62
    rise = 1.30 + 0.12 * (index % 2)

    box((0, 0, 0.19), (width + 0.14, depth + 0.14, 0.38),
        rock2, bevel=0.04)
    box((0, 0, 1.48), (width, depth, 2.34), wall_mat, bevel=0.035)

    solid(
        [
            (-half, front, eave), (half, front, eave),
            (0, front, eave + rise),
            (-half, -front, eave), (half, -front, eave),
            (0, -front, eave + rise)
        ],
        [(0, 1, 2), (3, 5, 4), (0, 3, 4, 1),
         (1, 4, 5, 2), (2, 5, 3, 0)],
        wall_mat
    )

    # Exposed timber frame.
    for x in (-half, half):
        for y in (front, -front):
            box((x, y, 1.50), (0.15, 0.15, 2.45),
                wood_dark, bevel=0.015)

    for z in (0.40, 2.55):
        box((0, front - 0.045, z), (width + 0.18, 0.14, 0.14),
            wood_dark, bevel=0.012)

    box((0, front - 0.05, 3.13), (0.105, 0.14, 1.08), wood_dark)

    # Roof slabs and raised horizontal tile courses.
    overhang = 0.28
    run = half + overhang
    slope = atan(rise / half)
    actual_rise = run * rise / half
    length = hypot(run, actual_rise)
    ridge_z = eave + rise + 0.08

    for side in (-1, 1):
        angle = side * slope
        center_z = ridge_z - actual_rise / 2

        box((side * run / 2, 0, center_z),
            (length, depth + 0.64, 0.17), roof_mat,
            (0, angle, 0), 0.025)

        for course in range(1, 7):
            t = course / 7
            x = side * run * t
            z = ridge_z - actual_rise * t + 0.097
            box((x, 0, z), (0.105, depth + 0.65, 0.055),
                roof_mat, (0, angle, 0), 0.012)

        block_beam(
            (0, front - 0.32, ridge_z),
            (side * run, front - 0.32, ridge_z - actual_rise),
            0.14, 0.15, wood_dark
        )

    cylinder((0, 0, ridge_z + 0.11), 0.113, depth + 0.74,
             roof_mat, 12, (pi / 2, 0, 0))

    # Stone chimney.
    chimney_x = half * 0.57
    box((chimney_x, 0.52, 3.52), (0.52, 0.57, 1.74),
        rock2, bevel=0.035)
    for z in (3.36, 3.70, 4.04):
        box((chimney_x, 0.52, z), (0.55, 0.60, 0.045),
            rock3, bevel=0.009)
    box((chimney_x, 0.52, 4.40), (0.70, 0.74, 0.16),
        path_stone, bevel=0.027)
    box((chimney_x, 0.52, 4.49), (0.41, 0.43, 0.045), basalt)

    # Timber door.
    door_x = -width * 0.235
    box((door_x, front - 0.082, 1.305),
        (1.01, 0.16, 1.93), wood_dark, bevel=0.025)

    for i in range(5):
        x = door_x + (i - 2) * 0.164
        box((x, front - 0.178, 1.305),
            (0.155, 0.065, 1.77), wood_light if i % 2 else wood,
            bevel=0.007)

    for z in (0.70, 1.96):
        box((door_x, front - 0.225, z), (0.89, 0.06, 0.095), wood_dark)
    pebble((door_x + 0.28, front - 0.27, 1.22),
           (0.058, 0.045, 0.058), brass, 2)

    for k in range(3):
        h = 0.39 - 0.13 * k
        box((door_x, front - 0.23 - 0.30 * k, h / 2),
            (1.24 + k * 0.09, 0.35, h), path_stone, bevel=0.024)

    # Front and side windows, assembled in local frame coordinates.
    windows = [
        (width * 0.225, front - 0.06, 1.50, 0.0),
        (half + 0.06, 0.0, 1.52, pi / 2),
        (-half - 0.06, 0.0, 1.52, -pi / 2)
    ]

    for window_index, (x, y, z, rotation) in enumerate(windows):
        frame = empty("Cottage %d Window %d" % (index, window_index),
                      (x, y, z), (0, 0, rotation))
        P = frame

        box((0, 0, 0), (1.09, 0.13, 1.14), wood_dark, bevel=0.022)
        box((0, -0.084, 0), (0.92, 0.055, 0.96), window_glow,
            bevel=0.01)

        for xx in (-0.46, 0, 0.46):
            box((xx, -0.13, 0), (0.047, 0.055, 1.03), wood_dark)
        for zz in (-0.48, 0, 0.48):
            box((0, -0.13, zz), (0.98, 0.055, 0.046), wood_dark)

        box((0, -0.115, -0.59), (1.23, 0.26, 0.105),
            path_stone, bevel=0.015)

        if window_index == 0:
            for side in (-1, 1):
                box((side * 0.675, -0.04, 0), (0.23, 0.09, 1.04),
                    trim, bevel=0.018)
                for zz in (-0.32, 0.32):
                    box((side * 0.675, -0.11, zz),
                        (0.24, 0.045, 0.062), wood_dark)

            empty("Hearth_%02d" % index, (0, -0.43, 0), size=0.12)

        P = root

    # Attic porthole.
    cylinder((0, front - 0.10, 3.13), 0.245, 0.13,
             wood_dark, 16, (pi / 2, 0, 0))
    cylinder((0, front - 0.179, 3.13), 0.169, 0.04,
             window_glow, 16, (pi / 2, 0, 0))
    box((0, front - 0.21, 3.13), (0.035, 0.025, 0.35), wood_dark)

    P = None


cottage(1, (-7.15, -5.03), 3.85, 3.00, 0.12, plaster, tile, shutter_blue)
cottage(2, (-1.00, -4.62), 4.15, 3.05, -0.055, plaster2, slate, shutter_red)
cottage(3, (7.45, -4.55), 3.90, 3.10, -0.18, plaster3, tile2, shutter_blue)


# ---------------------------------------------------------------------------
# Pier
# ---------------------------------------------------------------------------

C = collections["Pier"]
P = empty("Pier_Root")

DECK = 1.02
PIER_X = 3.0

for x in (1.93, 3.00, 4.07):
    box((x, -17.60, 0.75), (0.20, 9.75, 0.25),
        wood_dark, bevel=0.018)

for i in range(36):
    y = -12.8 - (i + 0.5) * 9.6 / 36
    box(
        (PIER_X + rng.uniform(-0.018, 0.018), y,
         0.94 + rng.uniform(-0.004, 0.004)),
        (2.66 + rng.uniform(-0.04, 0.04), 0.253, 0.16),
        rng.choice((wood_light, wood_light, wood, wood_gold)),
        (0, 0, rng.uniform(-0.004, 0.004)), 0.014
    )

    for x in (1.94, 4.06):
        cylinder((x, y, 1.024), 0.018, 0.012, iron, 6)

pile_y = [-13.08, -15.34, -17.60, -19.86, -22.12]

for x in (1.68, 4.32):
    for y in pile_y:
        cylinder((x, y, 0.015), 0.164, 2.57, wood_dark, 12)
        cylinder((x, y, 1.29), 0.176, 0.085, wood_light, 12)
        cylinder((x, y, 1.16), 0.173, 0.055, iron, 12)

    for y0, y1 in zip(pile_y[:-1], pile_y[1:]):
        block_beam((x, y0, 0.13), (x, y1, 0.73), 0.12, 0.13, wood)
        block_beam((x, y0, 0.73), (x, y1, 0.13), 0.12, 0.13, wood)

for y in pile_y:
    box((3.0, y, 0.65), (2.86, 0.20, 0.22), wood_dark, bevel=0.015)

# Cast iron mooring bits.
for x, y in ((2.02, -14.5), (4.00, -16.2),
             (2.02, -20.75), (4.00, -20.75)):
    cylinder((x, y, 1.077), 0.17, 0.11, iron, 12)
    cylinder((x, y, 1.225), 0.097, 0.24, iron, 12)
    cylinder((x, y, 1.36), 0.156, 0.074, iron, 12)
    cylinder((x, y, 1.402), 0.117, 0.018, brass, 12)

# Coils and short loose rope tails.
for x, y in ((2.26, -18.91), (3.64, -14.13)):
    for i in range(5):
        hoop((x, y, DECK + 0.027 + 0.006 * i),
             0.135 + 0.039 * i, 0.022, rope, segments=24)
    beam((x + 0.28, y, 1.05), (x + 0.37, y - 0.35, 1.05), 0.021, rope)
    beam((x + 0.37, y - 0.35, 1.05),
         (x + 0.19, y - 0.53, 1.05), 0.021, rope)


def pier_lantern(index, x, y, side):
    box((x, y, 2.16), (0.155, 0.155, 2.30), wood_dark, bevel=0.016)
    box((x + side * 0.31, y, 3.29), (0.81, 0.14, 0.14),
        wood_light, bevel=0.018)

    block_beam((x, y, 2.81), (x + side * 0.47, y, 3.28),
               0.085, 0.085, wood)

    lx = x + side * 0.57
    beam((lx, y, 3.29), (lx, y, 3.02), 0.022, iron)
    cone((lx, y, 2.993), 0.20, 0.09, 0.14, iron, 8)
    cylinder((lx, y, 2.775), 0.136, 0.33, lamp_glow, 8)
    cylinder((lx, y, 2.585), 0.174, 0.068, iron, 8)

    for i in range(4):
        a = tau * i / 4 + pi / 4
        cylinder((lx + 0.143 * cos(a), y + 0.143 * sin(a), 2.78),
                 0.015, 0.34, iron, 6)

    empty("WharfGlow_%02d" % index, (lx, y, 2.43), size=0.10)


pier_lantern(1, 4.32, -15.34, -1)
pier_lantern(2, 1.68, -17.60, 1)
pier_lantern(3, 4.32, -19.86, -1)


def dock_crate(x, y, z, size):
    half = size / 2
    box((x, y, z + half), (size, size, size), wood, bevel=0.028)

    for i in range(4):
        xx = x + (i - 1.5) * size * 0.23
        box((xx, y - half - 0.012, z + half),
            (size * 0.212, 0.038, size * 0.84),
            wood_light if i % 2 else wood_gold)

    for sign in (-1, 1):
        for h in (0.07, size - 0.07):
            box((x, y + sign * (half + 0.021), z + h),
                (size + 0.05, 0.07, 0.11), wood_dark, bevel=0.009)

    block_beam((x - half + 0.06, y - half - 0.07, z + 0.10),
               (x + half - 0.06, y - half - 0.07, z + size - 0.10),
               0.075, 0.065, wood_dark)


dock_crate(3.58, -17.12, DECK, 0.72)
dock_crate(3.57, -17.92, DECK, 0.74)
dock_crate(3.57, -17.50, DECK + 0.75, 0.65)
dock_crate(2.28, -15.55, DECK, 0.65)

P = None


# ---------------------------------------------------------------------------
# Coastal vegetation
# ---------------------------------------------------------------------------

C = collections["Foliage"]


def pine(x, y, z, height):
    trunk_h = height * 0.60
    cone((x, y, z + trunk_h / 2),
         height * 0.047, height * 0.027, trunk_h, bark, 9)

    for i, (base, top, radius, mat) in enumerate((
        (0.21, 0.64, 0.275, pine1),
        (0.39, 0.83, 0.228, pine2),
        (0.59, 1.00, 0.167, pine3)
    )):
        h = (top - base) * height
        cone((x, y, z + (base + top) * height / 2),
             radius * height, 0.015, h, mat, 10,
             (0, 0, i * 0.27 + rng.uniform(-0.12, 0.12)))


tree_clusters = [
    (3.1, 6.8, 5), (7.0, 7.3, 6), (9.2, 3.3, 5),
    (10.8, -0.3, 4), (3.5, 10.6, 4), (-1.4, 12.1, 3),
    (-8.7, 11.4, 3), (-11.4, 7.4, 3)
]

for cx, cy, count in tree_clusters:
    for i in range(count):
        a = tau * i / count + rng.uniform(-0.23, 0.23)
        radius = 0.0 if i == 0 else rng.uniform(0.95, 1.85)
        x, y = cx + radius * cos(a), cy + radius * sin(a)

        angle = atan2((y - 1) / 17.0, x / 17.8)
        norm = hypot(x / 17.8, (y - 1) / 17.0)
        hill_distance = hypot((x + 6) / 7.65, (y - 4.5) / 6.9)

        if norm >= shoreline_factor(angle) * 0.755 or hill_distance < 1.03:
            continue

        pine(x, y, GROUND - 0.035, rng.uniform(2.4, 4.55))

for x, y, h in (
    (-9.45, 5.35, 3.0), (-8.85, 6.62, 2.75),
    (-4.05, 7.12, 2.55), (-3.36, 5.95, 2.2),
    (-9.22, 3.45, 2.32)
):
    pine(x, y, HILL - 0.035, h)

# Low, scattered coastal shrubs.
for i in range(54):
    a = rng.uniform(0, tau)
    x, y = shore(a, rng.uniform(0.675, 0.765))
    if y < -3.0 or hypot((x + 6) / 7.65, (y - 4.5) / 6.9) < 1.0:
        continue
    r = rng.uniform(0.18, 0.43)
    pebble((x, y, GROUND + 0.10), (r, r * 0.84, r * 0.71),
           rng.choice((pine2, pine3, grass_light)), 1)


# ---------------------------------------------------------------------------
# Gameplay markers
# ---------------------------------------------------------------------------

C = collections["Markers"]
P = None

water_markers = {
    "SPAWN_BOAT": (0.0, -25.40, 0.0),
    "DOCK_DELIVERY": (6.15, -20.30, 0.0),
    "BUOY_SPOT_1": (-9.0, -19.0, 0.0),
    "BUOY_SPOT_2": (11.0, -18.0, 0.0),
    "BUOY_SPOT_3": (22.0, 1.0, 0.0),
    "BUOY_SPOT_4": (-22.0, 5.0, 0.0),
    "REEF_HAZARD_1": (-20.0, -10.0, 0.0),
    "REEF_HAZARD_2": (19.0, -13.0, 0.0),
    "REEF_HAZARD_3": (6.0, 22.0, 0.0),
    "CRATE_SPAWN_1": (-13.0, -15.0, 0.0),
    "CRATE_SPAWN_2": (9.0, -23.0, 0.0),
    "CRATE_SPAWN_3": (21.0, 8.0, 0.0),
}

for name, position in water_markers.items():
    x, y, z = position
    a = atan2((y - 1.0) / 17.0, x / 17.8)
    normalized_radius = hypot(x / 17.8, (y - 1.0) / 17.0)

    if normalized_radius <= shoreline_factor(a) + 0.045:
        raise ValueError(f"{name} is too close to the island")

    if 1.2 < x < 4.8 and -22.9 < y < -10.0:
        raise ValueError(f"{name} overlaps the pier")

    marker = empty(name, position, size=0.42)
    marker["astra_marker"] = True
    marker["waterline"] = True

marker = empty("BEACON_LIGHT",
               (LIGHTHOUSE_X, LIGHTHOUSE_Y, BEACON_Z), size=0.40)
marker["astra_marker"] = True


# ---------------------------------------------------------------------------
# Ocean and foam
# ---------------------------------------------------------------------------

C = collections["Ocean"]

bm = bmesh.new()
bmesh.ops.create_grid(bm, x_segments=168, y_segments=168, size=60.0)

for v in bm.verts:
    x, y, _ = v.co

    min_distance = min(
        hypot(x - p[0], y - p[1]) for p in water_markers.values()
    )
    marker_factor = max(0.0, min(1.0, (min_distance - 3.2) / 3.0))
    coast_factor = max(0.0, min(1.0, (hypot(x, y) - 18.0) / 5.0))

    amplitude = marker_factor * coast_factor

    v.co.z = amplitude * (
        0.037 * sin(0.89 * x + 0.43 * y)
        + 0.026 * sin(1.12 * y - 0.27 * x)
        + 0.012 * cos(1.73 * x + 0.37 * y)
    )

for face in bm.faces:
    face.smooth = True

mesh_object("Ocean_Surface", bm, [sea], C)


def foam_strip(name, start, end, inner, outer, elevation, count):
    bm = bmesh.new()
    rows = []

    for i in range(count + 1):
        t = i / count
        a = start + (end - start) * t
        variation = 0.0027 * sin(17 * a + 0.8)
        x0, y0 = shore(a, inner + variation)
        x1, y1 = shore(a, outer + variation + 0.002 * sin(27 * a))

        rows.append((
            bm.verts.new((x0, y0, elevation)),
            bm.verts.new((x1, y1, elevation))
        ))

    for i in range(count):
        bm.faces.new((rows[i][0], rows[i][1],
                      rows[i + 1][1], rows[i + 1][0]))

    mesh_object(name, bm, [foam], C)


foam_strip("Shoreline Foam", 0.0, tau, 1.0015, 1.0125, 0.037, 224)

for i in range(15):
    a = tau * i / 15 + rng.uniform(-0.025, 0.025)
    foam_strip("Breaking Wave %02d" % i, a, a + rng.uniform(0.11, 0.26),
               1.025, 1.032, 0.045, 11)

# Fine stylized glints in the cove and open sea.
for i in range(135):
    x = rng.uniform(-37, 37)
    y = rng.uniform(-34, 30)

    if hypot(x, y - 1) < 19.6:
        continue

    if any(hypot(x - p[0], y - p[1]) < 2.9
           for p in water_markers.values()):
        continue

    length = rng.uniform(0.35, 1.65)
    box((x, y, 0.081), (length, 0.035, 0.012), sea_glint,
        (0, 0, rng.uniform(-0.22, 0.22)))

flush_batches()

scene.frame_set(1)
bpy.context.view_layer.update()


# ---------------------------------------------------------------------------
# Save and export
# ---------------------------------------------------------------------------

def export_glb(path, use_sel=False):
    if use_sel and not bpy.context.selected_objects:
        raise RuntimeError("Selection export requested without selected objects")

    removed = []
    try:
        for tree, source, destination in procedural_links:
            for link in list(destination.links):
                tree.links.remove(link)
            removed.append((tree, source, destination))

        bpy.context.view_layer.update()

        result = bpy.ops.export_scene.gltf(
            filepath=str(path),
            export_format='GLB',
            export_apply=True,
            export_yup=True,
            export_materials='EXPORT',
            use_selection=use_sel,
            export_extras=True,
            export_animations=True,
            export_frame_range=True,
            export_force_sampling=True
        )

        if 'FINISHED' not in result or not path.is_file():
            raise RuntimeError(f"Failed to export {path}")

    finally:
        for tree, source, destination in removed:
            tree.links.new(source, destination)


blend_path = BLEND / "island_harbor.blend"
glb_path = EXPORT / "island_harbor.glb"

bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
export_glb(glb_path)

print(f"Astra Harbor island saved: {blend_path}")
print(f"Astra Harbor island exported: {glb_path}")
print(f"Gameplay markers: {len(water_markers) + 1}")
