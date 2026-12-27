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
