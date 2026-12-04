"""The map of the rings of a portal base, shown in place of the Stroll until the pilot chooses one (see
settlement_screen.py).

Up to the third size the rings are drawn to scale, like a CAD plan, from universe/artifacts/settlements/portal_base_solid.py:
the small ring A with its hangar in front, then the middle rings B and C with their chambers, hubs, spokes and rims, the
first of them with its thrusters between its lifts. From the grand size (plan_seed given) the rings
are the two middle ones and the large one, drawn as building plans with no dimensions: the ring as a band, wider than it
is (`PLAN_BAND`) so that what is in it can be seen, its hub and its real lifts, and in the band the buildings, drawn
from the seed of the base: a row standing on the floor (blocks, towers, domes, twin blocks, tanks) and a row of smaller
ones hanging from the ceiling, clear of the lifts. Every ring has its letter, and its sections between the lifts their
names (A1, A2...), where the numbers are on its ceiling. From the fifth size (twin) the rings are the two large ones, A
and E, side by side, and the pilot chooses a section of them rather than a ring: the one under the mouse is lit. A click
on a drawing (or a section), or Enter with the keyboard on it, chooses it, and a right-click elsewhere in the Stroll
brings
the map back.

The arrangement of the rings is only schematic."""

from __future__ import annotations
import math
import random
from typing import Optional, Tuple
import pygame

from universe.artifacts.settlements import portal_base_solid as solid
from universe.structure import seeds
from .dialog_fonts import body_font, title_font
from .message_dialog import ACCENT, ACCENT_DIM, TEXT_COLOR
from .mission_board_dialog import ROW_FILL

HEADING = 'Select Ring:'
SECTION_HEADING = 'Select Section:'
HEADING_SIZE = 22
LABEL_SIZE = 14
LETTER_SIZE = 26
MARGIN = 16
HEADING_BAND = 48  # px, above the drawings
SCALE_BAR_BAND = 40  # px, below the drawings: the scale bar
GAP = 120.0  # m between the drawings
SMALL_SPOKES = solid.SPOKES
DASH = 8  # px
GAP_PX = 5  # px, between the dashes of the centre lines
SECTION_SIZE = 13  # the names of the sections
SECTION_OFFSET = 12  # px, from the ceiling toward the axis
PLAN_BAND = 0.25  # of the outer radius: the width of the ring's band in a plan (a ring is 0.1 of it: too thin to read)
PLAN_INSET = 0.04  # of the band: between a building and the floor or the ceiling it stands on or hangs from
FLOOR_HEIGHT = (0.25, 0.6)  # of the band: how tall the buildings on the floor are
CEILING_HEIGHT = (0.12, 0.28)  # and those hanging from the ceiling, which leave a street between the rows
FLOOR_WIDTH = (0.3, 0.8)  # of the band: how wide a building is along the ring
CEILING_WIDTH = (0.2, 0.45)
FLOOR_GAP = (0.08, 0.5)  # of the band: the space between two buildings
CEILING_GAP = (0.3, 1.2)
DOME_SEGMENTS = 10
ARC_STEPS = 12  # straight pieces of each arc of a lit section
LIT_ALPHA = 70  # of the accent, filling the section under the mouse

Point = Tuple[float, float]  # metres in the plan, y down


class _Plan:
    """The plan in metres, fitted in a rectangle of pixels: `point` and `length` give the pixels."""

    def __init__(self, area: pygame.Rect, low: Point, high: Point) -> None:
        width_m = high[0] - low[0]
        height_m = high[1] - low[1]
        self.scale: float = min(area.width / width_m, area.height / height_m)
        self.left: float = area.left + (area.width - self.scale * width_m) / 2.0 - self.scale * low[0]
        self.top: float = area.top + (area.height - self.scale * height_m) / 2.0 - self.scale * low[1]

    def point(self, x: float, y: float) -> Tuple[int, int]:
        return round(self.left + x * self.scale), round(self.top + y * self.scale)

    def length(self, metres: float) -> int:
        return max(1, round(metres * self.scale))

    def metres(self, position: Tuple[int, int]) -> Point:
        """The point of the plan at a pixel."""
        return (position[0] - self.left) / self.scale, (position[1] - self.top) / self.scale


def _centre(letter: str, radius: float, grand: bool, twin: bool = False) -> Point:
    """Where the ring `letter` is in the plan. Before the grand size the small ring is above the middle rings, B on the
    left and C on the right. From the grand size the two middle rings A and B are side by side, A on the left, and the
    large ring C is below them. The twin's large rings are side by side, A on the left."""
    middle = solid.MEDIUM_RING_RADIUS
    if twin:
        offset = solid.LARGE_RING_RADIUS + GAP / 2.0
        return (-offset, 0.0) if letter == 'A' else (offset, 0.0)
    if grand:
        if letter == 'C':
            return 0.0, middle + GAP + solid.LARGE_RING_RADIUS
        return (-(middle + GAP / 2.0), 0.0) if letter == 'A' else (middle + GAP / 2.0, 0.0)
    if letter == 'B':
        return -(middle + GAP / 2.0), 0.0
    if letter == 'C':
        return middle + GAP / 2.0, 0.0
    return 0.0, -(middle + GAP + radius)


def _dashed(surface: pygame.Surface, colour: Tuple[int, int, int], start: Tuple[int, int],
            end: Tuple[int, int]) -> None:
    """A dashed line, for the centre lines and the hidden edges."""
    length = math.dist(start, end)
    if length == 0:
        return
    ux = (end[0] - start[0]) / length
    uy = (end[1] - start[1]) / length
    step = DASH + GAP_PX
    for along in range(0, int(length), step):
        b = min(along + DASH, length)
        pygame.draw.line(surface, colour, (start[0] + ux * along, start[1] + uy * along),
                         (start[0] + ux * b, start[1] + uy * b), 1)


def _octagon(width: float, height: float, chamfer: float) -> list[Point]:
    """A rectangle of `width` x `height` (m) centred on the origin, its four corners cut by `chamfer`, in order."""
    w, h, c = width / 2.0, height / 2.0, chamfer
    return [(w - c, -h), (w, -h + c), (w, h - c), (w - c, h), (-w + c, h), (-w, h - c), (-w, -h + c), (-w + c, -h)]


class RingMap:
    """The rings `rings` (letter and outer radius, m) as drawings in the rectangle of `draw`. `plan_seed` is given
    from the grand size on: the rings are then drawn as plans, from this seed. With `by_section` the pilot chooses a
    section of a ring (A1, E3...), not a ring: `places` are what can be chosen."""

    def __init__(self, rings: Tuple[Tuple[str, float], ...], plan_seed: Optional[int] = None,
                 by_section: bool = False) -> None:
        self.rings: Tuple[Tuple[str, float], ...] = rings
        self.by_section: bool = by_section
        self.places: Tuple[str, ...] = tuple(f"{letter}{number}" for letter, outer in rings
                                             for number in range(1, self._lifts(outer) + 1)) if by_section \
            else tuple(letter for letter, _ in rings)
        self._plan_seed: Optional[int] = plan_seed
        self._twin: bool = any(letter == 'E' for letter, _ in rings)
        self._hits: list[Tuple[str, pygame.Rect]] = []  # where each drawing was last drawn, for the clicks
        self._plan: Optional[_Plan] = None  # as last drawn, for the sections under the mouse

    @property
    def grand(self) -> bool:
        return self._plan_seed is not None

    @staticmethod
    def _lifts(outer: float) -> int:
        """The lifts of a ring drawn as a plan, which bound its sections."""
        return solid.LARGE_SPOKES if outer == solid.LARGE_RING_RADIUS else solid.MEDIUM_SPOKES

    def choose_at(self, position: Tuple[int, int]) -> Optional[str]:
        """The ring whose drawing is at `position`, or with `by_section` the section, as last drawn; or None."""
        if self.by_section:
            return self._section_at(position)
        return next((letter for letter, rect in self._hits if rect.collidepoint(position)), None)

    def _section_at(self, position: Tuple[int, int]) -> Optional[str]:
        """The section whose part of its ring's band is at `position`, as last drawn."""
        if self._plan is None:
            return None
        x, y = self._plan.metres(position)
        for letter, outer in self.rings:
            cx, cy = _centre(letter, outer, self.grand, self._twin)
            if outer * (1.0 - PLAN_BAND) <= math.hypot(x - cx, y - cy) <= outer:
                lifts = self._lifts(outer)
                angle = math.atan2(y - cy, x - cx) % math.tau
                return f"{letter}{1 + min(lifts - 1, int(angle / math.tau * lifts))}"
        return None

    def draw(self, surface: pygame.Surface, area: pygame.Rect, focus: Optional[str],
             mouse: Optional[Tuple[int, int]] = None) -> None:
        """The map in `area`. `focus` is the ring or section the keyboard is on, if any; with `by_section`, the
        section under `mouse` is lit."""
        pygame.draw.rect(surface, ROW_FILL, area)
        pygame.draw.rect(surface, ACCENT_DIM, area, 1)
        heading = SECTION_HEADING if self.by_section else HEADING
        surface.blit(title_font(HEADING_SIZE).render(heading, True, ACCENT), (area.left + MARGIN, area.top + MARGIN))
        plan_area = pygame.Rect(area.left + MARGIN, area.top + HEADING_BAND, area.width - 2 * MARGIN,
                                area.height - HEADING_BAND - SCALE_BAR_BAND)
        low, high = self._extent()
        plan = _Plan(plan_area, low, high)
        self._plan = plan
        self._hits = []
        lit = self._section_at(mouse) if self.by_section and mouse is not None else None
        if lit is not None:
            self._draw_section(surface, plan, lit, filled=True)
        for letter, outer in self.rings:
            centre = _centre(letter, outer, self.grand, self._twin)
            if self._plan_seed is None:
                self._draw_wheel(surface, plan, letter, outer, centre)
            else:
                self._draw_plan(surface, plan, letter, outer, centre)
            pixel = plan.point(*centre)
            half = plan.length(outer)
            self._hits.append((letter, pygame.Rect(pixel[0] - half, pixel[1] - half, 2 * half, 2 * half)))
            if letter == focus:
                pygame.draw.circle(surface, TEXT_COLOR, pixel, half + MARGIN // 2, 2)
        if self.by_section and focus is not None:
            self._draw_section(surface, plan, focus, filled=False)
        self._draw_scale_bar(surface, plan, area)

    def _draw_section(self, surface: pygame.Surface, plan: _Plan, name: str, filled: bool) -> None:
        """A section's part of its ring's band, between two lifts: filled under the mouse, outlined for the keyboard."""
        letter, number = name[0], int(name[1:])
        outer = next(radius for ring, radius in self.rings if ring == letter)
        cx, cy = _centre(letter, outer, self.grand, self._twin)
        lifts = self._lifts(outer)
        start, end = (number - 1) * math.tau / lifts, number * math.tau / lifts
        angles = [start + (end - start) * k / ARC_STEPS for k in range(ARC_STEPS + 1)]
        inner = outer * (1.0 - PLAN_BAND)
        points = [plan.point(cx + outer * math.cos(a), cy + outer * math.sin(a)) for a in angles] \
            + [plan.point(cx + inner * math.cos(a), cy + inner * math.sin(a)) for a in reversed(angles)]
        if filled:
            box = pygame.Rect(points[0], (1, 1)).unionall([pygame.Rect(point, (1, 1)) for point in points])
            layer = pygame.Surface(box.size, pygame.SRCALPHA)
            pygame.draw.polygon(layer, (*ACCENT, LIT_ALPHA), [(x - box.left, y - box.top) for x, y in points])
            surface.blit(layer, box.topleft)
        else:
            pygame.draw.polygon(surface, TEXT_COLOR, points, 2)

    def _extent(self) -> Tuple[Point, Point]:
        """The box (m) round all the rings, with a margin for their labels."""
        boxes = []
        for letter, outer in self.rings:
            cx, cy = _centre(letter, outer, self.grand, self._twin)
            boxes.append((cx - outer, cy - outer, cx + outer, cy + outer))
        margin = 60.0
        low = (min(box[0] for box in boxes) - margin, min(box[1] for box in boxes) - margin)
        high = (max(box[2] for box in boxes) + margin, max(box[3] for box in boxes) + margin)
        return low, high

    def _draw_plan(self, surface: pygame.Surface, plan: _Plan, letter: str, outer: float, centre: Point) -> None:
        """A ring as a building plan (see the module): its band, hub and lifts, its letter and sections, and its
        buildings, drawn from the seed of the base and the letter of the ring, so the same plan every time."""
        cx, cy = centre
        large = outer == solid.LARGE_RING_RADIUS
        hub = solid.LARGE_HUB_RADIUS if large else solid.MEDIUM_HUB_RADIUS
        lifts = solid.LARGE_SPOKES if large else solid.MEDIUM_SPOKES
        lift = solid.LARGE_SPOKE_SIZE if large else solid.MEDIUM_SPOKE_SIZE
        band = outer * PLAN_BAND
        inner = outer - band

        def to_px(x: float, y: float) -> Tuple[int, int]:
            return plan.point(cx + x, cy + y)

        def polygon(points: list[Point]) -> None:
            pygame.draw.polygon(surface, ACCENT, [to_px(x, y) for x, y in points], 1)

        def frame(angle: float) -> Tuple[float, float, float, float]:
            """The outward and the along-the-ring unit vectors at `angle`."""
            return math.cos(angle), math.sin(angle), -math.sin(angle), math.cos(angle)

        for r_m in (outer, inner, hub):
            pygame.draw.circle(surface, ACCENT, to_px(0, 0), plan.length(r_m), 1)
        half = lift / 2.0
        lift_angles = [math.tau * k / lifts for k in range(lifts)]
        for angle in lift_angles:  # each lift, from the hub to the ceiling
            ux, uy, px, py = frame(angle)
            polygon([(ux * hub + px * half, uy * hub + py * half), (ux * inner + px * half, uy * inner + py * half),
                     (ux * inner - px * half, uy * inner - py * half), (ux * hub - px * half, uy * hub - py * half)])
        # The twin's A is the large ring of the grand size, which was C: the same buildings.
        key = 'C' if self._twin and letter == 'A' else letter
        rng = random.Random(seeds.derive(self._plan_seed or 0, 'ring map', key))
        inset = band * PLAN_INSET

        # The floor row: each building from the floor (the outer circle) toward the axis.
        floor = outer - inset
        along = rng.uniform(0.0, band)
        while True:
            width = band * rng.uniform(*FLOOR_WIDTH)
            if along + width > math.tau * floor - band * FLOOR_GAP[0]:
                break
            ux, uy, px, py = frame((along + width / 2.0) / floor)
            height = band * rng.uniform(*FLOOR_HEIGHT)
            kind = rng.choice(('block', 'block', 'tower', 'dome', 'twin', 'tank'))

            def at(out: float, side: float) -> Point:
                return ux * out + px * side, uy * out + py * side

            w = width / 2.0
            if kind == 'tank':
                radius = min(w, height / 2.0)
                pygame.draw.circle(surface, ACCENT, to_px(*at(floor - radius, 0.0)), plan.length(radius), 1)
            elif kind == 'dome':  # its round top toward the axis
                top = floor - max(height - w, height * 0.3)
                arc = [at(top - w * math.sin(math.pi * k / DOME_SEGMENTS), w * math.cos(math.pi * k / DOME_SEGMENTS))
                       for k in range(DOME_SEGMENTS + 1)]
                polygon([at(floor, w)] + arc + [at(floor, -w)])
            elif kind == 'twin':  # two blocks side by side, of different heights
                second = height * rng.uniform(0.45, 0.8)
                polygon([at(floor, -w), at(floor - height, -w), at(floor - height, 0.0), at(floor, 0.0)])
                polygon([at(floor, 0.0), at(floor - second, 0.0), at(floor - second, w), at(floor, w)])
            else:
                if kind == 'tower':
                    w *= 0.5
                    height = band * FLOOR_HEIGHT[1]
                polygon([at(floor, -w), at(floor - height, -w), at(floor - height, w), at(floor, w)])
            along += width + band * rng.uniform(*FLOOR_GAP)

        # The ceiling row: smaller buildings hanging from the ceiling (the inner circle), clear of the lifts.
        ceiling = inner + inset
        along = rng.uniform(0.0, band)
        while True:
            width = band * rng.uniform(*CEILING_WIDTH)
            if along + width > math.tau * ceiling:
                break
            angle = (along + width / 2.0) / ceiling
            clear = (width / 2.0 + lift + band * 0.1) / ceiling
            if all(abs((angle - lift_angle + math.pi) % math.tau - math.pi) > clear for lift_angle in lift_angles):
                ux, uy, px, py = frame(angle)
                height = band * rng.uniform(*CEILING_HEIGHT)
                w = width / 2.0
                polygon([(ux * ceiling + px * side, uy * ceiling + py * side) for side in (-w, w)]
                        + [(ux * (ceiling + height) + px * side, uy * (ceiling + height) + py * side)
                           for side in (w, -w)])
            along += width + band * rng.uniform(*CEILING_GAP)
        self._draw_letter(surface, plan, letter, outer, centre)
        self._draw_sections(surface, plan, letter, lifts, inner, centre)

    @staticmethod
    def _draw_sections(surface: pygame.Surface, plan: _Plan, letter: str, count: int, inner: float,
                       centre: Point) -> None:
        """The names of the ring's sections (A1, A2...), each between two lifts, where its number is on the ceiling,
        just inside it."""
        font = body_font(SECTION_SIZE)
        middle = plan.point(*centre)
        radius = plan.length(inner) - SECTION_OFFSET
        for number in range(1, count + 1):
            angle = (number - 0.5) * math.tau / count
            label = font.render(f"{letter}{number}", True, TEXT_COLOR)
            surface.blit(label, label.get_rect(center=(middle[0] + radius * math.cos(angle),
                                                       middle[1] + radius * math.sin(angle))))

    @staticmethod
    def _wheel(surface: pygame.Surface, plan: _Plan, letter: str, outer: float, centre: Point) -> None:
        """A wheel: its rim, its spokes from the hub, and the hub; the middle rings have their chamber, the first one its
        thrusters."""
        cx, cy = centre
        small = letter == 'A'
        scale = outer / solid.REFERENCE_RADIUS  # the small ring's dimensions grow with its radius
        thickness = solid.RING_THICKNESS * scale if small else solid.MEDIUM_RING_THICKNESS
        hub = solid.HUB_RADIUS * scale if small else solid.MEDIUM_HUB_RADIUS
        spoke = solid.SPOKE_SIZE * scale if small else solid.MEDIUM_SPOKE_SIZE
        count = SMALL_SPOKES if small else solid.MEDIUM_SPOKES

        def to_px(x: float, y: float) -> Tuple[int, int]:
            return plan.point(cx + x, cy + y)

        def circle(r_m: float) -> None:
            pygame.draw.circle(surface, ACCENT, to_px(0, 0), plan.length(r_m), 1)

        reach = outer * 1.1
        _dashed(surface, ACCENT_DIM, to_px(-reach, 0), to_px(reach, 0))
        _dashed(surface, ACCENT_DIM, to_px(0, -reach), to_px(0, reach))
        circle(outer)
        circle(outer - thickness)
        circle(hub)
        for k in range(count):
            angle = 2 * math.pi * k / count
            ux, uy = math.cos(angle), math.sin(angle)
            px, py = -uy, ux
            half = spoke / 2.0
            corners = [(ux * hub + px * half, uy * hub + py * half),
                       (ux * (outer - thickness) + px * half, uy * (outer - thickness) + py * half),
                       (ux * (outer - thickness) - px * half, uy * (outer - thickness) - py * half),
                       (ux * hub - px * half, uy * hub - py * half)]
            pygame.draw.polygon(surface, ACCENT, [to_px(x, y) for x, y in corners], 1)
        if small:
            hangar = [(x * scale, y * scale) for x, y in _octagon(solid.HANGAR_WIDTH, solid.HANGAR_HEIGHT,
                                                                  solid.HANGAR_CHAMFER)]
            pygame.draw.polygon(surface, ACCENT, [to_px(x, y) for x, y in hangar], 1)
            mouth = [(x * scale, y * scale) for x, y in _octagon(solid.MOUTH_WIDTH, solid.MOUTH_HEIGHT, 0.0)]
            for (x0, y0), (x1, y1) in zip(mouth, mouth[1:] + mouth[:1]):
                _dashed(surface, ACCENT_DIM, to_px(x0, y0), to_px(x1, y1))
        else:
            chamber = _octagon(solid.CHAMBER_WIDTH, solid.CHAMBER_HEIGHT, solid.CHAMBER_CHAMFER)
            pygame.draw.polygon(surface, ACCENT, [to_px(x, y) for x, y in chamber], 1)
            if letter == 'B':
                orbit = solid.MEDIUM_RING_RADIUS - solid.MEDIUM_RING_THICKNESS / 2.0
                for k in range(solid.MEDIUM_SPOKES):  # between the lifts, as in the ring
                    angle = (k + 0.5) * math.tau / solid.MEDIUM_SPOKES
                    tx, ty = orbit * math.cos(angle), orbit * math.sin(angle)
                    pygame.draw.circle(surface, ACCENT, to_px(tx, ty), plan.length(solid.MEDIUM_THRUSTER_RADIUS), 1)

    def _draw_wheel(self, surface: pygame.Surface, plan: _Plan, letter: str, outer: float, centre: Point) -> None:
        """One ring to scale: its wheel (see _wheel), its letter and its sections."""
        self._wheel(surface, plan, letter, outer, centre)
        self._draw_letter(surface, plan, letter, outer, centre)
        small = letter == 'A'
        thickness = solid.RING_THICKNESS * outer / solid.REFERENCE_RADIUS if small else solid.MEDIUM_RING_THICKNESS
        self._draw_sections(surface, plan, letter, SMALL_SPOKES if small else solid.MEDIUM_SPOKES, outer - thickness,
                            centre)

    @staticmethod
    def _draw_letter(surface: pygame.Surface, plan: _Plan, letter: str, outer: float, centre: Point) -> None:
        """The ring's letter, its name, above its drawing on the left."""
        letter_surface = title_font(LETTER_SIZE).render(letter, True, ACCENT)
        top = plan.point(centre[0], centre[1] - outer)
        surface.blit(letter_surface, letter_surface.get_rect(bottomright=(top[0] - 10, top[1])))

    def _draw_scale_bar(self, surface: pygame.Surface, plan: _Plan, area: pygame.Rect) -> None:
        """A bar of 100 m at the bottom left, at the scale of the drawings."""
        bar = plan.length(100.0)
        left = area.left + MARGIN
        top = area.bottom - SCALE_BAR_BAND // 2
        pygame.draw.line(surface, TEXT_COLOR, (left, top), (left + bar, top), 1)
        for x in (left, left + bar):
            pygame.draw.line(surface, TEXT_COLOR, (x, top - 4), (x, top + 4), 1)
        label = body_font(LABEL_SIZE).render("100 m", True, TEXT_COLOR)
        surface.blit(label, label.get_rect(midleft=(left + bar + 8, top)))
