"""Quads kept in GPU buffers: what the excavation and the outposts are drawn from, built once and placed by a matrix.

A lit mesh has normals and a material colour (0..255) and is lit on the CPU for the sun (`Mesh.light`), as the shadow
receiver (ShadowedSurface) works on lit colours; a baked one has the colours it is drawn with; a plain one has positions
only (for the depth passes). `Quads` collects quads one by one to make a mesh.
"""

from __future__ import annotations
from typing import List, Optional, Sequence, Tuple

import numpy as np
from OpenGL import GL

from presentation.constants import SURFACE_STARLIGHT


def _white_texture() -> int:
    """A 4 x 4 texture of white (four wide, so that a row of RGB is a multiple of 4 bytes, which OpenGL assumes)."""
    texture = int(GL.glGenTextures(1))
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_NEAREST)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_NEAREST)
    GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGB, 4, 4, 0, GL.GL_RGB, GL.GL_UNSIGNED_BYTE,
                    np.full((4, 4, 3), 255, dtype=np.uint8))
    return texture


def _upload(array: np.ndarray, usage: int = GL.GL_STATIC_DRAW) -> int:
    buffer = int(GL.glGenBuffers(1))
    GL.glBindBuffer(GL.GL_ARRAY_BUFFER, buffer)
    GL.glBufferData(GL.GL_ARRAY_BUFFER, array.nbytes, np.ascontiguousarray(array), usage)
    return buffer


class Mesh:
    """Quads kept in GPU buffers. A lit mesh has normals and a material colour (0..255), lit on the CPU for the sun
    (`light`); a baked one has the colours it is drawn with; a plain one has positions only."""

    white: int = 0           # a texture of white, for what is not textured (made when first needed)
    ambient: float = SURFACE_STARLIGHT  # the brightness of a face the sun does not reach, where lit

    def __init__(self, positions: np.ndarray, normals: Optional[np.ndarray] = None,
                 colours: Optional[np.ndarray] = None, uvs: Optional[np.ndarray] = None, lit: bool = False,
                 primitive: int = GL.GL_QUADS) -> None:
        self.primitive = primitive
        self.count = len(positions)
        self._position = _upload(positions.astype(np.float32))
        self._uv = _upload(uvs.astype(np.float32)) if uvs is not None else 0
        self._normals = normals.astype(np.float32) if lit and normals is not None else None
        self._material = colours.astype(np.float32) / 255.0 if lit and colours is not None else None
        self._lit_key: Optional[tuple] = None
        if self._material is not None:
            self._colour = _upload(np.zeros((self.count, 3), dtype=np.uint8), GL.GL_DYNAMIC_DRAW)
        elif colours is not None:
            self._colour = _upload(colours.astype(np.uint8))
        else:
            self._colour = 0

    def light(self, sun: np.ndarray, tint: np.ndarray) -> None:
        """Lights the mesh for `sun` (a unit vector in the mesh's frame) and a ground colour `tint` (0..255): the
            colours
        the surface light would give each face. Skipped when neither has moved."""
        if self._material is None or self._normals is None:
            return
        key = (round(float(sun[0]), 3), round(float(sun[1]), 3), round(float(sun[2]), 3), tuple(float(c) for c in tint))
        if key == self._lit_key:
            return
        self._lit_key = key
        brightness = self.ambient + (1.0 - self.ambient) * np.maximum(0.0, self._normals @ sun)
        colours = np.clip(self._material * (tint * brightness[:, None]), 0, 255).astype(np.uint8)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._colour)
        GL.glBufferSubData(GL.GL_ARRAY_BUFFER, 0, colours.nbytes, np.ascontiguousarray(colours))

    def move(self, positions: np.ndarray) -> None:
        """New places for the same points."""
        data = np.ascontiguousarray(positions, dtype=np.float32)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._position)
        GL.glBufferSubData(GL.GL_ARRAY_BUFFER, 0, data.nbytes, data)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)

    def draw(self, texture: int = 0, runs: Optional[Tuple[np.ndarray, np.ndarray]] = None) -> None:
        """All of the mesh, or only `runs` of it: the first vertex and the count of each piece to draw."""
        if runs is not None and not len(runs[0]):
            return
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._position)
        GL.glVertexPointer(3, GL.GL_FLOAT, 0, None)
        if self._colour:
            GL.glEnableClientState(GL.GL_COLOR_ARRAY)
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._colour)
            GL.glColorPointer(3, GL.GL_UNSIGNED_BYTE, 0, None)
        if not Mesh.white:
            Mesh.white = _white_texture()
        GL.glEnable(GL.GL_TEXTURE_2D)
        GL.glBindTexture(GL.GL_TEXTURE_2D, texture if (texture and self._uv) else Mesh.white)
        if self._uv and texture:
            GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._uv)
            GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, None)
        self._draw_arrays(self.primitive, runs)
        self._end()

    def draw_depth(self, runs: Optional[Tuple[np.ndarray, np.ndarray]] = None) -> None:
        """The positions alone, for the depth passes; all of the mesh, or only `runs` of it (see draw)."""
        if runs is not None and not len(runs[0]):
            return
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._position)
        GL.glVertexPointer(3, GL.GL_FLOAT, 0, None)
        self._draw_arrays(GL.GL_QUADS, runs)
        self._end()

    def _draw_arrays(self, primitive: int, runs: Optional[Tuple[np.ndarray, np.ndarray]]) -> None:
        if runs is None:
            GL.glDrawArrays(primitive, 0, self.count)
        else:
            GL.glMultiDrawArrays(primitive, runs[0], runs[1], len(runs[0]))

    @staticmethod
    def _end() -> None:
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
        for state in (GL.GL_VERTEX_ARRAY, GL.GL_COLOR_ARRAY, GL.GL_TEXTURE_COORD_ARRAY):
            GL.glDisableClientState(state)
        GL.glDisable(GL.GL_TEXTURE_2D)


class Quads:
    """Quads collected one by one, to be made into a mesh."""

    def __init__(self) -> None:
        self.positions: List[Sequence[float]] = []
        self.normals: List[Sequence[float]] = []
        self.colours: List[Sequence[float]] = []
        self.uvs: List[Sequence[float]] = []

    def add(self, points: Sequence[Sequence[float]], normal: Optional[Sequence[float]] = None,
            colour: Optional[Sequence[float]] = None, uvs: Optional[Sequence[Sequence[float]]] = None) -> None:
        self.positions.extend(points)
        if normal is not None:
            self.normals.extend([normal] * 4)
        if colour is not None:
            self.colours.extend([colour] * 4)
        if uvs is not None:
            self.uvs.extend(uvs)

    def mesh(self, lit: bool = False) -> Mesh:
        return Mesh(np.array(self.positions), np.array(self.normals) if self.normals else None,
                     np.array(self.colours) if self.colours else None, np.array(self.uvs) if self.uvs else None, lit)
