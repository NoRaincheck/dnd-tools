"""Seeded single-hero Dead of Winter scenario runner.

This deterministic policy chooses one supported approach per challenge. It is
an automated baseline, not a substitute for a GM's fictional interpretation.
"""

from __future__ import annotations

import json
import random
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any

from fused.tce import World, parse

from .character import CharacterProfile
from .response_effects import (
    challenge_settings,
    establish_outcome_effect,
    initial_effect,
    known_features,
    outcome_effect,
    response_approaches,
    response_is_available,
    setup_feature_facts,
)
from .tables import draw_twist, twist_prompt
from .tricube import Challenge, resolve_challenge, roll_dice
from .winter import (
    DEFAULT_FLAVOR,
    THIRD,
    IncidentOracle,
    WinterFlavor,
    available_approaches,
    challenge_names,
    challenge_outcome,
    encounters_for_face,
)


@dataclass(frozen=True)
class WinterConfig:
    trait: str = "agile"
    style: str = "ranged"
    traps: bool = False
    gasoline: bool = False
    perk_challenges: tuple[str, ...] = ()
    quirk_challenges: tuple[str, ...] = ()
    spend_benefits: bool = False
    address_complications: bool = True
    name: str | None = None
    concept: str | None = None
    perk: str | None = None
    quirk: str | None = None
    outside_challenges: tuple[str, ...] = ()
    max_combat_rounds: int = 100

    def __post_init__(self) -> None:
        if type(self.max_combat_rounds) is not int or not 1 <= self.max_combat_rounds <= 500:
            raise ValueError("max_combat_rounds must be an integer from 1 to 500")
        CharacterProfile(
            name=self.name, trait=self.trait, style=self.style, concept=self.concept, perk=self.perk, quirk=self.quirk
        )
        if any(
            name not in challenge_names()
            for group in (self.perk_challenges, self.quirk_challenges, self.outside_challenges)
            for name in group
        ):
            raise ValueError("unknown challenge in applicability rulings")
        if self.trait not in {"agile", "brawny", "crafty"}:
            raise ValueError("trait must be agile, brawny, or crafty")
        if self.style not in {"melee", "ranged", "mental"}:
            raise ValueError("style must be melee, ranged, or mental")


_DEFAULT_CONFIG = WinterConfig()


def play_winter(
    seed: int,
    config: WinterConfig = _DEFAULT_CONFIG,
    choose: Callable[[str, tuple[str, ...], str], str] | None = None,
    observe: Callable[[dict[str, Any]], None] | None = None,
    flavor: WinterFlavor = DEFAULT_FLAVOR,
) -> dict[str, Any]:
    """Play the source's six-scene Tales path for one hero.

    The policy chooses a matching trait/style when available and otherwise the
    first approach; concept scope is supplied as an explicit ruling.
    A character eliminated before the last scene returns with full resolve at
    the next scene. Elimination in combat ends the run because nobody is left
    to clear the building. Each selected preparation increases this hero's
    crawl difficulty. The caller can inspect the recorded rolls and TCE facts.
    """
    oracle = IncidentOracle(seed, flavor)
    rng = random.Random(seed + 1)
    complication_rng = random.Random(f"{seed}:winter-complications")
    world = World()
    journal: list[str] = []
    events: list[dict[str, Any]] = []

    def emit(event: dict[str, Any]) -> None:
        event = {"seq": len(events) + 1, **event}
        events.append(event)
        if observe:
            observe(dict(event))

    def facts(*lines: str) -> None:
        world.execute(parse(" ".join(lines)))
        journal.extend(lines)
        emit({"type": "facts", "tce": list(lines)})

    profile = CharacterProfile(
        name=config.name,
        trait=config.trait,
        style=config.style,
        concept=config.concept,
        perk=config.perk,
        quirk=config.quirk,
    )
    facts(*profile.tce(), 'The hero has status "active".', "The hero has resolve 3.", "The hero has karma 3.")

    def decision(prompt: str, options: tuple[str, ...], default: str) -> str:
        selected = choose(prompt, options, default) if choose else default
        if selected not in options:
            raise ValueError(f"invalid selection for {prompt}: {selected!r}")
        emit({"type": "decision", "prompt": prompt, "options": options, "selected": selected})
        return selected

    def check(
        name: str,
        approaches: tuple[str, ...],
        difficulty: int,
        effort: str | None = None,
        target: str | None = None,
        response: dict[str, Any] | None = None,
    ) -> None:
        approaches = available_approaches(name, approaches, flavor, world.entities)
        preferred = flavor.approach_preferences.get(name)
        if preferred is not None and preferred in approaches:
            default = preferred
        else:
            default = next((a for a in approaches if a in (config.trait, config.style)), approaches[0])
        selected = decision(f"approach: {name}", approaches, default) if len(approaches) > 1 else default
        challenge_entity = None
        if target:
            facts(f"The hero addresses the {target} using the {selected}.")
        else:
            challenge_entity = f"challenge_{len(events) + 1}"
            location = world.entities["hero"].get("location")
            if not isinstance(location, str) or not location:
                raise ValueError("challenge requires a known hero location")
            facts(
                f"The {challenge_entity} has name {json.dumps(name, ensure_ascii=False)}.",
                f"The {challenge_entity} has location {json.dumps(location, ensure_ascii=False)}.",
                f'The {challenge_entity} has status "open".',
                f"The hero faces the {challenge_entity} using the {selected}.",
            )
        attempt_source = f"journal:{len(journal)}"
        use_quirk = name in config.quirk_challenges and decision(f"use quirk: {name}", ("yes", "no"), "no") == "yes"
        available = [
            entity
            for entity, data in world.entities.items()
            if entity.startswith("benefit_") and data.get("status") == "available"
        ]
        matches = selected in (config.trait, config.style)
        outside = name in config.outside_challenges
        base_pool = (3 if matches else 2) - int(outside)
        use_benefit = (
            config.spend_benefits
            and bool(available)
            and base_pool < 3
            and decision(f"use benefit: {name}", ("yes", "no"), "yes") == "yes"
        )
        benefit_used = available[0] if use_benefit else None
        if target:
            difficulty, dangerous = challenge_settings(response, difficulty, True)
        else:
            rules = flavor.challenge_rules.get(name, {})
            difficulty, dangerous = rules.get("difficulty", difficulty), rules.get("dangerous", True)
        challenge = Challenge(
            difficulty,
            matches,
            outside_concept=outside,
            dangerous=dangerous,
            use_quirk=use_quirk,
            bonus_die=use_benefit,
        )
        dice = roll_dice(challenge, rng)
        emit({"type": "roll", "name": name, "dice": dice, "difficulty": difficulty + int(use_quirk)})
        karma = int(world.entities["hero"]["karma"])
        available_karma = karma + int(use_quirk)
        spend = (
            name in config.perk_challenges
            and available_karma > 0
            and decision(f"spend karma: {name}", ("yes", "no"), "no") == "yes"
        )
        initial = resolve_challenge(challenge, dice, spend_karma=spend, available_karma=available_karma)
        recover_resolve = (
            use_quirk
            and initial.succeeded
            and karma - int(spend) >= 0
            and decision(f"quirk recovery: {name}", ("karma", "resolve"), "karma") == "resolve"
        )
        result = resolve_challenge(
            challenge, dice, spend_karma=spend, available_karma=available_karma, recover_resolve=recover_resolve
        )
        successes, lost = result.successes, result.resolve_lost
        resolve = max(0, int(world.entities["hero"]["resolve"]) - lost) + result.resolve_recovered
        karma += result.karma_recovered - result.karma_spent
        changes = [f"The hero has resolve {resolve}.", f"The hero has karma {karma}."]
        if challenge_entity:
            changes.append(f'The {challenge_entity} has status "{"succeeded" if successes else "failed"}".')
        if benefit_used:
            changes.append(f'The {benefit_used} has status "spent".')
        if target:
            if successes:
                changes.append(f'The {target} has status "handled".')
            changes.extend(outcome_effect(target, response, bool(successes), world.entities, source=attempt_source))
        if effort:
            remaining = max(0, int(world.entities[effort]["effort"]) - successes)
            changes.append(f"The {effort} has effort {remaining}.")
        if resolve == 0:
            changes.append('The hero has status "eliminated".')
        # A successful search establishes only that evidence was found. The
        # source does not specify its content or imply the threat is identified.
        evidence = {"clue trail": "afternoon_evidence", "searching the scene": "evening_evidence"}.get(name)
        if evidence and successes:
            changes.append(f'The {evidence} has status "discovered".')
        if name in flavor.challenge_effects:
            changes.extend(
                establish_outcome_effect(
                    flavor.challenge_effects[name],
                    "success" if successes else "failure",
                    f"feature_challenge_{name.replace(' ', '_')}",
                    world.entities,
                    source=attempt_source,
                )
            )
        approach_effect = flavor.approach_effects.get(name, {}).get(selected)
        if approach_effect:
            changes.extend(
                establish_outcome_effect(
                    approach_effect,
                    "success" if successes else "failure",
                    f"feature_approach_{name.replace(' ', '_')}_{selected}",
                    world.entities,
                    source=attempt_source,
                )
            )
        narrative_effect = None
        if result.critical_failure:
            existing = {
                data.get("name")
                for entity, data in world.entities.items()
                if entity.startswith("complication_") and data.get("status") == "active"
            }
            candidates = [(i + 1, text) for i, text in enumerate(flavor.complication) if text not in existing]
            if not candidates:
                candidates = list(enumerate(flavor.complication, start=1))
            face, complication = complication_rng.choice(candidates)
            entity = f"complication_{len(events) + 1}"
            changes += [
                f"The {entity} has name {json.dumps(complication, ensure_ascii=False)}.",
                f"The {entity} has face {face}.",
                f"The {entity} has location {json.dumps(world.entities['hero']['location'], ensure_ascii=False)}.",
                f'The {entity} has status "active".',
            ]
            changes.extend(
                initial_effect(
                    entity,
                    flavor.responses[face - 1] if flavor.responses else None,
                    str(world.entities["hero"]["location"]),
                )
            )
            narrative_effect = {"type": "complication", "entity": entity, "name": complication, "face": face}
        elif result.successes > 1:
            entity = f"benefit_{len(events) + 1}"
            description = "an unspecified useful advantage"
            changes += [f"The {entity} has name {json.dumps(description)}.", f'The {entity} has status "available".']
            narrative_effect = {"type": "benefit", "entity": entity, "name": description}
        facts(*changes)
        emit(
            {
                "type": "challenge",
                "name": name,
                "challenge_entity": challenge_entity,
                "approach": selected,
                "outside_concept": outside,
                "difficulty": result.difficulty,
                "base_difficulty": difficulty,
                "challenge_inputs": {**asdict(challenge), "available_karma": available_karma},
                "dangerous": dangerous,
                "quirk_used": use_quirk,
                "benefit_used": benefit_used,
                "karma_spent": result.karma_spent,
                "karma_recovered": result.karma_recovered,
                "resolve_recovered": result.resolve_recovered,
                "dice": dice,
                "successes": successes,
                "known_features": known_features(world.entities),
                "outcome_text": (
                    (
                        response["success" if successes else "failure"]
                        if response
                        else ("The hero handles the complication." if successes else "The complication remains active.")
                    )
                    if target
                    else challenge_outcome(name, successes, flavor)
                ),
                "target": target,
                "critical_failure": result.critical_failure,
                "narrative_effect": narrative_effect,
                "resolve_lost": lost,
                "tce": changes,
            }
        )

    def incident_check(name: str, approaches: tuple[str, ...], difficulty: int) -> None:
        check(name, approaches, difficulty)
        if not config.address_complications:
            return
        location = world.entities["hero"].get("location")
        active = [
            entity
            for entity, data in world.entities.items()
            if entity.startswith("complication_")
            and data.get("status") == "active"
            and data.get("location") == location
        ]
        # One attempt per already-active complication at this boundary. New
        # complications from a response wait for a later challenge.
        for entity in active:
            if world.entities["hero"]["status"] != "active":
                break
            label = world.entities[entity]["name"]
            face = int(world.entities[entity]["face"])
            response = flavor.responses[face - 1] if flavor.responses else None
            if not response_is_available(response, world.entities):
                continue
            response_difficulty, response_dangerous = challenge_settings(response, 5, True)
            emit(
                {
                    "type": "response_offer",
                    "target": entity,
                    "face": face,
                    "description": response["attempt"] if response else f"Respond to {label}.",
                    "base_difficulty": response_difficulty,
                    "dangerous": response_dangerous,
                    "approaches": response_approaches(response),
                }
            )
            if decision(f"respond to {label}", ("yes", "no"), "yes") == "yes":
                check("address complication", response_approaches(response), 5, target=entity, response=response)

    for scene in range(1, 4):
        if world.entities["hero"]["status"] == "eliminated":
            facts('The hero has status "active".', "The hero has resolve 3.")
            emit({"type": "return", "scene": scene, "resolve": 3})
        location = f"incident_{scene}"
        facts(
            f'The hero has location "{location}".',
            *setup_feature_facts(flavor.initial_features.get(location, []), location, location),
        )
        incident = oracle.next_incident()
        # Establish the incident's selected complication explicitly. A table
        # result alone is a prompt; this event makes the chosen complication
        # available to the same response machinery as later complications.
        complication = incident["complication"]
        target = f"complication_{len(events) + 1}"
        response = flavor.responses[complication.face - 1] if flavor.responses else None
        facts(
            f"The {target} has name {json.dumps(complication.value, ensure_ascii=False)}.",
            f"The {target} has face {complication.face}.",
            f"The {target} has location {json.dumps(location, ensure_ascii=False)}.",
            f'The {target} has status "active".',
            *initial_effect(target, response, location),
        )
        face = rng.randint(1, 6)
        encounters = encounters_for_face(scene, face)
        emit(
            {
                "type": "incident",
                "scene": scene,
                "complication_entity": target,
                "tables": {k: asdict(v) for k, v in incident.items()},
                "encounter_face": face,
                "described": [e.name for e in THIRD] if scene == 3 else [],
                "known_features": known_features(world.entities),
                "active_complications": [
                    {"entity": entity, "name": data["name"]}
                    for entity, data in world.entities.items()
                    if entity.startswith("complication_") and data.get("status") == "active"
                ],
                "available_benefits": [
                    {"entity": entity, "name": data["name"]}
                    for entity, data in world.entities.items()
                    if entity.startswith("benefit_") and data.get("status") == "available"
                ],
                "known_evidence": [
                    entity
                    for entity in ("afternoon_evidence", "evening_evidence")
                    if world.entities.get(entity, {}).get("status") == "discovered"
                ],
            }
        )
        # Scene two offers a choice. Scene three requires both selected encounters.
        if scene == 2 and len(encounters) > 1:
            default_encounter = next(
                (e for e in encounters if config.trait in e.approaches or config.style in e.approaches),
                encounters[0],
            )
            selected = decision("incident challenge", tuple(e.name for e in encounters), default_encounter.name)
            encounters = (next(e for e in encounters if e.name == selected),)
        if scene == 3:
            selected_encounters = {encounter.name for encounter in encounters}
            for encounter in THIRD:
                # The source describes all four events, even if this hero does
                # not roll for one or has already been eliminated this scene.
                emit(
                    {
                        "type": "encounter",
                        "scene": scene,
                        "name": encounter.name,
                        "description": flavor.descriptions.get(encounter.name, encounter.description),
                        "known_features": known_features(world.entities),
                        "hero_rolls": encounter.name in selected_encounters
                        and world.entities["hero"]["status"] == "active",
                    }
                )
                if encounter.name in selected_encounters and world.entities["hero"]["status"] == "active":
                    incident_check(encounter.name, encounter.approaches, encounter.difficulty)
        else:
            for encounter in encounters:
                if world.entities["hero"]["status"] == "eliminated":
                    break
                incident_check(encounter.name, encounter.approaches, encounter.difficulty)

    if world.entities["hero"]["status"] == "eliminated":
        facts('The hero has status "active".', "The hero has resolve 3.")
        emit({"type": "return", "scene": 4, "resolve": 3})
    facts(
        'The hero has location "storage_building".',
        *setup_feature_facts(
            flavor.initial_features.get("storage_building", []), "storage_building", "storage_building"
        ),
        'The enemy has status "open".',
        "The enemy has effort 3.",
        "The enemy has round 1.",
    )
    emit({"type": "reveal", "threat": asdict(oracle.threat)})
    while int(world.entities["enemy"]["effort"]) > 0 and world.entities["hero"]["status"] == "active":
        round_no = int(world.entities["enemy"]["round"])
        check(
            "storage building combat",
            ("ranged", "mental") if round_no == 1 else ("melee",),
            4 if round_no == 1 else 5,
            "enemy",
        )
        if int(world.entities["enemy"]["effort"]) > 0 and world.entities["hero"]["status"] == "active":
            if round_no >= config.max_combat_rounds:
                break
            facts(f"The enemy has round {round_no + 1}.")
    hero_eliminated = world.entities["hero"]["status"] == "eliminated"
    if hero_eliminated or int(world.entities["enemy"]["effort"]) > 0:
        result = "overcome_in_combat" if hero_eliminated else "combat_round_limit"
        emit({"type": "end", "result": result})
        return {
            "seed": seed,
            "config": asdict(config),
            "flavor": asdict(flavor),
            "result": result,
            "events": events,
            "journal": journal,
            "world": world.entities,
        }
    facts('The enemy has status "defeated".', "The horde has effort 3.")
    traps = decision("rig traps", ("yes", "no"), "yes" if config.traps else "no") == "yes"
    if traps:
        check("rig traps", ("crafty",), 4, "horde")
    gasoline = False
    if world.entities["hero"]["status"] == "active":
        gasoline = decision("douse building", ("yes", "no"), "yes" if config.gasoline else "no") == "yes"
        if gasoline:
            check("douse building", ("brawny",), 4, "horde")
    if world.entities["hero"]["status"] == "active":
        check("crawl to garage", ("agile",), 4 + int(traps) + int(gasoline))
    horde = int(world.entities["horde"]["effort"])
    facts(f"The horde has effort {horde}.")
    result = "dead_in_escape" if world.entities["hero"]["status"] == "eliminated" else "escaped"
    if result == "escaped":
        facts(
            'The hero has location "garage".',
            'The truck_keys has name "the truck keys".',
            'The truck_keys has location "garage".',
            'The truck_keys has status "found".',
            *setup_feature_facts(flavor.initial_features.get("garage", []), "garage", "garage"),
        )
    twist = draw_twist(rng)
    prompt = twist_prompt(flavor.twists, twist)
    emit(
        {
            "type": "epilogue",
            "result": result,
            "horde_effort": horde,
            "truck_keys": world.entities.get("truck_keys", {}).get("status") == "found",
            "known_features": known_features(world.entities),
            "twist_faces": twist,
            "twist_table": "dead-of-winter",
            **({"twist_prompt": prompt} if prompt is not None else {}),
        }
    )
    emit({"type": "end", "result": result})
    return {
        "seed": seed,
        "config": asdict(config),
        "flavor": asdict(flavor),
        "result": result,
        "events": events,
        "journal": journal,
        "world": world.entities,
    }
