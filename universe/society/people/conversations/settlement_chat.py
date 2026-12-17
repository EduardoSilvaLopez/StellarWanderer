"""A conversation of the settlement's chat (the Stroll option of the settlement screen): started by a conversation tag,
with the person selected in the list. It writes into the chat's log (chat_log.py), never into a dialog window.

The texts are written with `say` (the person's line, whose expressions that are tags of `reactions` make new tags) and
the replies with `offer` (the callback gets the index of the reply the player chose). The conversation dies out
when it offers nothing more: the player then starts the next one from a tag, in the same log. `start` says the tag
as the pilot's line, then the answer (for the presentation tag, the pilot's line is Player.present_yourself).
Flags can be written to mark important events of the conversation.

Note for Claude: before writing or reworking a `talk_*` method here, read common/design/settlement_chat_method_howto.md
(the rules, the pattern to follow and how to test). Do not read it for any other task.
"""

from __future__ import annotations
from typing import TYPE_CHECKING
import random
from datetime import date, datetime, timedelta
from typing import Callable, List, Optional, Tuple

import logging
from universe.society.people.chat_log import NPC, PLAYER, ChatLog, parse_marks
from universe.society.people.conversation import Conversation
from universe.society.people.person import Ethnicity, Person
from universe.structure import seeds
from universe.society.people import role as roles
from universe.society.people.role import Role
from universe.society.people.player import Player
from universe.society.politics import political_entity
from universe.society.people import promotion
from universe.artifacts.spaceships.configurations.tws_miner import TwsMiner
from universe.artifacts.spaceships.configurations.tws_shabby_miner import ShabbyTwsMiner
from universe.artifacts.spaceships.configurations.tws_versatile import TwsVersatile
from universe.artifacts.spaceships.configurations.tws_hauler import TwsHauler
from universe.artifacts.settlements.focus_weights import FocusReason
from universe.artifacts.settlements.portal_base import PortalBase
from universe.bodies.rocky_world import RockyWorld
from universe.artifacts.settlements.settlement import Settlement, SettlementFocus
from universe.society.prices import at_date

# A political text: its three tones, in the order -1, 0, 1.
PoliticalTexts = tuple[str, str, str]
# The text of a topic for one tone: one text, or a tuple of alternatives of which one is picked at random.
PoliticalText = str | tuple[str, ...]
# A topic: its relevance score, a short line per tone for the low-sociability replies, and a text per tone.
PoliticalTopics = dict[str, tuple[float, PoliticalTexts, tuple[PoliticalText, PoliticalText, PoliticalText]]]

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from universe.artifacts.settlements.settlement import Settlement

# Flags of the Those-Who-Share standing, each followed by the seed of the system (see ore_mine._sells_for_credits).
SOLD_FLAG = "sold mine codes"
RATTED_FLAG = "ratted ore smugglers"
RAT_REPUTATION = 500.0  # what the pilot gains for denouncing the smugglers
GIVE_AWAY_REPUTATION_SHARE = 0.8  # of a mine's reputational cost, what the pilot gains for each mine given away
OWNER_FLAG = "owner of the ship"  # a flag of the pilot (Player.flags) once the ship is bought from the Ringmaster
NOOBIE_UNTIL = datetime(year=700, month=4, day=1)  # from then on the pilot is no longer new: nobody calls them noobie
# The chiefs of a settlement: who hears the traitor's story, takes the mines and sells the ship (the traitor's path).
SETTLEMENT_CHIEFS: Tuple[Role, ...] = (roles.RINGMASTER, roles.MAJOR, roles.CHIEF_COMMANDER, roles.COORDINATOR)

def pretty_date(dt: datetime) -> str:
    ordinal: str = ''
    if 11 <= dt.day <= 13:
        ordinal = f"{dt.day}th"
    else:
        match dt.day % 10:
            case 1:
                ordinal = f"{dt.day}st"
            case 2:
                ordinal = f"{dt.day}nd"
            case 3:
                ordinal = f"{dt.day}rd"
            case _:
                ordinal = f"{dt.day}th"

    return f"{dt.strftime('%B')} {ordinal}"

def founding_when(founded: datetime, now: datetime) -> str:
    """How long ago a settlement was founded, as a talk says it: 'this year', 'last year', 'two years ago'... up to four
    years, and the year itself from five years on."""
    years: int = now.year - founded.year
    words: dict[int, str] = {0: 'this year', 1: 'last year', 2: 'two years ago', 3: 'three years ago',
                             4: 'four years ago'}
    return words.get(years, str(founded.year))

def portal_arrival(place: Settlement) -> datetime:
    """When the Portal of the place's system came, which is when the portal base was founded: the day that every
    settlement of the system celebrates as the star's ('Happy star')."""
    arrival: datetime | None = place.stellar_system.founded_at
    assert arrival is not None  # a settlement only exists in a system with a history, which founds it
    return arrival

class SettlementChat(Conversation):
    def __init__(self, place: Settlement, player: Player, interlocutor: Person, log: ChatLog, tag: str) -> None:
        super().__init__(player, interlocutor)
        self.place: Settlement = place
        self.log: ChatLog = log  # the chat of the settlement screen: the texts go there
        self.tag: str = tag  # the conversation tag that started this conversation
        self.reactions: dict[str, Callable[[], str]] = {}  # by main tag
        self.spellings: dict[str, str] = {}  # every spelling of a tag, main or alternative, to its main tag
        self.index_reactions()
        self.flags = interlocutor.interactions.setdefault(self.date_time.replace(microsecond=0), [])
        self.remember()

    def start(self) -> None:
        """The tag is said by the pilot first, as a line of the chat, then the person answers it. The presentation tag
        is the exception: the pilot says what Player.present_yourself gives, not the tag."""
        has_met_before: bool = any("Presented himself." in lines for lines in self.interlocutor.interactions.values())
        is_presentation: bool = self.tag == Player.PRESENTATION_TAG

        pilot_line = \
            self.player.present_yourself_first_time() if is_presentation and not has_met_before \
            else self.player.present_yourself_further_times(self.interlocutor) if is_presentation \
            else self.tag
        self.log.add(PLAYER, [[(word, None) for word in pilot_line.split()]])
        reaction: Optional[Callable[[], str]] = next(
            (talk for tag, talk in self.reactions.items() if tag.lower() == self.tag.lower()), None
        )
        self.say(reaction if reaction is not None else self.talk_unknown_tag)

    def remember(self) -> None:
        """Writes the interaction into the person's record now, not only when the conversation closes, so a save made
        while the chat is open keeps it."""
        self.interlocutor.last_communication_at = self.date_time
        self.interlocutor.record()

    def say(self, generator: Callable[[], str]) -> None:
        """The person says `text` in the chat. The expressions of `text` that are tags of the reactions become the
        pilot's conversation tags, from now on. Time passes."""
        import game_environment as gem
        gem.current_environment.clock.advance(60)

        text: str = generator()
        words, tags = parse_marks(text, self.spellings)
        self.player.conversation_tags.update(tags)
        self.log.add(NPC, words)
        self.remember()

    def offer(self, labels: List[str], then: Optional[Callable[[int], object]] = None) -> None:
        """Offers the player `labels` as replies. Choosing one calls `then` with its index; with no labels, the
        conversation has nothing more to say."""
        self.log.offer(labels, then)

# region Presentation
    def index_reactions(self) -> None:
        """Each key of reactions_index is a main tag, followed by its alternative spellings, comma-separated: the first
        is the tag the pilot gets and the reaction is keyed by, the others also give it."""
        for key, talk in self.reactions_index().items():
            main, *alternatives = [spelled.strip() for spelled in key.split(',')]
            for spelled in [main, *alternatives]:
                if spelled in self.spellings:
                    raise ValueError(f"The tag spelling '{spelled}' belongs to two reactions.")
                self.spellings[spelled] = main
            self.reactions[main] = talk

    def reactions_index(self) -> dict[str, Callable[[], str]]:
        return {
            Player.PRESENTATION_TAG: self.talk_present_yourself,
            'asteroid, asteroids': self.talk_asteroid,
            'base': self.talk_base,
            'belt': self.talk_belt,
            'builder, builders': self.talk_builder,
            'bureaucrat, bureaucrats': self.talk_bureaucrat,
            'communication officer, communication officers': self.talk_communication_officer,
            'captain': self.talk_protection,
            'coordinator': self.talk_coordinator,
            'credits': self.talk_credits,
            'credits for the ship': self.traitor_credits_for_the_ship,
            'custodian thirds': self.talk_custodian_thirds,
            'dockmaster': self.talk_dockmaster,
            'Earthean Armed Forces, EAF': self.talk_eaf,
            'engineer': self.talk_engineer,
            'family, families': self.talk_family,
            'farmer, farmers': self.talk_farmer,
            'Founders, Founder': self.talk_founders,
            'give away the mine codes': self.talk_give_away_the_mine_codes,
            'gunner': self.talk_gunner,
            'Happy birthday, birthday': self.talk_happy_birthday,
            'Happy founding, founded': self.talk_happy_founding,
            'Happy star': self.talk_happy_star,
            'Happy new year': self.talk_happy_new_year,
            'hobby': self.talk_hobby,
            'janitor': self.talk_janitor,
            'job': self.talk_job,
            'komisar': self.talk_komisar,
            'life': self.talk_life,
            'lieutenant, lieutenants': self.talk_protection,
            'major': self.talk_major,
            'noobie': self.talk_noobie,
            'outpost': self.talk_outpost,
            'Paladin Xi': self.talk_paladin_xi,
            'PGMs': self.talk_pgms,
            'portal, portals': self.talk_portal,
            'researcher': self.talk_researcher,
            'ringmaster': self.talk_ringmaster,
            'Reeturn': self.talk_riturn,
            'security': self.talk_protection,
            'Sikh': self.talk_sikh,
            'smith': self.talk_smith,
            'space': self.talk_space,
            'stevedore': self.talk_stevedore,
            'Surnemals': self.talk_surnemals,
            'teacher': self.talk_teacher,
            'the network': self.talk_the_network,
            'The Shining Throne, Shining Throne, TST': self.talk_the_shining_throne,
            'Those-Who-Share, TWS': self.talk_those_who_share,
            'news, tiding, tidings': self.talk_tidings,
            'United Diversity, UniDiv': self.talk_united_diversity,
        }

    def talk_present_yourself(self) -> str:
        # On January 1st the person greets the pilot first, once a year; the greeting makes the tag 'Happy new year'.
        # The shy (sociability under 10) do not.
        now: datetime = self.date_time
        new_year_key: str = f"Happy new year {now.year}"
        greeting: str = ""
        if ((now.month, now.day) == (1, 1)
                and self.interlocutor.sociability100 >= 10
                and self.interlocutor.sympathy100 >= 20
                and not any(new_year_key in lines for lines in self.interlocutor.interactions.values())):
            self.flags.append(new_year_key)
            greeting = "Happy new year! "

        if not any("Presented himself." in lines for lines in self.interlocutor.interactions.values()):
            self.interlocutor.adjust_sympathy(1)
            self.flags.append("Presented himself.")
            return greeting + self.talk_present_yourself_first_time() + self.promotion_effects()
        return greeting + self.talk_present_yourself_further_times() + self.promotion_effects()

    def talk_present_yourself_first_time(self) -> str:
        # Short names to make the rest more legible
        title: str = self.interlocutor.get_title()
        role: str = self.interlocutor.role.name
        first: str = self.interlocutor.name
        last: str = self.interlocutor.surname
        rep: float = self.interlocutor.reputation
        loy: float = self.interlocutor.loyalty100
        emp: float = self.interlocutor.empathy100
        soc: float = self.interlocutor.sociability100
        sym: float = self.interlocutor.sympathy100
        you: str = self.interlocutor.address(self.player, to_player=True)  # how the person calls the pilot

        # Apolitical conversation: Loyalty is irrelevant, save the self presentation.
        # Player in situation of weakness (begs for attention): Empathy relevant.
        # Sociability always relevant, makes the reply less or more verbose.
        # Sympathy always relevant, rejection or approval of the player.
        is_grandiose = rep * (loy - emp) > 2500
        self_present: str = " ".join(x for x in \
            [
            title if is_grandiose or loy > 80 else None,
            role if is_grandiose or loy > 50 or emp > 50 else None,
            first,
            last if is_grandiose and emp < 50 else None,
            ] \
            if x is not None
        )
        is_initial: bool = self.place.stellar_system.is_initial
        if not is_initial:
            if sym < 20:
                return random.choice(self.unfriendly_rejections(soc))
            if sym < 80:
                if emp < 20:
                    if soc < 20:
                        return "Hello."
                    if soc < 80:
                        return "Hello, pilot. Nothing has killed you yet? <wicked smile>"
                    return (
                        f"{you}. We will see how much you last. Space is hard. I hope it's not me who has to retrieve"
                        " your body."
                    )
                if emp < 80:
                    if soc < 20:
                        return "A pilot. Hi."
                    if soc < 80:
                        return f"Hello, {you}, I am {self_present}. How are you?"
                    return (
                        f"{you}. Welcome. How are things going? Remember to take care about your ship, ok?"
                        " I don't want to have to retrieve you from the wreck."
                    )
                if soc < 20:
                    return f"Ah... yeah. Cool. Name's {first}. {role.capitalize()}. You ok?"
                if soc < 80:
                    return (
                        f"Hello, {you}, I am {self_present}. How are you? How has space treated you lately?"
                    )
                return (
                    f"Hello, {you}. How are you? How's life going? What have you been doing?"
                    " Have you heard any news? Let us sit and chat. Do you want a coffee? I need a coffee!"
                )
            # High sym
            if emp < 20:
                if soc < 20:
                    return "<Smirks, makes a salutation gesture>"
                if soc < 80:
                    return (
                        f"The great {you}. How can I do for you, your Highness?"
                    )
                return (
                    f"If it is not the great {you}! To what do we owe this visit?"
                    " I thought you had already appeared crushed inside a wreck somewhere."
                )
            if emp < 80:
                if soc < 20:
                    return "You. Welcome. <warm, shy smile>"
                if soc < 80:
                    return (
                        f"{you}. Hello, friend, I am {self_present}. Tell us everything, how are you doing?"
                    )
                return (
                    f"Nice to meet you, {you}! I have heard good things about you. How are you doing?"
                    f" Do you want a coffee? Something... stronger? I am {self_present}, by the way."
                )
            if soc < 20:
                return "<Bright, wide smile and nod>"
            if soc < 80:
                return (
                    f"{you}, hello there, friend! I heard good things about you. Do you need something, how can we"
                    f" help you? Oh, I am {self_present}, by the way."
                )
            return (
                f"Nice to meet you, {you}! How are you doing? I am {self_present}."
                "\n\nI have heard about you. Good things! Do you want a coffee? Or maybe something... stronger?"
                " Something to smoke?"
                "\n\nHow is space treating you? Have you seen Kaiselin? Tell me!"
            )

        is_noobie: bool = self.date_time < NOOBIE_UNTIL
        noobie_or_not: str = 'The noobie' if is_noobie else you  # always at the start of a sentence
        if emp < 20:
            if soc < 20:
                if sym < 20:
                    return "Leave me alone."
                elif sym < 80:
                    return "I know."
                else:
                    return "I know. Not so fond about living, are you?"
            elif soc < 80:
                if sym < 20:
                    return "You. What do you want?"
                elif sym < 80:
                    return f"{noobie_or_not}. We will see how much you last."
                else:
                    return (
                        f"I know, Paladin Xi's last discovery. {noobie_or_not}, eager to die in space..."
                        "Miner's job is hard. You will see <smiles a wicked smile>."
                    )
            else:  # noqa: PLR5501
                if sym < 20:
                    return "You. What do you want? Don't you think you have done enough?"
                elif sym < 80:
                    return (
                        f"Yeah, I know. {noobie_or_not}. We will see how much you last. Space is hard."
                        + (" Paladin Xi wants to rush things, wants everybody on board. He has killed already some."
                           if is_initial else "")
                        + " People like you."
                    )
                else:
                    return (
                        f"I know, Paladin Xi's last discovery. {noobie_or_not}, eager to die here..."
                        " Space is hard. You will see <smiles a wicked smile>."
                        "\n\nYou should not move away from orbit. Moon and planet. Ore and rocks. Don't be stupid."
                    )
        elif emp < 80:
            if soc < 20:
                if sym < 20:
                    return "Leave me alone, Pilot. You've done enough."
                elif sym < 80:
                    return "I know. Ehm... hi."
                else:
                    return "Heard about you. We're cool."
            elif soc < 80:
                if sym < 20:
                    return "You. Look, I don't want problems, ok? Just leave me alone. You've done enough."
                elif sym < 80:
                    return f"Hello, Pilot, I am {self_present}. How are you? How's life going?"
                else:
                    if self.place.size <= 6:
                        return (
                            f"Nice to meet you, {you}! How are you doing? How is space being to you?"
                            f"\n\nMe, I prefer to remain between the outpost and the portal base. Less risky, you know?"
                            f" And people are nice here."
                            )
                    return (
                            f"Nice to meet you, {you}! How are you doing? How is space being to you?"
                            f"\n\nMe, I prefer to remain here. Less risky, you know?"
                            f" And people are nice in my quarter."
                        )
            else:  # noqa: PLR5501 - High soc
                if sym < 20:
                    return (
                        "Oh, no, don't approach me, ok? I don't want troubles and you have done enough,"
                        " just leave me alone. You should think about your life."
                    )
                elif sym < 80:
                    return (
                        f"So here we have you, Paladin Xi's last discovery."
                        f"{' He wants everybody on space.' if is_initial else ''}"
                        " Take care. It is unforgiving. No beacon signal can save you if you are too far away,"
                        " drifting between planets. Noobies get killed."
                    )
                else:
                    return (
                        f"Nice to meet you, {you}! How are you doing?"
                        " Be careful in space. It is hard. You can get yourself killed. Avoid the asteroid belts."
                        "\n\nBut if you build yourself a good basis of mines and then do some science work on rocks,"
                        " everything will be ok. Safe way to build up some reputation and then back home, yes?"
                        "\n\nLife's too precious to lose it so soon."
                    )
        else:  # noqa: PLR5501 - High emp
            if soc < 20:
                if sym < 20:
                    return "<Looks sadly at you, says nothing>"
                elif sym < 80:
                    return f"Ah... yeah. Cool. Name's {first}. {role.capitalize()}."
                else:
                    return "Oh, you! Cool. <shy smile>"
            elif soc < 80:
                if sym < 20:
                    return (
                        "Yes, I know who you are. And I know what you have done. Look... space is hard. I know."
                        " But... no. Just leave me alone, ok? Sorry."
                    )
                elif sym < 80:
                    return (
                        f"Hello, Pilot, I am {self_present}. How are you? How has space treated you lately?"
                        f"\n\nHow was crossing the portal, was it the first time?"
                        f"\n\nDo you need a coffee? I need a coffee!"
                    )
                else:
                    return (
                        f"Nice to meet you, {you}! Heard good things about you."
                        f"\n\nHow is space treating you?"
                        f"{' Paladin Xi is not a bad guy, but he is ruthless.' if is_initial else ''} I see"
                        f" the ships you people start with. Ugh."
                    )
            else:  # noqa: PLR5501 - High soc
                if sym < 20:
                    return (
                        "DON'T YOU DARE! Oh, don't you dare to approach me, no, no, I know the likes of you!"
                        " Just leave me alone, life here is hard enough, just go away and let me have my meal"
                        " in peace. By the Founders I don't need this right now!"
                    )
                elif sym < 80:
                    return (
                        "So here we have you, Paladin Xi's last discovery!"
                        " He wants everybody on space.\n\n"
                        " I get, we need the PGMs, and more valuable asteroids, but the belts are dangerous."
                        " People have been killed. No beacon signal can save you if you are too far away,"
                        f" drifting between planets. Be careful, {'noobie' if is_noobie else you}, ok?"
                        " Life is a precious thing."
                    )
                else:
                    return (
                        f"Nice to meet you, {you}! How are you doing?"
                        "\n\nI have heard about you. Good things! Do you want a coffee? Or maybe something... stronger?"
                        "\n\nHow is space treating you? Have you seen the portal?"
                        f"{' Making our Paladin Xi proud?' if is_initial else ''} Tell me!"
                    )

    def talk_present_yourself_further_times(self) -> str:
        # Short names to make the rest more legible
        emp: float = self.interlocutor.empathy100
        soc: float = self.interlocutor.sociability100
        sym: float = self.interlocutor.sympathy100
        you: str = self.interlocutor.address(self.player, to_player=True)  # how the person calls the pilot

        if emp < 20:
            if soc < 20:
                if sym < 20:
                    return "Fuck off."
                elif sym < 80:
                    return "Hi."
                else:
                    return "Hi <shy smile>."
            elif soc < 80:
                if sym < 20:
                    return "You. What do you want?"
                elif sym < 80:
                    return f"{you}. Hi. What's the matter? Any news?"
                else:
                    return f"{you}! Hey! Still alive, apparently. Respect."
            else:  # noqa: PLR5501
                if sym < 20:
                    return "Bugger off, will you? Nobody wants to talk with you."
                elif sym < 80:
                    return (
                        f"If it's not good old {self.player.first_name}! You didn't manage to kill yourself yet,"
                        " I see. What do you want?"
                    )
                else:
                    return "Hello there. You are still alive, yes? I am surprised. You're not so stupid after all."
        elif emp < 80:
            if soc < 20:
                if sym < 20:
                    return f"{you}. Go."
                elif sym < 80:
                    return "Hello <looks suspiciously>."
                else:
                    return "Hey <shy smile>."
            elif soc < 80:
                if sym < 20:
                    return f"{self.player.first_name} {self.player.surname}. Now my day is screwed."
                elif sym < 80:
                    return f"Hello {you}, how are you? Any news?"
                else:
                    return (
                        f"{you}! Welcome! How are you doing? You want some coffee?"
                    )
            else:  # noqa: PLR5501 - High soc
                if sym < 20:
                    return (
                        f"If it's not {self.player.get_title()} Pilot {self.player.first_name} {self.player.surname}!"
                        " I have no interest in talking with you."
                    )
                elif sym < 80:
                    return (
                        f"Hey, {you}, how are you? Alive, I see! I'm glad."
                        f" Me... I miss {self.interlocutor.planet_of_birth}."
                    )
                else:
                    return (
                        f"{you}, my friend! How are you doing? Did you see the game yesterday?"
                    )
        else:  # noqa: PLR5501 - High emp
            if soc < 20:
                if sym < 20:
                    return "<Looks sadly at you, says nothing>"
                elif sym < 80:
                    return "Hello again." # 'again' maybe after five years, but he does not care: too son :D
                else:
                    return "Oh. You. Nice. <shy smile>"
            elif soc < 80:
                if sym < 20:
                    return (
                        "Oh, it's you again. Why don't you go bother someone else?"
                    )
                elif sym < 80:
                    return (
                        f"Ah, {you}. Hello. I was going to make myself a tea. One for you?"
                    )
                else:
                    return (
                        f"{you}, hello! Welcome! How are you doing? Something interesting to tell?"
                    )
            else:  # noqa: PLR5501 - High soc
                if sym < 20:
                    return (
                        f"If it's not {self.player.get_title()} Pilot {self.player.first_name} {self.player.surname}!"
                        " What are you doing here? What do you want? I have no interest in talking with"
                        " the likes of YOU."
                    )
                elif sym < 80:
                    return (
                        f"Hey, {you}, how are you? Alive, I see! I'm glad. How is good old space"
                        f" treating you lately? Friend, I miss {self.interlocutor.planet_of_birth}. And you, do"
                        f" you miss home?"
                    )
                else:
                    return (
                        f"{you}, my friend! How are you doing? What can I do for you?"
                    )

# endregion

# region Normal Talk

    def talk_asteroid(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: the length of the answer.
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return random.choice(self.unfriendly_rejections(soc))
        if soc < 20:
            return "Some are simply fucking far away. Others are in the belt. And those are worse."
        if soc < 80:
            return (
                "Have you visited one? Sometimes the labs ask for somebody. I mean, I get it. But... damn. Some are"
                " simply fucking far away. Others are... in the belt. And those are worse."
            )
        return (
            "Have you visited one? Sometimes the labs ask for somebody. I mean, I get it. But... damn. Some are"
            " simply fucking far away, above all the isolated ones. The others are in the belts. And those are worse."
            " I mean it, don't underestimate the belts."
        )

    def talk_base(self) -> str:
        if isinstance(self.interlocutor.residency, PortalBase):
            founded: datetime = self.place.founded_at
            now: datetime = self.date_time
            when: str = founding_when(founded, now)

            text: str = ''
            if (founded.year, founded.month, founded.day) == (now.year, now.month, now.day):
                text = "We *just* arrived *today*, how on Catherine are you here!? I mean... happy star! Wow!"
            elif (founded.month, founded.day) == (now.month, now.day):
                text = f"This place was founded as of today, {when}. Happy star!"
            elif founded.year + 5 < now.year:
                text = f"This place was founded at {pretty_date(founded)}, {when}. We expand!"
            else:
                text = f"This place was founded in {when}. Our happy star is {pretty_date(founded)}."
            return text

        text: str = (
            "Have you been there lately? People say Miners do not need it like us. I miss getting out of this"
            " uniform, I tell you. My shorts and a cocktail, looking at a garden. That's life."
            " Almost like a planet."
        ) if self.place.size <= 6 else (
            "Have you been there lately? The frontier must be exciting. But also dangerous, yes? I have my job"
            " here, I like it, but I admire the people in the outposts and the pilots. You are brave."
        )

        # The small outposts have no Komisar: somebody who likes the Community's advisers misses one.
        if (self.interlocutor.loyalty100 > 20
                and self.interlocutor.sociability100 > 20
                and roles.CHIEF_KOMISAR not in self.interlocutor.residency.teams_now()
                and roles.KOMISAR not in self.interlocutor.residency.teams_now()
                and random.random() < 0.3
                ):
            text += " I miss having a Komisar to talk with."
        return text

    def talk_belt(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: the length of the answer.
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return random.choice(self.unfriendly_rejections(soc))
        if soc < 20:
            return "Dangerous places."
        if soc < 80:
            return (
                "Don't go there if you don't want to get killed. Not without a well-protected ship"
                " and a ton of sealant, at least."
            )
        return (
            "Don't go there if you don't want to get killed. Not without a well-protected ship"
            " and a ton of sealant, at least. I mean it. We lose enough people as it is."
        )

    def _chief_title(self) -> str:
        """What the chief of the settlement is called in the texts: the Commander of a portal base from its grand size
        on, the Ringmaster before."""
        return "Commander" if getattr(self.place, 'is_grand', False) else "Ringmaster"

    def talk_credits(self) -> str:
        text: str = "The currency, the money of UniDiv. They use a symbol like a 'c' with a slash."
        if self.interlocutor.role in (roles.CHIEF_KOMISAR, roles.COORDINATOR):
            text += f"\n\nIt is contraband. Report to the {self._chief_title()} if someone offers you any."
        elif self.interlocutor.role in SETTLEMENT_CHIEFS \
                and self.traitor_sold_codes_here() and not self.traitor_ratted_here():
            # Traits do not matter here: the role and what the pilot did in this system decide. Only an authority hears
            # the pilot who sold the mine codes of the system (see rat_offered), and only until the pilot has ratted.
            text += "\n\nIs there something special you want to tell me?"
            self.offer(["<Explain the whole story>", "No, I was just curious."], self.traitor_rat_offered)
        return text

    def talk_custodian_thirds(self) -> str:
        # Only sociability matters here: it sets the verbosity.
        soc: float = self.interlocutor.sociability100

        if soc < 20:
            return "You have children?"
        elif soc < 80:
            return (
                "Ah, children. Did you know it's a PosDis thing? From the Charismatic Revolution,"
                " I think. Before, fathers controlled everything, it was called 'daddiarchy'."
            )
        else:
            return (
                "Children... do you have some? How was the decision? It's not always easy, you know? Sometimes there"
                " are horrible quarrels before birth, even if the law is clear enough."
                " And other places organise them differently. But even in The Shining Throne thirds are chosen on"
                " time, one way or another. It's human nature."
            )

    def talk_eaf(self) -> str:
        soc: float = self.interlocutor.sociability100
        emp: float = self.interlocutor.empathy100
        if emp < 20:
            return random.choice(self.unfriendly_rejections(soc))
        if soc < 20:
            replies: tuple[str, ...] = (
                "The Forces. Against a Reeturn.",
                "The Forces. Not for civil wars.",
                "We share with them.",
                "They are for us too.",
            )
        elif soc < 80:
            replies = (
                "The Earthean Armed Forces are respected. That's the one part where we rely on UniDiv.",
                "Many Sikhs serve in them, as in our Security.",
                "We still trust they will never participate in civil wars, no matter what some people think.",
                "There is a reason why we send them our top tech. It is not generosity. It is dependence.",
            )
        else:
            replies = (
                "The Earthean Armed Forces exist against the ET threat, and never against other humans, that would"
                " be 'the Horror', said good old Saganists. With UniDiv crumbling, some there are falling in it.",
                "You know the slogan, yes? 'Never Against Humans'. I know they take it seriously, that's why we share"
                " with them our best technology. But there are those so-called neomilitarists...",
                "Militarism started with E. Sagan, centuries ago, and the EAF are still heavily influenced by it."
                " That's good... in a sense, the Three Aspects are its continuation. And their job is to think the"
                " unthinkable.",
                "Yes, them. Oh, yes, we share them our nukes. But it is not out of generosity, this time. They only"
                " work if we want. And they have none of their own.",
            )
        return random.choice(replies)

    def _family(self) -> Tuple[str, Optional[Person], int, Optional[List[Person]]]:
        """The family the person has here, from the residents' record: whether they have a partner ('none', 'here' or
        'away'), the partner when they are here, the children of theirs who live here, and, for one who lives with
        their progenitors (a child, a student), those of them who are here, the Main Progenitor first (None: not one of
        them, the list empty: none here)."""
        residents = self.place.staffing.residents
        resident = residents.by_seed.get(self.interlocutor.seed)
        partner_seed: Optional[int] = resident.couple.other(resident.life).seed \
            if resident is not None and resident.couple is not None else None
        status: str = 'none'
        partner: Optional[Person] = None
        if partner_seed is not None:
            partner_resident = residents.by_seed.get(partner_seed)
            if partner_resident is not None and not partner_resident.gone:
                status, partner = 'here', residents.person_of(partner_resident, self.date_time)
            else:
                status = 'away'
        parents = {self.interlocutor.seed} | ({partner_seed} if partner_seed is not None else set())
        children = sum(1 for child in residents.by_seed.values() if not child.gone and child.main_progenitor in parents)
        progenitors: Optional[List[Person]] = None
        if resident is not None and resident.main_progenitor is not None:
            kin = [residents.by_seed.get(resident.main_progenitor)]
            main = kin[0]
            if main is not None and main.couple is not None:
                kin.append(residents.by_seed.get(main.couple.other(main.life).seed))
            progenitors = [residents.person_of(one, self.date_time)
                           for one in kin if one is not None and not one.gone]
        return status, partner, children, progenitors

    def talk_family(self) -> str:
        """Who the person lives with here, and the children of theirs who live here. The residents keep no past
        couples, so only the present is told."""
        # Short names to make the rest more legible
        soc: float = self.interlocutor.sociability100
        sym: float = self.interlocutor.sympathy100
        emp: float = self.interlocutor.empathy100
        # Sociability sets the length; sympathy the brush-off (under 20) and the confidence about a partner who left
        # (80 and up); empathy the tone of the last remark: harsh about family when low, warm when high.
        if sym < 20:
            return "My family is none of your business."
        status, partner, children, progenitors = self._family()
        lines: List[str] = []
        if progenitors is not None:  # one who lives with their progenitors says so, not that they are on their own
            if not progenitors:
                lines.append("My parents are not here.")
            elif len(progenitors) == 1:
                lines.append(f"I live with my parent, {progenitors[0].name} {progenitors[0].surname}.")
            else:
                lines.append(f"I live with my parents, {progenitors[0].name} {progenitors[0].surname} "
                             f"and {progenitors[1].name}.")
        if status == 'none':
            partner_line = "I am on my own."
        elif partner is not None:
            partner_line = f"I live with {partner.name}."
        else:
            partner_line = "My partner is not here anymore."
            if sym >= 80:
                partner_line += " <Whispers> It still hurts, if you want to know."
        if progenitors is None or status != 'none':
            lines.append(partner_line)
        if children == 0:
            children_line = "No children here."
        elif children == 1:
            children_line = "I have one child here."
        else:
            children_line = f"I have {children} children here."
        head: str = " ".join(lines)
        if soc < 20:
            return lines[0]
        if soc < 80:
            return f"{head} {children_line}"
        if emp < 20:
            return f"{head} {children_line} Family is a burden, and I will say no more about it."
        if emp < 80:
            return f"{head} {children_line}"
        return f"{head} {children_line} I love them, and I care about them every day."

    def talk_founders(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: the length of the answer.
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return random.choice(self.unfriendly_rejections(soc))
        if soc < 20:
            return "The founders of Those-Who-Share. That's history."
        if soc < 80:
            return (
                "Well, the ones who founded Those-Who-Share, the whole history, you know?"
            )
        return (
            "Well, the ones who founded Those-Who-Share, Catherine Fan and the whole lot. I think about them sometimes."
            " It must have been scary, Ài was just settled and UniDiv was not really in a sharing mood."
        )

    def talk_hobby(self) -> str:
        return self.interlocutor.hobby

    def talk_happy_birthday(self) -> str:
        # Short names to make the rest more legible
        soc: float = self.interlocutor.sociability100
        sym: float = self.interlocutor.sympathy100
        you: str = self.interlocutor.address(self.player, to_player=True)  # how the person calls the pilot

        # Loyalty is irrelevant, this is apolitical.
        # Empathy is irrelevant, as this is all about the interlocutor.
        # Sociability and sympathy combine, for verbose replies.

        # Auxiliary variables:
        interaction_key: str = "Happy birthday " + str(self.date_time.year)
        dtb: Optional[int] = self.days_to_birthday()
        is_really = dtb == 0
        is_near_enough = dtb is not None and dtb != 0
        is_not = dtb is None
        told_already: bool = is_really and any(
            interaction_key in lines for lines in self.interlocutor.interactions.values()
            )
        correction_text = "That's someone else." if is_not \
            else "That was the day before yesterday." if is_near_enough and dtb == -2 \
            else "That was yesterday." if is_near_enough and dtb == -1 \
            else "That's tomorrow." if is_near_enough \
            else "You told me already..." if told_already \
            else ""

        # The effects are impressive:
        if is_not:
            self.interlocutor.adjust_sympathy(-5)
        elif is_near_enough:
            self.interlocutor.adjust_sympathy(1)
        elif told_already:
            self.interlocutor.adjust_sympathy(-0.1)
        else:
            self.flags.append(interaction_key)
            self.interlocutor.adjust_sympathy(20)

        # Simplify soc and sym. The 1.212 is to keep variance.
        ver: float = 50 + 1.212 * (0.5 * (50 - soc) + 0.5 * (50 - sym))

        if told_already:
            return correction_text
        elif ver < 20:
            if is_really:
                return "Oh. Thank you. <Blushes a bit>"
            else:
                return correction_text
        elif ver < 80:
            if is_really:
                return "Oh, well, thank you very much!"
            elif is_near_enough:
                return f"You are mistaken, sorry. {correction_text}\n\nBut thanks anyway."
            else:
                return f"That's... weird. {correction_text}"
        else:  # noqa: PLR5501
            if is_really:
                return f"You remembered! That's so nice, {you}! THANK YOU!"
            elif is_near_enough:
                return f"Oh, dear! {correction_text}\n\nBut thanks anyway, don't worry."
            else:
                return f"Huh? {correction_text} And this was weird."

    def talk_happy_founding(self) -> str:
        # Apolitical and about the place: no trait of the person matters, only the date of the founding.
        founded: datetime = self.place.founded_at
        now: datetime = self.date_time

        if (founded.month, founded.day) == (now.month, now.day):
            interaction_key: str = f"Happy foundation {self.date_time.year} {self.place.seed}"
            already_said: bool = False
            for member in self.place.generate_staff().staff:
                if any(interaction_key in lines for lines in member.interactions.values()):
                    already_said = True
            if not already_said:
                self.flags.append(interaction_key)
                # Every member of the staff hears about it, the interlocutor included.
                for member in self.place.generate_staff().staff:
                    member.adjust_sympathy(5)
            return "<Everybody around cheers>"
        self.interlocutor.adjust_sympathy(-5)
        return f"<Looks weirdly> This place was founded at {pretty_date(founded)}, {founding_when(founded, now)}."

    def talk_happy_new_year(self) -> str:
        # Apolitical and about the season: no trait of the person matters, only the date. Every settlement celebrates
        # it, once a year each: the key holds the year and the settlement's seed.
        now: datetime = self.date_time

        if (now.month, now.day) == (1, 1):
            interaction_key: str = f"Happy new year {now.year} {self.place.seed}"
            already_said: bool = False
            for member in self.place.generate_staff().staff:
                if any(interaction_key in lines for lines in member.interactions.values()):
                    already_said = True
            if not already_said:
                self.flags.append(interaction_key)
                # Every member of the staff hears about it, the interlocutor included.
                for member in self.place.generate_staff().staff:
                    member.adjust_sympathy(3)
            return "<Everybody around cheers, some visibly drunk, high, or both>"
        self.interlocutor.adjust_sympathy(-5)
        return "<Looks weirdly> That's January 1st..."

    def talk_happy_star(self) -> str:
        # Apolitical and about the system: no trait of the person matters, only the day the Portal came. Every
        # settlement of the system celebrates it, once a year each: the key holds the year and the settlement's seed.
        star: datetime = portal_arrival(self.place)
        now: datetime = self.date_time

        if (star.month, star.day) == (now.month, now.day):
            interaction_key: str = f"Happy star {now.year} {self.place.seed}"
            already_said: bool = False
            for member in self.place.generate_staff().staff:
                if any(interaction_key in lines for lines in member.interactions.values()):
                    already_said = True
            if not already_said:
                self.flags.append(interaction_key)
                # Every member of the staff hears about it, the interlocutor included.
                for member in self.place.generate_staff().staff:
                    member.adjust_sympathy(3)
            return "<Everybody around cheers>"
        self.interlocutor.adjust_sympathy(-5)
        return f"<Looks weirdly> The Portal came on {pretty_date(star)}, {founding_when(star, now)}."

    def talk_hithel(self) -> str:
        my_random: random.Random = random.Random(seeds.derive(self.interlocutor.seed, 'hithel'))

        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return random.choice(self.unfriendly_rejections(soc))
        if soc < 20:
            return my_random.choice(["Huh? What about that?", "Somber people."])
        if soc < 80:
            return my_random.choice([
                "Yeah, they have own manuals, you know?",
                "You know a place is growing when you start seeing them. Until then we lack the *machines*"
                " in the loop <laugh>.",
                "Some look like... I don't know... tortured, yes? When ethics is your very job description.",
                "Not all are so... meditative. Some simply work in factories, the only human there.",
                ]
            )
        return my_random.choice([
            "Interesting people, yes? Ethics training, not technical. In which 'loop' do they work later is not so"
            " relevant as that. Somehow it is... just to be deeply human.",
            "Did you know that gunners are hithels? In a way, that's the most hithel you can be, yes? And yes,"
            " they tend to be somber indeed.",
            "I had once a relationship with a hithel. I don't know, they are not so cold as you may think. Yes,"
            " few like it when they are *your* personnel department, but I am glad they are there.",
        ])

    def _no_job_text(self) -> Optional[str]:
        """What a child, a student, an unemployed or a retired person says of work: they have no job, and a retiree says
        what they were. None for the people who work."""
        person = self.interlocutor
        soc: float = person.sociability100
        if person.retirement_at <= self.date_time:
            if soc < 20:
                return "I retired. Leave me alone."
            if soc < 80:
                return f"I retired. I was a {person.role.name} before."
            return f"I retired. I was a {person.role.name} for years, and I still miss the people."
        if person.role is roles.CHILD:
            if soc < 20:
                return "Eh... school?"
            if soc < 80:
                return "I don't know yet. Maybe a pilot like you?"
            return "I don't know yet, I must think about that. I have time. Yes?"
        if person.role is roles.STUDENT:
            if soc < 20:
                return "Student."
            if soc < 80:
                return "I'm still studying, so I don't have a job."
            return "When I finish my studies... hopefully."
        if person.role is roles.UNEMPLOYED:
            if soc < 20:
                return "No job right now."
            if soc < 80:
                return "I don't have a job right now. I'm looking."
            return "I don't have a job right now. It's hard to find one, honestly."
        return None

    def talk_job(self) -> str:
        no_job: Optional[str] = self._no_job_text()
        if no_job is not None:
            return no_job
        text: str = ''
        how_happy_with_role: int = self.interlocutor.how_happy_with_role()
        if how_happy_with_role == 0 and self.interlocutor.sociability100 >= 20:
            if self.interlocutor.main_problem_with_role().startswith("+"):
                if self.interlocutor.main_problem_with_role().endswith("loy"):
                    text = "I wish I worked in something more relevant."
                elif self.interlocutor.main_problem_with_role().endswith("emp"):
                    text = "I wish I worked helping people more directly."
                else:
                    text = "I wish I worked more with people."
            else:  # noqa: PLR5501
                if self.interlocutor.main_problem_with_role().endswith("loy"):
                    text = "I wish I worked in something less demanding."
                elif self.interlocutor.main_problem_with_role().endswith("emp"):
                    text = "I wish I had more time for myself."
                else:
                    text = "I wish I could concentrate more, focus."
        elif how_happy_with_role == 1:
            text = f"Being {self.interlocutor.role.name} is ok."
        elif how_happy_with_role == 2:
            job: str = self.interlocutor.role.name.lower()
            text = f"I am {'an' if job[0] in 'aeiou' else 'a'} {job}. I really like my job."
        else:
            text = "A job's a job."

        flags: set[str] = self.player.political_status[political_entity.THOSE_WHO_SHARE].flags
        already_sold: bool = True
        res = self.interlocutor.residency
        if isinstance(res, Settlement):
            seed = res.stellar_system.seed
            already_sold = f"{SOLD_FLAG} {seed}" in flags
        already_talked_openly: bool = any(
            "Dared talk openly." in lines for lines in self.interlocutor.interactions.values()
            )
        # The contact of the traitor's path is never an authority: they are the ones the path goes to.
        is_authority: bool = self.interlocutor.role in (roles.COORDINATOR, roles.CHIEF_KOMISAR) + SETTLEMENT_CHIEFS
        if not already_sold and not already_talked_openly and not is_authority \
                and self.interlocutor.loyalty100 < 20 and self.interlocutor.sympathy100 >= 80 \
                and how_happy_with_role == 0:
            buttons = ["I like mine.", "I guess it's ok.", "I don't have an option, do I? This or retire."]
            if self.interlocutor.sociability100 < 20:
                text += "\n\nYou? <stares intensively>"
            elif self.interlocutor.sociability100 < 80:
                text += "\n\nAnd you? You can be honest with me."
            else:
                text += (
                    "\n\nAnd you? You can tell me the truth. I am your friend, you know that. After all"
                    " you have done."
                    )
            self.offer(buttons, self.traitor_chance)

        return text

    def _life_pieces(self, high: bool, warm: bool, self_description: str) -> list[str]:
        """What a person says of their life, one piece each, in the order said. High sociability has more of them
        (see talk_life); warm sympathy adds words to some of them."""
        person = self.interlocutor
        if high and warm:
            birth = f"Well... ok, I was born in {person.place_of_birth}. I really miss home sometimes."
        elif warm:
            birth = f"Well, I was born in {person.place_of_birth}."
        else:
            birth = f"I was born in {person.place_of_birth}."
        if person.education < 20:
            birth += " There was no school there."
        pieces: list[str] = []
        if warm and person.sexuality > 20 and (person.attracted_to > 50) == (self.player.physiology > 50):
            pieces.append("<looks up and down to you, flirting>")
        pieces.append(birth)
        if person.entity is political_entity.THOSE_WHO_SHARE:
            # Stable families are common; the other children are raised by the Community, in a collective house.
            pieces.append("I grew up in a family." if person.rising is Person.Rising.FAMILY
                          else "I grew up in a collective house.")
        status, partner, children, progenitors = self._family()  # the present family, as talk_family tells it
        # Said with the full name where the pilot may not know them: the first name, then the full one, the Main
        # Progenitor last when there are two ("John and Mary, Mary Doe").
        if progenitors and len(progenitors) > 1:
            main, other = progenitors[0], progenitors[1]
            who = f"my parents, {other.name} and {main.name}, {main.name} {main.surname}"
            pieces.append(f"My family is with me: I live with {who}.")
        elif progenitors:
            parent = progenitors[0]
            pieces.append(f"My family is with me: I live with my parent, {parent.name}, "
                          f"{parent.name} {parent.surname}.")
        elif progenitors == []:
            pieces.append("My family is not all here: my parents are elsewhere.")
        if partner is not None:
            pieces.append(f"My family is with me: {partner.name}, {partner.name} {partner.surname} lives with me.")
        elif status == 'away':
            pieces.append("My family is not all here, my partner is elsewhere.")
        if children == 1:
            pieces.append("My family has one child here.")
        elif children > 1:
            pieces.append(f"My family has {children} children here.")
        if high:
            pieces.append(f"I had {person.childhood}, I would say." + (" But that's the past." if warm else ""))
        pieces.append(f"I am {person.age} years old." + (" I know, I know." if high and warm else ""))
        if person.race is Ethnicity.SIKH:
            pieces.append("I am a Sikh.")
        if high or not warm:
            pieces.append(f"I work here as a {person.role.name}, that's my job.")
        else:
            pieces.append(f"I work here as a {person.role.name} from {person.work_hours_text()}.")
        if person.education >= 70:
            diploma: str = person.diploma_place()
            pieces.append("I got my diploma there." if diploma == person.place_of_birth
                          else f"I got my diploma in {diploma}.")
        elif person.education >= 20:
            pieces.append("I wanted to work, not study.")
        shift: Optional[int] = None if person.role.always_on_duty else person.residency.shift_of(person)
        if shift is not None and shift < person.role.shifts:
            start: int = person.role.starts[shift]  # by when the shift starts: night, day or evening
            if start < 6:
                pieces.append("I work the night shift, so I sleep through the day.")
            elif start < 12:
                pieces.append("I work the day shift, so I sleep at night.")
            else:
                pieces.append("I work the evening shift, so I sleep late in the morning.")
        elif shift is not None:
            pieces.append("I'm a substitute, so my hours change all the time.")
        # Those sent to the polischool and out again (the ones still in it, once that status exists, are unreachable).
        if warm and person.entity is political_entity.THOSE_WHO_SHARE and person.reputation < 20 \
                and random.Random(seeds.derive(person.seed, 'polischool')).random() < 1 / 2:
            pieces.append("I... went to polischool, but you probably know that already...")
        pieces.append(f"People say I'm {self_description}.")
        if warm:
            hobby_end = "My hobby." if high else "That's my hobby."
            pieces.append(f"Oh... and {person.hobby} {hobby_end}")
        return pieces

    def _life_said(self, high: bool, warm: bool, self_description: str, fewest: int, most: int) -> str:
        """Some of the pieces, at random, then, always, the pronoun when the look does not match it: it is the last
        thing said, and a they always says it."""
        person = self.interlocutor
        said: str = self._pick_life(self._life_pieces(high, warm, self_description), fewest, most)
        # "there" needs the birthplace said before it; the pieces are drawn at random, so it may not be.
        if "I got my diploma there." in said and f"born in {person.place_of_birth}" not in said:
            said = said.replace("I got my diploma there.", f"I got my diploma in {person.place_of_birth}.")
        mismatch: bool = person.pronoun is person.Pronoun.THEY \
            or (person.pronoun is person.Pronoun.SHE and person.physiology > 50) \
            or (person.pronoun is person.Pronoun.HE and person.physiology <= 50)
        if mismatch:
            said += f" I am a {person.pronoun.name.lower()}."
        return said

    @staticmethod
    def _pick_life(pieces: list[str], fewest: int, most: int) -> str:
        """Between `fewest` and `most` of the pieces, kept in their order, drawn at random on each ask."""
        count: int = random.randint(fewest, min(most, len(pieces)))
        chosen: list[int] = sorted(random.sample(range(len(pieces)), count))
        return " ".join(pieces[index] for index in chosen)

    def talk_life(self) -> str:
        # General effect. People like to be asked about their lives. Once per day max, though.
        date_str: str = self.date_time.date().isoformat()
        if not any("Asked about life." in lines for lines in self.interlocutor.interactions.values()):
            self.interlocutor.adjust_sympathy(5)
            self.flags.append("Asked about life.")
        elif not any(f"Asked about life {date_str}" in lines for lines in self.interlocutor.interactions.values()):
            self.interlocutor.adjust_sympathy(0.1)
            self.flags.append(f"Asked about life {date_str}")

        # Short names to make the rest more legible
        soc: float = self.interlocutor.sociability100
        sym: float = self.interlocutor.sympathy100

        # Apolitical conversation: Loyalty is irrelevant, save the self presentation.
        # Empathy irrelevant: this is anyway about the interlocutor.
        # Sociability always relevant, makes the reply less or more verbose.
        # Sympathy always relevant, rejection or approval of the player.
        # Special: birthday discovery -2 to +1 days is relevant.
        days_to_birthday: Optional[int] = self.days_to_birthday()
        self_description: str = ''

        # more empathy = more humble
        if self.interlocutor.empathy100 < 20:
            self_description = "the best <smiles>"  # delulu :D
        elif self.interlocutor.empathy100 < 80:
            self_description = "cool"
        else:
            self_description = "ok, I guess"

        if sym < 20:
            if soc < 20:
                if days_to_birthday == 0:
                    return "On my birthday, for fuck's sake. Leave me alone."
                return "Leave me alone."
            if soc < 80:
                job: str = " I don't have enough with my job?" if self.interlocutor.how_happy_with_role() == 0 else ""
                if days_to_birthday == 0:
                    return f"On my birthday, for fuck's sake.{job} Leave me alone."
                return f"Oh, no.{job} Leave me alone."
            text = "What do you want to know? I work here. I do my best <stares at you firmly>."
            if days_to_birthday == -1:
                text += "\n\nYesterday was my birthday, if you want to know."
            elif days_to_birthday == 0:
                text += "\n\nToday is my birthday. So leave me alone."
            return text

        if sym < 80:
            if soc < 20:
                if days_to_birthday == 0:
                    return "Life's ok. Birthday."
                pool = ["Life's ok.", "Not bad.", "Same as always.", "Can't complain."]
                if self.interlocutor.how_happy_with_role() == 2:
                    pool.append("Job's good.")
                return self._pick_life(pool, 1, 1)
            if soc < 80:
                text = f"Me? {self._life_said(False, False, self_description, 2, 3)}"
                if days_to_birthday == -2:
                    text += "\n\nI had my birthday two days ago."
                elif days_to_birthday == -1:
                    text += "\n\nMy birthday was yesterday."
                elif days_to_birthday == 0:
                    text += "\n\nYou wanted to say happy birthday?"
                elif days_to_birthday == 1:
                    text += "\n\nTomorrow is my birthday."
                return text
            text = f"Me? {self._life_said(True, False, self_description, 3, 5)}"
            if days_to_birthday == -2:
                text += "\n\nI had my birthday two days ago. Too late for Happy birthday! <laughs>."
            elif days_to_birthday == -1:
                text += "\n\nMy birthday was yesterday, you just missed my 'Happy birthday!' <laughs>."
            elif days_to_birthday == 0:
                text += "\n\nToday is my birthday. You can still wish me 'happy birthday' <smiles>."
            elif days_to_birthday == 1:
                text += "\n\nTomorrow is my birthday, if you want to wish me happy birthday <smiles>."
            return text

        if soc < 20:
            if days_to_birthday == 0:
                return "Doing ok. My birthday today."
            pool = [
                "Doing ok. Thanks.", "Can't complain. Thanks.", "Pretty good. Thanks.", "Doing fine. Thanks.",
            ]
            if self.interlocutor.how_happy_with_role() == 1:
                pool.append("Job's ok. Doing ok. Thanks.")
            return self._pick_life(pool, 1, 1)
        if soc < 80:
            said = self._life_said(False, True, self_description, 2, 3)
            text = f"Me? Thank you for asking, friend <smiles>. {said}"
            if days_to_birthday == -2:
                text += "\n\nMy birthday was two days ago."
            elif days_to_birthday == -1:
                text += "\n\nMy birthday was yesterday."
            elif days_to_birthday == 0:
                text += "\n\nToday is my birthday. Just saying."
            elif days_to_birthday == 1:
                text += "\n\nTomorrow is my birthday, by the way."
            return text
        said = self._life_said(True, True, self_description, 3, 5)
        text = f"Me? You want to talk about my life? I am flattered <laughs>. {said}"
        if days_to_birthday == -2:
            text += "\n\nBTW, I had my birthday two days ago."
        elif days_to_birthday == -1:
            text += "\n\nBTW, my birthday was yesterday, if you want to know."
        elif days_to_birthday == 0:
            text += "\n\nYou know something? Today is my birthday! Will you wish me happy birthday?"
        elif days_to_birthday == 1:
            text += (
                "\n\nLook, so... tomorrow is my birthday. You could come by. Even without a present."
                " I forgive you <laughs>."
            )
        return text

    def talk_noobie(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: the length of the answer. Once the pilot is no longer new, the
        # word is only explained, never said of them.
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return random.choice(self.unfriendly_rejections(soc))
        if self.date_time >= NOOBIE_UNTIL:
            if soc < 20:
                return "The new ones."
            if soc < 80:
                return "A new pilot, just after finishing the training."
            return (
                "A noobie? A new pilot, after being trained. Many are all eagerness and no idea."
                " Most of them learn fast. The rest... <shivers>."
            )
        if soc < 20:
            return "You."
        if soc < 80:
            return "Paladin Xi finished your training recently, yes? So... that's it."
        return (
            "Well, that's... no offense intended. Paladin Xi finished your training recently, yes? So..."
            " that's it."
        )

    def talk_portal(self) -> str:
        # Empathy below 20: no talk with the pilot at all. Sympathy below 20: a brush-off. Otherwise sociability sets
        # how many topics are told, as in the political talks. The base has more people, the gardens and a coffee shop.
        soc: float = self.interlocutor.sociability100
        sym: float = self.interlocutor.sympathy100
        if sym < 20:
            return random.choice(self.unfriendly_rejections(soc))

        now: datetime = self.date_time
        star: datetime = portal_arrival(self.place)
        when: str = founding_when(star, now)
        at_base: bool = isinstance(self.place, PortalBase)

        if (star.month, star.day) == (now.month, now.day):
            star_text: str = "Today is the Happy star, the day the Portal came. Happy star!"
            star_curt: str = "Happy star!"
        else:
            star_text = (f"Happy star is on {pretty_date(star)}, {when}. We party!")
            star_curt = f"Our Happy star is {pretty_date(star)}."

        others: list[Person] = [member for member in self.place.staff if member is not self.interlocutor]
        if at_base and others:
            colleague: Person = random.choice(others)
            people_text: str = (
                "The base has more people than a small outpost, and you should meet them. Go and see"
                f" {colleague.name} {colleague.surname}, the {colleague.role.name}. Tell them I sent you."
            )
        elif self.place.size <= 6:
            people_text = "A normal outpost has a handful of people. The base has more, go and meet them."
        else:
            people_text = "A base is very... protection-oriented. Go there to find that kind of people."

        topics: dict[str, tuple[float, str, str]] = {
            'the crossing': (40, "Overwhelming. Then disappointing.", (
                "Crossing that thing was at the same time overwhelming and disappointing. I mean... it's just like"
                " you are simply travelling through. But one side is another star away. Damn."
            )),
            'the size': (30, "Nobody knows why it is that size.", (
                "Every Portal is exactly the same size, in every system. Nobody knows why the aliens chose that"
                " size. Nobody can change it either, so it counts as a law. Some say it only works like that."
            )),
            'the origin': (25, "The Mother started one. We learned from it.", (
                "The Exterminating Mother started building one, back in 500. We only learned how from the one"
                " she never finished, and we still cannot change its design."
            )),
            'the defence': (30, "Don't try to cross it. They shoot.", (
                "Ships that try to cross without permission get warned first. Then the base stops them, remotely if"
                " it can, and destroys them if it cannot. Crossing unauthorised is a severe crime everywhere."
                " So don't be the test case."
            )),
            'the people': (40, "Meet the others.", people_text),
            'the happy star': (30, star_curt, star_text),
        }
        if at_base:
            topics['the gardens'] = (40, "Gardens, or a coffee. Both possible.", (
                "If you have time, walk in the hydroponic gardens. Or drink something in the coffee shop, that's"
                " possible too."
            ))
        if self.interlocutor.hobby in political_entity.PORTAL_BASE_HOBBIES:
            topics['the hobby'] = (30, "I can do that in the base too.",
                                   f"{self.interlocutor.hobby} I can do that in the base too.")
        if sym >= 80:  # the confidences
            topics['the first crossing'] = (40, "I was sick the first time. Don't tell.", (
                "<Whispers> The first time I crossed the Portal, I was sick in the ship. Don't tell anyone."
            ))
            topics['the stopped ships'] = (40, "Don't ask about the stopped ones.", (
                "<Whispers> I have seen a ship stopped from the base. It just drifts after that. Nobody talks about"
                " it."
            ))

        if soc < 20:  # Short replies first: one line from any topic.
            return random.choice([curt for _, curt, _ in topics.values()])

        # From 20 on, the count of topics grows with sociability: 1 and 2 stay the most frequent.
        x: float = (soc - 20) / 80
        count: int = random.choices([1, 2, 3, 4], weights=[3 - 2 * x, 2, 1.5 * x, 0.5 * x ** 3])[0]
        names: list[str] = list(topics)
        chosen: list[str] = []
        for _ in range(count):
            name: str = random.choices(names, weights=[topics[topic][0] for topic in names])[0]
            names.remove(name)
            chosen.append(name)
        paragraphs: list[str] = [topics[name][2] for name in chosen]
        bound: list[str] = paragraphs[:1] + [
            self.bind_to_previous(text, name) for name, text in zip(chosen[1:], paragraphs[1:])
        ]
        return "\n\n".join(bound)

    def talk_riturn(self) -> str:
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return random.choice(self.unfriendly_rejections(soc))
        if soc < 20:
            return "Yes, that. The unthinkable."
        if soc < 80:
            return "Nobody really wants to think about it, yes? A new Exterminating Mother <shivers>."
        return "Yeah. About that. We don't like to think about it, yes? But it's all the EAF thinks about. A new" \
            " Exterminating Mother over Sun. Or many, everywhere. Or even worse. Trying to finish the job."

    def talk_paladin_xi(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: the length of the answer.
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return random.choice(self.unfriendly_rejections(soc))
        if soc < 20:
            return "You tell me. He trained you."
        if soc < 80:
            return (
                "He trained you, yes? Of course 'Paladin' is not a real thing. I think he is a"
                " Steward or Herald or something."
            )
        return (
            "He trained you, yes? Of course 'Paladin' is not a real thing. I think he is considered a"
            " Steward or Herald or something. But everybody calls him so."
        )

    def talk_pgms(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: the length of the answer.
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return random.choice(self.unfriendly_rejections(soc))
        if soc < 20:
            return "No PGMs - no energy, shields, no ooompf."
        if soc < 80:
            return (
                "Did you find many out there? The whole"
                " Platinum-group is crucial. No PGMs - no energy, shields, no ooompf. Just cold space."
            )
        return (
            "Did you find many out there? I think Iridium is the most important right now, but the whole"
            " Platinum-group is crucial. No PGMs - no energy, shields, no thrust. It is the first thing we search for"
            " in new systems."
        )

    def talk_sikh(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: how many of the facts about their people they tell, in order.
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return random.choice(self.unfriendly_rejections(soc))
        facts: tuple[str, ...] = (
            "We survived the Disaster, his name was Jaswant Singh Gakhal, the Guru Sahib talks about him.",
            "You find the Khalsa everywhere, also outside Those-Who-Share.",
            "They say we are brave, strong and honest. Also loud, and we love a party.",
            "They say we like to party... ha! What a slander! Hold my drink!",
            "Don't want to boast but the best pilots wear a turban.",
            "Most of us wear a turban. It is part of who we are.",
            "We keep the Guru Sahib, the deeds and traditions we admire most. Our only master.",
            "We understand the spirit of the universe. We try to live in harmony with it.",
            "In the Guru Sahib you see how many of us fought against the Exterminating Mother. Since then, we are"
            " considered... defenders.",
            "When Kaiselin called, we answered. We understood solidarity, for us it is called 'langar'. We were"
            " sharing already."
        )
        count: int = 1 if soc < 20 else 2 if soc < 80 else 3
        chosen: list[int] = sorted(random.sample(range(len(facts)), count))
        return " ".join(facts[index] for index in chosen)

    def talk_space(self) -> str:
        # Sympathy below 20: a brush-off, as in the talk of the portal. Empathy decides how the dangers are told: low,
        # the person enjoys them or says why they keep away; high with low sociability, the person is shy and does not
        # dwell on them. Otherwise the dangers are told with care, and sociability sets how many.
        soc: float = self.interlocutor.sociability100
        emp: float = self.interlocutor.empathy100
        sym: float = self.interlocutor.sympathy100

        if sym < 20:
            return random.choice(self.unfriendly_rejections(soc))

        if emp < 20:
            if soc < 20:
                return random.choice([
                    "Out there? Kills the weak. Good riddance.",
                    "Hate it. Nothing to breathe, nothing to stand on.",
                ])
            if soc < 80:
                return random.choice([
                    "Radiation, pebbles shot faster than bullets and no air. Good luck, Pilot. Better you than me.",
                    "I stay where the air is. But hey, it's your burial.",
                ])
            return (
                "Oh, I love the idea! Cosmic rays cooking you, a grain of sand hitting like a bullet, the air going"
                " out in fifteen seconds. Lovely. And when the rations run out, you starve in a suit."
                "\n\nMe? No, thanks, I stay where others make sure I can breath. Good luck, pilot."
            )
        if emp >= 80 and soc < 20:
            return random.choice([
                "<Looks at the window> It's quiet out there. I like quiet.",
                "Pretty. The stars don't blink. Makes me think.",
                "Swallows people. Silently. Just... come back, ok?",
            ])

        dangers: list[str] = [
            "Radiation. No air and no magnetic field out there, so the cosmic rays and the solar storms damage"
            " the instruments and go straight through you.",
            "Meteoroids. A grain of sand at tens of kilometres a second hits worse than bullet. Bigger, and"
            " the ship is gone.",
            "Air loss. One breach and the air is gone. About fifteen seconds to think, then nothing.",
            "Starvation. Your food and water are what you carry. When they run out, you starve slowly, in a suit.",
            "No rescue. A beacon signal does not reach far, and once you drift between the worlds, nobody comes.",
        ]
        closing: str = (
            "Please be careful out there. Come back in one piece, ok?" if emp >= 80 else "Be careful out there."
        )
        if soc >= 80:
            intro: str = (
                "Unforgiving, yes? And fucking huge. Around a planet, with a settlement, it's ok. Inner planets..."
                " hard. Jovians? Harder. Interstellar... just don't. Stay near the portal. Use the network."
            )
            body: str = "\n\n".join([intro] + random.sample(dangers, 3))
        else:
            body = random.choice(dangers)
        return f"{body} {closing}"

    def talk_surnemals(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: the length of the answer. The option is drawn from the person's
        # seed, so each person keeps their own.
        my_random: random.Random = random.Random(seeds.derive(self.interlocutor.seed, 'surnemals'))
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return random.choice(self.unfriendly_rejections(soc))
        if soc < 20:
            return my_random.choice([
                "None here.",
                "A cult. With priests.",
                "Old stuff.",
                "There are some in UniDiv.",
                "This is a TST thing.",
                "No idea, honestly.",
                "No idea, honestly.",
                "What is that?",
                "What is that?",
            ])
        if soc < 80:
            return my_random.choice([
                "Ancient stuff. Some people were born from frozen eggs and so. They did not like it.",
                "Very old stuff. People had important ancestors, dynasties, that was very important.",
                "Very old stuff. They invented the surnames, they got even two of them, like TST.",
                "They say they were the first Community, but the Charismatic Revolution sounds more like TST."
                " Confusing.",
                "That was... like the big families. Third century stuff. Concessions.",
                "That's the... Church, I think. Like a Community but totally different <laugh>.",
                "We have no Church here. So, strange rituals and priests and stuff. We have the Community.",
                "They... had no money. But were very rich. Very confusing, sorry, I really don't know.",
                "They are a cult. UniDiv and TST has them. Mini-communities with strange rituals and dynasties.",
                "I have no idea, I have heard about them but they are not around here. Have you met any?",
                "I have no idea, I have heard about them but they are not around here. Have you met any?",
                "This is like... caring a lot about surnames or something.",
                "This is like... caring a lot about surnames or something.",
            ])
        return my_random.choice([
            "Ancient stuff indeed, right after the Disaster. Somebody was far-seeing enough to freeze some eggs and"
            " sperm. When the shit hit the fan, some people could be born from the tube. I guess we would not have"
            " survived else. But the naturally conceived had a problem with it, and kept their surnames. Surnemalists.",
            "Ancient stuff... after the Disaster, there was the people who had surnames and the ones from the tube,"
            " who had not. The ones who had thought they were better. Surname, surnemalists, you get it?",
            "That's... from the old times. Some people were descendents of somebody important, and like worshipped"
            " them. Dynasties, like in The Shining Throne. But different. They are still different.",
            "Very old stuff! Some people were like heroes, and the descendants then picked a word and made them the"
            " mark that they descended from those people. This was the invention of the surnames, and they used two!",
            "Very confusing people. I heard they are like... priests. But also ancient dynasties. And they invented"
            " surnames, which is actually cool. And they were a kind of Community. I know, it makes no sense.",
            "That's... the Charismatic Revolution, I think. Big leaders for a first Community, but organised around"
            " families. Very old, very, and I am not an expert.",
            "That's the people who built the Concessions, in the times of the Charismatic Revolution. I learned about"
            " that but damn if I remember. But they are also a Church now, no?",
            "This is a... Church, a Community based on faith and worship and rituals regarding ancestors of... like,"
            " centuries ago. But they origins are even older.",
            "They believed in ancestry, so big families, honoring their ancestors. Which is nothing bad, actually. But"
            " I think they are now the entity cult of The Shining Throne or something. Which, well, clicks, yes?",
        ])

    def talk_the_network(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: the length of the answer.
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return random.choice(self.unfriendly_rejections(soc))
        if soc < 20:
            return "Growing and growing."
        if soc < 80:
            return (
                "Every year a bit larger. There must be hundreds of systems by now, if you count the frontier."
                " TST grows like crazy but they don't have the numbers. UniDiv... the other way around."
            )
        return (
            "Every year a bit larger, and I follow the news. There are about two hundred systems now, maybe more."
            " Most are UniDiv, many rural ones from The Shining Throne, then us, even if we have much larger population"
            " than His Flamboyant Majesty <giggle>."
        )

    def talk_the_shining_throne(self) -> str:
        # Political conversation, about the other entity (see talk_political). Loyalty is relevant: the less loyal to
        # Those-Who-Share, the more they like The Shining Throne. Empathy is still somehow relevant, to judge the place.
        # Sociability always relevant: how many topics they talk about. Sympathy always relevant: below 20 a brush-off,
        # from 80 the friend topics.
        topics: PoliticalTopics = {
            'slaves': (50, (
                "Slaves. Horrible.", "Slaves. Hm.", "Slaves, but treated well.",
            ), (
                (
                    "They're mad. Some live in luxury while others are enslaved. Literal slaves. Fuck.",
                    "Slaves have no rights there. Their owners can beat them, torture them, rape them, even kill"
                    " them, and nobody says a word. That's what I've heard.",
                ),
                "They have slaves. Maybe they don't torture them or so. But... slaves. Ugh.",
                "They have slaves, but I've heard they're not so many, and people can free themselves. No idea, ok?",
            )),
            'luxury': (40, (
                "Soap operas. Ugh.", "Soap operas are nice.", "Parks and boulevards. Gorgeous.",
            ), (
                (
                    "Luxury built on the back of poor serfs and servants. Corruption and filth, the lot of them.",
                    "The aristocrats live in luxury and the poor pay for it. They say the serfs love their Sires."
                    " Sure. Ask them when the Sire is not listening. They hate them, and one day they will rebel.",
                ),
                "Not that I'd like to *live* there, but the soap operas are really nice. Still...",
                "Hard to say. The parks, the boulevards, the clothes. It's so gorgeous. But hey, here is also ok.",
            )),
            'honour': (30, (
                "Honour and beauty. Bah.", "They're not like us.", "Super-humans. Hm.",
            ), (
                (
                    "They look for the 'super-humans', all that's whose more handsome. Stupid.",
                    "'Protecting the weak', 'chivalry'. Pure propaganda. The aristocrats are selfish and cruel, like"
                    " any other rulers, only better dressed.",
                ),
                "They're just not like us. For them it's all about 'honor' and 'beauty' and 'chivalry'.",
                "They're completely different to us, aren't they? Honour, beauty, protecting the weak."
                " I see what they mean.",
            )),
            'gardens': (30, (
                "Parks. Hm.", "Their gardens.", "The boulevards. Wow.",
            ), (
                (
                    "They have their parks and fountains and music, but it's all for the aristocrats.",
                    "All that beauty is for the aristocracy. The lower classes cannot even enter. Parks, music,"
                    " theatres: not for the likes of them.",
                ),
                "Their parks, their music. I'd like to see that in the shows.",
                "Parks, fountains, music, dances, poetry. They live, and we don't. They reward merit. We don't.",
            )),
            'freedom': (40, (
                "Own a person. Disgusting.", "Slaves. I don't get it.", "Heard slaves have rights.",
            ), (
                (
                    "How can one people own another human being? That's fucking disgusting.",
                    "Slaves can be killed, tortured or raped at will. At will! And the rest look the other way."
                    " Disgusting.",
                ),
                "They *say* the lower classes have rights, but who knows what happens behind closed doors.",
                "I've heard the slaves have rights, and the Knights have lots of duties. Things are not how"
                " people want them to be.",
            )),
            'family': (40, (
                "Lineage. Ugh.", "Families and stations. Hm.", "Stable families. Protected.",
            ), (
                "Children are born slaves in the eyes of their law, and the same law lets them be beaten. Lineage"
                " rules everything there. Fuck that.",
                "The mother keeps the child first, then the father, then anybody who applies. If nobody takes all three"
                " parts, the Crown takes over. And lineage matters a lot, too.",
                "Stable families, familias traditions like the old Surnemals. Weird, yes. But somehow beautiful, no?",
            )),
            'education': (30, (
                "Elite schools. For aristos.", "Schools for servants up.", "Good schools. For some.",
            ), (
                "Only servants and above get free school, and only followers get free university. The elite schools"
                " are for the nobility. Nice system, if you are a noble.",
                "Free school from servant up, free university from follower up. There are elite schools for the"
                " nobility too. That's how it is.",
                "Servants and above get free school, followers get free university. The elite schools are for the"
                " nobility, but the teaching is good, they say.",
            )),
            'decoration': (30, (
                "Gaudy. Everything.", "Decorated. Sure.", "Beautiful, everything. Yes.",
            ), (
                "Everything must be decorated there: the facades, the street lights, the food, even the cutlery."
                " Even the things for the lowest ranks. What for!? What a waste.",
                "They decorate everything: facades, lamps, food, vehicles, cutlery. Only the richness changes with"
                " the rank. What an obsession, yes?",
                "Everything is decorated there, not only the workplaces. And for everybody, they"
                " say. It's... not bad.",
            )),
        }
        friend_topics: PoliticalTopics = {
            'chapter': (40, (
                "Soap operas. Pah.", "Some shows are cool.", "Soap operas, guilty.",
            ), (
                "<whispers> In confidence, I never miss a chapter. But it's all slaves and depravity, friend. Makes no"
                " sense. That's why it's so interesting!",
                "<whispers> In confidence, I never miss a chapter. Gorgeous *cutlery*, for the Founders' sake. But"
                " at what cost?",
                "<whispers> I have heard... things, you know. The slaves have a lot of rights. The powerful have a lot"
                " of duties. Protect the weak. There is some logic there.",
            )),
            'ownership': (40, (
                "Own a person? Never.", "People are not ours to own.", "Own a house, sure. Person? Strange.",
            ), (
                (
                    "Own a person? How can one people own ANOTHER HUMAN BEING? That's over me. Fuck them all."
                    " With a wrench.",
                    "<Whispers> Own a person, and do whatever you want with them. Kill them, torture them, rape"
                    " them. And it's legal! Fuck them all. With a wrench.",
                ),
                "I guess I can see how a person can own even a house. But another human being? That's over me.",
                "Owning a house, fine. Strange, but fine. Owning a *person* is what they do."
                " I cannot wrap my head around it. But they don't rebel. So maybe it's not so bad."
                ,
            )),
            'merit': (30, (
                "They demand 'deeds'. Ugh.", "Merit, sure.", "They reward heroic deeds. Like yours, eh? <laugh>",
            ), (
                "They are all for heroes and deeds and stuff. They don't know what a hero is. We do.",
                "They reward heroic deeds and such. At least in the shows. Reality is probably a different stuff, ha!",
                "They try heroic stuff, those aristocrats. That's how they got so many stars."
                " We could learn from that.",
            )),
            'public gardens': (30, (
                "Gardens for aristos. Bah.", "Their gardens. Wow.", "Gardens. Not hydroponic.",
            ), (
                (
                    "<Whispers> They spend so much in those gardens for the aristocrats. Meh.",
                    "<Whispers> Gardens, music, art... all behind gates, for the aristocracy. Normal people never"
                    " get in.",
                ),
                "<Whispers> Their public gardens are something. I'd like to see them in person some day.",
                "<Whispers> So wonderful, their gardens and boulevards and whatnot. Simply gorgeous,"
                " and I'm not ashamed to say so.",
            )),
        }
        generic: tuple[PoliticalTexts, PoliticalTexts, PoliticalTexts] = (
            ("Disgusting people.", "Fucking bastards.", "Not the way to go, friend."),
            ("<shrugs>", "Whatever. Who knows, yes?", "<shrugs>"),
            ("Beautiful.", "Maybe better than here.", "<Whispers> So beautiful. Everything."),
        )
        if self.interlocutor.sympathy100 < 20:
            return "Just leave me."
        return self.talk_political(topics, friend_topics, generic, own_entity=False, praise_guarded=False)

    def talk_those_who_share(self) -> str:
        # Political conversation, about their own entity (see talk_political). Loyalty alone decides how much they
        # approve (see political_tone). Praise is not frowned upon here. Sociability: how many topics they talk
        # about. Sympathy: below 20 a brush-off, from 80 the friend topics.
        loy: float = self.interlocutor.loyalty100
        topics: PoliticalTopics = {
            'work': (40 + 0.4 * loy, (
                "Work, work. Ugh.", "We build things. Fine.", "Biggest industry. Good.",
            ), (
                "The biggest industry of mankind, and the working places should be pleasant. Should be. We work"
                " for the Community, not for ourselves.",
                "We have the biggest industry of mankind, and the hydroponic gardens are as good as any. We do fine.",
                "The biggest industry of mankind, and the factories are pleasant places to be. I like that in my"
                " workplace. Proud of it.",
            )),
            'money': (30 + 0.4 * loy, (
                "Stamps. Worth nothing.", "Stamps. Fine.", "No greed. Good.",
            ), (
                "Money is banned, and stamps only buy the small things: clothes, food, personal devices. Nothing else"
                " is ours.",
                "No money, so nobody buys their way up. Stamps for the small things. It works.",
                "No money. Nobody is admired for being rich, only for what they give. Stamps for the small things, and"
                " that's enough.",
            )),
            'reputation': (40,(
                "Students, prisoners. Shame.",
                "What people think of you counts. Fine.",
                "Reputation matters. Fair.",
            ), (
                "People speak low of you, you are sent to study. Or worse, you get a chaperone. People like"
                " you, you can get anything you want, a better apartment, a better job. Fair, they say.",
                "How you behave decides how they call you, and at the end even the housing you get. It's not"
                " perfect, but everybody knows where they stand.",
                "The Community rewards those who give. More skills, more obligations, better reputation."
                " I think that's right.",
            )),
            'community': (50 + 0.5 * loy, (
                "Community. Yeah. Whatever.", "We share. Mostly.", "Nobody left alone. I like that.",
            ), (
                "The Community, always the Community. Thinking about yourself is frowned upon, and I'd like to do"
                " my own stuff once in a while, you know? Like you.",
                "We share, and nobody gets less than they need. People are proud of the Community, and I guess I am"
                " too.",
                "From each by their skills, to each by their needs. Nobody is left alone here. There's something"
                " to defend there.",
            )),
            'culture': (25 + 0.3 * loy, (
                "Slogans and statues. Meh.", "Posters and songs. Ok.", "Poetry, festivals. Nice.",
            ), (
                "Nothing made just for beauty, only statues, posters and big screens. Our art is just propaganda.",
                "Statues, posters, the big screens. For the Community, yes? To remember what we have.",
                "Poetry and skill competitions in the square, songs, festivals. Nothing useless about them."
                " Art for the normal people. Feeds the soul.",
            )),
            'isolation': (20 + 0.3 * loy, (
                "Isolated. Scared.", "We keep to ourselves.", "We keep ourselves safe.",
            ), (
                "We keep to ourselves, and they call it safety. I'd like to know what's out there.",
                "We keep to ourselves. Maybe too much, but the others have their own fights.",
                "We don't need the others to be a community. Our people are enough.",
            )),
            'family': (40, (
                "So many with no family.", "Families, the usual.", "Family, looked after.",
            ), (
                "Too many people reject their custodian thirds, and the Community takes them and says nothing."
                " Cold, if you ask me.",
                "Mother two thirds, father one, and anybody who applies for the rest. Families change, and the"
                " Community takes the rest. Solidarity, yes?",
                "Anybody who is ready can take a child, and nobody is turned away. Families change, and the neighbours"
                " help raise them. That's what the Community is for.",
            )),
            'education': (30, (
                "Great schools. For some.", "School's free. Fine.", "Free school. Good.",
            ), (
                "Free school and university... as long as you don't look closer who comes in the best ones.",
                "School and university are free. Yes, not all are really the same, but that's impossible.",
                "School and university are free for everybody. It's just normal that the best schools take more"
                " children of the best people.",
            )),
        }
        friend_topics: PoliticalTopics = {
            'camps': (30, (
                "Camps. Shh.", "Camps? Not so bad.", "Camps. Hard. But they learn.",
            ), (
                "<Whispers> I know people who went to the re-education camps. They came back quiet. Don't ask me more.",
                "<Whispers> The camps are hard to think about. I'd rather not, friend.",
                "<Whispers> The camps are for those who forgot the values. Most come back better, I'm told.",
            )),
            'home': (40, (
                "Family. Shh.", "We're fine here.", "Family. Good.",
            ), (
                (
                    "<Whispers> Reputation hangs over every friendship here."
                     " I'd rather be somewhere nobody calculates how to call me."
                ),
                "It's not perfect, but I'd rather be here than anywhere else.",
                "I've got friends in every square, and that's worth more than any stamp.",
            )),
            'founders': (30, (
                "The Founders. Hm.", "The Founders, sure.", "The Founders, yes.",
            ), (
                "<Whispers> The Founders wanted empathy, and now we watch each other."
                " Something went wrong along the way.",
                "<Whispers> The Founders wanted empathy first. We try. That's more than others do.",
                "<Whispers> The Founders had it right. Empathy first, and nobody left alone. I wouldn't trade this"
                " square for anything.",
            )),
            'children': (30, (
                "Family kids, Community kids. Shh.", "Kids. Shh.", "Family kids are warm. Shh.",
            ), (
                "The Community kids are rational? the family ones are the emotional ones?"
                " I wouldn't be so sure.",
                "Between us, I think it's true that family kids are more emotional. Yes, Community ones have their"
                " camaraderie but when your whole neighbourhood cares about you, you learn that too, believe me.",
                "It's better to be raised by the Community. Yes, families are nice and good, but nothing beats the"
                " comrades you made in your alma mater <winks>.",
            )),
        }
        generic: tuple[PoliticalTexts, PoliticalTexts, PoliticalTexts] = (
            ("Keep your head down.", "Don't say it too loud.", "Some things here are wrong."),
            ("It works. Mostly.", "Fine, I suppose.", "<shrugs>"),
            ("We take care of each other.", "Good.", "We're family here."),
        )
        return self.talk_political(topics, friend_topics, generic, own_entity=True, praise_guarded=False)

    def talk_tidings(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: how much is wrapped around the tiding. The tiding is drawn from
        # the person's seed and the day, so they tell the same one all day long.
        import game_environment as gem
        from universe.society.politics.tidings import Tiding, Happening, Scope

        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return random.choice(self.unfriendly_rejections(soc))
        today: date = self.date_time.date()
        current = gem.current_environment.galaxy.tidings.collect_for(today, self.place.stellar_system, self.place)
        if not current:
            if soc < 20:
                return "Nothing to tell."
            if soc < 80:
                return "Nothing new. Quiet days."
            return "I know nothing new... do you? Has something happened?"
        selected: Tiding = random.Random(
            seeds.derive(self.interlocutor.seed, 'tidings', today.toordinal())
            ).choice(current)
        text: str = selected.text
        if soc < 20:
            return text
        if soc < 80:
            # Names keep their capitals; only the article that opens a tiding goes down ("A ship" -> "a ship").
            lowered: str = "a " + text[2:] if text.startswith("A ") else text
            return f"I have heard that {lowered}"

        does_like: bool = \
            (selected.happening == Happening.SETTLEMENT_FOUNDED and selected.scope == Scope.SYSTEM) \
            or (selected.happening == Happening.SYSTEM_SETTLED and selected.scope == Scope.ENTITY) \
            or selected.happening == Happening.SHIP_RESCUED
        does_dislike: bool = \
            (selected.happening == Happening.SYSTEM_SETTLED and selected.scope == Scope.MANKIND) \
            or selected.happening == Happening.SHIP_LOST
        if does_like:
            return f"Yes! Have you heard? {text} Wow!"
        elif does_dislike:
            return f"Yes... {text} We must be careful."
        else:
            return f"Yes, I heard that {text}"

    def talk_united_diversity(self) -> str:
        # Political conversation, about the other entity (see talk_political). Everybody lives in Those-Who-Share (see
        # get_title), so the more loyal they are, the less they like United Diversity. Empathy weighs less: the less
        # empathic, the more they like the money and the force. Approval is guarded (see political_tone). Sociability:
        # how many topics they talk about. Sympathy: below 20 a brush-off, from 80 the friend topics.
        loy: float = self.interlocutor.loyalty100
        emp: float = self.interlocutor.empathy100
        rep: float = self.interlocutor.reputation
        topics: PoliticalTopics = {
            'size': (40, (
                "Bloated. The Moon.", "Big. Not good.", "Fifty systems. Wow.",
            ), (
                "About fifty systems with cities and the Moon on top, the most crowded world there is. A fat, bloated"
                " giant, that's all they are. Big.",
                "About fifty systems with cities, against our fifteen or so. And the Moon, the most crowded world by"
                " far. Big, yes. Big is not the same as good.",
                "About fifty systems with cities. Fifteen or so ours. And the Moon, with more people than anywhere"
                " else. Imagine being part of that.",
            )),
            'money': (30 + 0.6 * loy, (
                "Credits, money. Disgusting.", "They love money.", "Get rich, get admired.",
            ), (
                (
                    "Everything about money, yes? The rich are admired just for being rich. But you cannot breathe"
                    " credits, can you? You cannot drink them, you cannot eat them.",
                    "Greedy people, all of them. Money, money, money. Credits is that's all they think about.",
                    "Their government works for the oligarchs. The rich buy the laws, and the rest just pay.",
                ),
                "They love money, yes. The rich are admired and get their luxury. Maybe some earned it, ok. But a"
                " society that measures people in credits? No, thanks.",
                "You make something people want to buy, you get rich, you get admired. No sacks of stamps, no waiting"
                " for a title. There is a logic there.",
            )),
            'military': (70 - 0.4 * emp, (
                "Biggest army. Sick.", "Big guns. Nervous.", "Guns for ETs. Good.",
            ), (
                (
                    "The largest armed forces of mankind, and a cult of violence around them. Still licking the"
                    " wounds of the war against the Exterminating Mother two hundred years ago. Sick.",
                    "Their whole life turns around the military. Uniforms, parades, war stories. Sick.",
                ),
                "Their military is the largest. They say it is only for the ETs, never against humans."
                " Maybe so. Still... that much weaponry makes me nervous.",
                "The largest armed forces, well paid, and for ETs only, never against humans. If a new Exterminating"
                " Mother comes out of the dark, I want those people between her and me.",
            )),
            'science': (80 - 0.5 * loy, (
                "Exams to vote. Ugh.", "Brains, but who votes?", "Experts should vote.",
            ), (
                "Their famous science! Experts playing gods, and the vote only for those who have served the State and"
                " passed their exams. Disgusting.",
                "The most advanced science of mankind, no discussion. But the vote only for those who served the"
                " State? And who decides you 'really know politics'? I don't like it.",
                "The most advanced science there is, and they let those who know what they talk about vote. Experts"
                " count there. Wouldn't harm anyone to ask for some brains.",
            )),
            'poor': (0.6 * emp + 0.2 * loy, (
                "Cells and ghettos. Ugh.", "Basic income. Cells too.", "Nobody is a slave.",
            ), (
                "Those living only on their U.B.I. get a cell in a kind of big re-education camp, shared kitchens and"
                " washrooms. Ghettos. Here nobody lacks what they need.",
                "Basic income and healthcare for everybody, they say. In practice a cell in a prison, shared washrooms."
                " Ghettos. Better than slavery, I suppose. Not like The Shining Throne.",
                (
                    "There is a basic income, healthcare for everybody and nobody is a slave."
                    " Not like The Shining Throne. Yes, there are cells and ghettos... but it is a start."
                ),
            )),
            'industry': (0.6 * loy + 0.4 * min(max(rep, 0), 100), (
                "We build more. Obviously.", "Second in industry.", "Good at industry, yes.",
            ), (
                "But they don't build as we do. We have the biggest industry of mankind. They have the money,"
                " Those-Who-Share has the PGMs. We know that more than many, yes?",
                "They are the wealthy guys, ok. But industry? That is ours. They come second.",
                "Well. They are only second in industry, after us. Small comfort if you ask me.",
            )),
            'federalism': (0.4 * loy + 20, (
                "Their experiment. Insulting.", "Interesting experiments. Hm.", "Respect, not rivals.",
            ), (
                (
                    (
                        "You know what they think of us? An interesting experiment. EXPERIMENT. As if the Founders"
                        " had built a laboratory and not a community."
                    ),
                    "They think they are the only true mankind, and the rest of us a curiosity. Arrogant bastards.",
                ),
                "They say they find the other entities interesting experiments, and cultural diversity something to"
                " encourage. Nice words. A bit condescending, though. We are nobody's experiment.",
                "They see everybody else, us too, as interesting experiments, not as rivals. A kind of respect we don't"
                " give.",
            )),
            'family': (40, (
                "Orphanages. Ugh.", "Large families. Hm.", "Adoption. Good.",
            ), (
                "Custody cut in thirds, and the rest is the State... ok, but children still end up in orphanages."
                " Not like our centres, they are like... rejected. Sad.",
                "The custodian thirds are as usual: mother two, father one, anybody after that. But families are"
                " very scattered. And then you have those... big families? Some say they're ok. Others call them"
                " baby factories <eyes wide open>.",
                "They have these... specialised-custodian-families, yes? With pedagogy degrees and many children. It's"
                " strange. But maybe a more... personal than an educative centre?",
            )),
            'education': (30, (
                "Free school, on paper.", "Free school, sure.", "Free for everyone. Good.",
            ), (
                "Education is free, they say. But the U.B.I. comes with a place the State picks, often far from"
                " any university. And the really good schools are *not* free, you can believe me.",
                "Education is free for everyone and the U.B.I. lets them attend, in principle, but you must *live"
                " there* to attend, and nobody makes sure of that. Of course not a problem for the rich anyway.",
                "Education is as free as here, and there are plenty of scientific institutions. The U.B.I. makes"
                " makes sure you get susteinance. Of course super-duper unis are expensive, but who needs that.",
            )),
            'advertising': (30, (
                "Ads everywhere. Ugh.", "Ads. Whatever.", "Ads. At least honest.",
            ), (
                "Ads on every wall and screen, selling you things you don't need, and telling you that you need them"
                " to be somebody. Crazy.",
                "Advertising is everywhere, very visible. Parks, cinemas, shops, bars, all shouting at you. That's how"
                " they sell.",
                "The ads are everywhere, some are beautiful, and with the variety of stuff they have they better"
                " tell people about it.",
            )),
        }
        friend_topics: PoliticalTopics = {
            'poor': (40, (
                "Cells, ghettos. Ugh.", "Cells. Shh.", "<Whispers> Basic income. Real.",
            ), (
                "The cells, the ghettos. Nobody cares. They just want to look big.",
                "Some live well and some live in cells. I don't get them.",
                "<Whispers> Their basic income is not bad at all. But don't tell anyone I said so.",
            )),
            'science': (30, (
                "Experts vote. Ugh.", "Brains. Shh.", "<Whispers> Best science.",
            ), (
                "The science is cool,but the experts decide who votes. Nobody asks the people.",
                "<Whispers> The science is incredible. I'd like to see their labs once, that's all.",
                (
                    "<Whispers> Their science is the best there is. I envy them that a little."
                    " Don't tell anyone I said so."
                 ),
            )),
            'life': (30, (
                "Parks. Cinemas. Ugh.", "Parks. Shh.", "<Whispers> Concerts. Wish I'd seen.",
            ), (
                "The parks and the concerts are nice, but I wouldn't go near the rest.",
                "<Whispers> It has its charm: the coffee shops, the bars, the concerts. Nobody here would admit it.",
                "<Whispers> I'd love to visit. Concerts, cinemas, bars. Don't tell anyone I said so.",
            )),
            'money': (30, (
                "Money above all. Ugh.", "All about the credits. Shh.", "<Whispers> Rich and admired.",
            ), (
                "Money above everything, and the very wealthy in power. Nobody can say that in the square.",
                "<Whispers> Credits are a strange obsession, but they do make transactions transparent."
                " Don't quote me.",
                "<Whispers> The rich are there because of what they have done, and that's a logic I can respect."
                " But don't tell around I said so, ok?",
            )),
        }
        generic: tuple[PoliticalTexts, PoliticalTexts, PoliticalTexts] = (
            ("Fucking moneygrubbers with guns.", "Not for me.", "<shrugs>"),
            ("Whatever.", "<shrugs>", "Not for me."),
            ("Rich, strong, free.", "Not bad at all.", "Good for them."),
        )
        return self.talk_political(topics, friend_topics, generic, own_entity=False, praise_guarded=True)

    def talk_unknown_tag(self) -> str:
        return ("I don't know what you mean.")

# endregion

# region Outpost
    def talk_outpost(self) -> str:
        from universe.artifacts.settlements.outpost import Outpost
        if isinstance(self.place, Outpost):
            founded: datetime = self.place.founded_at
            now: datetime = self.date_time
            when: str = founding_when(founded, now)
            star: datetime = portal_arrival(self.place)
            text: str = ""
            if (founded.year, founded.month, founded.day) == (now.year, now.month, now.day):
                text = "We *just* opened operations, so... happy founding, I'd say!"
            elif (founded.month, founded.day) == (now.month, now.day):
                text = f"This place was founded as of today, {when}. Happy founding!"
            elif (star.month, star.day) == (now.month, now.day):
                text = "Happy star!"
            elif founded.year + 5 >= now.year:
                text = f"This place was founded at {pretty_date(founded)}, {when}. Don't expect too much, ok?"
            else:
                text = f"This place was founded in {when}. We have our Happy Founding in {pretty_date(founded)}."
            if self.place.known_focus is not None:
                text += "\n\n" + self._focus_text(self.place.known_focus)
            return text

        you: str = self.interlocutor.address(self.player, True)
        if self.interlocutor.sociability100 < 20:
            return f"That's a place that keeps you alive, {you}."
        elif self.interlocutor.sociability100 < 80:
            return "Better than nothing, yes? When you are low of air, particularly."
        elif self.interlocutor.empathy100 < 20:
            return "A place where your next breath does not depend on your own skills. Be grateful <grim smile>."
        else:
            return "A place to provide you with supplies, to relax and take a rest. Try to have one always at least" \
                " in your planetary system."

    # What each focus is, in a person's words, and the work it names in the reasons (FOCUS_WORK).
    _FOCUS_LINES: dict[SettlementFocus, tuple[str, str]] = {
        SettlementFocus.RESOURCE_EXTRACTION: (
            "We mine.", "This place lives off the rock: we dig, and what we dig goes out on the ships."),
        SettlementFocus.INDUSTRY: (
            "We make things.", "This place is a workshop: we refine, cast and build what the others only dig up."),
        SettlementFocus.DEFENCE: (
            "We guard.", "This place is here to defend: the watch never sleeps, and neither does the gun crew."),
        SettlementFocus.RESEARCH: (
            "We study.", "This place is for research. Rocks, light, dust... somebody always wants it measured."),
        SettlementFocus.ADMINISTRATION: (
            "We keep the books.", "This place administers: papers, permits, rosters. Boring, until one is missing."),
        SettlementFocus.LIFE_SUPPORT: (
            "We feed and breathe.",
            "This place keeps people alive: air, water and food, for us and for those who pass."),
    }
    _FOCUS_WORK: dict[SettlementFocus, str] = {
        SettlementFocus.RESOURCE_EXTRACTION: "mining",
        SettlementFocus.INDUSTRY: "industry",
        SettlementFocus.DEFENCE: "defence",
        SettlementFocus.RESEARCH: "research",
        SettlementFocus.ADMINISTRATION: "administration",
        SettlementFocus.LIFE_SUPPORT: "life support",
    }
    # Why the outpost has its focus, see above for possible 'work'
    _REASON_LINES: dict[FocusReason, list[str]] = {
        FocusReason.ENTITY: [
            "It was built to do that. The Community wanted {work} here, and that is that.",
            "The Community chose it: it was built to serve {work}, like the others of our own.",
        ],
        FocusReason.SURFACE: [
            "We profit from the ground itself. Look at it: it is just right for {work}.",
            "The surface here suits {work}. We profit from it, and nobody had to argue.",
        ],
        FocusReason.TEMPERATURE: [
            "We profit from the temperature here, which is good for {work}.",
            "It is the climate, if you can call it that. We profit from it for {work}.",
        ],
        FocusReason.ODD_SURFACE: [
            "We profit from how strange this surface is. It makes {work} worth the trip.",
            "That surface is not what you would expect here, and that is why we do {work}.",
        ],
        FocusReason.MOON: [
            "We profit from the low gravity: launching is cheap, and that helps {work}.",
            "It is a moon. Little gravity to climb out of, and we profit from it for {work}.",
        ],
        FocusReason.ORE: [
            "We profit from the ore here, and it shows in our {work}.",
            "There is a lot of ore in this rock. That alone explains our {work}.",
        ],
        FocusReason.ORBIT: [
            "We profit from our place in the system: this orbit is good for {work}.",
            "It was built to use the orbit. Where we are is why we do {work}.",
        ],
        FocusReason.GIANT: [
            "We profit from the giant over our heads. It is why we do {work}.",
            "The giant is close, and that is good for {work}. We profit from it.",
        ],
    }
    _NO_REASON_LINES: list[str] = [
        "It emerged as a crossroad for development.",
        "We just needed a safe place for pilots like you.",
        "There were strange materials here, but now they are gone.",
        "I really don't know why.",
    ]

    def _focus_text(self, focus: SettlementFocus) -> str:
        """What a person of the outpost says of its focus, and from some sociability on why. Each person says the same
        every time: their own seed decides which of the lines they know."""
        from universe.artifacts.settlements.outpost import Outpost
        assert isinstance(self.place, Outpost)
        said_by_person = random.Random(seeds.derive(self.interlocutor.seed, 'focus_talk'))
        short, long = self._FOCUS_LINES[focus]
        if self.interlocutor.sociability100 < 20:
            return short
        text = long
        if self.interlocutor.sociability100 < 50:
            return text
        reasons: list[FocusReason] = self.place.reasons_for_focus()
        if not reasons:
            return f"{text}\n\n{said_by_person.choice(self._NO_REASON_LINES)}"
        reason: FocusReason = reasons[0] if said_by_person.random() < 0.6 else said_by_person.choice(reasons)
        reason_text: str = said_by_person.choice(self._REASON_LINES[reason]).format(work=self._FOCUS_WORK[focus])
        return f"{text}\n\n{reason_text}"

# endregion

# region Roles

    def talk_of_own_role(self, very_short: tuple[str, ...], short: tuple[str, ...], long: tuple[str, ...]) -> str:
        """What a person says of their own role, one option of a pool. Sympathy decides whether they answer at all;
        sociability decides how much: the pools go from very short to long. The pick is drawn from the person's seed,
        so they always give the same answer."""
        my_random: random.Random = random.Random(seeds.derive(self.interlocutor.seed, 'own_role_talk'))
        soc: float = self.interlocutor.sociability100
        sym: float = self.interlocutor.sympathy100
        if sym < 20:
            return my_random.choice(self.unfriendly_rejections(soc))
        if soc < 20:
            return my_random.choice(very_short)
        if soc >= 80 and sym >= 80:
            return my_random.choice(long)
        return my_random.choice(short)

    def talk_builder(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: the length of the answer. The option is drawn from the
        # person's seed, so each person keeps their own.
        my_random: random.Random = random.Random(seeds.derive(self.interlocutor.seed, 'builder'))
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return my_random.choice(self.unfriendly_rejections(soc))
        if self.interlocutor.role is roles.BUILDER:
            return self.talk_of_own_role(
                (
                    "Dig. Drill. Seal.",
                    "Nanodust gets into everything.",
                    "Walls first. Then people.",
                    "Stars through the dome. Nice.",
                    "One mistake and you're dead.",
                    "We made this <points around>.",
                    "It's not a wall <points out>. It's many.",
                    "Walls talk. We listen.",
                    "Every world is different for a digger.",
                ),
                (
                    "Dots and lines, yes? You travel along the lines. We make the dots.",
                    "We drill, we seal, we pour. Every wall here has passed through our hands.",
                    "The sensors tell us where a wall is weak, long before anyone sees a crack. The job never ends.",
                    "Ask the rock, not the people, what it will stand. The rock always has its say.",
                    "Out on the surface we see the stars while we work. Not many jobs give you that.",
                    "Every habitat is different: temperature, density, tectonics. We learn each one before we build.",
                    "One day we are sweating our suits through poisonous nanodust. Three months later you walk your"
                    " kid playing in the same spot.",
                    "It's not easy. Radiation, storms, pressure, gas chambers, tectonics, nanodust, corrosion. But"
                    " it's satisfactory. We make homes.",
                    "Every world is different, you can't imagine how different. The first thing your next team asks"
                    " you. Where exactly have you worked already?"
                ),
                (
                    "It is a strange sensation, going with the drilling machines through poisonous dust protected by"
                    " a full suit in the vacuum... and some months later you are touching the walls in that"
                    " very same spot with your naked skin.",
                    "You pilots are right. Space wants to kill us. Not only open space, the worlds too. Nanodust,"
                    " landslides, pockets of gas, corrosive materials. At the other side of the covering you touch"
                    " and see, there are layers and more layers of carefully chosen isolation.",
                    "Walls speak to us. That's why we don't just come, build and go. Some of us must remain here."
                    " There are sensors, and we install tubes of special materials too, and we have our stuff. We"
                    " know what is going on, so that we can seal sections and repair them long before any of you"
                    " notices anything.",
                    "Working the surface is the best and the worst. Storms and radiation, yes. But you see the stars"
                    " while working. You imagine the dome. People will spend centuries looking at that exact line of"
                    " horizon while sightseeing. We are the first to see it and know that.",
                    "It's a job... and it's dozens of jobs. The first thing your team will ask you is, in which worlds"
                    " did you work before. Temperature. Density. Tectonics. Pressure. Composition. Different habitats"
                    " need wildly different approaches. And mistakes can kill you.",
                ),
            )
        if soc < 20:
            return my_random.choice([
                "They made this <point around>.",
                "They listen to the walls. I get that.",
            ])
        if soc < 80:
            return my_random.choice([
                "They are romantic people, I tell you. Their way to enjoy life is not ours.",
                "Don't underestimate them. Real engineers of the rock and the habitat.",
            ])
        return my_random.choice([
            "I like them. Great people. And with a strange sense of romanticism. The way they see the world, the"
            " metropolis or the small outpost, is not like ours. They imagine the future, remember the past or can"
            " read it from the walls.",
            "Practical people, a bit like the smiths. But I must say, the way they look at a wall... that's not how"
            " a janitor looks at it, and janitors are great too, but... a builder is another level.",
            "You know how you see a couple of stevedores working and it looks like they are dancing around your ship?"
            " Well, these guys do it in groups. Our ants, pad in the hand and auriculars, ER glasses and sharp eyes.",
        ])

    def talk_bureaucrat(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: the length of the answer. The option is drawn from the
        # person's seed, so each person keeps their own.
        my_random: random.Random = random.Random(seeds.derive(self.interlocutor.seed, 'bureaucrat'))
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return my_random.choice(self.unfriendly_rejections(soc))
        if self.interlocutor.role is roles.BUREAUCRAT:
            return self.talk_of_own_role(
                (
                    "Forms. Always forms.",
                    "Requests. Complaints. Stamp it.",
                    "Paperwork. Don't ask.",
                    "Keep society humming.",
                    "Things must be checked.",
                    "Hear people out. Resolve problems.",
                    ),
                (
                    "Requests, inspections, complaints. That keeps the machine of the Community going.",
                    "Inspections and complaints. Somebody has to check that everything is in order.",
                    "I handle the complaints, the requests and the inspections.",
                    "Information must go up and down and to the Ministry of Happiness.",
                    "People must complain through the right channels. But when they do, they must be really heard.",
                ),
                (
                    "Administration, inspection, requests, complaints... to keep the machine of the Community going."
                    " Everybody thinks it's boring. It is. But a complaint sent through the right channel does get"
                    " answered, and that's what the Community is for.",
                    "I check the forms, the inspections and the complaints, all shift long. Dissent has its official"
                    " channels, protected and anonymous, and people do use them. Somebody has to read what they"
                    " write.\n\nDon't ask me to bend the rules for you, ok? I just follow the process.",
                    "Everybody has a file, and every file has a stamp. I know who waited longest and who got through"
                    " first. We don't say it aloud, but we notice it.",
                    "To care that things are done properly. Even more important in the frontier than elsewhere."
                    " It saves lives. And also a constructive concern or complaint must be heard and handled."
                    " Good ideas can come from anywhere.",
                ),
            )
        if soc < 20:
            return my_random.choice([
                "Lots of power in few hands.",
            ])
        if soc < 80:
            return my_random.choice([
                "Administration, inspection, requests, complaints... to keep the machine of the Community going.",
            ])
        return my_random.choice([
            "Well, they organise it all somehow. Take work away from other people. Project management, inspections"
            " and audits, complains from anyone. Some love paper, some love digital, but they all love order.",
        ])

    def talk_communication_officer(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: the length of the answer. The option is drawn from the
        # person's seed, so each person keeps their own.
        my_random: random.Random = random.Random(seeds.derive(self.interlocutor.seed, 'communication_officer'))
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return my_random.choice(self.unfriendly_rejections(soc))
        if self.interlocutor.role is roles.COM_OFFICER:
            return self.talk_of_own_role(
                (
                    "Sit and listen. Radio.",
                    "Talk to the ships, to places. Be ready.",
                    "Tidings. Alarms. Beacons.",
                    "Signals. Pings. Sit. React."
                ),
                (
                    "We take care of the communications with the ships. Relay, check, keep the channel open.",
                    "I talk with the ships all shift. Route the messages, check the signals, repeat when lost.",
                    "Communications with the ships and the other places. Uniform on, and the radio never shuts up.",
                    "Communicate with the base, with other settlements, with people like you. Give warnings.",
                    "We keep also digital communication tested, and autopilot, signatures.",
                    "Sometimes we detect a smuggler with a false transponder or obsolete keys.",
                    "We must remain alert at all times. Some pilots are reckless *ahem*.",
                    "We spread tidings and news. Official busybodies. But we do some important stuff too.",
                ),
                (
                    "Talk with the ships and the other places, all shift long. Good news, bad news, requests for"
                    " permission. When a ship has a fault and the pilot is panicking, you stay calm. Same when the"
                    " other side says nothing for an hour.",
                    "We belong to Protection, so we wear uniform. It's not for show. Every message we send could matter"
                    " to somebody out there, so we check them twice. And digital signatures are also critical.",
                    "The ships are our eyes out there. A quiet channel for an hour is fine, got shadowed. A quiet"
                    " channel for a day means something went wrong, and then I am the one who has to say so.",
                    "We coordinate with other settlements, including the portal base. Protocol updates, security, news."
                    " This is Ministry of Protection so... uniform.",
                    "Sometimes we detect a smuggler... false transponder signal, obsolete keys, even hack attempts."
                    " It is not just wait and chat with pilots.",
                    "We are the ones in the nodes of the net. We know what is going on. Where every ship is, what is"
                    " going on in every settlement. And when a pilot approaches at 100 m/s or you get a beacon, you"
                    " must react FAST.",
                ),
            )
        if soc < 20:
            return my_random.choice([
                "Sit and talk.",
            ])
        if soc < 80:
            return my_random.choice([
                "Take care of communications with the ship. Spread news.",
            ])
        return my_random.choice([
            "Talk with the ships and other places. Belongs to defence, Ministry of Protection, they have to "
                "wear uniform.",
        ])

    def talk_coordinator(self) -> str:
        # Sociability sets the verbosity; loyalty, the tone towards the entity.
        soc: float = self.interlocutor.sociability100
        loy: float = self.interlocutor.loyalty100
        if self.interlocutor.role is roles.COORDINATOR:
            very_short, short, long = (
                (  # Low loy
                    ("Little boss. Deal with it.", "Bossing people around. Somebody has to."),
                    ("Bossing around the outposts. Making the calls nobody else wants.",
                     "I make things happen here, whether they like it or not."),
                    ("The outpost is mine to manage. I make the hard calls and remove the obstacles. When they cry"
                     " to the portal base, I just smile. They would fall apart without someone pushing.",
                     "Little boss of the outposts, and loving it. Nobody else would bother coordinating these people,"
                     " so... it's mine.",
                     "Nobody here follows me because they like me. They follow because the outposts run better when I"
                     " push."),
                ),
                (  # Middle loy
                    ("Coordinating. Fine.", "Outposts. Keeping them going."),
                    ("Coordinate things in the outposts. Settle the disputes, pass the requests on.",
                     "I keep the outposts running. Solve the problems before they reach the portal base."),
                    ("The outposts need someone who removes the obstacles and resolves the conflicts before they grow."
                     " I also coordinate with the portal base when something is needed from there.",
                     "I coordinate the outposts. Mostly I listen, settle who gets what, and pass on what the portal"
                     " base asks. Not glamorous, but somebody has to do it.",
                     "I take the complaints, pass them up, and bring back what the portal base decides. People are"
                     " happier when they know who to talk to."),
                ),
                (  # High loy
                    ("Outposts. I manage them. Hard calls.", "Authority over an outpost. Respected people only."),
                    ("Authority over an outpost. Not everybody can get elected.",
                     "I make the hard calls for the outposts, and I answer for them."),
                    (
                        "The authority over the outposts. Not everybody gets elected. I remove the obstacles,"
                        " coordinate, talk with the portal base and settle the conflicts. Nobody gets left alone"
                        " here.",
                        "Responsible for the outposts, and proud of it. The Community trusts me to decide, so I"
                        " decide. Hard calls, every time, and I explain them to anyone who asks.",
                        "Every one of the outposts has to work for the people in it. That's the point of the post,"
                        " and I hold myself to it."
                     ),
                ),
            )[0 if loy < 20 else 1 if loy < 80 else 2]
            return self.talk_of_own_role(very_short, short, long)

        if soc < 20:
            if loy < 20:
                return "Little boss."
            elif loy < 80:
                return "Chief in the outpost."
            else:
                return "Outposts. Manage stuff. Make hard calls."
        elif soc < 80:
            if loy < 20:
                return "Bossing around in the outposts."
            elif loy < 80:
                return "Coordinate things in the outposts."
            else:
                return "Authority of an outpost. Job for well-respected people."
        else:  # noqa: PLR5501
            if loy < 20:
                return "Little boss of the outposts. And loving it."
            elif loy < 80:
                return "Responsible for the outposts. Coordinate and communicate with the portal base."
            else:
                return (
                    "The authority of an outpost. Job for highly respected people. Remove obstacles, coordinate,"
                    " communicate with the portal base and resolve conflicts."
                )

    def talk_dockmaster(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: the length of the answer. The option is drawn from the
        # person's seed, so each person keeps their own.
        my_random: random.Random = random.Random(seeds.derive(self.interlocutor.seed, 'dockmaster'))
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return my_random.choice(self.unfriendly_rejections(soc))
        if self.interlocutor.role is roles.DOCKMASTER:
            return self.talk_of_own_role(
                (
                    "Load. Unload. Repair.",
                    "Ships in, ships out.",
                    "Cargo. Pads. Repairs."
                ),
                (
                    "Take care of the ships landing there. Pads, cargo, the usual.",
                    "I see every ship that lands. Who comes in, who goes out, and what they carry.",
                    "Load and unload, check the pads, and fix the ships that need fixing before they fly again.",
                    "Charging the ships, checking their status, small repairs.",
                    "Not only load and unload. It's about checking gear, small repairs. Sometimes even sealing leaks.",
                ),
                (
                    "Responsible for ship maintenance and the cargo. Every ship that docks, I see it in, check the"
                    " pads, handle the load, and see it out again. A bad landing costs more than a bad day.",
                    "Ships come and go, and I keep them flying. Maintenance on the pads, the cargo on the racks, all"
                    " of it. I like knowing the thing I fixed is out there working.",
                    "We keep the pads clear, the cargo tied down and the ships fit to fly. The Community depends on"
                    " those ships. I take that seriously, even at night.",
                    "It is not only about loading, charging, unloading. It is check, maintenance, controlling. And"
                    " making reparations myself. Sometimes a ship comes with a leak. Or the seal was done poorly.",
                ),
            )
        if soc < 20:
            return my_random.choice([
                "Load. Unload. Repair.",
            ])
        if soc < 80:
            return my_random.choice([
                "Take care of the ships landing there.",
            ])
        return my_random.choice([
            "Responsible for ship maintenance and the cargo.",
        ])

    def talk_engineer(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: the length of the answer. The option is drawn from the
        # person's seed, so each person keeps their own.
        my_random: random.Random = random.Random(seeds.derive(self.interlocutor.seed, 'engineer'))
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return my_random.choice(self.unfriendly_rejections(soc))
        if self.interlocutor.role is roles.ENGINEER:
            return self.talk_of_own_role(
                (
                    "Machines. Heavy stuff.",
                    "Not only industrial machines",
                    "Fix it. Build it.",
                    "Designs. Machines. Noise.",
                    "Build, enhance, share.",
                ),
                (
                    "We design, build, maintain. Everything. What do you want to know?",
                    "Here is mostly construction, printers, melters. But you know us: everything goes. And nothing"
                    " works without us.",
                    "Practical, cheap, and it has to last. Keep the printers working, baby...",
                    "I love more the theoretical work, just give me a CAD assistant and I'm happy.",
                ),
                (
                    "Design and handle all kinds of machinery, starting from the heavy industry that keeps us alive."
                    " We have the biggest industry of mankind, we share even outside the Community, but I like"
                    " more to concentrate on frontier work, it's also much needed - a new system a year, yes?",
                    "You know our philosophy... practical designs, cheap and robust. But it is not only so, you can"
                    " think about ergonomy and even some decoration here and there. As long as the costs don't"
                    " explode, it is ok. We are no longer in the First Phase, are you?",
                    "Things must last. Micrometeoroids, dust, radiation, extreme temperatures, you name it."
                    " But I like the challenge. And we are the best. That's why The Shining Throne has to beg to us"
                    " for expansion equipment",
                    "Our industry is the biggest of mankind, and somebody has to keep it like that. Designs, machines,"
                    " the plants. People often don't realise how important that is, or how good some of us are,"
                    " but that's ok, we remain between ourselves.",
                    "We take the thing seriously. Some machinery is simply not allowed to fail. That's the moment"
                    " when you need redundancies, security buffers, breaking tests. And I do my part. Sometimes"
                    " myself, also when the instruments say it's ok. I like to touch it. People may think it's"
                    " old-fashioned. I think it's respect.",
                ),
            )
        if soc < 20:
            return my_random.choice([
                "Design machines.",
                "Hithel in the factory.",
                "They made your ship.",
            ])
        if soc < 80:
            return my_random.choice([
                "They design and handle all kinds of machinery, above all heavy industry.",
                "They designed and mostly constructed your ship. The little ants in the big factories, surrounded by"
                " bots.",
                "Build things meant to last. Not for a beauty prize, mind you, but to be useful. Even if some are also"
                " quite beautiful, we are not in the First Phase after all.",
            ])
        return my_random.choice([
            "They build our machines, things that last. You know we are the best in the network, yes? Well, not on"
            " glasses and spoons <laugh>. In the things that really matter. Your ship is not there to win a beauty"
            " contest, is it? It is there to keep you alive.",
            "You heard of the hidden ones, yes? I mean, somebody must build the nukes for the EAF. And nobody wants"
            " to imagine if *that* falls in the wrong hands, say some Neomilitarists or even our own radical"
            " Polyvalents.",
        ])

    def talk_farmer(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: the length of the answer. The option is drawn from the
        # person's seed, so each person keeps their own.
        my_random: random.Random = random.Random(seeds.derive(self.interlocutor.seed, 'farmer'))
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return my_random.choice(self.unfriendly_rejections(soc))
        if self.interlocutor.role is roles.FARMER:
            return self.talk_of_own_role(
                (
                    "Food. Luminaria. Domouses.",
                    "Food. Medicines. Domouses.",
                    "Food. Medicines. Luminaria.",
                    "Algae are my thing. They don't chatter.",
                    "Crops and orchards. Calm.",
                    "Noninses. Tasty.",
                    "It's insects for me.",
                    "Booze. Nice.",
                    "Pot. In pots. Hence the name.",
                ),
                (
                    "We care about the food. All food. And non edible plants too, think luminaria.",
                    "Well, if you had a domouse you know this, but we care about the fertile ones.",
                    "The hydroponic gardens are not everything, we have also for example the tanks, and many kinds"
                    " of algae. Your spiced rosaspira? That one too, spira is one of the originals we got.",
                    "I grow noninse animals, sorry if you are vegan. Centipedes, mice, demodex, all of them.",
                    "You are looking at the Ringmaster of Ants, Pilot <laugh>. If it's a kind of ant and it's on your"
                    " plate in this place... me and my team grew it.",
                    "We don't grow only food. The luminaria on the walls, it's ours too. Mycena chlorophos is the old"
                    " name. Long name. There were many kinds of living beings back then.",
                    "Well, we make the funky stuff. Vodka, gin, vaser, birra. Lots of birra. Cheers!",
                    "Well... sometimes people just need to relax... we grow that, too...",
                ),
                (
                    "Most of us work in hydroponic gardens, but this is not all we do. Some of us care about orchards,"
                    " plantations, gardens, forests, luminaria, herbolariums... you name it. When there is a plant,"
                    " we plant ourselves <smile>.",
                    "Caring about plants is only part of the job. We have funghi too, like champignons. And the"
                    " animals, of course, the insects and the three non-insects. And yes, domouses are also mice,"
                    " just very very different from the ones in your chili.",
                    "Guilty. I mean, if you are vegan, I am evil <laugh>. Of all possible things we do, I do"
                    " care about our three noninses and yes, mice included. I don't know why people don't care"
                    " so much about the demodex and the centipedes, but... <shrugs>.",
                    "I care about the algae: spira, chlora and glena, with all its types. I am vegan, and it is a"
                    " beautiful job.",
                    "Luminaria is my stuff. The full name is mycena chlorophos, by the way. That's why walking with"
                    " me is a bit strange. You are looking at me, I am looking at the walls. Save the dark ones."
                    " Dark walls are boring.",
                    "I make your burger <smiles>. I mean, I care about insects. Did you know that in old Earth they"
                    " were all much smaller? The big ones, we have grown them ourselves. Which is not so easy, their"
                    " full... body... is not designed for that, so to say.",
                    "You think food, but the herbolarium is not only about spices. We grow medical supplies there,"
                    " too. Biology is very complex, the most complex thing there is.",
                ),
            )
        if soc < 20:
            return my_random.choice([
                "Food. Luminaria. Domouses.",
                "Algae. Crops. Orchards. Pot.",
                "Noninses. Insects. Booze.",
            ])
        if soc < 80:
            return my_random.choice([
                "Grow all kinds of plants and care about the animals too. Even domouses, the fertile ones.",
                "They do the funny things... booze, pot...",
                "The Luminaria is what I like the most. At night it looks beautiful, all the colours...",
            ])
        return my_random.choice([
            "They care about everything living, I would say. The crop plantations, champignons, the herbs"
            " hydroponics, fruit orchards, algae... to eat, to decorate, medicine... and well, booze too."
            " And the other stuff. I am vegan. Let's forget that part, ok?",
            "They care about everything living, I would say. Plants, insects, noninses, our domouses but also"
            " the tasty ones. I love a good sandwich of demomlette with champignons. Yummy!",
        ])

    def talk_gunner(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: the length of the answer. The option is drawn from the
        # person's seed, so each person keeps their own.
        my_random: random.Random = random.Random(seeds.derive(self.interlocutor.seed, 'gunner'))
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return my_random.choice(self.unfriendly_rejections(soc))
        if self.interlocutor.role is roles.GUNNER:
            return self.talk_of_own_role(
                (
                    "Do nothing. Good.",
                    "Wait. Drill. Wait.",
                    "Shoot when needed. Nothing else.",
                    "Hithel with a gun."
                ),
                (
                    "Sit, drill, simulate, wait. Until the shit hits the fan.",
                    "The shift is to drill, read and wait for something you hope will never happen.",
                    "This job needs a special kind of person. Maybe all hithels do.",
                    "Watch the screens, drill the routines, and wait. And hope nobody needs me.",
                ),
                (
                    "Well, when things go really bad, we are the ones who pull the trigger. A hard decision taken in"
                    " seconds, and I have to be ready to take it at any hour.\n\nMost of the time it's waiting and"
                    " drilling. I'd rather it stayed like that.",
                    "Drill, check, and wait. Three shifts. The hithel manuals in your head. The guns are for the"
                    " day something goes wrong, and when it does, I decide in a second. I'm ready. I hope I never"
                    " need to be.",
                    "Nobody wants this but somebody has to do it. And I'd rather be the one watching than the one"
                    " caught off guard.\n\nYou have a lot of time to think. Not the normal hithel.",
                    "Drill it again, the same routine, until it's in the hands. Get the specs, learn to calculate"
                    " in a fraction of a second, check incoming paths. And be the kind of person who can kill another"
                    " human being if it's necessary.",
                ),
            )
        if soc < 20:
            return my_random.choice([
                "Do nothing. Good.",
            ])
        if soc < 80:
            return my_random.choice([
                "Sit, drill, wait. Until the shit hits the fan.",
            ])
        return my_random.choice([
            "Well, when things go really bad, a Gunner's responsibility is be the ones who pull the trigger. "
                "A hard decision taken in seconds.",
        ])

    def talk_janitor(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: the length of the answer. The option is drawn from the
        # person's seed, so each person keeps their own.
        my_random: random.Random = random.Random(seeds.derive(self.interlocutor.seed, 'janitor'))
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return my_random.choice(self.unfriendly_rejections(soc))
        if self.interlocutor.role is roles.JANITOR:
            return self.talk_of_own_role(
                (
                    "<Points around> Keeping this alive.",
                    "Maintenance. Not cleaners.",
                    "Repairs. Air. Power. Checks.",
                    "Fix things. Don't ask for more."
                    ),
                (
                    "Nourishing my Obsessive-Compulsive Disorder, that's my job <smiles>. And tinkering.",
                    "Running around, checking life support. Repairs. Not here to clean your room. And those rumbas"
                    " are *ours*.",
                    "Keeping us all alive. Not here to make you a sandwich.",
                    "The maintenance of the settlement. Repairs, devices, checks, the air and the power.",
                    "I keep the devices working and the air where it should be. Nobody thanks us until it breaks.",
                    "Well, we are the ones who send our filth to the hydros, that's for starters <laugh>.",
                ),
                (
                    "Checking the life support, making usual repairs of everything possible, commanding the rumbas,"
                    " keeping stock until some sucker of a meteoroid makes a leak and our water goes away.",
                    "Keeping you all alive here <laughs>. Running around, checking everything. Not your servant,"
                    " not wipe your ass, not your cook. But if a pipe bursts in your room, I'm the one.",
                    "Not a cute job, a useful job. We check the air, water, power, devices, repair before things"
                    " break because it's easier to work when you are alive.",
                    "I love it when I am done and everything is tidy. OCD, yes? Maybe. I'm proud when everything"
                    " works the way it should.",
                    "Most people only notice us when something is wrong. I'd like them to notice when everything is"
                    " fine, but that's not how it works, is it?",
                ),
            )
        if soc < 20:
            return my_random.choice([
                "Maintenance. Not cleaners.",
            ])
        if soc < 80:
            return my_random.choice([
                "Base maintenance. Repairs, devices, checks, life support. Not here to clean our room, though.",
            ])
        return my_random.choice([
            "Caring about base maintenance. Running around, checking the life support, devices, repairs. Not "
                "our servants, not to cook for us.",
        ])

    def talk_komisar(self) -> str:
        # Sociability sets the verbosity; loyalty, the tone towards the entity.
        soc: float = self.interlocutor.sociability100
        loy: float = self.interlocutor.loyalty100
        if self.interlocutor.role is roles.CHIEF_KOMISAR:
            very_short, short, long = (
                (
                    ("<Looks away>", "<Shrugs>. Talk, talk."),
                    ("Soft-talking. Keep people in line. Or else.",
                     "Talk, nod, write it down. They call it helping. I call it watching."),
                    ("Making sure everybody 'understands the will of the Community'. Soft-talking, mostly. Else..."
                     " well,"
                     " the polischools are there.",
                     "They say I'm here to help. I'm here to make sure people behave, and I do it with a smile. Try"
                     " me.",
                     "The Community has a way of making people quiet. I'm just the one who makes sure they learn it."),
                ),
                (
                    ("Talk to them. Listen.", "Helping. Mostly."),
                    ("Social engineers and psychologists. We make sure people understand the will of the Community.",
                     "I listen, I advise, and I explain what the Community wants. And I write the reports, of course."),
                    ("Social engineers, sociologists, publicists, historians... that's us, in the Ministry of"
                     " Happiness."
                     " The work is to make sure people understand the will of the Community. We also give personal"
                     " advice, and I'd rather convince than punish.",
                     "Indicate the right channels for a protest, talk with people if they feel bad, and make sure they"
                     " understand what we are doing and why. Protest is allowed, through the right channels."
                     " That's the deal.",
                     "Some people come to me angry, some ashamed. Most leave calmer than they arrived. That's not"
                     " magic,"
                     " it's listening, and it's the Ministry's method."),
                ),
                (
                    ("Helping people. Every day.", "Friend and helper."),
                    ("Friendly advice about the will of the Community and our role in it. Help with personal problems.",
                     "I help people with their problems and explain what the Community is for. Friend first."),
                    ("The work is to be a friend and a good psychologist. People come to me with personal problems, and"
                     " I help them see their own place in the Community. We use what we know about the mind to convince"
                     " and befriend, never to force anybody.",
                     "We work for the Ministry of Happiness, with the sociologists and the historians. If someone feels"
                     " bad, they come to me first. I'd rather they came to me than to the Ministry of Protection.",
                     "People often come to me about their children, their loneliness, the neighbours who don't help. I"
                     " listen, I explain the Community's view, and I help them find the next step."),
                ),
            )[0 if loy < 20 else 1 if loy < 80 else 2]
            return self.talk_of_own_role(very_short, short, long)

        if soc < 20:
            if loy < 20:
                return "<Looks away>"
            elif loy < 80:
                return "<Shrugs> Talk a lot."
            else:
                return "Explain things. Help with problems."
        elif soc < 80:
            if loy < 20:
                return "Soft-talking. Take care that people behave. Or else."
            elif loy < 80:
                return (
                    "Social engineers and psychologists. The job is to make sure people understand the will of the"
                    " Community. But they also often give personal advice."
                )
            else:
                return (
                    "The job is to friendly advice about the will of the Community and our role in it. Also, help"
                    " with personal problems. Be a good psychologist. Friend and helper."
                )
        else:  # noqa: PLR5501
            if loy < 20:
                return "Making sure everybody 'understands the will of the Community'. Usually, soft-talking. Else..."
            elif loy < 80:
                return (
                    "Indicate the right channels for a protest, talk with people if they feel bad, make sure"
                    " people understand the will of the Community."
                )
            else:
                return (
                    "The job is to be your friend <smiles>. Often enough they are asked for personal advice. But"
                    " of course the main tasks is to make sure people understand what are we doing here and what"
                    " the Community is for."
                )

    def talk_major(self) -> str:
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return random.choice(self.unfriendly_rejections(soc))

        from universe.society.politics.expansion_history import SystemHistory
        haven_or_city: str = "city" if self.interlocutor.residency.size >= SystemHistory.SIZE_OF_CITY else "haven"
        if self.interlocutor.role is roles.MAJOR:
            return self.talk_of_own_role(
                (
                    "Ask if you need something.",
                    "I keep the place running.",
                    "Dealing with higher ups. Never funny.",
                    "The Community is nice. But I live here.",
                    "Good years, bad years. Same job.",
                    "Funerals are hard.",
                    "Reckless pilots can crash into us. Watch your juice.",
                ),
                (
                    "We are elected by the people here, to organise things. We speak for the"
                    f" {haven_or_city} towards higher authorities, and we elect them too.",
                    "The Komisariat doesn't think local so much, so we have to negotiate. It's normal."
                    " If something is unreasonable, we escalate.",
                    f"Good years, the {haven_or_city} grows. Bad years, people need you. Both are part of the job.",
                    "The best part is when people come back after leaving for work or study.",
                    "Reckless flights can hit us. Think about the people here when you decide how much juice you pump.",
                ),
                (
                    f"We are elected by the people here, to organise things around. We represent the {haven_or_city}"
                    " towards higher authorities, but also elect them.",
                    "We are local. The Komisariat is mostly not. It is just natural we are forced to negotiate"
                    " sometimes. It's not a big deal, we can escalate if something is unreasonable.",
                    f"In good years, you see the {haven_or_city} grow and that's fantastic. But in bad years is when"
                    " people really need you and this can also be rewarding in its own way.",
                    f"After some time, it is hard not to see this as 'your {haven_or_city}'. You learn every corner"
                    " of it, you know the people, you get proud of what they do.",
                    "Death hits you hard. At some moment, you just must stop going to all funerals. You explain this"
                    " to people, before anybody else dies. They usually understand.",
                    "You know what's the most beautiful thing? When people who had to leave because of jobs or"
                    " studies, come back. It's so nice to see them again! And they come because they want to, nobody"
                    " is forcing them. And sometimes with their beloved ones and kids. That's really sweet.",
                    "Impacts. And no, not only meteorites. Also reckless pilots who end up crushing against us because"
                    " they took too much juice. Be careful when you fly around, pilot. Think about the people here.",
                ),
            )

        if soc < 20:
            return "The boss here."
        if soc < 80:
            return (
                "A major coordinates a settlement, when they are big enough."
            )
        return (
            "When a settlement is large enough, people move there to stay with their families. Then, a major is"
            " elected."
        )

    def talk_protection(self) -> str:
        # Only sociability matters here: it sets the verbosity.
        soc: float = self.interlocutor.sociability100
        is_sec = self.interlocutor.role in (
            roles.SECURITY,
            roles.LIEUTENANT,
            roles.CHIEF_CAPTAIN,
            roles.CHIEF_COMMANDER
            )
        if is_sec and (random.random() < 0.5 or self.interlocutor.role is roles.SECURITY):
            return self.talk_of_own_role(
                (
                    "Keep the peace.",
                    "Watch. Wait.",
                    "Step in if needed.",
                    "Handle conflicts.",
                    "Protect."
                ),
                (
                    "We break up fights before they escalate. Talking first, always.",
                    "We are here so nobody gets hurt. We try to de-escalate first, always.",
                    "We use violence only when everything else has failed.",
                    "We handle conflicts. We are trained to de-escalate, but also for violence.",
                    "There are no 'mysterious murders' here <laugh>. Serious crime is rare.",
                ),
                (
                    "The officers handle the conflicts. Trained to de-escalate, but ready to do what it takes. Force is"
                    " the last resort. Usually people do the right thing anyway, if not out of the kindness of their"
                    " hearts, at least to keep their reputation. Nobody wants to be called 'Citizen' again.",
                    "I walk the square and see the fights before they start, and I talk people down. Most of the time"
                    " it works. The rest of the time... well, we train for that too.",
                    "When there's a fight, the first thing I do is listen to both sides. Sometimes that's all it takes."
                    " Sometimes it isn't, and then I do what has to be done.",
                    "This is not a soap opera, so we're not all the time running around and resolving mysterious"
                    " murders <laugh>. Serious crime is rare. Maybe because this is Those-Who-Share. Theft does"
                    " not make a lot of sense here, does it?",
                    "Sometimes we get a call. You would not expect what an attentive janitor, a builder, a gardener,"
                    " can realise about somebody who is not doing their job.",
                    "Life is not a soap opera, but forensics is sometimes really necessary. Grim job, that one. More"
                    " often than not, it is pure negligence what can cost a life. We all have a responsibility here.",
                    "You know what astonishes me from foreigners in the soap operas? The crimes! They have invented"
                    " so many crimes! 'counterfeiting'! 'duel break'! 'robbery'! 'disrespect'!"
                    " And what the hell is 'insider trading'!?",
                    "When I look outside, I think we have it simply here. People brawl. Yes, sometimes even kill."
                    " But have you checked the crimes in the soap operas? That's creativity! 'infidelity'! 'fraud'!"
                    " 'pretension'! 'misleading advertising'! And what the hell is a 'cartel'!?",
                ),
            )
        if self.interlocutor.role is roles.LIEUTENANT:
            return self.talk_of_own_role(
                (
                    "We have our people.",
                    "Thinking the unthinkable.",
                    "Keeping the patrols working.",
                ),
                (
                    "We coordinate our security staff. We check how they work and we go to patrol with them.",
                    "Are you gonna ask me about weapons? Yes, we have the lethal stuff. But we don't have to like it.",
                    "The whole structure depends on the Ministry of Protection, including the gunners. Check for"
                    " uniforms.",
                    "Yes, the captain can veto our election, but it does not end there and does not happen often,"
                    " believe me.",
                    "Illegal orders? Damn, then we *have* to disobey and call immediately a Komisar.",
                    "I served in a Mobile Defence Platform. Our job there is to imagine the horrible.",
                ),
                (
                    "We coordinate security staff. Organise patrols, keep everybody updated, check that they are"
                    " doing what they are supposed to do. And of course we patrol ourselves.",
                    "A lieutenant has no gunners, did you know that? They are graduated hithels, after all."
                    " You must be a captain to outrank *those* chaps.",
                    "Are you going to ask me about weapons? Some people are fascinated with weapons. I was, myself."
                    " In training they take that out from you. With very effective psychology, believe me.",
                    "We are middle management. Rank-and-file security, then us, and then together with the gunners"
                    " all to the captain, commanders, generals, Minister of Protection.",
                    "Yes, it's true, after an election the captain can veto the result, but then we can call the"
                    " Komisariat, the captain must present solid arguments, he risks a lot of reputation... does not"
                    " happen often. There was no discussions when I was elected, for example.",
                    "We know what is expected from us, we are disciplined. Even against an illegal order, I would first"
                    " indicate the fact, give the captain a chance to reconsider before I call the Komisariat.",
                    "Yes, you will find us in the Mobile Platforms too. I served in one. Here we have to think"
                    " bad stuff like murder, sabotage, brawls. There, we have to think the Reeturn. Yes, that Reeturn."
                    " No, we are not ready. The EAF is ready, that's why we share with them. But we are ready to get"
                    " ready.",
                    "In the portal bases we have to think the horrible. The really horrible. Terrorist attacks, or a"
                    " civil war with UniDiv or The Throne.",
                    "Someone said that security is 'very boring, then hysterical' <laugh>. It is so. You prepare and"
                    " and are ready, and the boring days are the good days.",
                ),
            )
        if self.interlocutor.role is roles.CHIEF_CAPTAIN:
            return self.talk_of_own_role(
                (
                    "We are the ones with uniform.",
                    "Yes, I am in charge.",
                    "Security and gunners, both.",
                    "Ready for the bad and the horrible.",
                    "Ready for a Reeturn? No.",
                    "Don't get into trouble.",
                ),
                (
                    "We are the ones in uniform <laugh>. That's my people, the lot of them. And I love them.",
                    "Uniform people. We are a strange lot, I tell you. Thinking bad, horrible, unthinkable things."
                    " Then helping you when your domouse escaped.",
                    "I am in charge of security and gunners. Almost an administrative job. If not by the things we"
                    " must be ready to face.",
                    "We are the little Ministry of Protection in your place. We do our best.",
                    "If you ask me if we are ready to... Reeturn. No, we are not. But we will get ready, and until"
                    " then the EAF must hold.",
                    "Getting nervous, yes? Rumours again. New militarists, our Preppers... if UniDiv goes bust,"
                    " nobody knows what is going to happen.",
                    "I am glad I am here, really. I served in a Mobile Defence Platform is really not fun. Builds"
                    " reputation, though.",
                    "How is it, in an MDP? Well. We have to think civil wars, terrorist attacks, the disintegration"
                    " of UniDiv crashing in our shores. It's... tense.",
                    "Honestly, Lieutenants do almost all the work here. Sometimes I feel like a bureaucrat. Then I"
                    " organise a drill <laugh>.",
                    "When I was elected I thought this would be harder, to be honest. On the other side, you have to"
                    " read things. Things you wish you did not know.",
                    "Illegal orders? You mean really, like overreach? I'd arrest the Commander myself.",
                    "Tamper with your autopilot, get too near a structure, and we will shoot you down. I mean it. You"
                    " know how fragile those domes are?"
                ),
                (
                    "I command the people in uniform, roughly speaking. Security officers and lieutenants, gunners"
                    " even pilots if necessary. Yeah, we are not all graduated, but at this level you do get"
                    " training as good as any normal hithel.",
                    "Well, it's Ministry of Protection for us. Security in havens, cities and bases, patrols, MDPs and"
                    " the critical point of the base - but The Network has its own structure, I depend on our stellar"
                    " commander.",
                    "The hardest task? Well, rogue Polyvalents, I would say. I am sorry, but if you spend all your time"
                    " telling people they should do all by themselves, some will start getting serious weapons. And"
                    " we cannot have that, can we?",
                    "Being elected as captain has sure enhanced my views. When I was rank-and-file I never thought"
                    " about industrial espionage from UniDiv corporations. Here, I must. You know? We command people"
                    " who do not even know we command <dry smile>.",
                    "Yes, it can be a bit like a hithel. Or even more than a bit. But when you reach this position,"
                    " you have been briefed on that like hell, I assure you. Maybe from a particular perspective, but"
                    " still. And on need, I can ask a Gunner.",
                    "Ha ha! What do you want, me barking orders? You are thinking soap operas, not us. I start to"
                    " treat people like shit, I lose the next elections, and that was it. No, no... we listen, we"
                    " think, then we decide. Seriously, I wonder sometimes why the soldiers in the soap operas do not"
                    " shoot their officers in the back. Maybe in reality, some did.",
                    "We are the ones in uniform <laugh>. That's my people, the lot of them. Yes, we are dark sometimes,"
                    " some of us are hithel, but we drill together, we care about each other. I love them all, damn"
                    " be my heart <somebody behind makes a thumbs-up>.",
                    "The contrast, yes? We help you with your escaped domouse. We bring you your kiddo lost in the"
                    " gardens. We tell travellers where is the best coffee. Then we go to our barracks and study"
                    " how to survive a nuclear attack.",
                    "I am in charge of security, gunners, even pilots. Almost an administrative job, you could tell."
                    " If not by the things we must be ready to face.",
                    "We are the little Ministry of Protection in your place, no? We do our best, really. Here, you are"
                    " safe.",
                    "That. Well. If you ask me if we are ready to... Reeturn. No, we are not. But we know exactly"
                    " why, and how to open the seals and enter the codes, and start getting ready in the moment"
                    " a damn ET shows its ugly face. The EAF would not be alone for long. All Protections along the"
                    " network are like that.",
                    "Getting nervous, yes? Rumours again. Neomilitarists, our Preppers, Polyvalents radicals... if"
                    " UniDiv goes bust, nobody knows what is going to happen. But that is exactly our job. To prepare"
                    " for the worst and hope for the best.",
                    "I am glad I am here now, really. I served in a Mobile Defence Platform and it is really not fun."
                    " we drill full civil war there, nukes included. We, we being also in the receiving end, don't"
                    " look surprised. In reality, nobody knows. But it builds reputation. I think it's a reason why"
                    " I got elected.",
                    "How is it, in an MDP? Well, we make much more drills. We think civil wars, terrorist attacks, the"
                    " disintegration of UniDiv crashing in our shores. It's... tense. And no, I know some Polyvalents"
                    " myself, you won't hear me talking shit about them, they only want some good old spirit of the"
                    " Founders. And when a Captain tells you *that* we have really got too bureaucratic.",
                    "Honestly, Lieutenants do almost all the work here. Sometimes I feel like a bureaucrat. Then I"
                    " organise a drill <laugh>. But for Protection, you know, boring times are good times.",
                    "When I was elected I thought this would be harder, to be honest. On the other side, you have to..."
                    " you read stuff. You learn stuff. What we do, ok, but also what we must be ready to do. And that"
                    " is... ok, enough about that.",
                    "What would I do if I get illegal orders? Well, stand my ground. The commander can go discuss"
                    " that with the Komisariat, I won't move a finger until I have the ok from all sides.",
                    "You are a pilot, so one plea: do not tamper with your autopilot. Do not get too near too fast"
                    " to places with somebody is inside. We really do not want to kill you. But unfortunately you"
                    " would not be the first one.",
                ),
            )

        if soc < 20:
            return "Handle conflicts. Protect."
        if soc < 80:
            return (
                "Security officers, captains and more are part of the Ministry of Protection."
                " You have to wear uniform."
            )
        return (
            "Security officers handle the conflicts. Trained to de-escalate, but ready to do what it takes."
            " Then come the officers: lieutenants, captains and so on, all  depend on the Ministry of Protection."
        )

    def talk_researcher(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: the length of the answer. The option is drawn from the
        # person's seed, so each person keeps their own.
        my_random: random.Random = random.Random(seeds.derive(self.interlocutor.seed, 'researcher'))
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return my_random.choice(self.unfriendly_rejections(soc))
        if self.interlocutor.role is roles.RESEARCHER:
            return self.talk_of_own_role(
                (
                    "Trying to be practical.",
                    "Cartography. We look around.",
                    "Mineralogy. I like minerals. They don't talk <looks at you>.",
                    "I love bugs <stares at you>. Crawling ones.",
                    "Botanic. Plants don't talk.",
                    "Historian. Languages. Ironic, I guess.",
                ),
                (
                    "I test what the miners bring. Samples, measures, numbers. Useful is what counts here.",
                    "Scans are very useful. We must know what is out there, and it is every time something different.",
                    "Cartography. You see those 'scan this, scoop that' missions in the board? That's us.",
                    "I am a biologist. Keep plants, insects and noninses healthy, develop new ones.",
                    "We try to understand every planet. And in a sense, every planet is a universe. You cannot imagine"
                    " how different every single one is from any other - moons included.",
                    "Sociology is a humbling science. Our society is not perfect, and must always doubt our"
                    " assumptions.",
                    "Defensive memetics. We have a LOT of work with those soap operas!",
                    "My field is Hithely. Pure mathematics meets games theory meets psychology meets morality. All"
                    " to guide that 'human in the loop'.",
                    "I am an historian. My field is the Militarism, from its rise in 390 to the Exterminating War"
                    " in 501. I do not handle the War itself, there's enough people for that.",
                    "It's history for me. The times of the glorious and horrible Exterminating War, but also the much"
                    " more inspiring Rush. I talk like a Throner, yes? <laugh>",
                ),
                (
                    "Biology, in my case. We try to keep the noninses healthy, develop new species, also plants in"
                    " collaboration with the farmers. Speak with the farmers. They can tell you a lot of things.",
                    "Cartography. People outside the field tend to think every rocky planet is more or less the"
                    " same, maybe saving the ice ones. In reality, every planet has its own singular story, depending"
                    " on so many factors that you will never, ever, find two planets which are really 'the same'.",
                    "Mineralogy. If you started as a miner, you know what I am talking about. Those missions about"
                    " strange rocks, yes? Trying to find the best places. We need those platinum-group minerals"
                    " but also REEs, nickel-iron alloys, gallium, magnesium, silicon, aluminium, organics and more.",
                    "Geology. You rarely see them from the surface, but once you start digging, there are fantastic"
                    " things under the surface. And the places we dig our cities in, even the outposts, are never"
                    " random.",
                    "Materials. We do have some engineers here, our job is very connected with theirs, but for the"
                    " fundamentals, they come to us. To be honest, also when we must apply the discoveries from UniDiv",
                    "It is a high call to try to understand how to bring us all together in a better way. The dangers"
                    " and the disadvantages of our very way of living. It is humbling. We learn to respect other"
                    " societies. But it is a necessary job, also to protect us from external influence. Only we are"
                    " aligned with us.",
                    "Memetics is a wide field, it's not all about 'the three this' and 'the five that' <laugh>. And"
                    " we can only go so far... people need their identity, their creativity, they must be able to"
                    " question anything. It is ironic that the societies which let corporations inject propaganda or"
                    " which relentlessly tout the glory of theirs in primary school, dare to accuse us of"
                    " brainwashing.",
                    "For us, the human mind is bigger than the stars. A simple human brain has more complexity than a"
                    " whole stellar system. And we understand some things... we do this, it reacts that way. But what"
                    " is really inside? We get glimpses sometimes. We are far away from understanding a single mind.",
                    "Reconstructing history PosDis is sometimes hard, but not impossible. Not only the Alpha"
                    " adventurers or the civil war, even the Charismatic Revolution has some documents. But... PreDis?"
                    " That's really hard. Digital archives got corrupted, lots of knowledge is lost. Was there really"
                    " a Democratic Popular Republic which was no democracy, not popular and not a republic? Who was"
                    " President Hitler Stalin? Maybe we will never know.",
                    "I am an historian. My field is PreDis, the history on Earth and the Alpha and the two colonies."
                    " It is a huge field, thousands of years of history of a full planet much larger than the Moon."
                    " You would not believe how much we lost with the Disaster.",
                    "I am an historian. My field is the Disaster to the Charismatic Revolution. Dark times and few"
                    " records. They had a Rush of their own, in the first generations. For a while they could use"
                    " PreDis technology. The first generations were very different from each other, and the"
                    " Proto-Surnemalism was very different from what happened later.",
                    "I am an historian. Second century. From Carela... Carelia is the city, she was Carela... to the"
                    " rise of Elitism, Saganism... that's the early Militarism... to the Concessions, Sanchez"
                    " Shilnikov and the rest.",
                    "I am an historian. Third century, basically, the golden age of Militarism, the expansion around"
                    " the moon, the first semi-transparent domes... that kind of stuff. In a way, those years the"
                    " whole mankind was strangely similar to our Community. Chen-Ning was the end, of course. 290.",
                    "I am an historian. Fourth century, well, from Chen-Ning to the Surnemalism you and me would"
                    " recognise, and the emergence of Federalism. Yes, that Federalism, 'Cultural Parallax' is from"
                    " that time, you thought it was older, yes?",
                    "It's history for me. I specialise in the war, the Exterminating Mother's War, and"
                    " the Rush. But you must study the brutal conflicts between Federalists and Militarists in the"
                    " years prior to understand how this affected us. We were on the brink of a civil war"
                    " when she appeared.",
                    "I am an historian of our Community. Starting with Catherine Fan... by the way, it's Catherine,"
                    " not really 'Kaiselin'... to the Diversification and then, well, current affairs. From an"
                    " historical perspective. I try to remain neutral but, let's say, I am no Prepper.",
                ),
            )
        if soc < 20:
            return my_random.choice([  # TODO: Bring this into the wiki - sciences.
                "Cartographers. Politicians. Biologists.",
                "Psychologists. Nanologists. Geologists.",
                "Mineralogists. Memeticists. Philosophers.",
                "Historians. Mathematicians. Sociologists.",
            ])
        if soc < 80:
            return my_random.choice([
                "From pure scientific theory to engineering research. But it must have some use.",
                "From pure scientific theory to engineering research. But more of the latter.",
            ])
        return my_random.choice([
            "Well, they study everything, yes? From the nanologists designing new materials to the the politicians"
            " investigating how we can organise better. Biologists, memeticists, cartographers... talk with them,"
            " every one has a story to tell, specially the historians.",
        ])

    def talk_ringmaster(self) -> str:
        # Sociability sets the verbosity; loyalty, the tone towards the entity.
        soc: float = self.interlocutor.sociability100
        loy: float = self.interlocutor.loyalty100
        if self.interlocutor.role is roles.RINGMASTER:
            very_short, short, long = (
                (
                    (
                        "I run this.",
                        "I'm the boss."
                    ),
                    (
                        "I run the system. Someone up there decided this one needs one like me <grins>.",
                        "Yes. Strange, yes? But so it is in Those-Who-Share. You never know."
                    ),
                    (
                        "We are the little kings here <laugh>. No, seriously. Ringmaster is a hell of a thing."
                        " I still cannot believe they chose *me* for it. But how could I say no?",
                        "We are a crazy bunch, I can tell you. When the system gets big enough, we go. Until then,"
                        " we manage it. No, not the portal base - the whole system.",
                        "The Ministry of Expansion decided to accept me as Ringmaster. Their mistake <laugh>."
                        " No... seriously, of all possible jobs, this one is actually very cool."
                     ),
                ),
                (
                    (
                        "I answer to the Ministry. Not to you.",
                        "I answer for this system.",
                        "Managing until we grow enough.",
                    ),
                    (
                        f"I am responsible of the whole system, {self.interlocutor.address(self.player, True)}.",
                        "I am a specialist of the Ministry of Expansion. I handle this whole system until it can"
                        " stand alone.",
                        "The train stops here, yes? I am responsible of the whole stellar system. But only for"
                        " a while.",
                        "After this one? I have risked my life long enough. After this one, it is retirement for me.",
                        "After this one... go to the next. If I still can. The void calls me.",
                    ),
                    (
                        "We came with the portal, that's why the name is 'Ringmaster'. We crossed the vacuum with it,"
                        " we cared about it until it arrived here. If the ring breaks mid-travel, we are dead, there"
                        " is no other way to put it. Once here, we try to make sure this stops being so.",
                        "We come with the ring, and do not leave until the system can basically provide for itself."
                        " Then come the majors, and the portal base become a Defence base. A Commander then relieves"
                        " me.",
                        "Somebody had to watch over the portal ring as it travelled. The lives of people, too: no"
                        " portal can travel with all the supplies you need to build and keep the portal base."
                        " We see it grow, from zero. It is beautiful.",
                        "I am the coordinator of the expansion effort in this system. It is heavy, sometimes. But the"
                        " Ministry trusts me, and I try to deserve it.",
                        "We are solitary nerds put in charge of thousands of lives. Do not ask me how it works, but"
                        " it does."
                     ),
                ),
                (
                    (
                        "I came with this <point around>.",
                        "We are the edge of our Community, burning with hope.",
                        f"Yes, me. What do you need, {self.interlocutor.address(self.player, True)} ?",
                    ),
                    (
                        "We crossed the interstellar void with the portal ring at our backs. Then we seed the system"
                        " with humanity and purpose. It is beautiful.",
                        "I am responsible for the whole system now. It's a high burden, now more than ever. But my job"
                        " is almost done. Majors will be elected, a Commander will come, and it will be again a small"
                        " crew for me, a new ring and the void again.",
                        "Ministry of Expansion. Yes, there is not a lot of us. No false humility here... crossing the"
                        " space between the stars is no easy task.",
                    ),
                    (
                        "A very important post. Main responsible of the whole stellar system in development. A"
                        " Commander takes over later and turns it all to protection, but during the settlement phase I"
                        " am the highest authority here, and I answer only to the Ministry of Expansion.",
                        "I carry the expansion of this system on my shoulders. Every settlement, every new haven, every"
                        " ship that arrives comes through me. Heavy, yes. But somebody has to carry it, and I am"
                        " proud of my role.",
                        "Every settlement of this system will be carefully decided. And I do not decide alone, but the"
                        " train stops here. This is my last task. After that, retirement, this time. I could not do"
                        " this all over again, it is enough.",
                        "Few people understand what you feel when the rings separate, and you and your team of builders"
                        " wave the Network goodbye to cross the space between the stars. The first chamber slowly"
                        " growing while we accelerate... the embryo of the portal base you see now around you."
                     ),
                ),
            )[0 if loy < 20 else 1 if loy < 80 else 2]
            return self.talk_of_own_role(very_short, short, long)

        if soc < 20:
            if loy < 20:
                return "Bigwhigs. Careful."
            elif loy < 80:
                return "Main coordinator. Answer to Ministry only."
            else:
                return "Responsible of all this. Heavy burden."
        elif soc < 80:
            if loy < 20:
                return "They are bigwhigs, the supreme bosses of the stellar system. Fiercy loyal."
            elif loy < 80:
                return (
                    "The main coordinator of the expansion effort in this system. Depend directly from the Ministry."
                    " Later, a Commander takes over."
                )
            else:
                return (
                    "Important job. Main responsible of the stellar system in development, depending only on the"
                    " Ministry of Expansion. Chosen very carefully."
                )
        else:  # noqa: PLR5501
            if loy < 20:
                return "They are the ones taking the decisions here. Kinglets in their turf. Fiercy loyal."
            elif loy < 80:
                return (
                    "Coordinate this system, until cities are established and a Commander takes"
                    " over. Depend directly on the Ministry of Expansion.\n\n"
                    " Chosen very, very carefully."
                )
            else:
                return (
                    "A very important job. Main responsible of the whole stellar system in development. Later, a"
                    " Commander takes over and makes it all about security, but during the settelment phase it is"
                    " the highest authority available, and responds only to the Ministry of Expansion.\n\n"
                    " It is to carry a very heavy burden for the Community."
                )

    def talk_smith(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: the length of the answer. The option is drawn from the
        # person's seed, so each person keeps their own.
        my_random: random.Random = random.Random(seeds.derive(self.interlocutor.seed, 'smith'))
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return my_random.choice(self.unfriendly_rejections(soc))
        if self.interlocutor.role is roles.SMITH:
            return self.talk_of_own_role(
                (
                    "Ore in. Metal out.",
                    "Ore in. Pieces out.",
                    "Hot metal. Heavy work.",
                    "Tough work. Tough people.",
                    "Hithel or not - you sweat.",
                ),
                (
                    "For me, the clanking sound of heavy metal is like music.",
                    "Take the ore the miners bring and turn it into standard materials. Tough work.",
                    "I melt and shape what the miners bring. Standard parts, nothing fancy.",
                    "Ore comes in, usable material goes out. Standard sizes, so everything fits everywhere.",
                ),
                (
                    "To take ores from miner pilots, from our own mines, from scavengers. We are chemists, we are"
                    " conjurers. Foundries with the temperature of the corona. What comes out is mostly parts."
                    " the things a 3D printer cannot build.",
                    "The nanotechnological revolution is here. No longer blind tapping, now we understand the"
                    " structures and we are using them. Get ready for new materials - soon. It's a good time to be"
                    " alive.",
                    "We needed centuries to learn to make transparent domes. Now we do the math in seconds. We get"
                    " the theory from UniDiv all right. But we are the ones who build it.",
                    "It's not only melting mind you? It's cutting, smoothing, freezing, shocking, sometimes even"
                    " growing things. And this is mass production.",
                    "Alloys are chaotic. That's what we said, for decades, maybe more. This is changing now, I tell"
                    " we are on the brink of a revolution.",
                    "They say quantity has a quality of its own. When you see one million parts produced in one day,"
                    " you understand that.",
                    "Do us a favour... if you visit us, follow the instructions. And no, you can NOT bring children"
                    " there, this is no hydroponic garden and we have no small suits.",
                    "Every bar I make goes into something else: a ship, a pump, a frame. It's a long chain. I like"
                    " being at the start of it.",
                ),
            )
        if soc < 20:
            return my_random.choice([
                "Foundries, metals, alloys. <Eyes shining>",
                "They smell.",
                "Dangerous job.",
            ])
        if soc < 80:
            return my_random.choice([
                "Foundries as hot as a star's core. They make the parts everybody else uses.",
                "Not only foundries, they use chemical and electrical methods too. They make the domes.",
                "Be careful when you visit them. Do what they say. And don't bring the kids this time.",
            ])
        return my_random.choice([
            "They use raw ore, minerals, rocks but also scavengers and imports, to transform them into parts "
            "or ingots. It is not only melting, they use chemicals. The products go to industry, "
            "construction...",
        ])

    def talk_stevedore(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: the length of the answer. The option is drawn from the
        # person's seed, so each person keeps their own.
        my_random: random.Random = random.Random(seeds.derive(self.interlocutor.seed, 'stevedore'))
        soc: float = self.interlocutor.sociability100
        if self.interlocutor.sympathy100 < 20:
            return my_random.choice(self.unfriendly_rejections(soc))
        if self.interlocutor.role is roles.STEVEDORE:
            return self.talk_of_own_role(
                (
                    "Get used to gravity. Fast.",
                    "Haul stuff. Simple.",
                    "Carry it. Load it. Next.",
                    "Heavy things. Go."
                ),
                (
                    "Move cargo from and to the ships. Never alone. You learn to coordinate.",
                    "Your pal is the most important thing in the whole job. If you can trust them, everything's ok.",
                    "Cargo in, cargo out, some pieces of equipment too. Different things require different handling."
                    " You learn from your senior, then you are the senior.",
                    "I move the mines and the cargo off the ships. A two-person task, and the other one keeps me"
                    " safe.",
                ),
                (
                    "Take cargo from the ship, move the mines. A lonely post, if it weren't for my colleague. We never"
                    " work alone. Too dangerous, with the inertia. A load that slips in a bad burn can take a leg off,"
                    " so we check each other.",
                    "Two of us, always. The inertia is brutal when a load shifts, and nobody wants to be the one who"
                    " lets go. My colleague and I know each other's moves better than our own.",
                    "The mines are heavy and metal is slippery. We learn to read a load before it moves. My"
                    " colleague taught me that, and I'll teach the next one.",
                    "They call us the sith, I have no idea why. I consulted my senior, she also does not know.",
                    "It's a simple job, I can believe that. But you have to pay attention, be careful and know your"
                    " docks, ships and warehouses. Normally for silent people... I am the exception <laugh>."
                ),
            )
        if soc < 20:
            return my_random.choice([
                "Haul stuff. Simple job.",
            ])
        if soc < 80:
            return my_random.choice([
                "Move cargo from and to ships. A solitary job, they say. Not for social people.",
            ])
        return my_random.choice([
            "Take cargo from the ship, some equipment too. A solitary job if it was not for your colleague. "
                "They never work alone. Too dangerous, with the inertia.",
        ])

    def talk_teacher(self) -> str:
        # Sympathy: a brush-off below 20. Sociability: the length of the answer. The option is drawn from the person's
        # seed, so each person keeps their own.
        my_random: random.Random = random.Random(seeds.derive(self.interlocutor.seed, 'teacher'))
        soc: float = self.interlocutor.sociability100
        rising_arr: list[str] = []
        if self.interlocutor.rising == Person.Rising.FAMILY:
            rising_arr = [
                "My teachers were ok. With some exceptions.",
                "I went to good school, it was ok."
                ]
        else:
            rising_arr = [
                "My tutors were ok. With some exceptions.",
                "I lived in a good collective, it was ok."
                ]

        if self.interlocutor.sympathy100 < 20:
            return my_random.choice(self.unfriendly_rejections(soc))
        if self.interlocutor.role is roles.TEACHER:
            return self.talk_of_own_role(
                (
                    "Basic school. Yeah, I know. I just gaze at them. It works. <gazes at you>",
                    "High school. Yeah. They manage with me. I manage with them.",
                    "System Operation. Informatics. I express better in network diagrams.",
                ),
                (
                    "I am a basic school teacher. I just love them little bastards...",
                    "Basic school. Yes, the most powerful nerves of the network. Gunners envy us.",
                    "Basic school. I dare you make me lose my temper. Try me.",
                    "I teach nanology. Yes, the school one. And the fields go whooooosh!",
                    "Xenology. No, it's not dark, it's not like we teach what the Mother did in Mars, your teacher"
                    " was a psycho or something?",
                    "I teach Militarist-Federalist dialectics in the History Faculty. People don't know how near"
                    " we were of civil war at the time. A dangerous lesson to forget, these days.",
                    "I am a politician. Alignment inside complex organisations is my field. In the faculty, yes.",
                    "I teach fractal cartography in the Faculty.",
                ),
                (
                    "I am a basic school teacher. It may be a cliché, but I just think they are sweet. Yeah, hygiene"
                    " can be a hazard, not denying that. We get all kinds of vaccines and checks. But it's worth it.",
                    "Yes, I am a school teacher. I do my job, but parents also should to theirs, yes? When it comes"
                    " to values, we must coordinate. When there's no alignment there... well... bad.",
                    "I teach Evolutionary Equilibrium in the Faculty of Memetics. Sometimes people laugh. Yes, it does"
                    " not exist, but it serves as reference, and for that is invaluable.",
                    "I am a politician through-and-through, my speciality is local administration in big settlements."
                    " Lately I have been studying random selection. Polyvalents? No, I am a politician, I do not mess"
                    " around with public discussions, I must remain neutral.",
                    "I teach behavioural therapy in the Faculty of Psychology here. It's great. They say we have the"
                    " best psychologists of the network, you know, because of synergies with memetics, sociology"
                    " and politics.",
                ),
            )
        if soc < 20:
            return my_random.choice([
                "Teachers, tutors. They're good.",
                "I hated them.",
                "Schools. Collective Homes.",
                ])
        if soc < 80:
            return my_random.choice(rising_arr + [
                "No, of course they have no custodian third.",
                "Some tutors end up getting the custodian third.",
                ])
        return my_random.choice(rising_arr + [
            "Well, there are the ones in schools, others in universities, then the tutors in the collective homes..."
            " some are good, some are bad, but they tend to really care about the kids.",
            "Tutors have the harder task, I'd say. You have to be progenitor, komisar and teacher all at once. But"
            " can also get a unique bond with some kids, which lasts for life.",
            "If you look with attention, you will see that many high administrators are former tutors. This is not"
            " random. They have networks or former kids they educated. This helps.",
            "University teachers get so involved in politics that sometimes you wish they would be more honest about"
            " it and just drop the job. But this is how they get influence, you know?",
            "For me, they are the guys who discover new diseases. By getting infected. Kids are chemical laboratories"
            " with many ways of leaking <laugh>."
            ])

# endregion

# region Promotion
    def promotion_effects(self) -> str:
        """What the one who has the say when the pilot leaves (Settlement.officer_for_leaving) tells and gives a pilot
        who has earned the next step of the promotions (see promotion.py), when the pilot presents themselves to them:
        a better hold, the missions, a better ship. Empty text for anybody else, or when no step is due. The Dockmaster
        sends the pilot here when leaving (SettlementOnLeaving); the questions of the ship offers are replies."""
        step: str | None = promotion.next_step(self.player)
        if self.interlocutor is not self.place.officer_for_leaving or step is None:
            return ""
        ship = self.player.ship
        title: str = self.player.get_title()
        you: str = self.interlocutor.get_player_title() or 'ERROR'
        long_live: str = "Long live the Community.\n\n" if self.interlocutor.loyalty100 > 5 else ""
        text: str = ""
        if step == promotion.STANDARD_HOLD:
            ship.change_cargo_hold(ShabbyTwsMiner.StandardHold)
            text = (
                "You have proven you can do the job without wasting mines.\n\n"
                f"We decided to repair your cargo hold... {you}.\n\n"
                f"{long_live}"
                )
        elif step == promotion.MISSIONS:
            self.player.flags.add(promotion.MISSIONS_FLAG)
            text = (
                "We have spoken about you and think can trust you to do something more than collect ore.\n\n"
                "Anytime you want, check the mission board of any settlement. But be careful you really can"
                " do the thing.\n\n"
                f"{long_live}"
                )
        elif step == promotion.EXTENDED_HOLD:
            ship.change_cargo_hold(ShabbyTwsMiner.ExtendedHold)
            text = (
                f"You are doing the best of your ship... {you}. Really.\n\n"
                "We found a cargo extension you could use.\n\n"
                "Keep doing the good job.\n\n"
                f"{long_live}"
                )
        elif step == promotion.MINER:
            ship.upgrade_to(TwsMiner)
            text = (
                "People were asking why you still have to go around with that piece of..."
                f" no offense intended, {you}.\n\n"
                "We consulted and the Community thinks you deserve a modern THS miner.\n\n"
                "It has better batteries and a connector for solar panels, you can recharge around the sun."
                " If you dare.\n\n"
                "Take care of it, will you?\n\n"
                f"{long_live}"
                )
        elif step == promotion.VERSATILE:
            self.player.flags.add(promotion.VERSATILE_FLAG)
            self.offer(['Yes, please', 'No, thanks.'], self.promotion_versatile_answered)
            text = (
                f"It looks like you have been doing much more than just mining ore... {title}."
                " All according to The Three Aspects, though. Very well!\n\n"
                "Maybe you could use a... more versatile ship, Pilot? One with less cargo capacity, about"
                " the half. But more acceleration and containers for life support. And a bit more robust.\n\n"
                "You decide, Pilot, you know better how you can serve.\n\n"
                f"{long_live}"
                )
        elif step == promotion.HAULER:
            self.player.flags.add(promotion.HAULER_FLAG)
            self.offer(['Yes, please', 'No, thanks.'], self.promotion_hauler_answered)
            text = (
                f"A real miner through and through, yes? Paladin Xi must be proud of you... {title}."
                "\n\nWe have got a Hauler, and we thought this is exactly your kind of stuff. If you want it."
                " It's a real piece, this one. Solid as a rock, food for half a year, and more place for ore"
                " you will never... wait, no, maybe YOU can fill up this guy."
                "\n\nDo you want it?\n\n"
                f"{long_live}"
                )
        elif step == promotion.INTERSTELLAR_CLEARANCE:
            self.player.flags.add(promotion.INTERSTELLAR_CLEARANCE_FLAG)
            text = (
                "I wanted you to come because you have meanwhile done so much here, that people think you can"
                " take a break, if you want. We trust you. If you want to go back home or whatever, you can"
                " use the ship, no need to leave it here.\n\n"
                "Some things, though... first, if you are leaving the system for good, please give away the mine"
                " codes. And also... please be aware I cannot give you clearance to bring the ship outside our"
                " whole territory. This exceeds my authority.\n\n"
                "So... think about it. And if we don't see you again, it has been a"
                " honour to know you.\n\n"
                f"{long_live}"
                )
        return f"\n\n{text.rstrip()}"

    def promotion_versatile_answered(self, answer: int) -> None:
        if answer == 0:
            self.player.ship.upgrade_to(TwsVersatile)

    def promotion_hauler_answered(self, answer: int) -> None:
        if answer == 0:
            self.player.ship.upgrade_to(TwsHauler)
#endregion Promotion

# region Give away mine codes
    def talk_give_away_the_mine_codes(self) -> str:
        """The pilot gives the control of all their mines in this system to the Community. Only the Coordinator and the
        chief are responsible for that; anybody else, the Komisar included, sends the pilot to them."""
        if self.interlocutor.role not in (roles.COORDINATOR, roles.KOMISAR, roles.CHIEF_KOMISAR) + SETTLEMENT_CHIEFS:
            return "Talk to the authorities for that."
        count: int = sum(world.count_own_mines() for world in self.place.stellar_system.get_all_worlds()
                         if isinstance(world, RockyWorld))
        if count == 0:
            return f"You control no mines in this system, {self.interlocutor.get_player_title()}."
        self.offer(["Yes, I am sure.", "Wait, I must think this again."], self.give_away_answered)
        return (
            f"Are you sure? You give away the control of all your {count} mine{'s' if count > 1 else ''} in this"
            " system. We will give the codes to other miners, so for us it's all good. And thanks."
            )

    def give_away_answered(self, answer: int) -> None:
        if answer == 0:
            self.say(self.give_away_done)
        else:
            self.say(self.give_away_declined)

    def give_away_declined(self) -> str:
        return "As you wish, we are not in a rush."

    def give_away_done(self) -> str:
        """All the pilot's mines of the system become 'not theirs'."""
        count: int = sum(world.give_away_mines(self.date_time) for world in self.place.stellar_system.get_all_worlds()
                         if isinstance(world, RockyWorld))
        standing = self.player._standing()
        if standing is None:
            logger.warning("The pilot gave away mines with no standing for this place (see Player._standing).")
        else:
            self.player.adjust_reputation(
                count * standing.entity.exchange_reputation_changes['mines'] * GIVE_AWAY_REPUTATION_SHARE)
        self.flags.append(f"Gave away mine codes {self.place.stellar_system.seed}")
        return f"It is done. The Community thanks you, {self.interlocutor.get_player_title()}."

#endregion

# region Traitor's Path
    def traitor_chance(self, answer: int) -> None:
        if answer == 0:
            self.say(self.traitor_glad_for_you)
        elif answer == 1:
            self.say(self.traitor_maybe_later)
        else:
            self.say(self.traitor_options)

    def traitor_glad_for_you(self) -> str:
        self.interlocutor.adjust_sympathy(-5)
        self.flags.append("Dared talk openly.")

        if self.interlocutor.sociability100 < 20:
            return "<shrugs>"
        elif self.interlocutor.sociability100 < 80:
            return "Cool! Good for you <avoids eye contact>"
        else:
            return "I am glad! Nice for you. Long live! <looks nervous>"

    def traitor_maybe_later(self) -> str:
        if self.interlocutor.sociability100 < 20:
            return "You can tell me later."
        elif self.interlocutor.sociability100 < 80:
            return "Ok. I understand. Tell me if this changes."
        else:
            return "Yeah. I understand. We do what we can. But tell me if one day you can't. I am here for you."

    def traitor_options(self) -> str:
        text: str = ""
        buttons = ["<Accept>", "<Reject>"]
        if self.interlocutor.sociability100 < 20:
            text = "<whispers> Options. Dangerous. But. Interested?"
        elif self.interlocutor.sociability100 < 80:
            text = (
                "<whispers> Well... there are options. But they are... we would be in trouble if someone finds out."
                " Big trouble.\n\n"
                "Are you interested, friend?"
            )
        else:
            text = (
                "<whispers> Yeah. Well... there are options. But we would be in BIG trouble if someone finds out."
                " So... are you still interested? Can I trust you, friend?"
                )
        self.offer(buttons, self.traitor_offered)
        return text

    def traitor_offered(self, answer: int) -> None:
        if answer == 0:
            self.say(self.traitor_instructions)
        else:
            self.say(self.traitor_said_too_much)

    def traitor_said_too_much(self) -> str:
        self.interlocutor.adjust_sympathy(-10)
        self.flags.append("Dared talk openly.")

        if self.interlocutor.sociability100 < 20:
            return "<Says nothing>"
        elif self.interlocutor.sociability100 < 80:
            return "Suit yourself, then."
        else:
            return "Then forget I said anything."

    def traitor_instructions(self) -> str:
        text: str = ""
        if self.interlocutor.sociability100 < 20:
            text = "<whispering> You give me codes. Ore mines. Mines gives Credits. Less ore."
        elif self.interlocutor.sociability100 < 80:
            text = (
                "<whispers> Well... I know somebody. UniDev. You give me the codes of your ore mines. When you"
                " collect, there is less ore. But there are Credits."
            )
        else:
            text = (
                "<whispers> Well... I know someboy. From UniDev. They come as visitors, with excuses, with their ships."
                "\n\nYou give me the codes for your ore mines. From then on, they will... mine less ore. But there will"
                " be cryptos waiting for you. UniDev credits. Accumulate them."
                )
        buttons = ["But what happens then?"]
        self.offer(buttons, self.traitor_what_then)
        return text

    def traitor_what_then(self, answer: int) -> None:
        self.say(self.traitor_what_happens_then)

    def traitor_what_happens_then(self) -> str:
        text: str = ""
        if self.interlocutor.sociability100 < 20:
            text = f"<whispering> {self._chief_title()}. Credits for the ship. He'll hate you. But you'll be free."
        elif self.interlocutor.sociability100 < 80:
            text = (
                "<whispering> When you have... enough money... you go to the"
                f" {self._chief_title()}. You offer him the credits for the ship. He will hate you."
                " But the Community can use those"
                " Credits. You will be a foreigner from then on. And a traitor. But you will be free."
            )
        else:
            text = (
                f"<whispering> When you have... enough money. You go to the {self._chief_title()}. Not anybody else!"
                " You offer him the credits for the ship. In exchange of 'private property' of the ship. He will"
                " hate you. Hell, many people here will hate you. But the hypocrites can well use those Credits."
                " You will become a foreigner with a ship... your own... 'property'... 'personal property'."
                "\n\nThen you can leave. And be free."
                )
        buttons = ["<Give the access codes>", "How much money exactly?"]
        self.offer(buttons, self.traitor_how_much)
        return text

    def traitor_how_much(self, answer: int) -> None:
        self.interlocutor.adjust_sympathy(50)
        self.flags.append("Got mine codes.")
        res = self.interlocutor.residency
        if isinstance(res, Settlement):
            seed = res.stellar_system.seed
            self.player.political_status[political_entity.THOSE_WHO_SHARE].flags\
                .add(f"{SOLD_FLAG} {seed}")

        if answer == 0:
            self.say(self.traitor_codes_given)
        else:
            self.say(self.traitor_say_how_much)

    def traitor_say_how_much(self) -> str:
        text: str = ""
        if self.interlocutor.sociability100 < 20:
            text = (
                "<Whispering> Half a million for a shabby ship, then one, two, three for the best. No extras. Don't"
                " forget that."
            )
        elif self.interlocutor.sociability100 < 80:
            text = (
                "<whispering> Well... half a million for the shabby ship you started with. Then one for a real one."
                " Yeah. That should be enough. If you've got more serious stuff, two million, even three to be safe."
                " Keep no extras. And remember: if they refuse, it is jail for you. Don't take the risk."
            )
        else:
            text = (
                "<whispering> Well... half a million for the shabby ship you started with. Then one for a real one."
                " Yeah. That should be enough. If you've got more serious stuff, two million, even three for a hauler."
                " Take away all extras before you go, give everything away. And remember: if they refuse, it's jail"
                " for you. Don't take the risk."
                )
        buttons = ["<Give the access codes>"]
        self.offer(buttons, self.traitor_ready)
        return text

    def traitor_ready(self, answer: int) -> None:
        self.say(self.traitor_codes_given)

    def traitor_codes_given(self) -> str:
        text = "<whispering> Done. Let's not talk about this ever again. Good luck."
        return text

    def traitor_denounce(self) -> None:
        """What denouncing the smugglers does to the system, whatever the pilot gains from it: the flag, the contact
        arrested (and replaced, see Settlement.imprison), and the disloyal of the system lose sympathy for the pilot."""
        system = self.interlocutor.residency.stellar_system
        self._standing_flags().add(f"{RATTED_FLAG} {system.seed}")
        self.flags.append("Ratted ore smugglers.")

        contact: Optional[Person] = next((
                person for place in system.settlements() for person in place.staff
                    if any("Got mine codes." in lines for lines in person.interactions.values())
                ),
                None
            )

        if contact is None:
            logger.warning(f"The pilot ratted in the system {system.seed} but the contact is not among the staff.")
        else:
            contact.residency.imprison(contact)

        for place in system.settlements():
            for person in place.staff:
                if person.loyalty100 < 20:
                    person.adjust_sympathy(-10 * (20 - person.loyalty100))

    def traitor_sold_codes_here(self) -> bool:
        """Whether the pilot sold the mine codes of the system of the interlocutor's settlement."""
        return f"{SOLD_FLAG} {self.interlocutor.residency.stellar_system.seed}" in self._standing_flags()

    def traitor_ratted_here(self) -> bool:
        """Whether the pilot has denounced the ore smugglers of the system of the interlocutor's settlement."""
        return f"{RATTED_FLAG} {self.interlocutor.residency.stellar_system.seed}" in self._standing_flags()

    def traitor_rat_offered(self, answer: int) -> None:
        if answer == 0:
            self.say(self.traitor_rat)

    def traitor_rat(self) -> str:
        """The pilot rats the smugglers: the mines stop paying credits, the disloyals in the system lose sympathy
        for the pilot, the contact is arrested and replaced, and the pilot gains reputation."""
        has_done_before: bool = any(flag.startswith(RATTED_FLAG) for flag in self._standing_flags())
        self.traitor_denounce()
        self.player.adjust_reputation(RAT_REPUTATION + self.player.credits / 100000)
        self.player.credits = 0
        self.interlocutor.adjust_sympathy(10)

        text: str = ""
        if has_done_before:
            if self.interlocutor.sociability100 < 20:
                if self.interlocutor.sympathy100 < 20:
                    text = (
                        "ANOTHER one!?\n\n"
                        "You attract traitors, yes?\n\n"
                        "Well. You know the procedure."
                    )
                else:
                    text = (
                        "ANOTHER one!?\n\n"
                        "The detective here.\n\n"
                        "Well. You know the procedure."
                    )
            else:  # noqa: PLR5501
                if self.interlocutor.sympathy100 < 20:
                    text = (
                        "ANOTHER one!?\n\n"
                        "Impressive. Such a coincidence. Or you attract traitors. For some reason.\n\n"
                        "Well. You know the procedure."
                    )
                else:
                    text = (
                        "ANOTHER one!?\n\n"
                        "The detective here! You should work for the Ministry of Protection! Ha!\n\n"
                        "Well, well... you know the procedure. Congratulations!"
                    )
        else:  # noqa: PLR5501
            if self.interlocutor.sociability100 < 20:
                if self.interlocutor.sympathy100 < 20:
                    text = (
                        "WHAT!?\n\n"
                        "Fuck.\n\n"
                        "Damn. Ok. You're not in trouble. This time. We take those credits. Criminals are arrested."
                        " You get new codes."
                    )
                else:
                    text = (
                        "WHAT!?\n\n"
                        "Wow.\n\n"
                        "Ok. It's all right. We take those credits. Criminals are arrested."
                        " You get new codes. Thank you."
                    )
            else:  # noqa: PLR5501
                if self.interlocutor.sympathy100 < 20:
                    text = (
                        "WHAT!?\n\n"
                        "Fuck.\n\n"
                        "Damn. Ok, 'hero' <scoffs>. You did the right thing, this time. We will take those Credits,"
                        " we buy things from UniDiv with them. And you get new codes. You can visit your 'friend'"
                        " in prison."
                    )
                else:
                    text = (
                        "YOU DID WHAT!?\n\n"
                        "The detective here! Ha ha ha!\n\n"
                        "Ok, ok! Thank you for your service, Pilot! We will use those credits to buy stuff from"
                        " UniDiv and the asshole will land in jail for some long, long years. Oh, and you need new"
                        " codes for your mines - we will set a trap, but you don't worry about that, just collect"
                        " your ore normally.\n\n"
                        "And again, thank you. This will be known."
                        f" I salute you, you are a real {self.interlocutor.get_player_title()}."
                    )
            text += "\n\n<Hands over new codes for your mines>"
        return text

    def traitor_credits_for_the_ship(self) -> str:
        """The chief is the only one who sells the ship. Only while the pilot has sold the codes and not ratted."""
        if (self.interlocutor.role not in SETTLEMENT_CHIEFS or not self.traitor_sold_codes_here()
                or self.traitor_ratted_here()):
            return "You heard about that? Yes, some filthy traitors do this." if self.interlocutor.loyalty100 >= 20 \
                else "Shhh... dangerous talk. Shut up."
        self.offer(
            [
            "Yes, I am. I want to get out of here. With *my* ship. I've earned that much.",
            "No, no, that was a misunderstanding."
            ],
            self.traitor_sure_answered
            )
        return (
            f"{self.interlocutor.address(self.player, True)}... this is a very serious matter. Are you really"
            " telling me you want to demand 'property' on that ship... betray our principles, abandon the Community?"
            " There is no turning back, then. But if you have somehow managed to get your hands on 'credits'... it"
            " is a problem already."
            )

    def traitor_sure_answered(self, answer: int) -> None:
        if answer == 0:
            self.say(self.traitor_valuation)
        else:
            self.say(self.traitor_ready_to_explain)

    def traitor_ready_to_explain(self) -> str:
        self.offer(
            ["Yes, no problem, I will explain everything.", "Suit yourself. I won't rat anybody."],
            self.traitor_explain_answered
            )
        return (
            "I cannot let that be now, Pilot. Credits are illegal. You will be searched. Are you ready to tell"
            " us everything about this dirty matter?"
        )

    def traitor_explain_answered(self, answer: int) -> None:
        if answer == 0:
            self.say(self.traitor_rat)  # the rat: the same reputation and credits as on the credits talk
        else:
            self.say(self.traitor_refused_to_explain)
            self.traitor_imprisoned()

    def traitor_refused_to_explain(self) -> str:
        return (  # Talked too much, now there is no way back.
            "Your loyalties are misplaced, Pilot. But if you have stolen from the Community, misusing what"
            " we entrusted to you, you will have time to think about this in prison."
        )

    def traitor_valuation(self) -> str:
        """The Ringmaster names the price of the ship, its cargo and its equipment, and the pilot's credits decide:
        enough pays for it; more than two thirds of the price offers to betray the contact for it; less ends the game.
        """
        price: float = self.traitor_price()
        credits: float = self.player.credits
        figures: str = f" (price {price:.0f} credits, the pilot has {credits} credits)"
        logging.info(f"traitor_valuation:{figures}.")
        if credits >= price:
            self.offer(
                    [
                        "You sell me the ship, I sell you the info. Nothing personal, just business.",
                        f"I am not a rat, {self._chief_title()}."
                        ],
                       lambda answer: self.traitor_informing_answered(answer, price))
            return (
                "You leave us with no other option. Such an amount of stolen credits can still help the"
                " Community in a way throwing you in prison does not. But will you tell us who organised this?"
                " If you do, you will be able to keep part of your filthy money."
                )
        if credits > price * 2 / 3:
            self.offer(
                    ["You are... fuck. Ok. I'll tell you all. Just let me free.",
                        "Suit yourself, then. I am not a rat."
                        ],
                    self.traitor_betrayal_answered
                    )
            return (
                "This is a good amount of money. But not enough, traitor. I think we can let it rot, and instead"
                " make justice with you.\n\n"
                "Unless, that is, you are ready to tell us everything about your contacts. Then you could still get"
                " your... 'deal'."
            )
        self.offer(["Wait..."], self.traitor_not_enough)
        return (
            "... and you think that compensates us for everything? The faith we put on you, the years of education,"
            " the ore you have stolen, breaking our laws? You should have solicited exile instead. We would have"
            " respected that. What you have done... is just a crime."
            )

    def traitor_informing_answered(self, answer: int, price: float) -> None:
        """With enough credits: informing on the criminals (no reputation gain) pays only the price, and the pilot keeps
        the rest. Without it, the whole of the credits go."""
        if answer == 0:
            self.say(self.traitor_informed)
            self.traitor_denounce()
            self.traitor_sell_ship(price)
        else:
            self.traitor_sell_ship(self.player.credits)

    def traitor_informed(self) -> str:
          # A player usually does not see this, the game over dialog hides it.
        return "Good. At least this social disease will be contained."

    def traitor_betrayal_answered(self, answer: int) -> None:
        if answer == 0:
            self.say(self.traitor_betrayal_accepted)
            self.traitor_denounce()
            self.traitor_sell_ship(self.player.credits)
        else:
            self.say(self.traitor_betrayal_refused)
            self.traitor_imprisoned()

    def traitor_betrayal_accepted(self) -> str:
        return "A wise decision as your last here, traitor. We will honour our part of this agreement."

    def traitor_betrayal_refused(self) -> str:
        return (  # Money was not enough, won't rat.
            "Your loyalties are misplaced, Pilot. But after stealing from the Community, misusing what"
            " we entrusted to you and betraying everything we stand for, you will have time to think about this"
            " in prison. You should have simply demanded exile instead, if you hated us so much."
        )

    def traitor_not_enough(self, answer: int) -> None:
        self.traitor_imprisoned()

    def traitor_price(self) -> float:
        """What the ship, its cargo and its equipment are worth now, in credits.
        Fuel, energy and maintenance do not count."""
        ship = self.player.ship
        prices: dict[str, float] = political_entity.UNITED_DIVERSITY.exchange_reputation_changes
        hold = ship.cargo_hold
        total: float = ship.PRICE_AT_700
        total += sum(getattr(hold, key) * prices[key]
                     for key in ('air', 'water', 'food', 'sealing_pack', 'repair_kit', 'mines', 'scraps', 'ore',
                                  'raw_water'))
        if ship.has_scoop:
            total += prices['scoop']
        if ship.has_solar_panels:
            total += prices['solar_panels']
        heat_shield_key: Optional[str] = {
            ship.HeatShield.HeatShieldOne: 'heat_shield_1', ship.HeatShield.HeatShieldTwo: 'heat_shield_2'
        }.get(ship.heat_shield)
        if heat_shield_key is not None:
            total += prices[heat_shield_key]
        return at_date(total, self.date_time)

    def traitor_sell_ship(self, cost: float) -> None:
        """The pilot pays `cost` credits and owns the ship: the end of the game for this version. The rest of the
        credits stay with the pilot.
        OPEN when international travel is implemented, teleport the pilot outside the borders instead of game over.
        """
        self.player.adjust_reputation(- self.player.reputation - 100)
        self.player.credits = round(self.player.credits - cost)
        self.player.flags.add(OWNER_FLAG)
        self.player.game_over(
            "You are finally free from Those-Who-Share. They escort your ship to the border and leave you here."
            " In a sense, it is only now that your adventures begin.\n\n"
            "DEVELOPER NOTE: I have not implemented international travel yet. Keep the last savegame so that you can"
            " use it when I do. And better tell me: eduardo.silva.lopez@hotmail.com"
            )

    def traitor_imprisoned(self) -> None:
        """The pilot is imprisoned for good: the game is over for this version."""
        self.player.game_over(
                "They contraint you, they send you in a shuttle to the inner systems, and then you are"
                " assigned a labor camp, where you will reflect about your decisions."
            )

# endregion

# region Auxiliar methods

    def _standing_flags(self) -> set[str]:
        return self.player.political_status[political_entity.THOSE_WHO_SHARE].flags

    def unfriendly_rejections(self, soc: float) -> list[str]:
        """The unfriendly rejections the person may say at random, by sociability: curt ones, then ones that remind the
        pilot of what they did (someone is refused only when the pilot did something terrible in their eyes). Add more
        to a band."""
        if soc < 20:
            return [
                "Leave me alone.",
                "Leave me alone, Pilot.",
                "Just leave me.",
                "Fuck off.",
                "Bugger off.",
            ]
        elif soc < 80:
            return [
                "You. What do you want?",
                "Oh, no, leave me alone.",
                "Oh, it's you again. Why don't you go bother someone else?",
                "Leave me alone, Pilot. You've done enough.",
                "You. What do you want? Don't you think you have done enough?",
            ]
        return [
                "Yes, I know who you are. And I know what you have done. But... no. Just leave me alone, ok? Sorry.",
                "Oh, no, don't approach me, ok? I don't want troubles and you have done enough. Just leave me alone.",
                "Bugger off, will you? I know what you did. Nobody wants to talk with you.",
        ]

    def talk_political(
        self, topics: PoliticalTopics, friend_topics: PoliticalTopics, generic: tuple[PoliticalTexts, ...],
        own_entity: bool, praise_guarded: bool,
    ) -> str:
        """The shape of the political talks. Below sympathy 20 a brush-off. Otherwise the topics, drawn at random and
        weighted by their score (no repeats); the friend topics from sympathy 80 on. The number of topics grows with
        sociability, and each topic after the first is bound to the one before. Under sociability 20, one short line,
        from a topic or from `generic`."""
        soc: float = self.interlocutor.sociability100
        sym: float = self.interlocutor.sympathy100
        if sym < 20:
            return random.choice(self.unfriendly_rejections(soc))
        tone: int = self.political_tone(own_entity, praise_guarded)
        pool_topics: PoliticalTopics = friend_topics if sym >= 80 else topics

        if soc < 20:  # Short replies first.
            lines: list[str] = [entry[1][tone + 1] for entry in pool_topics.values()] + list(generic[tone + 1])
            return random.choice(lines)

        # From 20 on, the count of topics grows with sociability: 1 and 2 stay the most frequent.
        x: float = (soc - 20) / 80
        count: int = random.choices([1, 2, 3, 4], weights=[3 - 2 * x, 2, 1.5 * x, 0.5 * x ** 3])[0]
        names: list[str] = list(pool_topics)
        chosen: list[str] = []
        for _ in range(count):
            name: str = random.choices(names, weights=[pool_topics[topic][0] for topic in names])[0]
            names.remove(name)
            chosen.append(name)
        paragraphs: list[str] = [
            text if isinstance(text, str) else random.choice(text)
            for text in (pool_topics[name][2][tone + 1] for name in chosen)
        ]
        bound: list[str] = paragraphs[:1] + [
            self.bind_to_previous(text, name) for name, text in zip(chosen[1:], paragraphs[1:])
        ]
        return "\n\n".join(bound)

    def bind_to_previous(self, text: str, topic: str) -> str:
        """The text of a later topic, started by a random binder that links it to the topic before ('And', 'Also'...),
        so the talk can reuse it. A binder may name the topic with `{topic}`. The first word then goes in lower case,
        except the pronoun I and a word with a capital inside (a name, an acronym)."""
        binder: str = random.choice([
            "And",
            "By the other side,",
            "But also,",
            "But also, on {topic},",
            "Anything on {topic},",
            "Also,",
            "Then,",
            "Then, on {topic},",
        ]).format(topic=topic)
        word, space, rest = text.partition(" ")
        if word != "I" and not word.startswith("I'") and word[1:].islower():
            word = word[0].lower() + word[1:]
        return f"{binder} {word}{space}{rest}"

    def political_tone(self, own_entity: bool, praise_guarded: bool) -> int:
        """-1, 0 or 1 from how much the person likes the entity. Their own entity: loyalty alone decides, the more
        loyal the more they approve. The other one: loyalty against it weighs most, empathy less (the less empathic,
        the more they like the money and the force). With praise_guarded, approval of the other one is said only by
        the very sociable, the hardly loyal or the trusted; otherwise it falls to 0, a nuanced rejection."""
        loy: float = self.interlocutor.loyalty100
        if own_entity:
            return -1 if loy < 20 else 0 if loy < 80 else 1

        emp: float = self.interlocutor.empathy100
        soc: float = self.interlocutor.sociability100
        sym: float = self.interlocutor.sympathy100
        # Simplify loy and emp. The 1.212 is to keep variance.
        likes_them: float = 50 + 1.212 * (0.8 * (50 - loy) + 0.2 * (50 - emp))
        tone: int = -1 if likes_them < 20 else 0 if likes_them < 80 else 1
        if praise_guarded and tone == 1 and not (soc >= 80 or loy < 20 or sym >= 80):
            tone = 0
        return tone

    def days_to_birthday(self) -> Optional[int]:
        """birthday discovery -2 to +1 days is relevant."""
        import game_environment as gem
        now: datetime = gem.current_environment.date_time
        birthday: date = self.interlocutor.dob.date()
        days_to_birthday: Optional[int] = None
        for offset in range(-2, 2):
            day = (now + timedelta(days=offset)).date()
            if day.day == birthday.day and day.month == birthday.month:
                days_to_birthday = offset
                break
        return days_to_birthday

# endregion
