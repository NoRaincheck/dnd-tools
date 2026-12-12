"""Bounded player-facing projections of standalone campaign records.

These projections suppress structured internal facts; authored prose is not
inspected and may itself reveal information. They are not replay records.
"""

from __future__ import annotations

from typing import Any

_WINTER_FIELDS = {
    "incident": (
        "scene",
        "tables",
        "encounter_face",
        "described",
        "known_features",
        "active_complications",
        "available_benefits",
        "known_evidence",
    ),
    "encounter": ("scene", "name", "description", "known_features", "hero_rolls"),
    "response_offer": ("target", "description", "base_difficulty", "dangerous", "approaches"),
    "decision": ("prompt", "options", "selected"),
    "roll": ("name", "dice", "difficulty"),
    "challenge": (
        "name",
        "approach",
        "outside_concept",
        "difficulty",
        "base_difficulty",
        "dangerous",
        "quirk_used",
        "benefit_used",
        "karma_spent",
        "karma_recovered",
        "resolve_recovered",
        "dice",
        "successes",
        "known_features",
        "outcome_text",
        "target",
        "critical_failure",
        "narrative_effect",
        "resolve_lost",
    ),
    "return": ("scene", "resolve"),
    "epilogue": (
        "result",
        "horde_effort",
        "truck_keys",
        "twist_faces",
        "twist_table",
        "twist_prompt",
        "known_features",
    ),
    "end": ("result",),
}
_GANGSTER_TURN_FIELDS = (
    "stage",
    "choices",
    "descriptions",
    "known_features",
    "picked",
    "command",
    "roll",
    "base_difficulty",
    "dangerous",
    "response_approach",
    "quirk_used",
    "benefit_used",
    "decisions",
    "outcome",
    "narrative_effect",
    "response_text",
)


def winter_event(event: dict[str, Any]) -> dict[str, Any] | None:
    kind = event.get("type")
    if kind == "reveal":
        return {"type": "encounter", "description": "Monsters attack the storage building."}
    if kind not in _WINTER_FIELDS:
        return None
    return {"type": kind, **{key: event[key] for key in _WINTER_FIELDS[kind] if key in event}}


def gangster_event(event: dict[str, Any]) -> dict[str, Any] | None:
    if event.get("type") == "roll":
        return {key: event[key] for key in ("type", "method", "dice", "difficulty") if key in event}
    if event.get("type") == "turn":
        turn = event["turn"]
        return {"type": "turn", "turn": {key: turn[key] for key in _GANGSTER_TURN_FIELDS if key in turn}}
    return None


def winter_view(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "view": "player",
        "replayable": False,
        "result": record["result"],
        "events": [public for event in record["events"] if (public := winter_event(event)) is not None],
    }


def gangster_view(record: dict[str, Any]) -> dict[str, Any]:
    setup = record["setup"]
    return {
        "view": "player",
        "replayable": False,
        "result": record["result"],
        "assignment": {key: setup[key] for key in ("objective", "location", "complication")},
        "turns": [{key: turn[key] for key in _GANGSTER_TURN_FIELDS if key in turn} for turn in record["turns"]],
        "twist": record.get("twist"),
    }
