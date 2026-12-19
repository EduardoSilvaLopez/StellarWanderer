"""Stellar Wanderer — first-person cockpit view.

Controls:
    Keypad +, Insert   compress time 10x further, up to 1 000 000 s/s
    Keypad -, Supr     step back down, no slower than 1 s/s
    W/X        thrust forward/backward
    A/D        thrust left/right
    Numpad 8/2 pitch down/up (unbound), thrust down/up (bound), or - and ` on a Spanish keyboard
    Numpad 4/6 yaw left/right, or ñ and ç on a Spanish keyboard
    Q/E        roll left/right
    S          brake (linear and rotational)
    SPACE      switch the scanner beam on (heats a targeted rock, collects ore from a targeted mine); with the scoop
               open over an icy world, at rest, the scoop takes raw water instead; on a targeted
               settlement, enter it (the ship must be landed): a screen over the whole window, the other state of the
               game, where it goes on; its Leave button leaves it
    M          place mine
    Keypad 5   open or close the scoop's view in the scanner's place (with a scoop installed, up to 100 m/s at x1; with
               the time compressed, only while the ship is stationary)
    O          show or hide the orbit of the targeted body
    Esc       open the starting dialog (new game, load, save, exit game), in the cockpit and inside a settlement; Esc
               again resumes. Game time is paused while a dialog is open.
"""

from __future__ import annotations
from collections import defaultdict
from functools import partial
import gc
from typing import Iterator, Optional, Tuple
import math
import multiprocessing
import os
from pathlib import Path
import sys
import time

from universe.society.politics.political_entity import THOSE_WHO_SHARE

# The compiled bytecode goes to temp/pycache, not next to each source file. Set before the project's imports.
if not getattr(sys, 'frozen', False):
    sys.pycache_prefix = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'temp', 'pycache')

import pygame
import logging
from common import sound_events
from common.game_logging import configure_logging, log_to_seed
from presentation.font_cache import FontCache
from presentation.scene.planetary.terrain_gl import TerrainGl
import game_environment as gem
from universe.society.people import knowledge
from presentation import audio
from common.paths import resource_path
from common.units import format_compact_distance
import universe.society.people.player as player_module
from savefile import Savefile, SavefileError
from presentation.dialogs import (
    Dialog, DialogResult, KnownSystemsDialog, Message, MessageDialog, KnownPeopleDialog, ShipSpecificationsDialog,
    StartingDialog, PilotIdentityDialog, ContactsDialog, confirm,
    PendingMissionsDialog, SettlementScreenDialog, next_pending_message, run_in_window, show_message
)
from universe.artifacts.settlements.outpost import Outpost
from universe.artifacts.settlements.portal_base import PortalBase
from universe.artifacts.settlements.portal_defence import PortalDefence
from universe.artifacts.settlements.airspace import AirspaceDefence
from universe.artifacts.spaceships.long_distance_advice import LongDistanceAdvisor
from presentation.opengl_gui import OpenGLGui
from presentation.scene.artificial.portal_base_hero import PortalBaseHero
from presentation.scene.artificial.city_basement_gl import CityBasementGl
from presentation.cockpit.instruments.clock import Clock
from presentation.cockpit.instruments.notification import notification_bar
from presentation.cockpit.instruments.cockpit_buttons import MISSIONS, SHIP, SYSTEMS, CockpitButtons
from presentation.cockpit.instruments.orbit_button import OrbitButton
from presentation.cockpit.instruments.cargo import Cargo
from presentation.cockpit.instruments.broken import Repair
from presentation.cockpit.instruments.travel_button import TravelButton
from universe.artifacts.spaceships.orbit_assist import OrbitAssist
from universe.artifacts.spaceships.travel_assist import TravelAssist
from presentation.cockpit.instruments.world_map import WorldMap
from common.frame_watch import frame_watch
from common.updating import update_queue
from universe.society.people.staffing_warm_up import staffing_warm_up

logger = logging.getLogger(__name__)

WINDOW_TITLE = 'Stellar Wanderer'
WINDOW_SIZE = (1920, 1080)
WINDOW_ICON_SIZE = (32, 32)  # the installer's icon (presentation/game_icon.png), reduced for the title bar and taskbar
MIN_SIZE = (640, 400)
FPS = 60
FRAME_MARGIN = 0.004  # s of each frame left free after the staff's preparation, for the events of the next one

EPOCH = gem.GameEnvironment.EPOCH
# the keyboard while the settlement screen is open: no key is held, so the ship is not flown
NO_KEYS = defaultdict(bool)
# The Spanish keyboard has no numpad: these keys also steer the ship, as the numpad keys they stand for (the numpad
# keys still work).
NUMPAD_2_ALIAS = pygame.K_BACKQUOTE  # `
NUMPAD_4_ALIAS = 241  # ñ
NUMPAD_6_ALIAS = 231  # ç
NUMPAD_8_ALIAS = pygame.K_MINUS  # -


def center_window_on_screen(window_title: str, window_size: Tuple[int, int]) -> None:
    """Center a window on the screen. Windows only."""
    if os.name != 'nt':
        return

    try:
        import ctypes

        # Get window handle by title
        hwnd = ctypes.windll.user32.FindWindowW(None, window_title)
        if not hwnd:
            return

        # Get screen dimensions
        screen_width = ctypes.windll.user32.GetSystemMetrics(0)
        screen_height = ctypes.windll.user32.GetSystemMetrics(1)

        # Calculate center position
        window_width, window_height = window_size
        x = (screen_width - window_width) // 2
        y = (screen_height - window_height) // 2

        # Move window (SWP_NOZORDER = 0x0004)
        ctypes.windll.user32.SetWindowPos(hwnd, 0, x, y, window_width, window_height, 0x0004)
    except Exception as e:
        logger.debug(f"Failed to center window: {e}")


def resize_window(width: int, height: int) -> pygame.Surface:
    """Re-create the OpenGL window at the requested size (never below MIN_SIZE)."""
    size = (max(width, MIN_SIZE[0]), max(height, MIN_SIZE[1]))
    pygame.display.gl_set_attribute(pygame.GL_STENCIL_SIZE, 8)  # the mask of the sky seen through a Portal
    return pygame.display.set_mode(size, pygame.OPENGL | pygame.DOUBLEBUF | pygame.RESIZABLE)


def run_modal_dialog(
        dialog: Dialog, screen: pygame.Surface, gui: OpenGLGui, fonts: FontCache, clock: pygame.time.Clock,
        background: Optional[Iterator[None]] = None
        ) -> Tuple[DialogResult, pygame.Surface]:
    """Show `dialog` above the frozen game until it returns a result.

    Game time is paused for as long as this runs: nothing that advances it (the game clock, movement,
    scanner, the update queue) is called here, the game frame behind the dialog
    is just re-rendered unchanged. Each frame takes one step of `background`, work for a later dialog that is shared out
    here, while the pilot is busy, or else of the staff's preparation (staffing_warm_up.py). Returns the result and the
    (possibly resized) window."""
    player = player_module.current_player
    if player.ship.laser.firing:
        player.ship.laser.cease_fire()
    audio.stop_loops()
    audio.play(dialog.OPEN_SOUND)
    frame_watch.discard()  # the pilot decides how long it takes

    result = None
    while result is None:
        frame_started = time.perf_counter()
        for event in pygame.event.get():
            if event.type == pygame.VIDEORESIZE:
                screen = resize_window(event.w, event.h)
                continue
            result = dialog.handle_event(dialog.localize_event(event, pygame.display.get_window_size()))
            if result is not None:
                break
        if background is not None and result is None:
            next(background, None)
        gui.draw(screen, fonts, gem.current_environment, player,
                 top_layer=dialog.compose_overlay(pygame.display.get_window_size()))
        pygame.display.flip()
        if background is None and result is None:
            staffing_warm_up.step(gem.current_environment, player.inside, frame_started + 1 / FPS - FRAME_MARGIN)
        clock.tick(FPS)
    clock.tick()  # restart the frame timer, so the time spent in the dialog is not part of the next dt
    audio.play(dialog.CLOSE_SOUND)
    return result, screen


def run_dialog_alone(
        dialog: Dialog, screen: pygame.Surface, gui: OpenGLGui, fonts: FontCache, clock: pygame.time.Clock
        ) -> Tuple[DialogResult, pygame.Surface]:
    """Show `dialog` on a black window, for when there is no game to show behind it (before the first one, or after
    a load that failed and left none). Returns the result and the (possibly resized) window."""
    result = None
    while result is None:
        for event in pygame.event.get():
            if event.type == pygame.VIDEORESIZE:
                screen = resize_window(event.w, event.h)
                continue
            result = dialog.handle_event(dialog.localize_event(event, pygame.display.get_window_size()))
            if result is not None:
                break
        size = pygame.display.get_window_size()
        layer = pygame.Surface(size, pygame.SRCALPHA)
        layer.fill((0, 0, 0, 255))
        layer.blit(dialog.compose_overlay(size), (0, 0))
        gui.draw_full_screen(layer)
        pygame.display.flip()
        clock.tick(FPS)
    return result, screen


def start_game_safely(
        choice: DialogResult, screen: pygame.Surface, gui: OpenGLGui, fonts: FontCache, clock: pygame.time.Clock,
        game_running: bool
        ) -> Tuple[bool, pygame.Surface]:
    """start_game(*choice). A save that cannot be loaded (SavefileError) leaves the game as it was: the pilot is told
    why, and asked again what to do (the starting dialog). Returns (keep running, window)."""
    while True:
        try:
            start_game(*choice)
            return True, screen
        except SavefileError as error:
            if gem.current_environment is not None:
                frame_watch.collect_and_freeze()  # the game that stays
            # Over the game that is still there, or alone when there is none.
            show = run_modal_dialog if gem.current_environment is not None else run_dialog_alone
            result, screen = show(MessageDialog(Message(title='SAVEGAME NOT LOADED', text=error.text)),
                                  screen, gui, fonts, clock)
            if result[0] == 'exit':
                return False, screen
        while True:
            result, screen = show(StartingDialog(game_running=game_running), screen, gui, fonts, clock)
            if result[0] == 'exit':
                return False, screen
            if result[0] != 'save':
                break
            keep_running, screen = save_from_menu(result[1], screen, gui, fonts, clock)
            if not keep_running:
                return False, screen
        if result[0] not in ('new', 'load'):
            return True, screen  # back to the game
        choice = result
        show_loading(gui, fonts)


def draw_settlement_view(settlement_screen: SettlementScreenDialog, fonts: FontCache,
                         size: Tuple[int, int]) -> pygame.Surface:
    """What the window shows while the pilot is inside a settlement: its screen, with the clock over its name, on the
    left
    (SettlementScreenDialog.clock_topleft), and the cockpit's notification bar along the bottom, under both blocks. The
    gui
    draws it (OpenGLGui.full_screen_source), and the dialogs over it."""
    layer = settlement_screen.compose_overlay(size)
    frame_watch.mark('settlement screen')
    player = player_module.current_player
    Clock.draw(layer, fonts, gem.current_environment.date_time, player.time_scale, *size,
               topleft=settlement_screen.clock_topleft(size), dangerous=player.is_time_scale_dangerous())
    frame_watch.mark('settlement clock')
    bar_height = settlement_screen.notification_height(size)
    notification_bar.draw(layer, fonts, size[0], size[1] - bar_height, bar_height, player.ship)
    frame_watch.mark('settlement notification bar')
    return layer


def sync_settlement_screen(
        player: player_module.Player, settlement_screen: Optional[SettlementScreenDialog], gui: OpenGLGui,
        fonts: FontCache
        ) -> Optional[SettlementScreenDialog]:
    """The screen of the settlement the pilot is inside (`Player.inside`), or None in the cockpit: it is made when they
    have just gone in, or a load or a new game has put them somewhere else, and the gui is told to draw it in place of
    the cockpit. Call it after anything that may change where the pilot is."""
    inside = player.inside
    if inside is None:
        settlement_screen = None
    elif settlement_screen is None or settlement_screen.settlement is not inside:
        with frame_watch.timed('settlement screen made'):
            settlement_screen = SettlementScreenDialog(inside)
    gui.full_screen_source = None if settlement_screen is None \
        else partial(draw_settlement_view, settlement_screen, fonts)
    return settlement_screen


def open_knowledge(
        pressed: str, screen: pygame.Surface, gui: OpenGLGui, fonts: FontCache, clock: pygame.time.Clock
        ) -> Tuple[bool, pygame.Surface]:
    """The dialog of a knowledge button (presentation/cockpit/instruments/cockpit_buttons.py): the missions, else the
    known systems, the known people or the ship. Returns (keep running, window)."""
    if pressed == MISSIONS:
        return manage_missions(screen, gui, fonts, clock)
    if pressed == SHIP:
        dialog = ShipSpecificationsDialog(player_module.current_player.ship)
    else:
        dialog = KnownSystemsDialog() if pressed == SYSTEMS else KnownPeopleDialog()
    result, screen = run_modal_dialog(dialog, screen, gui, fonts, clock)
    return result[0] != 'exit', screen


def show_pending_messages(
        screen: pygame.Surface, gui: OpenGLGui, fonts: FontCache, clock: pygame.time.Clock
        ) -> Tuple[bool, pygame.Surface]:
    """Show the queued messages in order (show_message), each answer going to its callback.
    Returns (keep running, window): closing the window while a message is open stops the game."""
    pending_message = next_pending_message()
    while pending_message is not None:
        result, screen = run_modal_dialog(MessageDialog(pending_message.message), screen, gui, fonts, clock)
        if result[0] == 'exit':
            return False, screen
        if pending_message.on_result is not None:
            pending_message.on_result(result[1])  # the pressed button's index, None for Esc
        pending_message = next_pending_message()
    return True, screen


def manage_missions(
        screen: pygame.Surface, gui: OpenGLGui, fonts: FontCache, clock: pygame.time.Clock
        ) -> Tuple[bool, pygame.Surface]:
    """The missions of the pilot (the cockpit's MISSIONS button). Forgetting the asteroid of a finished mission asks
    first (its message is shown, then the missions open again). Returns (keep running, window)."""
    while True:
        result, screen = run_modal_dialog(
            PendingMissionsDialog(player_module.current_player.missions), screen, gui, fonts, clock)
        if result[0] != 'forget':
            return result[0] != 'exit', screen
        mission = result[1]
        confirm(
            title='FORGET ASTEROID?',
            text='Forget this asteroid?',
            confirm_label='Forget',
            on_confirm=mission.forget,
        )
        keep_running, screen = show_pending_messages(screen, gui, fonts, clock)
        if not keep_running:
            return False, screen


def start_game(action: str, value: str | int) -> None:
    """Replace the current game with a new one ('new', seed) or a saved one ('load', path)."""
    audio.stop_loops()
    gc.unfreeze()  # the game being left is garbage now (if the load fails it is not: start_game_safely freezes it again)
    if action == 'load':
        if not isinstance(value, str):
            raise Exception("A saved game is loaded from its file path.")
        loading_since: float = time.perf_counter()
        Savefile.load_from_file(value)
        log_to_seed(int(gem.current_environment.galaxy.seed))
        logger.info(f"Game loaded from '{Path(value).name}' in {time.perf_counter() - loading_since:.1f} s")
    else:
        if not isinstance(value, int):
            raise Exception("A new game starts from its galactic seed.")
        update_queue.clear()  # a load does it itself, after it has checked that the save can be loaded
        log_to_seed(value)
        logger.info(f"New game with seed: {value}")
        knowledge.current_knowledge = knowledge.Knowledge()  # before the environment: its systems add to it
        gem.current_environment = gem.GameEnvironment(value, EPOCH, None, None)
        gem.current_environment.generate_default()

        # Spawn player in the first world they encounter
        player_module.current_player = player_module.Player()
        player_module.current_player.spawn_in_environment(gem.current_environment)

        logger.debug("New game created.")
    player = player_module.current_player
    player.ship.notification.set(f"Welcome, Pilot {player.surname}.")
    frame_watch.collect_and_freeze()


def show_welcome(player: player_module.Player) -> None:
    """Xi's farewell message, queued for a new game once the pilot has said who they are (PilotIdentityDialog)."""
    fixed_world = gem.current_environment.fixed_world
    if fixed_world is None or fixed_world.parent_planet is None:
        raise Exception("The fixed world has no planet.")
    planet = fixed_world.parent_planet.name
    moon = fixed_world.name
    xis_title = THOSE_WHO_SHARE.title_for(1500)
    show_message(Message(
        title=f"Happy New Year, {player.get_title()} Pilot {player.surname}!",
        text=(
            f"{xis_title} Xi, the famous Pilot trainer, has closed the communication with his last message."
            " Happy New Year indeed. Now he will train other Pioneer Pilots. You are ready."
            f"\n\n{moon} extends in front of you. Your main task is to find the best ore-rich rocks, melt them"
            f" and install those precious mines on the resulting fields. Then wait, days if needed, and collect"
            f" the ore, bringing it to the outpost in the planet {planet}. The better you work, the more your"
            " reputation will rise."
            "\n\nThe State of \"Those-Who-Share\" will provide everything you need there, as they provided"
            " you this ship, as long as you need it."
            "\n\nYou trained years for this."
            "\n\nNow it is the time to decide what you do with your new freedom."
        ),
        buttons=["Understood"],
    ))


def write_save(name: str) -> None:
    """Save the game as `name`; a file that cannot be written is reported in a message."""
    try:
        Savefile.save_as(name)
    except OSError as error:
        show_message(Message(
            title='SAVE FAILED',
            text=f"The game could not be saved as '{name}': {error.strerror or error}.",
            buttons=["OK"]
        ))


def save_from_menu(
        name: str, screen: pygame.Surface, gui: OpenGLGui, fonts: FontCache, clock: pygame.time.Clock
        ) -> Tuple[bool, pygame.Surface]:
    """Save from the starting dialog. '' is the default name, which is not saved over an existing file (the same
    game day). A name in use asks first; Overwrite saves, Cancel does nothing. Returns (keep running, window)."""
    if not name:
        if not Savefile.exists(Savefile.default_name()):
            write_save(Savefile.default_name())
    elif Savefile.exists(name):
        confirm(
            title='OVERWRITE SAVE?',
            text=f"A save named '{name}' already exists. Saving will overwrite it.",
            confirm_label='Overwrite',
            on_confirm=lambda: write_save(name),
        )
    else:
        write_save(name)
    return show_pending_messages(screen, gui, fonts, clock)


def show_loading(gui: OpenGLGui, fonts: FontCache) -> None:
    """A black frame saying the galaxy is loading, drawn before start_game, which blocks while it builds."""
    width, height = pygame.display.get_window_size()
    layer = pygame.Surface((width, height), pygame.SRCALPHA)
    layer.fill((0, 0, 0, 255))
    text = fonts.render_to_fit("Loading the galaxy...", (200, 200, 200), int(width * 0.6), max(12, int(height * 0.04)))
    layer.blit(text, text.get_rect(center=(width // 2, height // 2)))
    gui.draw_full_screen(layer)
    pygame.display.flip()


def open_start_menu(
        screen: pygame.Surface, gui: OpenGLGui, fonts: FontCache, clock: pygame.time.Clock,
        game_running: bool
        ) -> Tuple[bool, pygame.Surface]:
    """The starting dialog, and the game it chooses. Returns (keep running, window)."""
    # Above the frozen game. With game_running False (after a death) there is no resuming: only a new game, a load,
    # or exit.
    result, screen = run_modal_dialog(StartingDialog(game_running=game_running), screen, gui, fonts, clock)
    if result[0] == 'exit':
        return False, screen
    if result[0] == 'save':
        keep_running, screen = save_from_menu(result[1], screen, gui, fonts, clock)
        return keep_running, screen
    if result[0] in ('new', 'load'):
        show_loading(gui, fonts)
        return start_game_safely(result, screen, gui, fonts, clock, game_running)
    return True, screen


def watched_place() -> Tuple[str, str]:
    """Where the pilot is, for the log of a slow game (frame_watch.place)."""
    environment = gem.current_environment
    ship = player_module.current_player.ship
    world = environment.fixed_world
    if world is None or not ship.is_bound:
        return 'space', f'in space, {environment.nearest_system.name} system'
    where = f'on {world.name}, altitude {format_compact_distance(ship.navigation.altitude())}'
    x, z = ship.position.x, ship.position.z
    nearest = min(world.outposts.values(), key=lambda o: math.hypot(o.longitude - x, o.latitude - z), default=None)
    if nearest is None:
        return world.name, where
    distance = math.hypot(nearest.longitude - x, nearest.latitude - z)
    return (f'{world.name}/{nearest.name}',
            f'{where}, {format_compact_distance(distance)} from {nearest.name} (size {nearest.size})')


def main() -> None:
    configure_logging()
    sound_events.connect(audio.play, audio.set_loop)  # the universe asks for sounds; the presentation plays them
    frame_watch.watch_garbage_collector()
    frame_watch.place = watched_place
    pygame.init()
    pygame.display.set_icon(pygame.transform.smoothscale(
        pygame.image.load(resource_path('presentation', 'game_icon.png')), WINDOW_ICON_SIZE))

    # Create temporary display for the starting dialog
    temp_screen = pygame.display.set_mode((800, 600))
    pygame.display.set_caption(WINDOW_TITLE)

    # Show the starting dialog to load or create a new game, or to exit
    choice = run_in_window(StartingDialog(game_running=False), temp_screen)
    if choice is None or choice[0] == 'exit':
        pygame.quit()
        return

    logger.info("================================================================================")
    logger.info("Game started.")
    logger.info("================================================================================")
    # Now create the main OpenGL display
    screen = resize_window(*WINDOW_SIZE)
    pygame.display.set_caption(WINDOW_TITLE)
    center_window_on_screen(WINDOW_TITLE, WINDOW_SIZE)
    clock = pygame.time.Clock()

    fonts = FontCache()
    gui = OpenGLGui()
    show_loading(gui, fonts)
    keep_running, screen = start_game_safely(choice, screen, gui, fonts, clock, False)
    if not keep_running:
        pygame.quit()
        return
    gui.preload_textures()

    running = True
    settlement_screen: Optional[SettlementScreenDialog] = None  # the inside of a settlement, while it is open
    while running:
        # Messages asked for by game code (show_message) open here, at the start of a frame.
        running, screen = show_pending_messages(screen, gui, fonts, clock)
        if not running:
            break
        frame_watch.mark('messages')

        # A new game or a load replaces the pilot (start_game), so it is read again each frame and after those.
        player = player_module.current_player

        # A new game: the pilot says who they are first, then Xi's message follows (shown at the next frame's start).
        if not player.first_name:
            # The contacts are born in places ranked from the history, slow to make the first time: it is done by
            # steps, while the pilot fills the first mask.
            warm_up = gem.current_environment.galaxy.biggest_places.warm_up(THOSE_WHO_SHARE, EPOCH)
            identity = None
            while True:  # the contacts' Back returns to the first mask, with what the pilot wrote
                result, screen = run_modal_dialog(PilotIdentityDialog(identity), screen, gui, fonts, clock, warm_up)
                if result[0] == 'exit':
                    break
                identity = result[1]
                result, screen = run_modal_dialog(ContactsDialog(identity), screen, gui, fonts, clock)
                if result[0] != 'back':
                    break
            if result[0] == 'exit' or identity is None:
                break
            player.apply_identity(identity)
            player.contacts = result[1]
            show_welcome(player)
            continue

        # A death: once its message is closed, the game is over and the starting dialog takes over.
        if player.is_gone:
            running, screen = open_start_menu(screen, gui, fonts, clock, game_running=False)
            continue

        settlement_screen = sync_settlement_screen(player, settlement_screen, gui, fonts)
        frame_watch.mark('settlement sync')
        pending_events = pygame.event.get()
        frame_watch.mark('event queue')
        for event in pending_events:
            if event.type == pygame.QUIT:
                running = False
            # the time scale, the save and the load work in the settlement screen too
            elif event.type == pygame.KEYDOWN and event.key in (pygame.K_KP_PLUS, pygame.K_INSERT):
                player.increase_time_scale()
            elif event.type == pygame.KEYDOWN and event.key in (pygame.K_KP_MINUS, pygame.K_DELETE):
                player.decrease_time_scale()
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_F5:
                # Replaces a save of the same name, which is the same game day (no confirmation, as F5 is quick).
                with frame_watch.timed('save'):
                    write_save(Savefile.default_name())
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_F6:
                audio.stop_loops()
                with frame_watch.timed('load'):
                    Savefile.load_last()
                player = player_module.current_player  # a load may put the pilot inside a settlement (synced below)
            # the starting dialog opens in both states of the game: in the cockpit, and inside a settlement
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                running, screen = open_start_menu(screen, gui, fonts, clock, game_running=True)
                player = player_module.current_player
            # while the pilot is inside a settlement, its screen takes the events
            elif settlement_screen is not None:
                if event.type == pygame.VIDEORESIZE:
                    screen = resize_window(event.w, event.h)
                else:
                    result = settlement_screen.handle_event(event)
                    if result is not None:
                        if result[0] == 'knowledge':  # a knowledge button: its dialog, then the screen goes on
                            keep_running, screen = open_knowledge(result[1], screen, gui, fonts, clock)
                            running = running and keep_running
                            continue
                        running = result[0] != 'exit'
                        if result[0] == 'close':  # the Leave button: the pilot is back in the cockpit, takes time too
                            leaving_seconds = settlement_screen.settlement.leave(player.ship,
                                                                                 gem.current_environment.date_time)
                            player.leave_settlement()
                            audio.play(SettlementScreenDialog.CLOSE_SOUND)
                            with frame_watch.timed('time to leave'):
                                gem.current_environment.clock.advance(leaving_seconds)
                            break  # the screen is gone: the rest of the batch is not for it (its reputation is cleared)
            elif event.type == pygame.KEYDOWN:
                # the inside of the settlement in the scanner: the other state of the game (see Player.inside)
                if event.key == pygame.K_SPACE:
                    ship = player.ship
                    outpost = ship.scanner.targeted_outpost
                    if outpost is not None and not ship.navigation.is_landed():
                        if outpost.com_officer is None:
                            raise Exception("The outpost has no communications officer.")
                        ship.notification.set(
                            f"[Com. Officer] Land the ship first, {outpost.com_officer.get_player_title()}."
                            )
                    elif outpost is not None:
                        with frame_watch.timed('enter settlement'):
                            player.enter_settlement(outpost)
                        with frame_watch.timed('time to enter'):
                            gem.current_environment.clock.advance(Outpost.TIME_TO_ENTER)  # going in takes time
                        audio.play(SettlementScreenDialog.OPEN_SOUND)
                    elif (base := gem.current_environment.nearest_system.portal_base) is not None \
                            and ship.scanner.in_base_zone():  # fixed to the base: SPACE docks when stopped inside
                        # against the base it docks to, not the targeted body (which may be far away and fast)
                        speed = (ship.velocity.as_vector()
                                 - base.calculate_stellar_velocity(gem.current_environment.date_time)).length()
                        if not base.in_docking_place(ship.position.as_vector()):
                            ship.notification.set("[Com. Officer] To dock, fly into the hangar and stop there.")
                        elif speed >= PortalBase.DOCK_MAX_SPEED:
                            ship.notification.set(
                                f"[Com. Officer] Slow down to under {PortalBase.DOCK_MAX_SPEED:g} m/s to dock"
                                f" (now {speed:.2f} m/s).")
                        else:
                            with frame_watch.timed('base prepare'):
                                base.prepare()  # its staff on duty, and its place in the queue
                            with frame_watch.timed('enter settlement'):
                                player.enter_settlement(base)
                            with frame_watch.timed('time to enter'):
                                gem.current_environment.clock.advance(base.TIME_TO_ENTER)  # going in takes time
                            audio.play(SettlementScreenDialog.OPEN_SOUND)
                elif event.key == pygame.K_KP_5:
                    player.ship.toggle_scoop()
                elif event.key == pygame.K_o:  # shows or hides the orbit of the targeted body (on at the start)
                    player.show_orbits = not player.show_orbits
                elif event.key == pygame.K_t:  # the TRAVEL autopilot: starts it, or gives the controls back
                    TravelAssist.press(player.ship)
                # cycles the target (only unbound: bound, the target is the world); Shift+Tab goes back
                elif event.key == pygame.K_TAB and not player.ship.is_bound:
                    step = -1 if event.mod & pygame.KMOD_SHIFT else 1
                    gem.current_environment.cycle_targeted_body(step, player.ship.position.as_vector())
            elif event.type == pygame.KEYUP:
                if event.key == pygame.K_m:
                    player.ship.place_mine()
            elif event.type == pygame.MOUSEBUTTONDOWN and Repair.active:
                Repair.click(event.pos, event.button, player.ship)  # a repair kit in hand: the click mends or cancels
            elif (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1
                  and Cargo.hit_repair_kit(event.pos, player.ship)):
                Repair.start()
            elif (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1
                  and (pressed := CockpitButtons.hit(event.pos)) is not None):
                running, screen = open_knowledge(pressed, screen, gui, fonts, clock)
            elif (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1
                  and Cargo.hit_sealing(event.pos, player.ship)):
                player.ship.seal_leak()
            elif (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1
                  and OrbitButton.hit(event.pos, player.ship)):
                OrbitAssist.press(player.ship)
            elif (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1
                  and TravelButton.hit(event.pos, player.ship)):
                TravelAssist.press(player.ship)
            elif event.type == pygame.MOUSEWHEEL:
                if player.ship.is_bound:  # the world map is only shown while bound
                    WorldMap.zoom(event.y)  # zooms the world map, if the mouse is over it
            elif event.type == pygame.VIDEORESIZE:
                screen = resize_window(event.w, event.h)

        # The world map zooms while the mouse is over it, and drags with the left button (polled once per frame).
        focused = pygame.mouse.get_focused()
        left_pressed = focused and pygame.mouse.get_pressed()[0] and player.ship.is_bound
        WorldMap.set_mouse(pygame.mouse.get_pos(), focused, left_pressed)

        if player.inside is not None and Repair.active:
            Repair.cancel()  # the repair ends when the pilot goes inside
        frame_watch.mark('events')
        frame_watch.end()
        dt = clock.tick(FPS) / 1000.0
        frame_started = time.perf_counter()
        frame_watch.begin()

        ship = player.ship
        # Near the portal base, unbound, a frame must not move the hull far (Navigation.portal_base_time_limit), but
        # inside the station there is nothing to hit
        portal_limit = math.inf if player.inside else ship.navigation.portal_base_time_limit()
        player.limit_time_scale(dt, portal_limit)
        delta_game_seconds = dt * player.time_scale
        gem.current_environment.clock.advance(delta_game_seconds)

        # The events may have moved the pilot. After the date, not before: going in takes time, and the screen (with
        # the dockmaster's report) must be made at the date of arrival.
        settlement_screen = sync_settlement_screen(player, settlement_screen, gui, fonts)

        # In orbit (from the press of ORBIT) and on a trip (TRAVEL) the turn keys work and S only stops the turns; a
        # translation key gives the controls back.
        keys = pygame.key.get_pressed() if player.inside is None else NO_KEYS
        translating = keys[pygame.K_w] or keys[pygame.K_x] or keys[pygame.K_a] or keys[pygame.K_d]
        orbit, travel = ship.navigation.orbit, ship.navigation.travel
        if orbit is not None and translating:
            orbit.leave()
            orbit = None
        if travel is not None and translating:
            travel.leave()
            travel = None
        assist_thrust, travel_brake = None, False
        if orbit is not None:
            assist_thrust = orbit.step(delta_game_seconds)
        elif travel is not None:
            assist_thrust, travel_brake = travel.step(delta_game_seconds)
        in_orbit = ship.navigation.orbit is not None  # the step may have ended it
        assisted = in_orbit or ship.navigation.travel is not None  # S then only stops the turns

        if player.time_scale == 1:  # Yaw, pitch, roll only at x1: disabled when faster.
            # Yaw: Numpad 4 (left) and 6 (right), or ñ and ç
            ship.attitude.update_yaw(
                delta_game_seconds,
                1 if keys[pygame.K_KP_4] or keys[NUMPAD_4_ALIAS] else 0,
                1 if keys[pygame.K_KP_6] or keys[NUMPAD_6_ALIAS] else 0,
                keys[pygame.K_s]
            )

            # Pitch: Numpad 2 (nose up) and 8 (nose down), or ` and -
            ship.attitude.update_pitch(
                delta_game_seconds,
                1 if keys[pygame.K_KP_2] or keys[NUMPAD_2_ALIAS] else 0,
                1 if keys[pygame.K_KP_8] or keys[NUMPAD_8_ALIAS] else 0,
                keys[pygame.K_s]
            )

            # Roll: E (right) and Q (left)
            ship.attitude.update_roll(
                delta_game_seconds,
                1 if keys[pygame.K_e] else 0,
                1 if keys[pygame.K_q] else 0,
                keys[pygame.K_s]
            )
        # reducing them automatically, only the rates that are not zero (a brake costs energy only while it acts).
        else:
            if ship.attitude.yaw_rate:
                ship.attitude.update_yaw(delta_game_seconds, 0, 0, True)
            if ship.attitude.pitch_rate:
                ship.attitude.update_pitch(delta_game_seconds, 0, 0, True)
            if ship.attitude.roll_rate:
                ship.attitude.update_roll(delta_game_seconds, 0, 0, True)

        # Always update position, even with no thrust keys held: W/A/D/X/KP_8/KP_2 now
        # control acceleration in all axes, so the ship keeps drifting on its
        # last velocity until thrust (or boundary clamp) changes it. Holding S
        # brakes instead, overriding all thrust keys in all three axes and stopping
        # all rotations (yaw, pitch, roll); in orbit and on a trip it only stops the rotations.
        if assist_thrust is None:
            assist_thrust_given = False
            right_input = 1 if keys[pygame.K_d] else (-1 if keys[pygame.K_a] else 0)
            up_input = (1 if keys[pygame.K_KP_2] or keys[NUMPAD_2_ALIAS]
                        else (-1 if keys[pygame.K_KP_8] or keys[NUMPAD_8_ALIAS] else 0)) if ship.is_bound else 0
            forward_input = 1 if keys[pygame.K_w] else (-1 if keys[pygame.K_x] else 0)
        else:
            assist_thrust_given = any(assist_thrust)
            right_input, up_input, forward_input = assist_thrust
        braking = (keys[pygame.K_s] and not assisted) or travel_brake
        frame_watch.mark('controls')
        ship.navigation.update_position_and_velocity(
            delta_game_seconds, right_input, up_input, forward_input, braking)
        frame_watch.mark('navigation')
        thrusting = (
            assist_thrust_given or travel_brake or translating
            or (ship.is_bound and (keys[pygame.K_KP_8] or keys[NUMPAD_8_ALIAS]
                                   or keys[pygame.K_KP_2] or keys[NUMPAD_2_ALIAS]))
            or (keys[pygame.K_s] and not assisted and ship.navigation.has_motion_to_brake()))
        # the hull's hum: a thrust key held, or the brake while there is motion to brake
        audio.set_loop('thrust', thrusting)
        rotating = player.time_scale == 1 and (
            keys[pygame.K_KP_4] or keys[NUMPAD_4_ALIAS] or keys[pygame.K_KP_6] or keys[NUMPAD_6_ALIAS]
            or keys[pygame.K_e] or keys[pygame.K_q]
            or (not ship.is_bound and (keys[pygame.K_KP_2] or keys[NUMPAD_2_ALIAS]
                                       or keys[pygame.K_KP_8] or keys[NUMPAD_8_ALIAS]))
            or (assisted and keys[pygame.K_s]
                and any((ship.attitude.yaw_rate, ship.attitude.pitch_rate, ship.attitude.roll_rate))))
        # the same hum, softer: yaw, pitch (numpad 2/8 thrust while bound) or roll key held, or S stopping them in
        # orbit or on a trip
        audio.set_loop('attitude', rotating)
        audio.set_loop('critical_alarm', bool(ship.leaks))  # the ship's alarm while the hull leaks
        ship.check_scoop()
        ship.collect_probe(delta_game_seconds)
        frame_watch.mark('scoop and probe')
        ship.scanner.update_target()
        frame_watch.mark('scanner target')
        if keys[pygame.K_SPACE]:
            if not ship.collect_raw_water(delta_game_seconds):
                ship.scanner.activate(delta_game_seconds)
        else:
            ship.scanner.release()  # SPACE is up: a scanned rock is announced again on the next press
            audio.set_loop('scoop_ice', False)
            if ship.laser.firing:
                ship.scanner.deactivate()

        frame_watch.mark('ship')
        velocity = ship.velocity
        if max(abs(velocity.x), abs(velocity.y), abs(velocity.z)) < 1e-3:  # m/s: the ship is at rest
            frame_watch.count('ship: frames at rest')
        update_queue.update(gem.current_environment.date_time)
        LongDistanceAdvisor.update(player, gem.current_environment)
        gem.current_environment.clock.advance(PortalDefence.update(player, gem.current_environment))  # a forced return
        AirspaceDefence.update(player, gem.current_environment)
        frame_watch.mark('queue and advice')
        if PortalBaseHero.prepare(gem.current_environment.nearest_system.portal_base):
            frame_watch.discard()  # an expected wait: a game loaded, another system reached, or the base grown
        if CityBasementGl.prepare(gem.current_environment.fixed_world):
            frame_watch.discard()  # an expected wait: the meshes of a city basement, once

        gui.draw(screen, fonts, gem.current_environment, player)  # the settlement screen, if the pilot is inside one
        frame_watch.mark('draw')
        pygame.display.flip()
        frame_watch.mark('flip')
        # the time left of the frame, which the frame timer would wait, prepares the staff (staffing_warm_up.py)
        staffing_warm_up.step(gem.current_environment, player.inside, frame_started + 1 / FPS - FRAME_MARGIN)
        frame_watch.mark('staff warm-up')

    TerrainGl.shutdown()  # the helper processes of the terrain
    pygame.quit()


if __name__ == '__main__':
    # a packaged helper process (see presentation/scene/planetary/terrain_helpers.py) starts and ends here
    multiprocessing.freeze_support()
    main()
