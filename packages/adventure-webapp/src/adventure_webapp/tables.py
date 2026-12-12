"""Seeded prompt tables. Results are prompts, not established world facts."""

from __future__ import annotations

import random
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any


def inherit_flavor(data: dict[str, Any], defaults: dict[str, Any], complication_key: str) -> dict[str, Any]:
    """Overlay whole fields when a flavor explicitly extends the built-in one."""
    if data.get("extends") != "default":
        raise ValueError('flavor extends must be "default"')
    overrides = {key: value for key, value in data.items() if key != "extends"}
    if complication_key in overrides:
        # An inherited response would refer to the old prompt at that face.
        defaults = {key: value for key, value in defaults.items() if key != "responses"}
    return defaults | overrides


@dataclass(frozen=True)
class TableResult:
    face: int
    value: str


def draw_tables(
    rng: random.Random,
    tables: Mapping[str, Sequence[str]],
    excluded: Mapping[str, Sequence[int]] | None = None,
) -> dict[str, TableResult]:
    """Draw once per table, excluding prior 1-based faces for that table.

    Conditioning on the allowed faces has the same distribution as rerolling
    excluded faces, and terminates even when only one face remains.
    """
    excluded = excluded or {}
    if set(excluded) - set(tables):
        raise ValueError("excluded faces refer to an unknown table")
    candidates: dict[str, list[int]] = {}
    for name, entries in tables.items():
        if not entries or any(not entry for entry in entries):
            raise ValueError(f"table {name!r} must contain nonempty entries")
        forbidden = set(excluded.get(name, ()))
        if any(face < 1 or face > len(entries) for face in forbidden):
            raise ValueError(f"invalid excluded face for table {name!r}")
        candidates[name] = [face for face in range(1, len(entries) + 1) if face not in forbidden]
        if not candidates[name]:
            raise ValueError(f"no faces available for table {name!r}")
    result = {}
    for name, entries in tables.items():
        faces = candidates[name]
        face = faces[rng.randrange(len(faces))]
        result[name] = TableResult(face=face, value=entries[face - 1])
    return result


def draw_twist(rng: random.Random) -> tuple[int, int]:
    """Draw the ordered d6 pair indexing a 36-symbol inspiration table.

    The pair identifies a symbol; it does not establish a narrative fact.
    """
    return rng.randint(1, 6), rng.randint(1, 6)


def validate_twists(twists: object) -> None:
    """Validate an optional, possibly incomplete mapping of ordered d6 pairs."""
    if not isinstance(twists, dict) or any(
        not isinstance(key, str)
        or not re.fullmatch(r"[1-6][1-6]", key)
        or not isinstance(value, str)
        or not value.strip()
        for key, value in twists.items()
    ):
        raise ValueError("twists must map ordered d6 pairs such as 12 to nonempty prompts")


def twist_prompt(twists: Mapping[str, str], faces: tuple[int, int]) -> str | None:
    """Return authored inspiration for the rolled pair, if one exists."""
    return twists.get(f"{faces[0]}{faces[1]}")
