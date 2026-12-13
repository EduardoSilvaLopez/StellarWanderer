"""The map of a haven (an outpost of size 7 and up, see Outpost.chat_sections), shown in the Stroll in place of the
rings of a portal base. A blueprint of a city, first showing the sectors: the Docks, one block, drawn with their
buildings; the Vault, split in Vault-West and Vault-East (a convention of the map) or in eight or sixteen sectors,
with buildings set into the rock round the pit and reaching into it; and the tunnels, part of the Vault or sectors of
their own, one or four in each. What a size shows is in SECTOR_LAYOUTS, with the blocks of Outpost.HAVEN_BLOCKS. A
click on a sector opens the map of its blocks (`enter`, `leave`), except on the Docks, which it chooses. The streets
and buildings are drawn from the seed of the haven. A click chooses the block under the mouse, which is lit; the
keyboard focus outlines one. Sketches: temp/ideas, a folder for each size."""

from __future__ import annotations
import random
import string
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import pygame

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


# What a haven has beside the Docks: a Vault split in two halves, with `pit_columns` columns of two blocks each, or of
# `sectors_a_side` sectors to each side of the pit. A tunnel goes with its half, or is `tunnel_sectors` sectors, each
# with `tunnel_columns` columns of two blocks.
@dataclass(frozen=True)
class SectorMaps:
    pit_columns: int = 0
    split: bool = False
    sectors_a_side: int = 0
    tunnel_columns: int = 0
    tunnel_sectors: int = 1


SECTOR_LAYOUTS: Dict[int, SectorMaps] = {
    7: SectorMaps(4, split=True), 8: SectorMaps(4, split=True, tunnel_columns=5),
    9: SectorMaps(sectors_a_side=4, tunnel_columns=5),
    10: SectorMaps(sectors_a_side=8, tunnel_columns=5, tunnel_sectors=4)}
SECTOR_LAYOUTS[11] = SECTOR_LAYOUTS[12] = SECTOR_LAYOUTS[10]  # until sizes 11 and 12 are designed


# A sector of a Vault of many: a rectangle of blocks with the deep pit along its inner side, drawn as a north one and
# mirrored for a south one.
@dataclass(frozen=True)
class VaultSector:
    width: float
    columns: int  # of blocks
    rows: int
    pit: float  # its depth
    wall: float  # the thickness of the rock at an end of the Vault


SECTOR_SHAPES: Dict[int, VaultSector] = {4: VaultSector(600.0, 3, 3, 230.0, 36.0),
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
# A tunnel sector: a long thin pit, with rock and buildings on both sides. An open end goes on into the next sector.
LONG_BOX: Box = (0.0, 0.0, 1200.0, 250.0)
LONG_PIT = (106.0, 144.0)  # its top and bottom
LONG_END = 30.0  # the rock at a closed end
# west, east; of a tunnel of several sectors, those of the last one
LONG_OPEN_ENDS: Dict[str, Tuple[bool, bool]] = {'dock tunnel': (True, True), 'vault tunnel': (True, False)}
LONG_LABEL_Y = (LONG_PIT[0] - 8, LONG_PIT[1] + 8)


def _centre(box: Box) -> Tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


class HavenMap:
    """The blocks of a haven's map for its size, drawn from the haven's seed. Used as RingMap is by the Stroll: `places`
    are what can be chosen (sectors, or the blocks of one), `choose_at` a click's place, `draw` the map."""

    def __init__(self, seed: int, size: int, name: str = '', sectors_only: bool = False) -> None:
        self.seed: int = seed
        self.name: str = name
        self.sectors_only: bool = sectors_only  # the Offices choose a sector and never open its map of blocks
        self.sectors: SectorMaps = SECTOR_LAYOUTS[haven_design(size)]
        self.view: str = 'general'  # or the name of the sector opened, in lower case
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
        """What can be chosen now: the sectors, or the blocks of the sector opened."""
        return tuple(dict.fromkeys(name for name, _ in self._boxes))

    def _set_view(self, view: str) -> None:
        self.view = view
        if view == 'general':
            self._extent = WIDE_EXTENT if self.sectors.sectors_a_side == 8 else GENERAL_EXTENT
            self._boxes = self._general_blocks()
        elif self._tunnel_ends() is not None:
            self._extent = (LONG_BOX[0] - 60, LONG_BOX[1] - 70, LONG_BOX[2] + 60, LONG_BOX[3] + 70)
            self._boxes = self._long_blocks()
        elif self.sectors.sectors_a_side:
            width = SECTOR_SHAPES[self.sectors.sectors_a_side].width
            self._extent = (-40.0, -40.0, width + 40, SECTOR_HEIGHT + 40)
            self._boxes = self._sector_blocks()
        else:
            self._extent, self._boxes = self._half_extent(), self._half_blocks()
        self._base = None
        self._lit = None
        self._edges = {}

    def _tunnel_ends(self) -> Optional[Tuple[bool, bool]]:
        """Whether the west and the east end of the tunnel sector opened are open, None if the view is no tunnel's."""
        name, _, number = self.view.partition('-')
        ends = LONG_OPEN_ENDS.get(name)
        if ends is not None and number and int(number) < self.sectors.tunnel_sectors:
            return True, True
        return ends

    def enter(self, place: str) -> bool:
        """Opens the map of a sector chosen on the general map: True if `place` was one (and nothing is chosen yet)."""
        # the Docks are a single block: chosen as it is
        if self.sectors_only or self.view != 'general' or place not in self.places or place == 'Docks':
            return False
        self._set_view(place.lower())
        return True

    def leave(self) -> bool:
        """Back from the map of a sector to the general map: True if there was one open."""
        if self.view == 'general':
            return False
        self._set_view('general')
        return True

    def _general_blocks(self) -> List[Tuple[str, Box]]:
        """The sectors on the general map. A tunnel that is no sector goes with its half of a split Vault."""
        x0, y0, x1, y1 = self._general_pit()
        west_tunnel, east_tunnel = self._general_tunnels()
        if self.sectors.split:
            middle = (x0 + x1) / 2
            own = self.sectors.tunnel_columns
            return [('Docks', GENERAL_DOCKS), ('Vault-West', (x0, y0, middle, y1)),
                    ('Dock Tunnel' if own else 'Vault-West', west_tunnel), ('Vault-East', (middle, y0, x1, y1)),
                    ('Vault Tunnel' if own else 'Vault-East', east_tunnel)]
        boxes = [('Docks', GENERAL_DOCKS)]
        parts = self.sectors.tunnel_sectors
        for name, (left, top, right, bottom) in (('Dock Tunnel', west_tunnel), ('Vault Tunnel', east_tunnel)):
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
        name = self.view.title()
        return [(block_name(name, row * shape.columns + i + 1),
                 (i * width, row * height, (i + 1) * width, (row + 1) * height))
                for row in range(shape.rows) for i in range(shape.columns)]

    def _long_blocks(self) -> List[Tuple[str, Box]]:
        """The blocks of a tunnel that is a sector: its north row and its south row, both from west to east."""
        columns = self.sectors.tunnel_columns
        width = (LONG_BOX[2] - LONG_BOX[0]) / columns
        axis = sum(LONG_PIT) / 2
        name = self.view.title()
        return [(block_name(name, row * columns + i + 1), (i * width, top, (i + 1) * width, bottom))
                for row, (top, bottom) in enumerate(((LONG_BOX[1], axis), (axis, LONG_BOX[3]))) for i in range(columns)]

    def _half_box(self, a: float, top: float, b: float, bottom: float) -> Box:
        """A box of a half of the Vault, given from its outer end."""
        inner = HALF_ROCK + self.sectors.pit_columns * HALF_COLUMN
        return (a, top, b, bottom) if self.view == 'vault-west' else (inner - b, top, inner - a, bottom)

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
        name = self.view.title()
        boxes: List[Tuple[str, Box]] = []
        for row, (top, bottom) in enumerate(((VAULT_TOP, AXIS_Y), (AXIS_Y, VAULT_BOTTOM))):
            for i in range(columns):
                column = i if self.view == 'vault-west' else columns - 1 - i  # counted from the outer end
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
        title = self.name if self.view == 'general' else self.view.title()
        heading = title_font(SECTOR_TITLE_SIZE).render(title, True, TEXT_COLOR)
        surface.blit(heading, (area.left + MARGIN, area.top + MARGIN // 2))
        if self.view == 'general':
            surface.blit(title_font(LABEL_SIZE).render('Choose a sector', True, FAINT),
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
            sector = bool(across) and self.view.startswith('vault-')
            size = (SECTOR_NAME_SIZE if across == 4 else SPLIT_NAME_SIZE) if sector else LABEL_SIZE
            label = title_font(size).render(number, True, TEXT_COLOR)
            centred = label.get_rect(center=(plan.left + at[0], plan.top + at[1]))
            if sector or self._tunnel_ends() is not None:  # readable over the drawing
                pygame.draw.rect(surface, PIT_FILL, centred.inflate(16, 8))
            surface.blit(label, centred)

    def _labels(self) -> List[Tuple[str, Tuple[int, int]]]:
        """The numbers shown on the blocks, in pixels of the drawing: at the middle of what each block shows of itself,
        but clear of the pit's buildings where they would hide them."""
        if self.view == 'general':
            return []  # the names of the sectors are drawn with the map
        labels = [(name, (round(mask.centroid()[0]), round(mask.centroid()[1])))
                  for name, mask in self._visible.items() if name[-1].isdigit()]
        if self.view in ('vault-west', 'vault-east'):
            columns, heights = self.sectors.pit_columns, HALF_LABEL_Y
        elif self._tunnel_ends() is not None:
            columns, heights = self.sectors.tunnel_columns, LONG_LABEL_Y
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
            shape = pygame.Surface(size, pygame.SRCALPHA)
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
        if self.view != 'general':
            # the grid fills the panel round a narrow drawing
            x0, y0 = -self._left / self._scale, -self._top / self._scale
            x1, y1 = x0 + size[0] / self._scale, y0 + size[1] / self._scale
        for x in range(int(x0) // 40 * 40, int(x1) + 1, 40):
            pygame.draw.line(surface, GRID, self._px(x, y0), self._px(x, y1))
        for y in range(int(y0) // 40 * 40, int(y1) + 1, 40):
            pygame.draw.line(surface, GRID, self._px(x0, y), self._px(x1, y))
        if self.view == 'general':
            self._render_general(surface)
        elif self._tunnel_ends() is not None:
            self._render_long(surface)
        elif self.sectors.sectors_a_side:
            self._render_sector(surface)
        else:
            self._render_half(surface)
        return surface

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
                if self.sectors.tunnel_sectors == 1:
                    names.append((name, box, SPLIT_NAME_SIZE))
                    continue
                names.append((name, (box[0], box[1] - 60, box[2], box[1]), SPLIT_NAME_SIZE))  # the title of the parts
                length = (box[2] - box[0]) / self.sectors.tunnel_sectors
                for k in range(self.sectors.tunnel_sectors):
                    part = (box[0] + k * length, box[1], box[0] + (k + 1) * length, box[3])
                    names.append((str(k + 1), part, SPLIT_NAME_SIZE))
        for name, box, size in names:
            label = title_font(size).render(name, True, TEXT_COLOR)
            at = label.get_rect(center=self._px(*_centre(box)))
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
        west = self.view == 'vault-west'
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
        north, column = self.view[-2] == 'n', int(self.view[-1])
        west_wall, east_wall = column == 1, column == across
        rng = random.Random(seeds.derive(self.seed, 'vault', self.view))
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
        columns = self.sectors.tunnel_columns
        x0, y0, x1, y1 = LONG_BOX
        pit_top, pit_bottom = LONG_PIT
        ends = self._tunnel_ends()
        assert ends is not None
        west_open, east_open = ends
        rng = random.Random(seeds.derive(self.seed, self.view))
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
