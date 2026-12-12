"""A bounded, state-aware oracle for the adventure playthrough.

The dictionary supplies fictional prompts. The controlled-language world stores
only facts the engine can actually validate; it does not infer prose as facts.
"""

from __future__ import annotations

import json
import random
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from fused.tce import APPROACHES, World, parse
from kanren import membero, run, var

from adventure_webapp import ambush
from adventure_webapp.response_effects import (
    establish_outcome_effect,
    features_satisfy,
    known_features,
    setup_feature_facts,
    validate_challenge_override,
    validate_feature_requirement,
    validate_outcome_effect,
    validate_response,
    validate_setup_features,
)
from adventure_webapp.tables import draw_tables, inherit_flavor, validate_twists

# Six faces of the four assignment tables in the supplied Goblin Gangsters PDF.
# Entries are intentionally short paraphrases; table order preserves face numbers.
MISSION_ACTIONS = (
    "locate or discover",
    "kidnap or purchase",
    "extort or obtain",
    "murder or destroy",
    "rob or steal",
    "frame or plant",
)
MISSION_TARGETS = (
    "secret information",
    "a traitor or snitch",
    "an important person",
    "a mysterious civilian",
    "an undercover cop",
    "drugs, guns, or cash",
)
MISSION_PLACES = (
    "a tourist hotspot",
    "a diner or nightclub",
    "an amusement park",
    "a casino or bank",
    "a high-rise building",
    "a business that might be a front",
)
MISSION_COMPLICATIONS = (
    "rival criminals",
    "a nosy journalist",
    "the police",
    "a natural disaster",
    "meddling kids",
    "a dragon",
)
MISSION_RESPONSES = (
    {
        "attempt": "The hero tries to evade the rival criminals.",
        "success": "The hero evades the rivals for now.",
        "failure": "The rivals remain an immediate obstacle.",
    },
    {
        "attempt": "The hero tries to lose the journalist.",
        "success": "The hero loses the journalist for now.",
        "failure": "The journalist remains on the hero's trail.",
    },
    {
        "attempt": "The hero tries to avoid the police.",
        "success": "The hero avoids the police for now.",
        "failure": "The police remain an immediate obstacle.",
    },
    {
        "attempt": "The hero seeks protection from the natural disaster.",
        "success": "The hero finds protection from the immediate danger.",
        "failure": "The hero does not find protection from the immediate danger.",
    },
    {
        "attempt": "The hero tries to divert the meddling kids.",
        "success": "The hero diverts the kids for now.",
        "failure": "The kids remain involved in the situation.",
    },
    {
        "attempt": "The hero tries to avoid the dragon.",
        "success": "The hero avoids the dragon for now.",
        "failure": "The dragon remains an immediate danger.",
    },
)


# Resolve each table cell's two alternatives using the target's broad type.
# This is an explicit interpretation for playable objectives, not a PDF rule.
TARGET_TYPES = ("information", "person", "person", "person", "person", "goods")
ACTION_VERBS = (
    ("locate", "locate", "locate"),
    ("purchase", "kidnap", "purchase"),
    ("obtain", "extort", "obtain"),
    ("destroy", "murder", "destroy"),
    ("steal", "rob", "steal"),
    ("plant", "frame", "plant"),
)
_TYPES = ("information", "person", "goods")
_ACTION_RELATION = tuple(
    (action, kind, verb)
    for action, verbs in zip(MISSION_ACTIONS, ACTION_VERBS, strict=True)
    for kind, verb in zip(_TYPES, verbs, strict=True)
)


def interpret_action(action_index: int, target_index: int) -> str:
    """Select the applicable verb using the finite action/target relation."""
    if not 0 <= action_index < 6 or not 0 <= target_index < 6:
        raise ValueError("mission table indexes must be in 0..5")
    verb = var()
    matches = run(0, verb, membero((MISSION_ACTIONS[action_index], TARGET_TYPES[target_index], verb), _ACTION_RELATION))
    if len(matches) != 1:
        raise ValueError("mission action has no unique interpretation for this target type")
    return str(matches[0])


def _default_mission_flavor() -> dict[str, Any]:
    return {
        "targets": [{"text": text, "type": kind} for text, kind in zip(MISSION_TARGETS, TARGET_TYPES, strict=True)],
        "places": list(MISSION_PLACES),
        "complications": list(MISSION_COMPLICATIONS),
        "responses": deepcopy(list(MISSION_RESPONSES)),
    }


def validate_mission_flavor(data: dict[str, Any]) -> dict[str, Any]:
    """Validate six target entries and six place and complication prompts."""
    required = {"targets", "places", "complications"}
    if isinstance(data, dict) and "extends" in data:
        data = inherit_flavor(data, _default_mission_flavor(), "complications")
    if (
        not isinstance(data, dict)
        or not required <= set(data)
        or set(data) - required - {"actions", "interactions", "responses", "twists", "initial_features"}
    ):
        raise ValueError(
            "mission flavor requires targets, places, and complications; actions, interactions, and responses are optional"
        )
    result = deepcopy(data)
    if "initial_features" in result:
        validate_setup_features(result["initial_features"])
    if "twists" in result:
        validate_twists(result["twists"])
    if "actions" in result:
        actions = result["actions"]
        if not isinstance(actions, list) or len(actions) != 6:
            raise ValueError("actions must contain six entries")
        for action in actions:
            if not isinstance(action, dict) or set(action) != {"text", "verbs"}:
                raise ValueError("each action requires text and verbs")
            verbs = action["verbs"]
            if not isinstance(action["text"], str) or not action["text"].strip():
                raise ValueError("action text must be nonempty")
            if not isinstance(verbs, dict) or set(verbs) != set(_TYPES):
                raise ValueError("action verbs must cover information, person, and goods")
            if any(not isinstance(verb, str) or not verb.strip() for verb in verbs.values()):
                raise ValueError("action verbs must be nonempty strings")
    for key in ("targets", "places", "complications"):
        if not isinstance(result[key], list) or len(result[key]) != 6:
            raise ValueError(f"{key} must contain six entries")
    for target in result["targets"]:
        if not isinstance(target, dict) or set(target) != {"text", "type"}:
            raise ValueError("each target requires text and type")
        if not isinstance(target["text"], str) or not target["text"].strip() or target["type"] not in _TYPES:
            raise ValueError("target text must be nonempty and type must be information, person, or goods")
    for key in ("places", "complications"):
        if any(not isinstance(item, str) or not item.strip() for item in result[key]):
            raise ValueError(f"{key} entries must be nonempty strings")
    if "responses" in result:
        responses = result["responses"]
        if not isinstance(responses, list) or len(responses) != 6:
            raise ValueError("responses must contain six entries")
        for response in responses:
            validate_response(response)
    interactions = result.get("interactions", {})
    if not isinstance(interactions, dict) or set(interactions) - {"lead", "obstacle", "mission"}:
        raise ValueError("interactions must map supported stage names to approaches")
    for stage, entries in interactions.items():
        if not isinstance(entries, list) or len(entries) < 3:
            raise ValueError(f"{stage} requires at least three interactions")
        methods = []
        for entry in entries:
            if (
                not isinstance(entry, dict)
                or not {"method", "description"} <= set(entry)
                or set(entry) - {"method", "description", "requires", "effect", "challenge", "prefer_when_available"}
            ):
                raise ValueError("each interaction requires method and description")
            method, description = entry["method"], entry["description"]
            if not isinstance(method, str) or method not in APPROACHES[stage] or method in methods:
                raise ValueError(f"unsupported or duplicate method for {stage}")
            if not isinstance(description, str) or not description.strip():
                raise ValueError("interaction description must be nonempty")
            if "prefer_when_available" in entry and not isinstance(entry["prefer_when_available"], bool):
                raise ValueError("prefer_when_available must be boolean")
            if "requires" in entry:
                validate_feature_requirement(entry["requires"])
            if "effect" in entry:
                validate_outcome_effect(entry["effect"], allow_partial=True)
            if "challenge" in entry:
                validate_challenge_override(entry["challenge"])
            methods.append(method)
        if sum("requires" not in entry for entry in entries) < 3:
            raise ValueError(f"{stage} requires at least three unconditional interactions")
    return result


@dataclass(frozen=True)
class Stage:
    entity: str
    title: str
    methods: tuple[str, ...]


@dataclass
class ControlledOracle:
    world: World
    stages: tuple[Stage, ...]
    initial_tce: str
    setup: dict[str, Any]
    journal: list[str]

    @property
    def stage_index(self) -> int:
        for index, stage in enumerate(self.stages):
            if self.world.entities[stage.entity]["status"] == "open":
                return index
        return len(self.stages)

    def _commands(self) -> dict[str, str]:
        if self.setup["template"] == "goblin-ambush":
            proposal = ambush.proposal(self.world)
            return {key: str(proposal[key]) for key in ("obvious", "option", "odd")}
        index = self.stage_index
        if index >= len(self.stages):
            raise ValueError("mission already resolved")
        stage = self.stages[index]
        failures = self.world.entities[stage.entity]["failures"]
        assert isinstance(failures, int)
        prepared = (
            int(self.world.entities.get("preparation", {}).get("status") == "ready") if stage.entity == "mission" else 0
        )
        configured = self.setup.get("flavor", {}).get("interactions", {}).get(stage.entity, [])
        requirements = {entry["method"]: entry["requires"] for entry in configured if "requires" in entry}
        allowed = [
            method
            for method in stage.methods
            if method not in requirements or features_satisfy(requirements[method], self.world.entities)
        ]
        methods = [allowed[(failures + prepared + offset) % len(allowed)] for offset in range(3)]
        if failures == 0 and not prepared:
            preferred = next(
                (
                    entry["method"]
                    for entry in configured
                    if entry.get("prefer_when_available") and entry["method"] in allowed
                ),
                None,
            )
            if preferred is not None:
                if preferred in methods:
                    index = methods.index(preferred)
                    methods[0], methods[index] = methods[index], methods[0]
                else:
                    methods[0] = preferred
        return {
            category: f"The hero attempts the {stage.entity} using the {method}."
            for category, method in zip(("obvious", "option", "odd"), methods, strict=True)
        }

    def proposal(self) -> dict[str, Any]:
        if self.setup["template"] == "goblin-ambush":
            proposal = ambush.proposal(self.world)
            for category in ("obvious", "option", "odd"):
                World(entities=self.world.entities, exits=self.world.exits).execute(parse(str(proposal[category])))
            return proposal
        index = self.stage_index
        commands = self._commands()
        # Validate all suggestions without copying the accumulated journal.
        for command in commands.values():
            World(entities=self.world.entities, exits=self.world.exits).execute(parse(command))
        objective = self.world.entities["mission"]["name"]
        location = self.world.entities["lead"]["name"]
        threat = self.world.entities["obstacle"]["name"]
        situations = (
            f"Find a lead for the objective: {objective}. Location: {location}.",
            f"Approach the objective: {objective}. Complication: {threat}.",
            f"Attempt to complete the objective: {objective}. Complication: {threat}.",
        )
        descriptions = (
            (
                f"Look for contacts who know about the objective: {objective}.",
                f"Search available records for a lead on the objective: {objective}.",
                f"Watch {location} for a lead on the objective: {objective}.",
                f"Look for witnesses with information about the objective: {objective}.",
                f"Study maps of {location} for a possible lead on the objective: {objective}.",
                f"Look for physical evidence connected to the objective: {objective}.",
            ),
            (
                f"Look for a way past the complication ({threat}) without being noticed.",
                f"Seek help or a bargain to deal with the complication ({threat}).",
                f"Confront the complication ({threat}) directly.",
                f"Create a distraction to get around the complication ({threat}).",
                f"Scout the complication ({threat}) before approaching.",
                f"Look for allies who could help with the complication ({threat}).",
            ),
            (
                f"Attempt the objective directly: {objective}.",
                f"Use deception while attempting the objective: {objective}.",
                f"Try a covert approach to the objective: {objective}.",
                f"Create a diversion while attempting the objective: {objective}.",
                f"Prepare equipment or a plan before attempting the objective: {objective}.",
                f"Seek assistance while attempting the objective: {objective}.",
            ),
        )
        failures = self.world.entities[self.stages[index].entity]["failures"]
        assert isinstance(failures, int)
        stage = self.stages[index]
        configured = self.setup.get("flavor", {}).get("interactions", {}).get(stage.entity, [])
        configured_descriptions = {item["method"]: item["description"] for item in configured}
        descriptions_by_category = {}
        for category, command in commands.items():
            method = parse(command)[0].key
            fallback = descriptions[index][APPROACHES[stage.entity].index(method)]
            description = configured_descriptions.get(method, fallback)
            for key, value in (("{objective}", objective), ("{location}", location), ("{threat}", threat)):
                description = description.replace(key, str(value))
            descriptions_by_category[category] = description
        situation = situations[index] + (f" Failed attempts: {failures}." if failures else "")
        return {
            "situation": situation,
            "position": "risky",
            "effect": "standard",
            "descriptions": descriptions_by_category,
            "known_features": known_features(self.world.entities),
            **commands,
        }

    def is_preparation(self, command: str) -> bool:
        """A plan or equipment preparation is not an attempt to finish the objective."""
        self.validate_pick(command)
        statement = parse(command)[0]
        return self.stages[self.stage_index].entity == "mission" and statement.key == "preparation"

    def validate_pick(self, command: str) -> None:
        if command not in self._commands().values():
            raise ValueError("action is not a current oracle option")
        World(entities=self.world.entities, exits=self.world.exits).execute(parse(command))

    def resolve(
        self, command: str, outcome: str, clock_completed: bool, combat_roll: dict[str, Any] | None = None
    ) -> list[str]:
        if command not in self._commands().values():
            raise ValueError("action is not a current oracle option")
        if outcome not in {"failure", "partial", "success", "critical"}:
            raise ValueError("unknown roll outcome")
        if self.setup["template"] == "goblin-ambush":
            if combat_roll is None:
                raise ValueError("combat roll required")
            lines = [command, *ambush.outcome_facts(self.world, combat_roll)]
            self.world.execute(parse(" ".join(lines)))
            self.journal.extend(lines)
            return lines
        stage = self.stages[self.stage_index]
        lines = [command]
        method = parse(command)[0].key
        entry = self.interaction_config(stage.entity, method)
        effect = entry.get("effect", {})
        if outcome in effect:
            entity = f"feature_interaction_{stage.entity}_{method}"
            lines.extend(
                establish_outcome_effect(
                    effect, outcome, entity, self.world.entities, source=f"journal:{len(self.journal) + 1}"
                )
            )
        # The first two stages advance only on progress; the final stage stays
        # open until the authoritative progress clock is actually complete.
        if outcome == "failure":
            failures = self.world.entities[stage.entity]["failures"]
            assert isinstance(failures, int)
            lines.append(f"The {stage.entity} has failures {failures + 1}.")
        elif self.is_preparation(command):
            lines.append('The preparation has status "ready".')
        elif self.stage_index < len(self.stages) - 1 or clock_completed:
            lines.append(f'The {stage.entity} has status "resolved".')
            if self.stage_index + 1 < len(self.stages):
                next_stage = self.stages[self.stage_index + 1]
                lines.append(f'The {next_stage.entity} has status "open".')
        statements = parse(" ".join(lines))
        self.world.execute(statements)
        self.journal.extend(lines)
        return lines

    def interaction_config(self, stage: str, method: str) -> dict[str, Any]:
        configured = self.setup.get("flavor", {}).get("interactions", {}).get(stage, [])
        return next((item for item in configured if item["method"] == method), {})

    def export(self) -> dict[str, Any]:
        return {
            "initial_tce": self.initial_tce,
            "journal": list(self.journal),
            "world": deepcopy(self.world.entities),
            "setup": deepcopy(self.setup),
            "stage": self.stage_index,
        }


def create_oracle(
    template_id: str,
    seed: int,
    actor: str,
    objective: str,
    location: str,
    threat: str,
    mission_flavor: dict[str, Any] | None = None,
) -> ControlledOracle:
    setup: dict[str, Any] = {"template": template_id, "seed": seed}
    if mission_flavor is not None and template_id != "goblin-gangsters":
        raise ValueError("mission flavor requires goblin-gangsters")
    if template_id == "goblin-gangsters":
        flavor = validate_mission_flavor(mission_flavor) if mission_flavor is not None else _default_mission_flavor()
        actions = flavor.get(
            "actions",
            [
                {"text": text, "verbs": dict(zip(_TYPES, verbs, strict=True))}
                for text, verbs in zip(MISSION_ACTIONS, ACTION_VERBS, strict=True)
            ],
        )
        rng = random.Random(seed)
        draws = draw_tables(
            rng,
            {
                "action": tuple(item["text"] for item in actions),
                "target": tuple(item["text"] for item in flavor["targets"]),
                "place": flavor["places"],
                "complication": flavor["complications"],
            },
        )
        faces = [result.face - 1 for result in draws.values()]
        action = actions[faces[0]]["text"]
        target = flavor["targets"][faces[1]]["text"]
        target_type = flavor["targets"][faces[1]]["type"]
        location = flavor["places"][faces[2]]
        threat = flavor["complications"][faces[3]]
        verb = actions[faces[0]]["verbs"][target_type]
        objective = f"{verb} {target}"
        setup.update(
            {
                "faces": [n + 1 for n in faces],
                "action": action,
                "verb": verb,
                "objective": objective,
                "target_type": target_type,
                "flavor": flavor,
                "target": target,
                "location": location,
                "complication": threat,
            }
        )
    stages = (
        Stage("lead", "Find a lead", APPROACHES["lead"]),
        Stage("obstacle", "Approach the objective", APPROACHES["obstacle"]),
        Stage("mission", "Complete the objective", APPROACHES["mission"]),
    )
    if template_id == "goblin-gangsters":
        configured = flavor.get("interactions", {})
        stages = tuple(
            Stage(stage.entity, stage.title, tuple(entry["method"] for entry in configured[stage.entity]))
            if stage.entity in configured
            else stage
            for stage in stages
        )
    if template_id == "goblin-ambush":
        stages = (Stage("combat", "Fight the raiders", APPROACHES["combat"]),)
    names = {"lead": location, "obstacle": threat, "mission": objective, "combat": threat}

    def quote(value: str) -> str:
        return json.dumps(value, ensure_ascii=False)

    sentences = [f"The hero has name {quote(actor)}.", f"The hero has location {quote(location)}."]
    for index, stage in enumerate(stages):
        status = "open" if index == 0 else "pending"
        sentences.extend(
            (
                f"The {stage.entity} has name {quote(names[stage.entity])}.",
                f"The {stage.entity} has location {quote(location)}.",
                f'The {stage.entity} has status "{status}".',
                f"The {stage.entity} has failures 0.",
            )
        )
    if template_id == "goblin-ambush":
        sentences.extend(ambush.initial_facts(location))
    if template_id == "goblin-gangsters":
        sentences.extend(setup_feature_facts(flavor.get("initial_features", []), "mission", location))
    initial = " ".join(sentences)
    world = World()
    world.execute(parse(initial))
    return ControlledOracle(world=world, stages=stages, initial_tce=initial, setup=setup, journal=[])
