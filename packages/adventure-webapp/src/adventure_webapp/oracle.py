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
        methods = [stage.methods[(failures + offset) % len(stage.methods)] for offset in range(3)]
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
        descriptions_by_category = {
            category: descriptions[index][(failures + offset) % len(descriptions[index])]
            for offset, category in enumerate(("obvious", "option", "odd"))
        }
        situation = situations[index] + (f" Failed attempts: {failures}." if failures else "")
        return {
            "situation": situation,
            "position": "risky",
            "effect": "standard",
            "descriptions": descriptions_by_category,
            **commands,
        }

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
        # The first two stages advance only on progress; the final stage stays
        # open until the authoritative progress clock is actually complete.
        if outcome == "failure":
            failures = self.world.entities[stage.entity]["failures"]
            assert isinstance(failures, int)
            lines.append(f"The {stage.entity} has failures {failures + 1}.")
        elif self.stage_index < len(self.stages) - 1 or clock_completed:
            lines.append(f'The {stage.entity} has status "resolved".')
            if self.stage_index + 1 < len(self.stages):
                next_stage = self.stages[self.stage_index + 1]
                lines.append(f'The {next_stage.entity} has status "open".')
        statements = parse(" ".join(lines))
        self.world.execute(statements)
        self.journal.extend(lines)
        return lines

    def export(self) -> dict[str, Any]:
        return {
            "initial_tce": self.initial_tce,
            "journal": list(self.journal),
            "world": deepcopy(self.world.entities),
            "setup": deepcopy(self.setup),
            "stage": self.stage_index,
        }


def create_oracle(
    template_id: str, seed: int, actor: str, objective: str, location: str, threat: str
) -> ControlledOracle:
    setup: dict[str, Any] = {"template": template_id, "seed": seed}
    if template_id == "goblin-gangsters":
        rng = random.Random(seed)
        faces = [rng.randrange(6) for _ in range(4)]
        action = MISSION_ACTIONS[faces[0]]
        target = MISSION_TARGETS[faces[1]]
        location = MISSION_PLACES[faces[2]]
        threat = MISSION_COMPLICATIONS[faces[3]]
        verb = interpret_action(faces[0], faces[1])
        objective = f"{verb} {target}"
        setup.update(
            {
                "faces": [n + 1 for n in faces],
                "action": action,
                "verb": verb,
                "objective": objective,
                "target_type": TARGET_TYPES[faces[1]],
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
    initial = " ".join(sentences)
    world = World()
    world.execute(parse(initial))
    return ControlledOracle(world=world, stages=stages, initial_tce=initial, setup=setup, journal=[])
