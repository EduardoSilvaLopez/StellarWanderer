"""What the pilot knows, from the cockpit buttons: the stellar systems (KnownSystemsDialog), the people they have
talked to (KnownPeopleDialog) and the specifications of the ship they fly (ShipSpecificationsDialog). All have the look
of the message dialogs, a scrollable list and one Close button.

The systems are those of the player's knowledge (knowledge.py), as a list of contents of their bodies, each with a
check box for its visibility; a system has a triangle that folds its contents away. Each entry is the markdown of its
body (see `ItemDialog`): its markdown headings and bullets are drawn as headings and 'label: value' lines. The people
are those in `GameEnvironment.persons` (the ones the player has talked to, and those of a mission they took, "Not met
yet"): each is a card, with the portrait beside
the fields of `Person.description_fields()`, and under both a comment box across the card that the player can write
in (saved with the person, see Person.set_comment). A system or a person that is not in memory is generated again from
its key or seed."""

from __future__ import annotations
from typing import TYPE_CHECKING, Callable, List, Optional, Tuple
import pygame

from .dialog_fonts import body_font, title_font
from .message_dialog import ACCENT, ACCENT_DIM, TEXT_COLOR, MessageDialog
from .dialog import DialogResult
from .form_controls import TabBar
from . import search_box
from common.messages import Message
from .settlement_screen import HEAT_SHIELD_OPTIONS

if TYPE_CHECKING:
    from universe.bodies.asteroids.asteroid import Asteroid
    from universe.society.people.person import Person
    from universe.artifacts.spaceships.ship import Ship

LABEL_COLOR = (120, 175, 175)
HEADING_COLOR = (225, 245, 245)
FIELD_SIZE = 18
PORTRAIT_SIZE = (128, 192)  # the portraits are 512 x 768
PORTRAIT_GAP = 22
BLOCK_GAP = 10  # between the lines of a list
SECTION_GAP = 22  # before a system's or a person's heading
COMMENT_GAP = 8  # between a person's fields and their comment box
COMMENT_PADDING = 6
COMMENT_MIN_LINES = 2  # the box is at least this tall, even when empty
COMMENT_FILL = (14, 24, 30)
COMMENT_PLACEHOLDER = 'Comments'
COMMENT_PLACEHOLDER_COLOUR = (110, 120, 120)
# The keys that edit the comment being typed in. Letters and the space come as TEXTINPUT; Esc is left to close the
# dialog.
TYPING_KEYS = (pygame.K_BACKSPACE, pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE)
SEARCH_WIDTH = 240  # the search box at the right of the People dialog's title (see search_box.py)
CONTACTS_TAB, KNOWN_TAB = 0, 1  # the tabs of the People dialog, left to right: the pilot's contacts, the people met
PEOPLE_TABS = ('Contacts', 'Known')
TAB_WIDTH = 110  # of each tab, at the left of the search box
TAB_GAP = 16  # between the tabs and the search box


class _ListDialog(MessageDialog):
    """A message dialog whose scrolled content is a list of pre-rendered surfaces (see _build), not wrapped text."""

    def __init__(self, title: str, buttons: Tuple[str, ...] = ('Close',)) -> None:
        self._blocks: List[Tuple[pygame.Surface, int]] = []  # (surface, y inside the text area)
        super().__init__(Message(title=title, text='', buttons=list(buttons)))

    def _build(self, width: int) -> List[Tuple[pygame.Surface, int]]:
        """The content's surfaces for a text area `width` wide, each with the gap to leave above it."""
        raise NotImplementedError

    def _layout_text(self) -> None:
        y = 0
        self._blocks = []
        for surface, gap in self._build(self.text_rect.width):
            y += gap
            self._blocks.append((surface, y))
            y += surface.get_height()
        self.content_height = y

    def _draw_content(self, surface: pygame.Surface) -> None:
        for block, y in self._blocks:
            top = self.text_rect.top + y - self.scroll
            if top + block.get_height() >= self.text_rect.top and top <= self.text_rect.bottom:
                surface.blit(block, (self.text_rect.left, top))

    @staticmethod
    def _field(label: str, value: str, width: int, indent: int = 0) -> List[pygame.Surface]:
        """A 'label: value' line (or several, when it wraps): the label dim, the value bright. An empty label is a plain
        line."""
        font = body_font(FIELD_SIZE)
        lines = MessageDialog.wrap(f"{label}: {value}" if label else value, font, width - indent)
        result: List[pygame.Surface] = []
        for number, line in enumerate(lines):
            surface = pygame.Surface((width, font.get_linesize()), pygame.SRCALPHA)
            x = indent
            text = line
            if number == 0 and label and line.startswith(label + ':'):
                label_surface = font.render(label + ':', True, LABEL_COLOR)
                surface.blit(label_surface, (x, 0))
                x += label_surface.get_width()
                text = line[len(label) + 1:]
            surface.blit(font.render(text, True, TEXT_COLOR), (x, 0))
            result.append(surface)
        return result

    @staticmethod
    def _message(text: str, width: int) -> List[Tuple[pygame.Surface, int]]:
        return [(surface, 0) for surface in _ListDialog._field('', text, width)]

    @staticmethod
    def _markdown(text: str, width: int) -> List[Tuple[pygame.Surface, int]]:
        """The headings ('##' system, '###' star or world, '####' moon) and bullets of a markdown text."""
        blocks: List[Tuple[pygame.Surface, int]] = []
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            level = len(stripped) - len(stripped.lstrip('#'))
            if stripped.startswith('#') and stripped[level:level + 1] == ' ':
                heading = stripped[level + 1:]
                if level <= 2:
                    surface = title_font(22).render(heading, True, ACCENT)
                    blocks.append((surface, SECTION_GAP))
                    rule = pygame.Surface((width, 3), pygame.SRCALPHA)
                    pygame.draw.line(rule, ACCENT_DIM, (0, 1), (width, 1), 1)
                    blocks.append((rule, 2))
                else:
                    size, indent = (17, 0) if level == 3 else (15, 18)
                    surface = pygame.Surface((width, title_font(size).get_linesize()), pygame.SRCALPHA)
                    surface.blit(title_font(size).render(heading, True, HEADING_COLOR), (indent, 0))
                    blocks.append((surface, BLOCK_GAP + 4))
            elif stripped.startswith('* '):
                depth = len(line) - len(line.lstrip(' '))
                label, separator, value = stripped[2:].partition(': ')
                fields = _ListDialog._field(label, value, width, 14 + depth * 8) if separator \
                    else _ListDialog._field('', stripped[2:], width, 14 + depth * 8)
                blocks += [(surface, 2) for surface in fields]
            else:
                blocks += [(surface, 2) for surface in _ListDialog._field('', stripped, width)]
        return blocks


class ItemDialog(_ListDialog):
    """The knowledge base's entry of one item (see KnownSystemsDialog): its markdown text, scrolled. With `on_forget`,
    an asteroid's Forget button comes first; while `forget_blocked` (a mission is about the asteroid) it is dimmed and
    does nothing, and the entry says why. Results: ('close', None) on Close, Esc or a right-click; ('exit', None) if the
    window closes."""

    FORGET_BLOCKED = 'A mission is about this asteroid: it can be forgotten once the mission is over.'

    def __init__(self, title: str, text: str, on_forget: Optional[Callable[[], None]] = None,
                 forget_blocked: bool = False) -> None:
        self._text: str = text
        self._on_forget: Optional[Callable[[], None]] = on_forget
        self._forget_blocked: bool = forget_blocked
        super().__init__(title, ('Forget', 'Close') if on_forget is not None else ('Close',))

    def _build(self, width: int) -> List[Tuple[pygame.Surface, int]]:
        blocks = self._markdown(self._text, width)
        if self._forget_blocked:
            blocks += [(surface, SECTION_GAP) for surface, _ in self._message(self.FORGET_BLOCKED, width)]
        return blocks

    def handle_event(self, event: pygame.event.Event) -> Optional[DialogResult]:
        result = super().handle_event(event)
        if result == ('close', 0) and self._on_forget is not None:  # the Forget button
            if self._forget_blocked:
                return None
            self._on_forget()
            return ('close', None)
        return result

    def _draw_buttons(self, surface: pygame.Surface) -> None:
        super()._draw_buttons(surface)
        if self._on_forget is not None and self._forget_blocked:
            shade = pygame.Surface(self.button_rects[0].size, pygame.SRCALPHA)
            shade.fill((0, 0, 0, 150))
            surface.blit(shade, self.button_rects[0])


CHECK_SIZE = 16  # the check box of an item
CHECK_GAP = 8  # between the check box and the text
LIST_INDENT = 22  # per level of nesting
ROW_GAP = 4  # between the rows of one item's group


def _draw_check(surface: pygame.Surface, rect: pygame.Rect, state: str, locked: bool) -> None:
    """A check box: 'on' filled, 'off' empty, 'mixed' with a bar (some of a group shown, some hidden). A locked one is
    dimmed."""
    colour = ACCENT_DIM if locked else ACCENT
    pygame.draw.rect(surface, COMMENT_FILL, rect)
    pygame.draw.rect(surface, colour, rect, 1)
    inner = rect.inflate(-8, -8)
    if state == 'on':
        pygame.draw.rect(surface, colour, inner)
    elif state == 'mixed':
        pygame.draw.rect(surface, colour, pygame.Rect(inner.left, inner.centery - 1, inner.width, 3))


def _draw_fold(surface: pygame.Surface, rect: pygame.Rect, folded: bool) -> None:
    """A box with a triangle: pointing right when the contents are folded away, down when they are shown."""
    pygame.draw.rect(surface, COMMENT_FILL, rect)
    pygame.draw.rect(surface, ACCENT, rect, 1)
    inner = rect.inflate(-8, -8)
    if folded:
        points = [(inner.left, inner.top), (inner.left, inner.bottom), (inner.right, inner.centery)]
    else:
        points = [(inner.left, inner.top), (inner.right, inner.top), (inner.centerx, inner.bottom)]
    pygame.draw.polygon(surface, ACCENT, points)


class KnownSystemsDialog(_ListDialog):
    """The bodies the pilot knows, as a list of contents: each stellar system, with its star, its portal base, its
    belts, its planets (each with its moons) and its free asteroids nested under it, and the asteroids of a belt under
    the belt. Each item but the system has a check box, checked when it is shown: unchecked, it is hidden (no label, no
    target). The five check boxes at the top do the same for all the planets, moons, belts, free asteroids or portals.
    A portal is listed under its system, named after the system it leads to. What a
    mission is about cannot be hidden, and an asteroid of one cannot be forgotten, while the mission is open. A click on
    an item's name opens its entry (ItemDialog), with a Forget button for an asteroid. A system's triangle folds its
    contents away, or shows them again; the systems are listed with the current one first. The list keeps its scroll
    position. Result: ('close', 0), ('close', None) on Esc or a right-click, ('exit', None) if the window closes."""

    def __init__(self) -> None:
        self._hits: List[Tuple[int, pygame.Rect, Callable[[], None]]] = []  # (block, rectangle in it, action)
        self._detail: Optional[ItemDialog] = None  # the entry open over the list
        self._folded: set[str] = set()  # the alterations keys of the systems folded away
        super().__init__('Known stellar bodies')

    def _build(self, width: int) -> List[Tuple[pygame.Surface, int]]:
        import game_environment as gem
        from universe.structure.asteroid_belt import AsteroidBelt
        from universe.society.people import knowledge

        galaxy = gem.current_environment.galaxy
        systems = [system for key in knowledge.current_knowledge.bodies
                   if (system := galaxy.system_of_key(key)) is not None]
        self._hits = []
        if not systems:
            return self._message('Nothing is known yet.', width)
        current = gem.current_environment.nearest_system
        systems.sort(key=lambda system: system is not current)  # a stable sort: the others keep their order

        planets = [planet for system in systems for orbit in system.orbits for planet in orbit.planets]
        moons = [moon for planet in planets for moon in planet.moons]
        belts = [orbit for system in systems for orbit in system.orbits if isinstance(orbit, AsteroidBelt)]
        free = [asteroid for system in systems for asteroid in system.free_asteroids.values()]
        portals = [portal for system in systems for portal in system.portals]
        blocks: List[Tuple[pygame.Surface, int]] = []
        for title, items in (('Planets', planets), ('Moons', moons), ('Belts', belts), ('Free asteroids', free),
                             ('Portals', portals)):
            self._row(blocks, width, 0, title, '', state=self._state(items),
                      toggle=lambda items=items: self._toggle_all(items), gap=ROW_GAP)

        for system in systems:
            key = system.get_alterations_key()
            folded = key in self._folded
            self._row(blocks, width, 0, 'Stellar system', system.name,
                      open_=self._open_item('Stellar system', system.markdown), folded=folded,
                      toggle=lambda key=key: self._toggle_fold(key), gap=SECTION_GAP)
            if folded:
                continue
            self._body_row(blocks, width, 1, 'Star', system.star)
            if system.portal_base is not None:
                self._body_row(blocks, width, 1, 'Portal base', system.portal_base)
            for portal in system.portals:
                self._body_row(blocks, width, 1, 'Portal', portal)
            for orbit in system.orbits:
                if isinstance(orbit, AsteroidBelt):
                    self._body_row(blocks, width, 1, 'Asteroid belt', orbit, name='')
                    for asteroid in orbit.relevant.values():
                        self._asteroid_row(blocks, width, 2, asteroid)
                    continue
                for planet in orbit.planets:
                    self._body_row(blocks, width, 1, planet.kind_title, planet)
                    for moon in planet.moons:
                        self._body_row(blocks, width, 2, moon.kind_title, moon)
            for asteroid in system.free_asteroids.values():
                self._asteroid_row(blocks, width, 1, asteroid)
        return blocks

    # region Rows
    def _row(self, blocks: List[Tuple[pygame.Surface, int]], width: int, depth: int, title: str, name: str,
             state: Optional[str] = None, locked: bool = False, toggle: Optional[Callable[[], None]] = None,
             open_: Optional[Callable[[], None]] = None, gap: int = BLOCK_GAP,
             folded: Optional[bool] = None) -> None:
        """One line of the list: a check box in `state` (or a fold triangle in `folded`) when there is one, then the
        title and the name. A click on the box calls `toggle` (not for a locked row); a click on the rest of the line
        calls `open_`, or `toggle` when there is no `open_`."""
        font = body_font(FIELD_SIZE)
        height = font.get_linesize()
        surface = pygame.Surface((width, height), pygame.SRCALPHA)
        indent = depth * LIST_INDENT
        box = pygame.Rect(indent, (height - CHECK_SIZE) // 2, CHECK_SIZE, CHECK_SIZE)
        if state is not None:
            _draw_check(surface, box, state, locked)
        elif folded is not None:
            _draw_fold(surface, box, folded)
        text_x = indent + CHECK_SIZE + CHECK_GAP
        title_surface = font.render(title, True, LABEL_COLOR)
        surface.blit(title_surface, (text_x, 0))
        if name:
            surface.blit(font.render(name, True, HEADING_COLOR), (text_x + title_surface.get_width() + 8, 0))
        blocks.append((surface, gap))
        index = len(blocks) - 1
        if toggle is not None and not locked:
            self._hits.append((index, box, toggle))
            if open_ is None:
                self._hits.append((index, pygame.Rect(0, 0, width, height), toggle))
        if open_ is not None:
            self._hits.append((index, pygame.Rect(0, 0, width, height), open_))

    def _body_row(self, blocks: List[Tuple[pygame.Surface, int]], width: int, depth: int, title: str, body,
                  name: Optional[str] = None) -> None:
        """A row for a body of a system (star, portal base, world, belt): its check box and its entry."""
        self._row(blocks, width, depth, title, body.name if name is None else name, state=self._state_of(body),
                  locked=self._locked(body), toggle=lambda: self._toggle_item(body),
                  open_=self._open_item(title, body.markdown), gap=ROW_GAP)

    def _asteroid_row(self, blocks: List[Tuple[pygame.Surface, int]], width: int, depth: int,
                      asteroid: Asteroid) -> None:
        """A row for an asteroid of a belt or free-living: its check box, and its entry with Forget."""
        self._row(blocks, width, depth, 'Asteroid', asteroid.name, state=self._state_of(asteroid),
                  locked=self._locked(asteroid), toggle=lambda: self._toggle_item(asteroid),
                  open_=self._open_item('Asteroid', asteroid.markdown, forget=asteroid), gap=ROW_GAP)

    def _open_item(self, title: str, text: Callable[[], str],
                   forget: Optional[Asteroid] = None) -> Callable[[], None]:
        """The action of a row: opens its entry over the list. `text` is called then, so the entry is the current
        one."""
        def open_() -> None:
            if forget is None:
                self._detail = ItemDialog(title, text())
            else:
                asteroid: Asteroid = forget
                self._detail = ItemDialog(title, text(), lambda: self._forget(asteroid),
                                          forget_blocked=self._locked(asteroid))
        return open_
    # endregion

    # region Changes
    @staticmethod
    def _locked(item) -> bool:
        """Whether a mission is about the item: an asteroid of one, or a belt with one of its asteroids. Such an item
        can be neither hidden nor forgotten."""
        from universe.bodies.asteroids.asteroid import Asteroid
        from universe.structure.asteroid_belt import AsteroidBelt
        if isinstance(item, Asteroid):
            return item.stellar_system.is_mission_target(item)
        if isinstance(item, AsteroidBelt):
            return any(item.parent_stellar_system.is_mission_target(asteroid) for asteroid in item.relevant.values())
        return False

    @staticmethod
    def _state_of(item) -> str:
        return 'off' if item.hidden else 'on'

    @staticmethod
    def _state(items: list) -> str:
        """The state of a group's check box: 'on' when all are shown, 'off' when all are hidden or there are none, else
        'mixed'."""
        if not items:
            return 'off'
        shown = [not item.hidden for item in items]
        if all(shown):
            return 'on'
        return 'mixed' if any(shown) else 'off'

    def _toggle_item(self, item) -> None:
        if self._locked(item):
            return
        item.set_hidden(not item.hidden)
        if item.hidden:
            self._untarget(item)
        self._refresh()

    def _toggle_fold(self, key: str) -> None:
        """Folds a system's contents away, or shows them again."""
        if key in self._folded:
            self._folded.remove(key)
        else:
            self._folded.add(key)
        self._refresh()

    def _toggle_all(self, items: list) -> None:
        """Hides all of the group if all of it is shown, else shows all of it. The ones a mission is about stay as they
        are."""
        hide = self._state(items) == 'on'
        for item in items:
            if not self._locked(item):
                item.set_hidden(hide)
                if hide:
                    self._untarget(item)
        self._refresh()

    def _forget(self, asteroid: Asteroid) -> None:
        asteroid.forget()
        self._untarget(asteroid)
        self._refresh()

    @staticmethod
    def _untarget(item) -> None:
        import game_environment as gem
        gem.current_environment.untarget(item)

    def _refresh(self) -> None:
        """Builds the list again after a change, keeping the scroll position (as far as the list still reaches)."""
        self._layout_text()
        self.scroll = min(self.scroll, self._max_scroll)
    # endregion

    # region Events
    def _action_at(self, position: Tuple[int, int]) -> Optional[Callable[[], None]]:
        """The action of the row or check box at a mouse position (dialog coordinates), or None."""
        for index, rect, action in self._hits:
            top = self.text_rect.top + self._blocks[index][1] - self.scroll
            if rect.move(self.text_rect.left, top).collidepoint(position):
                return action
        return None

    def draw(self, surface: pygame.Surface) -> None:
        super().draw(surface)
        if self._detail is not None:
            self._detail.draw(surface)

    def handle_event(self, event: pygame.event.Event) -> Optional[DialogResult]:
        if self._detail is not None:
            result = self._detail.handle_event(event)
            if result is not None and result[0] == 'exit':
                return result
            if result is not None:
                self._detail = None
            return None
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self.text_rect.collidepoint(event.pos):
            action = self._action_at(event.pos)
            if action is not None:
                action()
                return None
        return super().handle_event(event)
    # endregion


class KnownPeopleDialog(_ListDialog):
    """The people the pilot has talked to, each with a comment box. A click in a box focuses it: the keys then write
    into it (Enter starts a new line) until another box or the outside is clicked. Esc, a right-click, or the Close
    button, closes the dialog; the comments are already saved as they are typed. Same results as KnownSystemsDialog. The
    box that has the focus stays focused when the list is scrolled away (wheel, keys or scroll bar), and typing scrolls
    it back into view.

    A search box at the right of the title filters the cards: only the people with the text in one of their fields'
    values (not the labels), in their name or in their comment are shown, ignoring case. The box is focused by a click
    and typed into like a comment. A comment that makes its card stop matching drops the focus with the card.

    Two tabs, at the left of the search box, choose what the list shows: "Known" (the default) is the people described
    above, "Contacts" the people the pilot already knew when the game began (see contacts_dialog.py), each with its
    connection and no comment box."""

    def __init__(self) -> None:
        self._tab: int = KNOWN_TAB
        self._people: dict[int, Person] = {}  # seed -> Person, for each card that could be found again
        # (seed, index of the card's block, box inside that block)
        self._boxes: List[Tuple[int, int, pygame.Rect]] = []
        self._focus: Optional[int] = None  # the seed of the person whose comment is being typed
        self._query: str = ''  # what the search box holds
        self._search_focused: bool = False  # whether the keys write into the search box
        super().__init__('People')
        search = self._search_rect
        self._tabs = TabBar(pygame.Rect(search.left - TAB_GAP - len(PEOPLE_TABS) * TAB_WIDTH, search.top,
                                        len(PEOPLE_TABS) * TAB_WIDTH, search.height), PEOPLE_TABS, KNOWN_TAB)

    # region Cards
    def _build_contacts(self, width: int) -> List[Tuple[pygame.Surface, int]]:
        """The cards of the pilot's contacts that match the search: the connection, then what the Contacts mask showed."""
        from universe.society.people import player as player_module
        from universe.society.people.contact import profile_fields

        self._people = {}
        self._boxes = []
        query = self._query.strip().casefold()
        blocks: List[Tuple[pygame.Surface, int]] = []
        for contact in player_module.current_player.contacts:
            person = contact.person
            fields = [('Connection', contact.connection.value if contact.connection is not None else '')] \
                + profile_fields(person)
            if query and not any(query in value.casefold() for value in [person.get_full_name()]
                                 + [value for _, value in fields]):
                continue
            card, _ = self._render_card(person, person.seed, person.get_full_name(), fields, width, False)
            blocks.append((card, SECTION_GAP))
        if blocks:
            return blocks
        if query:
            return self._message(f'Nobody matches "{self._query.strip()}".', width)
        return self._message('You have no contacts.', width)

    def _build(self, width: int) -> List[Tuple[pygame.Surface, int]]:
        import game_environment as gem
        from universe.society.people import knowledge

        if self._tab == CONTACTS_TAB:
            return self._build_contacts(width)

        galaxy = gem.current_environment.galaxy
        settlements = [
            settlement
            for key in knowledge.current_knowledge.bodies
            if (system := galaxy.system_of_key(key)) is not None
            for settlement in system.settlements()
        ]
        self._people = {}
        self._boxes = []
        blocks: List[Tuple[pygame.Surface, int]] = []
        for seed, alterations in gem.current_environment.persons.items():
            person: Optional[Person] = next(
                (found for settlement in settlements if (found := settlement.person_with_seed(seed)) is not None), None)
            if person is not None:
                self._people[seed] = person
            if not self._matches(person, seed, alterations['first_met_at']):
                continue
            card, box = self._card(person, seed, alterations['first_met_at'], width)
            if box is not None:
                self._boxes.append((seed, len(blocks), box))
            blocks.append((card, SECTION_GAP))
        if blocks:
            return blocks
        if self._query.strip():
            return self._message(f'Nobody matches "{self._query.strip()}".', width)
        return self._message('You have not talked to anybody yet.', width)

    @staticmethod
    def _fields(person: Optional[Person], seed: int, first_met_at: Optional[str]) -> List[Tuple[str, str]]:
        """The (label, value) fields of a card: the person's, or the ID and the first meeting of one not found again."""
        if person is not None:
            return person.description_fields()
        return [('ID', f"{seed}."), ('First met at', "Not met yet" if first_met_at is None else first_met_at)]

    def _matches(self, person: Optional[Person], seed: int, first_met_at: Optional[str]) -> bool:
        """Whether a card is shown for the search: the query is in one of its field values, its name or its comment (the
        labels do not count)."""
        if person is not None:
            return person.matches_search(self._query)
        query = self._query.strip().casefold()
        if not query:
            return True
        return any(query in value.casefold() for _, value in self._fields(person, seed, first_met_at))

    @staticmethod
    def _comment_lines(text: str, width: int) -> List[str]:
        """The comment as lines that fit `width`: each of its own lines, wrapped (an empty line stays one line)."""
        font = body_font(FIELD_SIZE)
        return [line for paragraph in text.split('\n') for line in (MessageDialog.wrap(paragraph, font, width) or [''])]

    def _card(self, person: Optional[Person], seed: int, first_met_at: Optional[str],
              width: int) -> Tuple[pygame.Surface, Optional[pygame.Rect]]:
        """One person the pilot has talked to: see _render_card, with the comment box when the person could be found
        again."""
        name = person.get_full_name() if person is not None else 'Unknown person'
        return self._render_card(person, seed, name, self._fields(person, seed, first_met_at), width,
                                 person is not None)

    def _render_card(self, person: Optional[Person], seed: int, name: str, fields: List[Tuple[str, str]], width: int,
                     with_comment: bool) -> Tuple[pygame.Surface, Optional[pygame.Rect]]:
        """One person: the portrait on the left, the name and the fields beside it, and under both, across the whole
        card, the comment box (with `with_comment`). Returns the card and the box's rectangle inside it."""
        text_width = width - PORTRAIT_SIZE[0] - PORTRAIT_GAP

        name_surface = title_font(20).render(name, True, ACCENT)
        lines: List[pygame.Surface] = []
        for label, value in fields:
            lines += _ListDialog._field(label, value, text_width)
        fields_bottom = name_surface.get_height() + 8 + sum(line.get_height() + 2 for line in lines)
        row_bottom = max(PORTRAIT_SIZE[1], fields_bottom)

        box: Optional[pygame.Rect] = None
        text_height = row_bottom
        if with_comment and person is not None:
            font = body_font(FIELD_SIZE)
            comment_lines = self._comment_lines(person.comment, width - 2
                                                * COMMENT_PADDING) if person.comment else []
            rows = max(COMMENT_MIN_LINES, len(comment_lines))
            box = pygame.Rect(0, row_bottom + COMMENT_GAP, width, 2 * COMMENT_PADDING + rows * font.get_linesize())
            text_height = box.bottom

        card = pygame.Surface((width, max(PORTRAIT_SIZE[1], text_height)), pygame.SRCALPHA)
        portrait_rect = pygame.Rect(0, 0, *PORTRAIT_SIZE)
        if person is not None and person.icon is not None:
            card.blit(pygame.transform.smoothscale(person.icon, PORTRAIT_SIZE), portrait_rect)
        else:
            pygame.draw.rect(card, (16, 52, 56), portrait_rect)
        pygame.draw.rect(card, ACCENT, portrait_rect, 2)
        for corner, sx, sy in (((0, 0), 1, 1), ((portrait_rect.right - 1, 0), -1, 1),
                               ((0, portrait_rect.bottom - 1), 1, -1), ((portrait_rect.right - 1, portrait_rect.bottom
                                                                         - 1), -1, -1)):
            pygame.draw.line(card, ACCENT, corner, (corner[0] + 12 * sx, corner[1]), 4)
            pygame.draw.line(card, ACCENT, corner, (corner[0], corner[1] + 12 * sy), 4)

        x, y = PORTRAIT_SIZE[0] + PORTRAIT_GAP, 0
        card.blit(name_surface, (x, y))
        y += name_surface.get_height() + 8
        for line in lines:
            card.blit(line, (x, y))
            y += line.get_height() + 2

        if with_comment and person is not None and box is not None:
            self._draw_box(card, box, person, seed == self._focus)
        return card, box

    @staticmethod
    def _draw_box(card: pygame.Surface, box: pygame.Rect, person: Person, focused: bool) -> None:
        """The comment box: the comment, or the grey placeholder while nothing has been written."""
        font = body_font(FIELD_SIZE)
        pygame.draw.rect(card, COMMENT_FILL, box)
        pygame.draw.rect(card, ACCENT if focused else ACCENT_DIM, box, 2 if focused else 1)
        text_x, text_y = box.left + COMMENT_PADDING, box.top + COMMENT_PADDING
        if not person.comment:
            card.blit(font.render(COMMENT_PLACEHOLDER, True, COMMENT_PLACEHOLDER_COLOUR), (text_x, text_y))
            return
        lines = KnownPeopleDialog._comment_lines(person.comment, box.width - 2 * COMMENT_PADDING)
        for index, line in enumerate(lines):
            card.blit(font.render(line, True, TEXT_COLOR), (text_x, text_y + index * font.get_linesize()))
    # endregion

    # region Focus and typing
    def _box_at(self, position: Tuple[int, int]) -> Optional[int]:
        """The seed of the person whose comment box is at a mouse position (dialog coordinates), or None. A box scrolled
        out of the text area cannot be clicked."""
        if not self.text_rect.collidepoint(position):
            return None
        for seed, index, box in self._boxes:
            on_screen = box.move(self.text_rect.left, self.text_rect.top + self._blocks[index][1] - self.scroll)
            if on_screen.collidepoint(position):
                return seed
        return None

    def _set_focus(self, seed: Optional[int]) -> None:
        """Focuses the comment box of `seed` (None for none): the keys type into it. The text input is on only while
        a box or the search is focused."""
        if seed == self._focus:
            return
        self._focus = seed
        self._update_text_input()
        self._layout_text()

    def _set_search_focus(self, focused: bool) -> None:
        self._search_focused = focused
        self._update_text_input()

    def _update_text_input(self) -> None:
        if self._focus is not None or self._search_focused:
            pygame.key.start_text_input()
        else:
            pygame.key.stop_text_input()

    def _set_tab(self, tab: int) -> None:
        """Shows the people of another tab, from the top; a comment being typed is left."""
        if tab == self._tab:
            return
        self._set_focus(None)
        self._tab = tab
        self._tabs.selected = tab
        self.scroll = 0
        self._layout_text()

    def _change_query(self, query: str) -> None:
        """The search changed: the list is built again, from the top."""
        self._query = query
        self.scroll = 0
        self._layout_text()

    def _change_comment(self, text: str) -> None:
        if self._focus is None:
            return
        self._people[self._focus].set_comment(text)
        self._layout_text()
        if not any(seed == self._focus for seed, _, _ in self._boxes):
            self._set_focus(None)  # the card no longer matches the search: its box is gone, so is the typing
        self._reveal_focused_box()

    def _reveal_focused_box(self) -> None:
        """Scrolls just enough to show the focused comment box, where the typing goes: one scrolled away with the wheel
        or the scroll bar comes back when the player types. A box taller than the view shows its top."""
        for seed, index, box in self._boxes:
            if seed == self._focus:
                top = self._blocks[index][1] + box.top
                bottom = self._blocks[index][1] + box.bottom
                scroll = min(max(self.scroll, bottom - self.text_rect.height), top)
                self.scroll = max(0, min(self._max_scroll, scroll))
                break

    def handle_event(self, event: pygame.event.Event) -> Optional[DialogResult]:
        if self._search_focused:
            query = search_box.edit(self._query, event)
            if query is not None:
                self._change_query(query)
                return None
            if search_box.swallows(event):
                return None  # Enter and the space do not press the Close button while the search is typed in
        if self._focus is not None and event.type == pygame.TEXTINPUT:
            self._change_comment(self._people[self._focus].comment + event.text)
            return None
        if self._focus is not None and event.type == pygame.KEYDOWN and event.key in TYPING_KEYS:
            comment = self._people[self._focus].comment
            if event.key == pygame.K_BACKSPACE:
                self._change_comment(comment[:-1])
            elif event.key != pygame.K_SPACE:  # the space is typed as TEXTINPUT; here it only must not close the dialog
                self._change_comment(comment + '\n')
            return None
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            tab = self._tabs.tab_at(event.pos)
            if tab is not None:
                self._set_tab(tab)
                return None
            on_scroll_bar = self._max_scroll > 0 and self.scroll_bar.track.collidepoint(event.pos)
            if not on_scroll_bar:  # a press on the scroll bar keeps the focus: typing brings the box back into view
                if self._search_rect.collidepoint(event.pos):
                    self._set_focus(None)
                    self._set_search_focus(True)
                else:
                    self._set_search_focus(False)
                    self._set_focus(self._box_at(event.pos))
        result = super().handle_event(event)
        if result is not None:
            self._set_search_focus(False)
            self._set_focus(None)  # the text input stops with the dialog
        return result

    def draw(self, surface: pygame.Surface) -> None:
        super().draw(surface)
        self._draw_search(surface)
        self._tabs.draw(surface, body_font(FIELD_SIZE))

    @property
    def _search_rect(self) -> pygame.Rect:
        """The search box: at the right of the title, on its line."""
        top = self.MARGIN - 4 + (self._title_surface.get_height() - search_box.HEIGHT) // 2
        return pygame.Rect(self.WIDTH - self.MARGIN - SEARCH_WIDTH, top, SEARCH_WIDTH, search_box.HEIGHT)

    def _draw_search(self, surface: pygame.Surface) -> None:
        search_box.draw(surface, self._search_rect, self._query, self._search_focused)
    # endregion


SI_PREFIXES = ((1e15, 'P'), (1e12, 'T'), (1e9, 'G'), (1e6, 'M'), (1e3, 'k'), (1.0, ''))


def _si(value: float, unit: str) -> str:
    """A value with the SI prefix that keeps its number between 1 and 1000: '400 GWh', '1.5 TWh'."""
    for scale, prefix in SI_PREFIXES:
        if abs(value) >= scale:
            return f"{value / scale:.3g} {prefix}{unit}"
    return f"{value:.3g} {unit}"


class ShipSpecificationsDialog(_ListDialog):
    """The specifications of the pilot's ship: its kind (the name of its configuration), then the values that vary from
    one kind to another (see universe/artifacts/spaceships/configurations). Same results as KnownSystemsDialog."""

    def __init__(self, ship: Ship) -> None:
        self._ship: Ship = ship
        super().__init__('Ship specifications')

    def _build(self, width: int) -> List[Tuple[pygame.Surface, int]]:
        configuration = type(self._ship)
        hold = type(self._ship.cargo_hold)
        fields = [
            ('Energy capacity', _si(configuration.ENERGY_MAX, 'Wh')),
            ('Acceleration, forward and backward', f"{configuration.FORWARD_BACKWARD_ACC:g} m/s²"),
            ('Braking', f"{configuration.BRAKE_ACC:g} m/s²"),
            ('Cargo hold', f"{hold.CAPACITY} kg"),
            ('Air tanks cap', f"{hold.AIR_MAX:g} kg"),
            ('Water tank cap', f"{hold.WATER_MAX:g} kg"),
            ('Food box cap', f"{hold.FOOD_MAX:g} kg"),
            ('Sealing pack box cap', f"{hold.SEALING_PACK_MAX:g}"),
            ('Repair kit box cap', f"{hold.REPAIR_KIT_MAX:g}"),
            ('Heat shield', HEAT_SHIELD_OPTIONS[self._ship.heat_shield.value]),
        ]
        blocks: List[Tuple[pygame.Surface, int]] = [(title_font(22).render(configuration.NAME, True, ACCENT),
                                                     SECTION_GAP)]
        for label, value in fields:
            blocks += [(surface, 2) for surface in _ListDialog._field(label, value, width)]
        for installed, line in ((self._ship.has_scoop, 'Scoop installed'),
                                (self._ship.has_solar_panels, 'Solar panels installed')):
            if installed:
                blocks += [(surface, 2) for surface in _ListDialog._field('', line, width)]
        return blocks
