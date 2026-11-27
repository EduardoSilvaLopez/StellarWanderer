"""The pilot's contacts: the people they already know when the game starts. Asked after the identity dialog
(pilot_identity_dialog.py); the rules and the generation are in universe/society/people/contact.py.

A person made from scratch is shown at the left, with the connection to choose near the portrait; the contacts already
added are listed at the right."""

from __future__ import annotations
import random
from typing import List, Optional, Tuple
import pygame

from universe.society.people.contact import Connection, Contact, distribute_sympathy, draw_contact, is_allowed
from universe.society.people.contact import is_possible, profile_fields
from universe.society.people.pilot_identity import PilotIdentity
from .dialog import DialogResult
from .dialog_fonts import body_font
from .form_controls import ChoiceField, draw_box
from .message_dialog import ACCENT, ACCENT_DIM, BUTTON_FILL, BUTTON_FILL_HOVER, MessageDialog, TEXT_COLOR
from common.messages import Message

BACK, RANDOMIZE, ADD, FINISH = 0, 1, 2, 3  # the buttons, left to right
CONNECTIONS: Tuple[Connection, ...] = tuple(Connection)
LABEL_COLOR = (120, 175, 175)
PORTRAIT_SIZE = (128, 192)  # the portraits are 512 x 768
FIELD_SIZE = 18
FIELD_STEP = 25


class ContactsDialog(MessageDialog):
    """Shows one person at a time, from scratch: the portrait, the Connection to choose and what the pilot is told of
    them (Name to Role, in plain words). The contacts added so far are listed at the right: a click on one shows it, and
    Delete (the button, or the key) removes it.

    Back drops every contact and ends with ('back', None), for the first mask to open again with what the pilot wrote.
    Randomize draws another person; with a connection chosen, one that fits it (the combo offers the connections the
    pilot can still have, the rest dimmed, and choosing one brings a new person that fits it). Add keeps the person
    with the connection chosen; Finish ends: the sympathy pool is shared among the contacts (see distribute_sympathy),
    and the result is ('done', the list of Contact). ('exit', None) when the window is closed. Esc and a right-click do
    nothing."""

    WIDTH = 960
    HEIGHT = 730
    LIST_WIDTH = 340
    PANEL_GAP = 24
    COMBO_WIDTH = 300
    ROW_HEIGHT = 34
    VISIBLE_ROWS = 11

    def __init__(self, identity: PilotIdentity) -> None:
        super().__init__(Message(title='CONTACTS', text='', buttons=['Back', 'Randomize', 'Add', 'Finish']))
        self.identity: PilotIdentity = identity
        self.added: List[Contact] = []
        self.surname_roll: float = random.random()  # which progenitor, if any, the pilot's surname came from
        first: Optional[Contact] = draw_contact(identity, self.added)
        assert first is not None, "Anybody alive can be drawn"
        self.draft: Contact = first
        self.selected: Optional[int] = None  # the added contact shown, None while the draft is
        self.status: str = ''
        self.list_scroll: int = 0  # the rows scrolled out at the top of the list

        left, top = self.text_rect.left, self.text_rect.top
        self.list_x: int = self.text_rect.right - self.LIST_WIDTH
        self.details_x: int = left + PORTRAIT_SIZE[0] + 22  # the combo and the profile, beside the portrait
        self.portrait_rect = pygame.Rect(left, top, *PORTRAIT_SIZE)
        self.combo = ChoiceField(pygame.Rect(self.details_x, top + 26, self.COMBO_WIDTH, 36),
                                 [connection.value for connection in CONNECTIONS], 'Choose')
        self.fields_y: int = top + 84
        self.list_y: int = top + 30
        self.delete_rect = pygame.Rect(self.list_x, self.list_y + self.VISIBLE_ROWS * self.ROW_HEIGHT + 12,
                                       self.LIST_WIDTH, 36)
        self._mouse: Tuple[int, int] = (-1, -1)
        self._refresh()

    # region Layout
    @property
    def _button_width(self) -> int:
        """Four buttons share one row: Back, Randomize, Add and Finish."""
        return (self.WIDTH - 2 * self.MARGIN - 3 * self.BUTTON_GAP) // 4

    def _layout_buttons(self) -> List[pygame.Rect]:
        top = self.HEIGHT - self.MARGIN + 6 - self.BUTTON_HEIGHT
        return [pygame.Rect(self.MARGIN + index * (self._button_width + self.BUTTON_GAP), top, self._button_width,
                            self.BUTTON_HEIGHT) for index in range(4)]
    # endregion

    # region State
    @property
    def shown(self) -> Contact:
        """The contact on show: the one selected in the list, else the draft."""
        return self.draft if self.selected is None else self.added[self.selected]

    @property
    def can_add(self) -> bool:
        return self.selected is None and self.draft.connection is not None \
            and is_allowed(self.draft.connection, self.draft.person, self.identity, self.added)

    def _refresh(self) -> None:
        """The combo for the person on show: the connections they fit, and the chosen one. An added contact's is
        fixed."""
        shown = self.shown
        self.combo.locked = self.selected is not None
        self.combo.enabled = [is_possible(connection, self.identity, self.added) for connection in CONNECTIONS]
        self.combo.value = CONNECTIONS.index(shown.connection) if shown.connection is not None else None

    def _choose_connection(self, index: int) -> None:
        """A new person that fits the connection chosen, in place of the one on show."""
        connection = CONNECTIONS[index]
        contact = draw_contact(self.identity, self.added, connection)
        if contact is None:
            self.status = "Nobody fits that connection. Try again."
            return
        contact.choose(connection, self.identity.surname, self.surname_roll, self.added)
        self.draft, self.status = contact, ''
        self._refresh()

    def _randomize(self) -> None:
        """Another person, one that fits the connection chosen if there is one."""
        wanted = self.draft.connection
        contact = draw_contact(self.identity, self.added, wanted)
        if contact is None:
            self.status = "Nobody fits that connection. Try again, or choose another."
            return
        contact.choose(wanted, self.identity.surname, self.surname_roll, self.added)
        self.draft, self.selected, self.status = contact, None, ''
        self._refresh()

    def _add(self) -> None:
        if not self.can_add:
            self.status = "Choose a connection that fits the person first."
            return
        self.added.append(self.draft)
        next_draft = draw_contact(self.identity, self.added)
        assert next_draft is not None, "Anybody alive can be drawn"
        self.draft, self.status = next_draft, f"{self.added[-1].person.name} added."
        self._refresh()

    def _delete(self) -> None:
        if self.selected is None:
            return
        del self.added[self.selected]
        self.selected = None
        self.list_scroll = min(self.list_scroll, max(0, len(self.added) - self.VISIBLE_ROWS))
        self.status = 'Deleted.'
        self._refresh()

    def _select(self, index: int) -> None:
        self.selected = index
        self.status = ''
        self._refresh()
    # endregion

    # region Drawing
    def _row_rect(self, row: int) -> pygame.Rect:
        return pygame.Rect(self.list_x, self.list_y + row * self.ROW_HEIGHT, self.LIST_WIDTH, self.ROW_HEIGHT - 2)

    def _draw_content(self, surface: pygame.Surface) -> None:
        font = body_font(FIELD_SIZE)
        person = self.shown.person
        icon = person.icon
        if icon is not None:
            surface.blit(pygame.transform.smoothscale(icon, PORTRAIT_SIZE), self.portrait_rect)
        else:
            pygame.draw.rect(surface, BUTTON_FILL, self.portrait_rect)
        pygame.draw.rect(surface, ACCENT, self.portrait_rect, 2)

        surface.blit(font.render('Connection', True, LABEL_COLOR), (self.details_x, self.text_rect.top))
        self.combo.draw(surface, font, False)
        for index, (label, value) in enumerate(profile_fields(person)):
            y = self.fields_y + index * FIELD_STEP
            label_surface = font.render(label + ':', True, LABEL_COLOR)
            surface.blit(label_surface, (self.details_x, y))
            surface.blit(font.render(value, True, TEXT_COLOR), (self.details_x + label_surface.get_width() + 8, y))

        heading = f"Contacts ({len(self.added)})"
        surface.blit(font.render(heading, True, ACCENT), (self.list_x, self.text_rect.top))
        for row in range(self.VISIBLE_ROWS):
            index = self.list_scroll + row
            if index >= len(self.added):
                break
            contact = self.added[index]
            rect = self._row_rect(row)
            chosen = index == self.selected
            pygame.draw.rect(surface, BUTTON_FILL_HOVER if chosen else BUTTON_FILL, rect)
            pygame.draw.rect(surface, ACCENT if chosen else ACCENT_DIM, rect, 2 if chosen else 1)
            connection = font.render(contact.connection.value if contact.connection else '', True, LABEL_COLOR)
            surface.blit(connection, (rect.right - connection.get_width() - 8, rect.y + 6))
            name = f"{contact.person.name} {contact.person.surname}"
            surface.blit(font.render(name, True, TEXT_COLOR), (rect.x + 8, rect.y + 6))
        draw_box(surface, self.delete_rect, self.selected is not None and self.delete_rect.collidepoint(self._mouse))
        label = font.render('Delete', True, ACCENT if self.selected is not None else LABEL_COLOR)
        surface.blit(label, label.get_rect(center=self.delete_rect.center))
        if self.status:
            surface.blit(font.render(self.status, True, ACCENT), (self.text_rect.left, self.text_rect.bottom - 24))

    def _draw_buttons(self, surface: pygame.Surface) -> None:
        super()._draw_buttons(surface)
        if not self.can_add:  # Add waits for a person and a connection that fit
            shade = pygame.Surface(self.button_rects[ADD].size, pygame.SRCALPHA)
            shade.fill((0, 0, 0, 150))
            surface.blit(shade, self.button_rects[ADD])

    def draw(self, surface: pygame.Surface) -> None:
        super().draw(surface)
        self.combo.draw_list(surface, body_font(FIELD_SIZE))  # over everything else
    # endregion

    # region Events
    def _press(self, pos: Tuple[int, int]) -> bool:
        """A left press. True when the dialog takes it; False when it is on no control (a button may take it)."""
        if self.combo.is_open:  # a press on the list picks its choice; any other press only closes the list
            index = self.combo.option_at(pos)
            self.combo.is_open = False
            if index is not None and self.combo.enabled[index]:
                self._choose_connection(index)
            return True
        if self.combo.rect.collidepoint(pos):
            self.combo.toggle_list()
            return True
        if self.delete_rect.collidepoint(pos):
            self._delete()
            return True
        for row in range(self.VISIBLE_ROWS):
            if self._row_rect(row).collidepoint(pos) and self.list_scroll + row < len(self.added):
                self._select(self.list_scroll + row)
                return True
        return False

    def handle_event(self, event: pygame.event.Event) -> Optional[DialogResult]:
        """Mouse positions are in dialog coordinates. The buttons are the base dialog's."""
        if event.type == pygame.MOUSEMOTION:
            self._mouse = event.pos
        elif event.type == pygame.MOUSEWHEEL:
            if self._mouse[0] >= self.list_x:
                self.list_scroll = min(max(self.list_scroll - event.y, 0), max(0, len(self.added) - self.VISIBLE_ROWS))
            return None
        elif event.type == pygame.KEYDOWN and event.key == pygame.K_DELETE:
            self._delete()
            return None
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self._press(event.pos):
            return None

        result = super().handle_event(event)
        if result is not None and result[0] == 'close':
            if result[1] == BACK:
                return ('back', None)
            elif result[1] == RANDOMIZE:
                self._randomize()
            elif result[1] == ADD:
                self._add()
            elif result[1] == FINISH:
                distribute_sympathy(self.added)
                return ('done', list(self.added))
            return None  # Esc and right-click are no answer
        return result
    # endregion
