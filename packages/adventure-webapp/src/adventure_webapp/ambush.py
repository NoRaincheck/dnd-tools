"""A small combat context adapted from Dead of Winter's final encounter."""

import json
import random
from typing import Any

from fused.tce import World

from .tricube import Challenge, resolve_challenge, roll_dice

FEATURES = {
    "lookout": "a goblin lookout",
    "undergrowth": "undergrowth beside the road",
    "slope": "a rocky slope beside the road",
    "pass": "the narrow pass",
    "raiders": "goblin raiders",
    "bow": "the hero's bow",
    "blade": "the hero's blade",
}
OPENING = {
    "shoot": "Shoot at the advancing goblin raiders with your bow.",
    "throw": "Throw loose stones from the slope at the advancing raiders.",
    "trap": "Trigger a slide of loose stones from the slope into the raiders' path.",
}
CLOSE = {
    "strike": "Strike at the goblin raiders with your blade in the narrow pass.",
    "thrust": "Thrust your blade at the raiders pressing into the pass.",
    "flank": "Use the undergrowth to flank the raiders and attack with your blade.",
}


def initial_facts(location: str) -> list[str]:
    place = json.dumps(location, ensure_ascii=False)
    lines = []
    for entity, name in FEATURES.items():
        lines.extend((f"The {entity} has name {json.dumps(name)}.", f"The {entity} has location {place}."))
        lines.append(f'The {entity} has status "present".')
    return lines + [
        'The combat has status "open".',
        f"The combat has location {place}.",
        "The combat has effort 3.",
        "The combat has round 1.",
        "The hero has resolve 3.",
    ]


def options(world: World) -> dict[str, str]:
    location = world.entities["hero"].get("location")
    for entity in FEATURES:
        fact = world.entities.get(entity, {})
        if fact.get("location") != location or fact.get("status") != "present":
            raise ValueError(f"ambush feature unavailable: {entity}")
    combat = world.entities["combat"]
    if combat["status"] != "open":
        raise ValueError("combat already resolved")
    return OPENING if combat["round"] == 1 else CLOSE


def proposal(world: World) -> dict[str, object]:
    combat = world.entities["combat"]
    available = options(world)
    phase = "opening" if combat["round"] == 1 else "close combat"
    situation = (
        "Goblin raiders advance through the narrow pass, with undergrowth and a rocky slope nearby. "
        f"Round {combat['round']} ({phase}): {combat['effort']} enemy effort remains; "
        f"you have {world.entities['hero']['resolve']} resolve. "
        + ("The raiders are still at range." if phase == "opening" else "The raiders have closed to melee.")
    )
    categories = ("obvious", "option", "odd")
    return {
        "situation": situation,
        "position": "risky",
        "effect": "standard",
        "descriptions": dict(zip(categories, available.values(), strict=True)),
        **dict(zip(categories, (f"The hero attempts the combat using the {m}." for m in available), strict=True)),
    }


def roll(world: World, rng: random.Random) -> dict[str, Any]:
    """Two baseline dice; one effort per die meeting this phase's difficulty."""
    combat = world.entities["combat"]
    difficulty = 4 if combat["round"] == 1 else 5
    challenge = Challenge(difficulty, dangerous=True)
    result = resolve_challenge(challenge, roll_dice(challenge, rng))
    dice = list(result.dice)
    successes = result.successes
    critical_failure = result.critical_failure
    lost = result.resolve_lost
    return {
        "valid": True,
        "rolls": dice,
        "pool": 2,
        "difficulty": difficulty,
        "outcome": "success" if successes else "failure",
        "critical_failure": critical_failure,
        "successes": successes,
        "ticks": min(int(combat["effort"]), successes),
        "resolve_lost": min(int(world.entities["hero"]["resolve"]), lost),
        "consequence": [f"Lose {lost} resolve"] if lost else [],
        "position": "risky",
        "effect": "standard",
        "system": "effort",
    }


def outcome_facts(world: World, result: dict[str, Any]) -> list[str]:
    combat = world.entities["combat"]
    effort = int(combat["effort"]) - int(result["ticks"])
    resolve = int(world.entities["hero"]["resolve"]) - int(result["resolve_lost"])
    lines = [f"The combat has effort {effort}.", f"The hero has resolve {resolve}."]
    if effort == 0:
        lines.extend(('The combat has status "resolved".', 'The raiders has status "defeated".'))
    elif resolve == 0:
        lines.append('The combat has status "defeated".')
    else:
        lines.append(f"The combat has round {int(combat['round']) + 1}.")
    return lines
