"""Optional character context shared by the campaign runners."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class CharacterProfile:
    """Declared character details; missing details remain unknown.

    The profile is context, not an inference engine for abilities or rulings.
    """

    name: str | None = None
    trait: str | None = None
    style: str | None = None
    concept: str | None = None
    perk: str | None = None
    quirk: str | None = None

    def __post_init__(self) -> None:
        for key, value in asdict(self).items():
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise ValueError(f"{key} must be a nonempty string when supplied")
        if self.trait is not None and self.trait not in {"agile", "brawny", "crafty"}:
            raise ValueError("trait must be agile, brawny, or crafty")
        if self.style is not None and self.style not in {"melee", "ranged", "mental"}:
            raise ValueError("style must be melee, ranged, or mental")

    def tce(self) -> list[str]:
        """Emit only the supplied facts in the supported controlled language."""
        return [
            f"The hero has {key} {json.dumps(value, ensure_ascii=False)}."
            for key, value in asdict(self).items()
            if value is not None
        ]
