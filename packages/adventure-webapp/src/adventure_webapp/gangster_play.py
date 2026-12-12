"""Bounded Tricube Tales runner for the generated Goblin Gangsters assignment."""

from __future__ import annotations

import json
import random
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any

from fused.tce import APPROACHES, parse

from .character import CharacterProfile
from .oracle import create_oracle
from .response_effects import (
    challenge_settings,
    initial_effect,
    outcome_effect,
    response_approaches,
    response_is_available,
)
from .tables import draw_twist, twist_prompt
from .tricube import Challenge, resolve_challenge, roll_dice


@dataclass(frozen=True)
class GangsterRules:
    """Explicit GM rulings for the finite controlled approaches.

    The three stages are a repository adaptation, not a source rule. A method's
    trait and concept applicability cannot be inferred from its name.
    """

    difficulty: int = 5
    matching_methods: tuple[str, ...] = ()
    outside_concept: tuple[str, ...] = ()
    dangerous_methods: tuple[str, ...] = ()
    perk_methods: tuple[str, ...] = ()
    quirk_methods: tuple[str, ...] = ()
    spend_benefits: bool = False
    address_complications: bool = True

    def __post_init__(self) -> None:
        if self.difficulty not in (4, 5, 6):
            raise ValueError("difficulty must be 4, 5, or 6")
        supported = {method for stage in ("lead", "obstacle", "mission") for method in APPROACHES[stage]} | {"response"}
        if any(
            method not in supported
            for group in (
                self.matching_methods,
                self.outside_concept,
                self.dangerous_methods,
                self.perk_methods,
                self.quirk_methods,
            )
            for method in group
        ):
            raise ValueError("rules contain an unsupported method")


def play_gangsters(
    seed: int,
    rules: GangsterRules | None = None,
    *,
    actor: str = "Goblin",
    mission_flavor: dict[str, Any] | None = None,
    character: CharacterProfile | None = None,
    choose: Callable[[dict[str, Any]], str] | None = None,
    decide: Callable[[str, tuple[str, ...], str], str] | None = None,
    observe: Callable[[dict[str, Any]], None] | None = None,
    max_turns: int = 100,
) -> dict[str, Any]:
    """Resolve each stage with Tricube dice; preparation cannot finish a job.

    The default policy responds to active complications when enabled and
    selects an objective action after a failed response. Rules do not infer trait,
    concept, danger, perk or quirk applicability from prose. Decisions default
    to declining resource use. Stopping at the turn limit is not success.
    """
    if max_turns < 1:
        raise ValueError("max_turns must be positive")
    rules = rules or GangsterRules()
    character = character or CharacterProfile()
    if character.name is not None and character.name != actor:
        raise ValueError("character name must match actor")
    if character.style is not None:
        raise ValueError("Goblin Gangsters does not select a combat style")
    oracle = create_oracle("goblin-gangsters", seed, actor, "", "", "", mission_flavor)
    character_lines = character.tce()
    initial = " ".join([oracle.initial_tce, *character_lines, "The hero has karma 3.", "The hero has resolve 3."])
    oracle.world.execute(parse(" ".join([*character_lines, "The hero has karma 3.", "The hero has resolve 3."])))
    rng = random.Random(f"{seed}:challenge-dice")
    complication_rng = random.Random(f"{seed}:complications")
    turns = []
    response_failed = False
    for _ in range(max_turns):
        proposal = oracle.proposal()
        proposal["character"] = {key: value for key, value in asdict(character).items() if value is not None}
        active_entities = [
            (entity, data["name"])
            for entity, data in oracle.world.entities.items()
            if entity.startswith("complication_") and data.get("status") == "active"
        ]
        active = [name for _, name in active_entities]
        available_benefits = [
            (entity, data["name"])
            for entity, data in oracle.world.entities.items()
            if entity.startswith("benefit_") and data.get("status") == "available"
        ]
        benefits = [name for _, name in available_benefits]
        if active:
            proposal["situation"] += " Additional active complications: " + "; ".join(str(v) for v in active) + "."
        if benefits:
            proposal["situation"] += " Available benefits: " + "; ".join(str(v) for v in benefits) + "."
        response = None
        response_offered = False
        responses = oracle.setup["flavor"].get("responses")
        for target, label in active_entities:
            if oracle.world.entities[target].get("location") != oracle.world.entities["hero"].get("location"):
                continue
            face = int(oracle.world.entities[target]["face"])
            response = responses[face - 1] if responses is not None else None
            if not response_is_available(response, oracle.world.entities):
                continue
            proposal["odd"] = f"The hero addresses the {target} using the response."
            proposal["descriptions"]["odd"] = (
                response["attempt"] if response else f"Respond to the active complication: {label}."
            )
            response_difficulty, response_dangerous = challenge_settings(
                response, rules.difficulty, "response" in rules.dangerous_methods
            )
            proposal["response_challenge"] = {
                "base_difficulty": response_difficulty,
                "dangerous": response_dangerous,
                "approaches": response_approaches(response),
            }
            response_offered = True
            break
        auto_respond = response_offered and rules.address_complications and not response_failed
        category = choose(proposal) if choose else ("odd" if auto_respond else "obvious")
        if category not in ("obvious", "option", "odd"):
            raise ValueError("choice must be obvious, option, or odd")
        command = str(proposal[category])
        statement = parse(command)[0]
        if statement.op == "address":
            # Validate without changing the authoritative world or its journal.
            from fused.tce import World

            World(entities=oracle.world.entities, exits=oracle.world.exits).execute([statement])
        else:
            oracle.validate_pick(command)
        method = statement.key
        decisions: list[dict[str, str]] = []

        def decision(
            prompt: str, options: tuple[str, ...], default: str, record: list[dict[str, str]] = decisions
        ) -> str:
            answer = decide(prompt, options, default) if decide else default
            if answer not in options:
                raise ValueError(f"invalid decision for {prompt}")
            record.append({"prompt": prompt, "answer": answer})
            return answer

        selected_approach = None
        matches = method in rules.matching_methods
        if statement.op == "address":
            approaches = response_approaches(response)
            default = character.trait if character.trait in approaches else approaches[0]
            selected_approach = decision("response approach", approaches, default) if len(approaches) > 1 else default
            if selected_approach != "response":
                matches = selected_approach == character.trait
            command = f"The hero addresses the {statement.value} using the {selected_approach}."
            statement = parse(command)[0]
            World(entities=oracle.world.entities, exits=oracle.world.exits).execute([statement])
        use_quirk = method in rules.quirk_methods and decision("use quirk", ("yes", "no"), "no") == "yes"
        base_pool = (3 if matches else 2) - int(method in rules.outside_concept)
        use_benefit = (
            rules.spend_benefits
            and bool(available_benefits)
            and base_pool < 3
            and decision("use benefit", ("yes", "no"), "yes") == "yes"
        )
        benefit_used = available_benefits[0][0] if use_benefit else None
        configured = response if statement.op == "address" else oracle.interaction_config(str(statement.value), method)
        difficulty, dangerous = challenge_settings(configured, rules.difficulty, method in rules.dangerous_methods)
        challenge = Challenge(
            difficulty,
            matches,
            method in rules.outside_concept,
            dangerous,
            use_quirk,
            bonus_die=use_benefit,
        )
        dice = roll_dice(challenge, rng)
        if observe:
            observe({"type": "roll", "method": method, "dice": dice, "difficulty": difficulty + int(use_quirk)})
        karma = int(oracle.world.entities["hero"]["karma"])
        available_karma = karma + int(use_quirk)
        spend = (
            method in rules.perk_methods
            and available_karma > 0
            and decision("spend karma", ("yes", "no"), "no") == "yes"
        )
        initial_result = resolve_challenge(challenge, dice, spend_karma=spend, available_karma=available_karma)
        recover_resolve = (
            use_quirk
            and initial_result.succeeded
            and karma - int(spend) >= 0
            and decision("quirk recovery", ("karma", "resolve"), "karma") == "resolve"
        )
        result = resolve_challenge(
            challenge, dice, spend_karma=spend, available_karma=available_karma, recover_resolve=recover_resolve
        )
        outcome = "success" if result.succeeded else "failure"
        response_failed = statement.op == "address" and not result.succeeded
        # Each stage is a single challenge in this adaptation. The source has
        # no progress clock; a successful actual objective attempt resolves it.
        if statement.op == "address":
            statements = [command]
            if result.succeeded:
                statements.append(f'The {statement.value} has status "handled".')
            statements.extend(
                outcome_effect(
                    str(statement.value),
                    response,
                    result.succeeded,
                    oracle.world.entities,
                    source=f"journal:{len(oracle.journal) + 1}",
                )
            )
            oracle.world.execute(parse(" ".join(statements)))
            oracle.journal.extend(statements)
        else:
            statements = oracle.resolve(command, outcome, clock_completed=result.succeeded)
        resolve = max(0, int(oracle.world.entities["hero"]["resolve"]) - result.resolve_lost) + result.resolve_recovered
        karma += result.karma_recovered - result.karma_spent
        facts = [f"The hero has resolve {resolve}.", f"The hero has karma {karma}."]
        if benefit_used:
            facts.append(f'The {benefit_used} has status "spent".')
        narrative_effect = None
        if result.critical_failure:
            existing = {str(value) for value in active} | {str(oracle.setup["complication"])}
            table = oracle.setup["flavor"]["complications"]
            candidates = [(index + 1, text) for index, text in enumerate(table) if text not in existing]
            if not candidates:
                candidates = list(enumerate(table, start=1))
            face, name = complication_rng.choice(candidates)
            entity = f"complication_{len(turns) + 1}"
            facts += [
                f"The {entity} has name {json.dumps(name, ensure_ascii=False)}.",
                f"The {entity} has face {face}.",
                f"The {entity} has location {json.dumps(oracle.world.entities['hero']['location'], ensure_ascii=False)}.",
                f'The {entity} has status "active".',
            ]
            responses = oracle.setup["flavor"].get("responses")
            facts.extend(
                initial_effect(
                    entity, responses[face - 1] if responses else None, str(oracle.world.entities["hero"]["location"])
                )
            )
            narrative_effect = {"type": "complication", "entity": entity, "name": name, "face": face}
        elif result.successes > 1:
            entity = f"benefit_{len(turns) + 1}"
            name = "an unspecified useful lead related to the assignment"
            facts += [f"The {entity} has name {json.dumps(name)}.", f'The {entity} has status "available".']
            narrative_effect = {"type": "benefit", "entity": entity, "name": name}
        oracle.world.execute(parse(" ".join(facts)))
        oracle.journal.extend(facts)
        turns.append(
            {
                "stage": proposal["situation"],
                "choices": {k: proposal[k] for k in ("obvious", "option", "odd")},
                "descriptions": proposal["descriptions"],
                "known_features": proposal["known_features"],
                "picked": category,
                "command": command,
                "roll": asdict(result),
                "challenge_inputs": {**asdict(challenge), "available_karma": available_karma},
                "base_difficulty": difficulty,
                "dangerous": dangerous,
                "response_approach": selected_approach,
                "quirk_used": use_quirk,
                "benefit_used": benefit_used,
                "decisions": decisions,
                "outcome": outcome,
                "narrative_effect": narrative_effect,
                "response_text": response[outcome] if statement.op == "address" and response else None,
                "tce": [*statements, *facts],
            }
        )
        if observe:
            observe({"type": "turn", "turn": turns[-1]})
        if resolve == 0:
            ending = "eliminated"
            break
        if oracle.stage_index == len(oracle.stages):
            ending = "completed"
            break
    else:
        ending = "turn_limit"
    twists = oracle.setup["flavor"].get("twists", {})
    twist = None
    if twists and ending != "turn_limit":
        faces = draw_twist(random.Random(f"{seed}:gangster-twist"))
        twist = {"faces": faces, "prompt": twist_prompt(twists, faces)}
    return {
        "seed": seed,
        "rules": asdict(rules),
        "character": asdict(character),
        "setup": oracle.setup,
        "initial_tce": initial,
        "journal": oracle.journal,
        "world": oracle.world.entities,
        "turns": turns,
        "result": ending,
        "twist": twist,
    }
