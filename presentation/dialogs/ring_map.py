"""The map of the rings of a portal base, shown in place of the Chat until the pilot chooses one (see settlement_screen.py):
the rings seen from the star, drawn to scale like a CAD plan. The small ring A has its hangar in front. A middle ring has
its chamber, its hub and spokes, and its rim; the first middle ring also has its thrusters. A click on a drawing, or
Enter with the keyboard on it, chooses that ring, and a right-click elsewhere in the Chat brings the map back.

The sizes are the rings' own, from universe/artifacts/settlements/portal_base_solid.py; the arrangement of the three is
only schematic."""

from __future__ import annotations
import math
from typing import Optional, Tuple
import pygame

from universe.artifacts.settlements import portal_base_solid as solid
from .dialog_fonts import body_font, title_font
from .message_dialog import ACCENT, ACCENT_DIM, TEXT_COLOR
from .mission_board_dialog import ROW_FILL

HEADING = 'Select Ring:'
HEADING_SIZE = 22
LABEL_SIZE = 14
LETTER_SIZE = 26
MARGIN = 16
HEADING_BAND = 48  # px, above the drawings
SCALE_BAR_BAND = 40  # px, below the drawings: the scale bar
GAP = 120.0  # m between the drawings
SMALL_SPOKES = 4
MIDDLE_CENTRE_ANGLE = 45.0  # degrees: the first thruster, the others every 90 degrees
LEADER_ANGLE = -35.0  # degrees: where the dimension of each radius is drawn
DASH = 8  # px
GAP_PX = 5  # px, between the dashes of the centre lines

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


def _centre(letter: str, radius: float) -> Point:
    """Where the ring `letter` is in the plan: the small one above the middle rings, B on the left, C on the right."""
    middle = solid.MEDIUM_RING_RADIUS
    if letter == 'B':
        return -(middle + GAP / 2.0), 0.0
    if letter == 'C':
        return middle + GAP / 2.0, 0.0
    return 0.0, -(middle + GAP + radius)


def _radius(letter: str, radius: float) -> float:
    """The outer radius of the ring `letter`, whose small ring's radius is `radius`."""
    return radius if letter == 'A' else solid.MEDIUM_RING_RADIUS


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
        a = along
        b = min(along + DASH, length)
        pygame.draw.line(surface, colour, (start[0] + ux * a, start[1] + uy * a),
                         (start[0] + ux * b, start[1] + uy * b), 1)


def _octagon(width: float, height: float, chamfer: float) -> list[Point]:
    """A rectangle of `width` x `height` (m) centred on the origin, its four corners cut by `chamfer`, in order."""
    w, h, c = width / 2.0, height / 2.0, chamfer
    return [(w - c, -h), (w, -h + c), (w, h - c), (w - c, h), (-w + c, h), (-w, h - c), (-w, -h + c), (-w + c, -h)]


class RingMap:
    """The rings `rings` (letter and outer radius of the small one, see _radius) as drawings in the rectangle of `draw`."""

    def __init__(self, rings: Tuple[Tuple[str, float], ...]) -> None:
        self.rings: Tuple[Tuple[str, float], ...] = rings
        self.letters: Tuple[str, ...] = tuple(letter for letter, _ in rings)
        self._hits: list[Tuple[str, pygame.Rect]] = []  # where each drawing was last drawn, for the clicks

    def choose_at(self, position: Tuple[int, int]) -> Optional[str]:
        """The ring whose drawing is at `position`, as last drawn, or None."""
        return next((letter for letter, rect in self._hits if rect.collidepoint(position)), None)

    def draw(self, surface: pygame.Surface, area: pygame.Rect, focus: Optional[str]) -> None:
        """The map in `area`. `focus` is the ring the keyboard is on, if any."""
        pygame.draw.rect(surface, ROW_FILL, area)
        pygame.draw.rect(surface, ACCENT_DIM, area, 1)
        surface.blit(title_font(HEADING_SIZE).render(HEADING, True, ACCENT), (area.left + MARGIN, area.top + MARGIN))
        plan_area = pygame.Rect(area.left + MARGIN, area.top + HEADING_BAND, area.width - 2 * MARGIN,
                                area.height - HEADING_BAND - SCALE_BAR_BAND)
        low, high = self._extent()
        plan = _Plan(plan_area, low, high)
        self._hits = []
        for letter, radius in self.rings:
            centre = _centre(letter, radius)
            outer = _radius(letter, radius)
            self._draw_wheel(surface, plan, letter, radius, centre)
            pixel = plan.point(*centre)
            half = plan.length(outer)
            self._hits.append((letter, pygame.Rect(pixel[0] - half, pixel[1] - half, 2 * half, 2 * half)))
            if letter == focus:
                pygame.draw.circle(surface, TEXT_COLOR, pixel, half + MARGIN // 2, 2)
        self._draw_scale_bar(surface, plan, area)

    def _extent(self) -> Tuple[Point, Point]:
        """The box (m) round all the rings, with a margin for their labels."""
        boxes = []
        for letter, radius in self.rings:
            cx, cy = _centre(letter, radius)
            outer = _radius(letter, radius)
            boxes.append((cx - outer, cy - outer, cx + outer, cy + outer))
        margin = 60.0
        low = (min(box[0] for box in boxes) - margin, min(box[1] for box in boxes) - margin)
        high = (max(box[2] for box in boxes) + margin, max(box[3] for box in boxes) + margin)
        return low, high

    def _draw_wheel(self, surface: pygame.Surface, plan: _Plan, letter: str, radius: float, centre: Point) -> None:
        """One ring: its centre lines, its rim (outer and floor), its spokes and hub, its chamber or hangar, and its
        thrusters, each at its own size, with the dimension of its radius."""
        cx, cy = centre
        outer = _radius(letter, radius)
        small = letter == 'A'
        scale = radius / solid.REFERENCE_RADIUS  # the small ring's dimensions grow with its radius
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
                for k in range(4):
                    angle = math.radians(MIDDLE_CENTRE_ANGLE + 90 * k)
                    tx, ty = orbit * math.cos(angle), orbit * math.sin(angle)
                    pygame.draw.circle(surface, ACCENT, to_px(tx, ty), plan.length(solid.MEDIUM_THRUSTER_RADIUS), 1)
        self._draw_radius(surface, plan, letter, outer, centre)

    def _draw_radius(self, surface: pygame.Surface, plan: _Plan, letter: str, outer: float, centre: Point) -> None:
        """The dimension of the outer radius: a leader from the centre to the rim, with its value and the ring's letter
        beside it."""
        cx, cy = centre
        angle = math.radians(LEADER_ANGLE)
        end = (cx + outer * math.cos(angle), cy + outer * math.sin(angle))
        start_px, end_px = plan.point(cx, cy), plan.point(*end)
        pygame.draw.line(surface, TEXT_COLOR, start_px, end_px, 1)
        font = body_font(LABEL_SIZE)
        value = font.render(f"R {outer:.0f} m", True, TEXT_COLOR)
        surface.blit(value, value.get_rect(midleft=(end_px[0] + 6, end_px[1])))
        letter_surface = title_font(LETTER_SIZE).render(letter, True, ACCENT)
        surface.blit(letter_surface, letter_surface.get_rect(bottomright=(plan.point(cx, cy - outer)[0] - 10,
                                                                          plan.point(cx, cy - outer)[1])))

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
