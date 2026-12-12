"""HTTP entry point for bounded, automatic standalone campaign runs."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from fused.tce import APPROACHES
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr

from .character import CharacterProfile
from .gangster_play import GangsterRules, play_gangsters
from .player_view import gangster_view, winter_view
from .winter import DEFAULT_FLAVOR, WinterFlavor, challenge_names
from .winter_play import WinterConfig, play_winter

router = APIRouter(prefix="/api/campaigns")


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CharacterInput(InputModel):
    name: StrictStr | None = None
    trait: StrictStr | None = None
    style: StrictStr | None = None
    concept: StrictStr | None = None
    perk: StrictStr | None = None
    quirk: StrictStr | None = None


class WinterOptions(InputModel):
    traps: StrictBool = False
    gasoline: StrictBool = False
    perk_challenges: tuple[StrictStr, ...] = ()
    quirk_challenges: tuple[StrictStr, ...] = ()
    outside_challenges: tuple[StrictStr, ...] = ()
    spend_benefits: StrictBool = False
    address_complications: StrictBool = True
    max_combat_rounds: StrictInt = Field(default=WinterConfig.max_combat_rounds, ge=1, le=500)


class GangsterOptions(InputModel):
    difficulty: StrictInt = 5
    matching_methods: tuple[StrictStr, ...] = ()
    outside_concept: tuple[StrictStr, ...] = ()
    dangerous_methods: tuple[StrictStr, ...] = ()
    perk_methods: tuple[StrictStr, ...] = ()
    quirk_methods: tuple[StrictStr, ...] = ()
    spend_benefits: StrictBool = False
    address_complications: StrictBool = True
    max_turns: StrictInt = Field(default=100, ge=1, le=500)


class WinterRequest(InputModel):
    seed: StrictInt = 42
    character: CharacterInput = Field(default_factory=CharacterInput)
    options: WinterOptions = Field(default_factory=WinterOptions)
    flavor: dict[str, Any] | None = None
    view: Literal["player", "full"] = "player"


class GangsterRequest(InputModel):
    seed: StrictInt = 42
    character: CharacterInput = Field(default_factory=CharacterInput)
    options: GangsterOptions = Field(default_factory=GangsterOptions)
    flavor: dict[str, Any] | None = None
    view: Literal["player", "full"] = "player"


@router.get("/goblin-gangsters/methods")
def gangster_methods() -> dict[str, list[str]]:
    """List methods for explicit character and danger rulings."""
    return {
        **{stage: list(APPROACHES[stage]) for stage in ("lead", "obstacle", "mission")},
        "complication": ["response"],
    }


@router.get("/dead-of-winter/challenges")
def winter_challenges() -> list[str]:
    return list(challenge_names())


@router.post("/dead-of-winter/auto")
def winter_auto(request: WinterRequest) -> dict[str, Any]:
    try:
        character = CharacterProfile(**request.character.model_dump())
        options = request.options.model_dump()
        config = WinterConfig(
            trait=character.trait or "agile",
            style=character.style or "ranged",
            name=character.name,
            concept=character.concept,
            perk=character.perk,
            quirk=character.quirk,
            **options,
        )
        flavor = WinterFlavor.from_dict(request.flavor) if request.flavor is not None else DEFAULT_FLAVOR
        result = play_winter(request.seed, config, flavor=flavor)
        return result if request.view == "full" else winter_view(result)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/goblin-gangsters/auto")
def gangsters_auto(request: GangsterRequest) -> dict[str, Any]:
    try:
        character = CharacterProfile(**request.character.model_dump())
        options = request.options.model_dump()
        max_turns = options.pop("max_turns")
        rules = GangsterRules(**options)
        result = play_gangsters(
            request.seed,
            rules,
            actor=character.name or "Goblin",
            character=character,
            mission_flavor=request.flavor,
            max_turns=max_turns,
        )
        return result if request.view == "full" else gangster_view(result)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
