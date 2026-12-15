"""The still picture of the portal base, for the scanner: the base as in the hero view, with its ring at rest.

It is drawn once per base and stage, in software (flat colours, no texture, the faces sorted far to near), and kept: the
scanner shows it without spinning, to keep the frame rate. Drawing it takes long enough to be seen, so `main` has it
made (`prepare`) as soon as there is a base to show, not when it is first scanned. The model is the one the 3D view draws
(portal_base_shape.py), with the same light from the star.
"""

from __future__ import annotations
import numpy as np
import pygame

from universe.artifacts.settlements.portal_base_solid import (
    MEDIUM_RING_WIDTH, MOUTH_DEPTH, REFERENCE_RADIUS, dock_shaft_start, medium_centre_z,
)
from .portal_base_grand import make_base_model

# The camera of the picture, in radii of the base (the hero view), and what it looks at.
VIEW_FROM = (1.1, -0.7, -3.2)
VIEW_AT = (0.0, 0.0, -0.1)
MARGIN = 0.08  # of the picture's size, round the base
DRAWN_SIZE = 512  # pixels a side it is drawn at, then scaled to where it is shown
PARTS = ('spinning_hull', 'hub', 'medium_hub', 'large_hub', 'walls', 'sides', 'side_plating', 'spokes', 'medium_hull',
         'medium_walls',
         'medium_panes', 'medium_sides', 'medium_side_plating', 'medium_spokes', 'large_hull', 'large_walls',
         'large_sides', 'large_side_plating', 'large_spokes', 'large_panes', 'fixed_hull', 'pylon', 'pylon_ends',
         'plain_plating', 'hangar',
         'interior', 'doors', 'bridges')
# The colour of each part's material, as a share of the light on it (the picture has no texture): the plating is
# reddish gunmetal (the textures' STEEL), the docking place is darker.
MATERIAL = {
    'spinning_hull': (0.47, 0.19, 0.20), 'sides': (0.47, 0.19, 0.20), 'spokes': (0.47, 0.19, 0.20),
    'fixed_hull': (0.47, 0.19, 0.20), 'hangar': (0.42, 0.18, 0.19), 'interior': (0.36, 0.31, 0.32),
    'doors': (0.36, 0.31, 0.32), 'medium_hull': (0.47, 0.19, 0.20), 'medium_sides': (0.47, 0.19, 0.20),
    'medium_spokes': (0.47, 0.19, 0.20), 'walls': (0.40, 0.17, 0.18), 'medium_walls': (0.40, 0.17, 0.18),
    'side_plating': (0.40, 0.17, 0.18), 'medium_side_plating': (0.40, 0.17, 0.18),
    'medium_panes': (0.12, 0.14, 0.2), 'large_hull': (0.47, 0.19, 0.20), 'large_walls': (0.40, 0.17, 0.18),
    'large_sides': (0.47, 0.19, 0.20), 'large_side_plating': (0.40, 0.17, 0.18), 'large_spokes': (0.47, 0.19, 0.20),
    'large_panes': (0.12, 0.14, 0.2), 'pylon': (0.47, 0.19, 0.20), 'pylon_ends': (0.47, 0.19, 0.20),
    'plain_plating': (0.40, 0.17, 0.18), 'hub': (0.52, 0.26, 0.19),
    'medium_hub': (0.52, 0.26, 0.19), 'large_hub': (0.52, 0.26, 0.19), 'bridges': (0.89, 0.44, 0.11),
}


class PortalBaseHero:
    """Makes and keeps the pictures of the bases."""

    _drawn: dict[tuple[int, int], pygame.Surface] = {}  # the base grows: its picture follows its stage
    _scaled: dict[tuple[int, int, int], pygame.Surface] = {}

    @staticmethod
    def prepare(base) -> bool:
        """Draws the picture of `base` (None: a system without one) if it is not made yet; whether it did."""
        if base is None or (base.seed, base.stage) in PortalBaseHero._drawn:
            return False
        PortalBaseHero._drawn[(base.seed, base.stage)] = PortalBaseHero._draw(base, DRAWN_SIZE)
        return True

    @staticmethod
    def picture(base, size: int) -> pygame.Surface:
        """The picture of `base` in a `size` x `size` square, transparent where there is no base."""
        key = (base.seed, base.stage, size)
        if key not in PortalBaseHero._scaled:
            PortalBaseHero.prepare(base)
            drawn = PortalBaseHero._drawn[(base.seed, base.stage)]
            PortalBaseHero._scaled[key] = pygame.transform.smoothscale(drawn, (size, size))
        return PortalBaseHero._scaled[key]

    @staticmethod
    def _draw(base, size: int) -> pygame.Surface:
        star_colour = base.stellar_system.star.color
        tint = tuple(int(255 * (0.7 + 0.3 * channel / 255.0)) for channel in star_colour)  # as PortalBaseGl
        model = make_base_model(base, tint)
        radius = model.radius  # of the largest ring
        eye = np.array(VIEW_FROM) * radius
        look_at = np.array(VIEW_AT) * radius
        if base.stage == 5:  # from the docking shaft to the second large ring: look at the middle of them
            look_at[2] = (model.back_z + dock_shaft_start(base.ring_radius)) / 2.0
        elif base.stage == 4:  # from the first middle ring to the large one: look at the middle of them
            front = medium_centre_z(base.ring_radius, 0) - MEDIUM_RING_WIDTH / 2.0
            look_at[2] = (model.back_z + front) / 2.0
        elif model.medium:  # the medium ring is far behind: look at the middle of the whole
            look_at[2] = (model.back_z - MOUTH_DEPTH * base.ring_radius / REFERENCE_RADIUS) / 2.0
        forward = look_at - eye
        forward /= np.linalg.norm(forward)
        up = np.array([0.0, 1.0, 0.0])
        right = np.cross(up, forward)
        right /= np.linalg.norm(right)
        up = np.cross(forward, right)

        triangles, colours = [], []
        for name in PARTS:
            mesh = getattr(model, name)
            if len(mesh.positions) == 0:
                continue
            triangles.append(mesh.positions.reshape(-1, 3, 3))
            light = mesh.colours.reshape(-1, 3, 3)[:, 0, :].astype(np.float64) / 255.0  # one for each triangle
            colours.append(light * np.array(MATERIAL[name]) * 255.0)
        points = np.concatenate(triangles).astype(np.float64)
        colours = np.concatenate(colours)
        relative = points - eye
        screen = np.stack([relative @ right, relative @ up], axis=-1)  # (n, 3, 2)
        depth = (relative @ forward).mean(axis=1)
        order = np.argsort(-depth)  # far to near: the near faces are drawn last

        low = screen.reshape(-1, 2).min(axis=0)
        high = screen.reshape(-1, 2).max(axis=0)
        scale = size * (1.0 - 2.0 * MARGIN) / max(float((high - low).max()), 1e-9)
        centre = (low + high) / 2.0
        pixels = (screen - centre) * scale + size / 2.0
        pixels[..., 1] = size - pixels[..., 1]  # the picture's rows go down

        surface = pygame.Surface((size, size), pygame.SRCALPHA)
        surface.fill((0, 0, 0, 0))
        for index in order:
            colour = (int(colours[index, 0]), int(colours[index, 1]), int(colours[index, 2]), 255)
            pygame.draw.polygon(surface, colour, [(float(x), float(y)) for x, y in pixels[index]])
        return surface
