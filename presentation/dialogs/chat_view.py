"""The chat of the settlement screen (the Stroll option): the conversation tags on the left, the chat log in the middle
(see
universe/society/people/chat_log.py for what it holds). Both are lists in the rectangle `place` gives, with a scroll bar
beside them, scrolled with the wheel, Page Up and Page Down, and the scroll bar.

ChatView draws the lines as bubbles, one colour per speaker: the pilot's on the left, the person's on the right, in the
person's colour (chat_log.py, speaker_colour). A tag word is in the accent colour, and a click on it calls `on_tag` with
the tag, as if the pilot had said it (while `tags_active`). The replies are bubbles of the pilot's colour on the left,
under the lines, without numbers; choosing one calls `on_reply` with its index. The view follows the newest line, until
the player scrolls up.

ChatTags draws the tags in the order given, one row each, under a search box (see search_box.py) that shows only the
tags
containing its text; the box stays put while the rows scroll. A click on a tag calls `on_tag` with it, but only while
the
tags are `active` (a person is selected and no reply is open, see the settlement screen)."""

from __future__ import annotations
from typing import TYPE_CHECKING, Any, Callable, List, Optional, Sequence, Tuple
import pygame

from presentation import audio
from universe.society.people.chat_log import PLAYER, ChatLog, Word
from .dialog import is_cancel
from .dialog_fonts import FallbackFont, body_font
from .message_dialog import ACCENT, ACCENT_DIM, TEXT_COLOR
from .mission_board_dialog import DIM_COLOR, PAGE_KEYS, ROW_FILL, SCROLL_BAR_GAP, SCROLL_STEP
from .scroll_bar import ScrollBar
from . import search_box

if TYPE_CHECKING:
    from universe.society.people.person import Person

BODY_SIZE = 16
ROW_CACHE_LIMIT = 400  # the tag rows kept; the cache starts again when it is full
BUBBLE_PAD = 10
BUBBLE_GAP = 10
BUBBLE_MAX_FRACTION = 0.8  # the most a bubble takes, of the view's width
BUBBLE_FILL = (14, 24, 30, 230)
PLAYER_COLOUR = (236, 226, 190)
NPC_PALETTE = ((120, 200, 255), (255, 170, 110), (170, 235, 140), (230, 140, 220), (255, 226, 120), (140, 220, 220))
GLUED = '.,;:!?'  # a word starting with one of these sticks to the word before it: no space
SEARCH_GAP = 8  # between the tags' search box and the first row
NO_TAG_TEXT = 'No tag matches "{}".'

# A block of the list: (surface, y in the content, x in the text area, what a click on its parts does: a list of
# (rectangle inside the surface, payload)).
Block = Tuple[pygame.Surface, int, int, List[Tuple[pygame.Rect, Any]]]


def speaker_colour(person: Person) -> Tuple[int, int, int]:
    """The colour of a person in the chat: one of NPC_PALETTE, by the person's seed, so it stays the same."""
    return NPC_PALETTE[person.seed % len(NPC_PALETTE)]


def _line_width(words: Sequence[Word], font: pygame.font.Font) -> int:
    """The width of `words` on one line, with a space between them, except before a GLUED word."""
    if not words:
        return 0
    space = font.size(' ')[0]
    return sum(font.size(word)[0] for word, _ in words) + sum(
        space for word, _ in words[1:] if word[0] not in GLUED)


def _wrap_words(words: Sequence[Word], font: pygame.font.Font, width: int) -> List[List[Word]]:
    """The words in lines that fit `width`, greedily; a word longer than that stays whole."""
    space = font.size(' ')[0]
    lines: List[List[Word]] = []
    line: List[Word] = []
    used = 0
    for word in words:
        size = font.size(word[0])[0]
        gap = 0 if word[0][0] in GLUED else space
        if line and used + gap + size > width:
            lines.append(line)
            line, used = [], 0
        used += gap if line else 0
        line.append(word)
        used += size
    if line:
        lines.append(line)
    return lines


class _ScrolledList:
    """A list of blocks in `text_rect`, with the scroll bar beside it. A subclass says what a click on a block does
    (`_pressed`). `follow` keeps the view on the bottom: it is set again when the list is scrolled to the bottom."""

    def __init__(self) -> None:
        self.text_rect: pygame.Rect = pygame.Rect(0, 0, 0, 0)  # set by place
        self.scroll_bar: ScrollBar = ScrollBar(pygame.Rect(0, 0, ScrollBar.MIN_WIDTH, 0), ACCENT)
        self.scroll: int = 0
        self.content_height: int = 0
        self.follow: bool = True
        self._hits: List[Tuple[pygame.Rect, Any]] = []  # where the clickable blocks were last drawn, and their payload

    def place(self, rect: pygame.Rect) -> None:
        """Puts the blocks in `rect`, and the scroll bar SCROLL_BAR_GAP to its right: the rect leaves room for it."""
        self.text_rect = rect
        self.scroll_bar.track = pygame.Rect(rect.right + SCROLL_BAR_GAP, rect.top, ScrollBar.MIN_WIDTH, rect.height)

    def _max_scroll(self) -> int:
        return max(0, self.content_height - self.text_rect.height)

    def _scroll_to(self, value: int) -> None:
        self.scroll = max(0, min(self._max_scroll(), value))
        self.follow = self.scroll >= self._max_scroll()

    def _paint(self, surface: pygame.Surface, blocks: List[Block]) -> None:
        """Draws `blocks` in the text rectangle, clipped to it, from the bottom while following, and the scroll bar."""
        self.content_height = max((y + block.get_height() for block, y, _, _ in blocks), default=0)
        self.scroll = self._max_scroll() if self.follow else min(self.scroll, self._max_scroll())
        self._hits = []
        previous_clip = surface.get_clip()
        surface.set_clip(self.text_rect)
        for block, y, x, hits in blocks:
            top = self.text_rect.top + y - self.scroll
            left = self.text_rect.left + x
            if top + block.get_height() >= self.text_rect.top and top <= self.text_rect.bottom:
                surface.blit(block, (left, top))
            self._hits += [(rect.move(left, top), payload) for rect, payload in hits]
        surface.set_clip(previous_clip)
        self.scroll_bar.draw(surface, self.scroll, self._max_scroll(), self.text_rect.height)

    def _pressed(self, payload: Any) -> bool:
        """What a click on a block with `payload` does. True if it was used."""
        return False

    def handle_event(self, event: pygame.event.Event) -> bool:
        moved = self.scroll_bar.handle_event(event, self.scroll, self._max_scroll(), self.text_rect.height)
        if moved is not None:
            self._scroll_to(moved)
            return True
        if event.type == pygame.MOUSEWHEEL:
            self._scroll_to(self.scroll - event.y * SCROLL_STEP)
            return True
        if event.type == pygame.KEYDOWN and event.key in PAGE_KEYS:
            self._scroll_to(self.scroll + PAGE_KEYS[event.key] * self.text_rect.height)
            return True
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self.text_rect.collidepoint(event.pos):
            for rect, payload in self._hits:
                if rect.collidepoint(event.pos):
                    return self._pressed(payload)
        return False


class ChatView(_ScrolledList):
    """The lines of a ChatLog as bubbles, and its open replies under them."""

    def __init__(self, on_reply: Callable[[int], None], on_tag: Callable[[str], None]) -> None:
        super().__init__()
        self.on_reply: Callable[[int], None] = on_reply
        self.on_tag: Callable[[str], None] = on_tag
        self.tags_active: bool = False  # set by draw: a click on a tag in a line starts a conversation

    def _bubble(self, paragraphs: Sequence[Sequence[Word]], colour: Tuple[int, int, int], width: int,
                border: int = 1) -> Tuple[pygame.Surface, List[Tuple[pygame.Rect, Any]]]:
        """A bubble of `paragraphs` in `colour`, at most BUBBLE_MAX_FRACTION of `width` wide: the words of a tag in the
        accent colour, the others in `colour`. A blank line separates two paragraphs. Also returns the rectangle of each
        tag word, with its ('tag', tag) payload."""
        font = body_font(BODY_SIZE)
        inner = int(width * BUBBLE_MAX_FRACTION) - 2 * BUBBLE_PAD
        lines: List[List[Word]] = []
        for index, paragraph in enumerate(paragraphs):
            if index:
                lines.append([])
            lines += _wrap_words(paragraph, font, inner)
        text_width = max((_line_width(line, font) for line in lines), default=0)
        bubble = pygame.Surface((text_width + 2 * BUBBLE_PAD, len(lines) * font.get_linesize() + 2 * BUBBLE_PAD),
                                pygame.SRCALPHA)
        bubble.fill(BUBBLE_FILL)
        pygame.draw.rect(bubble, colour, bubble.get_rect(), border)
        hits: List[Tuple[pygame.Rect, Any]] = []
        y = BUBBLE_PAD
        for line in lines:
            x = BUBBLE_PAD
            for index, (word, tag) in enumerate(line):
                if index and word[0] not in GLUED:
                    x += font.size(' ')[0]
                rendered = font.render(word, True, ACCENT if tag else colour)
                bubble.blit(rendered, (x, y))
                if tag:
                    hits.append((pygame.Rect(x, y, rendered.get_width(), font.get_linesize()), ('tag', tag)))
                x += rendered.get_width()
            y += font.get_linesize()
        return bubble, hits

    def _reply(self, label: str, width: int, focused: bool) -> pygame.Surface:
        """An open reply, a bubble in the pilot's colour; a focused one has an inner ring."""
        words = [(word, None) for word in label.split()]
        bubble, _ = self._bubble([words], PLAYER_COLOUR, width, border=2 if focused else 1)
        if focused:
            pygame.draw.rect(bubble, ACCENT, bubble.get_rect().inflate(-8, -8), 1)
        return bubble

    def draw(self, surface: pygame.Surface, log: Optional[ChatLog], focus: Optional[int] = None,
             tags_active: bool = False) -> None:
        """The log's lines and its open replies; `focus` is the index of the reply the keyboard is on, if any.
        `tags_active` is whether a click on a tag in a line starts a conversation (see ChatTags.active)."""
        self.tags_active = tags_active
        blocks: List[Block] = []
        width = self.text_rect.width
        y = 0
        if log is not None:
            colour = speaker_colour(log.person)
            for line in log.lines:
                if line.speaker == PLAYER:
                    bubble, hits = self._bubble(line.paragraphs, PLAYER_COLOUR, width)
                    x = 0
                else:
                    bubble, hits = self._bubble(line.paragraphs, colour, width)
                    x = width - bubble.get_width()
                blocks.append((bubble, y, x, hits))
                y += bubble.get_height() + BUBBLE_GAP
            for index, label in enumerate(log.replies or []):
                bubble = self._reply(label, width, focus == index)
                blocks.append((bubble, y, 0, [(bubble.get_rect(), ('reply', index))]))
                y += bubble.get_height() + BUBBLE_GAP
        self._paint(surface, blocks)

    def _pressed(self, payload: Any) -> bool:
        kind, value = payload
        if kind == 'tag':
            if not self.tags_active:
                return False
            audio.play('ui_click')
            self.on_tag(value)
            return True
        audio.play('ui_click')
        self.on_reply(value)
        return True


def draw_pin_icon(surface: pygame.Surface, box: pygame.Rect, colour: Tuple[int, int, int], unpin: bool) -> None:
    """A push-pin in `box`: outlined to pin, filled with a slash through it to unpin (the button's action)."""
    def at(x: float, y: float) -> Tuple[int, int]:
        return (round(box.left + x * box.width), round(box.top + y * box.height))

    head, tip = (0.62, 0.38), (0.22, 0.78)  # the pin leans: its head up and right, its needle down and left
    axis = (-0.7071, 0.7071)
    normal = (0.7071, 0.7071)

    def along(distance: float, across: float) -> Tuple[int, int]:
        return at(head[0] + axis[0] * distance + normal[0] * across,
                  head[1] + axis[1] * distance + normal[1] * across)

    collar = [along(0.18, 0.12), along(0.26, 0.2), along(0.26, -0.2), along(0.18, -0.12)]
    needle = [along(0.26, 0.0), at(*tip)]
    width = 0 if unpin else 1
    pygame.draw.polygon(surface, colour, collar, width)
    pygame.draw.line(surface, colour, needle[0], needle[1], 2)
    pygame.draw.circle(surface, colour, at(*head), max(2, round(0.19 * box.width)), width)
    if unpin:
        pygame.draw.line(surface, colour, at(0.05, 0.95), at(0.95, 0.05), 2)


class ChatTags(_ScrolledList):
    """The conversation tags, in the order given, one row each, with a pin button on the right. Only while
    `active` does a click on the row start a conversation; a right-click on the row asks to delete it (`on_delete`).
    The search box at the top of the panel filters them (see `matches`)."""

    def __init__(self, on_tag: Callable[[str], None], on_delete: Callable[[str], None],
                 on_pin: Callable[[str], None]) -> None:
        super().__init__()
        self.on_tag: Callable[[str], None] = on_tag
        self.on_delete: Callable[[str], None] = on_delete
        self.on_pin: Callable[[str], None] = on_pin
        self.follow = False  # the rows start at the top, unlike the chat, which starts at its last line
        self.active: bool = False
        self.query: str = ''  # what the search box holds
        self._rows: dict[Tuple[Any, ...], Tuple[pygame.Surface, pygame.Rect]] = {}  # by what a row shows
        self.search_focused: bool = False  # whether the typed text goes into the search box
        self.search_rect: pygame.Rect = pygame.Rect(0, 0, 0, 0)  # set by place

    def place(self, rect: pygame.Rect) -> None:
        """Puts the search box at the top of `rect`, and the rows below it, with the scroll bar beside them."""
        self.search_rect = pygame.Rect(rect.left, rect.top, rect.width, search_box.HEIGHT)
        super().place(pygame.Rect(rect.left, self.search_rect.bottom + SEARCH_GAP, rect.width,
                                  rect.bottom - self.search_rect.bottom - SEARCH_GAP))

    def matches(self, tags: Sequence[str]) -> List[str]:
        """The tags that contain the search text, ignoring case, in their order: all of them while the box is empty."""
        query = self.query.strip().casefold()
        return [tag for tag in tags if query in tag.casefold()]

    def set_search_focus(self, focused: bool) -> None:
        """Focuses the search box (the typed text goes into it) or lets go of it. The text input is on only while
        focused."""
        if focused == self.search_focused:
            return
        self.search_focused = focused
        if focused:
            pygame.key.start_text_input()
        else:
            pygame.key.stop_text_input()

    def search_event(self, event: pygame.event.Event) -> bool:
        """The search box's events: a click on it focuses it, and a click elsewhere, or Esc, lets go of it. While it is
        focused, the typed text edits the search and Enter and the space do not press anything: True when the event was
        used so. Other events, and a click on a row, go on to the rows (False)."""
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            inside = self.search_rect.collidepoint(event.pos)
            self.set_search_focus(inside)
            return inside
        if not self.search_focused:
            return False
        if is_cancel(event):
            self.set_search_focus(False)
            return False
        query = search_box.edit(self.query, event)
        if query is not None:
            self.query = query
            self.scroll = 0
            return True
        return search_box.swallows(event)

    def draw(self, surface: pygame.Surface, tags: Sequence[str], active: bool, pinned: Sequence[str],
             focus: Optional[int] = None) -> None:
        """The search box, then the rows of `tags` (those in `pinned` with the filled pin); `focus` is the index of the row the
        keyboard is on, if any."""
        self.active = active
        search_box.draw(surface, self.search_rect, self.query, self.search_focused)
        font = body_font(BODY_SIZE)
        row_height = font.get_linesize() + 2 * BUBBLE_PAD
        width = self.text_rect.width
        blocks: List[Block] = []
        y = 0
        for index, tag in enumerate(tags):
            look = (tag, width, row_height, focus == index, tag in pinned, active)
            made = self._rows.get(look)
            if made is None:
                if len(self._rows) >= ROW_CACHE_LIMIT:
                    self._rows.clear()
                made = self._rows[look] = self._row(font, *look)
            row, button = made
            hits = [(button, ('pin', tag)), (row.get_rect(), ('tag', tag))]  # the button first: it is inside the row
            blocks.append((row, y, 0, hits))
            y += row_height + BUBBLE_GAP
        if not tags and self.query.strip():
            previous_clip = surface.get_clip()
            surface.set_clip(self.text_rect)
            surface.blit(body_font(BODY_SIZE).render(NO_TAG_TEXT.format(self.query.strip()), True, DIM_COLOR),
                         self.text_rect.topleft)
            surface.set_clip(previous_clip)
        self._paint(surface, blocks)

    @staticmethod
    def _row(font: FallbackFont, tag: str, width: int, row_height: int, focused: bool, is_pinned: bool,
             active: bool) -> Tuple[pygame.Surface, pygame.Rect]:
        """A tag's row, and where its pin button is in it."""
        row = pygame.Surface((width, row_height), pygame.SRCALPHA)
        row.fill(ROW_FILL)
        pygame.draw.rect(row, ACCENT if focused else ACCENT_DIM, row.get_rect(), 2 if focused else 1)
        side = row_height - 2 * BUBBLE_PAD
        button = pygame.Rect(width - BUBBLE_PAD - side, BUBBLE_PAD, side, side)
        caption = font.render(tag, True, TEXT_COLOR if active else DIM_COLOR)
        caption_room = button.left - 2 * BUBBLE_PAD  # a long tag is cut short before the button
        row.blit(caption, (BUBBLE_PAD, row_height // 2 - caption.get_height() // 2),
                 area=pygame.Rect(0, 0, caption_room, caption.get_height()))
        row.fill(ROW_FILL, button)
        pygame.draw.rect(row, ACCENT_DIM, button, 1)
        draw_pin_icon(row, button.inflate(-4, -4), ACCENT if is_pinned else TEXT_COLOR, is_pinned)
        return row, button

    def _pressed(self, payload: Any) -> bool:
        if payload[0] == 'pin':
            audio.play('ui_click')
            self.on_pin(payload[1])
            return True
        if not self.active:
            return False
        audio.play('ui_click')
        self.on_tag(payload[1])
        return True

    def handle_event(self, event: pygame.event.Event) -> bool:
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 3 and self.text_rect.collidepoint(event.pos):
            for rect, payload in self._hits:
                if rect.collidepoint(event.pos):
                    if payload[0] == 'tag':
                        self.on_delete(payload[1])
                    return True
        return super().handle_event(event)
