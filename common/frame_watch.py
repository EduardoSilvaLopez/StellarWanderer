"""Finds the frames that hang, by the work they do (not the wait that holds the frame rate).

A frame over HITCH_SECONDS is logged as a warning, with the time of each phase and of the rare operations that ran in
it. At most one such warning is written per second; the hangs left out in between are counted in the next one.

The game loop marks the end of each phase (mark) between `begin`, right after the frame timer ticks, and `end`, right
before it ticks again; the drawing marks its own parts in between. Rare or first-use operations (a Km2 generated, a
rock batch built, a texture built, a belt sector, a save) are timed at their top calling method with `timed`; never nest
them, so the figures do not count twice. A modal dialog, which blocks for as long as the pilot takes, calls `discard`
so its frame is not reported. The last phase is the GPU one: pygame.display.flip is where a slow draw shows up, because
OpenGL
calls return before the work is done.

A game that runs slowly without hanging is warned of too: the mean frame over SLOW_WINDOW_SECONDS of watched frames,
once in each place (`place`, which the game sets) in a session.

Garbage collections that take longer than GC_SECONDS are logged too, since they hang a frame at random.

A warning is for what should not happen: pauses that are known to come (`skip`, `collect_and_freeze`) give none.

Besides the hangs, every PROFILE_SECONDS of watched frames the mean time of each phase is logged (one DEBUG line, the
slowest first): where the frame rate goes in an ordinary stretch of play, not only in the frames that hang. The
counts (`count`) of the work done, such as chunks uploaded or the queue's updates, are logged with them, and with each
hang, so that work done while the pilot is idle shows up even when it takes no time.
"""

from __future__ import annotations
import gc
import logging
import time
from contextlib import contextmanager
from typing import Callable, Dict, Iterator, List, Optional, Set, Tuple
from common.game_logging.constants import HITCH_SECONDS, GC_SECONDS, SLOW_FRAME_SECONDS, SLOW_WINDOW_SECONDS

logger = logging.getLogger(__name__)

HANG_LOG_INTERVAL_SECONDS = 1.0  # the least time between two hang warnings
PROFILE_SECONDS = 300.0  # the watched time that one profile line covers


class FrameWatch:
    """Times the phases of the current frame and reports it if it hung."""

    def __init__(self) -> None:
        self._frame_start: Optional[float] = None  # None: no frame is being watched
        self._to_skip: int = 0  # the frames to come that are not reported
        self._collecting_on_purpose: bool = False
        self._notes: List[str] = []  # what was on show in this frame, for the report of a hang
        self._last_mark: float = 0.0
        self._phases: List[Tuple[str, float]] = []
        self._operations: List[Tuple[str, float]] = []
        self._counts: Dict[str, int] = {}  # the work counted in this frame
        self._gc_started: float = 0.0
        self._last_hang_logged: float = float('-inf')
        self._hangs_left_out: int = 0
        self._profile: Dict[str, float] = {}  # the time of each phase since the last profile line
        self._profile_counts: Dict[str, int] = {}  # the work counted since the last profile line
        self._profile_frames: int = 0
        self._profile_seconds: float = 0.0
        # where the pilot is: a key that tells the places apart, and what to call this one in the log
        self.place: Optional[Callable[[], Tuple[str, str]]] = None
        self._window: Dict[str, float] = {}  # the time of each phase in the frames of the mean being made
        self._window_frames: int = 0
        self._window_seconds: float = 0.0
        self._slow_places: Set[str] = set()  # already warned of

    def begin(self) -> None:
        """A new frame starts (call right after the frame timer ticks)."""
        self._frame_start = self._last_mark = time.perf_counter()
        self._phases.clear()
        self._operations.clear()
        self._counts.clear()
        self._notes.clear()

    def note(self, text: str) -> None:
        """Says what this frame is about, to be told if it hangs."""
        self._notes.append(text)

    def skip(self, frames: int) -> None:
        """This frame and the ones after it, `frames` in all, are a known pause (an arrival): they are not reported."""
        self._to_skip = max(self._to_skip, frames)

    def collect_and_freeze(self) -> None:
        """A full garbage collection at a moment the pilot waits anyway (a load), and what survives it is left out of
        the later ones, which would otherwise hang a frame walking all that was loaded."""
        self._collecting_on_purpose = True
        try:
            gc.collect()
        finally:
            self._collecting_on_purpose = False
        gc.freeze()

    def count(self, name: str, amount: int = 1) -> None:
        """Adds `amount` to the work named `name` of this frame, and of the profile line being built."""
        self._counts[name] = self._counts.get(name, 0) + amount
        self._profile_counts[name] = self._profile_counts.get(name, 0) + amount

    def mark(self, phase: str) -> None:
        """The phase `phase` ends here: it started at the previous mark (or at `begin`)."""
        now = time.perf_counter()
        self._phases.append((phase, now - self._last_mark))
        self._last_mark = now

    @contextmanager
    def timed(self, operation: str) -> Iterator[None]:
        """Times a rare operation, to name it in the report of the frame it hangs."""
        started = time.perf_counter()
        try:
            yield
        finally:
            self._operations.append((operation, time.perf_counter() - started))

    def discard(self) -> None:
        """The frame being watched is not reported (a modal dialog ran in it)."""
        self._frame_start = None

    def end(self) -> None:
        """The frame ends (call right before the frame timer ticks): warns if it took longer than HITCH_SECONDS."""
        if self._frame_start is None:
            return
        now = time.perf_counter()
        total = now - self._frame_start
        self._frame_start = None
        if self._to_skip:
            self._to_skip -= 1
            return
        self._add_to_profile(total)
        self._watch_speed(total)
        if total <= HITCH_SECONDS:
            return
        if now - self._last_hang_logged < HANG_LOG_INTERVAL_SECONDS:
            self._hangs_left_out += 1
            return
        phases = ', '.join(f'{name} {seconds:.3f} s' for name, seconds in self._phases)
        operations = ', '.join(f'{name} {seconds:.3f} s' for name, seconds in self._operations)
        counts = ', '.join(f'{name} {amount}' for name, amount in self._counts.items())
        logger.warning(
            f'Frame hang: {total:.3f} s. Phases: {phases}.'
            + (f' Operations: {operations}.' if operations else '')
            + (f' On show: {", ".join(self._notes)}.' if self._notes else '')
            + (f' Counts: {counts}.' if counts else '')
            + (f' {self._hangs_left_out} more hangs since the last warning.' if self._hangs_left_out else ''))
        self._last_hang_logged = now
        self._hangs_left_out = 0

    def _add_to_profile(self, total: float) -> None:
        if total > HITCH_SECONDS:
            return  # the hangs are reported on their own, and would skew the mean
        for name, seconds in self._phases:
            self._profile[name] = self._profile.get(name, 0.0) + seconds
        self._profile_frames += 1
        self._profile_seconds += total
        if self._profile_seconds < PROFILE_SECONDS:
            return
        frames = self._profile_frames
        slowest = sorted(self._profile.items(), key=lambda item: item[1], reverse=True)
        counts = ', '.join(f'{name} {amount}' for name, amount in sorted(self._profile_counts.items()))
        logger.debug(f'Frame profile: {frames} frames, mean {1000 * self._profile_seconds / frames:.1f} ms. Phases: '
                    + ', '.join(f'{name} {1000 * seconds / frames:.1f} ms' for name, seconds in slowest) + '.'
                    + (f' Counts: {counts}.' if counts else ''))
        self._profile.clear()
        self._profile_counts.clear()
        self._profile_frames = 0
        self._profile_seconds = 0.0

    def _watch_speed(self, total: float) -> None:
        if total > HITCH_SECONDS:
            return  # a hang is no sign of the game's speed
        for name, seconds in self._phases:
            self._window[name] = self._window.get(name, 0.0) + seconds
        self._window_frames += 1
        self._window_seconds += total
        if self._window_seconds < SLOW_WINDOW_SECONDS:
            return
        mean = self._window_seconds / self._window_frames
        if mean > SLOW_FRAME_SECONDS:
            key, where = self.place() if self.place is not None else ('', 'an unknown place')
            if key not in self._slow_places:
                self._slow_places.add(key)
                slowest = sorted(self._window.items(), key=lambda item: item[1], reverse=True)[:5]
                logger.warning(
                    f'Slow frames: mean {1000 * mean:.0f} ms ({1 / mean:.0f} FPS) {where}. Slowest phases: '
                    + ', '.join(f'{name} {1000 * seconds / self._window_frames:.1f} ms' for name, seconds in slowest)
                    + '.')
        self._window.clear()
        self._window_frames = 0
        self._window_seconds = 0.0

    def watch_garbage_collector(self) -> None:
        """Logs the garbage collections longer than GC_SECONDS."""
        gc.callbacks.append(self._on_garbage_collection)

    def _on_garbage_collection(self, phase: str, info: dict) -> None:
        if phase == 'start':
            self._gc_started = time.perf_counter()
            return
        seconds = time.perf_counter() - self._gc_started
        if seconds > GC_SECONDS and not self._collecting_on_purpose:
            logger.warning(f"Garbage collection of generation {info['generation']} took {seconds:.3f} s.")


frame_watch = FrameWatch()  # the singleton: use it anywhere in the application
