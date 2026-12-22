# SPDX-FileCopyrightText: 2026 Apostolos Bouzalas
# SPDX-License-Identifier: MIT

"""
Converts a folder of Mixamo FBXs (one character) into Detis-ready .glb files.

Run by mixamo_to_detis.ps1, which runs Blender 4.5 headless like this:

    blender -b --factory-startup --python-exit-code 1 --python mixamo_to_detis.py -- \
        --input D:/dl/swat --output D:/dl/swat/swat_detis --height 1.80

Output faces -Z (glTF) and is scaled so the mesh spans --height metres,
from its lowest to its highest vertex in rest pose.

Note
    This script creates no folders: mixamo_to_detis.ps1 creates --output and --output/png.

What it does:

Mesh or animation
  - Reads every .fbx directly in --input. An FBX with meshes and either no action
    or an action of 2 frames or less (the T-pose) is the mesh, even if it has
    longer actions too. Any other FBX with an action is an animation. Exactly one mesh
    is required.
  - Each output is named after its FBX, with spaces and ( ) replaced by _
    (Walking (1).fbx -> Walking__1_.glb). Case is kept.
  - An FBX is stale when its .glb is missing or not newer than the FBX. Only stale
    FBXs are exported. If the mesh FBX is stale, the mesh and every animation are
    exported again. If none is stale, the script stops before importing anything.
    A changed --height or --hips-bone is not detected.

Mesh file
  - Imports the mesh FBX, drops Mixamo's extra "Geo" empty and its T-pose action.
  - Joins all mesh objects into one, merges duplicate materials (same base colour
    texture) and renames the slots <name>_<part> (e.g. swat_body, swat_head),
    <name> being the mesh FBX name. The largest mesh (normally the body) goes
    first, so its material is slot 0.
  - Keeps only the UV map the materials use.
  - Applies the FBX's 90 deg X rotation and 0.01 (centimetre) scale, then turns
    the character 180 deg about Blender Z and scales it to --height. The armature
    and mesh end with identity transforms.
  - Exports armature + mesh as <name>.glb, no animations, no images, at most
    4 bone influences per vertex.
  - Writes the packed textures as PNGs (<name>_<part>_albedo/normal/specular/roughness.png)
    into --output/png, for the GIMP DDS step and for artists to edit.

Animation files
  - Imports each animation FBX, moves its action onto the cleaned armature
    and scales its location keys from centimetres to the scaled metres.
    The animation needs the same skeleton and rest pose as the mesh: its bone
    names must match the mesh's, and the script reports the rest pose deviation.
  - Removes horizontal root motion from the Hips bone: the straight-line drift from
    the first to the last frame is subtracted, so loops play in place and
    still loop seamlessly. Vertical motion and rotation are kept. Moving the entity
    at the removed speed keeps the feet planted; the [summary] lines list that
    speed in m/s. Animations matching --keep-root-motion (default: none) are left untouched.
    mixamo_to_detis.ps1 takes these patterns from Keep_Root_Motion in config.ini, and the
    Hips bone's name (--hips-bone) from Hips_Bone.
  - Exports armature + that one action as <animation>.glb, sampled every frame
    at 30 fps.

The last line printed is "[result] exported <N> skipped <M>" (.glb files only).
"""

import argparse
import fnmatch
import math
import os
import re
import sys

import bpy
from mathutils import Matrix, Vector

# The endings of colour texture file names, e.g. "_diffuse" in Soldier_Body_diffuse.png.
# part_name() cuts the ending off to get the part name ("body").
COLOUR_SUFFIXES = ("_diffuse", "_albedo", "_basecolor", "_base_color", "_color", "_d")


# ---------------------------------------------------------------------------
# Arguments
# ---------------------------------------------------------------------------

def parse_args():
    """Read the script's command-line arguments.

    Blender passes the arguments after "--" to the script.

    Returns:
        argparse.Namespace with output, input, height and keep_root_motion.
    """
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []

    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, help="Existing folder for the .glb files (.png files go in its existing png subfolder)")
    parser.add_argument("--input", required=True, help="Character folder of FBXs: the mesh and the animations")
    parser.add_argument("--height", required=True, type=float, help="Mesh height in metres, lowest to highest vertex")
    parser.add_argument("--keep-root-motion", default="", help="Comma-separated glob patterns (on the animation name) that keep their root motion")
    parser.add_argument("--hips-bone", default="mixamorig:Hips", help="Name of the hips bone, which carries the root motion")

    return parser.parse_args(argv)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_output_name(path):
    """Turn an FBX path into its output name: spaces and ( ) become _, case is kept.

    Example: Walking (1).fbx -> Walking__1_

    Args:
        path: FBX file path or file name.

    Returns:
        The output name, without folder or extension.
    """
    stem = os.path.splitext(os.path.basename(path))[0]
    return re.sub(r"[ ()]", "_", stem)


def name_matches(name, patterns):
    """Check a name against glob patterns, ignoring case.

    Args:
        name: The name to check, e.g. an animation name.
        patterns: Comma-separated glob patterns, e.g. "*death*,*fall*".

    Returns:
        True if the name matches any pattern.
    """
    for pattern in patterns.split(","):
        pattern = pattern.strip().lower()
        if pattern and fnmatch.fnmatch(name.lower(), pattern):
            return True

    return False


def select_only(objects, active):
    """Select only these objects and make one of them active.

    Args:
        objects: The objects to select.
        active: The object to make active.
    """
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)

    bpy.context.view_layer.objects.active = active


def import_fbx(path):
    """Import an FBX into the scene.

    Args:
        path: FBX file path.

    Returns:
        (new objects, new actions): what the import added.
    """
    objects_before = set(bpy.data.objects)
    actions_before = set(bpy.data.actions)

    bpy.ops.import_scene.fbx(filepath=path)

    new_objects = [obj for obj in bpy.data.objects if obj not in objects_before]
    new_actions = [action for action in bpy.data.actions if action not in actions_before]
    return new_objects, new_actions


def export_glb(path, animations):
    """Export the selection as a .glb with glTF settings that the Detis engine loads.

    Args:
        path: .glb file path to write.
        animations: True to export the armature's action, False for the mesh file.
    """
    settings = dict(
        filepath=path,
        export_format="GLB",
        use_selection=True,
        export_extras=False,
        export_cameras=False,
        export_lights=False,
        export_yup=True,
        export_apply=True,
        export_texcoords=True,
        export_normals=True,
        export_tangents=False,
        export_vertex_color="NONE",
        export_attributes=False,
        use_mesh_edges=False,
        use_mesh_vertices=False,
        export_materials="EXPORT",
        export_image_format="NONE",
        export_morph=False,
        export_rest_position_armature=True,
        export_def_bones=False,
        export_hierarchy_flatten_bones=False,
        export_skins=True,
        export_influence_nb=4,
        export_all_influences=False,
        export_draco_mesh_compression_enable=False,
        export_animations=animations,
    )

    if animations:
        settings.update(
            export_animation_mode="ACTIONS",
            export_anim_slide_to_zero=True,
            export_frame_range=False,
            export_anim_single_armature=False,
            export_reset_pose_bones=True,
            export_morph_animation=False,
            export_force_sampling=True,
            export_frame_step=1,
            export_optimize_animation_size=False,
        )

    bpy.ops.export_scene.gltf(**settings)


def distance_from_identity(matrix):
    """Measure how far a matrix is from the identity matrix.

    Args:
        matrix: A 4x4 matrix.

    Returns:
        The largest difference between one of its elements and the identity's.
    """
    identity = Matrix.Identity(4)
    largest = 0.0

    for row in range(4):
        for column in range(4):
            largest = max(largest, abs(matrix[row][column] - identity[row][column]))

    return largest


def apply_transforms(armature, mesh):
    """Apply the armature and mesh transforms so both are identity.

    The mesh is applied a second time on its own: applying the parent armature
    moves its transform into the child mesh to keep it in place.

    Args:
        armature: The armature object.
        mesh: The mesh object, a child of the armature or not.

    Raises:
        RuntimeError: A transform is still not identity afterwards.
    """
    select_only([armature, mesh], armature)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    select_only([mesh], mesh)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    for obj in (armature, mesh):
        distance = distance_from_identity(obj.matrix_world)
        if distance > 1e-5:
            raise RuntimeError("%s transform is not identity after apply (dev %g)" % (obj.name, distance))


def turn_and_scale(scale_factor):
    """Build the matrix that turns the character to face glTF -Z and scales it.

    It turns 180 deg about Blender Z (-Y forward -> +Y forward, which is glTF -Z), then scales.

    Args:
        scale_factor: Uniform scale factor.

    Returns:
        The 4x4 matrix.
    """
    return Matrix.Rotation(math.pi, 4, "Z") @ Matrix.Scale(scale_factor, 4)


def reset_pose(armature):
    """Put every pose bone back to its rest pose.

    Args:
        armature: The armature object.
    """
    for bone in armature.pose.bones:
        bone.location = (0, 0, 0)
        bone.rotation_quaternion = (1, 0, 0, 0)
        bone.rotation_euler = (0, 0, 0)
        bone.scale = (1, 1, 1)


# ---------------------------------------------------------------------------
# Mesh or animation
# ---------------------------------------------------------------------------

def find_fbxs(input_folder, output_folder):
    """List the FBXs directly in the character folder and find the stale ones.

    An FBX is stale when its .glb is missing or not newer than the FBX.

    Args:
        input_folder: The character folder.
        output_folder: The folder that holds the .glb files.

    Returns:
        (FBX file names sorted ignoring case, set of the stale ones).

    Raises:
        RuntimeError: The folder has no FBXs.
    """
    fbx_names = sorted(
        (name for name in os.listdir(input_folder)
         if name.lower().endswith(".fbx") and os.path.isfile(os.path.join(input_folder, name))),
        key=str.lower)
    if not fbx_names:
        raise RuntimeError("No .fbx files in %s" % input_folder)

    stale_fbx_names = set()
    for fbx_name in fbx_names:
        fbx_path = os.path.join(input_folder, fbx_name)
        glb_path = os.path.join(output_folder, make_output_name(fbx_name) + ".glb")
        if not os.path.isfile(glb_path) or os.path.getmtime(glb_path) <= os.path.getmtime(fbx_path):
            stale_fbx_names.add(fbx_name)
    
    # Also warn about .glbs without corresponding FBX because FBX might be renamed or deleted. Not deleting those .glbs though.
    expected_glb_names = {make_output_name(fbx_name).lower() + ".glb" for fbx_name in fbx_names}
    for name in sorted(os.listdir(output_folder), key=str.lower):
        if not name.lower().endswith(".glb") or name.lower() in expected_glb_names:
            continue

        if os.path.isfile(os.path.join(output_folder, name)):
            print("[warning] %s has no FBX (renamed or removed?). Delete it by hand if unused." % name)

    return fbx_names, stale_fbx_names


def frame_count(action):
    """Count an action's frames.

    Args:
        action: The action.

    Returns:
        Number of frames, first and last included.
    """
    first_frame, last_frame = action.frame_range
    return round(last_frame - first_frame) + 1


def find_mesh_and_animations(paths):
    """Import each FBX and sort it into mesh or animation by its content.

    An FBX with meshes and either no action or a T-pose action (2 frames or less)
    is a mesh. Any other FBX with an action is an animation. The imported data is left
    in the scene; main() clears it afterwards.

    Args:
        paths: FBX file paths.

    Returns:
        (mesh FBX paths, animation FBX paths). FBXs with no meshes and no action are in neither.
    """
    mesh_fbxs = []
    animation_fbxs = []

    for path in paths:
        objects, actions = import_fbx(path)
        has_mesh = any(obj.type == "MESH" for obj in objects)
        has_t_pose = any(frame_count(action) <= 2 for action in actions)

        if has_mesh and (has_t_pose or not actions):
            mesh_fbxs.append(path)
        elif actions:
            animation_fbxs.append(path)
        else:
            print("[warning] %s has no meshes and no action, skipped" % os.path.basename(path))

    return mesh_fbxs, animation_fbxs


# ---------------------------------------------------------------------------
# Mesh
# ---------------------------------------------------------------------------

def has_image_data(image):
    """Check that an image has pixels.

    An FBX can name a texture without embedding it. If Blender can't find the file either,
    the image is empty and can't be saved.

    Args:
        image: The image.

    Returns:
        True if the image is packed or was loaded from disk.
    """
    if image.packed_file:
        return True

    return image.size[0] > 0 and image.size[1] > 0


def material_images(material):
    """Find the material's texture images by what they feed.

    Args:
        material: The material, or None.

    Returns:
        {"albedo": image, "normal": image, "specular": image, "roughness": image}.
        Kinds the material doesn't use or whose image has no data are left out.
    """
    images = {}
    if not material or not material.use_nodes:
        return images

    for node in material.node_tree.nodes:
        if node.type != "TEX_IMAGE" or not node.image:
            continue

        if not has_image_data(node.image):
            print("[warning] %s: image %s is not used (not in the FBX and not found on disk)" % (material.name, node.image.name))
            continue

        for link in node.outputs["Color"].links:
            target = link.to_node
            socket = link.to_socket.name
            if target.type == "BSDF_PRINCIPLED" and socket == "Base Color":
                images["albedo"] = node.image
            elif target.type == "NORMAL_MAP":
                images["normal"] = node.image
            elif target.type == "BSDF_PRINCIPLED" and "Specular" in socket:
                images["specular"] = node.image
            elif target.type == "BSDF_PRINCIPLED" and socket == "Roughness":
                images["roughness"] = node.image

    return images


def part_name(image, fallback):
    """Get the body part name from a base colour image.

    Example: Soldier_Body_diffuse.png -> body

    Args:
        image: The base colour image. Its name is used if it has no file path.
        fallback: Returned when no part name is left.

    Returns:
        The part name, lower case, words joined with _.
    """
    file_name = os.path.basename(image.filepath.replace("\\", "/"))
    stem = os.path.splitext(file_name)[0] or image.name
    stem = stem.lower()

    for suffix in COLOUR_SUFFIXES:
        if stem.endswith(suffix):
            stem = stem[:-len(suffix)]
            break

    words = [word for word in re.split(r"[^a-z0-9]+", stem) if word]

    # Drop the leading character name: "soldier_body" -> "body".
    if len(words) > 1:
        words = words[1:]

    return "_".join(words) or fallback


def import_mesh_fbx(path):
    """Import the mesh FBX and keep only its armature and meshes, in rest pose.

    Args:
        path: Mesh FBX file path.

    Returns:
        (armature, meshes): the armature, renamed "Armature", and the mesh objects.

    Raises:
        RuntimeError: The FBX doesn't have exactly one armature.
    """
    objects, actions = import_fbx(path)

    armatures = [obj for obj in objects if obj.type == "ARMATURE"]
    if len(armatures) != 1:
        raise RuntimeError("Expected one armature in %s, got %d" % (os.path.basename(path), len(armatures)))

    armature = armatures[0]
    armature.name = "Armature"
    armature.data.name = "Armature"
    meshes = [obj for obj in objects if obj.type == "MESH"]

    # Drop Mixamo's "Geo" empty and anything else that isn't the armature or a mesh.
    for obj in objects:
        if obj.type not in {"ARMATURE", "MESH"}:
            bpy.data.objects.remove(obj, do_unlink=True)

    # Drop the T-pose action and go back to the rest pose.
    if armature.animation_data:
        armature.animation_data_clear()
    for action in actions:
        bpy.data.actions.remove(action)
    reset_pose(armature)

    return armature, meshes


def join_meshes(meshes, name):
    """Join the meshes into one object.

    The largest mesh goes first, so its material becomes slot 0.

    Args:
        meshes: The mesh objects.
        name: Name for the joined object and its mesh data.

    Returns:
        The joined mesh object.
    """
    meshes = sorted(meshes, key=lambda obj: len(obj.data.vertices), reverse=True)
    select_only(meshes, meshes[0])
    if len(meshes) > 1:
        bpy.ops.object.join()

    mesh = bpy.context.view_layer.objects.active
    mesh.name = name
    mesh.data.name = name
    return mesh


def merge_duplicate_materials(mesh):
    """Merge material slots that use the same base colour image.

    Faces move onto the first slot with that image, then the emptied slots are removed.

    Args:
        mesh: The mesh object.
    """
    first_slot_of_image = {}
    duplicate_to_first = {}

    for index, slot in enumerate(mesh.material_slots):
        image = material_images(slot.material).get("albedo")
        if image is None:
            continue

        if image.name in first_slot_of_image:
            duplicate_to_first[index] = first_slot_of_image[image.name]
        else:
            first_slot_of_image[image.name] = index

    for polygon in mesh.data.polygons:
        if polygon.material_index in duplicate_to_first:
            polygon.material_index = duplicate_to_first[polygon.material_index]

    # Remove from the last slot down, so the indices still to remove stay valid.
    for index in sorted(duplicate_to_first, reverse=True):
        mesh.active_material_index = index
        bpy.ops.object.material_slot_remove()


def rename_materials(mesh, name):
    """Rename each material <name>_<part>, e.g. swat_body.

    Args:
        mesh: The mesh object.
        name: The character name.

    Returns:
        [(material name, its images from material_images())], in slot order.
    """
    textures = []
    for slot in mesh.material_slots:
        material = slot.material
        images = material_images(material)

        if "albedo" in images:
            part = part_name(images["albedo"], name)
        else:
            part = material.name.lower()

        material.name = "%s_%s" % (name, part)
        textures.append((material.name, images))

    return textures


def keep_render_uv_map(mesh):
    """Remove every UV map except the one used for rendering.

    Args:
        mesh: The mesh object.

    Returns:
        The kept UV map's name, or None if the mesh has no UV maps.
    """
    uv_maps = mesh.data.uv_layers
    if len(uv_maps) == 0:
        return None

    kept = uv_maps[0].name
    for uv_map in uv_maps:
        if uv_map.active_render:
            kept = uv_map.name
            break

    others = [uv_map.name for uv_map in uv_maps if uv_map.name != kept]
    for other in others:
        uv_maps.remove(uv_maps[other])

    return kept


def vertex_z_range(mesh):
    """Find the lowest and highest vertex z.

    This is world z once the mesh transform is identity.

    Args:
        mesh: The mesh object.

    Returns:
        (lowest z, highest z).
    """
    z_values = [vertex.co.z for vertex in mesh.data.vertices]
    return min(z_values), max(z_values)


def turn_and_scale_to_height(armature, mesh, height, fbx_name):
    """Turn the character to face glTF -Z and scale it to a height.

    Args:
        armature: The armature object, with an identity transform.
        mesh: The mesh object, with an identity transform.
        height: Wanted height in metres, from the lowest to the highest vertex.
        fbx_name: Mesh FBX file name, for the error message.

    Returns:
        The scale factor.

    Raises:
        RuntimeError: The mesh has no height.
    """
    lowest, highest = vertex_z_range(mesh)
    measured = highest - lowest
    if measured <= 0:
        raise RuntimeError("%s: measured height %.4f m is not positive" % (fbx_name, measured))

    scale_factor = height / measured
    print("[scale] measured %.4f m, height %.4f m, factor %.4f" % (measured, height, scale_factor))

    # Setting both world matrices turns the mesh once, whether or not it is parented to the armature.
    turn = turn_and_scale(scale_factor)
    armature.matrix_world = turn
    bpy.context.view_layer.update()
    mesh.matrix_world = turn
    apply_transforms(armature, mesh)

    return scale_factor


def print_mesh_report(mesh, uv_name):
    """Print the [mesh] line: counts, materials, UV map, max influences and height.

    Args:
        mesh: The finished mesh object.
        uv_name: The kept UV map's name.
    """
    triangle_count = sum(len(polygon.vertices) - 2 for polygon in mesh.data.polygons)
    material_names = [slot.material.name for slot in mesh.material_slots]

    # The exporter keeps the 4 strongest influences; this shows if any vertex has more.
    max_influences = 0
    for vertex in mesh.data.vertices:
        influences = len([group for group in vertex.groups if group.weight > 0])
        max_influences = max(max_influences, influences)

    lowest, highest = vertex_z_range(mesh)
    print("[mesh] %s: %d verts, %d tris, materials %s, uv '%s', max influences %d, "
          "height %.3f m (z %.3f..%.3f)" % (mesh.name, len(mesh.data.vertices),
          triangle_count, material_names, uv_name, max_influences, highest - lowest, lowest, highest))


def write_textures(textures, png_folder, only_missing):
    """Write each material's images as <material>_<kind>.png (or the image's own extension).

    Args:
        textures: [(material name, its images)] from rename_materials().
        png_folder: Existing folder to write into.
        only_missing: True to write only the files that don't exist yet.
    """
    for material_name, images in textures:
        for kind, image in images.items():
            extension = os.path.splitext(image.filepath)[1].lower() or ".png"
            file_name = "%s_%s%s" % (material_name, kind, extension)
            path = os.path.join(png_folder, file_name)

            if only_missing:
                if os.path.isfile(path):
                    continue
                print("[tex] %s missing, writing it" % file_name)

            # FBX textures come packed: write the original file bytes.
            if image.packed_file:
                with open(path, "wb") as file:
                    file.write(image.packed_file.data)
            else:
                image.save(filepath=path)

            print("[tex] wrote %s (%dx%d)" % (path, image.size[0], image.size[1]))


def build_mesh(args, mesh_fbx, mesh_changed):
    """Load and clean the mesh, then write its .glb and textures.

    Args:
        args: Parsed arguments (output, height).
        mesh_fbx: Mesh FBX file path.
        mesh_changed: True to write the .glb and every PNG, false to write only the missing PNGs.

    Returns:
        (armature, scale factor). The animations are exported on this armature.
    """
    name = make_output_name(mesh_fbx)

    armature, meshes = import_mesh_fbx(mesh_fbx)
    mesh = join_meshes(meshes, name)
    merge_duplicate_materials(mesh)
    textures = rename_materials(mesh, name)
    uv_name = keep_render_uv_map(mesh)

    # Apply the FBX rotation and centimetre scale, then turn and scale to --height.
    apply_transforms(armature, mesh)
    scale_factor = turn_and_scale_to_height(armature, mesh, args.height, os.path.basename(mesh_fbx))
    print_mesh_report(mesh, uv_name)

    if mesh_changed:
        glb_path = os.path.join(args.output, name + ".glb")
        select_only([armature, mesh], armature)
        export_glb(glb_path, animations=False)
        print("[mesh] wrote", glb_path)

    write_textures(textures, os.path.join(args.output, "png"), only_missing=not mesh_changed)

    return armature, scale_factor


# ---------------------------------------------------------------------------
# Animations
# ---------------------------------------------------------------------------

def location_curves(action, bone_name):
    """Get a bone's location curves, creating the ones the action lacks.

    Args:
        action: The action.
        bone_name: The pose bone's name.

    Returns:
        [x curve, y curve, z curve].
    """
    data_path = 'pose.bones["%s"].location' % bone_name
    curves = []
    for axis in range(3):
        curve = action.fcurves.find(data_path, index=axis)
        if curve is None:
            curve = action.fcurves.new(data_path, index=axis, action_group=bone_name)
        curves.append(curve)

    return curves


def set_linear_keys(curve, frames, values):
    """Replace the curve's keys with one linear key per frame.

    Args:
        curve: The F-curve.
        frames: Frame numbers.
        values: One value per frame.
    """
    curve.keyframe_points.clear()
    curve.keyframe_points.add(len(frames))
    for key, frame, value in zip(curve.keyframe_points, frames, values):
        key.co = (frame, value)
        key.interpolation = "LINEAR"

    curve.update()


def scale_locations(action, scale_factor):
    """Multiply every location key and its handles by a factor.

    A key's co is (frame, value), so co.y is the value.

    Args:
        action: The action.
        scale_factor: Scale factor.
    """
    for curve in action.fcurves:
        if not curve.data_path.endswith(".location"):
            continue

        for key in curve.keyframe_points:
            key.co.y *= scale_factor
            key.handle_left.y *= scale_factor
            key.handle_right.y *= scale_factor

        curve.update()


def strip_horizontal_root_motion(action, armature, hips_bone, first_frame, last_frame):
    """Subtract the Hips' straight-line horizontal drift from the first to the last frame.

    Works in armature space (Z up after applying transforms). For a bone with no
    parent, its offset from the rest head is rest_rotation @ location, so we convert
    to offsets, edit X/Y, and convert back.

    Args:
        action: The animation's action, already on the mesh's scale.
        armature: The mesh armature.
        hips_bone: The hips bone's name.
        first_frame: First frame of the action.
        last_frame: Last frame of the action.

    Returns:
        (x, y): the removed drift in metres.

    Raises:
        RuntimeError: The armature has no bone with that name.
    """
    if hips_bone not in armature.data.bones:
        top_bones = ", ".join(bone.name for bone in armature.data.bones if bone.parent is None)
        raise RuntimeError("No bone named '%s'. Set Hips_Bone in config.ini. Top bones in this character: %s" % (hips_bone, top_bones))

    rest_rotation = armature.data.bones[hips_bone].matrix_local.to_3x3()
    offset_to_location = rest_rotation.inverted()
    curves = location_curves(action, hips_bone)

    frames = list(range(int(first_frame), int(last_frame) + 1))
    offsets = []
    for frame in frames:
        location = Vector([curve.evaluate(frame) for curve in curves])
        offsets.append(rest_rotation @ location)

    start, end = offsets[0], offsets[-1]
    drift = Vector((end.x - start.x, end.y - start.y, 0.0))
    span = max(frames[-1] - frames[0], 1)

    new_locations = []
    for frame, offset in zip(frames, offsets):
        progress = (frame - frames[0]) / span
        new_locations.append(offset_to_location @ (offset - drift * progress))

    for axis, curve in enumerate(curves):
        set_linear_keys(curve, frames, [location[axis] for location in new_locations])

    return drift.x, drift.y


def import_animation_action(animation_fbx, rest_heads, scale_factor):
    """Import an animation FBX and keep only its action, with location keys scaled to match the mesh.

    Args:
        animation_fbx: Animation FBX file path.
        rest_heads: {bone name: rest position} of the mesh armature.
        scale_factor: The mesh's scale factor.

    Returns:
        (action, rest deviation): the deviation is the largest distance in metres
        between an animation bone's rest position and the mesh's.

    Raises:
        RuntimeError: The FBX has no armature, the armature has no action,
            or the animation's bone names differ from the mesh's.
    """
    print("[anim] importing %s" % os.path.basename(animation_fbx))
    objects, actions = import_fbx(animation_fbx)

    animation_armature = next((obj for obj in objects if obj.type == "ARMATURE"), None)
    if animation_armature is None:
        raise RuntimeError("%s: no armature" % make_output_name(animation_fbx))

    animation_data = animation_armature.animation_data
    action = animation_data.action if animation_data else None
    if action is None:
        raise RuntimeError("%s: armature has no action" % make_output_name(animation_fbx))

    bone_names = {bone.name for bone in animation_armature.data.bones}
    if bone_names != set(rest_heads):
        raise RuntimeError("%s: bone names differ from the mesh (%s)" % (
            make_output_name(animation_fbx), bone_names ^ set(rest_heads)))

    # Turn and scale the animation bones like the mesh armature before comparing.
    turn = turn_and_scale(scale_factor)
    rest_deviation = 0.0
    for bone in animation_armature.data.bones:
        head = turn @ (animation_armature.matrix_world @ bone.matrix_local).translation
        rest_deviation = max(rest_deviation, (head - rest_heads[bone.name]).length)

    # The animation armature is in centimetres (object scale 0.01); ours is in metres x scale_factor.
    location_factor = animation_armature.matrix_world.to_scale().x * scale_factor

    for obj in objects:
        bpy.data.objects.remove(obj, do_unlink=True)
    for other in actions:
        if other != action:
            bpy.data.actions.remove(other)

    scale_locations(action, location_factor)
    return action, rest_deviation


def export_action(armature, action, name, first_frame, last_frame, glb_path):
    """Export the armature with this one action, then take the action off and delete it.

    Args:
        armature: The mesh armature.
        action: The animation's action.
        name: Animation name. The engine names the animation after the .glb file.
        first_frame: First frame of the action.
        last_frame: Last frame of the action.
        glb_path: .glb file path to write.
    """
    action.name = name
    reset_pose(armature)
    armature.animation_data_create()
    armature.animation_data.action = action

    # Blender 4.4+ actions have slots: the armature must use the action's first one.
    if hasattr(armature.animation_data, "action_slot") and len(getattr(action, "slots", [])):
        armature.animation_data.action_slot = action.slots[0]

    bpy.context.scene.frame_start = int(first_frame)
    bpy.context.scene.frame_end = int(last_frame)

    select_only([armature], armature)
    export_glb(glb_path, animations=True)

    armature.animation_data.action = None
    bpy.data.actions.remove(action)


def build_animations(args, armature, scale_factor, animation_fbxs, stale_fbx_names, mesh_changed):
    """Export each stale animation FBX on the mesh armature and print the [summary] lines.

    Args:
        args: Parsed arguments (output, keep_root_motion, hips_bone).
        armature: The mesh armature.
        scale_factor: The mesh's scale factor.
        animation_fbxs: Animation FBX file paths.
        stale_fbx_names: File names of the stale FBXs, from find_fbxs().
        mesh_changed: True to export every animation, stale or not.

    Returns:
        (exported, skipped) animation counts.
    """
    rest_heads = {}
    for bone in armature.data.bones:
        rest_heads[bone.name] = (armature.matrix_world @ bone.matrix_local).translation.copy()

    scene = bpy.context.scene
    fps = scene.render.fps / scene.render.fps_base
    summary_lines = []
    skipped = 0

    for animation_fbx in animation_fbxs:
        name = make_output_name(animation_fbx)

        # A changed mesh changes the scale, so every animation is exported again.
        if os.path.basename(animation_fbx) not in stale_fbx_names and not mesh_changed:
            print("[skip] %s.glb" % name)
            skipped += 1
            continue

        action, rest_deviation = import_animation_action(animation_fbx, rest_heads, scale_factor)
        first_frame, last_frame = action.frame_range
        frames = frame_count(action)
        seconds = (last_frame - first_frame) / fps

        keep_root_motion = name_matches(name, args.keep_root_motion)
        removed = (0.0, 0.0)
        if not keep_root_motion:
            removed = strip_horizontal_root_motion(action, armature, args.hips_bone, first_frame, last_frame)
        speed = Vector(removed).length / seconds if seconds > 0 else 0.0

        glb_path = os.path.join(args.output, name + ".glb")
        export_action(armature, action, name, first_frame, last_frame, glb_path)

        if keep_root_motion:
            root_motion = "root motion kept"
            summary_root_motion = "kept (one-shot)"
        else:
            root_motion = "removed drift (%.2f, %.2f) m = %.2f m/s" % (removed[0], removed[1], speed)
            summary_root_motion = "%5.2f m/s  (%+.2f, %+.2f)" % (speed, removed[0], removed[1])

        print("[anim] wrote %s  %d frames %.2fs  %s  restdev %.4fm" % (
            glb_path, frames, seconds, root_motion, rest_deviation))
        summary_lines.append("[summary] %-32s %4d %6.2f  %s" % (name, frames, seconds, summary_root_motion))

    print("\n[summary] animation, frames, seconds, root-motion speed removed (m/s), direction (Blender +X right / +Y forward)")
    for line in summary_lines:
        print(line)

    return len(summary_lines), skipped


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    """Convert the character and print the [result] line.

    Raises:
        RuntimeError: The folder has no FBXs, or there isn't exactly one mesh FBX.
    """
    args = parse_args()

    # Stop before importing anything when every .glb is up to date because it's slow part.
    # Now an empty png folder doesn't stop, i.e. loading the mesh writes its PNGs again.
    fbx_names, stale_fbx_names = find_fbxs(args.input, args.output)
    png_folder = os.path.join(args.output, "png")
    png_folder_has_files = os.path.isdir(png_folder) and any(os.path.isfile(os.path.join(png_folder, name)) for name in os.listdir(png_folder))
    if not stale_fbx_names and png_folder_has_files:
        for fbx_name in fbx_names:
            print("[skip] %s.glb" % make_output_name(fbx_name))
        print("[result] exported 0 skipped %d" % len(fbx_names))
        return

    fbx_paths = [os.path.join(args.input, fbx_name) for fbx_name in fbx_names]
    mesh_fbxs, animation_fbxs = find_mesh_and_animations(fbx_paths)
    if len(mesh_fbxs) != 1:
        if mesh_fbxs:
            mesh_names = ", ".join(os.path.basename(path) for path in mesh_fbxs)
            message = "%d mesh FBXs, need exactly one: %s" % (len(mesh_fbxs), mesh_names)
        else:
            message = "No mesh FBX. FBXs found: %s" % ", ".join(fbx_names)

        print("[error] " + message)
        raise RuntimeError(message)

    mesh_fbx = mesh_fbxs[0]

    # The mesh is loaded even when it isn't stale, because the animations are exported on its armature and its missing PNGs are written again.
    mesh_changed = os.path.basename(mesh_fbx) in stale_fbx_names
    exported = 0
    skipped = 0
    if mesh_changed:
        exported += 1
    else:
        print("[skip] %s.glb" % make_output_name(mesh_fbx))
        skipped += 1

    # Clear what find_mesh_and_animations() imported.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0

    armature, scale_factor = build_mesh(args, mesh_fbx, mesh_changed)

    # Mixamo animations are 30 fps; the FBX importer sets this too, but be explicit.
    scene.render.fps = 30
    scene.render.fps_base = 1.0

    animations_exported, animations_skipped = build_animations(args, armature, scale_factor, animation_fbxs, stale_fbx_names, mesh_changed)
    exported += animations_exported
    skipped += animations_skipped

    print("[result] exported %d skipped %d" % (exported, skipped))


if __name__ == "__main__":
    main()
