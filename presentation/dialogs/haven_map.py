"""The map of a haven (an outpost of size 7 and up, see Outpost.chat_sections), shown in the Stroll in place of the
rings of a portal base. A blueprint of a city, first showing its sectors, or its quarters and then their sectors: the
Docks, at the last sizes in layers; the Vault, in halves or many sectors round the pit; and the tunnels, part of the
Vault or sectors of their own (the Vault's far one is the Builders' quarters); and in a city the Dome, a map of its own
with its quarters, drawn from the city's physical layout. What a size shows is in SECTOR_LAYOUTS, with the blocks of
haven_sectors.template_blocks. A click opens the map of a quarter or of a sector's blocks (`enter`, `leave`), or chooses the
core's single block of the Docks. The streets and buildings are drawn from the seed of the haven. A click chooses what
is under the mouse, which is lit; the keyboard focus outlines one. Sketches: temp/ideas, a folder for each size."""

from __future__ import annotations
import math
import random
import string
from dataclasses import dataclass, replace
from functools import cache
from typing import Dict, List, Optional, Tuple

import pygame

from common.paths import resource_path
from universe.artifacts.settlements import city_blocks, excavation
from universe.artifacts.settlements.city_sectors import CitySector, city_sectors
from universe.artifacts.settlements.haven_sectors import block_name, haven_design
from universe.structure import seeds
from .dialog_fonts import title_font
from .message_dialog import ACCENT, ACCENT_DIM, TEXT_COLOR
from .mission_board_dialog import ROW_FILL

LABEL_SIZE = 16
SECTOR_TITLE_SIZE = 36  # the name of the haven, or of the sector, above its map
SECTOR_NAME_SIZE = 30  # the names of the sectors on the general map
MARGIN = 16
LIT_ALPHA = 70  # of the accent, filling the section under the mouse

BACKGROUND = (12, 38, 66)
GRID = (28, 62, 96)
LINE = (190, 232, 255)
FAINT = (95, 150, 190)
BLOCK = (20, 52, 84)
STREET = (34, 80, 120)
PIT_FILL = (6, 20, 36)

Box = Tuple[float, float, float, float]  # x0, y0, x1, y1, in the units of the drawing (its sketch's pixels)
VAULT_TOP, VAULT_BOTTOM = 213.0, 510.0  # of a half of a split Vault
PIT_TOP, PIT_BOTTOM = 292.0, 420.0  # of the pit in it
AXIS_Y = 355.0


# What a haven has beside the core's Docks: a Vault split in two halves, with `pit_columns` columns of two blocks each,
# or of `sectors_a_side` sectors to each side of the pit (with quarters, twice as many rows of them). A tunnel goes with
# its half, or is `tunnel_sectors` sectors, each with `tunnel_columns` columns of two blocks; the Builders Quarter has
# its own number of them.
@dataclass(frozen=True)
class SectorMaps:
    pit_columns: int = 0
    split: bool = False
    sectors_a_side: int = 0
    tunnel_columns: int = 0
    tunnel_sectors: int = 1
    dock_tunnel_sectors: int = 0  # and its columns: when the Dock Tunnel differs from the other (0: it does not)
    dock_tunnel_columns: int = 0
    vault_tunnel_sectors: int = 0  # the same for the Vault Tunnel
    quarters: bool = False  # the map first shows the quarters
    builders_sectors: int = 0  # along the Builders' tunnel
    builders_west: int = 0  # of them, in the Western Quarter, when layered (the rest are the Eastern's)
    # the Docks go deeper, the Vault has four quarters of slabs, and every tunnel sector is one side of its tunnel
    layered: bool = False
    city: int = 0  # the size of the city under the Dome, 0 with none


SECTOR_LAYOUTS: Dict[int, SectorMaps] = {
    7: SectorMaps(4, split=True), 8: SectorMaps(4, split=True, tunnel_columns=5),
    9: SectorMaps(sectors_a_side=3, tunnel_columns=5, dock_tunnel_sectors=2, dock_tunnel_columns=4),
    10: SectorMaps(sectors_a_side=8, tunnel_columns=5, tunnel_sectors=4, vault_tunnel_sectors=2)}
SECTOR_LAYOUTS[11] = SectorMaps(sectors_a_side=8, tunnel_columns=5, tunnel_sectors=8, quarters=True,
                                builders_sectors=11)
SECTOR_LAYOUTS[12] = SectorMaps(sectors_a_side=16, tunnel_columns=5, tunnel_sectors=8, quarters=True,
                                builders_sectors=18, builders_west=10, layered=True)
SECTOR_LAYOUTS.update({size: replace(SECTOR_LAYOUTS[12], city=size) for size in city_blocks.SECTORS})


# A sector of a Vault of many: a rectangle of blocks with the deep pit along its inner side, drawn as a north one and
# mirrored for a south one.
@dataclass(frozen=True)
class VaultSector:
    width: float
    columns: int  # of blocks
    rows: int
    pit: float  # its depth
    wall: float  # the thickness of the rock at an end of the Vault


SECTOR_SHAPES: Dict[int, VaultSector] = {3: VaultSector(800.0, 3, 3, 230.0, 36.0),
                                         8: VaultSector(300.0, 2, 5, 240.0, 22.0)}
SECTOR_HEIGHT = 600.0
SECTOR_STREETS = 2  # along the rock, each with a row of buildings on either side
TUNNEL_LENGTH = 220.0  # of a tunnel of a half of the Vault
TUNNEL_HEIGHT = 70.0
GENERAL_EXTENT: Box = (0.0, 0.0, 1700.0, 640.0)
GENERAL_DOCKS: Box = (60.0, 170.0, 360.0, 470.0)
GENERAL_PIT: Box = (1000.0, 170.0, 1400.0, 470.0)
GENERAL_TUNNEL = 60.0  # the height of a tunnel on the general map
# A Vault of sixteen needs a wider map: the two tunnels as long as each other, and a longer pit.
WIDE_EXTENT: Box = (0.0, 40.0, 2340.0, 600.0)
WIDE_PIT: Box = (920.0, 170.0, 1720.0, 470.0)
SECTOR_HEADING_BAND = 72  # px, above the drawing: the name of the haven or of the sector, and what to do
# A half of a split Vault, drawn as the west one and mirrored for the east: the rock at the outer end of the pit, where
# the tunnel is, then the columns of blocks, open at the other end to the other half.
HALF_COLUMN = 110.0
HALF_ROCK = 40.0
HALF_LABEL_Y = (264.0, 455.0)  # of the numbers of the north and the south row
SPLIT_NAME_SIZE = 24  # the smaller names on the maps
SMALLEST_NAME_SIZE = 14  # of a name made smaller to fit its place
# A tunnel sector: a long thin pit, with rock and buildings on both sides. An open end goes on into the next sector.
LONG_BOX: Box = (0.0, 0.0, 1200.0, 250.0)
LONG_PIT = (106.0, 144.0)  # its top and bottom
LONG_END = 30.0  # the rock at a closed end
# west, east; of a tunnel of several sectors, those of the last one
LONG_OPEN_ENDS: Dict[str, Tuple[bool, bool]] = {'Dock Tunnel': (True, True), 'Vault Tunnel': (True, False),
                                               'Builders': (True, False)}
LONG_LABEL_Y = (LONG_PIT[0] - 8, LONG_PIT[1] + 8)
# The maps of a haven with quarters. The general one: the quarters, the Builders below, longer than the rest.
QUARTERS = ('Docks Quarter', 'Vault Quarter', 'Builders Quarter')
# with layers: the Vault's four and the Builders' two, from west to east
VAULT_QUARTERS = ('Western Quarter', 'Western Central Quarter', 'Eastern Central Quarter', 'Eastern Quarter')
BUILDERS_QUARTERS = ('Builders West Quarter', 'Builders East Quarter')
ALL_QUARTERS = QUARTERS + VAULT_QUARTERS + BUILDERS_QUARTERS
# The city's part, on the general map and on its own, with quarters of about DOME_QUARTER sectors
DOME = 'Dome'
DOME_QUARTER = 30  # the most sectors of one, about
DOME_CENTRE, DOME_RADIUS = (2350.0, 460.0), 185.0
DOME_EXTENT: Box = (0.0, 0.0, 2570.0, 660.0)  # the general map's, with the Dome
PARK, PARK_LINE = (18, 66, 56), (80, 150, 120)
QUARTER_FILL = (24, 58, 92)  # the empty places of a quarter
SPECIAL_FILLS = {'Lake': (30, 90, 150), 'Palace': (112, 90, 40), 'Offices': (84, 74, 122)}
QUARTERS_EXTENT: Box = (0.0, 0.0, 2130.0, 650.0)
QUARTER_DOCKS: Box = (60.0, 110.0, 360.0, 410.0)
QUARTER_PIT: Box = (1240.0, 80.0, 2040.0, 440.0)
QUARTER_TUNNEL: Box = (360.0, 230.0, 1240.0, 290.0)
QUARTER_BUILDERS: Box = (60.0, 520.0, 2040.0, 620.0)
# The way from the Vault's far end to the Builders Quarter.
BUILDERS_WAY = ((2040.0, 260.0), (2090.0, 260.0), (2090.0, 485.0), (30.0, 485.0), (30.0, 570.0), (60.0, 570.0))
DOCK_SIDE = 400.0  # the core's Docks on the Docks Quarter's map, its north and south halves
DOCK_PART = 150.0  # a sector of the Dock Tunnel on it
VAULT_CELL = (200.0, 170.0)  # a sector on the Vault Quarter's map
VAULT_END = 40.0  # the rock past each end of the pit on it
VAULT_ROWS = ('N', 'CN', 'CS', 'S')  # north, the two beside the pit, south
BUILDERS_PART = 120.0  # a sector on the Builders Quarter's map
# The same with layers: a slab of the Vault, a side of a Builders sector, the Docks' deeper layers, and the sector maps.
SLAB_CELL = (100.0, 170.0)
BUILDERS_CELL = (100.0, 140.0)
MIDDLE_LAYER: Box = (750.0, 410.0, 1050.0, 710.0)
LOWER_LAYER: Box = (1150.0, 410.0, 1450.0, 710.0)  # as big as the Middle
DOCKS_SQUARE: Box = (0.0, 0.0, 600.0, 600.0)
# The south sector of the Docks, and a sector of a Vault with quarters (a square: the north ones drawn, the south ones
# mirrored), each 5 blocks by 2.
TEN_BLOCKS = (5, 2)
DOCKS_SOUTH: Box = (0.0, 0.0, 600.0, 240.0)
HALF_SECTOR = 300.0  # its side
PIT_ROCK = 60.0  # the depth of rock of one beside the pit

# The mark of where the Major is, black lines on white in its file.
MAJOR_ICON = ('icons', 'Municipality Raw.webp')
MAJOR_ICON_WIDTHS = (34, 56)  # px, inside its place; a place with no room for the least has it just outside
MAJOR_NAME_ROOM = 22  # px, each side of a place's middle, left for its name


def _centre(box: Box) -> Tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def _is_container(place: str) -> bool:
    """Whether a click on `place` opens a map of sectors or quarters."""
    return place in ALL_QUARTERS or place.startswith(DOME)


@cache
def _dome_quarters(size: int) -> Dict[str, Tuple[CitySector, ...]]:
    """The city's sectors by quarter, cut anew for each size: nothing but the maps knows a sector's quarter."""
    sectors = city_sectors(size)
    parts, done = 0, 0
    for step in (each for each in sorted(city_blocks.SECTORS) if each <= size):
        parts += math.ceil((len(city_sectors(step)) - done) / DOME_QUARTER)
        done = len(city_sectors(step))
    return {f'{DOME} Quarter {number}': group for number, group in enumerate(_cut(sectors, parts), 1)}


def _cut(group: Tuple[CitySector, ...], parts: int) -> List[Tuple[CitySector, ...]]:
    """`group` cut by straight lines into `parts` of about as many sectors each, across its longer side if it can."""
    if parts == 1:
        return [group]
    first = parts // 2
    want = len(group) * first / parts
    cuts = []
    for axis in (lambda s: -s.row, lambda s: -s.column):  # across the maps, and down them
        values = [axis(sector) for sector in group]
        length = max(values) - min(values)
        for line in range(min(values) + 1, max(values) + 1):
            count = sum(value < line for value in values)
            cuts.append((abs(count - want), -length, line, axis))
    _, _, line, axis = min(cuts, key=lambda cut: cut[:3])
    return (_cut(tuple(s for s in group if axis(s) < line), first)
            + _cut(tuple(s for s in group if axis(s) >= line), parts - first))


def _quarter_box(group: Tuple[CitySector, ...]) -> Box:
    """A city's quarter on its maps: the empty places between its sectors are part of it."""
    return _around([_cell(sector) for sector in group], 0.0)


def _cell(sector: CitySector) -> Box:
    """A city's sector on its maps, in metres, turned so that the Vault Tunnel comes from the left and east is up."""
    half = city_blocks.SECTOR / 2
    x, y = -sector.row * city_blocks.SECTOR, -sector.column * city_blocks.SECTOR
    return x - half, y - half, x + half, y + half


def _block_box(sector: CitySector, number: int) -> Box:
    """A block of a city's sector on its map."""
    east, north = (number - 1) % 3 - 1, 1 - (number - 1) // 3
    x0, y0, x1, y1 = _cell(sector)
    x, y = (x0 + x1) / 2 - north * city_blocks.PITCH, (y0 + y1) / 2 - east * city_blocks.PITCH
    half = city_blocks.BLOCK / 2
    return x - half, y - half, x + half, y + half


@cache
def _city_buildings(size: int) -> Dict[Tuple[int, int], List[Box]]:
    """The buildings of the city, as their places on its maps, by the column and row of their sector."""
    found: Dict[Tuple[int, int], List[Box]] = {}
    for building in city_blocks.layout(size).buildings:
        xs, zs = [corner[0] for corner in building.corners], [corner[1] for corner in building.corners]
        cell = round(xs[0] / city_blocks.SECTOR), round(zs[0] / city_blocks.SECTOR)
        found.setdefault(cell, []).append((-max(zs), -max(xs), -min(zs), -min(xs)))
    return found


def _around(boxes: List[Box], margin: float) -> Box:
    return (min(box[0] for box in boxes) - margin, min(box[1] for box in boxes) - margin,
            max(box[2] for box in boxes) + margin, max(box[3] for box in boxes) + margin)


@cache
def _major_icon(width: int) -> pygame.Surface:
    """The Major's mark, its lines in the maps' accent colour and the rest clear."""
    drawing = pygame.image.load(resource_path(*MAJOR_ICON))
    icon = pygame.Surface(drawing.get_size(), pygame.SRCALPHA)
    icon.fill(ACCENT)
    pygame.surfarray.pixels_alpha(icon)[:] = 255 - pygame.surfarray.array3d(drawing)[:, :, 0]
    return pygame.transform.smoothscale(icon, (width, round(width * icon.get_height() / icon.get_width())))


def _side_by_side(box: Box, count: int) -> List[Box]:
    """`box` cut into `count` equal parts from west to east."""
    x0, y0, x1, y1 = box
    width = (x1 - x0) / count
    return [(x0 + k * width, y0, x0 + (k + 1) * width, y1) for k in range(count)]


class HavenMap:
    """The blocks of a haven's map for its size, drawn from the haven's seed. Used as RingMap is by the Stroll: `places`
    are what can be chosen (sectors, or the blocks of one), `choose_at` a click's place, `draw` the map."""

    def __init__(self, seed: int, size: int, name: str = '', sectors_only: bool = False,
                 major: Optional[str] = None) -> None:
        self.seed: int = seed
        self.name: str = name
        self.sectors_only: bool = sectors_only  # the Offices choose a sector and never open its map of blocks
        self.sectors: SectorMaps = SECTOR_LAYOUTS[haven_design(size)]
        self.major: Optional[str] = major  # the sector the Major is in, marked on the way to it
        self.view: str = 'general'  # or the name of the quarter or sector opened
        self._back: List[str] = []  # the maps gone through to it
        self._extent: Box = GENERAL_EXTENT
        self._boxes: List[Tuple[str, Box]] = []
        self._plan: Optional[pygame.Rect] = None  # the drawing's rectangle as last drawn, on the screen
        self._scale: float = 1.0  # pixels a unit of the drawing, and its origin, in the drawing's rectangle
        self._left: float = 0.0
        self._top: float = 0.0
        self._base: Optional[pygame.Surface] = None  # the blueprint, drawn once for a size of drawing
        self._base_size: Optional[Tuple[int, int]] = None
        # each section's part that no layer or section in front of it hides
        self._visible: Dict[str, pygame.mask.Mask] = {}
        self._lit: Optional[Tuple[str, pygame.Surface]] = None  # the lit section and its drawing, kept while it is lit
        self._edges: Dict[str, pygame.Surface] = {}  # the outline of each section's visible part, as drawn for focus
        self._set_view(self.view)

    @property
    def places(self) -> Tuple[str, ...]:
        """What can be chosen now: quarters, sectors, or the blocks of the sector opened."""
        return tuple(dict.fromkeys(name for name, _ in self._boxes))

    def _shows_sectors(self) -> bool:
        """Whether the map shown is one of quarters or sectors, and no sector's blocks."""
        return self.view == 'general' or _is_container(self.view)

    def _city_sector(self, name: str) -> Optional[CitySector]:
        """The sector of the city with that name, None for any other place."""
        if not self.sectors.city:
            return None
        return next((sector for sector in city_sectors(self.sectors.city) if sector.name == name), None)

    def _city_view(self) -> bool:
        """Whether the map shown is one of the city's."""
        return self.view.startswith(DOME) or self._city_sector(self.view) is not None

    def _set_view(self, view: str) -> None:
        self.view = view
        sectors = self.sectors
        city_sector = self._city_sector(view)
        if view == DOME:
            self._boxes = [(quarter, _quarter_box(group))
                           for quarter, group in _dome_quarters(sectors.city).items()]
            # room on the left for the tunnel's mouth
            x0, y0, x1, y1 = _around([box for _, box in self._boxes], 80.0)
            self._extent = (x0 - 620, y0, x1, y1)
        elif view.startswith(DOME):
            group = _dome_quarters(sectors.city)[view]
            self._boxes = [(sector.name, _cell(sector)) for sector in group if not sector.special]
            self._extent = _around([_quarter_box(group)], 80.0)
        elif city_sector is not None:
            self._boxes = [(block_name(view, number), _block_box(city_sector, number))
                           for number in city_sector.built]
            self._extent = _around([_cell(city_sector)], 20.0)
        elif view == 'general':
            if sectors.quarters:
                self._extent = DOME_EXTENT if sectors.city else QUARTERS_EXTENT
            else:
                self._extent = WIDE_EXTENT if sectors.sectors_a_side == 8 else GENERAL_EXTENT
            self._boxes = self._general_blocks()
        elif view in ALL_QUARTERS:
            self._extent, self._boxes = self._quarter_extent(), self._quarter_blocks()
        elif self._tunnel_ends() is not None:
            x0, top, x1, bottom = self._tunnel_box()
            self._extent = (x0 - 60, top - 70, x1 + 60, bottom + 70)
            self._boxes = self._ten_blocks(self._tunnel_box()) if sectors.layered else self._long_blocks()
        elif view.startswith('Docks'):
            box, parts = self._docks_sector()
            self._extent = (box[0] - 40, box[1] - 40, box[2] + 40, box[3] + 40)
            self._boxes = self._ten_blocks(box, parts)
        elif sectors.quarters:
            wide = HALF_SECTOR / 2 if sectors.layered else HALF_SECTOR
            self._extent = (-40.0, -40.0, wide + 40, HALF_SECTOR + 40)
            self._boxes = self._ten_blocks((0.0, 0.0, wide, HALF_SECTOR), self._vault_parts())
        elif sectors.sectors_a_side:
            width = SECTOR_SHAPES[sectors.sectors_a_side].width
            self._extent = (-40.0, -40.0, width + 40, SECTOR_HEIGHT + 40)
            self._boxes = self._sector_blocks()
        else:
            self._extent, self._boxes = self._half_extent(), self._half_blocks()
        self._base = None
        self._lit = None
        self._edges = {}

    def _tunnel_parts(self, name: str) -> int:
        """The sectors of the tunnel `name`."""
        if name == 'Builders':
            return self.sectors.builders_sectors
        own = self.sectors.dock_tunnel_sectors if name == 'Dock Tunnel' else self.sectors.vault_tunnel_sectors
        return own or self.sectors.tunnel_sectors

    def _tunnel_columns(self) -> int:
        """The columns of blocks of the tunnel sector opened."""
        if self.view.startswith('Dock Tunnel') and self.sectors.dock_tunnel_columns:
            return self.sectors.dock_tunnel_columns
        return self.sectors.tunnel_columns

    def _tunnel_ends(self) -> Optional[Tuple[bool, bool]]:
        """Whether the west and the east end of the tunnel sector opened are open, None if the view is no tunnel's."""
        name, _, number = self.view.partition('-')
        number = number.lstrip('NS')
        ends = LONG_OPEN_ENDS.get(name)
        parts = self._tunnel_parts(name)
        if ends is not None and number and int(number) < parts:
            return True, True
        return ends

    def _tunnel_box(self) -> Box:
        """What the tunnel sector opened covers of its tunnel: all of it, or one side."""
        x0, y0, x1, y1 = LONG_BOX
        if not self.sectors.layered:
            return LONG_BOX
        axis = sum(LONG_PIT) / 2
        return (x0, y0, x1, axis) if self.view.partition('-')[2].startswith('N') else (x0, axis, x1, y1)

    def _docks_sector(self) -> Tuple[Box, Tuple[int, int]]:
        """The drawing of the sector of the Docks opened, and the columns and rows of its blocks."""
        if self.view == 'Docks-S' or self.view.startswith(('Docks Middle', 'Docks Lower')):
            return DOCKS_SOUTH, TEN_BLOCKS
        return DOCKS_SQUARE, (3, 3)

    def _builders_part(self) -> Tuple[int, int]:
        """Of a layered haven's Builders: the sectors before the quarter shown on its tunnel, and how many it has."""
        west = self.sectors.builders_west
        return (0, west) if self.view == BUILDERS_QUARTERS[0] else (west, self.sectors.builders_sectors - west)

    def _vault_parts(self) -> Tuple[int, int]:
        """The columns and rows of the blocks of a sector of a Vault with quarters: a slab stands on its end."""
        return (TEN_BLOCKS[1], TEN_BLOCKS[0]) if self.sectors.layered else TEN_BLOCKS

    def enter(self, place: str) -> bool:
        """Opens the map of the quarter or sector chosen: True if `place` was one (and nothing is chosen yet)."""
        # the core's Docks are a single block, chosen as it is; the Offices go no further than a sector
        if (not self._shows_sectors() or place not in self.places or place == 'Docks'
                or (self.sectors_only and not _is_container(place))):
            return False
        self._back.append(self.view)
        self._set_view(place)
        return True

    def leave(self) -> bool:
        """Back to the map this one was opened from: True if there was one."""
        if not self._back:
            return False
        self._set_view(self._back.pop())
        return True

    def _quarter_extent(self) -> Box:
        if self.sectors.layered:
            if self.view == 'Docks Quarter':
                return -40.0, -60.0, DOCK_SIDE + self.sectors.tunnel_sectors * DOCK_PART + 40, MIDDLE_LAYER[3] + 20
            if self.view in VAULT_QUARTERS:
                width, height = SLAB_CELL
                return -60.0, -30.0, 4 * width + 60, len(VAULT_ROWS) * height + 30
            width, height = BUILDERS_CELL
            return -60.0, -90.0, self._builders_part()[1] * width + 60, 2 * height + 40
        if self.view == 'Docks Quarter':
            return -40.0, -60.0, DOCK_SIDE + self.sectors.tunnel_sectors * DOCK_PART + 40, DOCK_SIDE + 60
        if self.view == 'Vault Quarter':
            width, height = VAULT_CELL
            return -40.0, -30.0, self.sectors.sectors_a_side * width + 40, len(VAULT_ROWS) * height + 30
        return -60.0, -150.0, self.sectors.builders_sectors * BUILDERS_PART + 40, 250.0

    def _quarter_blocks(self) -> List[Tuple[str, Box]]:
        """The sectors on the map of a quarter; the core's Docks are its `Docks`."""
        if self.sectors.layered:
            return self._layered_blocks()
        if self.view == 'Docks Quarter':
            half = DOCK_SIDE / 2
            tunnel = [(f'Dock Tunnel-{k + 1}', (DOCK_SIDE + k * DOCK_PART, half - 40,
                                                DOCK_SIDE + (k + 1) * DOCK_PART, half + 40))
                      for k in range(self.sectors.tunnel_sectors)]
            return [('Docks', (0.0, 0.0, DOCK_SIDE, half)), ('Docks-S', (0.0, half, DOCK_SIDE, DOCK_SIDE)), *tunnel]
        if self.view == 'Vault Quarter':
            width, height = VAULT_CELL
            return [(f'Vault-{side}{k + 1}', (k * width, row * height, (k + 1) * width, (row + 1) * height))
                    for row, side in enumerate(VAULT_ROWS) for k in range(self.sectors.sectors_a_side)]
        return [(f'Builders-{k + 1}', (k * BUILDERS_PART, 0.0, (k + 1) * BUILDERS_PART, 100.0))
                for k in range(self.sectors.builders_sectors)]

    def _layered_blocks(self) -> List[Tuple[str, Box]]:
        """The sectors on the map of a quarter of a haven with layers."""
        if self.view == 'Docks Quarter':
            half, high = DOCK_SIDE / 2, 80.0
            upper = [('Docks' if ns + we == 'NW' else f'Docks-{ns}{we}',
                      (column * half, row * half, (column + 1) * half, (row + 1) * half))
                     for row, ns in enumerate('NS') for column, we in enumerate('WE')]
            tunnel = [(f'Dock Tunnel-{ns}{k + 1}', (DOCK_SIDE + k * DOCK_PART, half - high + row * high,
                                                    DOCK_SIDE + (k + 1) * DOCK_PART, half + row * high))
                      for row, ns in enumerate('NS') for k in range(self.sectors.tunnel_sectors)]
            x0, y0, x1, y1 = MIDDLE_LAYER
            middle = (y0 + y1) / 2
            lx0, ly0, lx1, ly1 = LOWER_LAYER
            lower = (ly0 + ly1) / 2
            return [*upper, *tunnel, ('Docks Middle-N', (x0, y0, x1, middle)), ('Docks Middle-S', (x0, middle, x1, y1)),
                    ('Docks Lower-N', (lx0, ly0, lx1, lower)), ('Docks Lower-S', (lx0, lower, lx1, ly1))]
        if self.view in VAULT_QUARTERS:
            width, height = SLAB_CELL
            first = 4 * VAULT_QUARTERS.index(self.view)
            return [(f'Vault-{side}{first + k + 1}', (k * width, row * height, (k + 1) * width, (row + 1) * height))
                    for row, side in enumerate(VAULT_ROWS) for k in range(4)]
        width, height = BUILDERS_CELL
        first, along = self._builders_part()
        return [(f'Builders-{ns}{first + k + 1}', (k * width, row * height, (k + 1) * width, (row + 1) * height))
                for row, ns in enumerate('NS') for k in range(along)]

    def _ten_blocks(self, box: Box, parts: Tuple[int, int] = TEN_BLOCKS) -> List[Tuple[str, Box]]:
        """The blocks of a sector that is `box`, cut in the columns and rows of `parts`, numbered row by row from the
        north, each from west to east."""
        columns, rows = parts
        x0, y0, x1, y1 = box
        width, height = (x1 - x0) / columns, (y1 - y0) / rows
        return [(block_name(self.view, row * columns + i + 1),
                 (x0 + i * width, y0 + row * height, x0 + (i + 1) * width, y0 + (row + 1) * height))
                for row in range(rows) for i in range(columns)]

    def _general_blocks(self) -> List[Tuple[str, Box]]:
        """The sectors on the general map. A tunnel that is no sector goes with its half of a split Vault."""
        if self.sectors.layered:
            docks = QUARTERS[0]
            return ([(docks, QUARTER_DOCKS), (docks, QUARTER_TUNNEL)]
                    + list(zip(VAULT_QUARTERS, _side_by_side(QUARTER_PIT, 4)))
                    + list(zip(BUILDERS_QUARTERS, _side_by_side(QUARTER_BUILDERS, 2)))
                    + ([(DOME, _around([(*DOME_CENTRE, *DOME_CENTRE)], DOME_RADIUS))] if self.sectors.city else []))
        if self.sectors.quarters:
            docks, vault, builders = QUARTERS
            return [(docks, QUARTER_DOCKS), (docks, QUARTER_TUNNEL), (vault, QUARTER_PIT), (builders, QUARTER_BUILDERS)]
        x0, y0, x1, y1 = self._general_pit()
        west_tunnel, east_tunnel = self._general_tunnels()
        if self.sectors.split:
            middle = (x0 + x1) / 2
            own = self.sectors.tunnel_columns
            return [('Docks', GENERAL_DOCKS), ('Vault-West', (x0, y0, middle, y1)),
                    ('Dock Tunnel' if own else 'Vault-West', west_tunnel), ('Vault-East', (middle, y0, x1, y1)),
                    ('Vault Tunnel' if own else 'Vault-East', east_tunnel)]
        boxes = [('Docks', GENERAL_DOCKS)]
        for name, (left, top, right, bottom) in (('Dock Tunnel', west_tunnel), ('Vault Tunnel', east_tunnel)):
            parts = self._tunnel_parts(name)
            length = (right - left) / parts
            boxes += [(f'{name}-{k + 1}' if parts > 1 else name,
                       (left + k * length, top, left + (k + 1) * length, bottom)) for k in range(parts)]
        return boxes + [(f'Vault-{short}', box) for short, box in self._general_vault_sectors()]

    def _general_pit(self) -> Box:
        return WIDE_PIT if self.sectors.sectors_a_side == 8 else GENERAL_PIT

    def _general_tunnels(self) -> Tuple[Box, Box]:
        x0, _, x1, _ = self._general_pit()
        top = (GENERAL_DOCKS[1] + GENERAL_DOCKS[3] - GENERAL_TUNNEL) / 2
        length = x0 - GENERAL_DOCKS[2] if self.sectors.sectors_a_side == 8 else 230.0
        return (GENERAL_DOCKS[2], top, x0, top + GENERAL_TUNNEL), (x1, top, x1 + length, top + GENERAL_TUNNEL)

    def _general_vault_sectors(self) -> List[Tuple[str, Box]]:
        """The Vault's sectors on the general map, by their short names."""
        x0, y0, x1, y1 = self._general_pit()
        across = self.sectors.sectors_a_side
        width, height = (x1 - x0) / across, (y1 - y0) / 2
        return [(f'{side}{k + 1}', (x0 + k * width, y0 + row * height, x0 + (k + 1) * width, y0 + (row + 1) * height))
                for row, side in enumerate('NS') for k in range(across)]

    def _sector_blocks(self) -> List[Tuple[str, Box]]:
        """The blocks of a Vault sector, row by row from the north, each from west to east."""
        shape = SECTOR_SHAPES[self.sectors.sectors_a_side]
        width, height = shape.width / shape.columns, SECTOR_HEIGHT / shape.rows
        name = self.view
        return [(block_name(name, row * shape.columns + i + 1),
                 (i * width, row * height, (i + 1) * width, (row + 1) * height))
                for row in range(shape.rows) for i in range(shape.columns)]

    def _long_blocks(self) -> List[Tuple[str, Box]]:
        """The blocks of a tunnel that is a sector: its north row and its south row, both from west to east."""
        columns = self._tunnel_columns()
        width = (LONG_BOX[2] - LONG_BOX[0]) / columns
        axis = sum(LONG_PIT) / 2
        name = self.view
        return [(block_name(name, row * columns + i + 1), (i * width, top, (i + 1) * width, bottom))
                for row, (top, bottom) in enumerate(((LONG_BOX[1], axis), (axis, LONG_BOX[3]))) for i in range(columns)]

    def _half_box(self, a: float, top: float, b: float, bottom: float) -> Box:
        """A box of a half of the Vault, given from its outer end."""
        inner = HALF_ROCK + self.sectors.pit_columns * HALF_COLUMN
        return (a, top, b, bottom) if self.view == 'Vault-West' else (inner - b, top, inner - a, bottom)

    def _half_extent(self) -> Box:
        inner = HALF_ROCK + self.sectors.pit_columns * HALF_COLUMN
        outer = 0.0 if self.sectors.tunnel_columns else TUNNEL_LENGTH
        return self._half_box(-outer - 20, VAULT_TOP - 60, inner + 20, VAULT_BOTTOM + 60)

    def _half_tunnel(self) -> Box:
        return self._half_box(-TUNNEL_LENGTH, AXIS_Y - TUNNEL_HEIGHT / 2, 0.0, AXIS_Y + TUNNEL_HEIGHT / 2)

    def _half_blocks(self) -> List[Tuple[str, Box]]:
        """The blocks of a half: its north row and its south row, both numbered from west to east, then its tunnel if
        it has it."""
        columns = self.sectors.pit_columns
        name = self.view
        boxes: List[Tuple[str, Box]] = []
        for row, (top, bottom) in enumerate(((VAULT_TOP, AXIS_Y), (AXIS_Y, VAULT_BOTTOM))):
            for i in range(columns):
                column = i if self.view == 'Vault-West' else columns - 1 - i  # counted from the outer end
                left = HALF_ROCK + column * HALF_COLUMN if column else 0.0  # the outer block holds the rock too
                box = self._half_box(left, top, HALF_ROCK + (column + 1) * HALF_COLUMN, bottom)
                boxes.append((f'{name}{row * columns + i + 1}', box))
        if not self.sectors.tunnel_columns:
            boxes.append((f'{name}{2 * columns + 1}', self._half_tunnel()))
        return boxes

    def choose_at(self, position: Tuple[int, int]) -> Optional[str]:
        """The section under `position`, as last drawn, or None."""
        if self._plan is None or not self._plan.collidepoint(position):
            return None
        x = (position[0] - self._plan.left - self._left) / self._scale
        y = (position[1] - self._plan.top - self._top) / self._scale
        return next((name for name, (x0, y0, x1, y1) in self._boxes if x0 <= x <= x1 and y0 <= y <= y1), None)

    def draw(self, surface: pygame.Surface, area: pygame.Rect, focus: Optional[str],
             mouse: Optional[Tuple[int, int]] = None) -> None:
        """The map in `area`: `focus` is the section the keyboard is on, if any; the one under `mouse` is lit."""
        pygame.draw.rect(surface, ROW_FILL, area)
        pygame.draw.rect(surface, ACCENT_DIM, area, 1)
        title = self.name if self.view == 'general' else self.view
        heading = title_font(SECTOR_TITLE_SIZE).render(title, True, TEXT_COLOR)
        surface.blit(heading, (area.left + MARGIN, area.top + MARGIN // 2))
        if self._shows_sectors():
            quarters = self.view == DOME or self.view == 'general' and self.sectors.quarters
            hint = 'Choose a quarter' if quarters else 'Choose a sector'
            if self.view == 'Vault Quarter' or self.view in VAULT_QUARTERS:
                hint += f'. The pit is {excavation.HAVEN_LENGTH:,.0f} x {excavation.HAVEN_WIDTH:,.0f} m'
            surface.blit(title_font(LABEL_SIZE).render(hint, True, FAINT),
                         (area.left + MARGIN + 2, area.top + MARGIN // 2 + heading.get_height()))
        plan = pygame.Rect(area.left + MARGIN, area.top + SECTOR_HEADING_BAND, area.width - 2 * MARGIN,
                           area.height - SECTOR_HEADING_BAND - MARGIN)
        self._plan = plan
        self._fit(plan.size)
        if self._base is None or self._base_size != plan.size:
            self._base = self._render(plan.size)
            self._base_size = plan.size
            self._visible = self._visible_masks(plan.size)
            self._lit = None
            self._edges = {}
        surface.blit(self._base, plan.topleft)
        lit = self.choose_at(mouse) if mouse is not None else None
        if lit is not None:
            if self._lit is None or self._lit[0] != lit:
                overlay = pygame.Surface(plan.size, pygame.SRCALPHA)
                self._visible[lit].to_surface(overlay, setcolor=(ACCENT[0], ACCENT[1], ACCENT[2], LIT_ALPHA),
                                              unsetcolor=(0, 0, 0, 0))
                self._lit = (lit, overlay)
            surface.blit(self._lit[1], plan.topleft)
        if focus is not None:
            surface.blit(self._edge(focus, plan.size), plan.topleft)
        for text, at in self._labels():
            number = text[len(text.rstrip(string.digits)):]
            across = self.sectors.sectors_a_side
            docks = self.view.startswith('Docks')
            city = self._city_sector(self.view) is not None
            sector = city or docks or bool(across) and self.view.startswith('Vault-')
            big = city or docks or across == 3
            size = (SECTOR_NAME_SIZE if big else SPLIT_NAME_SIZE) if sector else LABEL_SIZE
            label = title_font(size).render(number, True, TEXT_COLOR)
            centred = label.get_rect(center=(plan.left + at[0], plan.top + at[1]))
            if sector or self._tunnel_ends() is not None:  # readable over the drawing
                pygame.draw.rect(surface, PIT_FILL, centred.inflate(16, 8))
            surface.blit(label, centred)
        self._draw_major(surface, plan)

    def _holds_major(self, place: str) -> bool:
        """Whether `place` of the map shown is the Major's sector, or the quarter it is in."""
        if self.major is None or place == self.major:
            return place == self.major
        if place == DOME:
            return any(self._holds_major(quarter) for quarter in _dome_quarters(self.sectors.city))
        if place.startswith(DOME):
            return any(sector.name == self.major for sector in _dome_quarters(self.sectors.city)[place])
        if place not in ALL_QUARTERS:
            return False
        view, self.view = self.view, place
        inside = any(name == self.major for name, _ in self._quarter_blocks())
        self.view = view
        return inside

    def _draw_major(self, surface: pygame.Surface, plan: pygame.Rect) -> None:
        """The Major's mark at the top of their place (of the largest part of one drawn in several), clear of its name:
        outside a small place, on the side away from the drawing's middle."""
        marked = [self._rect(box) for name, box in self._boxes if self._holds_major(name)]
        if not marked:
            return
        place = max(marked, key=lambda rect: rect.width * rect.height).move(plan.topleft)
        least, most = MAJOR_ICON_WIDTHS
        tallest = _major_icon(most).get_height() / most  # height over width
        width = min(most, place.width - 8, int((place.height / 2 - MAJOR_NAME_ROOM) / tallest))
        icon = _major_icon(max(width, least))
        if width >= least:
            at = icon.get_rect(midtop=(place.centerx, place.top + 4))
        elif place.centery < plan.centery - 8:
            at = icon.get_rect(midbottom=(place.centerx, place.top - 4))
        else:
            at = icon.get_rect(midtop=(place.centerx, place.bottom + 4))
        pygame.draw.rect(surface, PIT_FILL, at.inflate(4, 4))
        surface.blit(icon, at)

    def _labels(self) -> List[Tuple[str, Tuple[int, int]]]:
        """The numbers shown on the blocks, in pixels of the drawing: at the middle of what each block shows of itself,
        but clear of the pit's buildings where they would hide them."""
        if self._shows_sectors():
            return []  # the names of the quarters and sectors are drawn with the map
        labels = [(name, (round(mask.centroid()[0]), round(mask.centroid()[1])))
                  for name, mask in self._visible.items() if name[-1].isdigit()]
        if self.view in ('Vault-West', 'Vault-East'):
            columns, heights = self.sectors.pit_columns, HALF_LABEL_Y
        elif self._tunnel_ends() is not None and not self.sectors.layered:
            columns, heights = self._tunnel_columns(), LONG_LABEL_Y
        else:
            return labels
        rows = [self._px(0.0, y)[1] for y in heights]  # the pit's numbers stand clear of the buildings at it
        return [(name, (x, rows[i // columns]) if i < 2 * columns else (x, y))
                for i, (name, (x, y)) in enumerate(labels)]

    def _visible_masks(self, size: Tuple[int, int]) -> Dict[str, pygame.mask.Mask]:
        """Each section's part that is not hidden by a layer or a section in front of it, as a mask of the drawing."""
        claimed = pygame.mask.Mask(size)
        masks: Dict[str, pygame.mask.Mask] = {}
        for name, box in self._boxes:
            if self._city_view():  # nothing hides anything there, and there are many
                rect = self._rect(box)
                masks.setdefault(name, pygame.mask.Mask(size)).draw(pygame.mask.Mask(rect.size, fill=True),
                                                                    rect.topleft)
                continue
            shape = pygame.Surface(size, pygame.SRCALPHA)
            if name == DOME:
                pygame.draw.circle(shape, (255, 255, 255, 255), self._px(*DOME_CENTRE),
                                   round(DOME_RADIUS * self._scale))
            else:
                shape.fill((255, 255, 255, 255), self._rect(box))
            visible = pygame.mask.from_surface(shape)
            visible.erase(claimed, (0, 0))
            claimed.draw(visible, (0, 0))
            if name in masks:  # a place of several boxes (the Vault and its tunnels on the general map)
                masks[name].draw(visible, (0, 0))
            else:
                masks[name] = visible
        return masks

    def _edge(self, name: str, size: Tuple[int, int]) -> pygame.Surface:
        """The outline of a section's visible part, 2 px thick, as the keyboard focus draws it."""
        if name not in self._edges:
            visible = self._visible[name]
            inner = visible
            for offset in ((2, 0), (-2, 0), (0, 2), (0, -2)):
                shifted = pygame.mask.Mask(size)
                shifted.draw(visible, offset)
                inner = inner.overlap_mask(shifted, (0, 0))
            edge = visible.copy()
            edge.erase(inner, (0, 0))
            drawing = pygame.Surface(size, pygame.SRCALPHA)
            edge.to_surface(drawing, setcolor=(TEXT_COLOR[0], TEXT_COLOR[1], TEXT_COLOR[2], 255),
                            unsetcolor=(0, 0, 0, 0))
            self._edges[name] = drawing
        return self._edges[name]

    def _fit(self, size: Tuple[int, int]) -> None:
        """Sets the scale and the origin of the drawing to fit `size` pixels, its extent centred."""
        extent = self._extent
        width, height = extent[2] - extent[0], extent[3] - extent[1]
        self._scale = min(size[0] / width, size[1] / height)
        self._left = (size[0] - self._scale * width) / 2.0 - self._scale * extent[0]
        self._top = (size[1] - self._scale * height) / 2.0 - self._scale * extent[1]

    def _px(self, x: float, y: float) -> Tuple[int, int]:
        """A point of the drawing, in pixels from the drawing's rectangle."""
        return round(self._left + x * self._scale), round(self._top + y * self._scale)

    def _rect(self, box: Box) -> pygame.Rect:
        x0, y0 = self._px(box[0], box[1])
        x1, y1 = self._px(box[2], box[3])
        return pygame.Rect(x0, y0, x1 - x0, y1 - y0)

    def _box(self, surface: pygame.Surface, box: Box, fill: Optional[Tuple[int, int, int]],
             outline: Optional[Tuple[int, int, int]], width: int = 1) -> None:
        rect = self._rect(box)
        if fill is not None:
            pygame.draw.rect(surface, fill, rect)
        if outline is not None:
            pygame.draw.rect(surface, outline, rect, width)

    def _render(self, size: Tuple[int, int]) -> pygame.Surface:
        """The blueprint: the grid, and the sectors or the one opened."""
        surface = pygame.Surface(size)
        surface.fill(BACKGROUND)
        x0, y0, x1, y1 = self._extent
        if self.view != 'general' or self.sectors.quarters:
            # the grid fills the panel round a narrow drawing
            x0, y0 = -self._left / self._scale, -self._top / self._scale
            x1, y1 = x0 + size[0] / self._scale, y0 + size[1] / self._scale
        for x in range(int(x0) // 40 * 40, int(x1) + 1, 40):
            pygame.draw.line(surface, GRID, self._px(x, y0), self._px(x, y1))
        for y in range(int(y0) // 40 * 40, int(y1) + 1, 40):
            pygame.draw.line(surface, GRID, self._px(x0, y), self._px(x1, y))
        if self.view == 'general':
            if self.sectors.quarters:
                self._render_quarters(surface)
            else:
                self._render_general(surface)
        elif self.view == DOME:
            self._render_dome(surface)
        elif self.view.startswith(DOME):
            self._render_dome_quarter(surface)
        elif self._city_sector(self.view) is not None:
            self._render_city_sector(surface)
        elif self.view == 'Docks Quarter':
            self._render_docks_quarter(surface)
        elif self.view in VAULT_QUARTERS:
            self._render_slab_quarter(surface)
        elif self.view in BUILDERS_QUARTERS:
            self._render_builders_side(surface)
        elif self.view == 'Vault Quarter':
            self._render_vault_quarter(surface)
        elif self.view == 'Builders Quarter':
            self._render_builders_quarter(surface)
        elif self._tunnel_ends() is not None:
            if self.sectors.layered:
                self._render_tunnel_side(surface)
            else:
                self._render_long(surface)
        elif self.view.startswith('Docks'):
            self._render_docks_sector(surface)
        elif self.sectors.quarters:
            self._render_half_sector(surface)
        elif self.sectors.sectors_a_side:
            self._render_sector(surface)
        else:
            self._render_half(surface)
        return surface

    def _text(self, surface: pygame.Surface, words: str, at: Tuple[float, float], size: int,
              plate: bool = False) -> None:
        """`words` centred on the point `at` of the drawing, on a dark plate to be read over it if `plate`."""
        label = title_font(size).render(words, True, TEXT_COLOR)
        rect = label.get_rect(center=self._px(*at))
        if plate:
            pygame.draw.rect(surface, PIT_FILL, rect.inflate(16, 8))
        surface.blit(label, rect)

    def _line(self, surface: pygame.Surface, a: Tuple[float, float], b: Tuple[float, float]) -> None:
        pygame.draw.line(surface, LINE, self._px(*a), self._px(*b), 3)

    def _dashed(self, surface: pygame.Surface, a: Tuple[float, float], b: Tuple[float, float]) -> None:
        """A border where something goes on."""
        count = max(2, int((abs(b[0] - a[0]) + abs(b[1] - a[1])) / 10))
        for k in range(0, count, 2):
            dash = [(a[0] + (b[0] - a[0]) * i / count, a[1] + (b[1] - a[1]) * i / count) for i in (k, k + 1)]
            pygame.draw.line(surface, FAINT, self._px(*dash[0]), self._px(*dash[1]), 3)

    def _hatched_rock(self, surface: pygame.Surface, box: Box) -> None:
        x0, y0, x1, y1 = box
        surface.set_clip(self._rect(box))
        self._box(surface, box, BACKGROUND, None)
        for k in range(int(x0 - (y1 - y0)), int(x1), 14):
            pygame.draw.line(surface, GRID, self._px(k, y0), self._px(k + 0.7 * (y1 - y0), y1))
        surface.set_clip(None)

    def _render_quarters(self, surface: pygame.Surface) -> None:
        """The quarters as shapes, and the way on from the Vault to the Builders."""
        for a, b in zip(BUILDERS_WAY, BUILDERS_WAY[1:]):
            self._dashed(surface, a, b)
        for name, box in self._boxes:
            if name != DOME:
                self._box(surface, box, PIT_FILL, LINE, 3)
                continue
            self._dashed(surface, (QUARTER_BUILDERS[2], 570.0), (DOME_CENTRE[0] - 150, 570.0))
            for radius, colour, width in ((DOME_RADIUS, PIT_FILL, 0), (DOME_RADIUS, LINE, 3),
                                          (DOME_RADIUS - 14, FAINT, 1)):
                pygame.draw.circle(surface, colour, self._px(*DOME_CENTRE), round(radius * self._scale), width)
        # the Docks and their tunnel are one shape: no wall where they meet
        way_in = self._rect(QUARTER_TUNNEL)
        pygame.draw.rect(surface, PIT_FILL, (way_in.left - 3, way_in.top + 3, 6, way_in.height - 6))
        for name, box in self._boxes:
            x, y = _centre(box)
            if box == QUARTER_DOCKS:
                self._text(surface, name, ((QUARTER_DOCKS[0] + QUARTER_PIT[0]) / 2, QUARTER_DOCKS[1] - 34),
                           SECTOR_NAME_SIZE)
            elif name in VAULT_QUARTERS:  # too narrow for the name in a line
                words = name.split()
                for i, word in enumerate(words):
                    self._text(surface, word, (x, y + (i - (len(words) - 1) / 2) * 36), SPLIT_NAME_SIZE)
            elif box != QUARTER_TUNNEL:
                self._text(surface, name, (x, y), SECTOR_NAME_SIZE)

    def _city_cell(self, surface: pygame.Surface, sector: CitySector, outlined: bool = False) -> None:
        """A sector of the city: the buildings of its built blocks as they stand, and its parks."""
        self._box(surface, _cell(sector), PIT_FILL, None)
        if sector.special:
            x0, y0, x1, y1 = _cell(sector)
            inset = city_blocks.STREET
            self._box(surface, (x0 + inset, y0 + inset, x1 - inset, y1 - inset), SPECIAL_FILLS[sector.special],
                      FAINT)
            return
        for number in range(1, 10):
            if number not in sector.built:
                self._box(surface, _block_box(sector, number), PARK, PARK_LINE)
        for box in _city_buildings(self.sectors.city)[(sector.column, sector.row)]:
            self._box(surface, box, BLOCK, FAINT if outlined else None)

    def _render_dome(self, surface: pygame.Surface) -> None:
        """The whole city by its quarters, and the way in from the Vault."""
        quarters = _dome_quarters(self.sectors.city)
        for group in quarters.values():
            self._box(surface, _quarter_box(group), QUARTER_FILL, None)
            for sector in group:
                self._city_cell(surface, sector)
                self._box(surface, _cell(sector), None, STREET)
        step = city_blocks.SECTOR
        for name, group in quarters.items():
            self._box(surface, _quarter_box(group), None, LINE, 3)
            at = _centre(_quarter_box(group))
            label = title_font(SPLIT_NAME_SIZE).render(name.split()[-1], True, TEXT_COLOR)
            centred = label.get_rect(center=self._px(*at))
            pygame.draw.rect(surface, PIT_FILL, centred.inflate(16, 8))
            surface.blit(label, centred)
        mouth = min(_cell(sector)[0] for group in quarters.values() for sector in group if sector.column == 0)
        edge = min(_cell(sector)[0] for group in quarters.values() for sector in group)
        self._line(surface, (edge - 2 * step, 0.0), (mouth, 0.0))
        self._text(surface, 'From the Vault Tunnel', (edge - step, -0.4 * step), LABEL_SIZE, True)

    def _render_dome_quarter(self, surface: pygame.Surface) -> None:
        """A quarter of the city, its sectors by their names."""
        group = _dome_quarters(self.sectors.city)[self.view]
        self._box(surface, _quarter_box(group), QUARTER_FILL, LINE, 3)
        for sector in group:
            self._city_cell(surface, sector)
            self._box(surface, _cell(sector), None, LINE, 2)
            self._text(surface, sector.special or sector.name, _centre(_cell(sector)), LABEL_SIZE, True)

    def _render_city_sector(self, surface: pygame.Surface) -> None:
        """A sector of the city, to choose one of its built blocks."""
        sector = self._city_sector(self.view)
        assert sector is not None, "The view is a sector of the city"
        self._city_cell(surface, sector, True)
        for number in range(1, 10):
            if number not in sector.built:
                self._text(surface, 'Park', _centre(_block_box(sector, number)), LABEL_SIZE, True)

    def _render_docks_quarter(self, surface: pygame.Surface) -> None:
        """The Docks, the core with its city since it is a single block, the sectors of their tunnel and, with layers,
        the deeper ones."""
        layered = self.sectors.layered
        for name, box in self._boxes:
            self._box(surface, box, PIT_FILL, None)
            if name == 'Docks':
                self._box(surface, box, BACKGROUND, None)
                self._city(surface, box, random.Random(seeds.derive(self.seed, 'docks', 1)))
            self._box(surface, box, None, LINE, 3)
            core = ('NW' if layered else 'N') if name == 'Docks' else ''
            short = core or name.rpartition('-')[2]
            if short:
                self._text(surface, short, _centre(box), SECTOR_NAME_SIZE, name == 'Docks')
        self._text(surface, 'Docks', (DOCK_SIDE / 2, -32.0), SECTOR_NAME_SIZE)
        length = self.sectors.tunnel_sectors * DOCK_PART
        self._text(surface, 'Dock Tunnel', (DOCK_SIDE + length / 2, DOCK_SIDE / 2 - (120 if layered else 80)),
                   SECTOR_NAME_SIZE)
        if layered:
            for words, box in (('Middle Layer', MIDDLE_LAYER), ('Lower Layer', LOWER_LAYER)):
                self._text(surface, words, (_centre(box)[0], box[1] - 30), SECTOR_NAME_SIZE)

    def _render_vault_quarter(self, surface: pygame.Surface) -> None:
        """The rock and the pit, to scale, with the sectors as lines over them."""
        width, height = VAULT_CELL
        across = self.sectors.sectors_a_side
        full, middle = across * width, len(VAULT_ROWS) * height / 2
        self._hatched_rock(surface, (0.0, 0.0, full, 2 * middle))
        half = (full - 2 * VAULT_END) * excavation.HAVEN_WIDTH / excavation.HAVEN_LENGTH / 2
        self._box(surface, (VAULT_END, middle - half, full - VAULT_END, middle + half), PIT_FILL, LINE, 2)
        for k in range(across + 1):
            self._line(surface, (k * width, 0.0), (k * width, 2 * middle))
        for k in range(len(VAULT_ROWS) + 1):
            self._line(surface, (0.0, k * height), (full, k * height))
        for name, box in self._boxes:
            self._text(surface, name.partition('-')[2], _centre(box), SECTOR_NAME_SIZE)

    def _render_slab_quarter(self, surface: pygame.Surface) -> None:
        """A quarter of a Vault of slabs: the rock and its length of the pit, each pair of slabs between heavier
        lines."""
        width, height = SLAB_CELL
        number = VAULT_QUARTERS.index(self.view)
        full, middle = 4 * width, len(VAULT_ROWS) * height / 2
        self._hatched_rock(surface, (0.0, 0.0, full, 2 * middle))
        # across the pit to the scale of the whole Vault's length
        half = (4 * full - 2 * VAULT_END) * excavation.HAVEN_WIDTH / excavation.HAVEN_LENGTH / 2
        west, east = number == 0, number == len(VAULT_QUARTERS) - 1
        left, right = (VAULT_END if west else 0.0), (full - VAULT_END if east else full)
        self._box(surface, (left, middle - half, right, middle + half), PIT_FILL, None)
        for y in (middle - half, middle + half):
            self._line(surface, (left, y), (right, y))
        for x, wall in ((left, west), (right, east)):
            if wall:
                self._line(surface, (x, middle - half), (x, middle + half))
        for k in range(5):
            heavy = k % 2 == 0
            pygame.draw.line(surface, LINE if heavy else FAINT, self._px(k * width, 0.0),
                             self._px(k * width, 2 * middle), 3 if heavy else 1)
        for k in range(len(VAULT_ROWS) + 1):
            self._line(surface, (0.0, k * height), (full, k * height))
        for name, box in self._boxes:
            self._text(surface, name.partition('-')[2], _centre(box), SPLIT_NAME_SIZE, True)

    def _render_builders_side(self, surface: pygame.Surface) -> None:
        """One of the two Builders' quarters: a length of the tunnel, a sector on each side."""
        width, height = BUILDERS_CELL
        full = self._builders_part()[1] * width
        west = self.view == BUILDERS_QUARTERS[0]
        self._dashed(surface, (-60.0, height), (0.0, height))
        if west:  # the tunnel goes on into the other quarter
            self._dashed(surface, (full, height), (full + 60, height))
        for name, box in self._boxes:
            self._box(surface, box, PIT_FILL, LINE, 2)
            self._text(surface, name.partition('-')[2], _centre(box), SPLIT_NAME_SIZE)
        self._text(surface, 'From the Vault' if west else 'From Builders West', (100.0, -40.0), LABEL_SIZE)

    def _render_builders_quarter(self, surface: pygame.Surface) -> None:
        """The long tunnel, from the Vault on."""
        self._dashed(surface, (-60.0, 50.0), (0.0, 50.0))
        for name, box in self._boxes:
            self._box(surface, box, PIT_FILL, LINE, 3)
            self._text(surface, name.partition('-')[2], _centre(box), SECTOR_NAME_SIZE)
        self._text(surface, 'From the Vault', (100.0, -40.0), LABEL_SIZE)

    def _render_docks_sector(self, surface: pygame.Surface) -> None:
        """A sector of the Docks beside the core's: a city cut into its blocks by lines over it."""
        whole, _ = self._docks_sector()
        key = 'south' if self.view == 'Docks-S' else self.view
        self._box(surface, whole, BACKGROUND, None)
        self._city(surface, whole, random.Random(seeds.derive(self.seed, 'docks', key)))
        for _, box in self._boxes:
            self._box(surface, box, None, LINE, 3)

    def _render_tunnel_side(self, surface: pygame.Surface) -> None:
        """One side of a tunnel: that half of the whole tunnel's drawing, cut into its blocks."""
        box = self._tunnel_box()
        whole = surface.copy()
        self._render_long(whole)
        part = self._rect(box)
        surface.blit(whole, part.topleft, part)
        for _, block in self._boxes:
            self._box(surface, block, None, LINE, 3)

    def _render_half_sector(self, surface: pygame.Surface) -> None:
        """A sector of a Vault with quarters, square or a slab of half its width: all rock with its streets, or, beside
        the pit, a row of buildings in the rock and those of the pit."""
        short = self.view.partition('-')[2]
        side = short.rstrip(string.digits)
        column = int(short[len(side):])
        north, central = side.endswith('N'), side.startswith('C')
        west_wall, east_wall = column == 1, column == self.sectors.sectors_a_side
        rng = random.Random(seeds.derive(self.seed, 'vault', self.view))
        size = HALF_SECTOR
        wide_end = size / 2 if self.sectors.layered else size

        def box(a: float, top: float, b: float, bottom: float) -> Box:
            """Given for a north sector."""
            return (a, top, b, bottom) if north else (a, size - bottom, b, size - top)

        self._hatched_rock(surface, (0.0, 0.0, wide_end, size))
        left, right = (30.0 if west_wall else 8.0), (wide_end - 30.0 if east_wall else wide_end - 8.0)
        start, end = 22.0 if west_wall else 0.0, wide_end - 22.0 if east_wall else wide_end
        beside_pit: List[Tuple[float, float]] = []

        def row(top: float, bottom: float, at_pit: bool = False) -> None:
            x = left
            while x < right - 10:
                step = rng.randint(16, 28)
                if rng.random() < 0.82:
                    wide = min(x + step - 4, right)
                    self._box(surface, box(x, top, wide, bottom), BLOCK, FAINT)
                    if at_pit:
                        beside_pit.append((x, wide - x))
                x += step

        if central:
            row(6.0, 28.0)
            row(34.0, PIT_ROCK, True)
            self._box(surface, box(start, PIT_ROCK, end, size), PIT_FILL, LINE)
            for x, broad in beside_pit:
                if rng.random() < 0.5:
                    self._box(surface, box(x, PIT_ROCK, x + broad, PIT_ROCK + rng.randint(10, 24)), BLOCK, FAINT)
            clear = PIT_ROCK + 30  # of the buildings that reach into the pit
            high = (size - 8 - clear - 3 * 10) / 4
            for top in (clear + k * (high + 10) for k in range(4)):
                x = left
                while x < right - 16:
                    step = rng.randint(24, 40)
                    if rng.random() < 0.8:
                        tall = rng.uniform(0.55, 1.0) * high
                        y = top + rng.uniform(0.0, high - tall)
                        self._box(surface, box(x, y, min(x + step - 9, right), y + tall), BLOCK, FAINT)
                    x += step
        else:
            for top in (0.0, size / 3, 2 * size / 3):
                street = top + size / 6
                self._box(surface, box(start, street - 5, end, street + 5), STREET, LINE)
                row(top + 7, street - 9)
                row(street + 9, top + size / 3 - 5)
        outer, inner = (0.0, size) if north else (size, 0.0)
        for a, b, solid in (((0.0, outer), (wide_end, outer), not central), ((0.0, 0.0), (0.0, size), west_wall),
                            ((wide_end, 0.0), (wide_end, size), east_wall), ((0.0, inner), (wide_end, inner), False)):
            (self._line if solid else self._dashed)(surface, a, b)
        columns, rows = self._vault_parts()
        for k in range(1, columns):
            self._line(surface, (k * wide_end / columns, 0.0), (k * wide_end / columns, size))
        for k in range(1, rows):
            self._line(surface, (0.0, k * size / rows), (wide_end, k * size / rows))

    def _render_general(self, surface: pygame.Surface) -> None:
        """The sectors as shapes: the Docks with their city, the pit, and the tunnels that join them, with no wall
        where a tunnel that is no sector meets the pit (the tunnel is the way in)."""
        pit = self._general_pit()
        tunnels = self._general_tunnels()
        x0, y0, x1, y1 = pit
        for box in (GENERAL_DOCKS, *tunnels, pit):
            self._box(surface, box, PIT_FILL, LINE, 3)
        self._box(surface, GENERAL_DOCKS, BACKGROUND, None)
        self._city(surface, GENERAL_DOCKS, random.Random(seeds.derive(self.seed, 'docks', 1)))
        self._box(surface, GENERAL_DOCKS, None, LINE, 3)
        for x in () if self.sectors.tunnel_columns else (x0, x1):
            pygame.draw.line(surface, PIT_FILL, self._px(x, tunnels[0][1] + 1), self._px(x, tunnels[0][3] - 1), 7)
        names: List[Tuple[str, Box, int]] = [('Docks', GENERAL_DOCKS, SECTOR_NAME_SIZE)]
        if self.sectors.split:
            middle = (x0 + x1) / 2
            pygame.draw.line(surface, LINE, self._px(middle, y0), self._px(middle, y1), 3)
            names += [('Vault-West', (x0, y0, middle, y1), SPLIT_NAME_SIZE),
                      ('Vault-East', (middle, y0, x1, y1), SPLIT_NAME_SIZE)]
            if self.sectors.tunnel_columns:
                names += [(name, box, SPLIT_NAME_SIZE)
                          for name, box in zip(('Dock Tunnel', 'Vault Tunnel'), tunnels)]
        else:
            for name, box in self._general_blocks()[1:]:  # all but the Docks, which are drawn
                self._box(surface, box, None, LINE, 3)
            names += [(short, box, SECTOR_NAME_SIZE) for short, box in self._general_vault_sectors()]
            names.append(('Vault', (x0, y0 - 72, x1, y0), SECTOR_NAME_SIZE))  # the title of the sectors, above them
            for name, box in zip(('Dock Tunnel', 'Vault Tunnel'), tunnels):
                parts = self._tunnel_parts(name)
                if parts == 1:
                    names.append((name, box, SPLIT_NAME_SIZE))
                    continue
                names.append((name, (box[0], box[1] - 60, box[2], box[1]), SPLIT_NAME_SIZE))  # the title of the parts
                length = (box[2] - box[0]) / parts
                for k in range(parts):
                    part = (box[0] + k * length, box[1], box[0] + (k + 1) * length, box[3])
                    names.append((str(k + 1), part, SPLIT_NAME_SIZE))
        def fitted(name: str, box: Box, size: int) -> int:
            """The size of `name` that fits the width of its place, the requested one if it does."""
            while size > SMALLEST_NAME_SIZE and title_font(size).size(name)[0] > self._rect(box).width - 16:
                size -= 2
            return size

        # the numbers of a kind of sector are all of one size, the smallest that fits the narrowest
        numbers = {size: min(fitted(name, box, size) for name, box, other in names if len(name) <= 3 and other == size)
                   for size in {size for name, _, size in names if len(name) <= 3}}
        for name, box, size in names:
            room = self._rect(box).width - 16
            label = title_font(numbers[size] if len(name) <= 3 else fitted(name, box, size)).render(
                name, True, TEXT_COLOR)
            at = label.get_rect(center=self._px(*_centre(box)))
            if label.get_width() > room:  # still too long: above its place, like a title, on the side with room
                at.midbottom = self._px(_centre(box)[0], box[1] - 6)
                at.left = self._rect(box).left
            if name == 'Docks':
                pygame.draw.rect(surface, PIT_FILL, at.inflate(16, 8))  # readable over the buildings
            surface.blit(label, at)

    def _tunnel(self, surface: pygame.Surface, box: Box, rng: random.Random) -> None:
        """A tunnel of the Vault: rock, hatched, with its buildings in two rows and a street between them."""
        x0, y0, x1, y1 = box
        surface.set_clip(self._rect(box))
        self._box(surface, box, BACKGROUND, None)
        for k in range(-200, 400, 14):
            pygame.draw.line(surface, GRID, self._px(x0 + k, y0), self._px(x0 + k + 70, y1))
        middle = (y0 + y1) / 2
        for top, bottom in ((y0 + 8, middle - 8), (middle + 8, y1 - 8)):
            x = x0 + 8
            while x < x1 - 8:
                step = rng.randint(22, 37)
                if rng.random() < 0.8:
                    self._box(surface, (x, top, min(x + step - 5, x1 - 8), bottom), BLOCK, FAINT)
                x += step
        self._box(surface, (x0 + 4, middle - 6, x1 - 4, middle + 6), STREET, LINE)
        surface.set_clip(None)
        self._box(surface, box, None, LINE, 3)

    def _render_half(self, surface: pygame.Surface) -> None:
        """A half of the split Vault: the rock round its part of the pit, its buildings and streets, and its tunnel."""
        columns = self.sectors.pit_columns
        west = self.view == 'Vault-West'
        side = 'west' if west else 'east'
        rng = random.Random(seeds.derive(self.seed, 'vault', side))
        inner = HALF_ROCK + columns * HALF_COLUMN
        top_edge, bottom_edge = VAULT_TOP, VAULT_BOTTOM
        rock = self._half_box(0.0, top_edge, inner, bottom_edge)
        surface.set_clip(self._rect(rock))
        self._box(surface, rock, BACKGROUND, None)
        for k in range(-400, 1200, 14):
            pygame.draw.line(surface, GRID, self._px(rock[0] + k, top_edge), self._px(rock[0] + k + 200, bottom_edge))
        beside_pit: List[Tuple[float, float, bool]] = []  # the buildings of the rows at the pit: x, width, above it
        for top, bottom in ((top_edge + 8, PIT_TOP - 8), (PIT_BOTTOM + 8, bottom_edge - 8)):
            middle = (top + bottom) / 2
            for row_top, row_bottom in ((top, middle - 3), (middle + 3, bottom)):
                x = 8.0
                while x < inner - 8:
                    step = rng.randint(22, 37)
                    if rng.random() < 0.8:
                        self._box(surface, self._half_box(x, row_top, min(x + step - 5, inner - 4), row_bottom),
                                  BLOCK, FAINT)
                        if row_bottom == PIT_TOP - 8 or row_top == PIT_BOTTOM + 8:
                            beside_pit.append((x, step - 5, row_bottom == PIT_TOP - 8))
                    x += step
        for top in (240.0, 466.0):
            self._box(surface, self._half_box(8.0, top, inner + 20, top + 14), STREET, LINE)
        for column in range(1, columns, 2):
            x = HALF_ROCK + column * HALF_COLUMN
            self._box(surface, self._half_box(x - 6, top_edge + 8, x + 6, bottom_edge - 8), STREET, LINE)
        surface.set_clip(None)
        self._box(surface, self._half_box(HALF_ROCK, PIT_TOP, inner, PIT_BOTTOM), PIT_FILL, LINE)
        for x, width, above in beside_pit:
            if rng.random() < 0.6 and HALF_ROCK <= x < inner - width:
                ext = rng.randint(16, 34)
                y = PIT_TOP - 8 if above else PIT_BOTTOM + 8 - ext
                self._box(surface, self._half_box(x, y, x + width, y + ext), BLOCK, FAINT)

        def at(x: float) -> float:
            return x if west else inner - x

        for a, b in (((0.0, top_edge), (inner, top_edge)), ((0.0, bottom_edge), (inner, bottom_edge)),
                     ((0.0, top_edge), (0.0, bottom_edge))):  # no wall at the inner end, where the Vault goes on
            pygame.draw.line(surface, LINE, self._px(at(a[0]), a[1]), self._px(at(b[0]), b[1]), 3)
        for y in range(int(top_edge), int(bottom_edge), 24):  # the dashed border with the other half
            pygame.draw.line(surface, FAINT, self._px(at(inner), y), self._px(at(inner), min(y + 12, bottom_edge)), 3)
        if not self.sectors.tunnel_columns:
            self._tunnel(surface, self._half_tunnel(), random.Random(seeds.derive(self.seed, 'tunnel', side)))
        pygame.draw.line(surface, LINE, self._px(at(0.0), AXIS_Y), self._px(at(inner), AXIS_Y), 3)
        for column in range(1, columns):
            x = at(HALF_ROCK + column * HALF_COLUMN)
            pygame.draw.line(surface, LINE, self._px(x, top_edge - 50), self._px(x, bottom_edge + 50), 3)

    def _render_sector(self, surface: pygame.Surface) -> None:
        """A sector of a Vault of many: rock, streets and buildings down to the pit, some reaching into it, and
        others standing alone in it. Its walls are solid where they are the Vault's, dashed where the Vault goes on
        into the next sector."""
        across = self.sectors.sectors_a_side
        shape = SECTOR_SHAPES[across]
        north, column = self.view[-2] == 'N', int(self.view[-1])
        west_wall, east_wall = column == 1, column == across
        rng = random.Random(seeds.derive(self.seed, 'vault', self.view.lower()))
        width, side, wall = shape.width, SECTOR_HEIGHT, shape.wall

        def box(a: float, top: float, b: float, bottom: float) -> Box:
            """Given for a north sector."""
            return (a, top, b, bottom) if north else (a, side - bottom, b, side - top)

        rock = (0.0, 0.0, width, side)
        surface.set_clip(self._rect(rock))
        self._box(surface, rock, BACKGROUND, None)
        for k in range(-700, int(width), 14):
            pygame.draw.line(surface, GRID, self._px(k, 0.0), self._px(k + 400, side))
        surface.set_clip(None)
        left, right = (wall + 8 if west_wall else 8.0), (width - wall - 8 if east_wall else width - 8.0)
        built = side - shape.pit
        beside_pit: List[Tuple[float, float]] = []

        def row(top: float, bottom: float, at_pit: bool) -> None:
            x = left
            while x < right - 16:
                step = rng.randint(30, 50)
                if rng.random() < 0.82:
                    wide = min(x + step - 7, right)
                    self._box(surface, box(x, top, wide, bottom), BLOCK, FAINT)
                    if at_pit:
                        beside_pit.append((x, wide - x))
                x += step

        start, end = wall if west_wall else 0.0, width - wall if east_wall else width
        depth = built / SECTOR_STREETS  # of the rock that goes with a street
        for k in range(SECTOR_STREETS):
            top = k * depth
            street = top + depth / 2
            self._box(surface, box(start, street - 9, end, street + 9), STREET, LINE)
            row(top + 12, street - 16, False)
            last = k == SECTOR_STREETS - 1
            row(street + 16, built if last else top + depth - 8, last)
        self._box(surface, box(start, built, end, side), PIT_FILL, LINE)
        for x, broad in beside_pit:
            if rng.random() < 0.45:
                self._box(surface, box(x, built, x + broad, built + rng.randint(14, 34)), BLOCK, FAINT)
        clear = built + 46  # of the buildings that reach into the pit
        high = (side - 12 - clear - 14) / 2
        for top in (clear, clear + high + 14):
            x = left
            while x < right - 30:
                step = rng.randint(44, 76)
                if rng.random() < 0.8:
                    tall = rng.uniform(0.55, 1.0) * high
                    y = top + rng.uniform(0.0, high - tall)
                    self._box(surface, box(x, y, min(x + step - 18, right), y + tall), BLOCK, FAINT)
                x += step
        outer, inner = (0.0, side) if north else (side, 0.0)
        for a, b, solid in (((0.0, outer), (width, outer), True), ((0.0, 0.0), (0.0, side), west_wall),
                            ((width, 0.0), (width, side), east_wall), ((0.0, inner), (width, inner), False)):
            if solid:
                pygame.draw.line(surface, LINE, self._px(*a), self._px(*b), 3)
                continue
            for k in range(0, 30, 2):
                dash = [(a[0] + (b[0] - a[0]) * i / 30, a[1] + (b[1] - a[1]) * i / 30) for i in (k, k + 1)]
                pygame.draw.line(surface, FAINT, self._px(*dash[0]), self._px(*dash[1]), 3)
        for k in range(1, shape.columns):
            x = k * width / shape.columns
            pygame.draw.line(surface, LINE, self._px(x, 0.0), self._px(x, side), 3)
        for k in range(1, shape.rows):
            y = k * side / shape.rows
            pygame.draw.line(surface, LINE, self._px(0.0, y), self._px(width, y), 3)

    def _render_long(self, surface: pygame.Surface) -> None:
        """A tunnel that is a sector: rock, two rows of buildings and a street on each side of its pit."""
        columns = self._tunnel_columns()
        x0, y0, x1, y1 = LONG_BOX
        pit_top, pit_bottom = LONG_PIT
        ends = self._tunnel_ends()
        assert ends is not None
        west_open, east_open = ends
        rng = random.Random(seeds.derive(self.seed, self.view.lower()))
        surface.set_clip(self._rect(LONG_BOX))
        self._box(surface, LONG_BOX, BACKGROUND, None)
        for k in range(-300, int(x1), 14):
            pygame.draw.line(surface, GRID, self._px(k, y0), self._px(k + 170, y1))
        left = 8.0 if west_open else LONG_END
        right = x1 - (8.0 if east_open else LONG_END)
        for top, bottom in ((y0 + 8, pit_top - 6), (pit_bottom + 6, y1 - 8)):
            middle = (top + bottom) / 2
            for row_top, row_bottom in ((top, middle - 9), (middle + 9, bottom)):
                x = left
                while x < right - 8:
                    step = rng.randint(22, 37)
                    if rng.random() < 0.8:
                        self._box(surface, (x, row_top, min(x + step - 5, right), row_bottom), BLOCK, FAINT)
                    x += step
            self._box(surface, (left, middle - 6, right, middle + 6), STREET, LINE)
        width = (x1 - x0) / columns
        for column in range(1, columns, 2):
            x = column * width
            self._box(surface, (x - 6, y0 + 8, x + 6, y1 - 8), STREET, LINE)
        surface.set_clip(None)
        self._box(surface, (x0 if west_open else LONG_END, pit_top, x1 if east_open else x1 - LONG_END, pit_bottom),
                  PIT_FILL, LINE)
        for y in (y0, y1):
            pygame.draw.line(surface, LINE, self._px(x0, y), self._px(x1, y), 3)
        for x, open_end in ((x0, west_open), (x1, east_open)):
            if not open_end:
                pygame.draw.line(surface, LINE, self._px(x, y0), self._px(x, y1), 3)
                continue
            for y in range(int(y0), int(y1), 20):
                pygame.draw.line(surface, FAINT, self._px(x, y), self._px(x, min(y + 10, y1)), 3)
        axis = (pit_top + pit_bottom) / 2
        pygame.draw.line(surface, LINE, self._px(x0, axis), self._px(x1, axis), 3)
        for column in range(1, columns):
            pygame.draw.line(surface, LINE, self._px(column * width, y0 - 40), self._px(column * width, y1 + 40), 3)

    def _city(self, surface: pygame.Surface, box: Box, rng: random.Random) -> None:
        """A city in `box`: blocks of many sizes between two big streets that cross it, and some empty lots."""
        x0, y0, x1, y1 = box
        blocks: List[Box] = []

        def cut(a: float, b: float, c: float, d: float) -> None:
            width, height = c - a, d - b
            if width < 16 or height < 12:
                blocks.append((a, b, c, d))
                return
            if width >= height:
                m = a + width * rng.uniform(0.3, 0.7)
                cut(a, b, m, d)
                cut(m + 3, b, c, d)
            else:
                m = b + height * rng.uniform(0.3, 0.7)
                cut(a, b, c, m)
                cut(a, m + 3, c, d)

        sx = x0 + (x1 - x0) * rng.uniform(0.35, 0.65)
        sy = y0 + (y1 - y0) * rng.uniform(0.35, 0.65)
        for quarter in ((x0 + 4, y0 + 4, sx - 7, sy - 7), (sx + 7, y0 + 4, x1 - 4, sy - 7),
                        (x0 + 4, sy + 7, sx - 7, y1 - 4), (sx + 7, sy + 7, x1 - 4, y1 - 4)):
            cut(*quarter)
        for a, b, c, d in blocks:
            if rng.random() < 0.15:
                continue
            self._box(surface, (a + 3, b + 3, c - 3, d - 3), BLOCK, FAINT)
        for street in ((sx - 7, y0, sx + 7, y1), (x0, sy - 7, x1, sy + 7)):
            self._box(surface, street, STREET, LINE)
