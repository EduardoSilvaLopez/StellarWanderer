"""The map of a haven (an outpost of size 7 and up, see Outpost.chat_sections), shown in the Stroll in place of
the rings of a portal base. A blueprint of a city, as the sketches in temp/ideas/haven_size7/map_v1: the Docks, up to
three layers one over the next, each with a north and a south part, and the Vault, four columns with a north and a south
row round the pit, where buildings are set into the rock and reach into the pit. What a size shows (LAYOUTS) is decided
size by size, with the blocks of Outpost.HAVEN_BLOCKS: size 7 has the top layer of the Docks in two blocks and the whole
Vault in one; size 8 two layers (four blocks, then two) and the Vault in eight; size 9 three layers (four, two and
two blocks) and the Vault in sixteen; the others have the first layout (three layers of two blocks and the Vault in
eight) until they are set. The streets and buildings are drawn from the
seed of the haven. A click chooses the block under the mouse, which is lit; the keyboard focus outlines one.

From size 10 a haven has more than one sector (SECTOR_LAYOUTS): the map first shows the sectors, the Docks and the
Vault (with the tunnels), and a click on one opens the map of its blocks (`enter`, `leave`). Sketches:
temp/ideas/haven_size10."""

from __future__ import annotations
import random
import string
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import pygame

from universe.structure import seeds
from .dialog_fonts import title_font
from .message_dialog import ACCENT, ACCENT_DIM, TEXT_COLOR
from .mission_board_dialog import ROW_FILL

HEADING = 'Select Block:'
HEADING_SIZE = 22
LABEL_SIZE = 16
TITLE_SIZE = 24
SECTOR_TITLE_SIZE = 36  # the name of the haven, or of the sector, above its map
SECTOR_NAME_SIZE = 30  # the names of the sectors on the general map
MARGIN = 16
HEADING_BAND = 48  # px, above the drawing
LIT_ALPHA = 70  # of the accent, filling the section under the mouse

BACKGROUND = (12, 38, 66)
GRID = (28, 62, 96)
LINE = (190, 232, 255)
FAINT = (95, 150, 190)
BLOCK = (20, 52, 84)
STREET = (34, 80, 120)
PIT_FILL = (6, 20, 36)

Box = Tuple[float, float, float, float]  # x0, y0, x1, y1, in the units of the drawing (its sketch's pixels)
EXTENT: Box = (30.0, 90.0, 1610.0, 790.0)
# The layers of the Docks, back to front: box, the line between the north and the south part, their sections, the
# seed number of the layer, and whether the two parts are one square.
LAYERS: Tuple[Tuple[Box, float, str, str, int, bool], ...] = (
    ((170.0, 325.0, 680.0, 780.0), 525.0, 'Docks5', 'Docks6', 3, False),
    ((95.0, 215.0, 595.0, 640.0), 425.0, 'Docks3', 'Docks4', 2, False),
    ((40.0, 135.0, 485.0, 585.0), 365.0, 'Docks1', 'Docks2', 1, True),
)
VAULT: Box = (820.0, 213.0, 1505.0, 510.0)
VAULT_COLUMNS = (820.0, 928.0, 1165.0, 1370.0, 1505.0)
VAULT_SPLIT = 355.0
PIT: Box = (855.0, 292.0, 1465.0, 420.0)
AXIS_Y = 355.0
DOCK_LABELS = (('Docks1', (395.0, 165.0)), ('Docks2', (420.0, 395.0)), ('Docks3', (535.0, 245.0)),
               ('Docks4', (535.0, 445.0)), ('Docks5', (625.0, 345.0)), ('Docks6', (630.0, 545.0)))
VAULT_LABELS = (('Vault1', (865.0, 170.0)), ('Vault2', (1120.0, 170.0)), ('Vault3', (1190.0, 170.0)),
                ('Vault4', (1385.0, 170.0)), ('Vault5', (860.0, 530.0)), ('Vault6', (1120.0, 530.0)),
                ('Vault7', (1190.0, 530.0)), ('Vault8', (1400.0, 530.0)))


# What a haven with several sectors shows (size 10 and up): the layers of the Docks as (columns, rows) of blocks, the
# upper one first, and the columns of the pit (two rows of blocks); each tunnel is one block.
@dataclass(frozen=True)
class SectorMaps:
    layers: Tuple[Tuple[int, int], ...]
    pit_columns: int


SECTOR_LAYOUTS: Dict[int, SectorMaps] = {10: SectorMaps(((3, 3), (2, 2), (2, 2), (1, 1)), 8)}
BLOCK_UNIT = 140.0  # the side of a block of the Docks, in the units of the drawing
LAYER_ORIGINS = ((60.0, 60.0), (540.0, 60.0), (60.0, 540.0), (540.0, 540.0))  # a square: upper, second, third, bottom
LAYER_TITLES = ('Upper layer', 'Second layer', 'Third layer', 'Bottom layer')
DOCKS_EXTENT: Box = (0.0, 0.0, 880.0, 880.0)
VAULT_EXTENT: Box = (560.0, 110.0, 1790.0, 600.0)
TUNNEL_LENGTH = 220.0
TUNNEL_HEIGHT = 70.0
GENERAL_EXTENT: Box = (0.0, 0.0, 1700.0, 640.0)
GENERAL_DOCKS: Box = (60.0, 170.0, 360.0, 470.0)  # the upper layer only, plain
GENERAL_PIT: Box = (1000.0, 170.0, 1400.0, 470.0)
GENERAL_TUNNEL = 60.0  # the height of a tunnel on the general map
SECTOR_HEADING_BAND = 72  # px, above the drawing: the name of the haven or of the sector, and what to do


@dataclass(frozen=True)
class Layout:
    """What a size of haven shows: the layers of the Docks, front first, as (index in LAYERS, blocks across each half of
    the layer), and the columns of the Vault (0: the whole Vault is one block; else two blocks to a column)."""
    layers: Tuple[Tuple[int, int], ...]
    vault_columns: int


FIRST_LAYOUT = Layout(((2, 1), (1, 1), (0, 1)), 4)  # the sizes not set yet
LAYOUTS: Dict[int, Layout] = {7: Layout(((2, 1),), 0), 8: Layout(((2, 2), (1, 1)), 4),
                              9: Layout(((2, 2), (1, 1), (0, 1)), 8)}


def _centre(box: Box) -> Tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def _vault_edges(columns: int) -> List[float]:
    """The x of the edges of the Vault's columns: those of the drawing for four, else equal columns, so that each has
    about as many buildings."""
    if columns == len(VAULT_COLUMNS) - 1:
        return list(VAULT_COLUMNS)
    return [VAULT[0] + (VAULT[2] - VAULT[0]) * i / columns for i in range(columns + 1)]


def _blocks_of(layout: Layout) -> List[Tuple[str, Box]]:
    """Each block's box, the ones in front first: a click on a hidden part of a layer finds the layer over it. The
    Docks are numbered from the front layer, its north half west to east, then its south half."""
    boxes: List[Tuple[str, Box]] = []
    for index, across in layout.layers:
        (x0, y0, x1, y1), split = LAYERS[index][:2]
        width = (x1 - x0) / across
        for top, bottom in ((y0, split), (split, y1)):
            for k in range(across):
                boxes.append((f'Docks{len(boxes) + 1}', (x0 + k * width, top, x0 + (k + 1) * width, bottom)))
    if layout.vault_columns:
        edges = _vault_edges(layout.vault_columns)
        for i in range(layout.vault_columns):
            boxes.append((f'Vault{i + 1}', (edges[i], VAULT[1], edges[i + 1], VAULT_SPLIT)))
            boxes.append((f'Vault{i + 1 + layout.vault_columns}', (edges[i], VAULT_SPLIT, edges[i + 1], VAULT[3])))
    else:
        boxes.append(('Vault', VAULT))
    return boxes


class HavenMap:
    """The blocks of a haven's map for its size (see Layout), drawn from the haven's seed. Used as RingMap is by the
    Stroll: `places` are what can be chosen (the blocks of Outpost.HAVEN_BLOCKS), `choose_at` a click's block, `draw`
    the map."""

    def __init__(self, seed: int, size: int, name: str = '', sectors_only: bool = False) -> None:
        self.seed: int = seed
        self.name: str = name
        self.sectors_only: bool = sectors_only  # the Offices choose a sector and never open its map of blocks
        self.sectors: Optional[SectorMaps] = SECTOR_LAYOUTS.get(size)
        self.layout: Layout = Layout((), self.sectors.pit_columns) if self.sectors else LAYOUTS.get(size, FIRST_LAYOUT)
        self.view: str = 'general' if self.sectors else 'blocks'  # 'general', 'docks' or 'vault' from size 10
        self._extent: Box = EXTENT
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
        """What can be chosen now: the sectors, or the blocks (of the whole map, or of the sector opened)."""
        return tuple(dict.fromkeys(name for name, _ in self._boxes))

    def _set_view(self, view: str) -> None:
        self.view = view
        if view == 'blocks':
            self._extent, self._boxes = EXTENT, _blocks_of(self.layout)
        elif view == 'general':
            self._extent = GENERAL_EXTENT
            self._boxes = [('Docks', GENERAL_DOCKS), ('Vault', GENERAL_PIT)]
            self._boxes += [('Vault', box) for box in self._general_tunnels()]
        elif view == 'docks':
            self._extent, self._boxes = DOCKS_EXTENT, self._dock_blocks()
        else:
            self._extent, self._boxes = VAULT_EXTENT, self._vault_blocks()
        self._base = None
        self._lit = None
        self._edges = {}

    def enter(self, place: str) -> bool:
        """Opens the map of a sector chosen on the general map: True if `place` was one (and nothing is chosen yet)."""
        if self.sectors_only or self.view != 'general' or place not in ('Docks', 'Vault'):
            return False
        self._set_view(place.lower())
        return True

    def leave(self) -> bool:
        """Back from the map of a sector to the general map: True if there was one open."""
        if self.view not in ('docks', 'vault'):
            return False
        self._set_view('general')
        return True

    def _general_tunnels(self) -> Tuple[Box, Box]:
        middle = (GENERAL_DOCKS[1] + GENERAL_DOCKS[3]) / 2
        return ((GENERAL_DOCKS[2], middle - GENERAL_TUNNEL / 2, GENERAL_PIT[0], middle + GENERAL_TUNNEL / 2),
                (GENERAL_PIT[2], middle - GENERAL_TUNNEL / 2, GENERAL_PIT[2] + 230.0, middle + GENERAL_TUNNEL / 2))

    def _dock_blocks(self) -> List[Tuple[str, Box]]:
        """The blocks of the Docks, numbered layer by layer, each layer row by row."""
        assert self.sectors is not None
        boxes: List[Tuple[str, Box]] = []
        for (columns, rows), (x, y) in zip(self.sectors.layers, LAYER_ORIGINS):
            for row in range(rows):
                for column in range(columns):
                    left, top = x + column * BLOCK_UNIT, y + row * BLOCK_UNIT
                    boxes.append((f'Docks{len(boxes) + 1}', (left, top, left + BLOCK_UNIT, top + BLOCK_UNIT)))
        return boxes

    def _vault_blocks(self) -> List[Tuple[str, Box]]:
        """The blocks of the Vault: the pit's north row, its south row, then the two tunnels."""
        assert self.sectors is not None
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
        band = HEADING_BAND if self.view == 'blocks' else SECTOR_HEADING_BAND
        if self.view == 'blocks':
            surface.blit(title_font(HEADING_SIZE).render(HEADING, True, ACCENT),
                         (area.left + MARGIN, area.top + MARGIN))
        else:
            title = {'general': self.name, 'docks': 'Docks', 'vault': 'Vault'}[self.view]
            heading = title_font(SECTOR_TITLE_SIZE).render(title, True, TEXT_COLOR)
            surface.blit(heading, (area.left + MARGIN, area.top + MARGIN // 2))
            if self.view == 'general':
                surface.blit(title_font(LABEL_SIZE).render('Choose a sector', True, FAINT),
                             (area.left + MARGIN + 2, area.top + MARGIN // 2 + heading.get_height()))
        plan = pygame.Rect(area.left + MARGIN, area.top + band, area.width - 2 * MARGIN, area.height - band - MARGIN)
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
            label = title_font(LABEL_SIZE).render(text.lstrip(string.ascii_letters), True, TEXT_COLOR)
            surface.blit(label, (plan.left + at[0] - label.get_width() // 2,
                                 plan.top + at[1] - label.get_height() // 2))
        if self.view == 'blocks':
            for text, at in (('DOCKS', (60.0, 60.0)), ('VAULT', (840.0, 60.0))):
                surface.blit(title_font(TITLE_SIZE).render(text, True, TEXT_COLOR),
                             (plan.left + self._px(*at)[0], plan.top + self._px(*at)[1]))
        for text, at in self._captions():
            label = title_font(LABEL_SIZE).render(text, True, TEXT_COLOR)
            surface.blit(label, (plan.left + at[0] - label.get_width() // 2,
                                 plan.top + at[1] - label.get_height() // 2))

    def _labels(self) -> List[Tuple[str, Tuple[int, int]]]:
        """The numbers shown on the blocks, in pixels of the drawing: placed by hand on the first layout, else at the
        middle of what each block shows of itself."""
        if self.view == 'general':
            return []  # the names of the sectors are drawn with the map
        if self.layout is FIRST_LAYOUT:
            return [(text, self._px(*at)) for text, at in DOCK_LABELS + VAULT_LABELS]
        return [(name, (round(mask.centroid()[0]), round(mask.centroid()[1])))
                for name, mask in self._visible.items() if name[-1].isdigit()]

    def _captions(self) -> List[Tuple[str, Tuple[int, int]]]:
        """The texts that are no block's number, in pixels of the drawing: the titles of the Docks' layers."""
        if self.view != 'docks' or self.sectors is None:
            return []
        return [(title, self._px(x + columns * BLOCK_UNIT / 2, y - 18.0))
                for title, (columns, _), (x, y) in zip(LAYER_TITLES, self.sectors.layers, LAYER_ORIGINS)]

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
        """The blueprint: the grid, the Docks layer by layer, the Vault."""
        surface = pygame.Surface(size)
        surface.fill(BACKGROUND)
        x0, y0, x1, y1 = self._extent
        for x in range(int(x0) // 40 * 40, int(x1) + 1, 40):
            pygame.draw.line(surface, GRID, self._px(x, y0), self._px(x, y1))
        for y in range(int(y0) // 40 * 40, int(y1) + 1, 40):
            pygame.draw.line(surface, GRID, self._px(x0, y), self._px(x1, y))
        if self.view == 'general':
            self._render_general(surface)
            return surface
        if self.view == 'docks':
            self._render_docks(surface)
            return surface
        if self.view == 'vault':
            self._vault(surface)
            for number, box in enumerate(self._vault_tunnels()):
                self._tunnel(surface, box, random.Random(seeds.derive(self.seed, 'tunnel', number)))
            return surface
        across = {index: parts for index, parts in self.layout.layers}
        for index in sorted(across):
            box, split, _, _, number, square = LAYERS[index]
            self._layer(surface, box, split, number, square, across[index])
        self._vault(surface)
        return surface

    def _render_general(self, surface: pygame.Surface) -> None:
        """The sectors as shapes: the upper layer of the Docks, the pit, and the tunnels that join them, with no wall
        where a tunnel meets the pit (the tunnel is the way in)."""
        tunnels = self._general_tunnels()
        for box in (GENERAL_DOCKS, *tunnels, GENERAL_PIT):
            self._box(surface, box, PIT_FILL, LINE, 3)
        for x in (GENERAL_PIT[0], GENERAL_PIT[2]):
            pygame.draw.line(surface, PIT_FILL, self._px(x, tunnels[0][1] + 1), self._px(x, tunnels[0][3] - 1), 7)
        for name, centre in (('Docks', _centre(GENERAL_DOCKS)), ('Vault', _centre(GENERAL_PIT))):
            label = title_font(SECTOR_NAME_SIZE).render(name, True, TEXT_COLOR)
            surface.blit(label, (self._px(*centre)[0] - label.get_width() // 2,
                                 self._px(*centre)[1] - label.get_height() // 2))

    def _render_docks(self, surface: pygame.Surface) -> None:
        """The layers of the Docks, each a city cut into its blocks by lines over it."""
        assert self.sectors is not None
        for number, ((columns, rows), (x, y)) in enumerate(zip(self.sectors.layers, LAYER_ORIGINS)):
            box = (x, y, x + columns * BLOCK_UNIT, y + rows * BLOCK_UNIT)
            self._box(surface, box, BACKGROUND, None)
            self._city(surface, box, random.Random(seeds.derive(self.seed, 'docks', number + 1)))
            for k in range(1, columns):
                at = x + k * BLOCK_UNIT
                pygame.draw.line(surface, LINE, self._px(at, y), self._px(at, box[3]), 3)
            for k in range(1, rows):
                at = y + k * BLOCK_UNIT
                pygame.draw.line(surface, LINE, self._px(x, at), self._px(box[2], at), 3)
            self._box(surface, box, None, LINE, 3)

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

    def _layer(self, surface: pygame.Surface, box: Box, split: float, number: int, square: bool, across: int) -> None:
        x0, y0, x1, y1 = box
        self._box(surface, box, BACKGROUND, None)
        if square:
            self._city(surface, box, random.Random(seeds.derive(self.seed, 'docks', number)))
        else:
            self._city(surface, (x0, y0, x1, split), random.Random(seeds.derive(self.seed, 'docks', number, 'north')))
            self._city(surface, (x0, split, x1, y1), random.Random(seeds.derive(self.seed, 'docks', number, 'south')))
        pygame.draw.line(surface, LINE, self._px(x0, split), self._px(x1, split), 3)
        for k in range(1, across):
            x = x0 + (x1 - x0) * k / across
            pygame.draw.line(surface, LINE, self._px(x, y0), self._px(x, y1), 3)
        self._box(surface, box, None, LINE, 3)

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
        if not self.layout.vault_columns:
            return
        pygame.draw.line(surface, LINE, self._px(735.0, AXIS_Y), self._px(1600.0, AXIS_Y), 3)
        for x in _vault_edges(self.layout.vault_columns)[1:-1]:
            pygame.draw.line(surface, LINE, self._px(x, 160.0), self._px(x, 620.0), 3)
