"""Run inside Blender to extract static mesh data from exchange formats."""

import json
from pathlib import Path
import sys

import bpy
import numpy as np


def extract(source, destination):
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    if source.suffix.lower() in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(source))
    elif source.suffix.lower() == ".obj":
        bpy.ops.wm.obj_import(filepath=str(source))
    else:
        bpy.ops.import_scene.fbx(filepath=str(source))

    textures = {}
    issues = set()

    def material_texture(material):
        key = material.as_pointer() if material else 0
        if key in textures:
            return textures[key]
        color = tuple(material.diffuse_color) if material else (0.8, 0.8, 0.8, 1.0)
        image = None
        if material and material.node_tree:
            shader = next((node for node in material.node_tree.nodes if node.type == "BSDF_PRINCIPLED"), None)
            if shader:
                base, alpha = shader.inputs["Base Color"], shader.inputs["Alpha"]
                color = (*base.default_value[:3], alpha.default_value)
                link = next(iter(base.links), None)
                if link and link.from_node.type == "TEX_IMAGE":
                    image = link.from_node.image
                elif link:
                    issues.add("Some materials use node graphs that SMOD cannot reproduce.")
        entry = {"color": color}
        if image:
            packed = image.packed_file
            path = Path(bpy.path.abspath(image.filepath, library=image.library))
            if packed or path.is_file():
                name = f"image-{len(textures)}"
                (destination / name).write_bytes(bytes(packed.data) if packed else path.read_bytes())
                entry["image"] = name
            else:
                issues.add(f"Missing base texture: {image.name}")
        textures[key] = entry
        return entry

    depsgraph = bpy.context.evaluated_depsgraph_get()
    parts = []
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH":
            continue
        if obj.animation_data or obj.find_armature() or obj.data.shape_keys:
            issues.add("Animated meshes are captured as static geometry at the current frame.")
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        try:
            mesh.calc_loop_triangles()
            transform = evaluated.matrix_world
            linear = transform.to_3x3()
            normal_transform = linear.inverted_safe().transposed()
            positions = np.asarray([tuple(transform @ v.co) for v in mesh.vertices], dtype=np.float32)
            uv = mesh.uv_layers.active
            groups = {}
            for triangle in mesh.loop_triangles:
                groups.setdefault(triangle.material_index, []).append(tuple(triangle.loops))
            collision = obj.name.upper().startswith("COLLISION_")
            for material_index, triangles in groups.items():
                loops = np.asarray(triangles, dtype=np.int32)
                # Swap Y/Z to convert Blender Z-up to GX Y-up. Reverse the
                # winding when the combined transform changes handedness.
                if linear.determinant() >= 0:
                    loops = loops[:, (0, 2, 1)]
                flat = loops.ravel()
                points = positions[[mesh.loops[int(i)].vertex_index for i in flat]][:, (0, 2, 1)]
                normals = np.asarray([tuple((normal_transform @ mesh.corner_normals[int(i)].vector).normalized())
                                      for i in flat], dtype=np.float32)[:, (0, 2, 1)]
                texcoords = np.asarray([(uv.data[int(i)].uv.x, 1 - uv.data[int(i)].uv.y)
                                        for i in flat], dtype=np.float32) if uv else np.zeros((len(flat), 2), np.float32)
                filename = f"mesh-{len(parts)}.npy"
                np.save(destination / filename, np.column_stack((points, normals, texcoords)))
                material = mesh.materials[material_index] if material_index < len(mesh.materials) else None
                parts.append({"file": filename, "collision": collision,
                              "material": material_texture(material) if not collision else {}})
        finally:
            evaluated.to_mesh_clear()
    (destination / "model.json").write_text(json.dumps({"parts": parts, "issues": sorted(issues)}), encoding="utf-8")


if __name__ == "__main__":
    source_file, output_directory = map(Path, sys.argv[sys.argv.index("--") + 1:])
    extract(source_file, output_directory)
