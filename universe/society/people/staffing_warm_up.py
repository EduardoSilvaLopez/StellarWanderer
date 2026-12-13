"""The background preparation of the staff: the settlements of the pilot's system whose staff has not been made yet in
this session are replayed a slice each frame (Staffing.advance with a deadline), so that what asks for all of them at
once (the asteroid names of the offers, the tidings) seldom finds one to make, and the game does not hang there.

What is made is frozen out of the garbage collector's full collections (gc.freeze), which would otherwise hang frames.

What the disk cache has is restored at once when the pilot comes to the system. Then the one the pilot is in comes
first, then the portal base, then the others. The replay stops only between two instants
of a settlement's history and goes on at the next frame with the same result, so the preparation changes nothing in what
is generated; a replay made in the background is kept on disk as any other (staffing_cache.py). `main` calls `step` in
every frame of the game and of the modal dialogs, with the time the frame would otherwise wait for the next one.
"""

from __future__ import annotations

import gc
import logging
import time
from datetime import datetime
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

from common.frame_watch import frame_watch

if TYPE_CHECKING:
    from universe.artifacts.settlements.settlement import Settlement
    from game_environment import GameEnvironment

logger = logging.getLogger(__name__)

MIN_SECONDS_PER_FRAME = 0.003  # of replay in a frame with no time to spare (an instant once begun is always finished)


class StaffingWarmUp:
    """Which settlement is being prepared, and since when (for the log)."""

    def __init__(self) -> None:
        self._started: Dict[int, tuple[float, int]] = {}  # by settlement seed: when its preparation began, and frames
        # The system being prepared and the date its settlements are made to: the game date when the pilot came (or the
        # game was loaded), not every new one, or the preparation would never end
        self._system: Optional[object] = None
        self._target: Optional[datetime] = None

    def step(self, environment: GameEnvironment, inside: Optional[Settlement], deadline: float) -> None:
        """One slice of the preparation of the first settlement still to make, if any, until `deadline` (of
        time.perf_counter), or MIN_SECONDS_PER_FRAME if that is sooner."""
        system = environment.nearest_system
        if system is None:
            return
        if system is not self._system or self._target is None:
            self._system, self._target = system, environment.date_time
            # What the cache has is restored at once, with the load or the crossing that brought the pilot here: a
            # restore cannot be cut in slices, and one pause is better than a stutter of them
            frame_watch.skip(2)
            # Without the garbage collector, which would run again and again while this many objects are made
            collecting: bool = gc.isenabled()
            gc.disable()
            try:
                for settlement in system.settlements():
                    if settlement.staffing.resume(self._target):
                        settlement.generate_staff(self._target)
                gc.freeze()
            finally:
                if collecting:
                    gc.enable()
        settlements: List[Settlement] = system.settlements()
        if system.portal_base is not None:
            settlements = [system.portal_base] + settlements[:-1]
        if inside is not None and inside in settlements:
            settlements = [inside] + [settlement for settlement in settlements if settlement is not inside]
        target: datetime = self._target
        pending: Optional[Settlement] = next((settlement for settlement in settlements
                                              if not settlement.staffing.made_to(target)), None)
        if pending is None:
            return
        began, frames = self._started.setdefault(pending.seed, (time.perf_counter(), 0))
        pending.generate_staff(environment.date_time, max(deadline, time.perf_counter() + MIN_SECONDS_PER_FRAME))
        if pending.staffing.made_to(target):
            self._started.pop(pending.seed, None)
            gc.freeze()
            logger.debug(f"Staff of {pending.name} made in the background: {frames + 1} frames, "
                        f"{time.perf_counter() - began:.1f} s")
        else:
            self._started[pending.seed] = (began, frames + 1)

    def progress(self, environment: GameEnvironment) -> Tuple[int, int]:
        """How many of the system's settlements have their staff made, and how many there are."""
        settlements: List[Settlement] = environment.nearest_system.settlements()
        target: Optional[datetime] = self._target if environment.nearest_system is self._system else None
        made: int = 0 if target is None else sum(1 for s in settlements if s.staffing.made_to(target))
        return made, len(settlements)


staffing_warm_up = StaffingWarmUp()  # the singleton, stepped by main
