"""Makes the textures of the laser turrets round a domed city basement (city_dome_gl.py): four fronts (two sets of
lenses, each also mirrored), the sides, the back and the top, in common/resources/textures.

    python -m tools.generate_laser_textures
"""

from __future__ import annotations
import math
import os
from typing import Sequence, Tuple

from PIL import Image, ImageDraw

from common.paths import resource_path

TEX = 1024              # drawn at this size
SAVED = 256
TAN, TAN_DARK, TAN_LIGHT = (186, 157, 108), (132, 109, 74), (212, 186, 138)
RECESS, DEEP, BLACK = (104, 86, 60), (66, 55, 40), (22, 22, 24)
BLUE, TEAL, RED, GREEN = (40, 56, 170), (22, 132, 140), (200, 92, 104), (34, 120, 72)

Colour = Tuple[int, int, int]
Draw = ImageDraw.ImageDraw


def scaled(colour: Sequence[int], f: float) -> Tuple[int, ...]:
    return tuple(min(255, int(c * f)) for c in colour)


# region Parts of a face
def bolt(draw: Draw, x: float, y: float, r: float = 7) -> None:
    draw.ellipse([x - r, y - r, x + r, y + r], fill=TAN_DARK)
    draw.ellipse([x - r + 2, y - r + 1, x + r - 3, y + r - 4], fill=TAN_LIGHT)


def panel(draw: Draw, x0: float, y0: float, x1: float, y1: float, fill: Colour = TAN) -> None:
    """A raised plate: lit above and to the left, bolted at its corners."""
    draw.rectangle([x0, y0, x1, y1], fill=fill)
    draw.line([(x0, y1), (x0, y0), (x1, y0)], fill=TAN_LIGHT, width=5)
    draw.line([(x0, y1), (x1, y1), (x1, y0)], fill=TAN_DARK, width=7)
    for x in (x0 + 18, x1 - 18):
        for y in (y0 + 18, y1 - 18):
            bolt(draw, x, y)


def rib(draw: Draw, a: Tuple[float, float], b: Tuple[float, float], width: int = 16) -> None:
    draw.line([(a[0] + 3, a[1] + 5), (b[0] + 3, b[1] + 5)], fill=TAN_DARK, width=width)
    draw.line([a, b], fill=TAN, width=width - 4)
    draw.line([(a[0], a[1] - width / 2 + 4), (b[0], b[1] - width / 2 + 4)], fill=TAN_LIGHT, width=2)


def lens(draw: Draw, x: float, y: float, r: float, glass: Colour) -> None:
    for radius, colour in ((r + 30, TAN_DARK), (r + 26, TAN_LIGHT), (r + 20, TAN), (r + 6, DEEP)):
        draw.ellipse([x - radius, y - radius, x + radius, y + radius], fill=colour)
    for step in range(12):
        k = step / 12.0
        radius = r * (1.0 - k * 0.8)
        draw.ellipse([x - radius - k * r * 0.12, y - radius - k * r * 0.12,
                      x + radius - k * r * 0.12, y + radius - k * r * 0.12], fill=scaled(glass, 0.7 + 0.75 * k))
    draw.ellipse([x - r * 0.55, y - r * 0.6, x - r * 0.2, y - r * 0.3], fill=scaled(glass, 2.4))
    for k in range(8):
        a = math.pi / 8 + k * math.pi / 4
        bolt(draw, x + (r + 17) * math.cos(a), y + (r + 17) * math.sin(a), 6)


def louvres(draw: Draw, x: float, y: float, columns: int, rows: int, width: float, step: float) -> None:
    for c in range(columns):
        left = x + c * (width + 16)
        for r in range(rows):
            top = y + r * step
            draw.rounded_rectangle([left, top, left + width, top + step * 0.55], radius=step * 0.25, fill=DEEP)
            draw.line([(left + 6, top), (left + width - 6, top)], fill=TAN_LIGHT, width=4)
# endregion


# region Faces
def front(upper_left: Colour, lower_left: Colour, upper_right: Colour, mirrored: bool = False) -> Image.Image:
    """`mirrored`: the two optics housings change sides; the light stays where it was."""
    image = Image.new('RGB', (TEX, TEX), DEEP)
    draw = ImageDraw.Draw(image)
    # the middle recess: electronics behind a cut-out frame
    panel(draw, 340, 130, 684, 900, RECESS)
    panel(draw, 420, 170, 610, 500, scaled(TAN, 0.72))
    draw.rectangle([450, 230, 580, 285], fill=BLACK)
    for k in range(4):
        draw.ellipse([460 + k * 30, 245, 480 + k * 30, 270], fill=(60, 60, 66))
    draw.polygon([(350, 140), (674, 140), (610, 185), (414, 185)], fill=TAN)
    for a, b in (((340, 210), (420, 330)), ((684, 210), (610, 330)), ((420, 330), (340, 500)),
                 ((610, 330), (684, 500))):
        rib(draw, a, b, 34)
    panel(draw, 335, 520, 689, 580)
    for a, b in (((380, 580), (475, 700)), ((644, 580), (549, 700)), ((475, 700), (475, 1015)),
                 ((549, 700), (549, 1015)), ((475, 700), (549, 700))):
        rib(draw, a, b, 40)
    bolt(draw, 512, 790, 14)
    # the two optics housings
    def at(x: float) -> float:
        return TEX - x if mirrored else x

    for x0, x1 in ((10, 350), (674, 1014)):
        panel(draw, x0, 40, x1, 930)
        for a, b in (((x0 + 30, 640), (x1 - 30, 900)), ((x1 - 30, 640), (x0 + 30, 900))):
            rib(draw, a, b)
        rib(draw, (x0 + 20, 630), (x1 - 20, 630), 22)
    lens(draw, at(178), 240, 118, upper_left)
    lens(draw, at(140), 520, 66, lower_left)
    lens(draw, at(836), 240, 112, upper_right)
    lens(draw, at(790), 505, 50, BLACK)
    lens(draw, at(790), 710, 40, GREEN)
    panel(draw, min(at(880), at(990)), 610, max(at(880), at(990)), 760, scaled(TAN, 0.9))
    for x in range(360, 660, 26):
        draw.rectangle([x, 940, x + 14, 985], fill=BLACK)
    return image


def side() -> Image.Image:
    image = Image.new('RGB', (TEX, TEX), TAN_DARK)
    draw = ImageDraw.Draw(image)
    panel(draw, 8, 8, 1016, 1016)
    for x in (250, 610, 800):
        draw.line([(x, 40), (x, 984)], fill=TAN_DARK, width=8)
        draw.line([(x + 8, 40), (x + 8, 984)], fill=TAN_LIGHT, width=3)
    for top in (300, 660):
        panel(draw, 300, top, 570, top + 200)
        louvres(draw, 325, top + 35, 3, 4, 62, 40)
    for x in range(60, 1000, 150):
        bolt(draw, x, 45)
        bolt(draw, x, 980)
    return image


def back() -> Image.Image:
    image = Image.new('RGB', (TEX, TEX), TAN_DARK)
    draw = ImageDraw.Draw(image)
    panel(draw, 8, 8, 1016, 1016)
    for x0, x1 in ((60, 460), (564, 964)):
        panel(draw, x0, 70, x1, 620)
        louvres(draw, x0 + 60, 150, 1, 8, 280, 50)
    panel(draw, 250, 680, 774, 950, scaled(TAN, 0.9))
    for k in range(5):
        x = 320 + k * 95
        draw.ellipse([x - 30, 770, x + 30, 830], fill=BLACK)
        draw.ellipse([x - 16, 784, x + 16, 816], fill=(70, 70, 76))
        draw.arc([x - 60, 810, x + 20, 1060], 270, 80, fill=BLACK, width=14)
    return image


def top() -> Image.Image:
    image = Image.new('RGB', (TEX, TEX), TAN_DARK)
    draw = ImageDraw.Draw(image)
    panel(draw, 8, 8, 1016, 1016)
    draw.polygon([(350, 1016), (674, 1016), (600, 560), (424, 560)], fill=RECESS)
    panel(draw, 120, 120, 904, 440, scaled(TAN, 1.04))
    for x in range(180, 880, 90):
        draw.line([(x, 160), (x, 400)], fill=TAN_DARK, width=6)
    panel(draw, 470, 30, 554, 100, TAN_DARK)
    return image
# endregion


def main() -> None:
    fronts = (front(BLUE, BLUE, BLUE), front(TEAL, GREEN, RED), front(BLUE, BLUE, BLUE, True),
              front(TEAL, GREEN, RED, True))
    images = {f'laser_front_{k + 1}': image for k, image in enumerate(fronts)}
    images.update(laser_side=side(), laser_back=back(), laser_top=top())
    for name, image in images.items():
        path = resource_path('textures', f'{name}.png')
        image.resize((SAVED, SAVED), Image.Resampling.LANCZOS).save(path)
        print(os.path.relpath(path))


if __name__ == '__main__':
    main()
