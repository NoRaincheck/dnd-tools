"""Rebuild the modeled TCE world from a completed recorded playthrough."""

from __future__ import annotations

from typing import Any

from fused.tce import World, parse

from .campaign_replay import validate_feature_sources, validate_recorded_roll


def replay_winter(record: dict[str, Any]) -> World:
    """Apply recorded facts in order without rolling or invoking an oracle.

    The record is a completed run, not an interrupted-session resume format.
    Reject missing/reordered records, duplicate or absent end markers, and a
    projection inconsistent with the stored world and journal.
    """
    events = record.get("events")
    if not isinstance(events, list) or not events:
        raise ValueError("record requires ordered events")
    world = World()
    journal: list[str] = []
    ends = []
    for seq, event in enumerate(events, 1):
        if not isinstance(event, dict) or event.get("seq") != seq:
            raise ValueError("event sequence must be contiguous")
        if event.get("type") == "facts":
            lines = event.get("tce")
            if not isinstance(lines, list) or not lines or not all(isinstance(line, str) for line in lines):
                raise ValueError("facts event requires TCE statements")
            world.execute(parse(" ".join(lines)))
            journal.extend(lines)
        if event.get("type") == "end":
            ends.append((seq, event.get("result")))
        if event.get("type") == "challenge":
            validate_recorded_roll(event, event)
    if ends != [(len(events), record.get("result"))]:
        raise ValueError("record requires one matching final end event")
    if journal != record.get("journal") or world.entities != record.get("world"):
        raise ValueError("recorded projection does not match replayed facts")
    validate_feature_sources(journal)
    return world
