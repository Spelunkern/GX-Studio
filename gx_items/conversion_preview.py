"""Model converter previews with an optional native GX character for scale."""

from dataclasses import dataclass, replace
from functools import lru_cache

import numpy as np

from .asset_models import AssetRenderer, Scene
from .equipment_models import HUMAN, ModelAssets, armor_choice, armor_pose, table_rows
from .model_render import PreviewRenderer, fit_frame, render_surfaces


@dataclass(eq=False, frozen=True, slots=True)
class ConversionScene(Scene):
    scale: float = 1
    client_data: object = None


@lru_cache(maxsize=2)
def reference_character(client_data):
    assets = ModelAssets(client_data)
    folder = f"Character/{HUMAN.race}"
    prefix = HUMAN.archetype(False)
    pose = f"{folder}/{armor_pose(prefix)}"
    renderer = PreviewRenderer(assets)
    surfaces = []
    for part in ("upper", "lower", "hand", "foot", "face", "hair"):
        table = f"{folder}/{prefix}_{part}.MLT"
        rows = table_rows(assets.read(table), "armor")
        if not rows or rows[0] is None:
            raise ValueError(f"Missing default Human Fighter model in {table}.")
        mesh, texture, cutout, _ = rows[0]
        choice = armor_choice(mesh, texture, cutout, folder, pose, table)
        surfaces.append(renderer.prepare(choice.surfaces[0]))
    return tuple(surfaces)


class ConversionRenderer(AssetRenderer):
    def render_effects(self, scene, kind, width, height, turn, playing, paused_at, zoom, elapsed):
        surfaces, frame = self.composition(scene, kind, width, height)
        image = render_surfaces(surfaces, frame, kind, width, height, turn)
        return image.tobytes(), (), False

    @lru_cache(maxsize=2)
    def composition(self, scene, kind, width, height):
        surfaces = self.static_world(scene)
        if scene.scale != 1:
            surfaces = tuple(replace(surface, positions=surface.positions * scene.scale) for surface in surfaces)
        coordinates = np.concatenate([surface.positions for surface in surfaces])
        if scene.client_data is not None:
            human = reference_character(scene.client_data)
            human_points = np.concatenate([surface.positions for surface in human])
            low, high = human_points.min(axis=0), human_points.max(axis=0)
            # Place both on the same ground plane. The character keeps the
            # original mesh scale, matching GX's middle height setting (1.0).
            offset = np.array((coordinates[:, 0].max() - low[0] + .35,
                               coordinates[:, 1].min() - low[1],
                               (coordinates[:, 2].min() + coordinates[:, 2].max() - low[2] - high[2]) / 2),
                              dtype=np.float32)
            surfaces += tuple(replace(surface, positions=surface.positions + offset) for surface in human)
            coordinates = np.concatenate((coordinates, human_points + offset))
        frame = fit_frame(coordinates, kind, width, height)
        return surfaces, frame
