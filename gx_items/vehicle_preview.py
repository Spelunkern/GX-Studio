"""Draw the race's mounted character and a numbered map of the idle skeleton."""

from dataclasses import dataclass, replace
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw

from .appmessage import appmessage
from .equipment_models import DEATH, ELF, HUMAN, VILE, armor_choice, table_rows
from .model_render import BACKGROUND, camera_axes, fit_frame, model_buffers, read_animation

BODIES = {"Human": HUMAN, "Elf": ELF, "Vail": VILE, "DeathEater": DEATH}
SEAT_COLORS = ("#45dbf6", "#ffca67")


@dataclass(frozen=True)
class VehicleOverlay:
    race: str
    model: int
    rider: int = -1
    passenger: int = -1
    show_bones: bool = False
    focus: int = -1


@lru_cache(maxsize=16)
def rider_surfaces(renderer, race, board, female):
    body = BODIES[race]
    prefix = body.archetype(female)
    folder = f"Character/{body.race}"
    pose = f"{folder}/ANI/{prefix}_097_veh_br.ANI"
    if not board or renderer.assets.resolve(pose) is None:
        pose = f"{folder}/ANI/{prefix}_021_veh_br.ANI"
    if renderer.assets.resolve(pose) is None:
        raise FileNotFoundError(appmessage("missing_rider_animation_0", f'{pose}'))
    parts = []
    for name in ("upper", "lower", "hand", "foot", "face", "hair"):
        file = f"{folder}/{prefix}_{name}.MLT"
        rows = table_rows(renderer.assets.read(file), "armor")
        row = next((row for row in rows[:2 if name in ("face", "hair") else 1] if row), None)
        if row:
            mesh, texture, cutout, _ = row
            part = armor_choice(mesh, texture, cutout, folder, pose)
            if part and renderer.assets.resolve(part.surfaces[0].mesh):
                parts.append(renderer.prepare(part.surfaces[0]))
    if not parts:
        raise ValueError(appmessage("no_rider_meshes_found_for_0", f'{race}'))
    return tuple(parts)


@lru_cache(maxsize=16)
def vehicle_skeleton(renderer, pose):
    if not pose or renderer.assets.resolve(pose) is None:
        return None, ()
    clip = read_animation(renderer.assets.read(pose))
    return clip.pose(clip.start), tuple(bone[0] for bone in clip.bones)


@lru_cache(maxsize=4)
def vehicle_base(renderer, choice, width, height, turn, overlay, zoom, show_effects):
    surfaces = [renderer.prepare(spec) for spec in choice.surfaces]
    bones, parents = vehicle_skeleton(renderer, choice.surfaces[0].pose)
    points = bones[:, 3, :3] if bones is not None else np.empty((0, 3), dtype=np.float32)
    problems = []
    seats = tuple((index, color, female) for index, color, female in
                  zip((overlay.rider, overlay.passenger), SEAT_COLORS, (False, True)) if index >= 0)
    if not len(points):
        problems.append(appmessage("vehicle_preview_a_mount_idle_ani_is_required_to_map_and"))
    for index, _, female in seats:
        if index >= len(points):
            problems.append(appmessage("vehicle_preview_seat_bone_0_is_outside_the_idle_skeleton", index))
            continue
        try:
            rider = rider_surfaces(renderer.effects, overlay.race, overlay.model in (6, 9, 11), female)
        except (OSError, ValueError) as error:
            problems.append(str(error))
            continue
        surfaces.extend(replace(part, positions=part.positions + points[index]) for part in rider)
    positions = np.concatenate([part.positions for part in surfaces])
    frame = fit_frame(positions, "mount", width, height)
    axes = camera_axes("mount", turn, frame.extent)
    if zoom > 1 and 0 <= overlay.focus < len(points):
        focused = points[overlay.focus] - frame.center
        frame = replace(frame, center=frame.center + (focused @ axes[:, :2]) @ axes[:, :2].T)
    frame = replace(frame, focal=frame.focal * zoom)
    canvas, depth = model_buffers(surfaces, frame, "mount", width, height, axes,
                                  background=(108, 108, 110) if show_effects else BACKGROUND)
    return canvas, depth, frame, axes, points, parents, tuple((index, color) for index, color, _ in seats), tuple(problems)


def draw_vehicle_bones(raw, width, height, frame, axes, points, parents, seats, show_bones, focus):
    if not len(points) or not (show_bones or seats or focus >= 0):
        return raw
    coordinates = (points - frame.center) @ axes
    depth = frame.distance - coordinates[:, 2]
    valid = np.isfinite(coordinates).all(axis=1) & (depth > .01)
    pixels = coordinates[:, :2] * (frame.focal / np.maximum(depth[:, None], .01))
    pixels[:, 0] += width * .5
    pixels[:, 1] = height * .5 - pixels[:, 1]
    pixels = np.clip(pixels, -32768, 32768)
    image = Image.frombytes("RGB", (width, height), raw)
    pen = ImageDraw.Draw(image)
    if show_bones:
        for index, parent in enumerate(parents):
            if 0 <= parent < len(points) and valid[index] and valid[parent]:
                pen.line((*pixels[parent], *pixels[index]), fill="#668fb2")
        for index, (x, y) in enumerate(pixels):
            if valid[index]:
                pen.ellipse((x-2, y-2, x+2, y+2), fill="#193b57")
                pen.text((x+3, y-3), str(index), fill="white", stroke_width=1, stroke_fill="#203447")
    for index, color in seats:
        if index < len(points) and valid[index]:
            x, y = pixels[index]
            pen.ellipse((x-4, y-4, x+4, y+4), outline=color, width=2)
            pen.text((x+5, y-5), str(index), fill=color, stroke_width=1, stroke_fill="#203447")
    if 0 <= focus < len(points) and valid[focus]:
        x, y = pixels[focus]
        pen.ellipse((x-7, y-7, x+7, y+7), outline="#9ef17a", width=2)
        pen.text((x+8, y-13), str(focus), fill="#9ef17a", stroke_width=1, stroke_fill="#203447")
    return image.tobytes()
