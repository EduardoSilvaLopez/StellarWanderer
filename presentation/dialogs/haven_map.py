"""The map of a haven (an outpost of size 7 and up, see Outpost.chat_sections), shown in the Stroll in place of
the rings of a portal base. A blueprint of a city, first showing the sectors: the Docks, one block, drawn with their
buildings; the Vault, whole, split in Vault-West and Vault-East (a convention of the map) or in eight sectors, with
buildings set into the rock round the pit and reaching into it; and the tunnels, part of the Vault or sectors of their
own. What a size shows is in SECTOR_LAYOUTS, with the blocks of Outpost.HAVEN_BLOCKS. A click on a sector opens the map
of its blocks (`enter`, `leave`), except on the Docks, which it chooses. The streets and buildings are drawn from the
seed of the haven. A click chooses the block under the mouse, which is lit; the keyboard focus outlines one. Sketches:
temp/ideas, a folder for each size."""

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
VAULT: Box = (820.0, 213.0, 1505.0, 510.0)
VAULT_COLUMNS = (820.0, 928.0, 1165.0, 1370.0, 1505.0)
VAULT_SPLIT = 355.0
PIT: Box = (855.0, 292.0, 1465.0, 420.0)
AXIS_Y = 355.0


# What a haven has beside the Docks: the columns of the pit (two rows of blocks) in the Vault, or in each half of a split
# one; or a Vault of eight sectors, four to a side of the pit, each a grid of blocks. A tunnel is one block of the Vault,
# or a sector of its own with `tunnel_columns` columns of two rows.
@dataclass(frozen=True)
class SectorMaps:
    pit_columns: int
    split: bool = False
    tunnel_columns: int = 0
    eight: bool = False


SECTOR_LAYOUTS: Dict[int, SectorMaps] = {
    7: SectorMaps(4, split=True), 8: SectorMaps(4, split=True, tunnel_columns=5),
    9: SectorMaps(4, tunnel_columns=5, eight=True), 10: SectorMaps(8)}
SECTOR_LAYOUTS[11] = SECTOR_LAYOUTS[12] = SECTOR_LAYOUTS[10]  # until sizes 11 and 12 are designed
VAULT_EXTENT: Box = (560.0, 110.0, 1790.0, 600.0)
TUNNEL_LENGTH = 220.0
TUNNEL_HEIGHT = 70.0
GENERAL_EXTENT: Box = (0.0, 0.0, 1700.0, 640.0)
GENERAL_DOCKS: Box = (60.0, 170.0, 360.0, 470.0)
GENERAL_PIT: Box = (1000.0, 170.0, 1400.0, 470.0)
GENERAL_TUNNEL = 60.0  # the height of a tunnel on the general map
SECTOR_HEADING_BAND = 72  # px, above the drawing: the name of the haven or of the sector, and what to do
# A half of a split Vault, drawn as the west one and mirrored for the east: the rock at the outer end of the pit, where
# the tunnel is, then the columns of blocks, open at the other end to the other half.
HALF_COLUMN = 110.0
HALF_ROCK = 40.0
HALF_LABEL_Y = (264.0, 455.0)  # of the numbers of the north and the south row
SPLIT_NAME_SIZE = 24  # the names of the halves and of the tunnels on the general map
# A tunnel that is a sector: a long thin pit, with rock and buildings on both sides. An open end goes on into the next
# sector.
LONG_BOX: Box = (0.0, 0.0, 1200.0, 250.0)
LONG_PIT = (106.0, 144.0)  # its top and bottom
LONG_END = 30.0  # the rock at a closed end
LONG_OPEN_ENDS: Dict[str, Tuple[bool, bool]] = {'dock tunnel': (True, True), 'vault tunnel': (True, False)}  # west, east
LONG_LABEL_Y = (LONG_PIT[0] - 8, LONG_PIT[1] + 8)
# One of the eight sectors of a Vault, a square of blocks with the deep pit along its inner side. Drawn as a north one and
# mirrored for a south one.
EIGHTH_SIDE = 600.0
EIGHTH_BOX: Box = (0.0, 0.0, EIGHTH_SIDE, EIGHTH_SIDE)
EIGHTH_BLOCKS = 3  # to a side
EIGHTH_PIT = 230.0  # the depth of the strip of pit
EIGHTH_STREETS = 2  # along the rock, each with a row of buildings on either side


def _centre(box: Box) -> Tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def _vault_edges(columns: int) -> List[float]:
    """The x of the edges of the Vault's columns: those of the drawing for four, else equal columns, so that each has
    about as many buildings."""
    if columns == len(VAULT_COLUMNS) - 1:
        return list(VAULT_COLUMNS)
    return [VAULT[0] + (VAULT[2] - VAULT[0]) * i / columns for i in range(columns + 1)]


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
            self._extent = GENERAL_EXTENT
            self._boxes = self._general_blocks()
        elif view in LONG_OPEN_ENDS:
            self._extent = (LONG_BOX[0] - 60, LONG_BOX[1] - 70, LONG_BOX[2] + 60, LONG_BOX[3] + 70)
            self._boxes = self._long_blocks()
        elif self.sectors.eight:
            self._extent = (-40.0, -40.0, EIGHTH_SIDE + 40, EIGHTH_SIDE + 40)
            self._boxes = self._eighth_blocks()
        elif view == 'vault':
            self._extent, self._boxes = VAULT_EXTENT, self._vault_blocks()
        else:
            self._extent, self._boxes = self._half_extent(), self._half_blocks()
        self._base = None
        self._lit = None
        self._edges = {}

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
        west_tunnel, east_tunnel = self._general_tunnels()
        x0, y0, x1, y1 = GENERAL_PIT
        if self.sectors.eight:
            return [('Docks', GENERAL_DOCKS), ('Dock Tunnel', west_tunnel), ('Vault Tunnel', east_tunnel),
                    *((f'Vault-{short}', box) for short, box in self._general_eighths())]
        if not self.sectors.split:
            return [('Docks', GENERAL_DOCKS), ('Vault', GENERAL_PIT), ('Vault', west_tunnel), ('Vault', east_tunnel)]
        middle = (x0 + x1) / 2
        own = self.sectors.tunnel_columns
        return [('Docks', GENERAL_DOCKS), ('Vault-West', (x0, y0, middle, y1)),
                ('Dock Tunnel' if own else 'Vault-West', west_tunnel), ('Vault-East', (middle, y0, x1, y1)),
                ('Vault Tunnel' if own else 'Vault-East', east_tunnel)]

    def _general_tunnels(self) -> Tuple[Box, Box]:
        middle = (GENERAL_DOCKS[1] + GENERAL_DOCKS[3]) / 2
        return ((GENERAL_DOCKS[2], middle - GENERAL_TUNNEL / 2, GENERAL_PIT[0], middle + GENERAL_TUNNEL / 2),
                (GENERAL_PIT[2], middle - GENERAL_TUNNEL / 2, GENERAL_PIT[2] + 230.0, middle + GENERAL_TUNNEL / 2))

    @staticmethod
    def _general_eighths() -> List[Tuple[str, Box]]:
        """The eight sectors of the pit on the general map, by their short names."""
        x0, y0, x1, y1 = GENERAL_PIT
        width, height = (x1 - x0) / 4, (y1 - y0) / 2
        return [(f'{side}{k + 1}', (x0 + k * width, y0 + row * height, x0 + (k + 1) * width, y0 + (row + 1) * height))
                for row, side in enumerate('NS') for k in range(4)]

    def _eighth_blocks(self) -> List[Tuple[str, Box]]:
        """The blocks of one of the eight sectors, row by row from the north, each from west to east."""
        side = EIGHTH_SIDE / EIGHTH_BLOCKS
        name = self.view.title()
        return [(block_name(name, row * EIGHTH_BLOCKS + i + 1), (i * side, row * side, (i + 1) * side, (row + 1) * side))
                for row in range(EIGHTH_BLOCKS) for i in range(EIGHTH_BLOCKS)]

    def _long_blocks(self) -> List[Tuple[str, Box]]:
        """The blocks of a tunnel that is a sector: its north row and its south row, both from west to east."""
        columns = self.sectors.tunnel_columns
        width = (LONG_BOX[2] - LONG_BOX[0]) / columns
        axis = sum(LONG_PIT) / 2
        name = self.view.title()
        return [(f'{name}{row * columns + i + 1}', (i * width, top, (i + 1) * width, bottom))
                for row, (top, bottom) in enumerate(((LONG_BOX[1], axis), (axis, LONG_BOX[3]))) for i in range(columns)]

    def _vault_blocks(self) -> List[Tuple[str, Box]]:
        """The blocks of the Vault: the pit's north row, its south row, then the two tunnels."""
        columns = self.sectors.pit_columns
        edges = _vault_edges(columns)
        boxes: List[Tuple[str, Box]] = [(f'Vault{i + 1}', (edges[i], VAULT[1], edges[i + 1], VAULT_SPLIT))
                                        for i in range(columns)]
        boxes += [(f'Vault{i + 1 + columns}', (edges[i], VAULT_SPLIT, edges[i + 1], VAULT[3])) for i in range(columns)]
        for number, box in enumerate(self._vault_tunnels(), 2 * columns + 1):
            boxes.append((f'Vault{number}', box))
        return boxes

    @staticmethod
    def _vault_tunnels() -> Tuple[Box, Box]:
        top, bottom = AXIS_Y - TUNNEL_HEIGHT / 2, AXIS_Y + TUNNEL_HEIGHT / 2
        return (VAULT[0] - TUNNEL_LENGTH, top, VAULT[0], bottom), (VAULT[2], top, VAULT[2] + TUNNEL_LENGTH, bottom)

    def _half_box(self, a: float, top: float, b: float, bottom: float) -> Box:
        """A box of a half of the Vault, given from its outer end."""
        inner = HALF_ROCK + self.sectors.pit_columns * HALF_COLUMN
        return (a, top, b, bottom) if self.view == 'vault-west' else (inner - b, top, inner - a, bottom)

    def _half_extent(self) -> Box:
        inner = HALF_ROCK + self.sectors.pit_columns * HALF_COLUMN
        outer = 0.0 if self.sectors.tunnel_columns else TUNNEL_LENGTH
        return self._half_box(-outer - 20, VAULT[1] - 60, inner + 20, VAULT[3] + 60)

    def _half_tunnel(self) -> Box:
        return self._half_box(-TUNNEL_LENGTH, AXIS_Y - TUNNEL_HEIGHT / 2, 0.0, AXIS_Y + TUNNEL_HEIGHT / 2)

    def _half_blocks(self) -> List[Tuple[str, Box]]:
        """The blocks of a half: its north row and its south row, both numbered from west to east, then its tunnel if
        it has it."""
        columns = self.sectors.pit_columns
        name = self.view.title()
        boxes: List[Tuple[str, Box]] = []
        for row, (top, bottom) in enumerate(((VAULT[1], AXIS_Y), (AXIS_Y, VAULT[3]))):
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
            eighth = self.sectors.eight and self.view.startswith('vault-')
            label = title_font(SECTOR_NAME_SIZE if eighth else LABEL_SIZE).render(number, True, TEXT_COLOR)
            centred = label.get_rect(center=(plan.left + at[0], plan.top + at[1]))
            if eighth or self.view in LONG_OPEN_ENDS:  # readable over the drawing
                pygame.draw.rect(surface, PIT_FILL, centred.inflate(16, 8))
            surface.blit(label, centred)

    def _labels(self) -> List[Tuple[str, Tuple[int, int]]]:
        """The numbers shown on the blocks, in pixels of the drawing: at the middle of what each block shows of itself,
        but clear of the pit's buildings where they would hide them."""
        if self.view == 'general':
            return []  # the names of the sectors are drawn with the map
        labels = [(name, (round(mask.centroid()[0]), round(mask.centroid()[1])))
                  for name, mask in self._visible.items() if name[-1].isdigit()]
        if self.view in ('vault-west', 'vault-east') and not self.sectors.eight:
            columns, heights = self.sectors.pit_columns, HALF_LABEL_Y
        elif self.view in LONG_OPEN_ENDS:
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
        if self.view not in ('general', 'vault'):
            # the grid fills the panel round a narrow drawing
            x0, y0 = -self._left / self._scale, -self._top / self._scale
            x1, y1 = x0 + size[0] / self._scale, y0 + size[1] / self._scale
        for x in range(int(x0) // 40 * 40, int(x1) + 1, 40):
            pygame.draw.line(surface, GRID, self._px(x, y0), self._px(x, y1))
        for y in range(int(y0) // 40 * 40, int(y1) + 1, 40):
            pygame.draw.line(surface, GRID, self._px(x0, y), self._px(x1, y))
        if self.view == 'general':
            self._render_general(surface)
            return surface
        if self.sectors.eight and self.view.startswith('vault-'):
            self._render_eighth(surface)
            return surface
        if self.view in ('vault-west', 'vault-east'):
            self._render_half(surface)
            return surface
        if self.view in LONG_OPEN_ENDS:
            self._render_long(surface)
            return surface
        self._vault(surface)
        for number, box in enumerate(self._vault_tunnels()):
            self._tunnel(surface, box, random.Random(seeds.derive(self.seed, 'tunnel', number)))
        return surface

    def _render_general(self, surface: pygame.Surface) -> None:
        """The sectors as shapes: the Docks with their city, the pit, and the tunnels that join them, with no wall
        where a tunnel meets the pit (the tunnel is the way in)."""
        tunnels = self._general_tunnels()
        for box in (GENERAL_DOCKS, *tunnels, GENERAL_PIT):
            self._box(surface, box, PIT_FILL, LINE, 3)
        self._box(surface, GENERAL_DOCKS, BACKGROUND, None)
        self._city(surface, GENERAL_DOCKS, random.Random(seeds.derive(self.seed, 'docks', 1)))
        self._box(surface, GENERAL_DOCKS, None, LINE, 3)
        for x in () if self.sectors.tunnel_columns else (GENERAL_PIT[0], GENERAL_PIT[2]):
            pygame.draw.line(surface, PIT_FILL, self._px(x, tunnels[0][1] + 1), self._px(x, tunnels[0][3] - 1), 7)
        names: List[Tuple[str, Box]] = [('Docks', GENERAL_DOCKS)]
        if self.sectors.eight:
            x0, y0, x1, y1 = GENERAL_PIT
            for k in range(1, 4):
                x = x0 + k * (x1 - x0) / 4
                pygame.draw.line(surface, LINE, self._px(x, y0), self._px(x, y1), 3)
            pygame.draw.line(surface, LINE, self._px(x0, (y0 + y1) / 2), self._px(x1, (y0 + y1) / 2), 3)
            names += self._general_eighths()
            names.append(('Vault', (x0, y0 - 56, x1, y0)))  # the title of the eight, above them
        elif self.sectors.split:
            middle = (GENERAL_PIT[0] + GENERAL_PIT[2]) / 2
            pygame.draw.line(surface, LINE, self._px(middle, GENERAL_PIT[1]), self._px(middle, GENERAL_PIT[3]), 3)
            names += [('Vault-West', (GENERAL_PIT[0], GENERAL_PIT[1], middle, GENERAL_PIT[3])),
                      ('Vault-East', (middle, GENERAL_PIT[1], GENERAL_PIT[2], GENERAL_PIT[3]))]
        else:
            names.append(('Vault', GENERAL_PIT))
        if self.sectors.tunnel_columns:
            names += list(zip(('Dock Tunnel', 'Vault Tunnel'), tunnels))
        for name, box in names:
            size = SPLIT_NAME_SIZE if ' ' in name or '-' in name else SECTOR_NAME_SIZE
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
        top_edge, bottom_edge = VAULT[1], VAULT[3]
        rock = self._half_box(0.0, top_edge, inner, bottom_edge)
        surface.set_clip(self._rect(rock))
        self._box(surface, rock, BACKGROUND, None)
        for k in range(-400, 1200, 14):
            pygame.draw.line(surface, GRID, self._px(rock[0] + k, top_edge), self._px(rock[0] + k + 200, bottom_edge))
        beside_pit: List[Tuple[float, float, bool]] = []  # the buildings of the rows at the pit: x, width, above it
        for top, bottom in ((top_edge + 8, PIT[1] - 8), (PIT[3] + 8, bottom_edge - 8)):
            middle = (top + bottom) / 2
            for row_top, row_bottom in ((top, middle - 3), (middle + 3, bottom)):
                x = 8.0
                while x < inner - 8:
                    step = rng.randint(22, 37)
                    if rng.random() < 0.8:
                        self._box(surface, self._half_box(x, row_top, min(x + step - 5, inner - 4), row_bottom),
                                  BLOCK, FAINT)
                        if row_bottom == PIT[1] - 8 or row_top == PIT[3] + 8:
                            beside_pit.append((x, step - 5, row_bottom == PIT[1] - 8))
                    x += step
        for top in (240.0, 466.0):
            self._box(surface, self._half_box(8.0, top, inner + 20, top + 14), STREET, LINE)
        for column in range(1, columns, 2):
            x = HALF_ROCK + column * HALF_COLUMN
            self._box(surface, self._half_box(x - 6, top_edge + 8, x + 6, bottom_edge - 8), STREET, LINE)
        surface.set_clip(None)
        self._box(surface, self._half_box(HALF_ROCK, PIT[1], inner, PIT[3]), PIT_FILL, LINE)
        for x, width, above in beside_pit:
            if rng.random() < 0.6 and HALF_ROCK <= x < inner - width:
                ext = rng.randint(16, 34)
                y = PIT[1] - 8 if above else PIT[3] + 8 - ext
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

    def _render_eighth(self, surface: pygame.Surface) -> None:
        """One of the eight sectors of a Vault: rock, streets and buildings down to the pit, some reaching into it, and
        others standing alone in it. Its walls are solid where they are the Vault's, dashed where the Vault goes on into the next sector."""
        north, column = self.view[-2] == 'n', int(self.view[-1])
        west_wall, east_wall = column == 1, column == 4
        rng = random.Random(seeds.derive(self.seed, 'vault', self.view))
        side, cell = EIGHTH_SIDE, EIGHTH_SIDE / EIGHTH_BLOCKS

        def box(a: float, top: float, b: float, bottom: float) -> Box:
            """Given for a north sector."""
            return (a, top, b, bottom) if north else (a, side - bottom, b, side - top)

        surface.set_clip(self._rect(EIGHTH_BOX))
        self._box(surface, EIGHTH_BOX, BACKGROUND, None)
        for k in range(-400, int(side), 14):
            pygame.draw.line(surface, GRID, self._px(k, 0.0), self._px(k + 400, side))
        surface.set_clip(None)
        left, right = (44.0 if west_wall else 8.0), (side - 44.0 if east_wall else side - 8.0)
        built = side - EIGHTH_PIT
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

        start, end = 36.0 if west_wall else 0.0, side - 36.0 if east_wall else side
        depth = built / EIGHTH_STREETS  # of the rock that goes with a street
        for k in range(EIGHTH_STREETS):
            top = k * depth
            street = top + depth / 2
            self._box(surface, box(start, street - 9, end, street + 9), STREET, LINE)
            row(top + 12, street - 16, False)
            last = k == EIGHTH_STREETS - 1
            row(street + 16, built if last else top + depth - 8, last)
        self._box(surface, box(start, built, end, side), PIT_FILL, LINE)
        for x, width in beside_pit:
            if rng.random() < 0.45:
                self._box(surface, box(x, built, x + width, built + rng.randint(14, 34)), BLOCK, FAINT)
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
        for a, b, solid in (((0.0, outer), (side, outer), True), ((0.0, 0.0), (0.0, side), west_wall),
                            ((side, 0.0), (side, side), east_wall), ((0.0, inner), (side, inner), False)):
            if solid:
                pygame.draw.line(surface, LINE, self._px(*a), self._px(*b), 3)
                continue
            for k in range(0, 30, 2):
                dash = [(a[0] + (b[0] - a[0]) * i / 30, a[1] + (b[1] - a[1]) * i / 30) for i in (k, k + 1)]
                pygame.draw.line(surface, FAINT, self._px(*dash[0]), self._px(*dash[1]), 3)
        for k in range(1, EIGHTH_BLOCKS):
            pygame.draw.line(surface, LINE, self._px(k * cell, 0.0), self._px(k * cell, side), 3)
            pygame.draw.line(surface, LINE, self._px(0.0, k * cell), self._px(side, k * cell), 3)

    def _render_long(self, surface: pygame.Surface) -> None:
        """A tunnel that is a sector: rock, two rows of buildings and a street on each side of its pit."""
        columns = self.sectors.tunnel_columns
        x0, y0, x1, y1 = LONG_BOX
        pit_top, pit_bottom = LONG_PIT
        west_open, east_open = LONG_OPEN_ENDS[self.view]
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

    def _vault(self, surface: pygame.Surface) -> None:
        """The rock round the pit, hatched, with its buildings in two rows, the big streets over them, the pit, and the
        buildings beside the pit reaching into it."""
        rng = random.Random(seeds.derive(self.seed, 'vault'))
        surface.set_clip(self._rect(VAULT))
        for k in range(-400, 1200, 14):
            pygame.draw.line(surface, GRID, self._px(VAULT[0] + k, VAULT[1]), self._px(VAULT[0] + k + 200, VAULT[3]))
        beside_pit: List[Tuple[float, float, bool]] = []  # the buildings of the rows at the pit: x, width, above it
        for top, bottom in ((VAULT[1] + 8, PIT[1] - 8), (PIT[3] + 8, VAULT[3] - 8)):
            middle = (top + bottom) / 2
            for row_top, row_bottom in ((top, middle - 3), (middle + 3, bottom)):
                x = VAULT[0] + 8
                while x < VAULT[2] - 8:
                    step = rng.randint(22, 37)
                    if rng.random() < 0.8:
                        self._box(surface, (x, row_top, x + step - 5, row_bottom), BLOCK, FAINT)
                        if row_bottom == PIT[1] - 8 or row_top == PIT[3] + 8:
                            beside_pit.append((x, step - 5, row_bottom == PIT[1] - 8))
                    x += step
        for street in ((VAULT[0] + 8, 240, VAULT[2] - 8, 254), (VAULT[0] + 8, 466, VAULT[2] - 8, 480),
                       (926, VAULT[1] + 8, 935, VAULT[3] - 8), (1158, VAULT[1] + 8, 1172, VAULT[3] - 8),
                       (1363, VAULT[1] + 8, 1377, VAULT[3] - 8)):
            self._box(surface, street, STREET, LINE)
        surface.set_clip(None)
        self._box(surface, VAULT, None, LINE, 3)
        self._box(surface, PIT, PIT_FILL, LINE)
        for x, width, above in beside_pit:
            if rng.random() < 0.6:
                ext = rng.randint(16, 34)
                y = PIT[1] - 8 if above else PIT[3] + 8 - ext
                self._box(surface, (x, y, x + width, y + ext), BLOCK, FAINT)
        pygame.draw.line(surface, LINE, self._px(735.0, AXIS_Y), self._px(1600.0, AXIS_Y), 3)
        for x in _vault_edges(self.sectors.pit_columns)[1:-1]:
            pygame.draw.line(surface, LINE, self._px(x, 160.0), self._px(x, 620.0), 3)
