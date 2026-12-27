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
