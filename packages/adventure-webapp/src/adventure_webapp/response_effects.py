"""Bounded, configured world facts for a complication response."""

from __future__ import annotations

import json
import re
from typing import Any

from fused.tce import RESPONSE_APPROACHES

type FeatureRequirement = dict[str, str] | list[dict[str, str]]


def validate_setup_features(features: object) -> None:
    if not isinstance(features, list):
        raise TypeError("initial features must be an array")
    for feature in features:
        if (
            not isinstance(feature, dict)
            or not {"name", "status"} <= set(feature)
            or set(feature) - {"name", "status", "visibility"}
        ):
            raise ValueError("initial feature requires a name and status")
        if any(not isinstance(feature[key], str) or not feature[key].strip() for key in ("name", "status")):
            raise ValueError("initial feature name and status must be nonempty strings")
        if feature.get("visibility", "hidden") not in ("hidden", "known"):
            raise ValueError("initial feature visibility must be hidden or known")


def setup_feature_facts(features: list[dict[str, str]], scope: str, location: str) -> list[str]:
    lines = []
    for index, feature in enumerate(features, 1):
        entity = f"feature_setup_{scope}_{index}"
        values = {
            "name": feature["name"],
            "status": feature["status"],
            "location": location,
            "visibility": feature.get("visibility", "hidden"),
        }
        lines.extend(
            f"The {entity} has {key} {json.dumps(value, ensure_ascii=False)}." for key, value in values.items()
        )
    return lines


def validate_feature_requirement(requirement: Any) -> None:
    conditions = requirement if isinstance(requirement, list) else [requirement]
    if not conditions:
        raise ValueError("requires at least one feature name and status")
    for condition in conditions:
        required = {"feature", "status"}
        if not isinstance(condition, dict) or not required <= set(condition) or set(condition) - required - {"scope"}:
            raise ValueError("requires a feature name and status")
        if any(not isinstance(condition[key], str) or not condition[key].strip() for key in required):
            raise ValueError("feature name and status must be nonempty strings")
        if condition.get("scope", "local") not in ("local", "remembered"):
            raise ValueError("feature requirement scope must be local or remembered")


def features_satisfy(requirement: FeatureRequirement, entities: dict[str, dict[str, str | int]]) -> bool:
    conditions = requirement if isinstance(requirement, list) else [requirement]
    for condition in conditions:
        features = known_features(entities, local_only=condition.get("scope") != "remembered")
        if not any(
            feature["name"] == condition["feature"] and feature["status"] == condition["status"] for feature in features
        ):
            return False
    return True


def validate_outcome_effect(effect: Any, *, allow_partial: bool = False) -> None:
    """Validate an authored feature with explicit result-specific statuses."""
    allowed = {"name", "target", "success", "failure", "visibility"}
    if allow_partial:
        allowed |= {"partial", "critical"}
    if (
        not isinstance(effect, dict)
        or not {"success", "failure"} <= set(effect)
        or set(effect) - allowed
        or len({"name", "target"} & set(effect)) != 1
    ):
        raise ValueError("outcome effect requires a name or target, plus success and failure")
    if any(not isinstance(value, str) or not value.strip() for value in effect.values()):
        raise ValueError("outcome effect values must be nonempty strings")
    if effect.get("visibility", "hidden") not in ("hidden", "known"):
        raise ValueError("outcome effect visibility must be hidden or known")


def establish_outcome_effect(
    effect: dict[str, str], outcome: str, entity: str, entities: dict[str, dict[str, str | int]], *, source: str
) -> list[str]:
    """Produce facts only for a result explicitly supplied by the author."""
    if outcome not in effect:
        return []
    location = entities.get("hero", {}).get("location")
    if not re.fullmatch(r"feature_[a-z0-9_]+", entity) or not isinstance(location, str) or not location or not source:
        raise ValueError("outcome effect requires a feature identity, known location, and source")
    if "target" in effect:
        targets = [
            key
            for key, feature in entities.items()
            if key.startswith("feature_setup_")
            and feature.get("name") == effect["target"]
            and feature.get("location") == location
        ]
        if len(targets) != 1:
            return []
        target = targets[0]
        lines = [
            f"The {target} has status {json.dumps(effect[outcome], ensure_ascii=False)}.",
            f"The {target} has source {json.dumps(source)}.",
        ]
        if "visibility" in effect:
            lines.append(f"The {target} has visibility {json.dumps(effect['visibility'])}.")
        return lines
    return [
        f"The {entity} has name {json.dumps(effect['name'], ensure_ascii=False)}.",
        f"The {entity} has status {json.dumps(effect[outcome], ensure_ascii=False)}.",
        f"The {entity} has location {json.dumps(location, ensure_ascii=False)}.",
        f"The {entity} has visibility {json.dumps(effect.get('visibility', 'hidden'))}.",
        f"The {entity} has source {json.dumps(source, ensure_ascii=False)}.",
    ]


def validate_challenge_values(challenge: dict[str, Any]) -> None:
    if "difficulty" in challenge and (
        type(challenge["difficulty"]) is not int or challenge["difficulty"] not in (4, 5, 6)
    ):
        raise ValueError("challenge difficulty must be 4, 5, or 6")
    if "dangerous" in challenge and not isinstance(challenge["dangerous"], bool):
        raise ValueError("challenge dangerous must be boolean")


def validate_challenge_override(challenge: Any) -> None:
    if not isinstance(challenge, dict) or not challenge or set(challenge) - {"difficulty", "dangerous"}:
        raise ValueError("challenge override requires difficulty or dangerous")
    validate_challenge_values(challenge)


def validate_response(response: Any, *, allow_styles: bool = False) -> None:
    """Require narration and optionally one isolated feature transition."""
    required = {"attempt", "success", "failure"}
    if (
        not isinstance(response, dict)
        or not required <= set(response)
        or set(response) - required - {"effect", "challenge", "requires"}
    ):
        raise ValueError("each response requires attempt, success, and failure")
    if any(not isinstance(response[key], str) or not response[key].strip() for key in required):
        raise ValueError("response text must be nonempty")
    if "requires" in response:
        validate_feature_requirement(response["requires"])
    if "challenge" in response:
        challenge = response["challenge"]
        if (
            not isinstance(challenge, dict)
            or not challenge
            or set(challenge) - {"difficulty", "dangerous", "approaches"}
        ):
            raise ValueError("response challenge requires difficulty, dangerous, or approaches")
        validate_challenge_values(challenge)
        if "approaches" in challenge:
            approaches = challenge["approaches"]
            supported = set(RESPONSE_APPROACHES) - {"response"}
            if not allow_styles:
                supported -= {"melee", "ranged", "mental"}
            if (
                not isinstance(approaches, list)
                or not approaches
                or any(not isinstance(value, str) or value not in supported for value in approaches)
                or len(set(approaches)) != len(approaches)
            ):
                raise ValueError("response approaches must be distinct supported traits or styles")
    if "effect" not in response:
        return
    effect = response["effect"]
    if isinstance(effect, dict) and "target" in effect:
        validate_outcome_effect(effect)
        return
    required_effect = {"name", "initial", "success", "failure"}
    if (
        not isinstance(effect, dict)
        or not required_effect <= set(effect)
        or set(effect) - required_effect - {"visibility", "reveal_on_success"}
    ):
        raise ValueError("response effect requires name, initial, success, and failure")
    if any(not isinstance(effect[key], str) or not effect[key].strip() for key in required_effect):
        raise ValueError("response effect values must be nonempty strings")
    if effect.get("visibility", "hidden") not in ("hidden", "known"):
        raise ValueError("feature visibility must be hidden or known")
    if not isinstance(effect.get("reveal_on_success", False), bool):
        raise TypeError("reveal_on_success must be boolean")


def challenge_settings(entry: dict[str, Any] | None, difficulty: int, dangerous: bool) -> tuple[int, bool]:
    """Use explicitly configured challenge mechanics, retaining caller defaults."""
    challenge = entry.get("challenge", {}) if entry else {}
    return challenge.get("difficulty", difficulty), challenge.get("dangerous", dangerous)


def response_approaches(response: dict[str, Any] | None) -> tuple[str, ...]:
    """Return explicitly authored approaches, or the generic response method."""
    challenge = response.get("challenge", {}) if response else {}
    return tuple(challenge.get("approaches", ("response",)))


def response_is_available(response: dict[str, Any] | None, entities: dict[str, dict[str, str | int]]) -> bool:
    if response is None or "requires" not in response:
        return True
    return features_satisfy(response["requires"], entities)


def _feature(target: str) -> str:
    if not re.fullmatch(r"complication_[0-9]+", target):
        raise ValueError("invalid complication identity")
    return "feature_" + target.removeprefix("complication_")


def initial_effect(target: str, response: dict[str, Any] | None, location: str) -> list[str]:
    if not response or "effect" not in response:
        return []
    effect = response["effect"]
    if "target" in effect:
        return []
    if not isinstance(location, str) or not location.strip():
        raise ValueError("feature location must be known")
    feature = _feature(target)
    return [
        f"The {feature} has name {json.dumps(effect['name'], ensure_ascii=False)}.",
        f"The {feature} has status {json.dumps(effect['initial'], ensure_ascii=False)}.",
        f"The {feature} has location {json.dumps(location, ensure_ascii=False)}.",
        f"The {feature} has visibility {json.dumps(effect.get('visibility', 'hidden'))}.",
        f"The {feature} has source {json.dumps('entity:' + target)}.",
    ]


def outcome_effect(
    target: str,
    response: dict[str, Any] | None,
    succeeded: bool,
    entities: dict[str, dict[str, str | int]],
    *,
    source: str | None = None,
) -> list[str]:
    if not response or "effect" not in response:
        return []
    feature = _feature(target)
    effect = response["effect"]
    outcome = "success" if succeeded else "failure"
    if "target" in effect:
        if not source:
            raise ValueError("targeted response requires a recorded attempt source")
        return establish_outcome_effect(effect, outcome, feature, entities, source=source)
    if feature not in entities:
        raise ValueError("configured response feature is missing")
    status = effect[outcome]
    statements = [f"The {feature} has status {json.dumps(status, ensure_ascii=False)}."]
    if source is not None:
        if not source:
            raise ValueError("outcome source must be nonempty")
        statements.append(f"The {feature} has source {json.dumps(source, ensure_ascii=False)}.")
    if succeeded and effect.get("reveal_on_success", False):
        statements.append(f'The {feature} has visibility "known".')
    return statements


def known_features(
    entities: dict[str, dict[str, str | int]], actor: str = "hero", *, local_only: bool = True
) -> list[dict[str, str]]:
    """Return complete known features, scoped to the actor's location by default.

    This is a single-actor context projection, not an access-control boundary.
    """
    location = entities.get(actor, {}).get("location")
    if not isinstance(location, str) or not location:
        return []
    result = []
    for entity, data in sorted(entities.items()):
        name, status = data.get("name"), data.get("status")
        feature_location = data.get("location")
        if (
            entity.startswith("feature_")
            and data.get("visibility") == "known"
            and isinstance(feature_location, str)
            and bool(feature_location)
            and (not local_only or feature_location == location)
            and isinstance(name, str)
            and bool(name)
            and isinstance(status, str)
            and bool(status)
        ):
            result.append({"entity": entity, "name": name, "status": status})
    return result
