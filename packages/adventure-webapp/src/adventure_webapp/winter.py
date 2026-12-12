"""Dead of Winter incident generation; threat remains separate from public prompts."""

from __future__ import annotations

import random
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

from .response_effects import (
    FeatureRequirement,
    features_satisfy,
    validate_challenge_override,
    validate_feature_requirement,
    validate_outcome_effect,
    validate_response,
    validate_setup_features,
)
from .tables import TableResult, draw_tables, inherit_flavor, validate_twists

THREATS = (
    "vampire tourists",
    "giant flesh-eating bugs",
    "predators from another dimension",
    "risen or escaped zombies",
    "animals mutated by an alien virus",
    "werewolves or wendigos",
)
INCIDENT_TABLES = {
    "situation": (
        "disturbing warning",
        "corpse or carcass",
        "celestial event",
        "cry or call for help",
        "missing person",
        "scared witness",
    ),
    "location": (
        "mountain or hill",
        "forest hiking trail",
        "ship, boat, or yacht",
        "mysterious building",
        "creek or waterfall",
        "glacier or ice cave",
    ),
    "complication": (
        "sabotage or betrayal",
        "secondary threat",
        "severe weather",
        "someone in trouble",
        "scared townsfolk",
        "professional hunters",
    ),
}

DEFAULT_RESPONSES = (
    {
        "attempt": "The hero tries to avoid immediate harm from the sabotage or betrayal.",
        "success": "The hero avoids immediate harm from the sabotage or betrayal.",
        "failure": "The hero does not avoid the immediate danger from the sabotage or betrayal.",
    },
    {
        "attempt": "The hero tries to avoid the secondary threat.",
        "success": "The hero avoids the secondary threat for now.",
        "failure": "The secondary threat remains an immediate danger to the hero.",
    },
    {
        "attempt": "The hero seeks protection from the severe weather.",
        "success": "The hero finds protection from the immediate weather danger.",
        "failure": "The hero does not find protection from the immediate weather danger.",
    },
    {
        "attempt": "The hero tries to help the person in trouble.",
        "success": "The hero helps the person out of immediate danger.",
        "failure": "The person remains in immediate danger.",
    },
    {
        "attempt": "The hero tries to calm the scared townsfolk.",
        "success": "The hero calms the townsfolk for now.",
        "failure": "The townsfolk remain scared.",
    },
    {
        "attempt": "The hero tries to avoid a conflict with the professional hunters.",
        "success": "The hero avoids an immediate conflict with the hunters.",
        "failure": "A conflict with the hunters remains an immediate risk.",
    },
)


_CONDITIONAL_APPROACHES = {
    "searching the scene": ("crafty", "brawny"),
    "horrifying reveal": ("crafty", "agile"),
    "hungry for blood": ("melee", "ranged", "mental"),
    "escape to safety": ("brawny", "agile"),
}
_ENCOUNTER_NAMES = frozenset(_CONDITIONAL_APPROACHES)
_CHALLENGE_NAMES = _ENCOUNTER_NAMES | frozenset(
    {
        "slippery ice",
        "cold weather",
        "spooky vibes",
        "quick and decisive",
        "fit and vigorous",
        "clue trail",
        "storage building combat",
        "rig traps",
        "douse building",
        "crawl to garage",
    }
)


def challenge_names() -> tuple[str, ...]:
    """Return the supported challenge names for explicit applicability rulings."""
    return tuple(sorted(_CHALLENGE_NAMES | {"address complication"}))


@dataclass(frozen=True)
class WinterFlavor:
    """Thematic prompts and bounded restrictions on existing approaches."""

    threats: tuple[str, ...]
    situation: tuple[str, ...]
    location: tuple[str, ...]
    complication: tuple[str, ...]
    descriptions: dict[str, str] = field(default_factory=dict)
    outcomes: dict[str, tuple[str, str]] = field(default_factory=dict)
    responses: tuple[dict[str, Any], ...] = ()
    approach_requirements: dict[str, dict[str, FeatureRequirement]] = field(default_factory=dict)
    challenge_effects: dict[str, dict[str, str]] = field(default_factory=dict)
    approach_effects: dict[str, dict[str, dict[str, str]]] = field(default_factory=dict)
    twists: dict[str, str] = field(default_factory=dict)
    initial_features: dict[str, list[dict[str, str]]] = field(default_factory=dict)
    challenge_rules: dict[str, dict[str, Any]] = field(default_factory=dict)
    approach_preferences: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in ("threats", "situation", "location", "complication"):
            entries = getattr(self, name)
            if not isinstance(entries, tuple) or len(entries) != 6:
                raise ValueError(f"{name} must have exactly six entries")
            if any(not isinstance(value, str) or not value.strip() for value in entries):
                raise ValueError(f"{name} entries must be nonempty strings")
        if not isinstance(self.descriptions, dict) or set(self.descriptions) - _ENCOUNTER_NAMES:
            raise ValueError("descriptions contain unknown encounter names")
        if any(not isinstance(text, str) or not text.strip() for text in self.descriptions.values()):
            raise ValueError("encounter descriptions must be nonempty strings")
        if not isinstance(self.outcomes, dict) or set(self.outcomes) - _CHALLENGE_NAMES:
            raise ValueError("outcomes contain unknown challenge names")
        for pair in self.outcomes.values():
            if (
                not isinstance(pair, tuple)
                or len(pair) != 2
                or any(not isinstance(text, str) or not text.strip() for text in pair)
            ):
                raise ValueError("each outcome needs nonempty success and failure strings")
        if not isinstance(self.responses, tuple) or len(self.responses) not in (0, 6):
            raise ValueError("responses must contain six entries when provided")
        for response in self.responses:
            validate_response(response, allow_styles=True)
        if not isinstance(self.challenge_rules, dict) or set(self.challenge_rules) - _CHALLENGE_NAMES:
            raise ValueError("challenge rules contain unknown challenges")
        for challenge in self.challenge_rules.values():
            validate_challenge_override(challenge)
        if not isinstance(self.challenge_effects, dict) or set(self.challenge_effects) - _CHALLENGE_NAMES:
            raise ValueError("challenge effects contain unknown challenges")
        for effect in self.challenge_effects.values():
            validate_outcome_effect(effect)
        if not isinstance(self.approach_effects, dict) or set(self.approach_effects) - _ENCOUNTER_NAMES:
            raise ValueError("approach effects contain unknown encounters")
        for encounter, effects in self.approach_effects.items():
            if not isinstance(effects, dict) or set(effects) - set(_CONDITIONAL_APPROACHES[encounter]):
                raise ValueError("approach effects contain unknown approaches")
            for effect in effects.values():
                validate_outcome_effect(effect)
        validate_twists(self.twists)
        if not isinstance(self.initial_features, dict) or set(self.initial_features) - {
            "incident_1",
            "incident_2",
            "incident_3",
            "storage_building",
            "garage",
        }:
            raise ValueError("initial features must use a supported scene location")
        for features in self.initial_features.values():
            validate_setup_features(features)
        if not isinstance(self.approach_requirements, dict) or set(self.approach_requirements) - _ENCOUNTER_NAMES:
            raise ValueError("approach requirements contain unknown encounters")
        for encounter, requirements in self.approach_requirements.items():
            if not isinstance(requirements, dict) or set(requirements) - set(_CONDITIONAL_APPROACHES[encounter]):
                raise ValueError("approach requirements contain unknown approaches")
            if len(requirements) >= len(_CONDITIONAL_APPROACHES[encounter]):
                raise ValueError("each encounter needs at least one unconditional approach")
            for condition in requirements.values():
                validate_feature_requirement(condition)
        if not isinstance(self.approach_preferences, dict) or any(
            encounter not in _CONDITIONAL_APPROACHES or approach not in _CONDITIONAL_APPROACHES[encounter]
            for encounter, approach in self.approach_preferences.items()
        ):
            raise ValueError("approach preferences contain an unknown encounter or approach")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WinterFlavor:
        names = {"threats", "situation", "location", "complication"}
        if isinstance(data, dict) and "extends" in data:
            defaults = {name: list(getattr(DEFAULT_FLAVOR, name)) for name in names}
            data = inherit_flavor(
                data,
                {**defaults, "responses": deepcopy(list(DEFAULT_FLAVOR.responses))},
                "complication",
            )
        optional = {
            "descriptions",
            "outcomes",
            "responses",
            "approach_requirements",
            "challenge_effects",
            "approach_effects",
            "twists",
            "initial_features",
            "challenge_rules",
            "approach_preferences",
        }
        if not names <= set(data) or set(data) - names - optional:
            raise ValueError(
                "flavor must contain exactly threats, situation, location, complication and optional overrides"
            )
        for name in names:
            if not isinstance(data[name], list):
                raise TypeError(f"{name} must be an array of six strings")
        descriptions = data.get("descriptions", {})
        outcomes = data.get("outcomes", {})
        responses = data.get("responses", [])
        requirements = data.get("approach_requirements", {})
        effects = data.get("challenge_effects", {})
        approach_effects = data.get("approach_effects", {})
        twists = data.get("twists", {})
        validate_twists(twists)
        if not isinstance(effects, dict):
            raise TypeError("challenge_effects must be an object")
        if not isinstance(approach_effects, dict):
            raise TypeError("approach_effects must be an object")
        if not isinstance(requirements, dict):
            raise TypeError("approach_requirements must be an object")
        if not isinstance(responses, list):
            raise TypeError("responses must be an array")
        if not isinstance(descriptions, dict) or not isinstance(outcomes, dict):
            raise TypeError("descriptions and outcomes must be objects")
        for pair in outcomes.values():
            if not isinstance(pair, list) or len(pair) != 2:
                raise ValueError("each outcome needs a success and failure array")
        return cls(
            **{name: tuple(data[name]) for name in names},
            descriptions=descriptions.copy(),
            outcomes={name: tuple(pair) for name, pair in outcomes.items()},
            responses=tuple(responses),
            approach_requirements=requirements,
            challenge_effects=effects,
            approach_effects=approach_effects,
            twists=twists,
            initial_features=deepcopy(data.get("initial_features", {})),
            challenge_rules=deepcopy(data.get("challenge_rules", {})),
            approach_preferences=deepcopy(data.get("approach_preferences", {})),
        )

    def incident_tables(self) -> dict[str, tuple[str, ...]]:
        return {name: getattr(self, name) for name in ("situation", "location", "complication")}


DEFAULT_FLAVOR = WinterFlavor(
    THREATS,
    INCIDENT_TABLES["situation"],
    INCIDENT_TABLES["location"],
    INCIDENT_TABLES["complication"],
    responses=DEFAULT_RESPONSES,
)


@dataclass
class IncidentOracle:
    """Generate one hidden threat and three non-repeating incident prompts."""

    seed: int
    flavor: WinterFlavor = DEFAULT_FLAVOR
    rng: random.Random = field(init=False, repr=False)
    threat: TableResult = field(init=False)
    incidents: list[dict[str, TableResult]] = field(default_factory=list, init=False)

    def __post_init__(self) -> None:
        self.rng = random.Random(self.seed)
        self.threat = draw_tables(self.rng, {"threat": self.flavor.threats})["threat"]

    def next_incident(self) -> dict[str, TableResult]:
        if len(self.incidents) >= 3:
            raise ValueError("the scenario has three incidents")
        previous = {
            name: [incident[name].face for incident in self.incidents] for name in self.flavor.incident_tables()
        }
        incident = draw_tables(self.rng, self.flavor.incident_tables(), previous)
        self.incidents.append(incident)
        return dict(incident)


@dataclass(frozen=True)
class Encounter:
    name: str
    approaches: tuple[str, ...]
    difficulty: int
    description: str = ""


FIRST = (
    Encounter("slippery ice", ("agile",), 4),
    Encounter("cold weather", ("brawny",), 4),
    Encounter("spooky vibes", ("crafty",), 4),
)
SECOND = (
    Encounter("quick and decisive", ("agile",), 5),
    Encounter("fit and vigorous", ("brawny",), 5),
    Encounter("clue trail", ("crafty",), 5),
)
THIRD = (
    Encounter("searching the scene", ("crafty", "brawny"), 5, "The heroes search the area for clues or evidence."),
    Encounter("horrifying reveal", ("crafty", "agile"), 5, "A monster emerges from the darkness."),
    Encounter("hungry for blood", ("melee", "ranged", "mental"), 5, "More monsters rush toward the heroes."),
    Encounter("escape to safety", ("brawny", "agile"), 5, "The heroes flee with the monsters pursuing them."),
)
_SECOND_FACES = ((0,), (1,), (2,), (0, 1), (1, 2), (0, 2))
_THIRD_FACES = ((0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3))


def encounters_for_face(scene: int, face: int) -> tuple[Encounter, ...]:
    """Return the choices for scene two or the two required scene-three rolls.

    Scene one returns its single required roll. Scene three's other encounters
    are still described; this function only selects the encounters rolled for
    one character. For scene two the caller chooses one returned encounter.
    """
    if face not in range(1, 7):
        raise ValueError("face must be in 1..6")
    if scene == 1:
        return (FIRST[(face - 1) // 2],)
    if scene == 2:
        return tuple(SECOND[i] for i in _SECOND_FACES[face - 1])
    if scene == 3:
        return tuple(THIRD[i] for i in _THIRD_FACES[face - 1])
    raise ValueError("incident scene must be 1, 2, or 3")


# These outcomes restate the source challenge. They do not invent the content
# of evidence, the identity of the threat, or the result of another challenge.
_OUTCOMES: dict[str, tuple[str, str]] = {
    "slippery ice": ("The hero crosses the ice without a fall.", "The hero falls on the ice."),
    "cold weather": ("The hero resists the cold.", "The hero does not resist the cold."),
    "spooky vibes": ("The hero helps calm the group's nerves.", "The hero does not calm the group's nerves."),
    "quick and decisive": ("The hero reacts quickly enough.", "The hero does not react quickly enough."),
    "fit and vigorous": (
        "The hero completes the required athletic feat.",
        "The hero does not complete the athletic feat.",
    ),
    "clue trail": ("The hero uncovers evidence; its nature is unspecified.", "The hero does not uncover evidence."),
    "searching the scene": ("The hero finds evidence; its nature is unspecified.", "The hero does not find evidence."),
    "horrifying reveal": ("The hero avoids the monster's lunge.", "The hero does not avoid the monster's lunge."),
    "hungry for blood": ("The hero fends off the surprise attack.", "The hero does not fend off the surprise attack."),
    "escape to safety": ("The hero escapes the immediate pursuit.", "The hero does not escape the immediate pursuit."),
    "storage building combat": (
        "The hero makes progress against the wave.",
        "The hero makes no progress against the wave.",
    ),
    "rig traps": ("The hero succeeds at rigging traps.", "The traps do not reduce the horde's effort."),
    "douse building": (
        "The hero succeeds at dousing the building.",
        "The gasoline does not reduce the horde's effort.",
    ),
    "crawl to garage": ("The hero reaches the garage.", "The hero fails the crawl challenge."),
}


def available_approaches(
    name: str, approaches: tuple[str, ...], flavor: WinterFlavor, entities: dict[str, dict[str, str | int]]
) -> tuple[str, ...]:
    """Filter alternatives against known, co-located configured features."""
    requirements = flavor.approach_requirements.get(name, {})
    allowed = tuple(
        approach
        for approach in approaches
        if approach not in requirements or features_satisfy(requirements[approach], entities)
    )
    if not allowed:
        raise ValueError("no applicable approaches")
    return allowed


def challenge_outcome(name: str, successes: int, flavor: WinterFlavor = DEFAULT_FLAVOR) -> str:
    """Describe only the result of the named attempt; no new detail is inferred."""
    if name not in _OUTCOMES or successes < 0:
        raise ValueError("unknown challenge or invalid successes")
    return flavor.outcomes.get(name, _OUTCOMES[name])[0 if successes else 1]
