"""Build original First Frame UI assets and render wheel, shutter, icon, and tour."""

from __future__ import annotations

import math
import os
import sys

import bmesh
import bpy
from mathutils import Vector

OUT_DIR = os.path.dirname(os.path.abspath(__file__))
BLEND_PATH = os.path.join(OUT_DIR, "first_frame_ui.blend")

# Cycles treats 1 Blender unit as 1 meter. The spec models in millimeters with
# unit scale 0.001, so inverse-square falloff needs a 1e6 power conversion for
# the specified 40 W / 15 W lights to light millimeter-sized subjects.
# 1e6 restores inverse-square falloff for millimeter units. A slightly lower
# multiplier keeps the specified #111111 / #1A1A1A surfaces reading as black.
LIGHT_POWER_SCALE = 220_000.0

PREVIEW = os.environ.get("FF_PREVIEW", "") == "1"
SAMPLES = 32 if PREVIEW else 256


def srgb_hex(value: str):
    value = value.lstrip("#")
    rgb = [int(value[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]

    def to_linear(channel: float) -> float:
        if channel <= 0.04045:
            return channel / 12.92
        return ((channel + 0.055) / 1.055) ** 2.4

    return tuple(to_linear(c) for c in rgb) + (1.0,)


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 0.001
    scene.unit_settings.length_unit = "MILLIMETERS"
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = SAMPLES
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.01
    scene.cycles.max_bounces = 12
    scene.cycles.transmission_bounces = 8
    scene.cycles.transparent_max_bounces = 8
    scene.view_settings.view_transform = "Filmic"
    scene.view_settings.look = "Medium High Contrast"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0
    scene.display_settings.display_device = "sRGB"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_depth = "8"
    scene.render.film_transparent = False
    scene.render.resolution_percentage = 100
    scene.render.threads_mode = "AUTO"
    world = bpy.data.worlds.new("World")
    scene.world = world
    return scene


def new_collection(name: str):
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    return col


def link(obj, col):
    col.objects.link(obj)
    if obj.name in bpy.context.scene.collection.objects:
        bpy.context.scene.collection.objects.unlink(obj)
    return obj


def select_only(obj):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def apply_modifier(obj, name: str):
    select_only(obj)
    bpy.ops.object.modifier_apply(modifier=name)


def shade(obj, angle_deg=35.0):
    select_only(obj)
    bpy.ops.object.shade_smooth_by_angle(angle=math.radians(angle_deg))


def principled(name: str, color: str, metallic: float, roughness: float, transmission=0.0, ior=1.45):
    mat = bpy.data.materials.new(name)
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = srgb_hex(color)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Transmission Weight"].default_value = transmission
    bsdf.inputs["IOR"].default_value = ior
    return mat


def body_black():
    mat = principled("BODY_BLACK", "#111111", 0.0, 0.55)
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 800.0
    noise.inputs["Detail"].default_value = 8.0
    noise.inputs["Roughness"].default_value = 0.55
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.05
    bump.inputs["Distance"].default_value = 0.08
    nt.links.new(noise.outputs["Factor"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    noise.location = (-400, -200)
    bump.location = (-180, -200)
    return mat


def assign(obj, mat):
    obj.data.materials.clear()
    obj.data.materials.append(mat)


def make_knurled_wheel_mesh():
    grooves = 96
    radius = 20.0
    height = 6.0
    groove_w = 0.5
    groove_d = 0.3
    half_ang = (groove_w * 0.5) / radius
    samples = []
    for i in range(grooves):
        a0 = (2.0 * math.pi * i) / grooves
        a1 = (2.0 * math.pi * (i + 1)) / grooves
        mid = 0.5 * (a0 + a1)
        g0 = mid - half_ang
        g1 = mid + half_ang
        samples.extend(
            [
                (a0, radius),
                (g0, radius),
                (g0, radius - groove_d),
                (mid, radius - groove_d),
                (g1, radius - groove_d),
                (g1, radius),
            ]
        )

    mesh = bpy.data.meshes.new("ControlWheelMesh")
    bm = bmesh.new()
    top = []
    bot = []
    z_top = height * 0.5
    z_bot = -height * 0.5
    for ang, rad in samples:
        x = math.cos(ang) * rad
        y = math.sin(ang) * rad
        top.append(bm.verts.new((x, y, z_top)))
        bot.append(bm.verts.new((x, y, z_bot)))
    bm.verts.ensure_lookup_table()
    n = len(samples)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((bot[i], bot[j], top[j], top[i]))
    bm.faces.new(tuple(reversed(top)))
    bm.faces.new(tuple(bot))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    return mesh


def add_cube(name, size, location, col):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    link(obj, col)
    return obj


def boolean_diff(target, cutter, solver="EXACT"):
    mod = target.modifiers.new("Bool", "BOOLEAN")
    mod.operation = "DIFFERENCE"
    mod.solver = solver
    mod.object = cutter
    apply_modifier(target, mod.name)


def boolean_union(target, other, solver="EXACT"):
    mod = target.modifiers.new("Union", "BOOLEAN")
    mod.operation = "UNION"
    mod.solver = solver
    mod.object = other
    apply_modifier(target, mod.name)


def build_wheel(col, mats):
    mesh = make_knurled_wheel_mesh()
    wheel = bpy.data.objects.new("ControlWheel", mesh)
    col.objects.link(wheel)

    # 24 engraved ticks on the top rim. 12 o'clock is +Y.
    tick_cutters = []
    tick_w = 0.6
    tick_len = 4.0
    tick_depth = 0.2
    outer = 20.0 - 1.5
    inner = outer - tick_len
    radial_center = 0.5 * (outer + inner)
    for i in range(24):
        ang = math.pi * 0.5 + (2.0 * math.pi * i) / 24.0
        cutter = add_cube(
            f"TickCut_{i:02d}",
            (tick_w, tick_len, tick_depth + 0.4),
            (
                math.cos(ang) * radial_center,
                math.sin(ang) * radial_center,
                3.0 - tick_depth * 0.5 + 0.2,
            ),
            col,
        )
        cutter.rotation_euler = (0.0, 0.0, ang - math.pi * 0.5)
        tick_cutters.append(cutter)

    select_only(tick_cutters[0])
    for cutter in tick_cutters:
        cutter.select_set(True)
    bpy.context.view_layer.objects.active = tick_cutters[0]
    bpy.ops.object.join()
    ticks = bpy.context.object
    ticks.name = "TickCutters"
    boolean_diff(wheel, ticks)
    bpy.data.objects.remove(ticks, do_unlink=True)

    bevel = wheel.modifiers.new("Bevel", "BEVEL")
    bevel.width = 0.4
    bevel.segments = 3
    bevel.limit_method = "ANGLE"
    bevel.angle_limit = math.radians(40.0)
    apply_modifier(wheel, bevel.name)
    tri = wheel.modifiers.new("Triangulate", "TRIANGULATE")
    apply_modifier(wheel, tri.name)
    assign(wheel, mats["METAL_BLACK"])
    shade(wheel, 18.0)

    # Orange inlay in the 12 o'clock tick.
    inlay = add_cube(
        "WheelTickOrange",
        (0.48, 3.8, 0.12),
        (0.0, radial_center, 3.0 - tick_depth + 0.06),
        col,
    )
    assign(inlay, mats["ACCENT_ORANGE"])
    return wheel, inlay


def build_shutter(col, mats):
    # Cylinder body, 12 mm diameter, 3 mm tall.
    bpy.ops.mesh.primitive_cylinder_add(vertices=96, radius=6.0, depth=3.0, location=(0.0, 0.0, 0.0))
    button = bpy.context.object
    button.name = "ShutterButton"
    link(button, col)
    bevel = button.modifiers.new("Bevel", "BEVEL")
    bevel.width = 0.3
    bevel.segments = 3
    bevel.limit_method = "ANGLE"
    bevel.angle_limit = math.radians(30.0)
    apply_modifier(button, bevel.name)
    assign(button, mats["METAL_BLACK"])
    shade(button, 40.0)

    # Domed top rising 0.8 mm at the center, roughness 0.3.
    mesh = bpy.data.meshes.new("ShutterDomeMesh")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=24, radius=1.0)
    cap_h = 0.8
    base_r = 5.7
    sphere_r = (base_r * base_r + cap_h * cap_h) / (2.0 * cap_h)
    z_base = 1.42
    z_center = z_base + cap_h - sphere_r
    for vert in bm.verts:
        vert.co.x *= sphere_r
        vert.co.y *= sphere_r
        vert.co.z = vert.co.z * sphere_r + z_center
    kill = [v for v in bm.verts if v.co.z < z_base - 0.001]
    bmesh.ops.delete(bm, geom=kill, context="VERTS")
    # Close the cap underside.
    boundary = [e for e in bm.edges if e.is_boundary]
    if boundary:
        bmesh.ops.holes_fill(bm, edges=boundary, sides=0)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    dome = bpy.data.objects.new("ShutterDome", mesh)
    col.objects.link(dome)
    assign(dome, mats["METAL_BLACK_DOME"])
    shade(dome, 50.0)

    # 0.8 mm orange band at the base, visible from above.
    ring_mesh = bpy.data.meshes.new("ShutterRingMesh")
    bm = bmesh.new()
    segs = 96
    outer_r, inner_r = 6.8, 6.0
    z0, z1 = -1.45, -1.05
    outer_b, outer_t, inner_b, inner_t = [], [], [], []
    for i in range(segs):
        ang = 2.0 * math.pi * i / segs
        c, s = math.cos(ang), math.sin(ang)
        outer_b.append(bm.verts.new((c * outer_r, s * outer_r, z0)))
        outer_t.append(bm.verts.new((c * outer_r, s * outer_r, z1)))
        inner_b.append(bm.verts.new((c * inner_r, s * inner_r, z0)))
        inner_t.append(bm.verts.new((c * inner_r, s * inner_r, z1)))
    for i in range(segs):
        j = (i + 1) % segs
        bm.faces.new((outer_b[i], outer_b[j], outer_t[j], outer_t[i]))
        bm.faces.new((inner_t[i], inner_t[j], inner_b[j], inner_b[i]))
        bm.faces.new((outer_t[i], outer_t[j], inner_t[j], inner_t[i]))
        bm.faces.new((inner_b[i], inner_b[j], outer_b[j], outer_b[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(ring_mesh)
    bm.free()
    ring = bpy.data.objects.new("ShutterRing", ring_mesh)
    col.objects.link(ring)
    assign(ring, mats["ACCENT_ORANGE"])
    shade(ring, 50.0)
    return button, dome, ring


def add_cylinder(name, radius, depth, location, col, vertices=64, rotation=(0.0, 0.0, 0.0)):
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=vertices,
        radius=radius,
        depth=depth,
        location=location,
        rotation=rotation,
    )
    obj = bpy.context.object
    obj.name = name
    link(obj, col)
    return obj


def build_camera_body(col, mats, wheel_src, inlay_src, shutter_src, dome_src, ring_src):
    # Body: 120 wide (X) x 40 deep (Y) x 67 tall (Z). Front faces -Y.
    body = add_cube("CameraBody", (120.0, 40.0, 67.0), (0.0, 0.0, 0.0), col)
    grip = add_cube("CameraGrip", (28.0, 18.0, 67.0), (46.0, -23.0, 0.0), col)
    grip_bevel = grip.modifiers.new("GripBevel", "BEVEL")
    grip_bevel.width = 8.0
    grip_bevel.segments = 6
    grip_bevel.limit_method = "NONE"
    apply_modifier(grip, grip_bevel.name)
    boolean_union(body, grip)
    bpy.data.objects.remove(grip, do_unlink=True)

    body_bevel = body.modifiers.new("BodyBevel", "BEVEL")
    body_bevel.width = 3.0
    body_bevel.segments = 4
    body_bevel.limit_method = "ANGLE"
    body_bevel.angle_limit = math.radians(30.0)
    apply_modifier(body, body_bevel.name)
    assign(body, mats["BODY_BLACK"])
    shade(body, 40.0)

    top = add_cube("TopPlate", (60.0, 30.0, 4.0), (28.0, 2.0, 35.5), col)
    top_bevel = top.modifiers.new("TopBevel", "BEVEL")
    top_bevel.width = 0.8
    top_bevel.segments = 3
    apply_modifier(top, top_bevel.name)
    assign(top, mats["BODY_BLACK"])
    shade(top, 40.0)

    # Reuse wheel at 24 mm diameter (scale 24/40).
    wheel = wheel_src.copy()
    wheel.data = wheel_src.data
    wheel.name = "BodyWheel"
    col.objects.link(wheel)
    wheel.scale = (0.6, 0.6, 0.6)
    wheel.location = (34.0, 4.0, 37.5 + 1.8)
    inlay = inlay_src.copy()
    inlay.data = inlay_src.data
    inlay.name = "BodyWheelTick"
    col.objects.link(inlay)
    inlay.scale = (0.6, 0.6, 0.6)
    inlay.location = (
        wheel.location.x + inlay_src.location.x * 0.6,
        wheel.location.y + inlay_src.location.y * 0.6,
        wheel.location.z + inlay_src.location.z * 0.6,
    )

    shutter = shutter_src.copy()
    shutter.data = shutter_src.data
    shutter.name = "BodyShutter"
    col.objects.link(shutter)
    shutter.location = (46.0, -26.0, 33.5 + 1.5)
    dome = dome_src.copy()
    dome.data = dome_src.data
    dome.name = "BodyShutterDome"
    col.objects.link(dome)
    dome.location = shutter.location.copy()
    ring = ring_src.copy()
    ring.data = ring_src.data
    ring.name = "BodyShutterRing"
    col.objects.link(ring)
    ring.location = shutter.location.copy()

    # Lens mount on the front, left of the grip.
    mount_outer = add_cylinder(
        "LensMount",
        26.0,
        2.0,
        (-10.0, -21.0, 0.0),
        col,
        vertices=96,
        rotation=(math.radians(90.0), 0.0, 0.0),
    )
    mount_inner = add_cylinder(
        "LensMountCut",
        23.0,
        4.0,
        (-10.0, -21.0, 0.0),
        col,
        vertices=96,
        rotation=(math.radians(90.0), 0.0, 0.0),
    )
    boolean_diff(mount_outer, mount_inner)
    bpy.data.objects.remove(mount_inner, do_unlink=True)
    assign(mount_outer, mats["METAL_BLACK"])
    shade(mount_outer, 40.0)

    lens = add_cylinder(
        "LensBarrel",
        30.0,
        45.0,
        (-10.0, -43.5, 0.0),
        col,
        vertices=96,
        rotation=(math.radians(90.0), 0.0, 0.0),
    )
    # Apply rotation, then open the front cap so the glass disc is visible.
    select_only(lens)
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)
    bm = bmesh.new()
    bm.from_mesh(lens.data)
    bm.faces.ensure_lookup_table()
    front_y = min(sum(v.co.y for v in f.verts) / len(f.verts) for f in bm.faces)
    front_faces = [
        f
        for f in bm.faces
        if abs((sum(v.co.y for v in f.verts) / len(f.verts)) - front_y) < 0.05
    ]
    bmesh.ops.delete(bm, geom=front_faces, context="FACES")
    bm.to_mesh(lens.data)
    bm.free()
    lens.data.update()
    assign(lens, mats["METAL_BLACK"])
    shade(lens, 40.0)

    rings = []
    for i, y in enumerate((-32.0, -43.5, -55.0)):
        bpy.ops.mesh.primitive_torus_add(
            major_radius=30.15,
            minor_radius=0.55,
            major_segments=96,
            minor_segments=12,
            location=(-10.0, y, 0.0),
            rotation=(math.radians(90.0), 0.0, 0.0),
        )
        grip_ring = bpy.context.object
        grip_ring.name = f"LensGripRing_{i+1}"
        link(grip_ring, col)
        assign(grip_ring, mats["METAL_BLACK"])
        shade(grip_ring, 50.0)
        rings.append(grip_ring)

    glass = add_cylinder(
        "LensGlass",
        26.4,
        1.4,
        (-10.0, -65.9, 0.0),
        col,
        vertices=96,
        rotation=(math.radians(90.0), 0.0, 0.0),
    )
    assign(glass, mats["LENS_GLASS"])
    shade(glass, 50.0)

    # Thin metal lip around the front glass so the lens reads as a barrel, not a hole.
    lip = add_cylinder(
        "LensLip",
        30.0,
        2.2,
        (-10.0, -65.2, 0.0),
        col,
        vertices=96,
        rotation=(math.radians(90.0), 0.0, 0.0),
    )
    lip_cut = add_cylinder(
        "LensLipCut",
        26.6,
        4.0,
        (-10.0, -65.2, 0.0),
        col,
        vertices=96,
        rotation=(math.radians(90.0), 0.0, 0.0),
    )
    boolean_diff(lip, lip_cut)
    bpy.data.objects.remove(lip_cut, do_unlink=True)
    assign(lip, mats["METAL_BLACK"])
    shade(lip, 40.0)

    # 1 mm orange ring where the lens meets the mount, sitting proud of the joint.
    bpy.ops.mesh.primitive_torus_add(
        major_radius=30.35,
        minor_radius=0.5,
        major_segments=96,
        minor_segments=12,
        location=(-10.0, -24.6, 0.0),
        rotation=(math.radians(90.0), 0.0, 0.0),
    )
    accent = bpy.context.object
    accent.name = "LensAccentRing"
    link(accent, col)
    assign(accent, mats["ACCENT_ORANGE"])
    shade(accent, 50.0)

    root = bpy.data.objects.new("CameraRig", None)
    col.objects.link(root)
    bpy.context.view_layer.update()
    for obj in (body, top, wheel, inlay, shutter, dome, ring, mount_outer, lens, glass, lip, accent, *rings):
        world = obj.matrix_world.copy()
        obj.parent = root
        obj.matrix_world = world
    return {
        "root": root,
        "body": body,
        "wheel": wheel,
        "lens": lens,
        "accent": accent,
        "mount": mount_outer,
    }


def make_camera(name, col):
    data = bpy.data.cameras.new(name)
    data.clip_start = 0.1
    data.clip_end = 20000.0
    obj = bpy.data.objects.new(name, data)
    col.objects.link(obj)
    return obj


def aim(obj, target: Vector):
    direction = target - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def make_lights(col):
    key_data = bpy.data.lights.new("Key", "AREA")
    key_data.shape = "SQUARE"
    key_data.size = 300.0
    key_data.energy = 40.0 * LIGHT_POWER_SCALE
    key_data["specified_watts"] = 40.0
    key = bpy.data.objects.new("Key", key_data)
    col.objects.link(key)

    rim_data = bpy.data.lights.new("Rim", "AREA")
    rim_data.shape = "RECTANGLE"
    rim_data.size = 400.0
    rim_data.size_y = 50.0
    rim_data.energy = 15.0 * LIGHT_POWER_SCALE
    rim_data["specified_watts"] = 15.0
    rim = bpy.data.objects.new("Rim", rim_data)
    col.objects.link(rim)
    return key, rim


def place_lights(key, rim, target: Vector, distance: float):
    # Upper left, 45 degrees above the subject.
    key.location = target + Vector((-distance, -distance, distance * 1.414))
    aim(key, target)
    # Behind and to the right, grazing the edges.
    rim.location = target + Vector((distance * 0.85, distance * 1.15, distance * 0.25))
    aim(rim, target)


def set_world(color: str, strength: float):
    world = bpy.context.scene.world
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = srgb_hex(color)
    bg.inputs["Strength"].default_value = strength


def set_collection_render(names_on):
    scene = bpy.context.scene

    def walk(col):
        hide = col.name not in names_on and col.name != "Scene Collection"
        if col.name != scene.collection.name:
            col.hide_render = col.name not in names_on
        for child in col.children:
            walk(child)

    walk(scene.collection)
    for col in bpy.data.collections:
        if col.name != "Collection":
            col.hide_render = col.name not in names_on


def configure_output(path, width, height, color_mode, transparent):
    scene = bpy.context.scene
    scene.render.filepath = path
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.image_settings.color_mode = color_mode
    scene.render.film_transparent = transparent
    scene.cycles.samples = SAMPLES


def render_still():
    bpy.ops.render.render(write_still=True)


def build():
    scene = reset_scene()
    mats = {
        "BODY_BLACK": body_black(),
        "METAL_BLACK": principled("METAL_BLACK", "#1A1A1A", 1.0, 0.35),
        "METAL_BLACK_DOME": principled("METAL_BLACK_DOME", "#1A1A1A", 1.0, 0.3),
        "ACCENT_ORANGE": principled("ACCENT_ORANGE", "#FF6A13", 0.0, 0.4),
        "LENS_GLASS": principled("LENS_GLASS", "#0B1220", 0.0, 0.05, transmission=1.0, ior=1.5),
        "FLOOR": principled("FLOOR", "#141414", 0.0, 0.92),
    }

    col_wheel = new_collection("ASSET_Wheel")
    col_shutter = new_collection("ASSET_Shutter")
    col_body = new_collection("ASSET_Body")
    col_tour = new_collection("ASSET_Tour")
    col_lights = new_collection("LIGHTS")
    col_cams = new_collection("CAMERAS")

    wheel, inlay = build_wheel(col_wheel, mats)
    button, dome, ring = build_shutter(col_shutter, mats)
    cam_parts = build_camera_body(col_body, mats, wheel, inlay, button, dome, ring)

    # Floor for the tour image.
    bpy.ops.mesh.primitive_plane_add(size=2000.0, location=(0.0, 0.0, -33.6))
    floor = bpy.context.object
    floor.name = "TourFloor"
    link(floor, col_tour)
    assign(floor, mats["FLOOR"])

    key, rim = make_lights(col_lights)

    cam_wheel = make_camera("CAM_Wheel", col_cams)
    cam_wheel.data.type = "ORTHO"
    cam_wheel.data.ortho_scale = 50.0
    cam_wheel.location = (0.0, 0.0, 80.0)
    cam_wheel.rotation_euler = (0.0, 0.0, 0.0)

    cam_shutter = make_camera("CAM_Shutter", col_cams)
    cam_shutter.data.type = "ORTHO"
    cam_shutter.data.ortho_scale = 17.0
    cam_shutter.location = (0.0, 0.0, 40.0)
    cam_shutter.rotation_euler = (0.0, 0.0, 0.0)

    cam_icon = make_camera("CAM_Icon", col_cams)
    cam_icon.data.type = "PERSP"
    cam_icon.data.lens = 85.0
    cam_icon.data.sensor_fit = "HORIZONTAL"
    cam_icon.data.sensor_width = 36.0

    cam_tour = make_camera("CAM_Tour", col_cams)
    cam_tour.data.type = "PERSP"
    cam_tour.data.lens = 70.0
    cam_tour.data.sensor_fit = "HORIZONTAL"
    cam_tour.data.sensor_width = 36.0

    return {
        "scene": scene,
        "wheel": wheel,
        "inlay": inlay,
        "button": button,
        "dome": dome,
        "ring": ring,
        "body": cam_parts,
        "floor": floor,
        "key": key,
        "rim": rim,
        "cam_wheel": cam_wheel,
        "cam_shutter": cam_shutter,
        "cam_icon": cam_icon,
        "cam_tour": cam_tour,
    }


def frame_icon(cam, target: Vector):
    # Tight close-up of the top-right corner: wheel, lens-ring edge, orange accent.
    cam.location = Vector((74.0, -108.0, 88.0))
    aim(cam, target)
    cam.data.lens = 85.0


def frame_tour(cam, root, target: Vector):
    # Product yaw so the lens points toward the lower left; body stays level.
    root.rotation_euler = (0.0, 0.0, math.radians(-35.0))
    bpy.context.view_layer.update()
    # Portrait frame: subject in the upper half, lower half empty.
    cam.location = Vector((70.0, -340.0, 120.0))
    aim(cam, Vector((-6.0, -24.0, 0.0)))
    cam.data.shift_y = -0.22


def render_all(ctx):
    scene = ctx["scene"]
    key, rim = ctx["key"], ctx["rim"]

    # 1) Control wheel
    set_collection_render({"ASSET_Wheel", "LIGHTS", "CAMERAS"})
    ctx["body"]["root"].rotation_euler = (0.0, 0.0, 0.0)
    scene.camera = ctx["cam_wheel"]
    place_lights(key, rim, Vector((0.0, 0.0, 0.0)), 160.0)
    set_world("#0A0A0A", 0.2)
    configure_output(os.path.join(OUT_DIR, "wheel.png"), 1024, 1024, "RGBA", True)
    render_still()

    # 2) Shutter
    set_collection_render({"ASSET_Shutter", "LIGHTS", "CAMERAS"})
    scene.camera = ctx["cam_shutter"]
    place_lights(key, rim, Vector((0.0, 0.0, 0.0)), 120.0)
    set_world("#0A0A0A", 0.2)
    configure_output(os.path.join(OUT_DIR, "shutter.png"), 512, 512, "RGBA", True)
    render_still()

    # 4) App icon
    set_collection_render({"ASSET_Body", "LIGHTS", "CAMERAS"})
    scene.camera = ctx["cam_icon"]
    icon_target = Vector((14.0, -22.0, 18.0))
    frame_icon(ctx["cam_icon"], icon_target)
    place_lights(key, rim, icon_target, 180.0)
    set_world("#000000", 1.0)
    configure_output(os.path.join(OUT_DIR, "icon.png"), 1024, 1024, "RGB", False)
    render_still()

    # 5) Tour image
    set_collection_render({"ASSET_Body", "ASSET_Tour", "LIGHTS", "CAMERAS"})
    scene.camera = ctx["cam_tour"]
    frame_tour(ctx["cam_tour"], ctx["body"]["root"], Vector((0.0, 0.0, 0.0)))
    place_lights(key, rim, Vector((0.0, -10.0, 0.0)), 260.0)
    set_world("#141414", 1.0)
    width, height = (645, 1398) if PREVIEW else (1290, 2796)
    configure_output(os.path.join(OUT_DIR, "tour.png"), width, height, "RGB", False)
    render_still()
    ctx["body"]["root"].rotation_euler = (0.0, 0.0, 0.0)


def main():
    ctx = build()
    bpy.ops.wm.save_as_mainfile(filepath=BLEND_PATH)
    only = os.environ.get("FF_ONLY", "")
    if only:
        # Preview a single asset quickly.
        scene = ctx["scene"]
        key, rim = ctx["key"], ctx["rim"]
        if only == "wheel":
            set_collection_render({"ASSET_Wheel", "LIGHTS", "CAMERAS"})
            scene.camera = ctx["cam_wheel"]
            place_lights(key, rim, Vector((0.0, 0.0, 0.0)), 160.0)
            set_world("#0A0A0A", 0.2)
            configure_output(os.path.join(OUT_DIR, "wheel.png"), 512, 512, "RGBA", True)
            render_still()
        elif only == "shutter":
            set_collection_render({"ASSET_Shutter", "LIGHTS", "CAMERAS"})
            scene.camera = ctx["cam_shutter"]
            place_lights(key, rim, Vector((0.0, 0.0, 0.0)), 120.0)
            set_world("#0A0A0A", 0.2)
            configure_output(os.path.join(OUT_DIR, "shutter.png"), 512, 512, "RGBA", True)
            render_still()
        elif only == "icon":
            set_collection_render({"ASSET_Body", "LIGHTS", "CAMERAS"})
            scene.camera = ctx["cam_icon"]
            icon_target = Vector((14.0, -22.0, 18.0))
            frame_icon(ctx["cam_icon"], icon_target)
            place_lights(key, rim, icon_target, 180.0)
            set_world("#000000", 1.0)
            configure_output(os.path.join(OUT_DIR, "icon.png"), 512, 512, "RGB", False)
            render_still()
        elif only == "tour":
            set_collection_render({"ASSET_Body", "ASSET_Tour", "LIGHTS", "CAMERAS"})
            scene.camera = ctx["cam_tour"]
            frame_tour(ctx["cam_tour"], ctx["body"]["root"], Vector((0.0, 0.0, 0.0)))
            place_lights(key, rim, Vector((0.0, -10.0, 0.0)), 260.0)
            set_world("#141414", 1.0)
            configure_output(os.path.join(OUT_DIR, "tour.png"), 430, 932, "RGB", False)
            render_still()
        bpy.ops.wm.save_as_mainfile(filepath=BLEND_PATH)
        return
    render_all(ctx)
    for col in bpy.data.collections:
        col.hide_render = False
        col.hide_viewport = False
    ctx["scene"].camera = ctx["cam_tour"]
    set_world("#0A0A0A", 0.2)
    bpy.ops.wm.save_as_mainfile(filepath=BLEND_PATH)


if __name__ == "__main__":
    main()
