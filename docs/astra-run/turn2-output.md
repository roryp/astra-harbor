Astra Harbor uses a warm, hand-crafted maritime palette, faceted coastal geology, layered timber detailing, and a shared meter-scale coordinate system. The scripts retain procedural materials in the `.blend` files while temporarily substituting compatible PBR base colors for GLB export, since glTF cannot directly encode Blender procedural shader graphs. The boat also receives an export-only heading correction because Blender’s standard Y-up conversion maps Blender `-Y` to glTF `+Z`, rather than `-Z`. Run the three builders before the renderer. I’ve checked the geometry, coordinate conventions, and API usage statically, but cannot execute Blender in this environment, so runtime validation on your installed Blender build remains necessary.

=== FILE: blender/scripts/build_island_harbor.py ===
```python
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
```
=== END FILE ===

=== FILE: blender/scripts/build_courier_boat.py ===
```python
"""Build Astra Harbor's playable wooden courier tug.

Blender design coordinates:
    Forward = -Y
    Up      = +Z
    Water   = Z 0

Run:
    blender -b --python blender/scripts/build_courier_boat.py
"""

from pathlib import Path
from math import sin, cos, pi, tau, atan2, hypot

import bpy
import bmesh
from mathutils import Vector


ROOT = Path(__file__).resolve().parents[2]
BLEND = ROOT / "blend"
EXPORT = ROOT / "exports"

for directory in (BLEND, EXPORT):
    directory.mkdir(parents=True, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)

scene = bpy.context.scene or bpy.data.scenes.new("Courier Boat")
if bpy.context.window:
    bpy.context.window.scene = scene

scene.name = "Astra Harbor - Courier Boat"
scene.world = scene.world or bpy.data.worlds.new("Boat World")
scene.unit_settings.system = 'METRIC'
scene.unit_settings.scale_length = 1.0
scene.frame_start = 1
scene.frame_end = 60
scene.render.fps = 24

col = bpy.data.collections.new("CourierBoat")
scene.collection.children.link(col)

procedural_links = []


# ---------------------------------------------------------------------------
# Procedural PBR materials
# ---------------------------------------------------------------------------

def rgba(hex_color, alpha=1.0):
    h = hex_color.lstrip("#")

    def convert(v):
        v /= 255.0
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return tuple(convert(int(h[i:i + 2], 16)) for i in (0, 2, 4)) + (alpha,)


def set_bsdf_input(bsdf, name, value):
    if name in bsdf.inputs:
        bsdf.inputs[name].default_value = value


def material(name, color, roughness=0.55, metal=0.0,
             noise=0.0, emission=0.0, alpha=1.0, wood=False):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    color_value = rgba(color, alpha)
    mat.diffuse_color = color_value

    tree = mat.node_tree
    nodes = tree.nodes
    links = tree.links

    p = nodes.get("Principled BSDF")
    if p is None:
        p = nodes.new("ShaderNodeBsdfPrincipled")
        out = nodes.get("Material Output") or nodes.new("ShaderNodeOutputMaterial")
        links.new(p.outputs["BSDF"], out.inputs["Surface"])

    set_bsdf_input(p, "Base Color", color_value)
    set_bsdf_input(p, "Roughness", roughness)
    set_bsdf_input(p, "Metallic", metal)
    set_bsdf_input(p, "Alpha", alpha)
    set_bsdf_input(p, "IOR", 1.46)
    set_bsdf_input(p, "Specular IOR Level", 0.42)

    if wood:
        set_bsdf_input(p, "Coat Weight", 0.16)
        set_bsdf_input(p, "Coat Roughness", 0.29)

    if emission:
        set_bsdf_input(p, "Emission Color", color_value)
        set_bsdf_input(p, "Emission Strength", emission)

    if alpha < 1 and hasattr(mat, "surface_render_method"):
        mat.surface_render_method = 'DITHERED'

    if noise:
        coord = nodes.new("ShaderNodeTexCoord")
        coord.location = (-780, 0)
        socket = coord.outputs["Object"]

        if wood:
            grain = nodes.new("ShaderNodeVectorMath")
            grain.operation = 'MULTIPLY'
            grain.inputs[1].default_value = (5.6, 0.85, 7.0)
            grain.location = (-610, 0)
            links.new(socket, grain.inputs[0])
            socket = grain.outputs[0]

        texture = nodes.new("ShaderNodeTexNoise")
        texture.location = (-420, 0)
        texture.inputs["Scale"].default_value = noise
        texture.inputs["Detail"].default_value = 3.0
        links.new(socket, texture.inputs["Vector"])

        mix = nodes.new("ShaderNodeMix")
        mix.data_type = 'RGBA'
        mix.location = (-180, 70)
        mix.inputs[6].default_value = tuple(
            c * 0.62 for c in color_value[:3]
        ) + (1.0,)
        mix.inputs[7].default_value = tuple(
            min(1.0, c * 1.38) for c in color_value[:3]
        ) + (1.0,)

        links.new(texture.outputs["Fac"], mix.inputs[0])
        links.new(mix.outputs[2], p.inputs["Base Color"])
        procedural_links.append((tree, mix.outputs[2], p.inputs["Base Color"]))

    return mat


oak = material("Boat | varnished oak", "995933", 0.52, noise=3.2, wood=True)
teak = material("Boat | deck teak", "C98D54", 0.65, noise=3.8, wood=True)
teak_light = material("Boat | honey teak", "D9A56A", 0.60, noise=3.5, wood=True)
walnut = material("Boat | dark walnut", "503326", 0.64, noise=4.2, wood=True)
navy = material("Boat | midnight navy", "16354A", 0.44, noise=5.2)
crimson = material("Boat | crimson stripe", "BC3732", 0.44, noise=5.0)
cream = material("Boat | ivory enamel", "EFE4C7", 0.42, noise=5.2)
brass = material("Boat | warm brass", "DEAA50", 0.25, 0.84, noise=5.0)
iron = material("Boat | black iron", "242E34", 0.42, 0.78)
glass = material("Boat | wheelhouse glass", "79B5C7", 0.12, 0.07, alpha=0.26)
rope = material("Boat | hemp rope", "D7B17B", 0.88, noise=8.0)
red = material("Boat | life ring red", "E34131", 0.53)
white = material("Boat | life ring white", "F5F0DA", 0.52)
lamp = material("Boat | bow lamp", "FFD076", 0.21, emission=8.0)
port_light = material("Boat | port light", "FF3428", 0.24, emission=5.0)
starboard_light = material("Boat | starboard light", "34F190", 0.24, emission=5.0)
instrument = material("Boat | instrument dials", "83D6D1", 0.30, emission=1.4)


# ---------------------------------------------------------------------------
# Geometry helpers and transform hierarchy
# ---------------------------------------------------------------------------

def empty(name, location=(0, 0, 0), parent=None):
    ob = bpy.data.objects.new(name, None)
    col.objects.link(ob)
    ob.parent = parent
    ob.location = location
    ob.empty_display_type = 'PLAIN_AXES'
    ob.empty_display_size = 0.15
    return ob


root = empty("CourierBoat")
heading = empty("Boat_ArtHeading", parent=root)
motion = empty("Boat_HullMotion", parent=heading)

root["asset_type"] = "playable_boat"
root["waterline_z"] = 0.0
root["blender_forward"] = "-Y"
root["gltf_forward"] = "-Z"


def finish(name, bm, mats, position=(0, 0, 0),
           rotation=(0, 0, 0), parent=None):
    mesh = bpy.data.meshes.new(name + " Mesh")

    if not isinstance(mats, (tuple, list)):
        mats = [mats]

    for mat in mats:
        mesh.materials.append(mat)

    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    ob = bpy.data.objects.new(name, mesh)
    col.objects.link(ob)
    ob.parent = motion if parent is None else parent
    ob.location = position
    ob.rotation_euler = rotation
    return ob


def box(name, position, dimensions, mat, rotation=(0, 0, 0),
        bevel=0.0, parent=None):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, verts=list(bm.verts), vec=Vector(dimensions))

    if bevel:
        bm.normal_update()
        bmesh.ops.bevel(
            bm, geom=list(bm.edges),
            offset=min(bevel, min(dimensions) * 0.23),
            segments=2, profile=0.5, affect='EDGES'
        )

    return finish(name, bm, mat, position, rotation, parent)


def cone(name, position, r0, r1, depth, mat, sides=16,
         rotation=(0, 0, 0), parent=None, smooth=False):
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm, cap_ends=True, cap_tris=False, segments=sides,
        radius1=r0, radius2=r1, depth=depth
    )
    if smooth:
        for face in bm.faces:
            face.smooth = len(face.verts) == 4

    return finish(name, bm, mat, position, rotation, parent)


def cylinder(name, position, radius, depth, mat, sides=16,
             rotation=(0, 0, 0), parent=None):
    return cone(name, position, radius, radius, depth, mat,
                sides, rotation, parent, True)


def beam(name, a, b, radius, mat, sides=8, parent=None):
    a, b = Vector(a), Vector(b)
    d = b - a

    return cylinder(name, (a + b) / 2, radius, d.length, mat,
                    sides, d.to_track_quat('Z', 'Y').to_euler(), parent)


def block_beam(name, a, b, width, depth, mat, parent=None):
    a, b = Vector(a), Vector(b)
    delta = b - a

    return box(name, (a + b) / 2, (width, depth, delta.length),
               mat, delta.to_track_quat('Z', 'Y').to_euler(),
               min(width, depth) * 0.15, parent)


def ellipsoid(name, position, radii, mat, rotation=(0, 0, 0),
              parent=None, subdivisions=2):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, radius=1.0, subdivisions=subdivisions)
    bmesh.ops.scale(bm, verts=list(bm.verts), vec=Vector(radii))
    for f in bm.faces:
        f.smooth = True
    return finish(name, bm, mat, position, rotation, parent)


def torus(name, position, radius, tube, mat, rotation=(0, 0, 0),
          segments=32, sides=8, parent=None, striped=False):
    bm = bmesh.new()
    rings = []

    for i in range(segments):
        a = tau * i / segments
        row = []
        for j in range(sides):
            b = tau * j / sides
            r = radius + tube * cos(b)
            row.append(bm.verts.new((r * cos(a), r * sin(a), tube * sin(b))))
        rings.append(row)

    for i in range(segments):
        for j in range(sides):
            face = bm.faces.new((
                rings[i][j],
                rings[(i + 1) % segments][j],
                rings[(i + 1) % segments][(j + 1) % sides],
                rings[i][(j + 1) % sides]
            ))
            face.smooth = True
            if striped:
                face.material_index = 1 if (i % (segments // 4)) < 3 else 0

    return finish(name, bm, mat, position, rotation, parent)


def polyhedron(name, vertices, faces, mat):
    bm = bmesh.new()
    verts = [bm.verts.new(v) for v in vertices]
    for face in faces:
        bm.faces.new([verts[i] for i in face])
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    return finish(name, bm, mat)


# ---------------------------------------------------------------------------
# Lofted hull
# ---------------------------------------------------------------------------

# Each station contains longitudinal position, half beam and keel depth.
stations = [
    (-1.72, 0.035, -0.135),
    (-1.60, 0.235, -0.195),
    (-1.40, 0.435, -0.260),
    (-1.12, 0.635, -0.320),
    (-0.78, 0.775, -0.360),
    (-0.36, 0.842, -0.385),
    (0.08, 0.850, -0.390),
    (0.48, 0.836, -0.370),
    (0.84, 0.790, -0.330),
    (1.15, 0.725, -0.255),
    (1.36, 0.665, -0.205),
    (1.45, 0.607, -0.175),
]

hull_bm = bmesh.new()
sections = []

for y, width, depth in stations:
    half_section = [
        (0.995 * width, 0.440),
        (1.000 * width, 0.325),
        (0.960 * width, 0.075),
        (0.890 * width, -0.065),
        (0.625 * width, depth * 0.65),
        (0.075 * width, depth),
    ]

    cross_section = (
        [(-x, z) for x, z in half_section]
        + list(reversed(half_section))
    )

    sections.append([
        hull_bm.verts.new((x, y, z)) for x, z in cross_section
    ])

section_size = len(sections[0])

for i in range(len(sections) - 1):
    for j in range(section_size):
        k = (j + 1) % section_size

        face = hull_bm.faces.new((
            sections[i][j], sections[i + 1][j],
            sections[i + 1][k], sections[i][k]
        ))

        if j == section_size - 1:
            face.material_index = 3
        else:
            layer = min(j, section_size - 2 - j)
            face.material_index = (0, 1, 2, 0, 0, 0)[layer]
            face.smooth = layer in (0, 1, 2, 3, 4)

hull_bm.faces.new(sections[0]).material_index = 0
hull_bm.faces.new(list(reversed(sections[-1]))).material_index = 0

bmesh.ops.recalc_face_normals(hull_bm, faces=list(hull_bm.faces))
finish("Hull - lofted timber shell", hull_bm, [navy, oak, crimson, walnut])


def width_at(y):
    for (y0, w0, _), (y1, w1, _) in zip(stations[:-1], stations[1:]):
        if y0 <= y <= y1:
            t = (y - y0) / (y1 - y0)
            return w0 + t * (w1 - w0)
    return stations[0][1] if y < stations[0][0] else stations[-1][1]


# Gunwale, brass rubbing strip and keel.
for i in range(len(stations) - 1):
    y0, w0, d0 = stations[i]
    y1, w1, d1 = stations[i + 1]

    for side in (-1, 1):
        beam("Gunwale", (side * w0 * 0.986, y0, 0.465),
             (side * w1 * 0.986, y1, 0.465), 0.041, walnut, 10)

        beam("Brass rub rail", (side * w0 * 1.002, y0, 0.318),
             (side * w1 * 1.002, y1, 0.318), 0.023, brass, 8)

        beam("Waterline piping", (side * w0 * 0.965, y0, 0.078),
             (side * w1 * 0.965, y1, 0.078), 0.009, cream, 6)

    block_beam("Keel", (0, y0, d0 - 0.018),
               (0, y1, d1 - 0.018), 0.077, 0.067, walnut)

beam("Stern gunwale", (-0.60, 1.45, 0.465),
     (0.60, 1.45, 0.465), 0.043, walnut, 10)

# Individually fitted transverse deck boards.
for i in range(29):
    y0 = -1.695 + i * 3.125 / 29
    y1 = -1.695 + (i + 1) * 3.125 / 29 - 0.007
    w0 = max(0.015, width_at(y0) * 0.968 - 0.032)
    w1 = max(0.015, width_at(y1) * 0.968 - 0.032)

    vertices = [
        (-w0, y0, 0.438), (w0, y0, 0.438),
        (w1, y1, 0.438), (-w1, y1, 0.438),
        (-w0, y0, 0.460), (w0, y0, 0.460),
        (w1, y1, 0.460), (-w1, y1, 0.460)
    ]

    faces = [
        (0, 3, 2, 1), (4, 5, 6, 7),
        (0, 1, 5, 4), (1, 2, 6, 5),
        (2, 3, 7, 6), (3, 0, 4, 7)
    ]

    polyhedron("Deck board %02d" % i, vertices, faces,
               teak_light if i % 3 == 0 else teak)


# ---------------------------------------------------------------------------
# Wheelhouse cabin
# ---------------------------------------------------------------------------

box("Cabin sill", (0, -0.015, 0.515), (1.245, 1.40, 0.105),
    walnut, bevel=0.025)

box("Cabin lower body", (0, -0.015, 0.755), (1.18, 1.30, 0.405),
    cream, bevel=0.035)

for side in (-1, 1):
    for i in range(4):
        box("Cabin side strake",
            (side * 0.596, -0.015, 0.602 + i * 0.094),
            (0.022, 1.235, 0.016), teak, bevel=0.003)

box("Windshield sill", (0, -0.67, 0.957),
    (1.245, 0.094, 0.092), walnut, bevel=0.015)
box("Rear window sill", (0, 0.635, 0.957),
    (1.245, 0.094, 0.092), walnut, bevel=0.015)

front_bottom = -0.675
front_top = -0.485
glass_bottom = 0.989
glass_top = 1.565
wind_height = glass_top - glass_bottom
wind_delta = front_top - front_bottom
wind_length = hypot(wind_height, wind_delta)
wind_rotation = -atan2(wind_delta, wind_height)

for side in (-1, 1):
    box("Sloping front windshield",
        (side * 0.278, (front_bottom + front_top) / 2,
         (glass_bottom + glass_top) / 2),
        (0.512, 0.022, wind_length), glass, (wind_rotation, 0, 0))

for x in (-0.58, 0, 0.58):
    block_beam("Windshield mullion",
               (x, front_bottom, glass_bottom - 0.025),
               (x, front_top, glass_top + 0.035),
               0.060, 0.065, walnut)

box("Windshield header", (0, front_top, 1.575),
    (1.23, 0.085, 0.083), walnut, bevel=0.012)

# Tapered side glazing, split into two panes.
for side in (-1, 1):
    x = side * 0.58

    outlines = [
        [
            (x, front_bottom, glass_bottom),
            (x, -0.02, glass_bottom),
            (x, -0.02, glass_top),
            (x, front_top, glass_top)
        ],
        [
            (x, 0.015, glass_bottom),
            (x, 0.605, glass_bottom),
            (x, 0.605, glass_top),
            (x, 0.015, glass_top)
        ]
    ]

    for outline in outlines:
        bm = bmesh.new()
        verts = [bm.verts.new(v) for v in outline]
        bm.faces.new(verts if side > 0 else list(reversed(verts)))
        finish("Wheelhouse side glass", bm, glass)

    for y in (0.0, 0.625):
        box("Wheelhouse upright", (x, y, 1.28),
            (0.067, 0.071, 0.665), walnut, bevel=0.009)

    box("Side window sill", (x, -0.01, 0.975),
        (0.073, 1.31, 0.075), walnut, bevel=0.008)
    box("Side window header", (x, 0.07, 1.585),
        (0.073, 1.18, 0.075), walnut, bevel=0.008)

# Rear glazing and central frame.
for side in (-1, 1):
    box("Aft wheelhouse glass", (side * 0.28, 0.625, 1.276),
        (0.50, 0.022, 0.565), glass)

box("Aft mullion", (0, 0.632, 1.28),
    (0.065, 0.069, 0.65), walnut, bevel=0.009)

box("Cabin roof trim", (0, 0.06, 1.635),
    (1.43, 1.54, 0.115), navy, bevel=0.035)
box("Cabin roof", (0, 0.06, 1.709),
    (1.37, 1.48, 0.075), cream, bevel=0.027)

for side in (-1, 1):
    beam("Roof grab rail", (side * 0.48, -0.30, 1.86),
         (side * 0.48, 0.40, 1.86), 0.020, brass)

    for y in (-0.30, 0.40):
        beam("Grab rail support", (side * 0.48, y, 1.74),
             (side * 0.48, y, 1.86), 0.016, brass)

# Navigation lights: looking forward along -Y, port is +X.
for x, light_mat, label in (
    (0.605, port_light, "Port red"),
    (-0.605, starboard_light, "Starboard green")
):
    cylinder(label + " mounting", (x, -0.49, 1.773),
             0.084, 0.066, brass, 12)
    ellipsoid(label + " lens", (x, -0.49, 1.841),
              (0.069, 0.069, 0.085), light_mat)

# Interior console, dials and wooden helm.
box("Helm dashboard", (0, -0.405, 0.983),
    (0.77, 0.19, 0.135), walnut, bevel=0.025)

for x in (-0.145, 0.145):
    cylinder("Instrument bezel", (x, -0.301, 1.015),
             0.069, 0.029, brass, 16, (pi / 2, 0, 0))
    cylinder("Instrument dial", (x, -0.28, 1.015),
             0.050, 0.018, instrument, 16, (pi / 2, 0, 0))

wheel_center = Vector((0, -0.205, 1.198))

beam("Helm shaft", (0, -0.40, 1.08), wheel_center,
     0.044, brass, 12)

torus("Brass helm wheel", wheel_center, 0.205, 0.024,
      brass, (pi / 2, 0, 0), 32, 8)

for i in range(6):
    a = tau * i / 6
    end = wheel_center + Vector((0.242 * cos(a), 0, 0.242 * sin(a)))
    beam("Helm spoke", wheel_center, end, 0.014, brass)
    ellipsoid("Helm handle", end, (0.024, 0.023, 0.026), walnut)

cylinder("Helm hub", wheel_center, 0.051, 0.065,
         brass, 16, (pi / 2, 0, 0))

box("Captain seat", (0, 0.265, 0.985), (0.43, 0.32, 0.10),
    walnut, bevel=0.03)
box("Captain backrest", (0, 0.405, 1.14), (0.43, 0.09, 0.32),
    crimson, bevel=0.027)


# ---------------------------------------------------------------------------
# Funnel, bow lantern and deck fittings
# ---------------------------------------------------------------------------

cylinder("Funnel foot", (0, 0.975, 0.56), 0.224, 0.19, iron, 20)
cone("Brass smokestack", (0, 0.975, 1.245),
     0.173, 0.139, 1.32, brass, 20, smooth=True)

for z, r in ((0.74, 0.177), (1.36, 0.161), (1.78, 0.15)):
    cylinder("Funnel iron band", (0, 0.975, z), r + 0.014, 0.07, iron, 20)

cone("Stack crown", (0, 0.975, 1.941),
     0.152, 0.192, 0.15, iron, 20)
cylinder("Funnel lip", (0, 0.975, 2.027), 0.205, 0.041, brass, 20)
cylinder("Funnel opening", (0, 0.975, 2.052), 0.143, 0.015, iron, 20)

# Bow lantern swings about its mounting pin.
cylinder("Bow lamp base", (0, -1.335, 0.548), 0.112, 0.17, brass, 16)

lantern = empty("Boat_BowLantern", (0, -1.335, 0.626), motion)

cylinder("Lantern lower rim", (0, 0, 0.025),
         0.135, 0.054, brass, 12, parent=lantern)
cylinder("Lantern warm glass", (0, 0, 0.165),
         0.101, 0.235, lamp, 12, parent=lantern)
cone("Lantern brass cap", (0, 0, 0.327),
     0.151, 0.065, 0.10, brass, 12, parent=lantern)

for i in range(4):
    a = tau * i / 4 + pi / 4
    cylinder("Lantern cage",
             (0.114 * cos(a), 0.114 * sin(a), 0.167),
             0.011, 0.255, brass, 6, parent=lantern)

torus("Lantern carrying ring", (0, 0, 0.414), 0.062, 0.012,
      brass, (pi / 2, 0, 0), 20, 6, lantern)

empty("BowSocket", (0, -0.19, 0.185), lantern)

# Stern cleat.
cylinder("Stern cleat foot", (0.355, 1.225, 0.505),
         0.11, 0.09, brass, 12)
cylinder("Stern cleat body", (0.355, 1.225, 0.588),
         0.055, 0.12, iron, 12)
beam("Stern cleat horns", (0.205, 1.225, 0.657),
     (0.505, 1.225, 0.657), 0.033, brass, 10)

for i in range(5):
    torus("Stern rope coil", (-0.385, 1.035, 0.482 + i * 0.006),
          0.073 + i * 0.026, 0.014, rope, segments=24, sides=6)

beam("Loose rope end", (-0.56, 1.035, 0.49),
     (-0.61, 1.22, 0.49), 0.014, rope, 6)

# Striped rescue ring on the starboard side.
torus("Life preserver", (-0.652, 0.125, 0.905),
      0.236, 0.060, [red, white], (0, pi / 2, 0),
      segments=40, sides=10, striped=True)

torus("Life preserver grab rope", (-0.652, 0.125, 0.905),
      0.313, 0.011, rope, (0, pi / 2, 0), 40, 6)

for z in (0.67, 1.14):
    box("Life ring bracket", (-0.615, 0.125, z),
        (0.105, 0.075, 0.08), brass, bevel=0.009)


# ---------------------------------------------------------------------------
# Rudder and animated propeller
# ---------------------------------------------------------------------------

beam("Propeller shaft", (0, 1.22, -0.224),
     (0, 1.555, -0.224), 0.045, brass, 12)

prop = empty("Boat_Propeller", (0, 1.547, -0.224), motion)

cylinder("Propeller boss", (0, 0, 0), 0.065, 0.123,
         brass, 16, (pi / 2, 0, 0), prop)

for i in range(3):
    a = tau * i / 3

    # Each blade has a local pitch and a radial sweep.
    blade = empty("Propeller Blade Pivot %d" % i, parent=prop)
    blade.rotation_euler.y = a

    ellipsoid("Brass propeller blade", (0.024, 0, 0.115),
              (0.056, 0.021, 0.094), brass,
              (0.0, 0.22, 0.43), blade, 2)

cylinder("Rudder stock", (0, 1.665, -0.053),
         0.032, 0.59, iron, 12)
box("Stern rudder", (0, 1.676, -0.222),
    (0.055, 0.126, 0.345), navy, bevel=0.018)

beam("Rudder tiller linkage", (0, 1.40, 0.15),
     (0, 1.665, 0.145), 0.025, brass)


# ---------------------------------------------------------------------------
# Gentle 60-frame animation
# ---------------------------------------------------------------------------

# Dense keys avoid relying on version-specific Action/F-Curve interfaces.
# Frame 60 returns to the exact pose at frame 1.
for frame in range(1, 61):
    phase = tau * (frame - 1) / 59

    motion.location.z = 0.014 * sin(phase)
    motion.rotation_euler.x = 0.008 * sin(phase)
    motion.rotation_euler.y = 0.015 * sin(phase * 2)

    motion.keyframe_insert(data_path="location", index=2, frame=frame)
    motion.keyframe_insert(data_path="rotation_euler", index=0, frame=frame)
    motion.keyframe_insert(data_path="rotation_euler", index=1, frame=frame)

    prop.rotation_euler.y = -2.0 * phase
    prop.keyframe_insert(data_path="rotation_euler", index=1, frame=frame)

    lantern.rotation_euler.y = 0.037 * sin(phase * 2)
    lantern.keyframe_insert(data_path="rotation_euler", index=1, frame=frame)

for ob, name in (
    (motion, "Courier_HullLife"),
    (prop, "Courier_PropellerSpin"),
    (lantern, "Courier_LanternSway")
):
    if ob.animation_data and ob.animation_data.action:
        ob.animation_data.action.name = name

scene.frame_set(1)
bpy.context.view_layer.update()


# ---------------------------------------------------------------------------
# Save native Blender file and export glTF
# ---------------------------------------------------------------------------

def export_glb(path, use_sel=False):
    if use_sel and not bpy.context.selected_objects:
        raise RuntimeError("No objects selected for GLB export")

    removed = []

    try:
        for tree, source, destination in procedural_links:
            for link in list(destination.links):
                tree.links.remove(link)
            removed.append((tree, source, destination))

        # Standard Blender Y-up conversion is (x, z, -y).
        # This export-only rotation converts the -Y-designed bow into -Z.
        heading.rotation_euler.z = pi
        bpy.context.view_layer.update()

        options = {
            "export_animations": True,
            "export_frame_range": True,
            "export_force_sampling": True,
            "export_extras": True,
        }

        # Merge active actions into one synchronized clip where supported.
        try:
            properties = bpy.ops.export_scene.gltf.get_rna_type().properties
            prop_rna = properties.get("export_animation_mode")
            if prop_rna:
                modes = {item.identifier for item in prop_rna.enum_items}
                if "ACTIVE_ACTIONS" in modes:
                    options["export_animation_mode"] = "ACTIVE_ACTIONS"
        except (AttributeError, TypeError, RuntimeError):
            pass

        result = bpy.ops.export_scene.gltf(
            filepath=str(path),
            export_format='GLB',
            export_apply=True,
            export_yup=True,
            export_materials='EXPORT',
            use_selection=use_sel,
            **options
        )

        if 'FINISHED' not in result or not path.is_file():
            raise RuntimeError(f"Failed to export {path}")

    finally:
        heading.rotation_euler.z = 0.0
        for tree, source, destination in removed:
            tree.links.new(source, destination)
        bpy.context.view_layer.update()


blend_path = BLEND / "courier_boat.blend"
glb_path = EXPORT / "courier_boat.glb"

bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
export_glb(glb_path)

print(f"Courier boat saved: {blend_path}")
print(f"Courier boat exported: {glb_path}")
```
=== END FILE ===

=== FILE: blender/scripts/build_harbor_props.py ===
```python
"""Build the cargo crate, bell buoy and reef hazard prefab library.

Run:
    blender -b --python blender/scripts/build_harbor_props.py
"""

from pathlib import Path
from math import sin, cos, pi, tau
import random

import bpy
import bmesh
from mathutils import Vector


ROOT = Path(__file__).resolve().parents[2]
BLEND = ROOT / "blend"
EXPORT = ROOT / "exports"

for directory in (BLEND, EXPORT):
    directory.mkdir(parents=True, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)

scene = bpy.context.scene or bpy.data.scenes.new("Harbor Props")
if bpy.context.window:
    bpy.context.window.scene = scene

scene.name = "Astra Harbor - Prop Library"
scene.world = scene.world or bpy.data.worlds.new("Prop World")
scene.unit_settings.system = 'METRIC'
scene.unit_settings.scale_length = 1.0

rng = random.Random(15026)

procedural_links = []
prefabs = {}
C = None
P = None


# ---------------------------------------------------------------------------
# Procedural materials
# ---------------------------------------------------------------------------

def rgba(hex_color):
    h = hex_color.lstrip("#")

    def convert(v):
        v /= 255.0
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return tuple(convert(int(h[i:i + 2], 16)) for i in (0, 2, 4)) + (1.0,)


def set_bsdf_input(bsdf, name, value):
    if name in bsdf.inputs:
        bsdf.inputs[name].default_value = value


def material(name, color, rough=0.64, metal=0.0, noise=0.0, emission=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True

    value = rgba(color)
    mat.diffuse_color = value

    tree = mat.node_tree
    nodes = tree.nodes
    links = tree.links

    bsdf = nodes.get("Principled BSDF")
    if bsdf is None:
        bsdf = nodes.new("ShaderNodeBsdfPrincipled")
        output = nodes.get("Material Output") or nodes.new("ShaderNodeOutputMaterial")
        links.new(bsdf.outputs["BSDF"], output.inputs["Surface"])

    set_bsdf_input(bsdf, "Base Color", value)
    set_bsdf_input(bsdf, "Roughness", rough)
    set_bsdf_input(bsdf, "Metallic", metal)
    set_bsdf_input(bsdf, "IOR", 1.46)
    set_bsdf_input(bsdf, "Specular IOR Level", 0.39)

    if emission:
        set_bsdf_input(bsdf, "Emission Color", value)
        set_bsdf_input(bsdf, "Emission Strength", emission)

    if noise:
        coord = nodes.new("ShaderNodeTexCoord")
        coord.location = (-620, 0)

        tex = nodes.new("ShaderNodeTexNoise")
        tex.location = (-425, 0)
        tex.inputs["Scale"].default_value = noise
        tex.inputs["Detail"].default_value = 3.3
        tex.inputs["Roughness"].default_value = 0.65
        links.new(coord.outputs["Object"], tex.inputs["Vector"])

        mix = nodes.new("ShaderNodeMix")
        mix.data_type = 'RGBA'
        mix.location = (-190, 75)

        mix.inputs[6].default_value = tuple(c * 0.57 for c in value[:3]) + (1.0,)
        mix.inputs[7].default_value = tuple(
            min(1.0, c * 1.43) for c in value[:3]
        ) + (1.0,)

        links.new(tex.outputs["Fac"], mix.inputs[0])
        links.new(mix.outputs[2], bsdf.inputs["Base Color"])
        procedural_links.append((tree, mix.outputs[2], bsdf.inputs["Base Color"]))

    return mat


oak = material("Props | oak", "91603D", 0.74, noise=5.5)
honey = material("Props | honey timber", "C28D54", 0.69, noise=5.0)
pine = material("Props | pale timber", "D2A56A", 0.72, noise=4.6)
darkwood = material("Props | crate frame", "67432D", 0.78, noise=5.2)
iron = material("Props | forged iron", "26323C", 0.43, 0.78, noise=6.0)
brass = material("Props | ship brass", "DAA447", 0.27, 0.83, noise=5.0)
rope = material("Props | hemp", "D9B681", 0.88, noise=10.0)
red = material("Props | safety red", "C53D34", 0.46, 0.28, noise=5.0)
white = material("Props | safety white", "EEE9D6", 0.51, 0.21, noise=5.0)
rubber = material("Props | pontoon fender", "25343C", 0.72)
amber = material("Props | amber crystal", "FFAD31", 0.23, emission=5.8)
beacon = material("Props | buoy lantern", "FF6748", 0.20, emission=7.6)
basalt = material("Props | basalt", "293845", 0.90, noise=4.4)
basalt2 = material("Props | basalt blue", "3D5060", 0.89, noise=5.7)
basalt3 = material("Props | basalt facets", "50616B", 0.91, noise=5.1)
wetstone = material("Props | wet basalt", "1E333B", 0.43, noise=5.0)
shell = material("Props | shell ivory", "DBC7A2", 0.91, noise=9.0)
foam = material("Props | reef foam", "CBEFE4", 0.53, emission=0.15)
foam_blue = material("Props | reef wake", "7BCBC9", 0.48, emission=0.09)


# ---------------------------------------------------------------------------
# Mesh and prefab helpers
# ---------------------------------------------------------------------------

def begin_prefab(name, inspection_x):
    global C, P

    C = bpy.data.collections.new(name)
    scene.collection.children.link(C)

    P = bpy.data.objects.new(name, None)
    C.objects.link(P)
    P.empty_display_type = 'PLAIN_AXES'
    P.empty_display_size = 0.23
    P.location = (inspection_x, 0, 0)
    P["prefab_name"] = name

    prefabs[name] = (C, P)
    return P


def finish(name, bm, mats, position=(0, 0, 0), rotation=(0, 0, 0)):
    mesh = bpy.data.meshes.new(name + " Mesh")
    if not isinstance(mats, (list, tuple)):
        mats = [mats]

    for mat in mats:
        mesh.materials.append(mat)

    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    ob = bpy.data.objects.new(name, mesh)
    C.objects.link(ob)
    ob.parent = P
    ob.location = position
    ob.rotation_euler = rotation
    return ob


def box(name, position, dimensions, mat, rotation=(0, 0, 0), bevel=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, verts=list(bm.verts), vec=Vector(dimensions))

    if bevel:
        bm.normal_update()
        bmesh.ops.bevel(
            bm, geom=list(bm.edges),
            offset=min(bevel, min(dimensions) * 0.23),
            segments=1, profile=0.5, affect='EDGES'
        )

    return finish(name, bm, mat, position, rotation)


def cone(name, position, r0, r1, height, mat, count=16,
         rotation=(0, 0, 0), smooth=False):
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm, cap_ends=True, cap_tris=False, segments=count,
        radius1=r0, radius2=r1, depth=height
    )

    if smooth:
        for face in bm.faces:
            face.smooth = len(face.verts) == 4

    return finish(name, bm, mat, position, rotation)


def cylinder(name, position, radius, height, mat, count=16,
             rotation=(0, 0, 0)):
    return cone(name, position, radius, radius, height, mat,
                count, rotation, True)


def beam(name, start, end, radius, mat, count=8):
    start, end = Vector(start), Vector(end)
    d = end - start
    return cylinder(name, (start + end) / 2, radius, d.length,
                    mat, count, d.to_track_quat('Z', 'Y').to_euler())


def block_beam(name, start, end, width, depth, mat):
    start, end = Vector(start), Vector(end)
    d = end - start
    return box(name, (start + end) / 2, (width, depth, d.length),
               mat, d.to_track_quat('Z', 'Y').to_euler(), 0.009)


def ellipsoid(name, position, dimensions, mat, subdivisions=2):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=subdivisions, radius=1.0)
    bmesh.ops.scale(bm, verts=list(bm.verts), vec=Vector(dimensions))
    return finish(name, bm, mat, position)


def torus(name, position, major, minor, mat, rotation=(0, 0, 0),
          segments=32, sides=8):
    bm = bmesh.new()
    vertices = []

    for i in range(segments):
        a = tau * i / segments
        row = []
        for j in range(sides):
            b = tau * j / sides
            r = major + minor * cos(b)
            row.append(bm.verts.new((r * cos(a), r * sin(a), minor * sin(b))))
        vertices.append(row)

    for i in range(segments):
        for j in range(sides):
            face = bm.faces.new((
                vertices[i][j],
                vertices[(i + 1) % segments][j],
                vertices[(i + 1) % segments][(j + 1) % sides],
                vertices[i][(j + 1) % sides]
            ))
            face.smooth = True

    return finish(name, bm, mat, position, rotation)


# ---------------------------------------------------------------------------
# Slatted cargo crate
# ---------------------------------------------------------------------------

crate_root = begin_prefab("Prop_CargoCrate", -3.35)
crate_root["half_height"] = 0.44
crate_root["floating_waterline"] = 0.0

box("Crate core", (0, 0, 0), (0.854, 0.754, 0.75),
    oak, bevel=0.018)

# Slats on front and rear faces.
for side in (-1, 1):
    for i in range(6):
        x = (i - 2.5) * 0.141
        box("Crate face slat", (x, side * 0.394, 0),
            (0.134, 0.051, 0.731),
            honey if i % 2 else pine, bevel=0.008)

# Slats on narrow sides.
for side in (-1, 1):
    for i in range(5):
        y = (i - 2) * 0.145
        box("Crate side slat", (side * 0.445, y, 0),
            (0.048, 0.137, 0.73),
            honey if i % 2 else pine, bevel=0.007)

# Lid and base boards.
for i in range(6):
    x = (i - 2.5) * 0.14
    box("Crate lid board", (x, 0, 0.391),
        (0.134, 0.774, 0.061), honey if i % 2 else pine, bevel=0.007)
    box("Crate bottom board", (x, 0, -0.392),
        (0.134, 0.774, 0.065), oak, bevel=0.007)

for z in (-0.372, 0.372):
    for y in (-0.414, 0.414):
        box("Crate horizontal rail", (0, y, z),
            (0.984, 0.085, 0.129), darkwood, bevel=0.014)

    for x in (-0.458, 0.458):
        box("Crate end rail", (x, 0, z),
            (0.086, 0.795, 0.129), darkwood, bevel=0.013)

for sx in (-1, 1):
    for sy in (-1, 1):
        box("Crate corner timber", (sx * 0.434, sy * 0.388, 0),
            (0.104, 0.103, 0.795), darkwood, bevel=0.012)

        for sz in (-1, 1):
            z = sz * 0.354

            box("Crate iron corner plate",
                (sx * 0.412, sy * 0.465, z),
                (0.158, 0.035, 0.161), iron, bevel=0.009)

            box("Crate brass corner return",
                (sx * 0.511, sy * 0.377, z),
                (0.032, 0.170, 0.158), brass, bevel=0.007)

            for offset in (-0.038, 0.038):
                cylinder("Crate rivet",
                         (sx * 0.415 + offset, sy * 0.487, z),
                         0.015, 0.025, brass, 8, (pi / 2, 0, 0))

# Diagonal braces.
for side in (-1, 1):
    block_beam("Crate diagonal brace",
               (-0.354, side * 0.438, -0.289),
               (0.354, side * 0.438, 0.289),
               0.077, 0.057, oak)

# Hanging rope handles on both ends.
for side in (-1, 1):
    points = []
    for i in range(13):
        t = i / 12
        points.append((
            side * (0.505 + 0.071 * sin(pi * t)),
            -0.205 + 0.410 * t,
            0.137 - 0.166 * sin(pi * t)
        ))

    for a, b in zip(points[:-1], points[1:]):
        beam("Crate rope handle", a, b, 0.023, rope, 8)

    for y in (-0.205, 0.205):
        cylinder("Rope ferrule", (side * 0.493, y, 0.137),
                 0.052, 0.067, brass, 12, (0, pi / 2, 0))

# Small glowing cargo seal.
cylinder("Seal mounting plate", (0, 0, 0.438), 0.187, 0.045, iron, 12)
cylinder("Seal brass bezel", (0, 0, 0.474), 0.150, 0.052, brass, 12)
cone("Amber seal base", (0, 0, 0.552), 0.113, 0.132, 0.115, amber, 8)
cone("Amber crystal crown", (0, 0, 0.661), 0.132, 0.015, 0.103, amber, 8)

for i in range(4):
    a = tau * i / 4 + pi / 4
    beam("Crystal mounting prong",
         (0.147 * cos(a), 0.147 * sin(a), 0.477),
         (0.123 * cos(a), 0.123 * sin(a), 0.587),
         0.014, brass, 6)


# ---------------------------------------------------------------------------
# Floating maritime bell buoy
# ---------------------------------------------------------------------------

buoy_root = begin_prefab("Prop_BellBuoy", 0.0)
buoy_root["waterline_z"] = 0.0
buoy_root["beacon_height"] = 2.51

cone("Buoy underwater hull", (0, 0, -0.211),
     0.46, 0.765, 0.418, iron, 28)
cone("Buoy lower red band", (0, 0, 0.040),
     0.765, 0.795, 0.105, red, 28)
cone("Buoy white stripe", (0, 0, 0.154),
     0.795, 0.764, 0.124, white, 28)
cone("Buoy upper red band", (0, 0, 0.277),
     0.764, 0.625, 0.123, red, 28)

torus("Buoy rubber fender", (0, 0, 0.013),
      0.775, 0.049, rubber, segments=36)
cylinder("Buoy crown deck", (0, 0, 0.358),
         0.645, 0.063, iron, 24)
cylinder("Buoy deck paint", (0, 0, 0.401),
         0.60, 0.033, red, 24)

for i in range(16):
    a = tau * i / 16
    cylinder("Buoy deck fastener", (0.538 * cos(a), 0.538 * sin(a), 0.43),
             0.022, 0.027, brass, 8)

# Four tapered posts, with crossed lower lattice and upper framing.
corners = [(-1, -1), (1, -1), (1, 1), (-1, 1)]


def tower_corner(signs, t):
    sx, sy = signs
    half = 0.375 * (1 - t) + 0.190 * t
    return Vector((sx * half, sy * half, 0.418 + 1.745 * t))


for signs in corners:
    beam("Buoy tower post", tower_corner(signs, 0),
         tower_corner(signs, 1), 0.037, red, 8)
    beam("Buoy white upper post", tower_corner(signs, 0.72),
         tower_corner(signs, 0.95), 0.040, white, 8)

for i in range(4):
    a, b = corners[i], corners[(i + 1) % 4]

    beam("Lattice diagonal A", tower_corner(a, 0.035),
         tower_corner(b, 0.345), 0.022, iron)
    beam("Lattice diagonal B", tower_corner(b, 0.035),
         tower_corner(a, 0.345), 0.022, iron)

    for t in (0.35, 0.92, 1.0):
        beam("Buoy horizontal frame", tower_corner(a, t),
             tower_corner(b, t), 0.029, white if t == 0.92 else red)

cylinder("Buoy upper platform", (0, 0, 2.181), 0.307, 0.071, iron, 16)
cylinder("Buoy platform rim", (0, 0, 2.226), 0.318, 0.030, brass, 16)

# Suspended bell and clapper.
beam("Bell hanging rod", (0, 0, 2.155), (0, 0, 1.792), 0.024, brass)
torus("Bell hanger ring", (0, 0, 1.806),
      0.072, 0.017, brass, (pi / 2, 0, 0), 20, 6)

bell_profile = [
    (0.305, 1.183),
    (0.273, 1.245),
    (0.220, 1.315),
    (0.190, 1.461),
    (0.169, 1.595),
    (0.122, 1.694),
    (0.054, 1.732),
]

for i in range(len(bell_profile) - 1):
    r0, z0 = bell_profile[i]
    r1, z1 = bell_profile[i + 1]
    cone("Bell cast brass", (0, 0, (z0 + z1) / 2),
         r0, r1, z1 - z0, brass, 24, smooth=True)

torus("Bell lip", (0, 0, 1.188), 0.295, 0.022, brass)
beam("Bell clapper stem", (0, 0, 1.275), (0, 0, 1.101), 0.018, iron)
ellipsoid("Bell clapper", (0, 0, 1.095), (0.055, 0.055, 0.067), brass)

# Beacon lantern.
cylinder("Buoy beacon pedestal", (0, 0, 2.300),
         0.161, 0.115, red, 16)
cylinder("Buoy beacon glass", (0, 0, 2.478),
         0.124, 0.251, beacon, 16)
cone("Buoy lantern cap", (0, 0, 2.651),
     0.175, 0.072, 0.106, iron, 16)
ellipsoid("Buoy cap finial", (0, 0, 2.725),
          (0.044, 0.044, 0.062), brass)

for i in range(4):
    a = tau * i / 4 + pi / 4
    cylinder("Buoy beacon guard", (0.136 * cos(a), 0.136 * sin(a), 2.483),
             0.012, 0.265, brass, 6)


# ---------------------------------------------------------------------------
# Jagged reef hazard
# ---------------------------------------------------------------------------

reef_root = begin_prefab("Prop_ReefHazard", 4.15)
reef_root["waterline_z"] = 0.0
reef_root["hazard_radius"] = 2.17

reef_materials = [wetstone, basalt, basalt2, basalt3]


def sea_stack(index, x, y, radius, height, lean_x, lean_y):
    bm = bmesh.new()
    count = 7 + index % 3
    angles = [tau * i / count + rng.uniform(-0.085, 0.085)
              for i in range(count)]
    factors = [rng.uniform(0.82, 1.16) for _ in range(count)]

    profile = [
        (-0.39, 1.04, 0.0),
        (0.045, 1.00, 0.04),
        (height * 0.41, 0.84, 0.34),
        (height * 0.77, 0.65, 0.74),
        (height, 0.34, 1.0),
    ]

    rings = []
    for k, (z, scale, lean) in enumerate(profile):
        row = []
        for i, a in enumerate(angles):
            radial = radius * factors[i] * scale
            zz = z

            if k == len(profile) - 1:
                zz += height * rng.uniform(-0.17, 0.10)
            elif k in (2, 3):
                zz += height * rng.uniform(-0.035, 0.035)

            row.append(bm.verts.new((
                x + radial * cos(a) + lean_x * lean,
                y + radial * sin(a) + lean_y * lean,
                zz
            )))
        rings.append(row)

    for k in range(len(rings) - 1):
        for i in range(count):
            j = (i + 1) % count
            face = bm.faces.new((
                rings[k][i], rings[k][j],
                rings[k + 1][j], rings[k + 1][i]
            ))
            face.material_index = 0 if k == 0 else rng.choice((1, 1, 2, 2, 3))

    top = bm.faces.new(rings[-1])
    top.material_index = 3
    bm.faces.new(list(reversed(rings[0]))).material_index = 0

    bmesh.ops.triangulate(bm, faces=[top])

    # Place barnacles directly on the lower exposed faces.
    shell_points = []

    for k in range(8):
        i = rng.randrange(count)
        j = (i + 1) % count

        t = rng.uniform(0.13, 0.87)
        u = rng.uniform(0.08, 0.38)

        lower = rings[1][i].co.lerp(rings[1][j].co, t)
        upper = rings[2][i].co.lerp(rings[2][j].co, t)
        point = lower.lerp(upper, u)

        normal = Vector((point.x - x, point.y - y, 0.15)).normalized()
        shell_points.append((point.copy(), normal))

    finish("Reef stack %02d" % index, bm, reef_materials)

    for point, normal in shell_points:
        size = rng.uniform(0.027, 0.060)
        cone("Barnacle", point + normal * 0.010,
             size, size * 0.63, size * 0.76, shell, 7,
             normal.to_track_quat('Z', 'Y').to_euler())


sea_stack(1, -0.28, 0.07, 0.79, 2.43, -0.25, 0.13)
sea_stack(2, 0.50, 0.31, 0.61, 1.62, 0.24, 0.12)
sea_stack(3, -0.76, -0.51, 0.48, 1.06, -0.11, -0.17)
sea_stack(4, 0.62, -0.54, 0.53, 1.17, 0.13, -0.10)
sea_stack(5, -0.75, 0.68, 0.42, 0.93, -0.17, 0.11)
sea_stack(6, 1.07, 0.04, 0.33, 0.67, 0.09, 0.03)

# Curved warning foam arcs, with varying widths and tapered ends.
def warning_arc(name, a0, span, radius, width, mat, phase):
    bm = bmesh.new()
    rows = []
    count = 42

    for i in range(count + 1):
        t = i / count
        a = a0 + span * t

        r = (
            radius
            + 0.070 * sin(4 * a + phase)
            + 0.037 * sin(9 * a + phase)
            + 0.135 * (t - 0.5)
        )

        half_width = width * (0.12 + 0.88 * sin(pi * t))
        z = 0.032 + 0.008 * sin(6 * a + phase)

        rows.append((
            bm.verts.new(((r - half_width) * cos(a),
                          (r - half_width) * sin(a), z)),
            bm.verts.new(((r + half_width) * cos(a),
                          (r + half_width) * sin(a), z))
        ))

    for i in range(count):
        bm.faces.new((
            rows[i][0], rows[i][1],
            rows[i + 1][1], rows[i + 1][0]
        ))

    finish(name, bm, mat)


for i in range(3):
    a = tau * i / 3
    warning_arc("Reef whitewater", a, 1.93, 1.63, 0.100, foam, i * 0.7)
    warning_arc("Reef wake", a + 0.22, 1.60, 1.97, 0.045, foam_blue, i)

# Small detached foam flecks.
for i in range(20):
    a = rng.uniform(0, tau)
    r = rng.uniform(1.68, 2.08)
    ellipsoid("Foam fleck", (r * cos(a), r * sin(a), 0.035),
              (rng.uniform(0.045, 0.13), 0.051, 0.015), foam, 1)


# ---------------------------------------------------------------------------
# Inspector layout and individual centered exports
# ---------------------------------------------------------------------------

bpy.context.view_layer.update()


def select_prefab(collection, root):
    for ob in bpy.context.view_layer.objects:
        ob.select_set(False)

    objects = list(collection.objects)

    for ob in objects:
        ob.select_set(True)

    bpy.context.view_layer.objects.active = root
    bpy.context.view_layer.update()

    selected = set(bpy.context.selected_objects)
    expected = set(objects)

    if selected != expected:
        raise RuntimeError(
            f"Selection mismatch for {collection.name}: "
            f"expected {len(expected)}, got {len(selected)}"
        )


def export_glb(path, use_sel=False):
    if use_sel and not bpy.context.selected_objects:
        raise RuntimeError("Selection export attempted with empty selection")

    result = bpy.ops.export_scene.gltf(
        filepath=str(path),
        export_format='GLB',
        export_apply=True,
        export_yup=True,
        export_materials='EXPORT',
        use_selection=use_sel,
        export_extras=True,
        export_animations=False
    )

    if 'FINISHED' not in result or not path.is_file():
        raise RuntimeError(f"Failed to export {path}")

    print(f"Exported {path}")


blend_path = BLEND / "harbor_props.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))

exports = {
    "Prop_CargoCrate": "prop_crate.glb",
    "Prop_BellBuoy": "prop_buoy.glb",
    "Prop_ReefHazard": "prop_reef.glb",
}

removed = []

try:
    # Preserve full procedural materials in the saved .blend.
    # Export using compatible constant PBR base-color fallbacks.
    for tree, source, destination in procedural_links:
        for link in list(destination.links):
            tree.links.remove(link)
        removed.append((tree, source, destination))

    bpy.context.view_layer.update()

    export_glb(EXPORT / "harbor_props.glb", use_sel=False)

    for prefab_name, filename in exports.items():
        collection, root = prefabs[prefab_name]
        original_location = root.location.copy()

        try:
            root.location = (0, 0, 0)
            bpy.context.view_layer.update()
            select_prefab(collection, root)

            if root.matrix_world.translation.length > 0.00001:
                raise RuntimeError(f"{prefab_name} was not centered at origin")

            export_glb(EXPORT / filename, use_sel=True)

        finally:
            root.location = original_location
            bpy.context.view_layer.update()

finally:
    for tree, source, destination in removed:
        tree.links.new(source, destination)

    for ob in bpy.context.view_layer.objects:
        ob.select_set(False)

    bpy.context.view_layer.objects.active = None
    bpy.context.view_layer.update()

print(f"Harbor prop library saved: {blend_path}")
print("All centered prefab exports completed.")
```
=== END FILE ===

=== FILE: blender/scripts/render_hero_scene.py ===
```python
"""Assemble and render Astra Harbor's golden-hour hero scene.

Run after the three asset builders:

    blender -b --python blender/scripts/render_hero_scene.py -- --mode stills
    blender -b --python blender/scripts/render_hero_scene.py -- --mode turntable
    blender -b --python blender/scripts/render_hero_scene.py -- --mode all
"""

from pathlib import Path
from math import sin, cos, pi, tau, radians, atan2
import argparse
import sys

import bpy
import bmesh
from mathutils import Vector


ROOT = Path(__file__).resolve().parents[2]
BLEND = ROOT / "blend"
RENDERS = ROOT / "renders"
TURNTABLE = RENDERS / "turntable"

for directory in (BLEND, RENDERS, TURNTABLE):
    directory.mkdir(parents=True, exist_ok=True)


def parse_args():
    parser = argparse.ArgumentParser(description="Render Astra Harbor")
    parser.add_argument(
        "--mode",
        choices=("all", "stills", "turntable"),
        default="all"
    )

    arguments = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    return parser.parse_args(arguments)


args = parse_args()

island_path = BLEND / "island_harbor.blend"
boat_path = BLEND / "courier_boat.blend"
props_path = BLEND / "harbor_props.blend"

for source in (island_path, boat_path, props_path):
    if not source.is_file():
        raise FileNotFoundError(
            f"Missing source asset: {source}. Run the asset builders first."
        )

bpy.ops.wm.read_factory_settings(use_empty=True)

scene = bpy.context.scene or bpy.data.scenes.new("Astra Harbor Hero")
if bpy.context.window:
    bpy.context.window.scene = scene

scene.name = "Astra Harbor - Golden Hour"
scene.world = scene.world or bpy.data.worlds.new("Twilight World")
scene.unit_settings.system = 'METRIC'
scene.unit_settings.scale_length = 1.0
scene.render.fps = 24
scene.frame_start = 1
scene.frame_end = 121

scene.render.engine = 'CYCLES'


# ---------------------------------------------------------------------------
# Cycles configuration
# ---------------------------------------------------------------------------

def enable_cycles_gpu():
    scene.cycles.device = 'CPU'

    try:
        preferences = bpy.context.preferences.addons["cycles"].preferences
    except (KeyError, AttributeError, RuntimeError) as exc:
        print(f"Cycles preferences unavailable; using CPU: {exc}")
        return "CPU"

    for backend in ("OPTIX", "CUDA", "HIP", "ONEAPI"):
        try:
            preferences.compute_device_type = backend

            if hasattr(preferences, "refresh_devices"):
                preferences.refresh_devices()
            else:
                preferences.get_devices()

            devices = list(preferences.devices)
            usable = [d for d in devices if d.type == backend]

            if not usable:
                continue

            for device in devices:
                device.use = device.type == backend

            scene.cycles.device = 'GPU'

            print(f"Cycles backend: {backend}")
            for device in usable:
                print(f"  GPU: {device.name}")

            return backend

        except Exception as exc:
            print(f"Skipping Cycles backend {backend}: {exc}")

    print("No supported GPU detected. Using Cycles CPU.")
    scene.cycles.device = 'CPU'
    return "CPU"


gpu_backend = enable_cycles_gpu()

scene.cycles.samples = 64
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.025
scene.cycles.use_denoising = True
scene.cycles.max_bounces = 7
scene.cycles.diffuse_bounces = 3
scene.cycles.glossy_bounces = 4
scene.cycles.transparent_max_bounces = 10
scene.cycles.sample_clamp_indirect = 5.0

try:
    scene.cycles.denoiser = 'OPENIMAGEDENOISE'
except (TypeError, ValueError, AttributeError):
    print("Using the installed Cycles denoiser default.")

scene.render.resolution_percentage = 100
scene.render.resolution_x = 1600
scene.render.resolution_y = 900
scene.render.image_settings.file_format = 'PNG'
scene.render.image_settings.color_mode = 'RGB'
scene.render.image_settings.color_depth = '8'
scene.render.image_settings.compression = 15
scene.render.film_transparent = False
scene.render.use_file_extension = True

if hasattr(scene.render, "use_persistent_data"):
    scene.render.use_persistent_data = True

try:
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
except (TypeError, ValueError):
    pass

scene.view_settings.exposure = 0.25
scene.view_settings.gamma = 1.0


# ---------------------------------------------------------------------------
# Collection loading
# ---------------------------------------------------------------------------

def append_collections(path, names, link_to_scene=True):
    with bpy.data.libraries.load(str(path), link=False) as (source, target):
        missing = [name for name in names if name not in source.collections]

        if missing:
            raise RuntimeError(
                f"{path.name} is missing collections: {', '.join(missing)}"
            )

        target.collections = list(names)

    result = {}

    for name, collection in zip(names, target.collections):
        if collection is None:
            raise RuntimeError(f"Could not append {name} from {path}")

        if link_to_scene:
            scene.collection.children.link(collection)

        result[name] = collection

    bpy.context.view_layer.update()
    return result


island = append_collections(
    island_path,
    ["Terrain", "Lighthouse", "Pier", "Cottages",
     "Foliage", "Ocean", "Markers"]
)

boat_collection = append_collections(
    boat_path, ["CourierBoat"]
)["CourierBoat"]

# Prefab sources remain outside the visible scene hierarchy.
# Their instances share the original meshes and materials.
prefab_sources = append_collections(
    props_path,
    ["Prop_CargoCrate", "Prop_BellBuoy", "Prop_ReefHazard"],
    link_to_scene=False
)


def new_collection(name):
    collection = bpy.data.collections.new(name)
    scene.collection.children.link(collection)
    return collection


instances = new_collection("Gameplay Props")
lighting = new_collection("Golden Hour Lighting")
cameras = new_collection("Hero Cameras")
atmosphere = new_collection("Atmosphere")

scene.frame_set(1)
bpy.context.view_layer.update()


def require_object(collection, name):
    ob = collection.objects.get(name)
    if ob is None:
        raise RuntimeError(f"Missing object {name} in {collection.name}")
    return ob


def marker_position(name):
    marker = require_object(island["Markers"], name)
    return marker.matrix_world.translation.copy()


# Reset each prefab's inspection offset.
for name, collection in prefab_sources.items():
    root = require_object(collection, name)
    root.location = (0, 0, 0)
    collection.instance_offset = (0, 0, 0)

bpy.context.view_layer.update()


def instance_prefab(name, instance_name, position, yaw=0.0, scale=1.0):
    ob = bpy.data.objects.new(instance_name, None)
    instances.objects.link(ob)
    ob.instance_type = 'COLLECTION'
    ob.instance_collection = prefab_sources[name]
    ob.location = position
    ob.rotation_euler.z = yaw
    ob.scale = (scale, scale, scale)
    ob.empty_display_type = 'PLAIN_AXES'
    ob.empty_display_size = 0.25
    return ob


# ---------------------------------------------------------------------------
# Gameplay asset placement
# ---------------------------------------------------------------------------

boat = require_object(boat_collection, "CourierBoat")
spawn = marker_position("SPAWN_BOAT")
boat.location = spawn

# The source .blend boat faces -Y.
harbor_target = Vector((3.0, -13.0, 0.0))
toward_harbor = harbor_target - spawn
boat.rotation_euler.z = atan2(toward_harbor.x, -toward_harbor.y)

boat_spawn_location = boat.location.copy()
boat_spawn_rotation = boat.rotation_euler.copy()

for i in range(1, 5):
    position = marker_position(f"BUOY_SPOT_{i}")
    instance_prefab(
        "Prop_BellBuoy",
        f"Bell Buoy {i:02d}",
        position,
        yaw=0.39 * i
    )

for i in range(1, 4):
    position = marker_position(f"REEF_HAZARD_{i}")
    instance_prefab(
        "Prop_ReefHazard",
        f"Basalt Reef {i:02d}",
        position,
        yaw=0.84 * i
    )

for i in range(1, 4):
    position = marker_position(f"CRATE_SPAWN_{i}")
    instance_prefab(
        "Prop_CargoCrate",
        f"Floating Cargo {i:02d}",
        position,
        yaw=-0.32 + i * 0.48
    )

# The crate base is 0.44 m below its prefab origin.
dock_crate = instance_prefab(
    "Prop_CargoCrate",
    "Dock Delivery Cargo",
    (3.36, -21.76, 1.46),
    yaw=0.085
)

bpy.context.view_layer.update()


# ---------------------------------------------------------------------------
# World: deterministic procedural sunset gradient
# ---------------------------------------------------------------------------

world = scene.world
world.name = "Astra Harbor - Twilight Sky"
world.use_nodes = True

tree = world.node_tree
nodes = tree.nodes
links = tree.links
nodes.clear()

coord = nodes.new("ShaderNodeTexCoord")
coord.location = (-780, 40)

separate = nodes.new("ShaderNodeSeparateXYZ")
separate.location = (-580, 40)

height = nodes.new("ShaderNodeMath")
height.operation = 'MULTIPLY'
height.inputs[1].default_value = 3.3
height.location = (-400, 40)

ramp = nodes.new("ShaderNodeValToRGB")
ramp.location = (-200, 25)
ramp.color_ramp.interpolation = 'EASE'

colors = ramp.color_ramp
colors.elements[0].position = 0.0
colors.elements[0].color = (1.00, 0.45, 0.205, 1.0)
colors.elements[1].position = 1.0
colors.elements[1].color = (0.024, 0.066, 0.190, 1.0)

for position, color in (
    (0.12, (0.84, 0.35, 0.205, 1.0)),
    (0.36, (0.385, 0.185, 0.254, 1.0)),
    (0.68, (0.100, 0.120, 0.278, 1.0))
):
    element = colors.elements.new(position)
    element.color = color

background = nodes.new("ShaderNodeBackground")
background.location = (70, 35)
background.inputs["Strength"].default_value = 0.49

world_output = nodes.new("ShaderNodeOutputWorld")
world_output.location = (300, 35)

links.new(coord.outputs["Generated"], separate.inputs["Vector"])
links.new(separate.outputs["Z"], height.inputs[0])
links.new(height.outputs[0], ramp.inputs["Fac"])
links.new(ramp.outputs["Color"], background.inputs["Color"])
links.new(background.outputs["Background"], world_output.inputs["Surface"])


# ---------------------------------------------------------------------------
# Ocean horizon extension
# ---------------------------------------------------------------------------

# The game asset remains 120 m square. Only the render scene gets this low,
# distant continuation so low-angle cameras cannot see the water's outer edge.
ocean_object = require_object(island["Ocean"], "Ocean_Surface")
ocean_material = ocean_object.data.materials[0]

bm = bmesh.new()
bmesh.ops.create_grid(bm, x_segments=2, y_segments=2, size=950.0)

horizon_mesh = bpy.data.meshes.new("Distant Ocean Mesh")
bm.to_mesh(horizon_mesh)
bm.free()
horizon_mesh.update()
horizon_mesh.materials.append(ocean_material)

horizon = bpy.data.objects.new("Distant Ocean Horizon", horizon_mesh)
atmosphere.objects.link(horizon)
horizon.location.z = -0.095


# ---------------------------------------------------------------------------
# Lighting
# ---------------------------------------------------------------------------

def aim(ob, target):
    direction = Vector(target) - ob.location

    if direction.length < 0.0001:
        raise ValueError(f"Invalid aiming direction for {ob.name}")

    ob.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()


def make_light(name, light_type, location, color, energy,
               size=0.25, target=None, parent=None):
    data = bpy.data.lights.new(name, type=light_type)
    data.color = color
    data.energy = energy

    if light_type == 'SUN':
        data.angle = size
    elif light_type == 'AREA':
        data.shape = 'DISK'
        data.size = size
    else:
        data.shadow_soft_size = size

    ob = bpy.data.objects.new(name, data)
    lighting.objects.link(ob)
    ob.parent = parent
    ob.location = location

    if target is not None:
        aim(ob, target)

    return ob


sun = make_light(
    "Sun - late amber",
    'SUN',
    (-35, -27, 24),
    (1.0, 0.625, 0.345),
    2.35,
    size=radians(6.0),
    target=(0, 0, 2)
)

make_light(
    "Maritime sky fill",
    'AREA',
    (13, -12, 25),
    (0.39, 0.65, 1.0),
    5200,
    size=22,
    target=(0, -3, 2)
)

make_light(
    "Harbor warm bounce",
    'AREA',
    (-10, -26, 12),
    (1.0, 0.55, 0.32),
    1550,
    size=13,
    target=(0, -8, 3)
)

make_light(
    "Island cool rim",
    'AREA',
    (8, 17, 20),
    (0.36, 0.57, 1.0),
    3800,
    size=18,
    target=(0, 3, 6)
)

beacon_center = marker_position("BEACON_LIGHT")

for i, offset in enumerate((
    (-0.72, -0.67, 0.05),
    (0.74, -0.62, 0.12)
)):
    make_light(
        f"Lantern room glow {i + 1}",
        'POINT',
        beacon_center + Vector(offset),
        (1.0, 0.57, 0.215),
        185,
        size=0.40
    )

# Point lights are placed just outside their glowing meshes, rather than
# inside opaque emissive geometry that would trap the light.
for ob in island["Cottages"].objects:
    if ob.name.startswith("Hearth_"):
        make_light(
            ob.name + " spill",
            'POINT',
            ob.matrix_world.translation.copy(),
            (1.0, 0.435, 0.155),
            44,
            size=0.55
        )

for ob in island["Pier"].objects:
    if ob.name.startswith("WharfGlow_"):
        make_light(
            ob.name + " spill",
            'POINT',
            ob.matrix_world.translation.copy(),
            (1.0, 0.49, 0.18),
            52,
            size=0.30
        )

bow_socket = require_object(boat_collection, "BowSocket")

make_light(
    "Courier bow lantern spill",
    'POINT',
    (0, 0, 0),
    (1.0, 0.55, 0.21),
    20,
    size=0.16,
    parent=bow_socket
)

make_light(
    "Dock cargo seal glow",
    'POINT',
    (3.36, -21.76, 2.31),
    (1.0, 0.40, 0.075),
    22,
    size=0.19
)

for i in range(1, 5):
    location = marker_position(f"BUOY_SPOT_{i}") + Vector((0, 0, 2.79))
    make_light(
        f"Buoy beacon spill {i}",
        'POINT',
        location,
        (1.0, 0.20, 0.085),
        13,
        size=0.22
    )


# ---------------------------------------------------------------------------
# Lighthouse spotlight and luminous shaft
# ---------------------------------------------------------------------------

beam_target = Vector((14.5, -26.0, 6.70))
beam_direction = (beam_target - beacon_center).normalized()
beam_origin = beacon_center + beam_direction * 1.48
beam_length = (beam_target - beam_origin).length

spot = make_light(
    "Lighthouse searchlight",
    'SPOT',
    beam_origin,
    (1.0, 0.70, 0.34),
    21500,
    size=0.19,
    target=beam_target
)

spot.data.spot_size = radians(12.0)
spot.data.spot_blend = 0.68


def make_beam_material():
    mat = bpy.data.materials.new("Beacon - atmospheric light shaft")
    mat.use_nodes = True

    tree = mat.node_tree
    nodes = tree.nodes
    links = tree.links
    nodes.clear()

    coord = nodes.new("ShaderNodeTexCoord")
    coord.location = (-780, 100)

    separate = nodes.new("ShaderNodeSeparateXYZ")
    separate.location = (-590, 100)

    fade = nodes.new("ShaderNodeValToRGB")
    fade.location = (-380, 110)
    fade.color_ramp.interpolation = 'EASE'
    fade.color_ramp.elements[0].position = 0.0
    fade.color_ramp.elements[0].color = (0.145, 0.145, 0.145, 1.0)
    fade.color_ramp.elements[1].position = 1.0
    fade.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)

    middle = fade.color_ramp.elements.new(0.53)
    middle.color = (0.046, 0.046, 0.046, 1.0)

    emission = nodes.new("ShaderNodeEmission")
    emission.location = (-100, 110)
    emission.inputs["Color"].default_value = (1.0, 0.58, 0.22, 1.0)

    transparent = nodes.new("ShaderNodeBsdfTransparent")
    transparent.location = (-100, -90)

    add = nodes.new("ShaderNodeAddShader")
    add.location = (130, 35)

    output = nodes.new("ShaderNodeOutputMaterial")
    output.location = (355, 35)

    links.new(coord.outputs["Generated"], separate.inputs["Vector"])
    links.new(separate.outputs["Z"], fade.inputs["Fac"])
    links.new(fade.outputs["Color"], emission.inputs["Strength"])
    links.new(transparent.outputs[0], add.inputs[0])
    links.new(emission.outputs[0], add.inputs[1])
    links.new(add.outputs[0], output.inputs["Surface"])

    return mat


def create_light_shaft():
    bm = bmesh.new()
    segments = 48
    near_ring = []
    far_ring = []

    for i in range(segments):
        a = tau * i / segments

        near_ring.append(
            bm.verts.new((0.235 * cos(a), 0.235 * sin(a), 0.0))
        )

        end_radius = beam_length * 0.085

        far_ring.append(
            bm.verts.new((
                end_radius * cos(a),
                end_radius * sin(a),
                beam_length
            ))
        )

    for i in range(segments):
        j = (i + 1) % segments
        face = bm.faces.new((
            near_ring[i], near_ring[j], far_ring[j], far_ring[i]
        ))
        face.smooth = True

    mesh = bpy.data.meshes.new("Light Shaft Mesh")
    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    mesh.materials.append(make_beam_material())

    ob = bpy.data.objects.new("Lighthouse - visible atmospheric beam", mesh)
    atmosphere.objects.link(ob)
    ob.location = beam_origin
    ob.rotation_euler = beam_direction.to_track_quat('Z', 'Y').to_euler()

    if hasattr(ob, "visible_shadow"):
        ob.visible_shadow = False
    if hasattr(ob, "visible_diffuse"):
        ob.visible_diffuse = False

    return ob


create_light_shaft()


# ---------------------------------------------------------------------------
# Cameras
# ---------------------------------------------------------------------------

def camera(name, location, target, lens=35.0, ortho_scale=None):
    data = bpy.data.cameras.new(name)
    data.sensor_fit = 'HORIZONTAL'
    data.sensor_width = 36.0
    data.lens = lens
    data.clip_start = 0.045
    data.clip_end = 2200.0

    if ortho_scale is not None:
        data.type = 'ORTHO'
        data.ortho_scale = ortho_scale

    ob = bpy.data.objects.new(name, data)
    cameras.objects.link(ob)
    ob.location = location
    aim(ob, target)

    ob["target_x"] = target[0]
    ob["target_y"] = target[1]
    ob["target_z"] = target[2]

    return ob


# Elevated southwest establishing view. This includes the complete spire
# and the spawned boat without putting the camera behind the high cliff.
hero_camera = camera(
    "CAM_Hero_Harbor",
    (-24.0, -54.0, 15.5),
    (0.0, -3.0, 6.10),
    lens=35.0
)

# Near-waterline camera. The boat uses a temporary moored pose for this shot.
close_camera = camera(
    "CAM_Boat_Closeup",
    (3.55, -27.88, 0.73),
    (1.80, -24.0, 1.40),
    lens=22.6
)

# Broad orthographic tactical view, with sufficient vertical space for
# the northern reef and southern spawn.
overview_camera = camera(
    "CAM_Harbor_Overview",
    (21.0, -49.0, 94.0),
    (0.0, -2.0, 0.0),
    lens=45.0,
    ortho_scale=88.0
)

orbit_camera = camera(
    "CAM_Turntable",
    (0.0, -60.0, 16.5),
    (0.0, 0.0, 5.4),
    lens=34.0
)

scene.camera = hero_camera
scene.frame_set(1)
bpy.context.view_layer.update()


# ---------------------------------------------------------------------------
# Scene validation
# ---------------------------------------------------------------------------

required_markers = [
    "SPAWN_BOAT", "DOCK_DELIVERY", "BEACON_LIGHT",
    "BUOY_SPOT_1", "BUOY_SPOT_2", "BUOY_SPOT_3", "BUOY_SPOT_4",
    "REEF_HAZARD_1", "REEF_HAZARD_2", "REEF_HAZARD_3",
    "CRATE_SPAWN_1", "CRATE_SPAWN_2", "CRATE_SPAWN_3"
]

for name in required_markers:
    p = marker_position(name)
    if name != "BEACON_LIGHT" and abs(p.z) > 0.0001:
        raise RuntimeError(f"Water marker {name} is not at Z=0: {p}")

if abs(boat.location.z) > 0.0001:
    raise RuntimeError("Boat root is not on the waterline")

for cam in (hero_camera, close_camera, overview_camera, orbit_camera):
    if cam.location.z <= 0.1:
        raise RuntimeError(f"Camera is below the waterline: {cam.name}")


# ---------------------------------------------------------------------------
# Save assembled scene
# ---------------------------------------------------------------------------

scene.render.filepath = str(RENDERS / "hero_harbor.png")
scene["astra_mode"] = args.mode
scene["astra_gpu_backend"] = gpu_backend
scene["astra_waterline"] = 0.0

hero_blend = BLEND / "hero_scene.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(hero_blend))
print(f"Saved assembled hero scene: {hero_blend}")


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def render_image(camera_ob, path, width, height, samples):
    scene.camera = camera_ob
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.cycles.samples = samples

    scene.cycles.adaptive_threshold = 0.025 if samples >= 64 else 0.042
    scene.render.filepath = str(path)

    bpy.context.view_layer.update()

    print(
        f"Rendering {path.name}: {width}x{height}, "
        f"{samples} samples, device={scene.cycles.device}"
    )

    try:
        result = bpy.ops.render.render(write_still=True)

    except RuntimeError as exc:
        # Driver initialization can fail even after a successful device scan.
        if scene.cycles.device != 'GPU':
            raise

        print(f"GPU render failed, retrying on CPU: {exc}")
        scene.cycles.device = 'CPU'
        result = bpy.ops.render.render(write_still=True)

    if 'FINISHED' not in result or not path.is_file():
        raise RuntimeError(f"Render failed: {path}")

    print(f"Completed {path}")


def restore_boat():
    boat.location = boat_spawn_location
    boat.rotation_euler = boat_spawn_rotation
    bpy.context.view_layer.update()


if args.mode in ("all", "stills"):
    scene.frame_set(1)
    restore_boat()

    render_image(
        hero_camera,
        RENDERS / "hero_harbor.png",
        1600, 900, 64
    )

    # A crosswise mooring pose presents the detailed starboard side.
    # The nearest hull edge remains clear of the pier head at Y=-22.4.
    try:
        boat.location = (1.35, -23.88, 0.0)
        boat.rotation_euler = (0.0, 0.0, pi / 2)
        bpy.context.view_layer.update()

        render_image(
            close_camera,
            RENDERS / "boat_closeup.png",
            1600, 900, 64
        )
    finally:
        restore_boat()

    render_image(
        overview_camera,
        RENDERS / "harbor_overview.png",
        1600, 900, 64
    )


if args.mode in ("all", "turntable"):
    restore_boat()

    orbit_radius = 60.0
    orbit_height = 16.5
    orbit_target = Vector((0.0, 0.0, 5.4))

    # Uniform angular steps; frame 24 does not duplicate frame 1.
    # Hold animation at frame 1 to preserve a consistent lighting rig.
    scene.frame_set(1)

    for i in range(24):
        angle = -pi / 2 - 0.42 + tau * i / 24

        orbit_camera.location = (
            orbit_radius * cos(angle),
            orbit_radius * sin(angle),
            orbit_height
        )

        aim(orbit_camera, orbit_target)

        render_image(
            orbit_camera,
            TURNTABLE / f"frame_{i + 1:04d}.png",
            960, 540, 32
        )


# Leave the in-memory scene in its default establishing-shot state.
restore_boat()
scene.frame_set(1)
scene.camera = hero_camera
scene.render.resolution_x = 1600
scene.render.resolution_y = 900
scene.cycles.samples = 64
scene.render.filepath = str(RENDERS / "hero_harbor.png")

print("Astra Harbor render job complete.")
print(f"Mode: {args.mode}")
print(f"Output directory: {RENDERS}")
```
=== END FILE ===