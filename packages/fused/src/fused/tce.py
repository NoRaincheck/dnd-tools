"""A small, executable subset of TTRPG Controlled English.

Unsupported syntax is rejected rather than interpreted as a state change.
"""

from dataclasses import dataclass, field
from typing import cast

from kanren import membero, run, var
from lark import Lark, Transformer

_GRAMMAR = r"""
start: sentence+
?sentence: "the" NAME "has" ATTRIBUTE value "." -> set_value
         | "the" NAME "takes" "damage" INT "." -> damage
         | "the" NAME "enters" "the" NAME "." -> enter
         | "the" NAME "attacks" "the" NAME "." -> attack
         | "the" NAME "attempts" "the" NAME "using" "the" NAME "." -> attempt
         | "the" NAME "addresses" "the" NAME "using" "the" NAME "." -> address
         | "the" NAME "faces" "the" NAME "using" "the" NAME "." -> face
?value: ESCAPED_STRING -> string
      | INT -> number
ATTRIBUTE: "name" | "health" | "location" | "difficulty" | "status" | "failures" | "effort" | "resolve" | "karma" | "round" | "face" | "trait" | "style" | "concept" | "perk" | "quirk" | "visibility" | "source"
NAME: /[a-z][a-z0-9_]*/
%import common.ESCAPED_STRING
%import common.INT
%import common.WS
%ignore WS
"""


APPROACHES: dict[str, tuple[str, ...]] = {
    "lead": ("contacts", "records", "surveillance", "witnesses", "maps", "evidence"),
    "obstacle": ("stealth", "negotiation", "force", "distraction", "reconnaissance", "allies"),
    "mission": ("direct_action", "deception", "subterfuge", "diversion", "preparation", "teamwork"),
    "combat": ("shoot", "throw", "trap", "strike", "thrust", "flank"),
}
RESPONSE_APPROACHES = ("response", "agile", "brawny", "crafty", "melee", "ranged", "mental")
_APPROACH_RELATION = tuple((target, method) for target, methods in APPROACHES.items() for method in methods)


@dataclass(frozen=True)
class Statement:
    op: str
    subject: str
    key: str
    value: str | int


class _Build(Transformer):
    def string(self, items):
        import json

        return json.loads(items[0])

    def number(self, items):
        return int(items[0])

    def set_value(self, items):
        return Statement("set", str(items[0]), str(items[1]), items[2])

    def damage(self, items):
        return Statement("damage", str(items[0]), "health", int(items[1]))

    def enter(self, items):
        return Statement("enter", str(items[0]), "location", str(items[1]))

    def attack(self, items):
        return Statement("attack", str(items[0]), "target", str(items[1]))

    def attempt(self, items):
        return Statement("attempt", str(items[0]), str(items[2]), str(items[1]))

    def address(self, items):
        return Statement("address", str(items[0]), str(items[2]), str(items[1]))

    def face(self, items):
        return Statement("face", str(items[0]), str(items[2]), str(items[1]))

    def start(self, items):
        return items


_parser = Lark(_GRAMMAR, parser="lalr", transformer=_Build())


def parse(text: str) -> list[Statement]:
    """Parse the supported subset; syntax errors propagate from Lark."""
    import re

    parts = re.split(r'("(?:\\.|[^"\\])*")', text)
    return cast(
        list[Statement], _parser.parse("".join(part if i % 2 else part.lower() for i, part in enumerate(parts)))
    )


@dataclass
class World:
    entities: dict[str, dict[str, str | int]] = field(default_factory=dict)
    exits: set[tuple[str, str]] = field(default_factory=set)
    log: list[Statement] = field(default_factory=list)

    def execute(self, statements: list[Statement]) -> None:
        """Apply a batch atomically, rejecting unsupported or inconsistent actions."""
        from copy import deepcopy

        entities = deepcopy(self.entities)
        for statement in statements:
            actor = entities.setdefault(statement.subject, {})
            if statement.op == "set":
                if statement.key in {"health", "difficulty", "failures", "effort", "resolve", "karma", "round", "face"}:
                    if not isinstance(statement.value, int) or statement.value < 0:
                        raise ValueError("numeric attributes must be nonnegative integers")
                elif not isinstance(statement.value, str):
                    raise ValueError("name and location must be strings")
                actor[statement.key] = statement.value
            elif statement.op == "damage":
                health = actor.get("health")
                if not isinstance(health, int) or not isinstance(statement.value, int) or statement.value < 0:
                    raise ValueError("damage requires known health and a nonnegative amount")
                actor["health"] = max(0, health - statement.value)
            elif statement.op == "enter":
                location = actor.get("location")
                if not isinstance(location, str) or (location, statement.value) not in self.exits:
                    raise ValueError("destination is not adjacent")
                actor["location"] = statement.value
            elif statement.op == "attempt":
                if not run(1, var(), membero((statement.value, statement.key), _APPROACH_RELATION)):
                    raise ValueError("unknown approach for target")
                target = entities.get(str(statement.value), {})
                locations = tuple(
                    (name, data.get("location")) for name, data in entities.items() if data.get("location")
                )
                place = var()
                if target.get("status") != "open" or not run(
                    1,
                    place,
                    membero((statement.subject, place), locations),
                    membero((statement.value, place), locations),
                ):
                    raise ValueError("attempt requires an open target in the same location")
            elif statement.op == "address":
                target = entities.get(str(statement.value), {})
                location = actor.get("location")
                if statement.key not in RESPONSE_APPROACHES:
                    raise ValueError("unknown response approach")
                if target.get("status") != "active" or not location or location != target.get("location"):
                    raise ValueError("response requires an active target in the same location")
            elif statement.op == "face":
                target = entities.get(str(statement.value), {})
                location = actor.get("location")
                if statement.key not in RESPONSE_APPROACHES[1:]:
                    raise ValueError("unknown challenge approach")
                if target.get("status") != "open" or not location or location != target.get("location"):
                    raise ValueError("challenge requires an open target in the same location")
            elif statement.op == "attack":
                target = entities.get(str(statement.value), {})
                locations = tuple(
                    (name, data.get("location")) for name, data in entities.items() if data.get("location")
                )
                x = var()
                if not target or not run(
                    1, x, membero((statement.subject, x), locations), membero((statement.value, x), locations)
                ):
                    raise ValueError("attack requires a target in the same location")
            else:
                raise ValueError(f"unsupported operation: {statement.op}")
        self.entities = entities
        self.log.extend(statements)
