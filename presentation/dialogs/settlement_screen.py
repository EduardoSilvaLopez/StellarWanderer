"""The inside of a settlement (an outpost or a portal base): a screen that fills the whole window, opened with SPACE
on the targeted settlement.

It is not a modal dialog: the host (main) draws it in place of the cockpit and keeps the game running while it is
open (the pilot is `inside` the settlement, see Player), so the time instrument shows time passing. Esc opens the
starting dialog over it, as over the cockpit. The cockpit's notification bar is drawn by the host (see
main.draw_settlement_view).

Left block: clock, settlement name and details, the knowledge buttons (the cockpit's, see main.open_knowledge) and a
radio group of options, one always selected: Docks (selected on opening, or Hangars if the ship is ready, see
Settlement.is_ready), Hangars, Mission Board (only from the reputation the board needs on entering, or while a taken
mission is open here), Offices, Stroll, and the action Leave. Retire, the other action, sits apart at the bottom of the
block. Right block: the picture of the area on show (one per area, chosen from the settlement's seed, see
area_pictures), faded dark, and what the option shows: the dockmaster's conversation, the cargo, the missions
(OutpostMissions), the offices or the chat (chat_view.py).

A conversation shows its messages in a dark panel here, not in a dialog, and its answers as translucent rectangles
(mouse, number keys or Enter). While a message with more than one answer waits, the options and the knowledge buttons
are not selectable, so the conversation is answered and its effects happen. A message with one answer only informs: a
click away closes it without its answer (the dockmaster's Ok then does not start the handling of the ship). Selecting
another option, or leaving, closes the conversation.
"""

from __future__ import annotations
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple
import math
import pygame

from universe.society.politics import political_entity
from universe.artifacts.settlements.settlement_kind import SettlementKind
from presentation import audio
from common.frame_watch import frame_watch
from universe.society.people.staffing_warm_up import staffing_warm_up
from common.paths import resource_path
from presentation.dialogs.area_pictures import (
    AREA_PICTURE_PREFIXES, choose as _choose, cover as _cover, darken as _darken, faded as _faded,
)
from presentation.constants import CONSOLE_TOP
from presentation.fallback_font import FallbackFont
from .dialog import Dialog, DialogResult
from .dialog_fonts import body_font, title_font
from .message_dialog import ACCENT, ACCENT_DIM, BUTTON_FILL, TEXT_COLOR
from common.messages import Message, ResultCallback, confirm
from universe.society.people.chat_log import NPC, ChatLog
from .chat_view import ChatTags, ChatView
from .mission_board_dialog import OutpostMissions, PAGE_KEYS, SCROLL_BAR_GAP
from .scroll_bar import ScrollBar
from .staff_list import StaffList, chat_staff
from .haven_map import HavenMap
from .ring_map import RingMap

if TYPE_CHECKING:
    from universe.artifacts.settlements.settlement import Settlement
    from universe.society.people.conversation import Conversation
    from universe.society.people.conversations.settlement_chat import SettlementChat
    from universe.society.people.person import Person
    from universe.society.people.role import Role
    from universe.artifacts.spaceships.cargo_hold import Supply

NOMINAL_SIZE = 800  # the base class wants a logical size; this dialog lays out at the window's size instead
BUTTON_LABELS = ('Docks', 'Hangars', 'Mission Board', 'Stroll', 'Offices', 'Leave', 'Retire')
ACTION_LABELS = ('Retire', 'Leave')  # the buttons that do something instead of staying selected
EQUIPMENT = ('Mines', 'Scoop', 'Heat Shield', 'Solar Panels')  # the equipment rows under the levels, in this order
HEAT_SHIELD_OPTIONS = ('None', 'Heat Shield I', 'Heat Shield II')  # the combo box, in order: Ship.HeatShield's values
ATTACHMENT_FIELDS = {'Scoop': 'has_scoop', 'Solar Panels': 'has_solar_panels'}  # the toggles' fields of the ship
# The keys of the attachments in the exchange value of Those-Who-Share, which holds their reputation costs.
ATTACHMENT_KEYS = {'Scoop': 'scoop', 'Solar Panels': 'solar_panels'}
HEAT_SHIELD_KEYS = {'Heat Shield I': 'heat_shield_1', 'Heat Shield II': 'heat_shield_2'}
SELECTED_TEXT_COLOR = (9, 17, 21)  # dark text on the accent fill of the selected button.
FULL_HOLD_COLOUR = (240, 96, 96)  # the room left in the hold, while a load has found none.
MINE_SECONDS = 10 * 60.0  # Game time one person takes to take or give one mine.
SCOOP_SECONDS = 12 * 60 * 60.0  # Game time to install or uninstall a scoop. Massive, yes.
HEAT_SHIELD_SECONDS = 3 * 60 * 60.0  # Game time to install, uninstall or swap a heat shield.
SOLAR_PANELS_SECONDS = 60 * 60.0  # Game time to install or uninstall solar panels.
EQUIPMENT_SECONDS = {'Scoop': SCOOP_SECONDS, 'Heat Shield': HEAT_SHIELD_SECONDS, 'Solar Panels': SOLAR_PANELS_SECONDS}
PICTURE_FADE = 0.7  # how much of the picture is covered by black: 0 is the picture as it is, 1 is black
LEFT_FADE = 0.6  # the same for the cockpit texture behind the buttons, which the instruments show darkened too
LEFT_FRACTION = 0.16  # the left block's share of the window's width
LEFT_MIN_WIDTH = 150
BUTTON_HEIGHT_FRACTION = 0.05  # of the window's height
OFFICER_PORTRAIT_FRACTION = 0.2  # the portrait's box, of the window's height
BEZEL_FRACTION = 0.012  # the thickness of the portrait's frame, of the window's height
BEZEL_BORDER = 16  # the corner size of textures/bezel.png (made by tools/generate_bezel_texture.py)
MESSAGE_PANEL_SHADE = (0, 0, 0, 175)  # the message's panel, over the picture
MESSAGE_PANEL_FRACTION = 0.6  # the panel's share of the right block's width
MESSAGE_PANEL_MIN_WIDTH = 420
ANSWER_HEIGHT_FRACTION = 0.034  # of the window's height
CARGO_PICTURE_FRACTION = 0.36  # the ship's picture in the cargo view, as a share of the window's height
ANSWER_SHADE = (0, 0, 0, 110)  # an answer is a translucent rectangle over the picture...
ANSWER_HOVER_SHADE = (94, 234, 212, 90)  # ...tinted with the accent colour while the mouse is over it
CHAT_PEOPLE_FRACTION = 0.42  # the width of Stroll's people panel, as a share of the window's height
CHAT_TAGS_SHARE = 0.35  # the tags' panel, as a share of the room left of the people (the chat takes the rest)
NAME_TOP_FRACTION = 0.10  # the name's top, under the ship time display on the left, as a share of the window's height
OFFICE_PORTRAIT_FRACTION = 0.15  # the portrait's box over the chat log of Offices, of the window's height
OFFICE_WELCOME = "Welcome. <Looking at the table> How can I serve?"  # what the holder of an office says first
NOBODY_IN_OFFICE = "Nobody is in this office now."


def _wrap(text: str, font: pygame.font.Font | FallbackFont, width: int) -> List[str]:
    """`text` split at its spaces into lines of at most `width` pixels (a word longer than that stays whole)."""
    lines: List[str] = []
    line = ''
    for word in text.split():
        candidate = f'{line} {word}' if line else word
        if line and font.size(candidate)[0] > width:
            lines.append(line)
            line = word
        else:
            line = candidate
    if line:
        lines.append(line)
    return lines


def _margin(height: int) -> int:
    return max(10, height // 50)


def _dark_panel(surface: pygame.Surface, panel: pygame.Rect) -> None:
    # blended in place, over what is opaque already: a shade surface of this size each frame is slow
    *colour, alpha = MESSAGE_PANEL_SHADE
    surface.fill([255 - alpha] * 3, panel, special_flags=pygame.BLEND_RGB_MULT)
    surface.fill([part * alpha // 255 for part in colour], panel, special_flags=pygame.BLEND_RGB_ADD)
    pygame.draw.rect(surface, ACCENT_DIM, panel, 1)


def _draw_radio_button(surface: pygame.Surface, rect: pygame.Rect, label: str, selected: bool, focused: bool,
                       font: FallbackFont) -> None:
    """A button of a radio group: the selected one filled with the accent colour, the focused one ringed."""
    if selected:
        pygame.draw.rect(surface, ACCENT, rect)
        caption = font.render(label, True, SELECTED_TEXT_COLOR)
        if focused:  # a dark ring inside the accent fill
            pygame.draw.rect(surface, SELECTED_TEXT_COLOR, rect.inflate(-6, -6), 2)
    else:
        pygame.draw.rect(surface, BUTTON_FILL, rect)
        pygame.draw.rect(surface, ACCENT if focused else ACCENT_DIM, rect, 2 if focused else 1)
        caption = font.render(label, True, ACCENT if focused else TEXT_COLOR)
    surface.blit(caption, caption.get_rect(center=rect.center))


def _list_in_panel(surface: pygame.Surface, panel: pygame.Rect, margin: int) -> pygame.Rect:
    """Draws `panel` as a dark panel (MESSAGE_PANEL_SHADE, ACCENT_DIM border), and returns where a list in it goes:
    inside the margin, with the room of its scroll bar on the right (see _ScrolledList.place)."""
    _dark_panel(surface, panel)
    inner = panel.inflate(-2 * margin, -2 * margin)
    return pygame.Rect(inner.left, inner.top, inner.width - SCROLL_BAR_GAP - ScrollBar.MIN_WIDTH, inner.height)


def _button_size(height: int) -> Tuple[int, int]:
    """The height of a radio button, and the gap between two buttons (also the gap the officer's portrait keeps)."""
    button_height = max(24, int(height * BUTTON_HEIGHT_FRACTION))
    return button_height, max(4, button_height // 5)


def _nine_slice(texture: pygame.Surface, border: int, size: Tuple[int, int], thickness: int) -> pygame.Surface:
    """A frame of `size` made from `texture`: its corners (`border` px in the texture) are drawn `thickness` px, its
    edges stretched to fit, and its centre is left clear."""
    width, height = size
    texture_w, texture_h = texture.get_size()
    source_x = (0, border, texture_w - border, texture_w)
    source_y = (0, border, texture_h - border, texture_h)
    target_x = (0, thickness, width - thickness, width)
    target_y = (0, thickness, height - thickness, height)
    result = pygame.Surface(size, pygame.SRCALPHA)
    for column in range(3):
        for row in range(3):
            target_w = target_x[column + 1] - target_x[column]
            target_h = target_y[row + 1] - target_y[row]
            if (column, row) == (1, 1) or target_w <= 0 or target_h <= 0:
                continue
            piece = texture.subsurface(pygame.Rect(source_x[column], source_y[row],
                                                   source_x[column + 1] - source_x[column],
                                                   source_y[row + 1] - source_y[row]))
            result.blit(pygame.transform.smoothscale(piece, (target_w, target_h)), (target_x[column], target_y[row]))
    return result


def _draw_wrapped(surface: pygame.Surface, x: int, width: int, top: int, text: str,
                  font: FallbackFont, colour: Tuple[int, int, int]) -> int:
    """`text` drawn at x, from `top`, wrapped to `width`. Returns the y under it."""
    for line in _wrap(text, font, width):
        surface.blit(font.render(line, True, colour), (x, top))
        top += font.get_linesize()
    return top


class SettlementScreenDialog(Dialog):
    """The screen of `settlement`. Its pictures are chosen from the settlement's seed, so it always looks the same.

    Leave closes the screen (result ('close', None)), decided by the Dockmaster's SettlementOnLeaving conversation: if
    the settlement is still handling the ship, or the pilot's title has improved (the officer for leaving wants to
    see them), it asks first, and Yes leaves with what is done so far. Retire asks for a confirmation and ends the
    game (Player.game_over).
    While the pilot is inside, the ship is docked (Ship.dock): nothing of it is consumed.

    Keyboard: Tab (Shift+Tab back) moves the focus over the options, the answers and, in Hangars, the rows' controls;
    Enter or Space press the focused one, Up and Down select the options, the number keys answer. The focus is drawn
    only while the keyboard is in use.

    Hangars: the ship's picture, the levels and the equipment rows (EQUIPMENT: Mines, as a supply of the hold, then
    Scoop, Heat Shield and Solar Panels, the last two not on the Shabby TWS miner); on the right, the room left and a
    row for each supply (CARGO). The settlement's stock is not limited. A refused take shows a notification (the
    Community's when a mine goes over the reputation limit, else the ship's); a + that asks for more than the room
    turns the room line red until a - or leaving Hangars. An attachment costs reputation, charged at once and refunded
    when given back; one that costs more than the pilot has over the floor of the title held on entering is refused.
    Game time passes
    with the work (see _spend and the *_SECONDS constants) and the clock runs on, as the screen is not modal; air,
    water, food, sealing packs and repair kits cost none.

    Mission Board: the settlement's OutpostMissions. Backspace or a right-click goes back from a detail; the arrow keys
    still select options.

    Stroll: the people listed now (Settlement.available_staff, see StaffList) on the right, the conversation tags on the
    left, the log (ChatView) in the middle. A click on a tag starts a SettlementChat with the selected person in the
    same log; a log belongs to one person, so selecting another starts an empty one. Tags can be pinned (_toggle_pin)
    and deleted by right-click (_delete_tag). Typing goes to a search box while it is focused. At a settlement with
    rings (Settlement.chat_rings), Stroll first shows
    their map: the pilot chooses a ring, or a section of one (Settlement.chat_by_section), and the people listed are
    those the settlement places there (Settlement.chat_place_of, see _chat_people).

    Offices: Stroll with the settlement's offices (Settlement.offices_at_size) in place of the people, as a radio
    group with the first one selected on entering. The holder on duty of the office selected is the one chatted with:
    their profile is over the log, which starts with their welcome (OFFICE_WELCOME). An office that lists its people
    (Settlement.office_lists_people, the Komisariat) has a list of them under the buttons instead, as Stroll does:
    nothing
    starts until a card is selected and a tag pressed. A settlement with sectors (Settlement.office_sectors) first
    shows their map, to choose the sector whose offices (Settlement.offices_in) are shown; a right-click goes back."""

    OPEN_SOUND = 'ui_open'
    CLOSE_SOUND = 'ui_close'

    def __init__(self, settlement: Settlement) -> None:
        super().__init__(NOMINAL_SIZE, NOMINAL_SIZE)
        self.settlement: Settlement = settlement
        self.settlement_name: str = settlement.name
        self.details: List[str] = settlement.place_details()
        # The dockmaster on duty when the screen opens, who is the one that talks: their name and age are read at each
        # draw, but the shift changing while the screen is open does not change who is shown.
        self.officer: Optional[Person] = settlement.dockmaster
        self._layer: Optional[pygame.Surface] = None  # what the screen is drawn on (see render_panel)
        self._portrait: Optional[pygame.Surface] = None  # the officer's portrait, made for _portrait_source and _box
        self._portrait_source: Optional[pygame.Surface] = None
        self._portrait_box: int = 0
        self._frame_texture: Optional[pygame.Surface] = None  # textures/bezel.png, loaded at the first draw
        self._frame_image: Optional[pygame.Surface] = None  # the frame made for _frame_key
        self._frame_key: Optional[Tuple[Tuple[int, int], int]] = None
        self.selected: int = 0  # the radio group: exactly one button is selected, Docks at first (Hangars if ready)
        self._button_rects: List[Tuple[int, pygame.Rect]] = []  # the options shown: index and where they were drawn
        self._knowledge_rects: List[Tuple[str, pygame.Rect]] = []  # the knowledge buttons shown: name and where drawn
        # one picture per area, chosen from the settlement's seed among the files of its kind's prefix for the area
        self._area_pictures: Dict[str, Optional[str]] = _choose(AREA_PICTURE_PREFIXES[settlement.kind], settlement.seed)
        self._fallback: Optional[str] = 'Docks' if settlement.kind is SettlementKind.OUTPOST else None
        self._picture: Optional[pygame.Surface] = None  # the faded picture, made for _picture_key
        # the file (None: black) and the size it was made from
        self._picture_key: Optional[Tuple[Optional[str], Tuple[int, int]]] = None
        self._left: Optional[pygame.Surface] = None  # the cockpit texture covering the left block, made for _left_size
        self._left_key: Optional[Tuple[Tuple[int, int], str]] = None  # the size and the texture file of _left

        self.conversation: Optional[Conversation] = None  # the one of the selected option, while there is one
        self._queue: List[Tuple[Message, Optional[ResultCallback]]] = []  # messages asked while another is shown
        self._shown: Optional[Tuple[Message, Optional[ResultCallback]]] = None  # the message in the panel
        self._answer_rects: List[pygame.Rect] = []  # where the answers of the shown message were last drawn
        self._answer_hover: Optional[int] = None  # the answer under the mouse at the last draw, if any
        # # The button the keyboard is on (Tab), as a token: ('option', index), ('cargo', key, -1 or 1) for a supply's −
        # or
        # +, ('fill', key) for its ++ (its −− when the settlement only gives it), ('give_all', key) for the −− of a
        # supply that has one, ('attach', name) for an attachment's
        # control, or ('answer', index). See
        # _focus_targets. It is drawn only while the keyboard is the one in use.
        self._focus: Tuple[Any, ...] = ('option', 0)
        self._cargo_controls: List[Tuple[pygame.Rect, Tuple[Any, ...]]] = []  # the −, + and ++ of each row, with tokens
        self._attachment_rects: List[Tuple[pygame.Rect, str]] = []  # the controls, where last drawn
        self._open_combo: Optional[str] = None  # the combo box that is open (the Heat Shield's), if any
        self._combo_option_rects: List[Tuple[pygame.Rect, str]] = []  # the options of the open combo box
        self._hold_full: bool = False  # the last + or ++ asked for more than the room left: the room is drawn red
        self._ship_source: Optional[pygame.Surface] = None  # the ship's picture, loaded once
        self._ship_image: Optional[pygame.Surface] = None  # it, scaled for the cargo view, made for _ship_image_size
        self._ship_image_size: Optional[Tuple[int, int]] = None
        self._missions: Optional[OutpostMissions] = None  # the Mission Board's list, made when it is selected
        self._chat: Optional[StaffList] = None  # the people of the Stroll option, made when it is selected
        # the rings (or the sections of a haven) Stroll asks to choose from first, when the settlement has any
        self._ring_map: Optional[RingMap | HavenMap] = None
        self._ring: Optional[str] = None  # the ring or section chosen on that map: the people listed are there
        # The people of the ring chosen, made from the list they were picked from (see _chat_people), kept with it.
        self._ring_people: List[Person] = []
        self._ring_people_of: Optional[Tuple[List[Person], str]] = None
        self._chat_tags: Optional[ChatTags] = None  # the conversation tags, on the left of Stroll
        self._chat_view: Optional[ChatView] = None  # the chat log, in the middle of Stroll
        self._chat_log: Optional[ChatLog] = None  # the chat with the person selected (see _sync_chat_log)
        self._chat_conversation: Optional[SettlementChat] = None  # the conversation the last tag started
        self._chat_areas: List[pygame.Rect] = []  # the three areas of Stroll (tags, log, people), where last drawn
        self._offices: Tuple[Role, ...] = settlement.offices_at_size(settlement.size)  # those of the sector chosen
        self._office: int = 0  # the radio group of Offices: the office selected
        # its holder on duty when it was selected, who stays the one chatted with while it is
        self._office_person: Optional[Person] = None
        # the people an office lists, when it lists them (see _choose_office), in place of its holder
        self._office_list: Optional[StaffList] = None
        self._office_rects: List[pygame.Rect] = []  # the office buttons, where last drawn
        self._focus_visible: bool = False
        self._leave_conversation: Optional[Conversation] = None  # the coordinator's, while the Leave is being decided
        self._leaving: bool = False  # it was answered Yes: the next event ends the screen
        # local: the player needs the missions, which need the settlements, which need the dialogs
        from universe.society.people.player import current_player
        self.ship = current_player.ship  # docked by the player's enter_settlement, which comes before this screen
        if self.settlement.player_reputation_on_entering is None:  # a fresh entry, not a screen remade after a load
            self.settlement.player_reputation_on_entering = current_player.reputation
            self.settlement.set_altered()  # a save made inside must keep it: the leaving conversation needs it
        if self.settlement.is_ready(self.ship):  # no offer from the Dockmaster: the screen goes to the cargo
            self.selected = BUTTON_LABELS.index('Hangars')
            self._focus = ('option', self.selected)
        self._open_option(True)

    def _panel_layout(self, window_size: Tuple[int, int]) -> Tuple[pygame.Rect, float]:
        """The whole window, at its own scale: nothing is centred or scaled down."""
        return pygame.Rect(0, 0, *window_size), 1.0

    def render_panel(self, window_size: Tuple[int, int]) -> Tuple[pygame.Surface, pygame.Rect]:
        # one layer for every frame: making one of the window's size each time is slow
        if self._layer is None or self._layer.get_size() != window_size:
            self._layer = pygame.Surface(window_size, pygame.SRCALPHA)
        self._layer.fill((0, 0, 0, 0))
        self.draw(self._layer)
        return self._layer, self._layer.get_rect()

    def compose_overlay(self, window_size: Tuple[int, int]) -> pygame.Surface:
        """The screen itself: the host draws it in place of the cockpit, so there is no backdrop to dim."""
        frame_watch.note(f'settlement screen, {BUTTON_LABELS[self.selected]}')
        return self.render_panel(window_size)[0]

    def _faded_picture(self, size: Tuple[int, int]) -> Optional[pygame.Surface]:
        """The picture of the area on show (the Leave while it is being decided, else the selected option), covering
        `size`, darkened, made once per file and size. An area with no picture file keeps the Docks's."""
        area = 'Leave' if self._leave_conversation is not None else BUTTON_LABELS[self.selected]
        file = self._area_pictures[area] or (self._area_pictures[self._fallback] if self._fallback else None)
        if size[0] <= 0 or size[1] <= 0 or (file is None and self._fallback is not None):
            return None  # a settlement's area with no picture, not even the Docks's: none is drawn
        if self._picture is None or self._picture_key != (file, size):
            self._picture = _faded(file, size, PICTURE_FADE)  # black, when the base has no file for the area
            self._picture_key = (file, size)
        return self._picture

    def _left_background(self, size: Tuple[int, int]) -> pygame.Surface:
        """The cockpit texture of the ship, as the instruments' background, covering the left block; made once per
        size."""
        key = (size, self.ship.COCKPIT_TEXTURE)
        if self._left is None or self._left_key != key:
            texture = pygame.image.load(resource_path('textures', self.ship.COCKPIT_TEXTURE)).convert()
            self._left = _darken(_cover(texture, size), LEFT_FADE)
            self._left_key = key
        return self._left

    def notification_height(self, window_size: Tuple[int, int]) -> int:
        """The height of the notification bar along the bottom: the cockpit's, the same share of the console
        (presentation/cockpit/instruments/console.py). The host draws it (see main.draw_settlement_view); the blocks end
        above it."""
        return int(window_size[1] * (1 - CONSOLE_TOP) * 0.12)

    def draw(self, surface: pygame.Surface) -> None:
        width, window_height = surface.get_size()
        height = window_height - self.notification_height((width, window_height))
        left_width = max(LEFT_MIN_WIDTH, int(width * LEFT_FRACTION))
        left = pygame.Rect(0, 0, left_width, height)
        right = pygame.Rect(left_width, 0, width - left_width, height)

        surface.blit(self._left_background(left.size), left)
        knowledge_top = self._draw_name(surface, left, height)
        buttons_top = self._draw_knowledge(surface, left, height, knowledge_top)
        self._draw_buttons(surface, left, height, buttons_top)

        picture = self._faded_picture(right.size)
        if picture is not None:
            surface.blit(picture, right)
        else:
            surface.fill((0, 0, 0), right)
        if self._shows_cargo():
            self._draw_cargo(surface, right, height)
        elif self._shows_missions():
            self._draw_missions(surface, right, height)
        elif self._shows_chat():
            self._draw_chat(surface, right, height)
        elif self._shows_offices():
            self._draw_offices(surface, right, height)
        else:
            self._cargo_controls = []
            officer_bottom = self._draw_officer(surface, right, height)
            self._draw_message(surface, right, height, officer_bottom + _margin(height))

    def _cargo_picture(self, height: int, width: int) -> pygame.Surface:
        """The ship's picture, fitted in the cargo view: at most a share of the window's
        height, and at most the width. Made again when the size changes."""
        if self._ship_source is None:
            self._ship_source = pygame.image.load(
                resource_path('presentation', 'outpost.background.cargo.1.jpg')).convert()
        fit_height = int(height * CARGO_PICTURE_FRACTION)
        fit_width = min(width, int(fit_height * 16 / 9))
        size = (fit_width, int(fit_width * 9 / 16))
        if self._ship_image is None or self._ship_image_size != size:
            self._ship_image = pygame.transform.smoothscale(self._ship_source, size)
            self._ship_image_size = size
        return self._ship_image

    def _equipment(self) -> Tuple[str, ...]:
        """The equipment rows the ship is offered (EQUIPMENT): the Heat Shield and the Solar Panels on every ship but
        the Shabby TWS miner."""
        # local: the configurations are the game's
        from universe.artifacts.spaceships.configurations import ShabbyTwsMiner
        if isinstance(self.ship, ShabbyTwsMiner):
            return tuple(name for name in EQUIPMENT if name not in ('Heat Shield', 'Solar Panels'))
        return EQUIPMENT

    def _draw_cargo(self, surface: pygame.Surface, right: pygame.Rect, height: int) -> None:
        """The cargo view (see the class): the ship's picture, the levels and the equipment on the left, the room left
        in
        the hold and the cargo rows on the right. There is no conversation here."""
        # local: the ship's hold is the game's, not the dialogs'
        from universe.artifacts.spaceships.cargo_hold import CARGO, MINES
        margin = _margin(height)
        font = body_font(max(14, height // 48))
        row_height, gap = _button_size(height)
        button_width = row_height * 2
        hold = self.ship.cargo_hold

        picture = self._cargo_picture(height, right.width - 2 * margin)
        left, top = right.left + margin, right.top + margin
        surface.blit(picture, (left, top))
        pygame.draw.rect(surface, ACCENT_DIM, (left, top, picture.get_width(), picture.get_height()), 1)
        width = picture.get_width()
        y = top + picture.get_height() + margin
        bar_height = max(8, height // 90)
        for label, fraction in (('Maintenance', self.ship.maintenance),
                                ('Energy', self.ship.energy / self.ship.energy_max)):
            caption = font.render(f"{label}   {fraction:.0%}", True, TEXT_COLOR)
            surface.blit(caption, (left, y))
            y += font.get_linesize()
            bar = pygame.Rect(left, y, width, bar_height)
            pygame.draw.rect(surface, BUTTON_FILL, bar)
            pygame.draw.rect(surface, ACCENT, (left, y, int(width * max(0.0, min(1.0, fraction))), bar_height))
            pygame.draw.rect(surface, ACCENT_DIM, bar, 1)
            y += bar_height + gap

        self._cargo_controls = []
        self._attachment_rects = []
        self._combo_option_rects = []
        for name in self._equipment():
            row = pygame.Rect(left, y, width, row_height)
            if name == "Mines":
                self._draw_supply_row(surface, row, MINES, font, button_width, gap, margin)
            else:
                self._draw_attachment(surface, row, name, font, button_width * 3 + gap * 2, margin)
            y += row_height + gap
        self._draw_open_combo(surface, font)  # over the rows below it

        # the cargo, right of the picture and the equipment, from the top: the room left, then a row for each supply
        column_left = left + width + margin
        column_width = right.right - margin - column_left
        y = top
        room = f"Room in the hold: {hold.free_capacity():.0f} of {hold.capacity} kg"
        surface.blit(font.render(room, True, FULL_HOLD_COLOUR if self._hold_full else TEXT_COLOR), (column_left, y))
        y += font.get_linesize() + gap
        for supply in CARGO:
            self._draw_supply_row(surface, pygame.Rect(column_left, y, column_width, row_height), supply, font,
                                  button_width, gap, margin)
            y += row_height + gap

    def _draw_supply_row(self, surface: pygame.Surface, row: pygame.Rect, supply: Supply, font: FallbackFont,
                         button_width: int, gap: int, margin: int) -> None:
        """The row of `supply` in `row`: on the right, its −, + and ++ if the settlement gives and takes it, else its −−
        (give
        all) and − (give one). Its stock, and its maximum where it has one, on the left."""
        hold = self.ship.cargo_hold
        shade = pygame.Surface(row.size, pygame.SRCALPHA)
        shade.fill(ANSWER_SHADE)
        surface.blit(shade, row)
        if supply.takeable:
            fill = pygame.Rect(row.right - button_width, row.top, button_width, row.height)
            plus = pygame.Rect(fill.left - gap - button_width, row.top, button_width, row.height)
            minus = pygame.Rect(plus.left - gap - button_width, row.top, button_width, row.height)
            buttons = ((minus, ('cargo', supply.key, -1), '-'), (plus, ('cargo', supply.key, 1), '+'),
                       (fill, ('fill', supply.key), '++'))
            if supply.all_buttons:
                give_all = pygame.Rect(minus.left - gap - button_width, row.top, button_width, row.height)
                buttons = ((give_all, ('give_all', supply.key), '--'),) + buttons
        else:
            give_one = pygame.Rect(row.right - button_width, row.top, button_width, row.height)
            give_all = pygame.Rect(give_one.left - gap - button_width, row.top, button_width, row.height)
            buttons = ((give_all, ('fill', supply.key), '--'), (give_one, ('cargo', supply.key, -1), '-'))
        for rect, token, sign in buttons:
            focused = self._focus_visible and self._focus == token
            pygame.draw.rect(surface, BUTTON_FILL, rect)
            pygame.draw.rect(surface, ACCENT if focused else ACCENT_DIM, rect, 2 if focused else 1)
            caption = font.render(sign, True, ACCENT if focused else TEXT_COLOR)
            surface.blit(caption, caption.get_rect(center=rect.center))
            self._cargo_controls.append((rect, token))
        stock = getattr(hold, supply.key)
        amount = f"{stock:.0f}" if supply.whole else f"{stock:.1f}"
        if supply.takeable and supply.maximum is not None:
            value = f"{supply.label}   {amount} / {self._supply_limit(supply.key):g} {supply.unit}"
        else:
            value = f"{supply.label}   {amount} {supply.unit}"
        caption = font.render(value, True, TEXT_COLOR)
        surface.blit(caption, (row.left + margin, row.centery - caption.get_height() // 2))

    def _draw_attachment(self, surface: pygame.Surface, row: pygame.Rect, name: str, font: FallbackFont,
                         control_width: int, margin: int) -> None:
        """The row of an attachment: its name on the left, and on the right its control, a combo box (the Heat Shield)
        or a toggle (Yes or No). Clicking the control, or Enter on it, changes it (see _press_attachment)."""
        shade = pygame.Surface(row.size, pygame.SRCALPHA)
        shade.fill(ANSWER_SHADE)
        surface.blit(shade, row)
        control = pygame.Rect(row.right - control_width, row.top, control_width, row.height)
        focused = self._focus_visible and self._focus == ('attach', name)
        pygame.draw.rect(surface, BUTTON_FILL, control)
        pygame.draw.rect(surface, ACCENT if focused else ACCENT_DIM, control, 2 if focused else 1)
        value = self._attachment(name)
        if name == "Heat Shield":  # a combo box: the option, and a triangle to open it
            caption = font.render(str(value), True, ACCENT if focused else TEXT_COLOR)
            surface.blit(caption, (control.left + margin, control.centery - caption.get_height() // 2))
            half = max(4, control.height // 6)
            tip = control.right - margin - half
            pygame.draw.polygon(surface, ACCENT if focused else TEXT_COLOR,
                                [(tip - half, control.centery - half // 2), (tip + half, control.centery - half // 2),
                                 (tip, control.centery + half // 2 + 1)])
        else:  # a toggle
            caption = font.render("Yes" if value else "No", True, ACCENT if focused else TEXT_COLOR)
            surface.blit(caption, caption.get_rect(center=control.center))
        self._attachment_rects.append((control, name))
        label = font.render(name, True, TEXT_COLOR)
        surface.blit(label, (row.left + margin, row.centery - label.get_height() // 2))

    def _draw_open_combo(self, surface: pygame.Surface, font: FallbackFont) -> None:
        """The options of the open combo box, under its box, each a row of the box's width (see _attachment_press)."""
        box = next((rect for rect, name in self._attachment_rects if name == self._open_combo), None)
        if box is None:
            return
        for i, option in enumerate(HEAT_SHIELD_OPTIONS):
            rect = pygame.Rect(box.left, box.bottom + i * box.height, box.width, box.height)
            pygame.draw.rect(surface, BUTTON_FILL, rect)
            pygame.draw.rect(surface, ACCENT_DIM, rect, 1)
            caption = font.render(option, True, ACCENT if option == self._attachment("Heat Shield") else TEXT_COLOR)
            surface.blit(caption, (rect.left + _margin(box.height), rect.centery - caption.get_height() // 2))
            self._combo_option_rects.append((rect, option))

    def _draw_chat(self, surface: pygame.Surface, right: pygame.Rect, height: int) -> None:
        """Stroll: three areas in the block, inside its margin: the tags and the chat log share the left, in dark
        panels,
        and the people are on the right, CHAT_PEOPLE_FRACTION of the height wide. Until a ring is chosen, the map of the
        rings is shown instead."""
        if self._awaiting_ring():
            self._draw_ring_map(surface, right, height)
            return
        if self._chat is None:
            raise Exception("The chat's list is not made.")
        _, conversation, people = self._layout_chat(surface, right, height)
        person_focus = self._focus[1] if self._focus_visible and self._focus[0] == 'person' else None
        self._draw_chat_log(surface, conversation, height)
        listing = _list_in_panel(surface, people, _margin(height))
        kind = self.settlement.place_kind()
        if self._ring is not None and kind is not None:
            font = body_font(max(13, height // 50))
            caption = font.render(f"{kind}: {self._ring}", True, TEXT_COLOR)
            surface.blit(caption, (listing.left, listing.top))
            line = caption.get_height() + _margin(height) // 2
            listing = pygame.Rect(listing.left, listing.top + line, listing.width, listing.height - line)
        self._chat.place(listing)
        self._chat.draw(surface, person_focus)

    def _draw_offices(self, surface: pygame.Surface, right: pygame.Rect, height: int) -> None:
        """Offices: as Stroll, with the office buttons in place of the people, and the profile of the one chatted with
        over the chat log. An office that lists its people has the list under the buttons, and no profile."""
        if self._awaiting_ring():
            self._draw_ring_map(surface, right, height)
            return
        _, conversation, offices = self._layout_chat(surface, right, height)
        margin = _margin(height)
        if self._office_list is not None:
            log_top = conversation.top
        elif self._office_person is not None:
            box = int(height * OFFICE_PORTRAIT_FRACTION)
            log_top = self._draw_profile(surface, self._office_person, conversation, height, box) + margin
        else:
            font = body_font(max(16, height // 40))
            log_top = _draw_wrapped(surface, conversation.left, conversation.width, conversation.top,
                                    NOBODY_IN_OFFICE, font, TEXT_COLOR) + margin
        self._draw_chat_log(surface, pygame.Rect(conversation.left, log_top, conversation.width,
                                                 conversation.bottom - log_top), height)

        button_height, gap = _button_size(height)
        font = body_font(max(13, height // 50))
        panel = pygame.Rect(offices.left, offices.top, offices.width,
                            2 * margin + len(self._offices) * (button_height + gap) - gap)
        _dark_panel(surface, panel)
        self._office_rects = []
        for index, role in enumerate(self._offices):
            rect = pygame.Rect(panel.left + margin, panel.top + margin + index * (button_height + gap),
                               panel.width - 2 * margin, button_height)
            self._office_rects.append(rect)
            focused = self._focus_visible and self._focus == ('office', index)
            sector = self._ring if self.settlement.office_sectors() else None
            _draw_radio_button(surface, rect, self.settlement.office_name(role, sector), index == self._office, focused,
                               font)
        if self._office_list is not None:
            below = pygame.Rect(offices.left, panel.bottom + margin, offices.width,
                                offices.bottom - panel.bottom - margin)
            self._office_list.place(_list_in_panel(surface, below, margin))
            person_focus = self._focus[1] if self._focus_visible and self._focus[0] == 'person' else None
            self._office_list.draw(surface, person_focus)

    def _layout_chat(self, surface: pygame.Surface, right: pygame.Rect,
                     height: int) -> Tuple[pygame.Rect, pygame.Rect, pygame.Rect]:
        """The three areas of Stroll and Offices, inside the block's margin: the tags and the conversation share the
        left, and the people or the offices are on the right, CHAT_PEOPLE_FRACTION of the height wide. Draws the tags,
        and returns the three areas."""
        if self._chat_tags is None:
            raise Exception("The chat's tags are not made.")
        margin = _margin(height)
        top = right.top + margin
        area = pygame.Rect(right.left + margin, top, right.width - 2 * margin, right.bottom - margin - top)
        people_width = min(int(height * CHAT_PEOPLE_FRACTION), area.width - 2 * margin)
        people = pygame.Rect(area.right - people_width, area.top, people_width, area.height)
        left_width = people.left - margin - area.left
        tags_width = int((left_width - margin) * CHAT_TAGS_SHARE)
        tags = pygame.Rect(area.left, area.top, tags_width, area.height)
        conversation = pygame.Rect(tags.right + margin, area.top, left_width - tags_width - margin, area.height)
        self._chat_areas = [tags, conversation, people]
        self._sync_chat_log()

        names = self._chat_tags_now()
        tag_focused = self._focus_visible and self._focus[0] == 'tag' and self._focus[1] in names
        from universe.society.people.player import current_player  # local: as in _chat_tags_now
        self._chat_tags.place(_list_in_panel(surface, tags, margin))
        self._chat_tags.draw(surface, names, self._chat_active(), current_player.pinned_tags,
                             names.index(self._focus[1]) if tag_focused else None)
        return tags, conversation, people

    def _draw_chat_log(self, surface: pygame.Surface, rect: pygame.Rect, height: int) -> None:
        """The chat log in a dark panel filling `rect`."""
        if self._chat_view is None:
            raise Exception("The chat's log view is not made.")
        reply_focus = self._focus[1] if self._focus_visible and self._focus[0] == 'reply' else None
        self._chat_view.place(_list_in_panel(surface, rect, _margin(height)))
        self._chat_view.draw(surface, self._chat_log, reply_focus, self._chat_active())

    def _awaiting_ring(self) -> bool:
        """Stroll (and Offices, for the sectors) shows the map of the rings, not its panels, while the settlement has
        them and none is chosen yet."""
        return (self._shows_chat() or self._shows_offices()) and self._ring_map is not None and self._ring is None

    def _chat_people(self) -> List[Person]:
        """The people the Stroll lists: everyone it lists (see chat_staff), or, where the settlement has rings, those
        in the ring or section chosen (see Settlement.chat_place_of)."""
        people = chat_staff(self.settlement)
        if self._ring_map is None:
            return people
        if self._ring is None:
            return []
        made_from = self._ring_people_of
        with frame_watch.timed('sector people'):
            sector_people = self.settlement.chat_sector_people(self._ring)  # a sector made from a template has its own
        if sector_people is not None:
            return sector_people  # asked every frame: a new list grows as its people are made
        if made_from is None or made_from[0] is not people or made_from[1] != self._ring:
            ring = self._ring
            self._ring_people = [person for person in people if self.settlement.chat_place_of(person) == ring]
            self._ring_people_of = (people, ring)
        return self._ring_people

    def _choose_ring(self, ring: str) -> None:
        """Chooses a ring or a section on the map: the map goes, and the Stroll lists the people there."""
        audio.play('ui_click')
        if isinstance(self._ring_map, HavenMap) and self._ring_map.enter(ring):  # a sector: its map opens
            return
        self._ring = ring
        if self._shows_offices():
            self._offices = self.settlement.offices_in(ring)
            self._choose_office(0)

    def _back_to_rings(self, event: pygame.event.Event) -> bool:
        """A right-click in the Stroll, outside its tags (whose right-click deletes a tag), brings the map of the rings
        back: the conversation ends and the pilot chooses a ring again. True if the event was used."""
        if event.type != pygame.MOUSEBUTTONDOWN or event.button != 3 or (self._chat is None) == self._shows_chat():
            return False
        if self._chat_areas and self._chat_areas[0].collidepoint(event.pos):
            return False
        self._end_chat()
        if self._chat is not None:
            self._chat.selected = None
        self._office_list = self._office_person = None
        self._ring = None
        return True

    def _ring_event(self, event: pygame.event.Event) -> bool:
        """The map's events: a click on a ring, or on a section, chooses it; a right-click on a sector's map goes back
        to the sectors. True if the event was used."""
        if (event.type == pygame.MOUSEBUTTONDOWN and event.button == 3 and isinstance(self._ring_map, HavenMap)
                and self._ring_map.leave()):
            return True
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self._ring_map is not None:
            ring = self._ring_map.choose_at(event.pos)
            if ring is not None:
                self._choose_ring(ring)
                return True
        return False

    def _draw_ring_map(self, surface: pygame.Surface, right: pygame.Rect, height: int) -> None:
        """The map of the rings in the block, inside its margin: where the Stroll's three areas would be."""
        if self._ring_map is None:
            raise Exception("The ring map is not made.")
        margin = _margin(height)
        area = pygame.Rect(right.left + margin, right.top + margin, right.width - 2 * margin, right.height - 2 * margin)
        focus = self._focus[1] if self._focus_visible and self._focus[0] == 'ring' else None
        mouse = pygame.mouse.get_pos() if pygame.mouse.get_focused() else None
        self._ring_map.draw(surface, area, focus, mouse)

    def _listed_people(self) -> Optional[StaffList]:
        """The list of people beside the chat: Stroll's, or the one of the office selected when it lists them. None when
        no list is shown."""
        if BUTTON_LABELS[self.selected] == 'Stroll':
            if self._chat is None:
                raise Exception("The chat's list is not made.")
            return self._chat
        if BUTTON_LABELS[self.selected] == 'Offices':
            return self._office_list
        return None

    def _chat_person(self) -> Optional[Person]:
        """Who the chat is with: the person selected in the list beside it, else the holder of the office selected in
        Offices."""
        if BUTTON_LABELS[self.selected] == 'Offices' and self._office_list is None:
            return self._office_person
        people = self._listed_people()
        return people.selected if people is not None else None

    def _select_office(self, index: int) -> None:
        """Selects an office of Offices: an office that lists its people shows the list, and the others their holder on
        duty, who is the one chatted with from now (see _sync_chat_log)."""
        if index == self._office and (self._office_person is not None or self._office_list is not None):
            return
        audio.play('ui_click')
        self._choose_office(index)

    def _choose_office(self, index: int) -> None:
        """The office `index` of Offices as the one selected: its list of people, or else its holder on duty. Nobody is
        chatted with yet when it has a list."""
        self._office = index
        if index >= len(self._offices):
            self._office_list = self._office_person = None
            return
        role = self._offices[index]
        sector = self._ring if self.settlement.office_sectors() else None
        if self.settlement.office_lists_people(role, sector):
            self._office_list = StaffList(self.settlement, lambda: self.settlement.people_in_office(role, sector))
            self._office_person = None
        else:
            self._office_list = None
            self._office_person = self.settlement.first_on_duty(role)

    def _sync_chat_log(self) -> None:
        """The chat log is the chat with the person selected (see _chat_person): another person, or none, ends the
        conversation and starts a new log, so each person has their own chat. An office's holder starts their log with
        the welcome."""
        person = self._chat_person()
        if self._chat_log is not None and self._chat_log.person is person:
            return
        self._end_chat()
        if person is None:
            return
        self._chat_log = ChatLog(person)
        if BUTTON_LABELS[self.selected] == 'Offices' and self._office_list is None:
            self._chat_log.add(NPC, [[(word, None) for word in OFFICE_WELCOME.split()]])

    def _end_chat(self) -> None:
        """Ends the conversation of the chat, if one is going, and the log with it."""
        if self._chat_conversation is not None:
            self._chat_conversation.close()
            self._chat_conversation = None
        self._chat_log = None

    def _chat_tags_now(self) -> List[str]:
        """The pilot's conversation tags the tags' search shows: the pinned ones in the order they were pinned, then the
        others alphabetically (Player.PRESENTATION_TAG comes first among them)."""
        from universe.society.people.player import current_player  # local: the player needs the dialogs
        if self._chat_tags is None:
            raise Exception("The chat's tags are not made.")
        pinned = current_player.pinned_tags
        others = sorted(current_player.conversation_tags - set(pinned), key=str.casefold)
        return self._chat_tags.matches(pinned + others)

    def _chat_active(self) -> bool:
        """Tags start a conversation while a person is selected and no reply is open (the conversation is not over)."""
        return self._chat_person() is not None and (self._chat_log is None or self._chat_log.replies is None)

    def _start_tag(self, tag: str) -> None:
        """A tag starts its conversation with the person selected, in the same log as the chat before (see
        SettlementChat). Nothing happens while the chat is not active (see _chat_active)."""
        from universe.society.people.conversations.settlement_chat import SettlementChat
            # local: the conversations need the dialogs
        from universe.society.people.player import current_player
        self._sync_chat_log()
        if not self._chat_active():
            return
        if self._chat_log is None:
            raise Exception("No chat log: no person is selected.")
        if self._chat_conversation is not None:
            self._chat_conversation.close()
        self._chat_conversation = SettlementChat(
            self.settlement, current_player, self._chat_log.person, self._chat_log, tag
            )
        self._chat_conversation.start()

    def _toggle_pin(self, tag: str) -> None:
        """The Pin or Unpin button of a tag: a pinned tag goes to the end of the pinned ones, an unpinned one leaves
        them."""
        from universe.society.people.player import current_player  # local: as in _start_tag
        if tag in current_player.pinned_tags:
            current_player.pinned_tags.remove(tag)
        else:
            current_player.pinned_tags.append(tag)

    def _delete_tag(self, tag: str) -> None:
        """Right-click on a tag: after a confirmation, the pilot's list loses it, pinned or not. The presentation tag
        stays, as the one every pilot starts with."""
        from universe.society.people.player import Player, current_player  # local: as in _start_tag
        if tag == Player.PRESENTATION_TAG:
            return

        def remove() -> None:
            current_player.conversation_tags.discard(tag)
            if tag in current_player.pinned_tags:
                current_player.pinned_tags.remove(tag)

        confirm(title='Delete tag', text=f'Delete the tag "{tag}" from your list?', confirm_label='Delete',
                on_confirm=remove)

    def _choose_reply(self, index: int) -> None:
        """The player chooses a reply of the chat: the log keeps it, and the conversation that offered it is
        answered."""
        self._sync_chat_log()
        if self._chat_log is not None:
            self._chat_log.choose(index)

    def _draw_missions(self, surface: pygame.Surface, right: pygame.Rect, height: int) -> None:
        """The missions of the settlement (OutpostMissions) in a dark panel over the block, its scroll bar at the right,
        inside the margin."""
        if self._missions is None:
            self._open_missions()
        margin = _margin(height)
        top = right.top + margin
        panel = pygame.Rect(right.left + margin, top, right.width - 2 * margin, right.bottom - margin - top)
        _dark_panel(surface, panel)
        if self._missions is None:
            import game_environment as gem  # local: as in _open_missions
            made, total = staffing_warm_up.progress(gem.current_environment)
            text = body_font(max(14, int(height * 0.022))).render(
                f'Waiting for the other settlements... ({made} of {total})', True, TEXT_COLOR)
            surface.blit(text, text.get_rect(center=panel.center))
            return
        self._missions.place(panel.inflate(-2 * margin, -2 * margin))  # the columns, each with its scroll bar inside
        self._missions.draw_content(surface)

    def _supply_limit(self, key: str) -> float:
        """The most of the supply `key` the pilot may have in the hold: the hold's maximum, and the reputation's limit
        (_reputation_limit). Only for a supply the settlement gives."""
        from universe.artifacts.spaceships.cargo_hold import SUPPLIES  # local: as in _draw_cargo
        maximum = SUPPLIES[key].maximum
        if maximum is None:
            return math.inf  # no maximum: the room of the hold is the only limit
        return maximum(self.ship.cargo_hold)

    def _press_cargo(self, key: str, delta: int) -> None:
        """One unit of the supply `key` given (delta < 0) or taken (delta > 0), within the limits (see _move_cargo)."""
        self._move_cargo(key, delta, 1)

    def _press_supply(self, token: Tuple[Any, ...]) -> None:
        """A press of a supply's control, by its token: ('cargo', key, delta), ('fill', key) or ('give_all', key)."""
        if token[0] == 'fill':
            self._fill_cargo(token[1])
        elif token[0] == 'give_all':
            self._give_all(token[1])
        else:
            self._press_cargo(token[1], token[2])

    def _give_all(self, key: str) -> None:
        """Gives all of the supply `key` the hold has to the settlement, in one press."""
        self._move_cargo(key, -1, getattr(self.ship.cargo_hold, key))

    def _fill_cargo(self, key: str) -> None:
        """The supply `key` moved in one press: a supply the settlement gives is taken up to its limit (what the hold
        lacks
        of it, within its room, CargoHold.load), and one it only takes is given all."""
        from universe.artifacts.spaceships.cargo_hold import SUPPLIES  # local: as in _draw_cargo
        hold = self.ship.cargo_hold
        if SUPPLIES[key].takeable:
            wanted = self._supply_limit(key) - getattr(hold, key)
            if math.isinf(wanted):  # no maximum: as much as the room of the hold takes
                wanted = hold.free_capacity() / SUPPLIES[key].weight
                wanted = math.floor(wanted) if SUPPLIES[key].whole else wanted
            self._move_cargo(key, 1, wanted)
        else:
            self._move_cargo(key, -1, getattr(hold, key))

    def _move_cargo(self, key: str, delta: int, units: float) -> None:
        """`units` of the supply `key` given (delta < 0) or taken (delta > 0), within the hold's limits and the supply's
        limit (_supply_limit); the reputation follows what actually moved, and the game time it takes is spent (see
        _seconds_of). A take that asked for more than the room left turns the room red (_hold_full), until a give or
        leaving Hangars. A take that gets less than it asked for is refused, with a notification and the sound of the
        refusal (failed for a mine, the click for the others): the Community's message when a mine goes over the
        reputation limit (_reputation_limit), else the ship's. A take that goes through plays the click."""
        from universe.artifacts.spaceships.cargo_hold import SUPPLIES  # local: as in _draw_cargo
        supply = SUPPLIES[key]
        hold = self.ship.cargo_hold
        before = getattr(hold, key)
        asked = units
        if delta > 0:
            units = max(0, min(units, self._supply_limit(key) - before))
        quantity = hold.load(supply, units) if delta > 0 else hold.unload(supply, units)
        self._hold_full = delta > 0 and quantity < units and hold.free_capacity() < supply.weight
        self.ship.owner.adjust_reputation_by_supply(key, -delta*quantity)
        self._spend(self._seconds_of(key, quantity))
        refused = delta > 0 and quantity < asked - 1e-9  # a float can fall a hair short of what was asked
        if not refused:
            audio.play('ui_click')
        else:
            sound = 'failed' if key == "mines" else 'ui_click'
            if key == "mines" and before + asked > self._reputation_remaining():
                self._community_refuses(sound)
            else:
                self.ship.notification.set("This kind of ship has no more space for this.", sound, bad=True)

    def _seconds_of(self, key: str, quantity: float) -> float:
        """The game time `quantity` of the supply `key` takes: MINE_SECONDS a mine, the unloading of ore or raw water
        (Settlement.unloading_seconds), and none for air, water, food, sealing packs and repair kits."""
        if key == "mines":
            return self.settlement.shared_seconds(MINE_SECONDS * quantity)
        if key in ("ore", "raw_water", "scraps"):
            return self.settlement.unloading_seconds(key, quantity)
        return 0.0

    def _spend(self, seconds: float) -> None:
        """Game time passes at once for the work of the pilot in the settlement. The levels are brought up to date
        before the clock moves on."""
        if seconds <= 0:
            return
        import game_environment as gem  # local: as in _open_option
        self.settlement.update_handle(self.ship, gem.current_environment.date_time)
        gem.current_environment.clock.advance(seconds)

    def _community_refuses(self, sound: str) -> None:
        """The Community's refusal of a mine or an attachment that goes over the reputation limit: the title held on
        entering is named, as the limit is set by it."""
        entered = self.settlement.player_reputation_on_entering
        if entered is None:
            raise Exception("_community_refuses: No reputation recorded on entering.")
        standing = self.ship.owner.political_status[political_entity.THOSE_WHO_SHARE]
        title = standing.entity.title_for(entered)
        self.ship.notification.set(
            f"The Community thinks you have already enough stuff for a {title}.", sound, bad=True
            )

    # region Attachments
    def _attachment(self, name: str) -> Any:
        """The value of an attachment, on the ship: the Heat Shield's option, or a toggle's yes or no."""
        if name == "Heat Shield":
            return HEAT_SHIELD_OPTIONS[self.ship.heat_shield.value]
        return getattr(self.ship, ATTACHMENT_FIELDS[name])

    def _store_attachment(self, name: str, value: Any) -> None:
        """Puts the value of an attachment on the ship (see _attachment): saved with the ship."""
        if name == "Heat Shield":
            self.ship.heat_shield = self.ship.HeatShield(HEAT_SHIELD_OPTIONS.index(value))
        else:
            setattr(self.ship, ATTACHMENT_FIELDS[name], value)

    def _reputation_remaining(self) -> float:
        """What the attachments may still cost: the reputation the pilot has now over the lowest one that keeps the
        title held on entering. They are charged to the reputation as they are set, so this is what is left. No limit
        when that title is the lowest."""
        entered = self.settlement.player_reputation_on_entering
        if entered is None:
            raise Exception("_reputation_remaining: No reputation recorded on entering.")
        standing = self.ship.owner.political_status[political_entity.THOSE_WHO_SHARE]
        floor = standing.entity.title_floor(entered)
        if floor == float('-inf'):
            return float('inf')
        return self.ship.owner.reputation - floor

    def _attachment_cost(self, name: str, value: Any) -> float:
        """What an attachment costs in reputation at `value`: the Heat Shield's option, or a toggle's yes. The prices
        are those of Those-Who-Share's exchange value (see political_entity)."""
        key = HEAT_SHIELD_KEYS.get(value) if name == "Heat Shield" else ATTACHMENT_KEYS[name] if value else None
        if key is None:
            return 0
        standing = self.ship.owner.political_status[political_entity.THOSE_WHO_SHARE]
        return standing.entity.exchange_reputation_changes[key]

    def _set_attachment(self, name: str, value: Any) -> None:
        """Sets an attachment to `value`, charging the difference in reputation (a cheaper value is refunded). A
        difference that would take the reputation below the title's floor (_reputation_remaining) is refused with the
        Community's message, as a mine over the limit is."""
        if value == self._attachment(name):
            return
        change = self._attachment_cost(name, value) - self._attachment_cost(name, self._attachment(name))
        if change > 0 and change > self._reputation_remaining():
            self._community_refuses('failed')
            return
        self.ship.owner.adjust_reputation(-change)
        self._store_attachment(name, value)
        self._spend(EQUIPMENT_SECONDS[name])

    def _press_attachment(self, name: str) -> None:
        """Enter on an attachment, or a click on its control (after _attachment_press has closed any open box): the
        Heat Shield's combo box opens, a toggle goes to its other value."""
        if name == "Heat Shield":
            self._open_combo = name
        else:
            self._set_attachment(name, not self._attachment(name))

    def _attachment_press(self, pos: Tuple[int, int]) -> None:
        """A click in the cargo view: an option of the open combo box is chosen, a click anywhere else closes it, and a
        click on an attachment's control presses it (see _press_attachment)."""
        was_open, self._open_combo = self._open_combo, None
        if was_open is not None:
            for rect, option in self._combo_option_rects:
                if rect.collidepoint(pos):
                    self._set_attachment(was_open, option)
                    return
        for rect, name in self._attachment_rects:
            if rect.collidepoint(pos) and name != was_open:
                self._press_attachment(name)
                return

    def _cycle_combo(self, step: int) -> None:
        """Up and Down with the combo box open: the next or previous option, as a change (see _set_attachment)."""
        index = HEAT_SHIELD_OPTIONS.index(self._attachment("Heat Shield"))
        self._set_attachment("Heat Shield", HEAT_SHIELD_OPTIONS[(index + step) % len(HEAT_SHIELD_OPTIONS)])
    # endregion

    def clock_topleft(self, window_size: Tuple[int, int]) -> Tuple[int, int]:
        """Where the ship time display goes: the top left of the left block, inside its margin, over the name (the host
        draws it, see main.draw_settlement_view)."""
        margin = _margin(window_size[1])
        return margin, margin

    def _draw_name(self, surface: pygame.Surface, left: pygame.Rect, height: int) -> int:
        """The settlement's name, and under it, smaller, its world, star and political entity, all in the left block.
        The
        name starts NAME_TOP_FRACTION of the height down, under the ship time display. Returns the y where the buttons
        start: a margin under them."""
        margin = _margin(height)
        x, width = left.left + margin, left.width - 2 * margin
        top = margin + int(height * NAME_TOP_FRACTION)
        y = _draw_wrapped(surface, x, width, top, self.settlement_name, title_font(max(12, height // 40)), ACCENT)
        y += max(4, margin // 3)  # a little more room between the name and the details
        for detail in self.details:
            y = _draw_wrapped(surface, x, width, y, detail, body_font(max(16, height // 40)), TEXT_COLOR)
        return y + margin

    def _draw_knowledge(self, surface: pygame.Surface, left: pygame.Rect, height: int, top: int) -> int:
        """The knowledge buttons (KNOWLEDGE_ORDER) in one row across the left block, from `top`, each square and as wide
        as its share of the row; Mission Board only where the cockpit shows it (shows_missions). Returns the y under the
        row."""
        from presentation.cockpit.instruments.cockpit_buttons import (
            KNOWLEDGE_ORDER, MISSIONS, CockpitButtons, shows_missions,
        )
        # local: the instruments import the player, which imports the dialogs
        margin = _margin(height)
        gap = _button_size(height)[1]
        names = [name for name in KNOWLEDGE_ORDER if name != MISSIONS or shows_missions(self.ship.owner)]
        size = (left.width - 2 * margin - gap * (len(names) - 1)) // len(names)
        mouse = pygame.mouse.get_pos() if pygame.mouse.get_focused() else None
        self._knowledge_rects = []
        for i, name in enumerate(names):
            rect = pygame.Rect(left.left + margin + i * (size + gap), top, size, size)
            CockpitButtons.draw_button(surface, rect, name, mouse is not None and rect.collidepoint(mouse))
            self._knowledge_rects.append((name, rect))
        return top + size + margin

    @property
    def speaker(self) -> Optional[Person]:
        """Who is shown at the top: the coordinator while the Leave is being decided, else the dockmaster."""
        return self._leave_conversation.interlocutor if self._leave_conversation is not None else self.officer

    def _scaled_portrait(self, person: Person, box: int) -> Optional[pygame.Surface]:
        """The portrait of `person`, fitted in a box x box square, made again when the person or the box changes."""
        icon = person.icon
        if icon is None:
            return None
        if self._portrait is None or self._portrait_source is not icon or self._portrait_box != box:
            scale = min(box / icon.get_width(), box / icon.get_height())
            self._portrait = pygame.transform.smoothscale(
                icon, (round(icon.get_width() * scale), round(icon.get_height() * scale)))
            self._portrait_source = icon
            self._portrait_box = box
        return self._portrait

    def _frame(self, size: Tuple[int, int], thickness: int) -> pygame.Surface:
        """The bezel texture as a frame of `size` (see _nine_slice), made again when either changes."""
        if self._frame_texture is None:
            self._frame_texture = pygame.image.load(resource_path('textures', 'bezel.png')).convert_alpha()
        if self._frame_key != (size, thickness):
            self._frame_image = _nine_slice(self._frame_texture, BEZEL_BORDER, size, thickness)
            self._frame_key = (size, thickness)
        if self._frame_image is None:
            raise Exception("The frame is not made.")
        return self._frame_image

    def _draw_officer(self, surface: pygame.Surface, right: pygame.Rect, height: int) -> int:
        """The speaker (see `speaker`), at the top left of the right block (see _draw_profile). Nothing is drawn while
        there is none. Returns the y under what was drawn."""
        margin = _margin(height)
        if self.speaker is None:
            return right.top + margin
        return self._draw_profile(surface, self.speaker, right.inflate(-2 * margin, -2 * margin), height,
                                  int(height * OFFICER_PORTRAIT_FRACTION))

    def _draw_profile(self, surface: pygame.Surface, officer: Person, area: pygame.Rect, height: int, box: int) -> int:
        """The profile of `officer` at the top left of `area`: the portrait, fitted in a `box` square, and beside it
        the full name (with its title), and under the name the age and the role. Returns the y under it."""
        top = area.top
        x = area.left
        bottom = top
        portrait = self._scaled_portrait(officer, box)
        if portrait is not None:
            # the frame goes round the picture, outside it, so the picture is inset by its thickness
            thickness = max(4, int(height * BEZEL_FRACTION))
            frame = portrait.get_rect(topleft=(x + thickness, top + thickness))
            outer = frame.inflate(thickness * 2, thickness * 2)
            surface.blit(self._frame(outer.size, thickness), (x, top))
            surface.blit(portrait, frame)
            x = frame.right + thickness + _button_size(height)[1]  # the same gap as between two buttons
            bottom = outer.bottom
        width = area.right - x
        name_font = title_font(max(12, height // 40))
        y = _draw_wrapped(surface, x, width, top, officer.get_full_name(), name_font, ACCENT)
        role = officer.role.name
        y = _draw_wrapped(surface, x, width, y, f'{officer.age} years old, {role}',
                          body_font(max(16, height // 40)), TEXT_COLOR)
        return max(bottom, y)

    def _draw_message(self, surface: pygame.Surface, right: pygame.Rect, height: int, top: int) -> None:
        """The message being shown, at the left of the right block. Its title and its text, in paragraphs, are in a dark
        panel from `top`, with the height they need. Its answers, one for each button and numbered, are translucent
        rectangles under each other, the last one at the bottom of the block (see _draw_answers)."""
        self._answer_rects = []
        self._answer_hover = None
        if self._shown is None:
            return
        message = self._shown[0]
        margin = _margin(height)
        pad = margin
        wanted_width = max(MESSAGE_PANEL_MIN_WIDTH, int(right.width * MESSAGE_PANEL_FRACTION))
        panel_width = min(right.width - 2 * margin, wanted_width)
        inner_width = panel_width - 2 * pad
        heading = title_font(max(14, height // 36))
        body = body_font(max(14, height // 45))
        gap = _button_size(height)[1]

        title_lines = _wrap(message.title, heading, inner_width)
        paragraphs = [_wrap(paragraph, body, inner_width) for paragraph in message.paragraphs]
        text_height = sum(len(lines) * body.get_linesize() for lines in paragraphs)
        text_height += max(0, len(paragraphs) - 1) * (body.get_linesize() // 2)
        panel = pygame.Rect(right.left + margin, top, panel_width,
                            pad + len(title_lines) * heading.get_linesize() + gap + text_height + pad)

        shade = pygame.Surface(panel.size, pygame.SRCALPHA)
        shade.fill(MESSAGE_PANEL_SHADE)
        surface.blit(shade, panel)
        pygame.draw.rect(surface, ACCENT_DIM, panel, 1)

        y = panel.top + pad
        for line in title_lines:
            surface.blit(heading.render(line, True, ACCENT), (panel.left + pad, y))
            y += heading.get_linesize()
        y += gap
        for number, lines in enumerate(paragraphs):
            if number:
                y += body.get_linesize() // 2
            for line in lines:
                surface.blit(body.render(line, True, TEXT_COLOR), (panel.left + pad, y))
                y += body.get_linesize()
        self._draw_answers(surface, right, height, panel.left, panel_width)

    def _draw_answers(self, surface: pygame.Surface, right: pygame.Rect, height: int, left: int, width: int) -> None:
        """The answers of the shown message, numbered, `width` wide from `left`: translucent rectangles close to each
        other, the last at the bottom of the block. The one under the mouse, or that has the keyboard focus, is tinted
        with the accent colour, and its text turns dark."""
        if self._shown is None:
            raise Exception("No message is shown.")
        labels = self._shown[0].buttons
        margin = _margin(height)
        font = body_font(max(14, height // 48))
        answer_height = max(22, int(height * ANSWER_HEIGHT_FRACTION))
        gap = max(2, height // 400)
        top = right.bottom - margin - (len(labels) * answer_height + (len(labels) - 1) * gap)
        mouse = pygame.mouse.get_pos() if pygame.mouse.get_focused() else None
        for index, label in enumerate(labels):
            rect = pygame.Rect(left, top + index * (answer_height + gap), width, answer_height)
            self._answer_rects.append(rect)
            hovered = mouse is not None and rect.collidepoint(mouse)
            if hovered:
                self._answer_hover = index
            lit = hovered or (self._focus_visible and self._focus == ('answer', index))
            shade = pygame.Surface(rect.size, pygame.SRCALPHA)
            shade.fill(ANSWER_HOVER_SHADE if lit else ANSWER_SHADE)
            surface.blit(shade, rect)
            caption = font.render(f'{index + 1}. {label}', True, SELECTED_TEXT_COLOR if lit else TEXT_COLOR)
            surface.blit(caption, caption.get_rect(midleft=(rect.left + margin, rect.centery)))

    def _draw_buttons(self, surface: pygame.Surface, left: pygame.Rect, height: int, top: int) -> None:
        margin = _margin(height)
        button_height, gap = _button_size(height)
        font = body_font(max(13, height // 50))

        self._button_rects = []
        for index, label in enumerate(BUTTON_LABELS):
            if not self._shows_option(index):
                continue
            row_top = left.bottom - margin - button_height if label == 'Retire' else top  # apart, at the bottom
            rect = pygame.Rect(left.left + margin, row_top, left.width - 2 * margin, button_height)
            self._button_rects.append((index, rect))
            focused = self._focus_visible and self._focus == ('option', index)
            _draw_radio_button(surface, rect, label, index == self.selected, focused, font)
            if label != 'Retire':
                top += button_height + gap

    # region Conversations
    def _open_option(self, first_time: bool) -> None:
        """Starts what the selected option shows: Docks starts the report conversation, Hangars first brings the
        handling up to date (so the levels are current), the others show nothing yet."""
        if BUTTON_LABELS[self.selected] == 'Docks' and self.officer is not None:
            # local: the conversation needs the settlement and the people, which need the dialogs
            from universe.society.people.conversations.outpost_report_further import OutpostReportFurther
            from universe.society.people.conversations.outpost_report_first import OutpostReportFirst
            from universe.society.people.player import current_player
            if first_time:
                self.conversation = OutpostReportFirst(current_player, self.officer, self.settlement, self._show)
            else:
                self.conversation = OutpostReportFurther(current_player, self.officer, self.settlement, self._show)
            self.conversation.start()
        elif BUTTON_LABELS[self.selected] == 'Mission Board':
            self._open_missions()
        elif BUTTON_LABELS[self.selected] == 'Hangars':
            import game_environment as gem  # local: as in _open_missions
            self.settlement.update_handle(self.ship, gem.current_environment.date_time)
        elif BUTTON_LABELS[self.selected] in ('Stroll', 'Offices'):
            with frame_watch.timed('chat opened'):
                self._open_chat()

    def _open_chat(self) -> None:
        """Stroll and Offices: the tags and an empty chat log, made when a person is selected; Stroll's people listed
        now,
        or the first office of Offices selected."""
        self._chat = StaffList(self.settlement, self._chat_people) if BUTTON_LABELS[self.selected] == 'Stroll' else None
        rings = self.settlement.chat_rings()
        sections = self.settlement.chat_sections()
        self._ring = None
        self._ring_map = None
        if BUTTON_LABELS[self.selected] == 'Stroll':
            if sections:
                self._ring_map = HavenMap(self.settlement.seed, self.settlement.size, self.settlement.name)
            elif rings:
                self._ring_map = RingMap(rings, self.settlement.chat_plan_seed(), self.settlement.chat_by_section())
        self._chat_tags = ChatTags(self._start_tag, self._delete_tag, self._toggle_pin)
        self._chat_view = ChatView(self._choose_reply, self._start_tag)
        self._chat_log = None
        self._chat_conversation = None
        self._office = 0
        self._office_person = None
        self._office_list = None
        if BUTTON_LABELS[self.selected] == 'Offices':
            if self.settlement.office_sectors():  # the offices are those of the sector chosen on the map
                self._ring_map = HavenMap(self.settlement.seed, self.settlement.size, self.settlement.name, True,
                                          self.settlement.major_sector())
                self._offices = ()
            else:
                self._offices = self.settlement.offices_in(None)
                self._choose_office(0)

    def _open_missions(self) -> None:
        """Missions: the board's offers are brought up to date, and their list is made (see OutpostMissions). The list
        is made again each time the option is selected, so it starts at the top. The offers ask about the other
        settlements, so there is no list until their staff is made (_draw_missions waits for it)."""
        import game_environment as gem  # local: the game's environment, not needed by the rest of this module
        made, total = staffing_warm_up.progress(gem.current_environment)
        if made < total:
            self._missions = None
            return
        with frame_watch.timed('mission board update'):
            self.settlement.mission_board.update_missions(gem.current_environment.date_time)
        self._missions = OutpostMissions(self.settlement.mission_board)

    def _after_conversation(self) -> None:
        """When the report is over (its conversation has closed, see OutpostReport._finish), Hangars is selected: the
        pilot goes on to the cargo. Nothing is shown for it yet."""
        if self.conversation is not None and self.conversation.is_closed:
            self.conversation = None
            self._select(BUTTON_LABELS.index('Hangars'))

    def _close_option(self) -> None:
        """Ends the conversation of the option, if one is going, and clears the messages of the panel. The chat's
        conversation ends too, and its log is cleared. The chat's search box lets go of the typing."""
        if self._chat is not None:
            self._chat.set_search_focus(False)
        if self._office_list is not None:
            self._office_list.set_search_focus(False)
        if self._chat_tags is not None:
            self._chat_tags.set_search_focus(False)
        if self.conversation is not None:
            self.conversation.close()
            self.conversation = None
        self._end_chat()
        self._queue.clear()
        self._hold_full = False
        self._shown = None
        if self._leave_conversation is not None:
            self._leave_conversation.close()
            self._leave_conversation = None

    def _show(self, message: Message, on_result: Optional[ResultCallback] = None) -> None:
        """What the conversation of the option calls instead of show_message (Conversation.show): the message goes to
        the panel at once, or waits for its turn if another is shown."""
        self._queue.append((message, on_result))
        if self._shown is None:
            self._next_message()

    def _next_message(self) -> None:
        self._shown = self._queue.pop(0) if self._queue else None
        self._answer_hover = None

    def _answer(self, index: int) -> None:
        """The answer `index` of the shown message: its callback is told, and the panel shows what the callback asked
        next, else the next message waiting, else nothing."""
        shown, self._shown = self._shown, None
        audio.play('ui_click')
        if shown is not None and shown[1] is not None:
            shown[1](index)
        self._focus = ('option', self.selected)
        if self._shown is None:
            self._next_message()

    def _answer_event(self, event: pygame.event.Event) -> bool:
        """Answers the shown message with the number keys or a click. True if it did."""
        if self._shown is None:
            raise Exception("No message is shown.")
        count = len(self._shown[0].buttons)
        if event.type == pygame.KEYDOWN:
            number_keys = ((pygame.K_1, pygame.K_9), (pygame.K_KP1, pygame.K_KP9))
            for first, last in number_keys:
                if first <= event.key <= last and event.key - first < count:
                    self._answer(event.key - first)
                    return True
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for index, rect in enumerate(self._answer_rects):
                if rect.collidepoint(event.pos):
                    self._answer(index)
                    return True
        return False
    # endregion

    def _try_leave(self) -> None:
        """The Leave button: the option is set aside and the Dockmaster's SettlementOnLeaving conversation
        decides, asking the pilot if the settlement is still handling the ship or the pilot has been promoted."""
        if self._leave_conversation is not None:
            return
        if self.settlement.dockmaster is None:  # nobody to ask
            self._leaving = True
            return
        # local: the conversation needs the settlement and the people, which need the dialogs
        from universe.society.people.conversations.settlement_on_leaving import SettlementOnLeaving
        from universe.society.people.player import current_player
        self._close_option()
        self._leave_conversation = SettlementOnLeaving(current_player, self.settlement.dockmaster,
                                                       self.settlement, self._on_leave_decided, self._show)
        self._leave_conversation.start()

    @staticmethod
    def _retire() -> None:
        """The Retire button: after a confirmation, the pilot hands the ship back and the game is over, as for a
        death (Player.game_over)."""
        from universe.society.people.player import current_player  # local: the player needs the dialogs
        from universe.society.people.conversations.settlement_chat import RATTED_FLAG

        has_ratted: bool = any(flag.startswith(RATTED_FLAG) for flag in current_player.flags)

        rep: float = current_player.reputation
        rep_text: str = ""
        if rep <= 100:
            rep_text = (
                "Life as a miner was obviously too hard for you, and so your training is wasted. The Community"
                " will hardly allow you to train for anything again for years, nor give you any position of"
                " responsibility"
                f"{", save in the Ministry of Protection" if has_ratted else ""}"
                ". But you will be safe."
                )
        elif rep <= 500:
            rep_text = (
                "You have done your job, with the limited resources you had. The Community is satisfied with you"
                " and understands your wish for a safer life. People will give you time to rest, then expect you"
                " to take a less risky job"
                f"{", maybe as detective" if has_ratted else ""}"
                ". Everything is fine."
                )
        elif rep <= 2000:
            rep_text = (
                "You retire as a successful miner who has helped the Community. You have new friends and contacts,"
                " and people back home will respect you highly for that. After a well-deserved pause, doors will open"
                " to positions of responsibility."
                f"{"The Ministry of Protection will be waiting for you." if has_ratted else ""}"
                " You can also enter politics with the assurance that people will"
                " at least hear you out."
                )
        elif rep <= 10000:
            rep_text = (
                "You retire a hero, your name whispered together with Paladin Xi's. People will hardly give you a rest,"
                " politicians calling at your door to get your support and offering you positions of high"
                " responsibility"
                f"{", and the Ministry of Protection would be proud to offer you a position" if has_ratted else ""}"
                ". But you can also reject them and gather a large group for your own projects."
                )
        else:
            rep_text = (
                f"You retire as a legend of Those-Who-Share, {current_player.first_name} The Miner,"
                " a title used ironically as proof of what a supposed miner can actually end up being."
                " The whole Community looks at you, waiting to see what you want to do now, and your fame extends over"
                " it, mentioned in the Halls of Illuminaria and the billionaire parties on the Moon."
                " You have to protect your privacy from journalists from all mankind, and the Premier seeks your"
                " advice and approval."
                )
        text: str = (
            "With a sigh of relief, you give the ship back and retire.\n\n"
            f"{rep_text}\n\n"
            "You can use the shuttles to go back home."
            )
        confirm(
            title='Retire',
            text='Are you sure you want to retire and return your ship?',
            confirm_label='Retire',
            on_confirm=lambda: current_player.game_over(text)
            )

    def _on_leave_decided(self, leaves: bool) -> None:
        """What SettlementOnLeaving tells the screen. True: the screen ends, and the settlement stops the handling
        with what it has done (Settlement.leave, called by main when the screen closes). False: the option starts
        again."""
        self._leave_conversation = None
        if leaves:
            self._leaving = True
        else:
            self._open_option(False)

    def _blocks_options(self) -> bool:
        """Whether a message waits for its answer and stops the options and the knowledge buttons: only one with more
        than one answer does. A message with one answer is information (see the module docstring)."""
        return self._shown is not None and len(self._shown[0].buttons) > 1

    def _shows_cargo(self) -> bool:
        """Hangars is the view while it is selected and no message is shown: a message (the question of leaving, which
        any option can ask) takes the right side in its place."""
        return BUTTON_LABELS[self.selected] == 'Hangars' and self._shown is None

    def _shows_option(self, index: int) -> bool:
        """Every option is there, except Mission Board below the reputation the board needs on entering
        (MissionBoard.is_open_to_pilot), unless a mission the pilot has taken is open here to deliver: then the Taken
        missions are there, without any offer. A screen that is closing has no option: the entry is cleared by then."""
        if BUTTON_LABELS[index] != 'Mission Board':
            return True
        if self._leaving:
            return False
        return self.settlement.mission_board.is_open_to_pilot() or bool(self.settlement.mission_board.mine())

    def _leave_hidden_option(self) -> None:
        """If the reputation fell below what Mission Board needs while it was selected, Docks is selected instead."""
        if not self._shows_option(self.selected):
            self._select(BUTTON_LABELS.index('Docks'))

    def _shows_missions(self) -> bool:
        """The missions' list is the view while Mission Board is selected and no message is shown (see _shows_cargo)."""
        return BUTTON_LABELS[self.selected] == 'Mission Board' and self._shown is None

    def _missions_event(self, event: pygame.event.Event) -> bool:
        """The events the missions' list takes: its clicks, its scroll (the wheel, the scroll bar, Page Up and Page
        Down) and a way back from a detail, by Backspace or a right-click. The arrow keys stay with the options. True
        if it took the event."""
        if self._missions is None:
            return False  # still waiting for the list
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_BACKSPACE:
                return self._missions.back()
            if event.key not in PAGE_KEYS:
                return False
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 3:
            return self._missions.back(event.pos)
        return self._missions.handle_content_event(event)

    def _shows_chat(self) -> bool:
        """Stroll is the view while it is selected and no message is shown (see _shows_cargo)."""
        return BUTTON_LABELS[self.selected] == 'Stroll' and self._shown is None

    def _shows_offices(self) -> bool:
        """Offices is the view while it is selected and no message is shown (see _shows_cargo)."""
        return BUTTON_LABELS[self.selected] == 'Offices' and self._shown is None

    def _chat_event(self, event: pygame.event.Event) -> bool:
        """The events of Stroll's three lists: the tags, the log (its replies) and the people (in Offices, the office
        buttons). A click goes to the list it is in, the wheel to the list under the mouse, and Page Up and Page Down to
        all of them; the scroll bars drag on their own. The arrow keys stay with the options. The search boxes of the
        tags and the people take the typing first. True if a list took the event."""
        if self._chat_tags is None or self._chat_view is None:
            raise Exception("The chat's panels are not made.")
        if self._awaiting_ring():
            return self._ring_event(event)
        if self._ring is not None and self._back_to_rings(event):
            return True
        searches: List[Any] = [self._chat_tags]
        lists: List[Any] = [self._chat_tags, self._chat_view]
        people = self._listed_people()
        if people is not None:
            searches.append(people)
            lists.append(people)
        if event.type == pygame.MOUSEBUTTONDOWN:  # the box that is clicked goes last, so that it keeps the text input
            searches.sort(key=lambda search: search.search_rect.collidepoint(event.pos))
        if any(search.search_event(event) for search in searches):
            return True
        if self._shows_offices() and event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            office = next((index for index, rect in enumerate(self._office_rects) if rect.collidepoint(event.pos)),
                          None)
            if office is not None:
                self._select_office(office)
                return True
        if event.type == pygame.KEYDOWN and event.key not in PAGE_KEYS:
            return False
        self._sync_chat_log()
        if event.type == pygame.MOUSEWHEEL:
            mouse = pygame.mouse.get_pos()
            return any(widget.handle_event(event) for area, widget in zip(self._chat_areas, lists)
                       if area.collidepoint(mouse))
        results = [widget.handle_event(event) for widget in lists]  # every list gets its turn: a drag, a page
        return any(results)

    def _focus_targets(self) -> List[Tuple[Any, ...]]:
        """What Tab goes over, in order: the options (Leave among them) unless a message with more than one answer waits
        (_blocks_options), the equipment rows while Hangars is selected (their controls, left to right), the cargo rows'
        controls (the −, + and ++, or the −− and − of a give-only row), the tags and the people listed while Stroll is
        selected or an office lists its people (the offices in Offices), the open replies, and the answers of the shown
        message. Then round again."""
        from universe.artifacts.spaceships.cargo_hold import CARGO  # local: as in _draw_cargo
        targets: List[tuple] = [] if self._blocks_options() else \
            [('option', index) for index in range(len(BUTTON_LABELS)) if self._shows_option(index)]
        if self._shows_cargo():
            for name in self._equipment():
                if name == "Mines":
                    targets += [('cargo', 'mines', -1), ('cargo', 'mines', 1), ('fill', 'mines')]
                else:
                    targets.append(('attach', name))
            for supply in CARGO:
                if supply.takeable:
                    if supply.all_buttons:
                        targets.append(('give_all', supply.key))
                    targets += [('cargo', supply.key, -1), ('cargo', supply.key, 1), ('fill', supply.key)]
                else:
                    targets += [('fill', supply.key), ('cargo', supply.key, -1)]
        if self._awaiting_ring() and self._ring_map is not None:
            targets += [('ring', place) for place in self._ring_map.places]
        elif self._shows_chat() or self._shows_offices():
            self._sync_chat_log()
            targets += [('tag', tag) for tag in self._chat_tags_now()]
            if self._shows_offices():
                targets += [('office', index) for index in range(len(self._offices))]
            people = self._listed_people()
            if people is not None:
                targets += [('person', index) for index in range(len(people.available()))]
            if self._chat_log is not None and self._chat_log.replies:
                targets += [('reply', j) for j in range(len(self._chat_log.replies))]
        if self._shown is not None:
            targets += [('answer', j) for j in range(len(self._shown[0].buttons))]
        return targets

    def _move_focus(self, step: int) -> None:
        """Tab: the focus goes to the next target (see _focus_targets). It only moves: Enter or Space press it."""
        targets = self._focus_targets()
        index = targets.index(self._focus) if self._focus in targets else 0
        self._focus = targets[(index + step) % len(targets)]
        self._focus_visible = True

    def _press_focus(self) -> None:
        """Enter or Space: presses the target that has the focus. An answer answers, a cargo row's − or + gives or
        takes one unit, its ++ fills it, Leave leaves (see _try_leave), an option is selected. On the option that is
        selected already, it answers the shown message as Enter always did: the answer under the mouse, else the
        first."""
        if self._open_combo is not None:  # Enter closes an open combo box: its options are chosen by click, or Up/Down
            self._open_combo = None
            return
        targets = self._focus_targets()
        token: Any = self._focus if self._focus in targets else ('option', self.selected)
        if token[0] == 'answer':
            self._answer(token[1])
        elif token[0] in ('cargo', 'fill', 'give_all'):
            self._press_supply(token)
        elif token[0] == 'attach':
            self._press_attachment(token[1])
        elif token[0] == 'ring':
            self._choose_ring(token[1])
        elif token[0] == 'person':
            people = self._listed_people()
            if people is None:
                raise Exception("No list of people is shown.")
            people.select_at(token[1])
        elif token[0] == 'office':
            self._select_office(token[1])
        elif token[0] == 'tag':
            self._start_tag(token[1])
        elif token[0] == 'reply':
            self._choose_reply(token[1])
        elif BUTTON_LABELS[token[1]] in ACTION_LABELS or token[1] != self.selected:
            self._select(token[1])
        elif self._shown is not None:
            self._answer(self._answer_hover or 0)

    def _select(self, index: int) -> None:
        """Selects another option: the conversation of the old one is closed, and the new one starts. Leave and Retire
        are not options that stay selected: Leave leaves (see _try_leave) and Retire asks to retire (see _retire), and
        the selection is the same as before."""
        self._focus = ('option', index)
        self._open_combo = None
        if BUTTON_LABELS[index] == 'Leave':
            self._try_leave()
        elif BUTTON_LABELS[index] == 'Retire':
            self._retire()
        elif index != self.selected:
            self._close_option()
            self.selected = index
            self._open_option(False)

    def handle_event(self, event: pygame.event.Event) -> Optional[DialogResult]:
        if event.type == pygame.QUIT:
            return ('exit', None)
        pressed: Optional[str] = None  # a knowledge button clicked: its name, the host opens its dialog
        if ((self._shown is not None and self._answer_event(event))
                or (self._shows_missions() and self._missions_event(event))
                or ((self._shows_chat() or self._shows_offices()) and self._chat_event(event))):
            pass
        elif event.type == pygame.KEYDOWN and event.key == pygame.K_TAB:
            self._move_focus(-1 if event.mod & pygame.KMOD_SHIFT else 1)
        elif event.type == pygame.KEYDOWN and event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
            self._press_focus()
        elif event.type == pygame.KEYDOWN and event.key in (pygame.K_UP, pygame.K_DOWN) \
                and self._open_combo is not None:
            self._cycle_combo(-1 if event.key == pygame.K_UP else 1)
        elif event.type == pygame.KEYDOWN and event.key in (pygame.K_UP, pygame.K_DOWN) and not self._blocks_options():
            self._focus_visible = True
            index = self.selected
            while True:  # Up and Down select the options: passing over Leave or Retire must not act
                index = (index + (-1 if event.key == pygame.K_UP else 1)) % len(BUTTON_LABELS)
                if BUTTON_LABELS[index] not in ACTION_LABELS and self._shows_option(index):
                    break
            self._select(index)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self._focus_visible = False
            if self._shows_cargo():  # the rows and controls are drawn in this view only
                for rect, token in self._cargo_controls:
                    if rect.collidepoint(event.pos):
                        self._press_supply(token)
                        break
                self._attachment_press(event.pos)
            for index, rect in self._button_rects:  # no option while a message with more than one answer waits
                if not self._blocks_options() and rect.collidepoint(event.pos):
                    self._select(index)
            if not self._blocks_options():  # the knowledge buttons wait for such a message too, as the options do
                pressed = next((name for name, rect in self._knowledge_rects if rect.collidepoint(event.pos)), None)
        elif event.type == pygame.MOUSEMOTION:
            self._focus_visible = False  # the mouse is the one in use
        self._after_conversation()
        self._leave_hidden_option()
        if self._leaving:
            self._close_option()
            return ('close', None)
        if pressed is not None:
            return ('knowledge', pressed)
        return None
