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
