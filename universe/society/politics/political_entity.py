from __future__ import annotations
from typing import List, Optional, Tuple

import random
import pygame

from common.paths import resource_path
import logging

from universe.society.people.person import Ethnicity
import universe.society.politics.expansion_profile as ep

logger = logging.getLogger(__name__)

class PoliticalEntity:
    def __init__(
            self, name: str,
            color: tuple,
            icon_filename: str,
            expansion_profile: ep.ExpansionProfile,
            titles: dict,
            settlement_names_1: List[str],
            settlement_names_2: List[str],
            exchange_value: dict,
            oldest_systems: List[(str)],
            oldest_worlds: List[(str)],
            oldest_settlements: List[tuple],
            portal_base_names: List[Tuple[str, str]],
            hobbies_sociable: List[(str)],
            hobbies_asocial: List[(str)],
            ) -> None:
        self.name: str = name
        self.color: tuple = color
        self.icon: Optional[pygame.Surface] = None
        self._load_icon(icon_filename)
        self.expansion_profile: ep.ExpansionProfile = expansion_profile
        self.titles = titles
        self.settlement_names_1: List[str] = settlement_names_1
        self.settlement_names_2: List[str] = settlement_names_2
        self.exchange_reputation_changes: dict = exchange_value
        # The names given by hand to the entity's oldest systems, worlds and settlements, oldest first. They override
        # the generated names (the history names the systems, OldestPlaces the rest); a settlement's entry also says
        # the ethnicity of its people.
        self.oldest_systems = oldest_systems
        self.oldest_worlds = oldest_worlds
        self.oldest_settlements = oldest_settlements
        self.portal_base_names = portal_base_names  # each with its first part, for the short name (see PortalBase.name)
        self.hobbies_sociable: List[str] = hobbies_sociable  # what the people do for fun (see Person._generate_hobby)
        self.hobbies_asocial: List[str] = hobbies_asocial  # the same, for people with sociability below 20

    def title_for(self, reputation: float) -> str:
        # The lowest title has no limit (-inf), so there is always one: the default is never used.
        return next((self.titles[k] for k in sorted(self.titles, reverse=True) if reputation >= k), '')

    def title_floor(self, reputation: float) -> float:
        """The lowest reputation that keeps the title `reputation` gives: its threshold (-inf for the lowest one)."""
        return max((k for k in self.titles if reputation >= k), default=float('-inf'))

    def _load_icon(self, icon_filename: str) -> None:
        """Load the icon image from common/resources/textures."""
        icon_path = resource_path('textures', icon_filename)
        try:
            self.icon = pygame.image.load(icon_path)
        except Exception as e:
            print(f"Warning: Could not load political entity icon {icon_filename}: {e}")

    def generate_outpost_name_parts(self, my_random: random.Random) -> tuple[str, str]:
        """The two parts of an outpost's name, drawn in this order (the haven drops the first, see Outpost.name)."""
        return (self.settlement_names_1[my_random.randint(0, len(self.settlement_names_1) - 1)],
                self.settlement_names_2[my_random.randint(0, len(self.settlement_names_2) - 1)])

    def generate_outpost_name(self, my_random: random.Random) -> str:
        first, second = self.generate_outpost_name_parts(my_random)
        return first + " " + second

UNITED_DIVERSITY: PoliticalEntity = PoliticalEntity(
        name="United Diversity",
        color=(100, 100, 230),
        icon_filename="PoliticalEntity.UnitedDiversity.png",
        expansion_profile=ep.TechOrganic,
        titles={
         float('-inf'): 'Prisoner',
            0: 'Citizen',
            100: 'Mister',
        },
        settlement_names_1=[
            "AFAIK",
            "FAFO",
            "GOAT",
            "LOL",
            "NA",
            "ORLY",
            "TBD",
            "WTF",
        ],
        settlement_names_2=[
            "",
        ],
        exchange_value={
            "maintenance": 240000,
            "energy": 5e-9,
            "credits": 1,
            "air": 6,
            "water": 3,
            "food": 6,
            "mines": 50000,
            "ore": 80,
            "scraps": 50,
            "raw_water": 10,
            "scoop": 100000,
            "solar_panels": 100000,
            "heat_shield_1": 100000,
            "heat_shield_2": 500000,
            "sealing_pack": 600,
            "repair_kit": 3000,
        }
        , oldest_systems= [
            'Sol',
        ]
        , oldest_worlds= [
            'Moon',
            'Mars',
            'Titan',
            'Ceres',
            'Venus',
            'Callisto',
            'Mercury',
            'Earth',
        ]
        , oldest_settlements=[
            ('Carela ', Ethnicity.WHITE),
        ]
        , portal_base_names= [
            ("Prime", "Prime"),
        ]
        , hobbies_sociable= [
            "TBD",
        ]
        , hobbies_asocial= [
            "TBD",
        ]
    )

THOSE_WHO_SHARE: PoliticalEntity = PoliticalEntity(
        name="Those-Who-Share",
        color=(230, 100, 100),
        icon_filename="PoliticalEntity.ThoseWhoShare.png",
        expansion_profile=ep.TechConservative,
        titles={
         float('-inf'): 'Criminal',
            -30: 'Dependent',
            -10: 'Student',
            0: 'Pioneer',
            10: 'Citizen',
            20: 'Comrade',
            50: 'Companion',
            100: 'Forebear',
            200: 'Guardian',
            500: 'Herald',
            1000: 'Steward', # Xi
            2000: 'Hero',
            5000: 'Champion',
            10000: 'Premier'
        },
        settlement_names_1=[
            "Arduous",
            "Beneficial",
            "Burdensome",
            "Challenging",
            "Commendable",
            "Conscientious",
            "Constructive",
            "Dedicated",
            "Demanding",
            "Edifying",
            "Enriching",
            "Essential",
            "Exacting",
            "Formidable",
            "Gratifying",
            "Honorable",
            "Industrious",
            "Laborious",
            "Laudable",
            "Meritorious",
            "Momentous",
            "Pressing",
            "Responsible",
            "Rigorous",
            "Salutary",
            "Strenuous",
            "Uplifting",
            "Weighty",
            "Worthwhile"
        ],
        settlement_names_2=[
            "Achievement",
            "Aim",
            "Assignment",
            "Charge",
            "Chore",
            "Deed",
            "Duty",
            "End",
            "Endeavor",
            "Errand",
            "Feat",
            "Goal",
            "Hope",
            "Issue",
            "Milestone",
            "Mission",
            "Objective",
            "Obligation",
            "Outcome",
            "Plan",
            "Project",
            "Purpose",
            "Quest",
            "Reality",
            "Requirement",
            "Result",
            "Target",
            "Task",
            "Undertaking",
            "Venture",
            "Vocation",
            "Work"
        ],
        exchange_value={
            "maintenance": 24.0,
            "energy": 5e-13,
            "credits": 100.0,
            "air": 0.0006,
            "water": 0.0003,
            "food": 0.0006,
            "mines": 5.0,
            "ore": 0.008,
            "scraps": 0.005,
            "raw_water": 0.001,
            "scoop": 10.0,
            "solar_panels": 10.0,
            "heat_shield_1": 10.0,
            "heat_shield_2": 50.0,
            "sealing_pack": 0.6,
            "repair_kit": 3,
        }
        , oldest_systems= [
            'Three Aspects',
            'Hope',
            'Expectation',
        ]
        , oldest_worlds= [
            'Ai',
            'Shequ',
            'Ton-li-xin',
            "Xi'ai",
            'Tuanjie',
            'Guanhai',
            'Banzhu',
        ]
        , oldest_settlements=[
            ('Kaiselin', Ethnicity.ASIAN),
            ('Jiujinshan', Ethnicity.BLACK),
            ('Togyo', Ethnicity.ASIAN),
            ('Niuyue', Ethnicity.BLACK),
            ('Sel', Ethnicity.ASIAN),
            ('Bali', Ethnicity.WHITE),
            ('Shangha', Ethnicity.ASIAN),
            ('Bolin', Ethnicity.WHITE),
            ('Bejing', Ethnicity.ASIAN),
            ('Moxige', Ethnicity.LATIN),
            ('Chenzhen', Ethnicity.ASIAN),
            ('Shengbaoluo', Ethnicity.LATIN),
            ('Singapa', Ethnicity.ASIAN),
            ('Madeli', Ethnicity.LATIN),
            ('Guanzhou', Ethnicity.ASIAN),
            ('Xin-xiang', Ethnicity.ASIAN),
            ('Pindeng', Ethnicity.ASIAN),
            ('Tuanjie', Ethnicity.ASIAN),
            ('Lanfang-dexi', Ethnicity.ASIAN),
            ('Wei-de-xiwang', Ethnicity.ASIAN),
            ('Aidehua-duo', Ethnicity.ASIAN),
            ('Dashan', Ethnicity.ASIAN),
            ('Huoshankou', Ethnicity.ASIAN),
        ]
        , portal_base_names= [
            ("Affection", "Afec"),
            ("Altruism", "Altur"),
            ("Benignity", "Ben"),
            ("Benignacy", "Ben"),
            ("Compassion", "Com"),
            ("Consideration", "Con"),
            ("Cordiality", "Cor"),
            ("Decency", "Dece"),
            ("Empathy", "Empa"),
            ("Forgiveness", "For"),
            ("Goodwill", "Good"),
            ("Hospitality", "Hos"),
            ("Humanism", "Huma"),
            ("Humility", "Humi"),
            ("Kindness", "Kin"),
            ("Patience", "Pat"),
            ("Philanthropy", "Phil"),
            ("Softness", "Sof"),
            ("Solicitude", "Sol"),
            ("Sympathy", "Sym"),
            ("Sweetness", "Sweet"),
            ("Tenderness", "Ten"),
            ("Tolerance", "Tol"),
            ("Understanding", "Under"),
            ("Unselfishness", "Unsel"),
        ]
        , hobbies_sociable= [
            "I like to walk in the hydroponic gardens.",
            "I enjoy people-watching in the transit hubs. Don't tell anyone.",
            "I like to try new foods in the main square.",
            "I like to try travel to other towns and cities.",
            "I spend time listening to street musicians.",
            "I enjoy reading old novels in the public lounges.",
            "I like to meditate in my balcony.",
            "I enjoy attending the quarter's theater plays.",
            "I like to collect vintage posters.",
            "I enjoy cooking with imported ingredients, you know, from the Throne or UniDiv. I know.",
            "I like to volunteer caring about the street plants.",
            "I enjoy playing board games with friends.",
            "I like to take long walks along the dome's perimeter paths when it's local night.",
            "I enjoy watching the weather cycles in cities. Those guys have some creativity.",
            "I like to sketch the architecture from the founding times. We are losing it, slowly.",
            "I like to practice indoor climbing when the gravity is big enough.",
            "I enjoy swimming in the municipal reservoirs.",
            "I enjoy watching PreDis movies. The animals! They had so many!",
            "I am fascinated by the Chen-Ning rebellion of 290. Those were brave people, and not Surnemals at all.",
            "I like to fly micro-drones in the recreation halls.",
            "I have my domouse. Caring about it is my hobbie.",
            "I enjoy tinkering with old household electronics, I have one from the post-war!",
            "I like to explore PreDis virtual landscapes.",
            "I enjoy watching shuttle departures from the observation decks.",
            "I like to practice gravity aerobics when the gym offers it.",
            "I enjoy restoring antique maps, from the first Martians for example.",
            "I like to attend debate nights in the civic forum, and I engage in the Assemblies.",
            "I enjoy participating in collaborative mural projects.",
            "I like to join the weekly storytelling circles.",
            "I enjoy dancing during the dome's festival nights.",
            "I like to help organize neighborhood events.",
            "I like to guide school groups through the hydroponic gardens. The children always ask about the water.",
            "I enjoy the poetry competitions in the central square, even when I don't win.",
            "I like to show my skills at the settlement's skill fairs. More skills, more duties, I know.",
            "I like to repair broken things for my neighbors. Useful things last.",
            "I enjoy the Sunday cooking nights at the canteen, where everyone brings a dish.",
            "I like to help build the floats for the Founders' Day parade.",
            "I enjoy the Assembly meetings at my workplace. Everyone's voice counts there.",
            "I like to tend the shared beds in the hydroponic gardens with my shift mates.",
            "I like to visit the factories on open days, to see what the Community makes.",
            "I enjoy the bench conversations in the square about the Community's future.",
            "I like to restore old machines for the workshops. Pride in what is useful.",
            "I enjoy the lectures at the civic school on Sunday mornings.",
            "I like to walk in the parks.",
            "I often visit the dome's botanical galleries.",
            "I like to try new foods in the market arcades.",
            "I like to practice meditation under the dome lights.",
            "I enjoy attending small theater plays.",
            "I enjoy cooking with imported ingredients, you know, from the Throne. I know.",
            "I like to volunteer in community gardens.",
            "I enjoy watching the weather cycles. Those guys have some creativity in my place.",
            "I enjoy visiting the art exhibits.",
            "I like to practice indoor climbing.",
            "I enjoy watching PreDis movies.",
            "I enjoy restoring antique star maps.",
            "I like to attend debate nights in the civic forum.",
        ]
        , hobbies_asocial= [
            "I like to be alone with my plants in the quiet corners of the gardens.",
            "I read at night, alone in my room.",
            "I walk the perimeter paths alone, when nobody is there.",
            "I tinker with old devices. I don't need help for that.",
            "I sleep as much as I can. It is my favorite thing.",
            "I watch the shuttles leave from the far end of the deck, alone.",
            "I sketch in a notebook. It's nobody's business.",
            "I fix my own clothes in the evening. Quietly.",
            "I don't really have hobbies. Work and rest are enough.",
            "I like the silence of the reservoirs at dawn.",
            "I cook for myself. Simple meals, no company.",
            "I like to collect vintage printed magazines.",
            "I like to take long walks along the dome's perimeter paths.",
            "I like to sketch the architecture.",
            "I enjoy tinkering with old household electronics.",
        ]
    )

THE_SHINING_THRONE: PoliticalEntity = PoliticalEntity(
        name="The Shining Throne",
        color=(100, 196, 196),
        icon_filename="PoliticalEntity.TheShiningThrone.png",
        expansion_profile=ep.LowTechImperialist,
        titles={
         float('-inf'): 'Prisoner',
            -100: 'Slave',
            0: 'Self',
            100: 'Servant',
            200: 'Follower',
            500: 'Knight',
            1000: 'Sire',
            2000: 'Baron',
            5000: 'Count',
            10000: 'Duke',
            20000: 'King',
            50000: 'Emperor',
        },
        settlement_names_1=[
            "",
        ],
        settlement_names_2=[
            "Cottage",
        ],
        exchange_value={
            "maintenance": 24.0,
            "energy": 5e-13,
            "credits": 100.0,
            "air": 0.0006,
            "water": 0.0003,
            "food": 0.0006,
            "mines": 5.0,
            "ore": 0.008,
            "scraps": 0.008,
            "raw_water": 0.001,
            "scoop": 10.0,
            "solar_panels": 10.0,
            "heat_shield_1": 10.0,
            "heat_shield_2": 50.0,
            "sealing_pack": 0.0,
            "repair_kit": 0.0,
        }
        , oldest_systems= [
            'New Sol',
            'Baubaiter Prime',
            'Hasbur Prime',
            'Song Prime',
            'Grimaldi Prime',
            'Kennedy Prime',
            'Chrysanthemum',
            'Borbon Prime',
        ]
        , oldest_worlds= [
            'New Earth',
        ]
        , oldest_settlements=[
            ('Glorious Seat', Ethnicity.BLACK),
        ]
        , portal_base_names= [
            ("TBD", "TBD"),
        ]
        , hobbies_sociable= [
            "TBD",
        ]
        , hobbies_asocial= [
            "TBD",
        ]
    )

# The hobbies of the lists above that can be practised in a portal base: the ones that need no city, dome, planet or
# outdoor place. Their people can say so in the base's talks (see settlement_chat.talk_portal).
PORTAL_BASE_HOBBIES: frozenset[str] = frozenset({
    # Those-Who-Share, sociable
    "I like to walk in the hydroponic gardens.",
    "I enjoy reading old novels in the public lounges.",
    "I like to collect vintage posters.",
    "I enjoy playing board games with friends.",
    "I like to take long walks along the dome's perimeter paths when it's local night.",
    "I am fascinated by the Chen-Ning rebellion of 290. Those were brave people, and not Surnemals at all.",
    "I enjoy watching PreDis movies. The animals! They had so many!",
    "I like to fly micro-drones in the recreation halls.",
    "I have my domouse. Caring about it is my hobbie.",
    "I enjoy tinkering with old household electronics, I have one from the post-war!",
    "I like to explore PreDis virtual landscapes.",
    "I enjoy restoring antique maps, from the first Martians for example.",
    "I like to join the weekly storytelling circles.",
    "I like to guide school groups through the hydroponic gardens. The children always ask about the water.",
    "I like to repair broken things for my neighbors. Useful things last.",
    "I enjoy the Sunday cooking nights at the canteen, where everyone brings a dish.",
    "I enjoy the Assembly meetings at my workplace. Everyone's voice counts there.",
    "I like to tend the shared beds in the hydroponic gardens with my shift mates.",
    "I like to restore old machines for the workshops. Pride in what is useful.",
    # Those-Who-Share, asocial
    "I like to be alone with my plants in the quiet corners of the gardens.",
    "I read at night, alone in my room.",
    "I walk the perimeter paths alone, when nobody is there.",
    "I tinker with old devices. I don't need help for that.",
    "I sketch in a notebook. It's nobody's business.",
    "I fix my own clothes in the evening. Quietly.",
})

# The entities by name: a save names its citizenship, and a name that is not here loads as None.
ENTITIES: dict[str, PoliticalEntity] = {
    UNITED_DIVERSITY.name: UNITED_DIVERSITY,
    THOSE_WHO_SHARE.name: THOSE_WHO_SHARE,
    THE_SHINING_THRONE.name: THE_SHINING_THRONE,
    }
