"""Generate the textures of the portal base: common/resources/textures/portal_base_*.png.

Run from the project root:  python tools/generate_portal_base_texture.py
(`... rings` makes only the textures of the rings' floors, ceilings and sides and the marks sheet, and `... bridges`
only those of the fifth size's bridges, so that the others are left as they are.)

Five files, all at 32 pixels per metre (presentation/scene/artificial/portal_base_shape.py maps them in metres, so a
bigger base shows more of the same plating, not bigger plating):
    portal_base_hull.png            1024 x 1024, a tile of 32 m that repeats: dark armour plating
    portal_base_hull_glow.png       the same tile, black except what shines (windows, gun port slits, lamps)
    portal_base_interior.png        512 x 512, a tile of 16 m that repeats: the walls of the docking place
    portal_base_interior_glow.png   the same tile, only the lamps
    portal_base_wall.png            1024 x 1024, a tile of 32 m: the floor of the rings and the small one's ceiling,
    portal_base_wall_glow.png       dark plating with a few beacons
    portal_base_levels.png          2048 x 1024, a tile of 64 x 32 m: the sides of the small and the middle rings, rows
    portal_base_levels_glow.png     of long thin windows for the levels (12 rows of 2 m), few lit, and the shielding
                                    band
    portal_base_levels_large.png    the same for the large ring, with some big windows lit in green
    portal_base_levels_large_glow.png
    portal_base_pylon_end.png       512 x 512, the end of the pylon: plain plating and the flag of Those-Who-Share
    portal_base_hub.png             1536 x 1536, a tile of 48 m: the ends of the hubs, bronze plates and a few lamps
    portal_base_hub_glow.png
    portal_base_pylon.png           1536 x 1536, 80 m along the pylon of the docking shaft by its 8 faces of 10 m:
                                    reddish
    portal_base_pylon_glow.png      plating, black bands and vents, small windows (some lit, dim white), no stripes
    portal_base_door.png            512 x 512, with transparency: the circular pressure door of the fourth size
    portal_base_ceiling.png         256 x 256, a cell of 8 m: the transparent sections of the medium ring's ceiling
    portal_base_ceiling_glow.png
    portal_base_bridge.png          1024 x 1024, 40 m along a bridge of the fifth size by its 4 faces of 10 m: bright
    portal_base_bridge_glow.png     orange plating with white trim, a few windows on its two sides
    portal_base_marks.png           1024 x 2304, with transparency: the sector numbers (A1 to A8, B1 to B6, C1 to
                                    C8, E1 to E8), the hazard stripes, the guide chevron (rectangles below, they
                                    must match presentation/scene/artificial/portal_base_shape.py)

The hull is armour for a station that guards a portal: gunmetal plates, riveted, with hazard stripes, a red line, gun
ports that glow red, sealed hatches and rows of lit windows. The glow is a separate texture because the light on the
station is the star's alone (a face turned away from it is dark), and the windows must shine all the same. Both tiles
are made on a torus (the noise wraps) so that they have no seams.
"""

from __future__ import annotations
import math
import os
import sys

import numpy as np
import pygame

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
TEXTURES = os.path.join(ROOT, 'common', 'resources', 'textures')
FONT = os.path.join(ROOT, 'common', 'resources', 'fonts', 'Orbitron.ttf')
EMBLEM = os.path.join(ROOT, 'common', 'resources', 'textures', 'PoliticalEntity.ThoseWhoShare.png')

HULL_SIZE = 1024
INTERIOR_SIZE = 512
# The hangar's atlas (2048 x 1024, 20 pixels per metre of its faces) and the spoke's tile (256 pixels, 8 m): the
# rectangles must match presentation/scene/artificial/portal_base_shape.py.
HANGAR_SIZE = (2048, 1024)
LEFT_SIDE = (0, 0, 880, 200)
RIGHT_SIDE = (0, 208, 880, 200)
TOP = (896, 0, 240, 880)
BOTTOM = (1152, 0, 240, 880)
CHAMFER = (1408, 0, 32, 880)  # a cut corner: across it is the 1.4 m between the two faces it joins
SPOKE_SIZE = 256
FREE_LIGHTS_FROM = 480  # on the sides, the first column of lights: the flag and the stencil are left of it
EMBLEM_SIZE = (96, 90)  # the emblem on the flag, in pixels
MARKS_SIZE = (1024, 2304)

# Rectangles (x, y, w, h) of portal_base_marks.png; they must match presentation/scene/artificial/portal_base_shape.py.
# The sector numbers of each ring, by its letter: A1 to A4 for the small ring, B1 to B6 and C1 to C6 for the middle
# ones; from the fourth size the middle rings are A (six numbers) and B, and the large ring is C (eight numbers); from
# the fifth the two large rings are A and E (eight numbers each).
PLATES = {
    'A': [(0, 0, 256, 256), (256, 0, 256, 256), (512, 0, 256, 256), (768, 0, 256, 256), (0, 1280, 256, 256),
          (256, 1280, 256, 256), (0, 1536, 256, 256), (256, 1536, 256, 256)],
    'B': [(0, 512, 256, 256), (256, 512, 256, 256), (512, 512, 256, 256), (768, 512, 256, 256), (0, 768, 256, 256),
          (256, 768, 256, 256)],
    'C': [(512, 768, 256, 256), (768, 768, 256, 256), (0, 1024, 256, 256), (256, 1024, 256, 256),
          (512, 1024, 256, 256), (768, 1024, 256, 256), (512, 1280, 256, 256), (768, 1280, 256, 256)],
    'E': [(512, 1536, 256, 256), (768, 1536, 256, 256), (0, 1792, 256, 256), (256, 1792, 256, 256),
          (512, 1792, 256, 256), (768, 1792, 256, 256), (0, 2048, 256, 256), (256, 2048, 256, 256)],
}
STRIPES = (0, 272, 768, 64)
HUB_PANELS = {'hatch': (0, 344, 384, 160), 'vent': (384, 344, 384, 160)}  # 12 x 5 m, laid on the ends of the hubs
CHEVRON = (784, 272, 224, 224)

Colour = tuple[int, int, int]

STEEL: Colour = (120, 48, 50)  # reddish gunmetal: the colour of Those-Who-Share
BEAM: Colour = (56, 32, 34)
RED: Colour = (160, 20, 24)
HAZARD_YELLOW: Colour = (226, 180, 36)
HAZARD_BLACK: Colour = (24, 24, 26)
GLASS: Colour = (16, 22, 32)
WINDOW_WARM: Colour = (255, 214, 140)
WINDOW_COOL: Colour = (176, 220, 255)
WINDOW_GREEN: Colour = (110, 232, 150)
WINDOW_BLUE: Colour = (110, 160, 255)
GUN_PORT_RED: Colour = (255, 48, 36)
INTERIOR_PANEL: Colour = (92, 80, 84)
LAMP: Colour = (205, 208, 204)


# region Helpers
def periodic_noise(rng: np.random.Generator, size: int, cells: int) -> np.ndarray:
    """Smooth random values 0..1 as a (size, size) array that repeats at its edges."""
    grid = rng.random((cells, cells)).astype(np.float32)
    position = np.arange(size) * cells / size
    low = np.floor(position).astype(int) % cells
    high = (low + 1) % cells
    fraction = position - np.floor(position)
    fraction = fraction * fraction * (3.0 - 2.0 * fraction)
    rows = grid[low, :] * (1.0 - fraction)[:, None] + grid[high, :] * fraction[:, None]
    return rows[:, low] * (1.0 - fraction)[None, :] + rows[:, high] * fraction[None, :]


def fbm(rng: np.random.Generator, size: int, cells: int, octaves: int) -> np.ndarray:
    """Several periodic noises, each twice as fine and half as strong as the one before, normalised to 0..1."""
    total = np.zeros((size, size), np.float32)
    strength, norm = 1.0, 0.0
    for octave in range(octaves):
        total += strength * periodic_noise(rng, size, cells * 2 ** octave)
        norm += strength
        strength *= 0.5
    return total / norm


def to_surface(rgb: np.ndarray) -> pygame.Surface:
    return pygame.surfarray.make_surface(np.clip(rgb, 0, 255).astype(np.uint8).swapaxes(0, 1))


def to_array(surface: pygame.Surface) -> np.ndarray:
    return pygame.surfarray.array3d(surface).swapaxes(0, 1).astype(np.float32)


def with_halo(glow: np.ndarray, strength: float = 1.0) -> np.ndarray:
    """The glow with a soft halo round what shines, from two blurs of it at different sizes."""
    height, width = glow.shape[:2]
    surface = to_surface(glow)
    halo = np.zeros_like(glow)
    for divisor, gain in ((8, 4.0), (32, 12.0)):
        small = pygame.transform.smoothscale(surface, (width // divisor, height // divisor))
        halo += to_array(pygame.transform.smoothscale(small, (width, height))) * gain
    return np.clip(glow + 0.5 * strength * halo, 0, 255)


def panels(colour: np.ndarray, rng: np.random.Generator, width: int, height: int, groove: float) -> None:
    """Panels of width x height pixels: each a little lighter or darker, with a dark groove and a light edge."""
    size = colour.shape[0]
    y, x = np.mgrid[0:size, 0:size]
    tone = rng.normal(1.0, 0.045, (size // height, size // width)).astype(np.float32)
    colour *= tone[y // height, x // width][..., None]
    px, py = x % width, y % height
    is_groove = (px < 2) | (py < 2)
    is_edge = ((px == 2) | (py == 2)) & ~is_groove
    colour[is_groove] *= groove
    colour[is_edge] *= 1.15
    for corner_x, corner_y in ((7, 7), (width - 7, 7), (7, height - 7), (width - 7, height - 7)):
        distance = np.hypot(px - corner_x, py - corner_y)
        colour[distance < 2.6] *= 1.4
        colour[(distance >= 2.6) & (distance < 3.6)] *= 0.7
# endregion


# region Hull
def make_hull(rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """The armour tile and its glow."""
    size = HULL_SIZE
    y, x = np.mgrid[0:size, 0:size]
    colour = np.empty((size, size, 3), np.float32)
    colour[:] = STEEL
    panels(colour, rng, 128, 64, 0.5)

    beam = ((x % 512) < 10) | ((y % 512) < 10)  # a frame of heavier beams every 16 m
    colour[beam] = BEAM
    colour[beam & (((x % 512) == 10) | ((y % 512) == 10))] *= 1.6
    colour[84:148] *= 0.78  # the recess of the windows

    stripe = ((x + y) // 16) % 2 == 0  # diagonal hazard stripes, 1 m high, a red line over and under them
    band = (y >= 224) & (y < 256)
    colour[band & stripe] = HAZARD_YELLOW
    colour[band & ~stripe] = HAZARD_BLACK
    colour[((y >= 216) & (y < 221)) | ((y >= 259) & (y < 264))] = RED

    surface = to_surface(colour)
    glow = pygame.Surface((size, size))
    gun_ports(surface, glow)
    silo_cover(surface, 512, 624)
    hatches(surface, glow)
    lamps_row(surface, glow, 480, 128)
    lamps_row(surface, glow, 728, 64)

    font = pygame.font.Font(FONT, 26)
    for left in (40, 552):
        surface.blit(font.render('KEEP CLEAR', True, (170, 172, 178)), (left, 276))

    diffuse = to_array(surface)
    wear = fbm(rng, size, 6, 5)
    diffuse *= (0.80 + 0.32 * wear)[..., None]
    diffuse *= (1.0 + rng.normal(0.0, 0.015, (size, size)))[..., None].astype(np.float32)
    pits = rng.integers(0, size, (1600, 2))
    diffuse[pits[:, 0], pits[:, 1]] *= 0.5
    diffuse[(pits[:, 0] + 1) % size, pits[:, 1]] *= 1.25
    return np.clip(diffuse, 0, 255), with_halo(to_array(glow))


def make_wall(rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """The floor and the ceiling of the rings (their outer and inner walls): dark plating with heavier beams every
    16 m and almost no light: a red beacon in the middle of a small ring's width (7.5 m from the tile's top) and in
    the middle of a medium ring's (22.5 m), and a white one there, for the ships that approach."""
    size = HULL_SIZE
    y, x = np.mgrid[0:size, 0:size]
    colour = np.empty((size, size, 3), np.float32)
    colour[:] = STEEL
    colour *= 0.78
    panels(colour, rng, 128, 64, 0.55)
    beam = ((x % 512) < 8) | ((y % 512) < 8)
    colour[beam] = BEAM
    surface = to_surface(colour)
    glow = pygame.Surface((size, size))
    glow.fill((0, 0, 0))
    for left, top, lamp in ((256, 240, (255, 54, 40)), (768, 240, (255, 54, 40)), (512, 720, (236, 244, 255)),
                            (0, 720, (255, 54, 40))):
        pygame.draw.circle(surface, (50, 20, 20), (left, top), 7)
        pygame.draw.circle(glow, lamp, (left, top), 4)
    diffuse = np.clip(weather(to_array(surface), rng), 0, 255)
    return diffuse, with_halo(to_array(glow), 0.7)


def make_levels(rng: np.random.Generator, big: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """The sides of the rings, where the levels of the buildings show. A tile of 64 m by 32 m: its first 24 m (from the
    ring's inner edge) are twelve rows of 2 m (the shape stretches them to the height of a level, about 2.5 m, and uses
    an even number of them between its margins). Each row has places for long thin windows 4 m wide (two merged), a
    band of glass of four panes, of which only about a third have one. With `big` (the large ring's texture, and only
    that) a window may be big instead, lit in green or blue (in turn): two rows tall and up to 12 m wide, or one row
    tall and up to 20 m wide. Some windows are lit, few of them, more in some blocks of the wall (a building) than in
    others, and dimly: the glow is added to the light of the star, and a face full of bright windows is not what is
    wanted.
    Columns of the structure every 8 m. The 8 m beyond are the shielding, which each ring uses as it is (stretched
    if it is thicker, as a large ring's, never wrapped round): plating with a hazard band at the floor's edge and a few
    red lamps. The shape shifts and mirrors each tile at random."""
    width, height = 2 * HULL_SIZE, HULL_SIZE
    row, rows, cell, bands = 64, 12, 128, width // 128
    halves = []
    for _ in range(2):
        half = np.empty((HULL_SIZE, HULL_SIZE, 3), np.float32)
        half[:] = STEEL
        panels(half, rng, 128, 64, 0.5)
        halves.append(half)
    colour = np.concatenate(halves, axis=1)
    colour[:row * rows] *= 0.86
    surface = to_surface(colour)
    glow = pygame.Surface((width, height))
    glow.fill((0, 0, 0))
    frame = (30, 20, 22)
    for left in range(0, width, 256):  # the columns of the structure
        pygame.draw.rect(surface, BEAM, (left, 0, 8, row * rows))
        pygame.draw.rect(surface, (200, 96, 98), (left + 8, 0, 2, row * rows))
    for level in range(rows):
        pygame.draw.rect(surface, BEAM, (0, level * row + row - 3, width, 3))
    block_lit = rng.uniform(0.02, 0.30, bands // 2)  # how many of the bands of each block of two are lit
    block_has = rng.uniform(0.15, 0.55, bands // 2)  # and how many have a window at all: about a third in all
    level_light = rng.uniform(0.45, 0.8, rows)
    lit_gain, pane_lit = (2.0, 0.6) if big else (4.0, 0.9)  # the small and the middle rings have more of them lit
    occupied = np.zeros((rows, bands), bool)

    big_lit = 0  # how many big windows are lit so far: they take green and blue in turn

    def tone_for(level: int, big_tone: Colour | None = None) -> tuple[int, ...]:
        tone = big_tone or (WINDOW_WARM if rng.random() < 0.65 else WINDOW_COOL)
        return tuple(int(channel * level_light[level] * rng.uniform(0.8, 1.0)) for channel in tone)

    def big_window(first_row: int, last_row: int, band: int, span: int) -> None:
        """One window over these rows and `span` bands, in panes of 2 m, some of them lit."""
        nonlocal big_lit
        left, top = band * cell, first_row * row
        right, bottom = (band + span) * cell, (last_row + 1) * row
        inset = 14 if last_row > first_row else 12
        pygame.draw.rect(surface, frame, (left + 4, top + inset - 3, right - left - 8, bottom - top - 2 * inset + 6))
        pygame.draw.rect(surface, GLASS, (left + 7, top + inset, right - left - 14, bottom - top - 2 * inset))
        panes = (right - left - 14) // 64
        for pane in range(1, panes):
            pygame.draw.rect(surface, frame, (left + 7 + pane * 64 - 1, top + inset, 2, bottom - top - 2 * inset))
        if rng.random() < 0.45:  # the big ones are lit more often than the bands, or none would be
            tone = tone_for(first_row, WINDOW_BLUE if big_lit % 2 else WINDOW_GREEN)
            big_lit += 1
            for pane in range(panes):
                if rng.random() < 0.8:
                    pygame.draw.rect(glow, tone, (left + 9 + pane * 64, top + inset + 2, 60,
                                                  bottom - top - 2 * inset - 4))
        occupied[first_row:last_row + 1, band:band + span] = True

    for pair in range(rows // 2 if big else 0):  # tall windows, over two rows (the pairs fit however many rows)
        for band in range(bands):
            span = int(rng.integers(1, 4))
            first_row = 2 * pair
            if (rng.random() < 0.07 and band + span <= bands
                    and not occupied[first_row:first_row + 2, band:band + span].any()):
                big_window(first_row, first_row + 1, band, span)
    for level in range(rows if big else 0):  # wide ones, over one row
        for band in range(bands):
            span = int(rng.integers(3, 6))
            if rng.random() < 0.04 and band + span <= bands and not occupied[level, band:band + span].any():
                big_window(level, level, band, span)
    for level in range(rows):
        top = level * row
        for band in range(bands):
            if occupied[level, band] or rng.random() > block_has[band // 2]:
                continue
            left = band * cell
            pygame.draw.rect(surface, frame, (left + 4, top + 18, 120, 28))
            pygame.draw.rect(surface, GLASS, (left + 7, top + 21, 114, 22))
            for pane in range(1, 4):
                pygame.draw.rect(surface, frame, (left + 7 + pane * 28 - 1, top + 21, 2, 22))
            if rng.random() < min(1.0, lit_gain * block_lit[band // 2]):  # of the windows there are, not of all places
                tone = tone_for(level)
                for pane in range(4):
                    if rng.random() < pane_lit:
                        pygame.draw.rect(glow, tone, (left + 9 + pane * 28, top + 22, 24, 20))
    shield_top = row * rows
    hazard_band(surface, shield_top + 16, shield_top + 48, 0, width)
    for left in range(64, width, 128):
        pygame.draw.circle(surface, (60, 14, 14), (left, shield_top + 66), 6)
        pygame.draw.circle(glow, (255, 60, 40), (left, shield_top + 66), 3)
    diffuse = np.clip(weather(to_array(surface), rng), 0, 255)
    return diffuse, with_halo(to_array(glow), 0.25)


def make_ceiling(rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """One cell of the transparent sections of the medium ring's ceiling: 8 m by 8 m (the shape repeats it over each
    section, which is a whole number of cells): a dark frame round glass that lets the daylight in, with a dim bluish
    glow."""
    size = 256
    surface = pygame.Surface((size, size))
    surface.fill((34, 30, 36))
    pygame.draw.rect(surface, (16, 22, 34), (6, 6, size - 12, size - 12))
    pygame.draw.line(surface, (26, 34, 50), (6, 6), (size - 7, size - 7), 2)  # a glint across the glass
    glow = pygame.Surface((size, size))
    glow.fill((0, 0, 0))
    level = 42
    pygame.draw.rect(glow, (int(level * 0.7), int(level * 0.9), int(level * 1.3)), (9, 9, size - 18, size - 18))
    diffuse = np.clip(to_array(surface) * (0.95 + 0.1 * rng.random()), 0, 255)
    return diffuse, with_halo(to_array(glow), 0.05)


def make_door() -> pygame.Surface:
    """A circular pressure door on a transparent sheet, 512 x 512: a ring of hazard stripes, the dark plate with a
    raised rim and eight bolts, a locking wheel in the middle, and two status lamps that glow (the door's light is the
    star's alone, so it has no glow texture: the lamps are painted bright)."""
    size = 512
    centre = size // 2
    sheet = pygame.Surface((size, size), pygame.SRCALPHA)
    pygame.draw.circle(sheet, (30, 22, 24), (centre, centre), 254)
    segments = 32
    for index in range(segments):  # the hazard ring: alternate yellow and black arcs
        first, last = math.tau * index / segments, math.tau * (index + 1) / segments
        colour = HAZARD_YELLOW if index % 2 == 0 else HAZARD_BLACK
        points = [(centre + radius * math.cos(angle), centre + radius * math.sin(angle))
                  for radius, angle in ((250, first), (250, last), (212, last), (212, first))]
        pygame.draw.polygon(sheet, colour, points)
    pygame.draw.circle(sheet, (70, 46, 48), (centre, centre), 210)
    pygame.draw.circle(sheet, (96, 64, 66), (centre, centre), 190, 10)
    pygame.draw.circle(sheet, (52, 34, 36), (centre, centre), 160)
    for index in range(8):  # the bolts
        angle = math.tau * index / 8
        bolt = (centre + int(176 * math.cos(angle)), centre + int(176 * math.sin(angle)))
        pygame.draw.circle(sheet, (150, 154, 160), bolt, 9)
    pygame.draw.circle(sheet, (120, 124, 130), (centre, centre), 78, 12)  # the wheel
    for index in range(6):
        angle = math.tau * index / 6 + 0.3
        pygame.draw.line(sheet, (120, 124, 130), (centre, centre),
                         (centre + int(78 * math.cos(angle)), centre + int(78 * math.sin(angle))), 10)
    pygame.draw.circle(sheet, (150, 154, 160), (centre, centre), 20)
    for side in (-1, 1):  # the lamps: a red one and a green one, by the rim
        lamp = (255, 60, 40) if side < 0 else (80, 255, 120)
        pygame.draw.circle(sheet, lamp, (centre + side * 120, centre - 120), 12)
    return sheet


def make_pylon(rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """The pylon of the docking shaft, a texture of its own: 8 faces of 10 m side by side (one turn round the beam) and
    80 m along it, at 19.2 pixels per metre, so that it does not come round often. Reddish plating in long plates with
    riveted seams, darker conduits, black bands and black vents and a few small windows, some of them lit, dimly and
    white. No hazard stripes and nothing grey: that is for the hull."""
    face, height = 192, 1536
    width = 8 * face
    colour = np.empty((height, width, 3), np.float32)
    colour[:] = STEEL
    surface_rows = np.arange(height)[:, None]
    surface_columns = np.arange(width)[None, :]
    plate_height = 160
    tone = rng.normal(1.0, 0.05, (height // plate_height + 1, 8)).astype(np.float32)
    colour *= tone[surface_rows // plate_height, surface_columns // face][..., None]
    seam = (surface_rows % plate_height < 3) | (surface_columns % face < 3)
    colour[np.broadcast_to(seam, (height, width))] *= 0.55
    surface = to_surface(colour)
    glow = pygame.Surface((width, height))
    glow.fill((0, 0, 0))
    black, deep, rivet = (14, 12, 14), (46, 22, 24), (150, 110, 112)
    for top in range(0, height, plate_height):  # rivets along the seams
        for left in range(0, width, face):
            for step in range(12, face - 8, 30):
                pygame.draw.circle(surface, rivet, (left + step, top + 8), 2)
    for band in range(0, height, 384):  # black bands, every 20 m, with a ridge of rivets
        pygame.draw.rect(surface, black, (0, band + 40, width, 22))
        for step in range(8, width, 24):
            pygame.draw.circle(surface, (80, 46, 48), (step, band + 51), 3)
    for index in range(8):  # a darker conduit along some faces
        if rng.random() < 0.6:
            left = index * face + int(rng.integers(40, face - 56))
            pygame.draw.rect(surface, deep, (left, 0, 14, height))
            pygame.draw.rect(surface, black, (left + 5, 0, 4, height))
    for level in range(height // plate_height):  # black vents and small windows, now here, now there
        top = level * plate_height
        for index in range(8):
            left = index * face
            roll = rng.random()
            if roll < 0.18:  # a vent: a black plate with slats
                x, y = left + int(rng.integers(20, face - 100)), top + int(rng.integers(30, plate_height - 70))
                pygame.draw.rect(surface, black, (x, y, 80, 40))
                for slat in range(y + 6, y + 36, 8):
                    pygame.draw.line(surface, (60, 32, 34), (x + 4, slat), (x + 76, slat), 2)
            elif roll < 0.46:  # a group of two or three narrow windows, long in the direction of the pylon
                count = int(rng.integers(2, 4))
                x = left + int(rng.integers(16, face - 22 * count - 16))
                y = top + int(rng.integers(16, plate_height - 84))
                lit = rng.random() < 0.45
                for window in range(count):
                    pygame.draw.rect(surface, (30, 20, 22), (x + window * 22 - 2, y - 2, 16, 68))
                    pygame.draw.rect(surface, black, (x + window * 22, y, 12, 64))
                    if lit and rng.random() < 0.8:
                        level_light = rng.uniform(0.5, 0.9)
                        pygame.draw.rect(glow, tuple(int(c * level_light) for c in (190, 196, 206)),
                                         (x + window * 22 + 2, y + 2, 8, 60))
    diffuse = np.clip(weather(to_array(surface), rng), 0, 255)
    return diffuse, with_halo(to_array(glow), 0.2)


def make_pylon_end(rng: np.random.Generator) -> np.ndarray:
    """The end of the pylon, 512 x 512 over the 24 m of its octagon: plain plating and nothing else but the flag of
    Those-Who-Share, big (18 by 11 m) and in the middle."""
    size = 512
    colour = np.empty((size, size, 3), np.float32)
    colour[:] = STEEL
    surface = to_surface(colour)
    width, height = 384, 240
    left, top = (size - width) // 2, (size - height) // 2
    pygame.draw.rect(surface, (200, 22, 26), (left, top, width, height))
    emblem = pygame.transform.smoothscale(pygame.image.load(EMBLEM), (230, 216))
    surface.blit(emblem, emblem.get_rect(center=(size // 2, size // 2)))
    pygame.draw.rect(surface, HAZARD_YELLOW, (left, top, width, height), 8)
    return np.clip(weather(to_array(surface), rng), 0, 255)


def make_hub(rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """The ends of the hubs (the cylinders the lifts meet at; their sides have the hull's texture): a tile of 48 m by
    48 m at 32 pixels per metre, in a warmer, more bronze steel than the hull, in big plates (8 by 4 m) with heavy
    seams and a few small lamps. No stripes: that is for the hull. The grey panels of the hubs' ends are not here but
    in the marks sheet, which the shape lays where each fits whole."""
    size = 1536
    bronze = (128, 70, 50)
    colour = np.empty((size, size, 3), np.float32)
    colour[:] = bronze
    rows = np.arange(size)[:, None]
    columns = np.arange(size)[None, :]
    plate_w, plate_h = 256, 128
    tone = rng.normal(1.0, 0.05, (size // plate_h, size // plate_w)).astype(np.float32)
    colour *= tone[rows // plate_h, columns // plate_w][..., None]
    seam = (rows % plate_h < 4) | (columns % plate_w < 4)
    colour[np.broadcast_to(seam, (size, size))] *= 0.5
    surface = to_surface(colour)
    glow = pygame.Surface((size, size))
    glow.fill((0, 0, 0))
    rivet, black = (160, 118, 100), (14, 12, 14)
    for top in range(0, size, plate_h):
        for left in range(0, size, plate_w):
            for step in range(16, plate_w - 8, 40):
                pygame.draw.circle(surface, rivet, (left + step, top + 10), 2)
    for _ in range(40):  # small lamps along the seams
        x, y = int(rng.integers(0, size // 32)) * 32 + 16, int(rng.integers(0, size // 128)) * 128 + 4
        pygame.draw.circle(glow, (255, 170, 70), (x, y), 3)
    diffuse = np.clip(weather(to_array(surface), rng), 0, 255)
    return diffuse, with_halo(to_array(glow), 0.3)


def gun_ports(surface: pygame.Surface, glow: pygame.Surface) -> None:
    """Dark slots with a red light at one end."""
    for left in (128, 384, 640, 896):
        pygame.draw.rect(surface, (34, 36, 42), (left - 4, 388, 120, 36))
        pygame.draw.rect(surface, (6, 6, 8), (left, 392, 112, 28))
        pygame.draw.circle(glow, GUN_PORT_RED, (left + 10, 406), 5)
        pygame.draw.rect(glow, (120, 20, 16), (left + 22, 404, 40, 4))


def silo_cover(surface: pygame.Surface, centre_x: int, centre_y: int, size: int = 160) -> None:
    """The closed cover of a missile silo: a yellow plate, its round recess and the rim of the recess, as the cover of
    a silo in the desert."""
    left, top = centre_x - size // 2, centre_y - size // 2
    pygame.draw.rect(surface, (206, 166, 42), (left, top, size, size))
    pygame.draw.rect(surface, (150, 116, 28), (left, top, size, size), 3)
    pygame.draw.circle(surface, (224, 184, 60), (centre_x, centre_y), size // 3)
    pygame.draw.circle(surface, (176, 136, 34), (centre_x, centre_y), size // 3, 4)
    for corner_x, corner_y in ((left + 10, top + 10), (left + size - 10, top + 10),
                               (left + 10, top + size - 10), (left + size - 10, top + size - 10)):
        pygame.draw.circle(surface, (120, 92, 28), (corner_x, corner_y), 3)


def hatches(surface: pygame.Surface, glow: pygame.Surface) -> None:
    """Sealed square hatches on the hub: a frame, four bolts, a seam round the lid and a red lamp. Not vents."""
    for centre_x in (256, 768):
        left, top = centre_x - 60, 624 - 60
        pygame.draw.rect(surface, (50, 48, 54), (left, top, 120, 120))
        pygame.draw.rect(surface, (22, 20, 24), (left, top, 120, 120), 3)
        pygame.draw.rect(surface, (96, 100, 108), (left + 8, top + 8, 104, 104), 2)
        for corner_x, corner_y in ((left + 14, top + 14), (left + 106, top + 14),
                                   (left + 14, top + 106), (left + 106, top + 106)):
            pygame.draw.circle(surface, (150, 154, 160), (corner_x, corner_y), 4)
        pygame.draw.circle(glow, GUN_PORT_RED, (centre_x, top + 22), 4)


def lamps_row(surface: pygame.Surface, glow: pygame.Surface, top: int, step: int) -> None:
    """A row of small red warning lamps."""
    for left in range(step // 2, HULL_SIZE, step):
        pygame.draw.circle(surface, (60, 14, 14), (left, top), 6)
        pygame.draw.circle(glow, (255, 60, 40), (left, top), 3)
# endregion


# region Interior
def make_interior(rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """The walls of the docking place: dark panels, a hazard rail along the floor, and two small lamps on the ceiling
    of each tile (few lights, so the walls stay readable)."""
    size = INTERIOR_SIZE
    colour = np.empty((size, size, 3), np.float32)
    colour[:] = INTERIOR_PANEL
    panels(colour, rng, 64, 64, 0.62)
    y, x = np.mgrid[0:size, 0:size]
    rail = (y >= 488) & (y < 504)
    stripe = ((x + y) // 16) % 2 == 0
    colour[rail & stripe] = HAZARD_YELLOW
    colour[rail & ~stripe] = HAZARD_BLACK

    surface = to_surface(colour)
    glow = pygame.Surface((size, size))
    for left in (96, 352):
        pygame.draw.rect(glow, (150, 150, 146), (left, 28, 64, 8))
    diffuse = to_array(surface)
    diffuse *= (0.9 + 0.2 * fbm(rng, size, 4, 4))[..., None]
    return np.clip(diffuse, 0, 255), with_halo(to_array(glow), 0.05)
# endregion


# region Marks
def make_marks() -> pygame.Surface:
    """The sector numbers, the hazard stripes and the guide chevron, on a transparent sheet."""
    sheet = pygame.Surface(MARKS_SIZE, pygame.SRCALPHA)
    font = pygame.font.Font(FONT, 118)  # a letter and a digit must fit in a plate
    for letter, plates in PLATES.items():
        for number, (left, top, width, height) in enumerate(plates, start=1):
            pygame.draw.rect(sheet, (150, 24, 28), (left + 8, top + 8, width - 16, height - 16), border_radius=24)
            pygame.draw.rect(sheet, (232, 232, 232), (left + 8, top + 8, width - 16, height - 16), 8,
                             border_radius=24)
            text = font.render(f'{letter}{number}', True, (240, 240, 240))
            sheet.blit(text, text.get_rect(center=(left + width // 2, top + height // 2)))

    left, top, width, height = STRIPES
    for x in range(width):
        for y in range(height):
            sheet.set_at((left + x, top + y), HAZARD_YELLOW if ((x + y) // 16) % 2 == 0 else HAZARD_BLACK)

    for kind, (left, top, width, height) in HUB_PANELS.items():  # grey panels for the ends of the hubs, no labels
        pygame.draw.rect(sheet, (40, 24, 24), (left, top, width, height))
        pygame.draw.rect(sheet, (98, 100, 106), (left + 6, top + 6, width - 12, height - 12))
        pygame.draw.rect(sheet, (70, 72, 78), (left + 6, top + 6, width - 12, height - 12), 4)
        for step in range(left + 22, left + width - 12, 48):
            pygame.draw.circle(sheet, (150, 152, 158), (step, top + 16), 3)
            pygame.draw.circle(sheet, (150, 152, 158), (step, top + height - 16), 3)
        pygame.draw.line(sheet, (74, 76, 82), (left + width // 2, top + 10), (left + width // 2, top + height - 10), 3)
        if kind == 'hatch':  # an access hatch with its handle
            pygame.draw.rect(sheet, (60, 62, 68), (left + 40, top + 32, 100, 96))
            pygame.draw.rect(sheet, (130, 132, 138), (left + 40, top + 32, 100, 96), 3)
            pygame.draw.rect(sheet, (200, 202, 206), (left + 118, top + 66, 8, 24))
        else:  # a black vent
            pygame.draw.rect(sheet, (14, 12, 14), (left + 232, top + 30, 120, 100))
            for slat in range(top + 40, top + 126, 12):
                pygame.draw.line(sheet, (60, 62, 68), (left + 238, slat), (left + 346, slat), 3)

    left, top, width, height = CHEVRON
    points = [(left + width // 2, top + 8), (left + width - 8, top + height * 0.55),
              (left + width - 8, top + height - 8), (left + width // 2, top + height * 0.5),
              (left + 8, top + height - 8), (left + 8, top + height * 0.55)]
    pygame.draw.polygon(sheet, HAZARD_YELLOW, points)
    pygame.draw.polygon(sheet, HAZARD_BLACK, points, 6)
    return sheet
# endregion

def weather(diffuse: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """The wear of the metal: dust and pits, as on the hull."""
    height, width = diffuse.shape[:2]
    wear = fbm(rng, max(height, width), 6, 5)[:height, :width]
    diffuse *= (0.80 + 0.32 * wear)[..., None]
    pits = rng.integers(0, [height, width], (1600, 2))
    diffuse[pits[:, 0], pits[:, 1]] *= 0.5
    return diffuse


def hazard_band(surface: pygame.Surface, top: int, bottom: int, left: int, right: int) -> None:
    """A band of diagonal hazard stripes between two rows, with a red line above it."""
    band = bottom - top
    for x in range(left - band, right, 16):
        stripe = [(x, bottom), (x + 8, bottom), (x + 8 + band, top), (x + band, top)]
        pygame.draw.polygon(surface, HAZARD_YELLOW, stripe)
    for x in range(left - band + 8, right, 16):
        stripe = [(x, bottom), (x + 8, bottom), (x + 8 + band, top), (x + band, top)]
        pygame.draw.polygon(surface, HAZARD_BLACK, stripe)
    pygame.draw.rect(surface, RED, (left, top - 4, right - left, 4))


def paint_face(surface: pygame.Surface, glow: pygame.Surface, region: tuple[int, int, int, int], side: bool) -> None:
    """Plating of a hangar face: seams every 2 m and rivets. A side has a conduit, a warning and a row of lasers (dark
    lenses with a red point); a top or a bottom has the closed hatches of the missile launch pads, with red lamps."""
    x0, y0, width, height = region
    face = surface.subsurface(pygame.Rect(region))
    rivet = (150, 110, 112)
    for step in range(0, width, 40):
        pygame.draw.line(face, BEAM, (step, 0), (step, height), 2)
    for step in range(0, height, 40):
        pygame.draw.line(face, BEAM, (0, step), (width, step), 2)
    for column in range(0, width, 40):
        for row in range(0, height, 40):
            face.set_at((column + 4, row + 4), rivet)
            face.set_at((column + 5, row + 4), rivet)
    if side:
        hazard_band(face, height - 16, height - 4, 0, width)
        pygame.draw.line(face, (34, 20, 22), (0, 30), (width, 30), 6)
        for column in range(40, 240, 96):  # the clamps of the conduit, left of the flag's zone
            pygame.draw.rect(face, (70, 40, 42), (column - 4, 24, 8, 18))
        font = pygame.font.Font(FONT, 20)
        face.blit(font.render('KEEP CLEAR', True, (176, 170, 172)), (260, 56))
        for row in (62, 138):  # two lasers in each row, clear of the flag, the stencil and the doors
            for column in (480, 552):
                pygame.draw.circle(face, (10, 8, 12), (column, row), 9)
                pygame.draw.circle(face, (126, 36, 36), (column, row), 9, 2)
                pygame.draw.circle(glow, (255, 70, 50), (x0 + column, y0 + row), 3)
                pygame.draw.circle(glow, (120, 24, 20), (x0 + column, y0 + row), 7, 1)
        for column in range(FREE_LIGHTS_FROM, 620, 24):
            pygame.draw.circle(glow, (255, 60, 40), (x0 + column, y0 + 12), 2)
        paint_blast_door(face, glow, x0, y0, 620, 16, 160, 180)
        paint_personnel_door(face, glow, x0, y0, 800, 60, 60, 136)
    else:
        hazard_band(face, 4, 18, 0, width)
        for along in range(40, height - 60, 140):
            for across in (20, 92, 164):
                if across == 92:  # the middle column: silo covers, not hatches
                    silo_cover(face, across + 28, along + 30, 56)
                    continue
                pygame.draw.rect(face, (40, 36, 40), (across, along, 56, 60))
                pygame.draw.rect(face, (18, 14, 18), (across, along, 56, 60), 2)
                pygame.draw.line(face, (62, 54, 60), (across + 2, along + 2), (across + 54, along + 58), 2)
                pygame.draw.line(face, (62, 54, 60), (across + 54, along + 2), (across + 2, along + 58), 2)
                for corner_x, corner_y in ((6, 6), (50, 6), (6, 54), (50, 54)):
                    pygame.draw.circle(glow, (255, 50, 36), (x0 + across + corner_x, y0 + along + corner_y), 2)
                pygame.draw.rect(glow, (120, 22, 16), (x0 + across + 22, y0 + along + 26, 12, 4))


def paint_chamfer(surface: pygame.Surface, glow: pygame.Surface, region: tuple[int, int, int, int]) -> None:
    """A cut corner of the hangar, seen from afar as an outline: dark plating with a yellow stripe along each edge
    and a row of amber running lights down the middle, a dim line joining them."""
    x0, y0, width, height = region
    face = surface.subsurface(pygame.Rect(region))
    face.fill((34, 22, 24))
    for edge in (0, width - 5):
        pygame.draw.rect(face, HAZARD_YELLOW, (edge, 0, 5, height))
    pygame.draw.line(glow, (90, 52, 14), (x0 + width // 2, y0), (x0 + width // 2, y0 + height), 2)
    for row in range(12, height, 40):
        pygame.draw.circle(glow, (255, 176, 48), (x0 + width // 2, y0 + row), 4)


def bolts(surface: pygame.Surface, left: int, top: int, width: int, height: int, step: int) -> None:
    """Bolts round a rectangle, every `step` pixels."""
    for column in range(left + step // 2, left + width, step):
        for row in (top + 5, top + height - 5):
            pygame.draw.circle(surface, (150, 154, 160), (column, row), 2)
    for row in range(top + step // 2, top + height, step):
        for column in (left + 5, left + width - 5):
            pygame.draw.circle(surface, (150, 154, 160), (column, row), 2)


def paint_blast_door(face: pygame.Surface, glow: pygame.Surface, x0: int, y0: int, left: int, top: int,
                     width: int, height: int) -> None:
    """A heavy sliding blast door: two leaves with a seam, a frame, bolts, hinge plates and a handle."""
    pygame.draw.rect(face, (34, 22, 24), (left - 6, top - 6, width + 12, height + 12))
    pygame.draw.rect(face, (70, 48, 50), (left, top, width, height))
    middle = left + width // 2
    pygame.draw.line(face, (22, 14, 16), (middle, top), (middle, top + height), 4)
    for hinge in (top + 24, top + height - 40):
        pygame.draw.rect(face, (92, 64, 66), (left - 6, hinge, 6, 16))
    pygame.draw.rect(face, (120, 90, 92), (middle + 14, top + height // 2 - 14, 8, 28))  # the handle
    bolts(face, left, top, width, height, 22)
    pygame.draw.circle(glow, (255, 60, 40), (x0 + left + 6, y0 + top + 6), 2)  # a status lamp at the corner


def paint_personnel_door(face: pygame.Surface, glow: pygame.Surface, x0: int, y0: int, left: int, top: int,
                         width: int, height: int) -> None:
    """A small door set into the big one's side: a frame, a porthole with a red ring of light, a handle and a latch."""
    pygame.draw.rect(face, (34, 22, 24), (left - 4, top - 4, width + 8, height + 8))
    pygame.draw.rect(face, (84, 58, 60), (left, top, width, height))
    pygame.draw.rect(face, (22, 14, 16), (left, top, width, height), 2)
    centre = (left + width // 2, top + 30)
    pygame.draw.circle(face, (12, 14, 18), centre, 11)
    pygame.draw.circle(face, (120, 124, 130), centre, 11, 2)
    pygame.draw.circle(glow, (150, 40, 30), (x0 + centre[0], y0 + centre[1]), 9, 2)
    pygame.draw.rect(face, (150, 154, 160), (left + width - 14, top + height // 2 - 10, 4, 22))  # the handle
    pygame.draw.rect(face, (120, 124, 130), (left + 6, top + height - 26, width - 12, 8))  # the latch plate
    bolts(face, left, top, width, height, 18)


def paint_flag(surface: pygame.Surface, region: tuple[int, int, int, int]) -> None:
    """The flag of Those-Who-Share on the side of the hangar: the emblem on a red field, with a gold border."""
    x0, y0, _, _ = region
    left, top, width, height = x0 + 60, y0 + 24, 160, 100
    pygame.draw.rect(surface, (200, 22, 26), (left, top, width, height))
    emblem = pygame.transform.smoothscale(pygame.image.load(EMBLEM), EMBLEM_SIZE)
    surface.blit(emblem, emblem.get_rect(center=(left + width // 2, top + height // 2)))
    pygame.draw.rect(surface, HAZARD_YELLOW, (left, top, width, height), 3)


def make_hangar(rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """The atlas of the hangar's outer sides: plating, the flag on the right side, the launch pads on the top and the
    bottom, the lasers on the sides and the lights of the cut corners. The lamps are in the glow."""
    surface = pygame.Surface(HANGAR_SIZE)
    surface.fill(STEEL)
    glow = pygame.Surface(HANGAR_SIZE)
    glow.fill((0, 0, 0))
    paint_face(surface, glow, LEFT_SIDE, True)
    paint_face(surface, glow, RIGHT_SIDE, True)
    paint_face(surface, glow, TOP, False)
    paint_face(surface, glow, BOTTOM, False)
    paint_flag(surface, RIGHT_SIDE)
    paint_chamfer(surface, glow, CHAMFER)
    diffuse = to_array(surface)
    diffuse = np.clip(weather(diffuse, rng), 0, 255)
    return diffuse, with_halo(to_array(glow), 0.25)


def make_spoke(rng: np.random.Generator) -> np.ndarray:
    """The tile of the spokes: plain plating with a dark conduit along it, and no lights."""
    colour = np.empty((SPOKE_SIZE, SPOKE_SIZE, 3), np.float32)
    colour[:] = STEEL
    tone = rng.normal(1.0, 0.04, (SPOKE_SIZE // 32, SPOKE_SIZE // 64)).astype(np.float32)
    rows, columns = np.mgrid[0:SPOKE_SIZE, 0:SPOKE_SIZE]
    colour *= tone[rows // 32, columns // 64][..., None]
    colour[(rows % 32 < 2) | (columns % 64 < 2)] *= 0.6  # the seams
    colour[SPOKE_SIZE // 2 - 3:SPOKE_SIZE // 2 + 3] *= 0.45  # a dark conduit along it
    for top in range(16, SPOKE_SIZE, 64):  # hatches: dark plates with a lighter frame, no lights
        for left in (24, 150):
            colour[top:top + 22, left:left + 40] *= 0.55
            colour[top:top + 2, left:left + 40] *= 1.3
            colour[top:top + 22, left:left + 2] *= 1.3
    return np.clip(weather(colour, rng), 0, 255)


def make_bridge(rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """The bridges between the two large rings: where people cross from one ring to the other, so merrier than the
    armour round them. The 4 faces of 10 m side by side across (a side, the top, the other side, the bottom: the sides
    are as the spin's gravity makes them) and 40 m along, at 25.6 pixels per metre. Bright orange plates with a white
    trim along each edge, and on the sides a few windows at eye level, long along the bridge, warm where lit."""
    face, height = 256, 1024
    width = 4 * face
    orange = (226, 112, 28)
    colour = np.empty((height, width, 3), np.float32)
    colour[:] = orange
    rows = np.arange(height)[:, None]
    columns = np.arange(width)[None, :]
    plate = 128  # 5 m along
    tone = rng.normal(1.0, 0.04, (height // plate, 4)).astype(np.float32)
    colour *= tone[rows // plate, columns // face][..., None]
    seam = np.broadcast_to(rows % plate < 3, (height, width))
    colour[seam] *= 0.6
    across = columns % face
    trim = np.broadcast_to((across >= 10) & (across < 22) | (across >= face - 22) & (across < face - 10),
                           (height, width))
    colour[trim] = (236, 236, 228)
    edge = np.broadcast_to((across < 4) | (across >= face - 4), (height, width))
    colour[edge] *= 0.5
    surface = to_surface(colour)
    glow = pygame.Surface((width, height))
    glow.fill((0, 0, 0))
    for side in (0, 2):  # the two sides: a few windows, in a row along the middle of the face
        left = side * face + face // 2 - 16
        for top in range(0, height, 256):
            if rng.random() < 0.3:
                continue
            y = top + int(rng.integers(40, 120))
            pygame.draw.rect(surface, (230, 230, 222), (left - 4, y - 4, 40, 104), border_radius=8)
            pygame.draw.rect(surface, (30, 22, 18), (left, y, 32, 96), border_radius=6)
            if rng.random() < 0.6:
                pygame.draw.rect(glow, tuple(int(c * rng.uniform(0.6, 0.95)) for c in (255, 214, 150)),
                                 (left + 3, y + 3, 26, 90), border_radius=5)
    diffuse = np.clip(weather(to_array(surface), rng), 0, 255)
    return diffuse, with_halo(to_array(glow), 0.25)


def save_bridges() -> None:
    """The textures of the bridges of the fifth size, from random numbers of their own."""
    bridge, bridge_glow = make_bridge(np.random.default_rng(20273))
    save_array(bridge, 'portal_base_bridge.png')
    save_array(bridge_glow, 'portal_base_bridge_glow.png')
    print('Bridge textures written to', os.path.normpath(TEXTURES))


def save_array(rgb: np.ndarray, name: str) -> None:
    pygame.image.save(to_surface(rgb), os.path.join(TEXTURES, name))


def save_array_of_size(rgb: np.ndarray, name: str) -> None:
    """save_array for an image that is not square: its array is (height, width, 3)."""
    surface = pygame.Surface((rgb.shape[1], rgb.shape[0]))
    pygame.surfarray.blit_array(surface, np.clip(rgb, 0, 255).astype(np.uint8).swapaxes(0, 1))
    pygame.image.save(surface, os.path.join(TEXTURES, name))


def save_rings() -> None:
    """The textures of the rings' floors, ceilings and sides, and the marks sheet, from random numbers of their own
    (the marks use none)."""
    rng = np.random.default_rng(20272)
    wall, wall_glow = make_wall(rng)
    save_array(wall, 'portal_base_wall.png')
    save_array(wall_glow, 'portal_base_wall_glow.png')
    levels, levels_glow = make_levels(rng)
    save_array_of_size(levels, 'portal_base_levels.png')
    save_array_of_size(levels_glow, 'portal_base_levels_glow.png')
    ceiling, ceiling_glow = make_ceiling(rng)
    save_array(ceiling, 'portal_base_ceiling.png')
    save_array(ceiling_glow, 'portal_base_ceiling_glow.png')
    pylon, pylon_glow = make_pylon(rng)
    save_array_of_size(pylon, 'portal_base_pylon.png')
    save_array_of_size(pylon_glow, 'portal_base_pylon_glow.png')
    save_array(make_pylon_end(rng), 'portal_base_pylon_end.png')
    hub, hub_glow = make_hub(rng)
    save_array(hub, 'portal_base_hub.png')
    save_array(hub_glow, 'portal_base_hub_glow.png')
    levels_large, levels_large_glow = make_levels(rng, big=True)
    save_array_of_size(levels_large, 'portal_base_levels_large.png')
    save_array_of_size(levels_large_glow, 'portal_base_levels_large_glow.png')
    pygame.image.save(make_marks(), os.path.join(TEXTURES, 'portal_base_marks.png'))
    pygame.image.save(make_door(), os.path.join(TEXTURES, 'portal_base_door.png'))
    print('Ring textures written to', os.path.normpath(TEXTURES))


def main() -> None:
    pygame.font.init()
    if 'rings' in sys.argv[1:]:
        save_rings()
        return
    if 'bridges' in sys.argv[1:]:
        save_bridges()
        return
    rng = np.random.default_rng(20271)
    hull, hull_glow = make_hull(rng)
    save_array(hull, 'portal_base_hull.png')
    save_array(hull_glow, 'portal_base_hull_glow.png')
    interior, interior_glow = make_interior(rng)
    save_array(interior, 'portal_base_interior.png')
    save_array(interior_glow, 'portal_base_interior_glow.png')
    pygame.image.save(make_marks(), os.path.join(TEXTURES, 'portal_base_marks.png'))
    hangar, hangar_glow = make_hangar(rng)
    save_array_of_size(hangar, 'portal_base_hangar.png')
    save_array_of_size(hangar_glow, 'portal_base_hangar_glow.png')
    save_array(make_spoke(rng), 'portal_base_spoke.png')
    save_rings()
    save_bridges()
    print('Portal base textures written to', os.path.normpath(TEXTURES))


if __name__ == '__main__':
    main()
