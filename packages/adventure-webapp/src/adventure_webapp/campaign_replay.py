"""Replay support for the bounded standalone campaign records."""

from __future__ import annotations

import re
from dataclasses import asdict
from typing import Any

from fused.tce import World, parse

from .tricube import Challenge, resolve_challenge


def validate_recorded_roll(record: dict[str, Any], roll: object) -> None:
    """Check a recorded resolution using the challenge inputs saved by the runner."""
    if "challenge_inputs" not in record:
        return  # Older records only support TCE projection replay.
    inputs = record["challenge_inputs"]
    flags = {"trait_or_style_matches", "outside_concept", "dangerous", "use_quirk", "bonus_die"}
    if not isinstance(inputs, dict) or set(inputs) != flags | {"difficulty", "available_karma"}:
        raise ValueError("invalid recorded challenge inputs")
    if any(type(inputs[key]) is not bool for key in flags):
        raise ValueError("recorded challenge flags must be booleans")
    difficulty, karma = inputs["difficulty"], inputs["available_karma"]
    if type(difficulty) is not int or type(karma) is not int or karma < 0:
        raise ValueError("invalid recorded difficulty or karma")
    for field, key in (
        ("base_difficulty", "difficulty"),
        ("dangerous", "dangerous"),
        ("quirk_used", "use_quirk"),
        ("outside_concept", "outside_concept"),
    ):
        if field in record and record[field] != inputs[key]:
            raise ValueError("recorded challenge inputs disagree with the turn")
    if ("benefit_used" in record) and (record["benefit_used"] is not None) != inputs["bonus_die"]:
        raise ValueError("recorded bonus die disagrees with the turn")
    if not isinstance(roll, dict) or not isinstance(roll.get("dice"), (list, tuple)):
        raise TypeError("recorded roll requires dice")
    dice = tuple(roll["dice"])
    if any(type(die) is not int for die in dice):
        raise ValueError("recorded dice must be integers")
    for key in ("karma_spent", "resolve_recovered"):
        if type(roll.get(key)) is not int or roll[key] not in (0, 1):
            raise ValueError("invalid recorded resource decision")
    result = resolve_challenge(
        Challenge(difficulty, **{key: inputs[key] for key in flags}),
        dice,
        spend_karma=bool(roll["karma_spent"]),
        recover_resolve=bool(roll["resolve_recovered"]),
        available_karma=karma,
    )
    for key, expected in asdict(result).items():
        if key != "dice" and (type(roll.get(key)) is not type(expected) or roll[key] != expected):
            raise ValueError(f"recorded roll disagrees with challenge resolution: {key}")
    if "outcome" in record and record["outcome"] != ("success" if result.succeeded else "failure"):
        raise ValueError("recorded outcome disagrees with challenge resolution")


def validate_feature_sources(journal: list[str]) -> None:
    """Check each recorded feature source at the point it was written."""
    latest_attempt: dict[str, int] = {}
    latest_setup_attempt = 0
    challenge_names: dict[str, str] = {}
    complications: set[str] = set()
    for index, line in enumerate(journal, 1):
        statements = parse(line)
        for statement in statements:
            subject, value = statement.subject, statement.value
            if statement.op == "set":
                if statement.key == "name" and subject.startswith("challenge_") and isinstance(value, str):
                    challenge_names[subject] = value
                if statement.key == "status" and value == "active" and re.fullmatch(r"complication_[0-9]+", subject):
                    complications.add(subject)
                if statement.key == "source" and subject.startswith("feature_"):
                    expected = (
                        latest_setup_attempt if subject.startswith("feature_setup_") else latest_attempt.get(subject, 0)
                    )
                    _validate_source(subject, value, index, expected, complications)
            elif len(statements) == 1:
                if statement.op == "address" and re.fullmatch(r"complication_[0-9]+", str(value)):
                    latest_setup_attempt = index
                    latest_attempt[f"feature_{str(value).removeprefix('complication_')}"] = index
                elif statement.op == "attempt":
                    latest_setup_attempt = index
                    latest_attempt[f"feature_interaction_{value}_{statement.key}"] = index
                elif statement.op == "face" and str(value) in challenge_names:
                    latest_setup_attempt = index
                    stem = challenge_names[str(value)].replace(" ", "_")
                    latest_attempt[f"feature_challenge_{stem}"] = index
                    latest_attempt[f"feature_approach_{stem}_{statement.key}"] = index


def _validate_source(
    feature: str, source: str | int, index: int, expected_attempt: int, complications: set[str]
) -> None:
    if not isinstance(source, str):
        raise TypeError("feature source must be a string")
    if source.startswith("entity:"):
        target = source.removeprefix("entity:")
        if target not in complications or feature != f"feature_{target.removeprefix('complication_')}":
            raise ValueError("feature source refers to an unrelated entity")
        if expected_attempt:
            raise ValueError("feature source must refer to the latest matching attempt")
        return
    match = re.fullmatch(r"journal:([1-9][0-9]*)", source)
    if not match:
        raise ValueError("invalid feature source")
    position = int(match.group(1))
    if position >= index:
        raise ValueError("feature source must refer to an earlier journal attempt")
    if expected_attempt != position:
        raise ValueError("feature source refers to a stale or unrelated attempt")


def replay_gangsters(record: dict[str, Any]) -> World:
    """Replay a complete standalone mission's TCE projection without rolling."""
    initial, turns, journal = record.get("initial_tce"), record.get("turns"), record.get("journal")
    if not isinstance(initial, str) or not initial or not isinstance(turns, list) or not turns:
        raise ValueError("record requires initial TCE and ordered turns")
    lines: list[str] = []
    for turn in turns:
        if not isinstance(turn, dict) or not isinstance(turn.get("tce"), list) or not turn["tce"]:
            raise ValueError("each turn requires TCE statements")
        if not all(isinstance(line, str) for line in turn["tce"]):
            raise ValueError("turn TCE statements must be strings")
        validate_recorded_roll(turn, turn.get("roll"))
        lines.extend(turn["tce"])
    if lines != journal:
        raise ValueError("turn statements do not match journal")
    world = World()
    world.execute(parse(initial))
    for line in lines:
        world.execute(parse(line))
    if world.entities != record.get("world"):
        raise ValueError("recorded projection does not match replayed facts")
    result = record.get("result")
    resolved = world.entities.get("mission", {}).get("status") == "resolved"
    eliminated = world.entities.get("hero", {}).get("resolve") == 0
    if not (
        (result == "completed" and resolved and not eliminated)
        or (result == "eliminated" and eliminated)
        or (result == "turn_limit" and not resolved and not eliminated)
    ):
        raise ValueError("result is inconsistent with the replayed world")
    validate_feature_sources(lines)
    return world
